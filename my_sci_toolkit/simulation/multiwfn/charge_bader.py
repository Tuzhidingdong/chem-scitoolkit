"""Density-basin, electrostatic-potential and ELF workflows through Multiwfn.

These wrappers validate the input data class and declared output contract. A
successful process is not promoted to a parsed/validated scientific result unless
the corresponding result file or explicit console report passed validation.
"""
from __future__ import annotations

from pathlib import Path
import math
from typing import Any, Dict, Mapping, Optional, Sequence

from my_sci_toolkit.simulation.multiwfn.runner import (
    MultiwfnRunner,
    validate_scalar_density_cube,
    validate_wavefunction_file,
    bind_menu_commands,
)
from my_sci_toolkit.simulation.cp2k.parser import parse_multiwfn_bader_output
from my_sci_toolkit.simulation.cp2k.dft_workflows import validate_bader_true_results


_WAVEFUNCTION_EXTENSIONS = {".wfn", ".wfx", ".molden", ".fchk", ".fch", ".mwfn"}
_CUBE_EXTENSIONS = {".cube", ".cub"}


def _source_provenance(
    cp2k_input_file: Optional[str | Path],
    cp2k_output_file: Optional[str | Path],
) -> Optional[Dict[str, str | Path]]:
    if cp2k_input_file is None or cp2k_output_file is None:
        return None
    return {
        "original_cp2k_input": cp2k_input_file,
        "original_cp2k_output": cp2k_output_file,
    }


def _missing_source_provenance() -> Dict[str, Any]:
    return {
        "status": "PARAMETER_NOT_CONFIGURED",
        "message": "Both source_cp2k_input and source_cp2k_output are required for reproducible post-processing provenance.",
    }


def _input_error(path: str | Path, accepted: set[str]) -> Optional[Dict[str, Any]]:
    source = Path(path).expanduser()
    if not source.is_file() or source.is_symlink():
        return {"status": "INPUT_INVALID", "message": "Analysis input must be an existing regular file.", "input_file": str(source)}
    suffix = source.suffix.casefold()
    if suffix not in accepted:
        return {
            "status": "INPUT_INVALID",
            "message": f"Input type {source.suffix!r} is not supported for this workflow; accepted: {', '.join(sorted(accepted))}.",
            "input_file": str(source.resolve()),
        }
    valid, reason = (
        validate_scalar_density_cube(source)
        if suffix in _CUBE_EXTENSIONS
        else validate_wavefunction_file(source)
    )
    if not valid:
        return {
            "status": "INPUT_INVALID",
            "message": f"Input content failed {reason}.",
            "input_file": str(source.resolve()),
        }
    return None


