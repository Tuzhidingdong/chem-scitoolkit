"""Task-aware CP2K output, charge, PDOS, cube and ASE thermochemistry interfaces."""
from __future__ import annotations

import hashlib
import io
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


def validate_cp2k_executable(
    executable: str | Path | None = None,
) -> dict[str, Any]:
    """Probe the CP2K executable/version without starting a calculation.

    If no executable is supplied, search common serial/shared/MPI binary names.
    This runtime check is deliberately separate from cp2klint input validation.
    """
    candidates = (
        [str(executable)]
        if executable is not None
        else ["cp2k", "cp2k.psmp", "cp2k.popt", "cp2k.sopt"]
    )
    resolved = None
    selected = None
    for candidate in candidates:
        resolved = shutil.which(candidate)
        if resolved:
            selected = candidate
            break
    if resolved is None:
        return {
            "status": "unavailable",
            "executable": None,
            "cp2k_version": None,
            "returncode": None,
            "message": f"CP2K executable not found (searched: {', '.join(candidates)})",
            "parser_version": "chem-scitoolkit-executable-check/1.0.0",
        }
    try:
        completed = subprocess.run(
            [resolved, "--version"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return {
            "status": "failed",
            "executable": resolved,
            "cp2k_version": None,
            "returncode": None,
            "message": str(exc),
            "parser_version": "chem-scitoolkit-executable-check/1.0.0",
        }
    version_text = f"{completed.stdout or ''}\n{completed.stderr or ''}".strip()
    version_match = re.search(r"CP2K version\s+([^\s(]+)", version_text, re.IGNORECASE)
    if completed.returncode != 0:
        status = "failed"
        message = "CP2K --version returned a non-zero exit code"
    elif version_match is None:
        status = "version_unrecognized"
        message = "CP2K executable did not report a recognizable version string"
    else:
        status = "passed"
        message = None
    return {
        "status": status,
        "executable": resolved,
        "executable_name": selected,
        "cp2k_version": version_match.group(1) if version_match else None,
        "returncode": completed.returncode,
        "version_output": version_text,
        "message": message,
        "parser_version": "chem-scitoolkit-executable-check/1.0.0",
    }


def validate_cp2k_input(
    input_path: str | Path,
    *,
    base_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run cp2k-input-tools' cp2klint against a generated/supplied CP2K input file."""
    source = Path(input_path)
    if not source.is_file():
        raise FileNotFoundError(source)
    executable = shutil.which("cp2klint")
    if executable is None:
        raise FileNotFoundError("cp2k-input-tools is optional; executable cp2klint was not found")
    command = [executable]
    if base_dir is not None:
        command.extend(["--base-dir", str(Path(base_dir))])
    command.append(str(source))
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    return {
        "status": "passed" if completed.returncode == 0 else "failed",
        "returncode": int(completed.returncode),
        "command": command,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "validator": "cp2k-input-tools/cp2klint",
    }


def validate_cp2k_output(log_path: str | Path, run_type: str) -> dict[str, Any]:
    """Validate termination, SCF and task-specific records independently of scheduler state.

    GEO_OPT requires final-step atomic forces and both maximum/RMS force metrics;
    an optimization completion banner alone is insufficient evidence.
    """
    path = Path(log_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    task = str(run_type).upper()
    if task not in {"ENERGY", "ENERGY_FORCE", "GEO_OPT"}:
        raise ValueError("run_type must be ENERGY, ENERGY_FORCE or GEO_OPT")
    version_match = re.search(r"CP2K version\s+([^\s(]+)", text, re.IGNORECASE)
    energies = re.findall(
        r"ENERGY\|\s+Total FORCE_EVAL\s+\(\s*QS\s*\)\s+energy\s+\(a\.u\.\):\s*([-+0-9.Ee]+)",
        text, re.IGNORECASE,
    )
    final_energy = float(energies[-1]) if energies else None
    normal = bool(re.search(r"PROGRAM ENDED AT", text, re.IGNORECASE))
    fatal = [
        line.strip() for line in text.splitlines()
        if re.search(r"ABORT\||\*\*\*\s*ERROR|FATAL ERROR", line, re.IGNORECASE)
    ]
    warning_lines = [
        line.strip() for line in text.splitlines()
        if re.search(r"\bWARNING\b", line, re.IGNORECASE)
    ]
    scf = bool(re.search(r"SCF run converged", text, re.IGNORECASE))
    geo_done = bool(re.search(r"GEOMETRY OPTIMIZATION COMPLETED", text, re.IGNORECASE))
    force_positions = [match.start() for match in re.finditer(r"ATOMIC FORCES\s+in", text, re.IGNORECASE)]
    forces = bool(force_positions)
    # Require force metrics printed after the final atomic-force block.
    final_force_text = text[force_positions[-1]:] if force_positions else ""
    max_force = bool(re.search(r"MAXIMUM FORCE", final_force_text, re.IGNORECASE))
    rms_force = bool(re.search(r"RMS FORCE", final_force_text, re.IGNORECASE))
    if task == "ENERGY":
        task_records = final_energy is not None
        geo_result = force_result = force_metrics = None
    elif task == "ENERGY_FORCE":
        task_records = final_energy is not None and forces
        geo_result = None
        force_result = forces
        force_metrics = None
    else:
        force_metrics = forces and max_force and rms_force
        task_records = final_energy is not None and geo_done and force_metrics
        geo_result = geo_done
        force_result = forces
    passed = normal and scf and task_records and not fatal
    return {
        "run_type": task,
        "status": "passed" if passed else "failed_or_incomplete",
        "program_normal_termination": normal,
        "output_complete": normal,
        "scf_converged": scf,
        "geometry_optimization_completed": geo_result,
        "atomic_forces_present": force_result,
        "final_force_metrics_present": force_metrics,
        "final_energy_hartree": final_energy,
        "fatal_error_count": len(fatal),
        "fatal_errors": fatal,
        "warning_count": len(warning_lines),
        "warnings": warning_lines,
        "cp2k_version": version_match.group(1) if version_match else None,
        "parser_version": "chem-scitoolkit-task-validator/1.0.0",
    }


def estimate_hirshfeld_charges(
    hirshfeld_df: pd.DataFrame,
    *,
    valence_electrons: Mapping[str, float],
    scaling_factors: Mapping[str, float],
) -> pd.DataFrame:
    """Return an approximate calibrated Hirshfeld estimate; it is not a Bader result."""
    required = {"atom_id", "element", "net_charge"}
    if not required.issubset(hirshfeld_df.columns):
        raise ValueError(f"Hirshfeld table is missing columns: {sorted(required - set(hirshfeld_df.columns))}")
    if not valence_electrons or not scaling_factors:
        raise ValueError("explicit scaling_factors and valence_electrons are required")
    result = hirshfeld_df.copy()
    charges, populations = [], []
    for row in result.itertuples(index=False):
        element = str(getattr(row, "element"))
        if element not in valence_electrons or element not in scaling_factors:
            raise ValueError(f"missing explicit calibration for element {element!r}")
        hirshfeld_charge = float(getattr(row, "net_charge"))
        scale = float(scaling_factors[element])
        valence = float(valence_electrons[element])
        if (
            not math.isfinite(hirshfeld_charge)
            or not math.isfinite(scale)
            or not math.isfinite(valence)
            or scale <= 0
            or valence < 0
        ):
            raise ValueError(f"invalid calibration values for element {element!r}")
        charge = hirshfeld_charge * scale
        charges.append(charge)
        populations.append(valence - charge)
    result["estimated_hirshfeld_population"] = populations
    result["estimated_hirshfeld_net_charge"] = charges
    result["charge_method"] = "approximate_calibrated_hirshfeld_estimate"
    result["charge_residual"] = float(sum(charges))
    return result


def validate_bader_true_results(
    results: pd.DataFrame,
    *,
    expected_atoms: Sequence[tuple[int, str]],
    expected_electron_count: float | None = None,
    tolerance: float = 1.0e-3,
    expected_total_charge: float | None = None,
    charge_tolerance: float | None = None,
) -> dict[str, Any]:
    """Validate imported density-basin populations without redistributing residual charge."""
    required = {"atom_id", "element", "bader_population"}
    if not required.issubset(results.columns):
        raise ValueError(f"Bader result lacks columns: {sorted(required - set(results.columns))}")
    if len(results) != len(expected_atoms):
        raise ValueError("Bader atom count does not match the input structure")
    raw_ids = pd.to_numeric(results["atom_id"], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(raw_ids).all() or not np.equal(raw_ids, np.floor(raw_ids)).all():
        raise ValueError("Bader atom IDs must be finite integers")
    atom_ids = raw_ids.astype(int).tolist()
    if len(set(atom_ids)) != len(atom_ids):
        raise ValueError("Bader atom IDs must be unique")
    observed = list(zip(atom_ids, results["element"].astype(str)))
    if observed != list(expected_atoms):
        raise ValueError("Bader atom order or element mapping does not match the input structure")
    populations = pd.to_numeric(results["bader_population"], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(populations).all():
        raise ValueError("Bader populations contain non-finite values")
    if tolerance < 0 or not math.isfinite(tolerance):
        raise ValueError("tolerance must be finite and non-negative")
    if expected_electron_count is not None and not math.isfinite(float(expected_electron_count)):
        raise ValueError("expected_electron_count must be finite")
    charge_tol = tolerance if charge_tolerance is None else float(charge_tolerance)
    if not math.isfinite(charge_tol) or charge_tol < 0:
        raise ValueError("charge_tolerance must be finite and non-negative")
    if expected_total_charge is not None and not math.isfinite(float(expected_total_charge)):
        raise ValueError("expected_total_charge must be finite")
    total = float(populations.sum())
    residual = None if expected_electron_count is None else total - float(expected_electron_count)

    observed_charge = None
    expected_charge = expected_total_charge
    charge_residual = None
    if "bader_net_charge" in results.columns:
        charges = pd.to_numeric(results["bader_net_charge"], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(charges).all():
            raise ValueError("Bader net charges contain non-finite values")
        observed_charge = float(charges.sum())
        if "valence_electrons" in results.columns:
            valences_for_check = pd.to_numeric(results["valence_electrons"], errors="coerce").to_numpy(dtype=float)
            if not np.isfinite(valences_for_check).all():
                raise ValueError("Bader valence-electron counts contain non-finite values")
            expected_populations = valences_for_check - charges
            if not np.allclose(populations, expected_populations, atol=tolerance, rtol=0):
                raise ValueError("Bader populations do not match the declared valence-electron/charge convention")
            if expected_charge is None and expected_electron_count is not None:
                expected_charge = float(valences_for_check.sum()) - float(expected_electron_count)
        if expected_charge is not None:
            charge_residual = observed_charge - float(expected_charge)
    elif expected_charge is not None:
        raise ValueError("expected_total_charge requires a bader_net_charge column")

    if residual is not None and abs(residual) > tolerance:
        raise ValueError("Bader electron-population residual exceeds tolerance")
    if charge_residual is not None and abs(charge_residual) > charge_tol:
        raise ValueError("Bader net-charge residual exceeds charge_tolerance")
    return {
        "method": "true_bader_density_basin",
        "atom_count": len(results),
        "electron_population_sum": total,
        "expected_electron_count": expected_electron_count,
        "population_residual": residual,
        "population_tolerance": tolerance,
        "net_charge_sum": observed_charge,
        "expected_total_charge": expected_charge,
        "charge_residual": charge_residual,
        "charge_tolerance": charge_tol,
        "passed": (
            (residual is None or abs(residual) <= tolerance)
            and (charge_residual is None or abs(charge_residual) <= charge_tol)
        ),
    }


def normalize_cp2k_pdos(
    pdos_paths: Sequence[str | Path],
    *,
    sigma_hartree: float = 0.02,
    grid_step_hartree: float = 0.001,
    energy_alignment: str = "fermi",
    vacuum_minus_fermi_eV: float | None = None,
    vacuum_plateau_validated: bool = False,
    vacuum_reference_report: Mapping[str, Any] | None = None,
    spin_channels: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Delegate PDOS broadening to cp2k-output-tools; preserve projections and source hashes."""
    executable = shutil.which("cp2k_pdos")
    if executable is None:
        raise FileNotFoundError("cp2k-output-tools is optional; executable cp2k_pdos was not found")
    paths = [Path(item) for item in pdos_paths]
    if not paths or any(not item.is_file() for item in paths):
        raise FileNotFoundError("all supplied CP2K PDOS files must exist")
    if not math.isfinite(float(sigma_hartree)) or not math.isfinite(float(grid_step_hartree)) or sigma_hartree <= 0 or grid_step_hartree <= 0:
        raise ValueError("sigma_hartree and grid_step_hartree must be positive and finite")
    mode = str(energy_alignment).lower()
    if mode not in {"fermi", "vacuum"}:
        raise ValueError("energy_alignment must be 'fermi' or 'vacuum'")
    validated_report = vacuum_reference_report
    if mode == "vacuum":
        plateau = validated_report.get("plateau_report") if isinstance(validated_report, Mapping) else None
        report_offset = (
            validated_report.get("vacuum_minus_fermi_eV")
            if isinstance(validated_report, Mapping) else None
        )
        report_is_defensible = (
            isinstance(validated_report, Mapping)
            and validated_report.get("supported") is True
            and validated_report.get("potential_quantity") == "electrostatic_potential"
            and validated_report.get("potential_source") == "CP2K_V_HARTREE_CUBE"
            and validated_report.get("electronic_method") == "QS"
            and validated_report.get("basis_formalism") == "GPW"
            and validated_report.get("poisson_solver") == "MT"
            and validated_report.get("poisson_periodicity") == "NONE"
            and validated_report.get("reference_zero") == "isolated_0d_mt_zero_at_infinity"
            and validated_report.get("potential_sign_corrected") is True
            and isinstance(plateau, Mapping)
            and plateau.get("passed") is True
            and report_offset is not None
            and math.isfinite(float(report_offset))
        )
        if not report_is_defensible:
            raise ValueError(
                "vacuum alignment requires a validated CP2K V_HARTREE_CUBE report, "
                "isolated 0D MT zero-at-infinity, corrected potential sign and stable plateau"
            )
        if vacuum_minus_fermi_eV is not None and (
            not math.isfinite(float(vacuum_minus_fermi_eV))
            or not math.isclose(
                float(vacuum_minus_fermi_eV), float(report_offset), rel_tol=0.0, abs_tol=1.0e-8
            )
        ):
            raise ValueError("vacuum_minus_fermi_eV does not match the validated vacuum reference report")
        vacuum_minus_fermi_eV = float(report_offset)
    channels = list(spin_channels or ["unspecified"] * len(paths))
    if len(channels) != len(paths):
        raise ValueError("spin_channels length must match the PDOS file count")
    command = [
        executable, "--sigma", str(sigma_hartree), "--de", str(grid_step_hartree),
        *[str(item) for item in paths],
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(
            f"cp2k_pdos failed with exit code {completed.returncode}: {completed.stderr[-2000:]}"
        )
    frame = pd.read_csv(io.StringIO(completed.stdout), sep=r"\s+")
    energy_col = next((col for col in frame.columns if str(col).lower() in {"energy_[ev]", "energy_ev"}), None)
    if energy_col is None:
        raise ValueError("cp2k_pdos output is missing the Energy_[eV] column")
    energies = pd.to_numeric(frame[energy_col], errors="coerce").to_numpy(dtype=float)
    if len(energies) < 2 or not np.isfinite(energies).all() or not np.all(np.diff(energies) > 0):
        raise ValueError("normalized PDOS energy grid must be finite and strictly increasing")
    if mode == "vacuum":
        frame[energy_col] = energies - float(vacuum_minus_fermi_eV)
    source_hashes = {
        str(item): hashlib.sha256(item.read_bytes()).hexdigest()
        for item in paths
    }
    try:
        import cp2k_output_tools
        parser_version = getattr(cp2k_output_tools, "__version__", "unknown")
    except ImportError:
        parser_version = "unknown"
    return {
        "data": frame,
        "metadata": {
            "parser": "cp2k-output-tools/cp2k_pdos",
            "parser_version": parser_version,
            "source_sha256": source_hashes,
            "energy_unit": "eV",
            "energy_alignment": mode,
            "spin_channels": channels,
            "spin_channels_by_source": {str(path): channel for path, channel in zip(paths, channels)},
            "projection_columns": [str(col) for col in frame.columns if col != energy_col],
            "sigma_hartree": float(sigma_hartree),
            "grid_step_hartree": float(grid_step_hartree),
            "vacuum_minus_fermi_eV": float(vacuum_minus_fermi_eV) if mode == "vacuum" else None,
            "vacuum_reference_report": dict(validated_report) if mode == "vacuum" else None,
            "warnings": ["cp2k-output-tools writes E-E_F in eV; projection columns are retained independently."],
        },
    }


def read_cube(
    path: str | Path,
    *,
    field_quantity: str = "unspecified",
) -> dict[str, Any]:
    """Read one scalar Gaussian cube field and retain its geometry/grid metadata.

    Set field_quantity to electron_density, electrostatic_potential or spin_density
    when known. The unspecified default preserves the legacy generic reader.
    """
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)
    lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    quantity = str(field_quantity).lower()
    if quantity not in {"unspecified", "electron_density", "electrostatic_potential", "spin_density"}:
        raise ValueError("field_quantity must identify a supported scalar field or unspecified")
    if len(lines) < 6:
        raise ValueError("cube file is truncated before its grid header")
    atom_fields = lines[2].split()
    if len(atom_fields) < 4:
        raise ValueError("cube atom-count/origin record is malformed")
    atom_count_signed = int(atom_fields[0])
    if atom_count_signed < 0:
        raise ValueError("multi-orbital cube files are not supported by this single-field reader")
    atom_count = atom_count_signed
    origin = np.asarray([float(x) for x in atom_fields[1:4]], dtype=float)
    dimensions, vectors, signs = [], [], []
    for line in lines[3:6]:
        fields = line.split()
        if len(fields) < 4:
            raise ValueError("cube grid-vector record is malformed")
        signed_count = int(fields[0])
        if signed_count == 0:
            raise ValueError("cube grid dimension cannot be zero")
        signs.append(-1 if signed_count < 0 else 1)
        dimensions.append(abs(signed_count))
        vectors.append([float(x) for x in fields[1:4]])
    if len(set(signs)) != 1:
        raise ValueError("cube grid axes use mixed coordinate-unit signs; refusing ambiguous geometry")
    coordinate_unit = "bohr" if signs[0] < 0 else "angstrom"
    atom_records = []
    for line in lines[6:6 + atom_count]:
        fields = line.split()
        if len(fields) < 5:
            raise ValueError("cube atom record is malformed")
        atom_records.append({
            "atomic_number": int(float(fields[0])),
            "nuclear_charge": float(fields[1]),
            "xyz": [float(x) for x in fields[2:5]],
        })
    if len(atom_records) != atom_count:
        raise ValueError("cube file is truncated within its atom records")
    values = []
    for line in lines[6 + atom_count:]:
        values.extend(float(x.replace("D", "E").replace("d", "e")) for x in line.split())
    expected = int(np.prod(dimensions))
    if len(values) != expected:
        raise ValueError(f"cube scalar data size mismatch: expected {expected}, found {len(values)}")
    data = np.asarray(values, dtype=float)
    if not np.isfinite(origin).all() or not np.isfinite(vectors).all() or not np.isfinite(data).all():
        raise ValueError("cube grid metadata or scalar data contains non-finite values")
    return {
        "path": str(source),
        "comments": lines[:2],
        "atom_count": atom_count,
        "origin": origin,
        "grid_dimensions": tuple(dimensions),
        "coordinate_unit": coordinate_unit,
        "field_quantity": quantity,
        "voxel_vectors": np.asarray(vectors, dtype=float),
        "atoms": atom_records,
        "values": data.reshape(tuple(dimensions)),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }


def validate_cube_compatibility(
    first: Mapping[str, Any],
    second: Mapping[str, Any],
    *,
    tolerance: float = 1.0e-8,
) -> dict[str, Any]:
    """Check grid origin, dimensions, voxel vectors and ordered atom records."""
    if not math.isfinite(float(tolerance)) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative")
    reasons = []
    if first.get("field_quantity", "unspecified") != second.get("field_quantity", "unspecified"):
        reasons.append("field_quantity_mismatch")
    if first["grid_dimensions"] != second["grid_dimensions"]:
        reasons.append("grid_dimensions_mismatch")
    if first.get("coordinate_unit", "bohr") != second.get("coordinate_unit", "bohr"):
        reasons.append("coordinate_unit_mismatch")
    if not np.allclose(first["origin"], second["origin"], atol=tolerance, rtol=0):
        reasons.append("origin_mismatch")
    if not np.allclose(first["voxel_vectors"], second["voxel_vectors"], atol=tolerance, rtol=0):
        reasons.append("voxel_vectors_mismatch")
    if first["atom_count"] != second["atom_count"] or len(first["atoms"]) != len(second["atoms"]):
        reasons.append("atom_count_mismatch")
    else:
        for index, (left, right) in enumerate(zip(first["atoms"], second["atoms"])):
            if (
                left["atomic_number"] != right["atomic_number"]
                or not math.isclose(float(left["nuclear_charge"]), float(right["nuclear_charge"]), abs_tol=tolerance, rel_tol=0)
                or not np.allclose(left["xyz"], right["xyz"], atol=tolerance, rtol=0)
            ):
                reasons.append(f"atom_mapping_mismatch_at_{index}")
    return {"compatible": not reasons, "reasons": reasons, "tolerance": tolerance}


def subtract_cube_fields(
    first: Mapping[str, Any],
    second: Mapping[str, Any],
    *,
    tolerance: float = 1.0e-8,
) -> np.ndarray:
    """Subtract volumetric fields only after strict grid/atom compatibility checks."""
    report = validate_cube_compatibility(first, second, tolerance=tolerance)
    if not report["compatible"]:
        raise ValueError("incompatible cube grids or atom mappings: " + ", ".join(report["reasons"]))
    return np.asarray(first["values"], dtype=float) - np.asarray(second["values"], dtype=float)


def detect_vacuum_plateau(
    z_coordinates: Sequence[float],
    potential_values: Sequence[float],
    *,
    z_min: float,
    z_max: float,
    max_spread: float,
    max_abs_slope: float,
) -> dict[str, Any]:
    """Assess a user-selected vacuum interval and report measured spread/slope."""
    z = np.asarray(z_coordinates, dtype=float)
    values = np.asarray(potential_values, dtype=float)
    if z.ndim != 1 or values.ndim != 1 or len(z) != len(values) or len(z) < 2:
        raise ValueError("coordinates and potential must be equal-length 1D arrays")
    if not np.isfinite(z).all() or not np.isfinite(values).all():
        raise ValueError("vacuum profile contains non-finite values")
    if not all(math.isfinite(float(v)) for v in (z_min, z_max, max_spread, max_abs_slope)):
        raise ValueError("vacuum interval and tolerances must be finite")
    if z_min >= z_max or max_spread < 0 or max_abs_slope < 0:
        raise ValueError("vacuum interval and tolerances are invalid")
    if not np.all(np.diff(z) > 0):
        raise ValueError("z_coordinates must be strictly increasing")
    selected = (z >= z_min) & (z <= z_max)
    if int(selected.sum()) < 2:
        raise ValueError("vacuum interval contains fewer than two samples")
    z_slice, v_slice = z[selected], values[selected]
    slope = float(np.polyfit(z_slice, v_slice, 1)[0])
    spread = float(v_slice.max() - v_slice.min())
    return {
        "passed": spread <= max_spread and abs(slope) <= max_abs_slope,
        "z_region": [float(z_min), float(z_max)],
        "sample_count": int(selected.sum()),
        "mean_potential": float(v_slice.mean()),
        "spread": spread,
        "slope_per_length_unit": slope,
        "max_spread": float(max_spread),
        "max_abs_slope": float(max_abs_slope),
    }


def validate_vacuum_energy_reference(
    *,
    potential_quantity: str,
    reference_zero: str,
    plateau_report: Mapping[str, Any],
    reference_energy_eV: float | None,
    potential_source: str | None = None,
    electronic_method: str | None = None,
    basis_formalism: str | None = None,
    poisson_solver: str | None = None,
    poisson_periodicity: str | None = None,
    potential_sign_corrected: bool = False,
) -> dict[str, Any]:
    """Validate the CP2K potential source, sign, boundary convention and vacuum plateau.

    CP2K V_HARTREE_CUBE is the electrostatic potential generated by total
    electron+ion density and its sign is opposite to the expected physical
    potential. Vacuum alignment is supported here only for a sign-corrected
    isolated 0D MT calculation with PERIODIC NONE and a measured stable plateau.
    reference_energy_eV is the explicit vacuum-minus-Fermi offset in eV.
    """
    periodicity = str(poisson_periodicity or "").upper()
    solver = str(poisson_solver or "").upper()
    supported = (
        potential_quantity == "electrostatic_potential"
        and potential_source == "CP2K_V_HARTREE_CUBE"
        and str(electronic_method or "").upper() == "QS"
        and str(basis_formalism or "").upper() == "GPW"
        and solver == "MT"
        and periodicity == "NONE"
        and reference_zero == "isolated_0d_mt_zero_at_infinity"
        and potential_sign_corrected is True
        and bool(plateau_report.get("passed"))
        and reference_energy_eV is not None
        and math.isfinite(float(reference_energy_eV))
    )
    offset = float(reference_energy_eV) if supported else None
    return {
        "supported": supported,
        "potential_quantity": potential_quantity,
        "potential_source": potential_source,
        "electronic_method": str(electronic_method or "").upper() or None,
        "basis_formalism": str(basis_formalism or "").upper() or None,
        "poisson_solver": solver or None,
        "poisson_periodicity": periodicity or None,
        "reference_zero": reference_zero,
        "potential_sign_corrected": potential_sign_corrected is True,
        "plateau_report": dict(plateau_report),
        "reference_energy_eV": offset,
        "vacuum_minus_fermi_eV": offset,
        "reason": None if supported else (
            "vacuum alignment unsupported: require sign-corrected CP2K V_HARTREE_CUBE from "
            "QS/GPW isolated 0D MT/PERIODIC NONE, its zero at infinity, a validated plateau and explicit "
            "vacuum-minus-Fermi offset"
        ),
    }


def ase_harmonic_thermochemistry(
    frequencies_cm1: Sequence[float],
    *,
    temperature_K: float,
    mode_scope: str,
    selected_atom_indices: Sequence[int] = (),
    frozen_atom_indices: Sequence[int] = (),
    masses_amu: Sequence[float] | None = None,
    constraint_metadata: Mapping[str, Any] | None = None,
    imaginary_mode_policy: str = "error",
    near_zero_cm1: float = 1.0,
) -> dict[str, Any]:
    """Use ASE HarmonicThermo with an explicit adsorbate-subspace or full-system mode scope."""
    if temperature_K <= 0 or not math.isfinite(temperature_K):
        raise ValueError("temperature_K must be positive and finite")
    if mode_scope not in {"adsorbate_subspace", "full_system"}:
        raise ValueError("mode_scope must be adsorbate_subspace or full_system")
    if mode_scope == "adsorbate_subspace" and not selected_atom_indices:
        raise ValueError("adsorbate_subspace requires explicit selected_atom_indices")
    if mode_scope == "full_system" and frozen_atom_indices:
        raise ValueError("full_system cannot also declare frozen support atoms")
    if imaginary_mode_policy not in {"error", "exclude"}:
        raise ValueError("imaginary_mode_policy must be error or exclude")
    if not math.isfinite(float(near_zero_cm1)) or near_zero_cm1 < 0:
        raise ValueError("near_zero_cm1 must be finite and non-negative")
    selected_indices = list(selected_atom_indices)
    frozen_indices = list(frozen_atom_indices)
    for name, indices in (("selected_atom_indices", selected_indices), ("frozen_atom_indices", frozen_indices)):
        if any(isinstance(index, bool) or not isinstance(index, (int, np.integer)) or index < 0 for index in indices):
            raise ValueError(f"{name} must contain non-negative integer indices")
        if len(set(indices)) != len(indices):
            raise ValueError(f"{name} must not contain duplicate indices")
    if set(selected_indices) & set(frozen_indices):
        raise ValueError("selected and frozen atom indices must be disjoint")
    if constraint_metadata is not None and not isinstance(constraint_metadata, Mapping):
        raise ValueError("constraint_metadata must be a mapping")
    masses = None
    if masses_amu is not None:
        masses = np.asarray(masses_amu, dtype=float)
        if masses.ndim != 1 or not len(masses) or not np.isfinite(masses).all() or np.any(masses <= 0):
            raise ValueError("masses_amu must be a finite 1D sequence of positive masses")
        if any(index >= len(masses) for index in selected_indices + frozen_indices):
            raise ValueError("atom index is outside masses_amu")
    values = np.asarray(frequencies_cm1, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("frequencies_cm1 must be a finite 1D sequence")
    imaginary = values[values < -near_zero_cm1]
    near_zero = values[(values >= -near_zero_cm1) & (values <= near_zero_cm1)]
    if len(imaginary) and imaginary_mode_policy == "error":
        raise ValueError("imaginary modes are present; specify an explicit policy")
    accepted = values[values > near_zero_cm1]
    if not len(accepted):
        raise ValueError("no positive vibrational modes remain after filtering")
    try:
        from ase import units
        from ase.thermochemistry import HarmonicThermo
    except ImportError as exc:
        raise ImportError("ASE is optional; install chem-scitoolkit[chem]") from exc
    thermo = HarmonicThermo(vib_energies=accepted * units.invcm)
    zpe = float(thermo.get_ZPE_correction())
    internal = float(thermo.get_internal_energy(float(temperature_K)))
    entropy = float(thermo.get_entropy(float(temperature_K)))
    free_energy = float(thermo.get_helmholtz_energy(float(temperature_K)))
    return {
        "frequencies_cm1": accepted.tolist(),
        "input_frequency_count": int(len(values)),
        "imaginary_mode_count": int(len(imaginary)),
        "near_zero_mode_count": int(len(near_zero)),
        "imaginary_mode_policy": imaginary_mode_policy,
        "temperature_K": float(temperature_K),
        "mode_scope": mode_scope,
        "frequency_unit": "cm^-1",
        "energy_unit": "eV",
        "selected_atom_indices": selected_indices,
        "frozen_atom_indices": frozen_indices,
        "masses_amu": None if masses is None else masses.tolist(),
        "constraint_metadata": dict(constraint_metadata or {}),
        "zpe_eV": zpe,
        "internal_energy_eV": internal,
        "entropy_eV_per_K": entropy,
        "helmholtz_free_energy_eV": free_energy,
        "thermochemistry_engine": "ASE HarmonicThermo",
        "ideal_gas_treatment": False,
        "mode_scope_assumption": "Input frequencies already correspond to the declared selected/frozen-atom subspace.",
    }


def ase_vibrational_analysis(
    atoms: Any,
    *,
    mode_scope: str,
    selected_atom_indices: Sequence[int] = (),
    frozen_atom_indices: Sequence[int] = (),
    name: str | Path = "ase-vibrations",
    delta: float = 0.01,
    nfree: int = 2,
    method: str = "standard",
    direction: str = "central",
    cleanup: bool = False,
) -> dict[str, Any]:
    """Run local ASE finite-difference Vibrations for a declared atom subspace.

    This wrapper uses the calculator already attached to the ASE Atoms object.
    It performs no remote scheduling. Returned frequencies are in cm^-1 and
    may contain negative values for imaginary modes; pass them to
    ase_harmonic_thermochemistry with an explicit imaginary-mode policy.
    """
    if mode_scope not in {"adsorbate_subspace", "full_system"}:
        raise ValueError("mode_scope must be adsorbate_subspace or full_system")
    if mode_scope == "adsorbate_subspace" and not selected_atom_indices:
        raise ValueError("adsorbate_subspace requires explicit selected_atom_indices")
    if mode_scope == "full_system" and (selected_atom_indices or frozen_atom_indices):
        raise ValueError("full_system cannot declare a selected subset or frozen support atoms")
    if not math.isfinite(float(delta)) or delta <= 0:
        raise ValueError("delta must be positive and finite")
    if nfree not in {2, 4}:
        raise ValueError("nfree must be 2 or 4")
    if not hasattr(atoms, "get_masses") or not hasattr(atoms, "get_positions"):
        raise TypeError("atoms must be an ASE Atoms-like object")
    if getattr(atoms, "calc", None) is None:
        raise ValueError("ASE Atoms must have a calculator attached")

    selected = list(selected_atom_indices)
    frozen = list(frozen_atom_indices)
    for label, indices in (("selected_atom_indices", selected), ("frozen_atom_indices", frozen)):
        if any(isinstance(index, bool) or not isinstance(index, (int, np.integer)) or index < 0 for index in indices):
            raise ValueError(f"{label} must contain non-negative integer indices")
        if len(set(indices)) != len(indices):
            raise ValueError(f"{label} must not contain duplicate indices")
    if set(selected) & set(frozen):
        raise ValueError("selected and frozen atom indices must be disjoint")
    masses = np.asarray(atoms.get_masses(), dtype=float)
    if masses.ndim != 1 or not np.isfinite(masses).all() or np.any(masses <= 0):
        raise ValueError("ASE Atoms must have finite positive atomic masses")
    if any(index >= len(masses) for index in selected + frozen):
        raise ValueError("atom index is outside the ASE Atoms object")

    try:
        from ase.vibrations import Vibrations
    except ImportError as exc:
        raise ImportError("ASE is optional; install chem-scitoolkit[chem]") from exc
    indices = selected if mode_scope == "adsorbate_subspace" else None
    vibrations = Vibrations(
        atoms,
        indices=indices,
        name=str(name),
        delta=float(delta),
        nfree=int(nfree),
    )
    vibrations.run()
    frequencies = np.asarray(
        vibrations.get_frequencies(method=method, direction=direction),
        dtype=complex,
    )
    # ASE returns frequencies in cm^-1; represent imaginary modes as
    # negative real wavenumbers so the thermochemistry policy can classify them.
    frequencies_cm1 = [
        float(value.real) if abs(float(value.imag)) < 1.0e-10 else -abs(float(value.imag))
        for value in frequencies
    ]
    constraints = [repr(item) for item in getattr(atoms, "constraints", [])]
    if cleanup:
        vibrations.clean()
    return {
        "frequencies_cm1": frequencies_cm1,
        "frequency_unit": "cm^-1",
        "mode_scope": mode_scope,
        "selected_atom_indices": selected,
        "frozen_atom_indices": frozen,
        "masses_amu": masses.tolist(),
        "constraint_metadata": {"ase_constraints": constraints},
        "vibration_engine": "ASE Vibrations finite differences",
        "delta_angstrom": float(delta),
        "nfree": int(nfree),
        "method": method,
        "direction": direction,
        "imaginary_mode_count": int(np.count_nonzero(np.asarray(frequencies_cm1) < 0)),
        "mode_scope_assumption": "The ASE calculator and attached Atoms constraints define the force model; the selected indices define the displaced subspace.",
    }
