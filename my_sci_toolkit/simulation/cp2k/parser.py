"""CP2K output log, trajectory, and free energy parser."""

import re
import math
import warnings
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple, Mapping
import pandas as pd
import numpy as np
from my_sci_toolkit.simulation.base import BaseParser


class CP2KParser(BaseParser):
    """Parser for CP2K standard calculation logs (*.out, *.log)."""

    def get_final_energy(self) -> Optional[float]:
        """Extract final total energy in Hartree from CP2K log."""
        energy = None
        pattern = re.compile(r"ENERGY\|\s+Total FORCE_EVAL \( QS \) energy \(a\.u\.\):\s+([-\d\.]+)")
        with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = pattern.search(line)
                if m:
                    energy = float(m.group(1))
        return energy

    def is_converged(self) -> bool:
        """Check whether SCF and geometry optimization reached convergence criteria."""
        with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return "GEOMETRY OPTIMIZATION COMPLETED" in content or "SCF run converged" in content

    def parse_scf_cycles(self) -> List[float]:
        """Extract energy convergence trajectory per SCF iteration."""
        energies = []
        pattern = re.compile(r"^\s*\d+\s+[-]?[\d\.]+\s+[-]?[\d\.]+\s+([-\d\.]+)")
        with open(self.log_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    try:
                        energies.append(float(m.group(1)))
                    except ValueError:
                        pass
        return energies


def read_cp2k_colvar(colvar_log_path: str | Path) -> pd.DataFrame:
    """Parse CP2K metadynamics COLVAR trajectory file into a pandas DataFrame."""
    p = Path(colvar_log_path)
    if not p.exists():
        raise FileNotFoundError(f"COLVAR log not found: {p}")
    # CP2K colvar format: Step, Time [fs], CV1, CV2, ..., V_metadyn
    df = pd.read_csv(p, sep=r"\s+", comment="#", header=None, engine="python")
    return df


CP2K_ENERGY_COLUMNS = (
    "step",
    "time_fs",
    "kinetic_energy_au",
    "temperature_k",
    "potential_energy_au",
    "conserved_quantity_au",
    "used_time_s",
)


def read_cp2k_energy_file(ener_file_path: str | Path) -> pd.DataFrame:
    """Read all seven columns of a CP2K MD *.ener file into a named DataFrame.

    Columns and units are: step (dimensionless), time_fs, kinetic_energy_au,
    temperature_k, potential_energy_au, conserved_quantity_au, and used_time_s.
    The conserved quantity is ensemble-dependent; it is not a universally
    interchangeable label for the physical system's total energy. For NVE it
    can coincide with the system energy, while thermostatted ensembles include
    the corresponding extended-system contributions.

    CP2K writes the potential energy in column 5 and the conserved quantity in
    column 6 (one-based column numbers), as defined in md_energies.F.
    """
    p = Path(ener_file_path)
    if not p.exists():
        raise FileNotFoundError(f"Energy file not found: {p}")
    df = pd.read_csv(p, sep=r"\s+", comment="#", header=None, engine="python")
    if df.shape[1] != len(CP2K_ENERGY_COLUMNS):
        raise ValueError(
            "Expected a CP2K MD .ener file with exactly 7 data columns "
            f"(step, time, kinetic, temperature, potential, conserved quantity, used time); "
            f"found {df.shape[1]} columns in {p}"
        )
    df.columns = CP2K_ENERGY_COLUMNS
    return df


def read_cp2k_energy_trajectory(ener_file_path: str | Path) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read the legacy CP2K *.ener tuple as (time_ps, temperature_k, conserved_quantity_au).

    Compatibility is intentional: the third array retains its original
    positional meaning and values from zero-based column 5, CP2K's
    Cons Qty[a.u.] field. It is an ensemble-dependent conserved quantity,
    not universally the physical-system total energy. Use
    read_cp2k_energy_file() for all seven explicitly named fields.
    """
    p = Path(ener_file_path)
    if not p.exists():
        raise FileNotFoundError(f"Energy file not found: {p}")
    df = pd.read_csv(p, sep=r"\s+", comment="#", header=None, engine="python")
    time_ps = df.iloc[:, 1].to_numpy(dtype=float) / 1000.0
    temp_k = df.iloc[:, 3].to_numpy(dtype=float)
    conserved_quantity_au = df.iloc[:, 5].to_numpy(dtype=float)
    return time_ps, temp_k, conserved_quantity_au


def parse_cp2k_hirshfeld_charges(log_path: str | Path) -> pd.DataFrame:
    """Parse Hirshfeld charges and spin moments from CP2K output log file.
    
    Parameters
    ----------
    log_path : str or Path
        Path to CP2K *.out or *.log file.

    Returns
    -------
    pd.DataFrame
        DataFrame with columns ['atom_id', 'element', 'kind', 'ref_charge', 
        'pop_alpha', 'pop_beta', 'spin_moment', 'net_charge'].
    """
    p = Path(log_path)
    if not p.exists():
        raise FileNotFoundError(f"Log file not found: {p}")

    records = []
    in_hirshfeld_block = False
    pattern = re.compile(r"^\s*(\d+)\s+([A-Za-z]+)\s+(\d+)\s+([-\d\.]+)\s+([-\d\.]+)\s+([-\d\.]+)\s+([-\d\.]+)\s+([-\d\.]+)")

    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if "Hirshfeld Charges" in line:
                in_hirshfeld_block = True
                continue
            if in_hirshfeld_block:
                if "Total Charge" in line or "ENERGY|" in line:
                    in_hirshfeld_block = False
                    continue
                m = pattern.match(line)
                if m:
                    records.append({
                        "atom_id": int(m.group(1)),
                        "element": m.group(2),
                        "kind": int(m.group(3)),
                        "ref_charge": float(m.group(4)),
                        "pop_alpha": float(m.group(5)),
                        "pop_beta": float(m.group(6)),
                        "spin_moment": float(m.group(7)),
                        "net_charge": float(m.group(8)),
                    })
    return pd.DataFrame(records)


def load_bader_charges(
    charges_path: str | Path,
    *,
    valence_electrons: Optional[Mapping[str, float]] = None,
) -> pd.DataFrame:
    """Load Bader results from CSV, JSON or a native Multiwfn text output.

    JSON atom_charges are net charges, not electron populations. Population
    values are exposed only when explicitly present or derived from an explicit
    element-to-valence-electron mapping.
    """
    p = Path(charges_path)
    if p.is_dir():
        csv_file = p / "bader_charges.csv"
        json_file = p / "baderkit_results.json"
        if csv_file.exists():
            p = csv_file
        elif json_file.exists():
            p = json_file
        else:
            raise FileNotFoundError(f"No Bader charge file found in {p}")

    if p.suffix.lower() == ".csv":
        frame = pd.read_csv(p)
    elif p.suffix.lower() == ".json":
        import json
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        atom_results = data.get("atom_results", {})
        charges = atom_results.get("atom_charges", [])
        populations = atom_results.get("atom_populations")
        elements = atom_results.get("elements")
        frame = pd.DataFrame({
            "atom_id": list(range(1, len(charges) + 1)),
            "bader_net_charge": charges,
        })
        if elements is not None:
            if len(elements) != len(charges):
                raise ValueError("Bader JSON element count does not match atom_charges")
            frame["element"] = elements
        if populations is not None:
            if len(populations) != len(charges):
                raise ValueError("Bader JSON population count does not match atom_charges")
            frame["bader_population"] = populations
        frame.attrs["charge_convention"] = "bader_net_charge; population only when explicitly supplied"
    elif p.suffix.lower() in {".out", ".log", ".txt"}:
        return parse_multiwfn_bader_output(
            p.read_text(encoding="utf-8", errors="replace"),
            valence_electrons=valence_electrons,
        )
    else:
        raise ValueError(f"Unsupported file format: {p.suffix}")

    if valence_electrons is not None and "bader_net_charge" in frame and "element" in frame:
        if "bader_population" not in frame:
            populations, valences = [], []
            charges = pd.to_numeric(frame["bader_net_charge"], errors="raise")
            for element, charge in zip(frame["element"].astype(str), charges):
                if element not in valence_electrons:
                    raise ValueError(f"missing explicit valence-electron count for element {element!r}")
                valence = float(valence_electrons[element])
                if not np.isfinite(valence) or valence < 0:
                    raise ValueError(f"invalid valence-electron count for element {element!r}")
                valences.append(valence)
                populations.append(valence - float(charge))
            frame["valence_electrons"] = valences
            frame["bader_population"] = populations
    return frame


def calibrate_bader_from_hirshfeld(
    hirshfeld_df: pd.DataFrame,
    atom_valences: Dict[str, float],
    scaling_factors: Optional[Dict[str, float]] = None,
) -> pd.DataFrame:
    """Deprecated compatibility wrapper for an approximate Hirshfeld estimate.

    This function never computes Bader charges. Explicit per-element valence
    counts and positive scaling factors are mandatory; no default calibration
    or charge-neutrality correction is applied.
    """
    warnings.warn(
        "calibrate_bader_from_hirshfeld is deprecated: it is an approximate calibrated Hirshfeld "
        "estimate, not a true Bader calculation. Use estimate_hirshfeld_charges for new work.",
        DeprecationWarning,
        stacklevel=2,
    )
    from my_sci_toolkit.simulation.cp2k.dft_workflows import estimate_hirshfeld_charges

    estimated = estimate_hirshfeld_charges(
        hirshfeld_df,
        valence_electrons=atom_valences,
        scaling_factors=scaling_factors,
    )
    result = hirshfeld_df.copy()
    result["valence_electrons"] = [
        float(atom_valences[str(element)]) for element in result["element"]
    ]
    result["bader_population"] = estimated["estimated_hirshfeld_population"].to_numpy()
    result["bader_net_charge"] = estimated["estimated_hirshfeld_net_charge"].to_numpy()
    result["charge_method"] = "legacy_approximate_calibrated_hirshfeld_not_true_bader"
    return result


def parse_multiwfn_bader_output(
    stdout: str,
    *,
    valence_electrons: Optional[Mapping[str, float]] = None,
) -> pd.DataFrame:
    """Parse Multiwfn's normalized AIM/Bader atomic charge and volume table.

    Multiwfn reports a net atomic charge q. If explicit valence electron counts
    are provided, the electron population is N = Z_val - q. No charge
    redistribution or neutrality correction is performed.
    """
    if not isinstance(stdout, str) or "atomic charges after normalization and atomic volumes" not in stdout.lower():
        raise ValueError("Multiwfn output lacks the normalized atomic charge/volume table")
    number = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?"
    row_pattern = re.compile(
        rf"^\s*(\d+)\s*\(\s*([A-Za-z]{{1,3}})\s*\)\s*"
        rf"Charge\s*:\s*({number})\s+Volume\s*:\s*({number})\s+Bohr\^3\s*$",
        re.IGNORECASE,
    )
    norm_match = re.search(
        rf"Normalization factor of the integral of electron density is\s*({number})",
        stdout, re.IGNORECASE,
    )
    normalization = None if norm_match is None else float(norm_match.group(1).replace("D", "E").replace("d", "e"))
    rows = []
    in_table = False
    for line in stdout.splitlines():
        if "atomic charges after normalization and atomic volumes" in line.lower():
            in_table = True
            continue
        if not in_table:
            continue
        match = row_pattern.match(line)
        if match is None:
            if rows and line.strip() and not re.match(r"^\s*(?:[-=]+|Atom\b)", line, re.IGNORECASE):
                break
            continue
        atom_id = int(match.group(1))
        element = match.group(2).capitalize()
        charge = float(match.group(3).replace("D", "E").replace("d", "e"))
        volume = float(match.group(4).replace("D", "E").replace("d", "e"))
        if atom_id < 1 or not math.isfinite(charge) or not math.isfinite(volume) or volume < 0:
            raise ValueError("Multiwfn Bader table contains invalid atom IDs, charges or basin volumes")
        rows.append((atom_id, element, charge, volume))
    if not rows:
        raise ValueError("Multiwfn output contains no parseable normalized AIM/Bader atom rows")
    atom_ids = [row[0] for row in rows]
    if len(set(atom_ids)) != len(atom_ids) or atom_ids != list(range(1, len(rows) + 1)):
        raise ValueError("Multiwfn Bader atom IDs must be unique and in input atom order")
    result = pd.DataFrame(rows, columns=["atom_id", "element", "bader_net_charge", "bader_volume_bohr3"])
    result["charge_method"] = "true_multiwfn_density_basin"
    result.attrs["charge_convention"] = "bader_net_charge = valence_electrons - bader_population"
    result.attrs["normalization_factor"] = normalization
    result.attrs["population_available"] = False
    if valence_electrons is not None:
        populations, valences = [], []
        for element, charge in zip(result["element"], result["bader_net_charge"]):
            if element not in valence_electrons:
                raise ValueError(f"missing explicit valence-electron count for element {element!r}")
            valence = float(valence_electrons[element])
            if not math.isfinite(valence) or valence < 0:
                raise ValueError(f"invalid valence-electron count for element {element!r}")
            valences.append(valence)
            populations.append(valence - float(charge))
        result["valence_electrons"] = valences
        result["bader_population"] = populations
        result.attrs["population_available"] = True
    return result