def run_bader_charge_analysis(
    cube_file: str | Path,
    multiwfn_path: Optional[str | Path] = None,
    *,
    menu_commands: Optional[Sequence[str]] = None,
    expected_multiwfn_version: Optional[str] = None,
    density_kind: Optional[str] = None,
    grid_quality: Optional[int] = None,
    valence_electrons: Optional[Mapping[str, float]] = None,
    expected_atoms: Optional[Sequence[tuple[int, str]]] = None,
    expected_electron_count: Optional[float] = None,
    expected_total_charge: Optional[float] = None,
    population_tolerance: float = 1.0e-3,
    charge_tolerance: Optional[float] = None,
    output_dir: Optional[str | Path] = None,
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run genuine density-basin (QTAIM/Bader) integration from an electron-density cube.

    Multiwfn's normalized atom charge/volume table is parsed and converted to
    electron populations only with explicit element valences. The ordered atom
    table is then validated against the input structure and expected electron
    count. No Hirshfeld estimate or residual-charge redistribution is used.
    """
    invalid = _input_error(cube_file, _CUBE_EXTENSIONS)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required to bind the Bader menu profile to an installed release."}
    if density_kind not in {"electron_density", "total_electron_density", "valence_electron_density"}:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "Set density_kind explicitly to identify the cube as an electron-density field; a Cube header cannot establish field semantics.",
            "analysis_method": "true_bader_density_basin",
        }
    if grid_quality not in {1, 2, 3}:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "grid_quality must be explicitly 1 (low), 2 (medium) or 3 (high)."}
    if not valence_electrons or not expected_atoms or expected_electron_count is None:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "Bader validation requires explicit valence_electrons, ordered expected_atoms and expected_electron_count.",
        }
    if not menu_commands:
        return {
            "status": "UNSUPPORTED_WORKFLOW",
            "message": "The Bader menu path must be supplied from a profile checked against the installed Multiwfn version; no unverified menu indices are assumed.",
            "analysis_method": "true_bader_density_basin",
        }
    bound_commands, missing = bind_menu_commands(
        menu_commands, {"grid_quality": str(int(grid_quality))}
    )
    if missing:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "Bader menu profile must contain the {grid_quality} placeholder.",
            "missing_menu_parameters": missing,
        }
    runner = MultiwfnRunner(multiwfn_path)
    result = runner.run_commands(
        input_file=cube_file,
        commands=bound_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        stdout_is_result=True,
        success_markers=["atomic charges after normalization and atomic volumes"],
        workflow="bader-density-basin",
        effective_configuration={
            "method": "QTAIM density-basin integration",
            "density_kind": density_kind,
            "grid_quality": grid_quality,
            "valence_electrons": dict(valence_electrons),
            "expected_atoms": [(int(atom_id), str(element)) for atom_id, element in expected_atoms],
            "expected_electron_count": float(expected_electron_count),
            "expected_total_charge": expected_total_charge,
            "population_tolerance": float(population_tolerance),
            "charge_tolerance": charge_tolerance,
            "expected_multiwfn_version": expected_multiwfn_version,
            "menu_commands_template": list(menu_commands),
            "menu_commands": bound_commands,
        },
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    if result.get("status") != "SUCCESS":
        return {
            **result,
            "analysis": "true_multiwfn_density_basin",
            "analysis_method": "true_bader_density_basin",
        }
    try:
        parsed = parse_multiwfn_bader_output(
            str(result.get("stdout", "")),
            valence_electrons=valence_electrons,
        )
        if not bool(parsed.attrs.get("population_available")):
            raise ValueError("Multiwfn Bader populations were not derived from explicit valence-electron counts")
        validation = validate_bader_true_results(
            parsed,
            expected_atoms=expected_atoms,
            expected_electron_count=float(expected_electron_count),
            tolerance=float(population_tolerance),
            expected_total_charge=expected_total_charge,
            charge_tolerance=charge_tolerance,
        )
    except (TypeError, ValueError) as exc:
        return {
            **result,
            "status": "OUTPUT_INVALID",
            "message": f"Multiwfn Bader output could not be parsed/validated: {exc}",
            "analysis": "true_multiwfn_density_basin",
            "analysis_method": "true_bader_density_basin",
            "result_representation": "raw_console_report_preserved_parsed_results_rejected",
        }
    return {
        **result,
        "status": "SUCCESS" if validation.get("passed") else "OUTPUT_INVALID",
        "message": "True Multiwfn density-basin output parsed and atom-order/electron/charge checks passed." if validation.get("passed") else "True Multiwfn density-basin output parsed but failed population/charge validation.",
        "analysis": "true_multiwfn_density_basin",
        "analysis_method": "true_bader_density_basin",
        "bader_results": parsed,
        "bader_validation": validation,
        "result_representation": "parsed_multiwfn_density_basin_charge_and_population_table",
    }


def run_hirshfeld_charge_analysis(
    wavefunction_file: str | Path,
    *,
    menu_commands: Sequence[str],
    expected_outputs: Sequence[str | Path],
    expected_multiwfn_version: Optional[str] = None,
    multiwfn_path: Optional[str | Path] = None,
    output_dir: Optional[str | Path] = None,
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run a user-approved, version-specific Hirshfeld menu profile.

    The menu path and result filename must be supplied from the local validated
    Multiwfn version profile. The function never labels this result as Bader.
    """
    invalid = _input_error(wavefunction_file, _WAVEFUNCTION_EXTENSIONS)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required for the Hirshfeld menu profile."}
    if not menu_commands or not expected_outputs:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "Hirshfeld analysis requires an approved version-specific menu_commands sequence and expected_outputs.",
        }
    result = MultiwfnRunner(multiwfn_path).run_commands(
        wavefunction_file,
        menu_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=expected_outputs,
        workflow="hirshfeld-charge",
        effective_configuration={"method": "Hirshfeld population analysis", "expected_multiwfn_version": expected_multiwfn_version, "menu_commands": list(menu_commands)},
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = "hirshfeld"
    result["must_not_be_interpreted_as"] = "true_bader_density_basin"
    return result


def run_esp_surface_analysis(
    wfn_or_fchk: str | Path,
    multiwfn_path: Optional[str | Path] = None,
    *,
    menu_commands: Optional[Sequence[str]] = None,
    expected_multiwfn_version: Optional[str] = None,
    surface_isodensity: Optional[float] = None,
    output_dir: Optional[str | Path] = None,
    output_name: str = "surf.cub",
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Export Multiwfn electrostatic potential mapped on the molecular surface."""
    invalid = _input_error(wfn_or_fchk, _WAVEFUNCTION_EXTENSIONS)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required for the ESP menu profile."}
    if Path(output_name).name != output_name or not output_name.casefold().endswith((".cube", ".cub")):
        return {"status": "INPUT_INVALID", "message": "output_name must be a cube filename without a directory component."}
    try:
        isodensity_value = float(surface_isodensity)
    except (TypeError, ValueError):
        isodensity_value = float("nan")
    if surface_isodensity is None or not math.isfinite(isodensity_value) or isodensity_value <= 0:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "surface_isodensity must be an explicit positive value in atomic units."}
    if not menu_commands:
        return {"status": "UNSUPPORTED_WORKFLOW", "message": "Supply the installed-version ESP menu profile; the legacy indices are not assumed."}
    bound_commands, missing = bind_menu_commands(
        menu_commands, {"surface_isodensity": format(isodensity_value, ".12g")}
    )
    if missing:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "ESP menu profile must contain the {surface_isodensity} placeholder.",
            "missing_menu_parameters": missing,
        }
    result = MultiwfnRunner(multiwfn_path).run_commands(
        input_file=wfn_or_fchk,
        commands=bound_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=[output_name],
        output_validators={output_name: "cube"},
        workflow="esp-surface",
        effective_configuration={"export": output_name, "surface_isodensity_au": isodensity_value, "menu_commands": list(menu_commands)},
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = "electrostatic_potential_on_surface"
    result["visual_interpretation"] = "not performed by this wrapper"
    return result


def generate_elf_grid(
    fchk_file: str | Path,
    grid_quality: int = 2,
    multiwfn_path: Optional[str | Path] = None,
    *,
    menu_commands: Optional[Sequence[str]] = None,
    expected_multiwfn_version: Optional[str] = None,
    output_dir: Optional[str | Path] = None,
    output_name: str = "ELF.cub",
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Generate an ELF scalar cube from a wavefunction-bearing file."""
    invalid = _input_error(fchk_file, _WAVEFUNCTION_EXTENSIONS)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required for the ELF menu profile."}
    if isinstance(grid_quality, bool) or grid_quality not in {1, 2, 3}:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "grid_quality must be explicitly 1 (low), 2 (medium) or 3 (high)."}
    if Path(output_name).name != output_name or not output_name.casefold().endswith((".cube", ".cub")):
        return {"status": "INPUT_INVALID", "message": "output_name must be a cube filename without a directory component."}
    if not menu_commands:
        return {"status": "UNSUPPORTED_WORKFLOW", "message": "Supply the installed-version ELF menu profile; the legacy indices are not assumed."}
    bound_commands, missing = bind_menu_commands(
        menu_commands, {"grid_quality": str(int(grid_quality))}
    )
    if missing:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "ELF menu profile must contain the {grid_quality} placeholder.",
            "missing_menu_parameters": missing,
        }
    result = MultiwfnRunner(multiwfn_path).run_commands(
        input_file=fchk_file,
        commands=bound_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=[output_name],
        output_validators={output_name: "cube"},
        workflow="elf-grid",
        effective_configuration={"grid_quality": grid_quality, "export": output_name, "expected_multiwfn_version": expected_multiwfn_version, "menu_commands": list(menu_commands)},
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = "electron_localization_function"
    return result
