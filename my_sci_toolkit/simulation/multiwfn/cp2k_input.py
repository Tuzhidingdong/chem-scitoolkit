"""Multiwfn-first CP2K input generation with AST-based, plan-bound configuration.

Multiwfn creates the initial input. chem-scitoolkit then applies only explicitly
approved CalculationPlan values using cp2k-input-tools' structured parser and
generator. The legacy CP2KInputBuilder is deliberately not used as a fallback.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

from my_sci_toolkit.simulation.multiwfn.runner import MultiwfnRunner, sha256_file


REQUIRED_CONFIG_KEYS = (
    "expected_multiwfn_version",
    "target_cp2k_version",
    "project_name",
    "print_level",
    "run_type",
    "cell",
    "cell_periodicity",
    "poisson_periodicity",
    "poisson_solver",
    "total_charge",
    "multiplicity",
    "uks",
    "xc_functional",
    "dispersion_model",
    "dispersion_reference_functional",
    "dispersion_parameter_file",
    "cutoff_ry",
    "rel_cutoff_ry",
    "scf_guess",
    "scf_method",
    "eps_scf",
    "max_scf",
    "ot_minimizer",
    "ot_preconditioner",
    "smearing",
    "mixing",
    "added_mos",
    "basis_file_name",
    "potential_file_name",
    "postprocessing",
)

ALLOWED_PERIODICITY = {"NONE", "X", "Y", "Z", "XY", "XZ", "YZ", "XYZ"}
POSTPROCESSING_OUTPUTS = {
    "BADER": {"E_DENSITY_CUBE"},
    "DENSITY_DIFFERENCE": {"E_DENSITY_CUBE"},
    "HIRSHFELD": {"MO_MOLDEN"},
    "ELF": {"MO_MOLDEN"},
    "ESP_SURFACE": {"MO_MOLDEN"},
    "PDOS": {"MO_MOLDEN"},
    "LDOS": {"MO_MOLDEN"},
    "COHP": {"MO_MOLDEN"},
    "COOP": {"MO_MOLDEN"},
    "IBSI": {"MO_MOLDEN"},
}
SUPPORTED_PRINT_SECTIONS = {
    "E_DENSITY_CUBE", "ELF_CUBE", "V_HARTREE_CUBE", "MO_MOLDEN", "PDOS", "HIRSHFELD"
}


def _result(status: str, message: str, **details: Any) -> Dict[str, Any]:
    return {"status": status, "message": message, **details}


def _finite_number(value: Any, name: str, *, positive: bool = False) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None
    if not math.isfinite(number) or (positive and number <= 0):
        raise ValueError(f"{name} must be finite" + (" and positive" if positive else ""))
    return number


def _single_line(value: Any, name: str, *, allow_none: bool = False) -> Optional[str]:
    if value is None and allow_none:
        return None
    if not isinstance(value, str) or not value.strip() or any(char in value for char in ("\n", "\r", "\x00")):
        raise ValueError(f"{name} must be a non-empty single-line string")
    return value.strip()


def _validate_configuration(
    config: Mapping[str, Any],
    kind_definitions: Mapping[str, Mapping[str, Any]],
    menu_commands: Sequence[str],
    atom_kind_labels: Optional[Sequence[str]],
) -> Optional[str]:
    missing = [key for key in REQUIRED_CONFIG_KEYS if key not in config]
    if missing:
        return "Approved CalculationPlan is missing explicit fields: " + ", ".join(missing)
    if not menu_commands or any(not isinstance(item, str) for item in menu_commands):
        return "menu_commands must contain the version-specific Multiwfn CP2K selections approved in the CalculationPlan"
    if not kind_definitions:
        return "kind_definitions must explicitly provide each CP2K KIND element, basis and pseudopotential"
    try:
        for key in ("expected_multiwfn_version", "target_cp2k_version", "project_name", "print_level",
                    "run_type", "basis_file_name", "potential_file_name", "scf_guess"):
            _single_line(config[key], key)
        if not str(config["expected_multiwfn_version"]).strip():
            return "expected_multiwfn_version is required for version-specific Multiwfn menu sequences"
        if str(config["run_type"]).upper() not in {"ENERGY", "ENERGY_FORCE", "GEO_OPT"}:
            return "run_type must be ENERGY, ENERGY_FORCE or GEO_OPT"
        if str(config["poisson_solver"]).upper() not in {"MT", "WAVELET", "ANALYTIC"}:
            return "poisson_solver must be explicitly MT, WAVELET or ANALYTIC"
        cell_periodicity = str(config["cell_periodicity"]).upper()
        poisson_periodicity = str(config["poisson_periodicity"]).upper()
        if cell_periodicity not in ALLOWED_PERIODICITY or poisson_periodicity not in ALLOWED_PERIODICITY:
            return "cell_periodicity and poisson_periodicity must be explicit CP2K periodicity values"
        if cell_periodicity == "NONE" and poisson_periodicity != "NONE":
            return "finite non-periodic systems require poisson_periodicity=NONE"
        cell = config["cell"]
        if not isinstance(cell, Mapping) or any(key not in cell for key in ("a", "b", "c", "alpha", "beta", "gamma")):
            return "cell must explicitly include a, b, c, alpha, beta and gamma"
        for axis in ("a", "b", "c"):
            _finite_number(cell[axis], f"cell.{axis}", positive=True)
        for angle in ("alpha", "beta", "gamma"):
            value = _finite_number(cell[angle], f"cell.{angle}", positive=True)
            if value >= 180:
                return f"cell.{angle} must be below 180 degrees"
        charge = config["total_charge"]
        multiplicity = config["multiplicity"]
        if isinstance(charge, bool) or int(charge) != charge:
            return "total_charge must be an explicit integer"
        if isinstance(multiplicity, bool) or int(multiplicity) != multiplicity or int(multiplicity) < 1:
            return "multiplicity must be an explicit positive integer"
        if not isinstance(config["uks"], bool):
            return "uks must be explicitly true or false"
        if int(multiplicity) > 1 and not config["uks"]:
            return "multiplicity > 1 requires UKS"
        method = str(config["scf_method"]).upper()
        if method not in {"OT", "DIAGONALIZATION"}:
            return "scf_method must be OT or DIAGONALIZATION"
        _finite_number(config["cutoff_ry"], "cutoff_ry", positive=True)
        _finite_number(config["rel_cutoff_ry"], "rel_cutoff_ry", positive=True)
        _finite_number(config["eps_scf"], "eps_scf", positive=True)
        if isinstance(config["max_scf"], bool) or int(config["max_scf"]) < 1:
            return "max_scf must be an explicit positive integer"
        if method == "OT":
            _single_line(config["ot_minimizer"], "ot_minimizer")
            _single_line(config["ot_preconditioner"], "ot_preconditioner")
            if config["smearing"] is not None or config["mixing"] is not None:
                return "OT cannot be combined with the supplied smearing/mixing configuration in this interface"
        else:
            if config["ot_minimizer"] is not None or config["ot_preconditioner"] is not None:
                return "ot_minimizer and ot_preconditioner must be null for DIAGONALIZATION"
            if config["smearing"] is not None:
                smear = config["smearing"]
                if not isinstance(smear, Mapping) or not {"method", "temperature_k"}.issubset(smear):
                    return "smearing requires explicit method and temperature_k"
                _single_line(smear["method"], "smearing.method")
                _finite_number(smear["temperature_k"], "smearing.temperature_k", positive=True)
            if config["mixing"] is not None:
                mixing = config["mixing"]
                if not isinstance(mixing, Mapping) or not {"method", "alpha", "n_buffer"}.issubset(mixing):
                    return "mixing requires explicit method, alpha and n_buffer"
                _single_line(mixing["method"], "mixing.method")
                alpha = _finite_number(mixing["alpha"], "mixing.alpha", positive=True)
                if alpha > 1 or int(mixing["n_buffer"]) < 1:
                    return "mixing.alpha must be <= 1 and mixing.n_buffer must be positive"
        if config["added_mos"] is not None and int(config["added_mos"]) < 0:
            return "added_mos must be null or a non-negative integer"
        _single_line(config["xc_functional"], "xc_functional")
        _single_line(config["dispersion_model"], "dispersion_model", allow_none=True)
        _single_line(config["dispersion_reference_functional"], "dispersion_reference_functional", allow_none=True)
        _single_line(config["dispersion_parameter_file"], "dispersion_parameter_file", allow_none=True)
        for label, definition in kind_definitions.items():
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]*", str(label)):
                return f"Invalid CP2K KIND label: {label!r}"
            if not isinstance(definition, Mapping):
                return f"KIND {label} definition must be a mapping"
            for field in ("element", "basis_set", "potential", "valence_electrons"):
                if field not in definition:
                    return f"KIND {label} is missing explicit {field}"
                if field == "valence_electrons":
                    value = _finite_number(definition[field], f"KIND {label}.valence_electrons", positive=True)
                    if not math.isclose(value, round(value), rel_tol=0, abs_tol=1e-8):
                        return f"KIND {label}.valence_electrons must be an integer pseudopotential valence"
                else:
                    _single_line(definition[field], f"KIND {label}.{field}")
        requested = config["postprocessing"]
        if requested is None:
            return "postprocessing must explicitly be a list (use [] for no requested post-processing)"
        if not isinstance(requested, (list, tuple)):
            return "postprocessing must be a list"
        unknown = sorted(set(str(item).upper() for item in requested) - set(POSTPROCESSING_OUTPUTS))
        if unknown:
            return "Unsupported postprocessing requirements: " + ", ".join(unknown)
        if atom_kind_labels is not None and (not isinstance(atom_kind_labels, (list, tuple)) or any(str(x) not in kind_definitions for x in atom_kind_labels)):
            return "atom_kind_labels must assign every atom to a declared KIND label"
    except (TypeError, ValueError) as exc:
        return str(exc)
    return None


def _section(parent: Dict[str, Any], name: str) -> Dict[str, Any]:
    key = "+" + name.upper()
    value = parent.get(key)
    if value is None:
        value = {}
        parent[key] = value
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError(f"Expected exactly one &{name} section, found {len(value)}")
        value = value[0]
    if not isinstance(value, dict):
        raise ValueError(f"Parsed &{name} section has an invalid AST representation")
    return value


def _replace_section(parent: Dict[str, Any], name: str, value: Any) -> None:
    parent["+" + name.upper()] = value


def _set_keyword(section: Dict[str, Any], name: str, value: Any) -> None:
    section[name.upper()] = value


def _atom_rows(coord_section: Dict[str, Any]) -> tuple[str, List[Any]]:
    for key in ("*", "DEFAULT_KEYWORD"):
        value = coord_section.get(key)
        if value is not None:
            if isinstance(value, list):
                return key, value
            return key, [value]
    raise ValueError("Multiwfn CP2K input contains no parseable &COORD atom rows")


def _element_symbol(value: str) -> str:
    match = re.match(r"^([A-Z][a-z]?)", str(value).strip())
    if not match:
        raise ValueError(f"Cannot identify chemical element from coordinate/KIND label {value!r}")
    return match.group(1)


def _assign_kind_labels(
    coord_section: Dict[str, Any],
    kind_definitions: Mapping[str, Mapping[str, Any]],
    atom_kind_labels: Optional[Sequence[str]],
) -> tuple[int, list[str]]:
    key, rows = _atom_rows(coord_section)
    if not rows:
        raise ValueError("The generated CP2K input contains an empty &COORD section")
    if atom_kind_labels is not None and len(atom_kind_labels) != len(rows):
        raise ValueError(f"atom_kind_labels has {len(atom_kind_labels)} entries but &COORD has {len(rows)} atoms")
    updated = []
    assigned_labels: list[str] = []
    for index, row in enumerate(rows):
        if isinstance(row, str):
            tokens = row.split()
            if len(tokens) < 4:
                raise ValueError(f"Malformed CP2K coordinate record at atom {index + 1}")
            current_label = tokens[0]
            chosen = str(atom_kind_labels[index]) if atom_kind_labels is not None else current_label
            actual_element = _element_symbol(current_label)
            if atom_kind_labels is None and chosen not in kind_definitions:
                element_candidates = [
                    label for label, definition in kind_definitions.items()
                    if _element_symbol(str(definition.get("element", ""))).casefold() == actual_element.casefold()
                ]
                if len(element_candidates) == 1:
                    chosen = element_candidates[0]
            if chosen not in kind_definitions:
                raise ValueError(
                    f"Coordinate label {current_label!r} has no exact KIND definition; "
                    "supply an explicit atom_kind_labels mapping"
                )
            declared_element = _element_symbol(str(kind_definitions[chosen]["element"]))
            if actual_element.casefold() != declared_element.casefold():
                raise ValueError(
                    f"Atom {index + 1} has element {actual_element}, but KIND {chosen} declares {declared_element}"
                )
            tokens[0] = chosen
            assigned_labels.append(chosen)
            updated.append(" ".join(tokens))
        elif isinstance(row, (list, tuple)) and len(row) >= 4:
            tokens = list(row)
            current_label = str(tokens[0])
            chosen = str(atom_kind_labels[index]) if atom_kind_labels is not None else current_label
            actual_element = _element_symbol(current_label)
            if atom_kind_labels is None and chosen not in kind_definitions:
                element_candidates = [
                    label for label, definition in kind_definitions.items()
                    if _element_symbol(str(definition.get("element", ""))).casefold() == actual_element.casefold()
                ]
                if len(element_candidates) == 1:
                    chosen = element_candidates[0]
            if chosen not in kind_definitions:
                raise ValueError(
                    f"Coordinate label {current_label!r} has no exact KIND definition; "
                    "supply an explicit atom_kind_labels mapping"
                )
            declared_element = _element_symbol(str(kind_definitions[chosen]["element"]))
            if actual_element.casefold() != declared_element.casefold():
                raise ValueError(
                    f"Atom {index + 1} has element {actual_element}, but KIND {chosen} declares {declared_element}"
                )
            tokens[0] = chosen
            assigned_labels.append(chosen)
            updated.append(tokens)
        else:
            raise ValueError(f"Unsupported parsed coordinate record at atom {index + 1}")
    coord_section[key] = updated
    return len(updated), assigned_labels


def _apply_config(
    tree: Dict[str, Any],
    config: Mapping[str, Any],
    kind_definitions: Mapping[str, Mapping[str, Any]],
    atom_kind_labels: Optional[Sequence[str]],
) -> Dict[str, Any]:
    global_section = _section(tree, "GLOBAL")
    _set_keyword(global_section, "PROJECT_NAME", config["project_name"])
    _set_keyword(global_section, "RUN_TYPE", str(config["run_type"]).upper())
    _set_keyword(global_section, "PRINT_LEVEL", config["print_level"])

    force_evals = tree.get("+FORCE_EVAL")
    if isinstance(force_evals, list):
        if len(force_evals) != 1:
            raise ValueError("Multiwfn must generate exactly one &FORCE_EVAL section for this workflow")
        force_eval = force_evals[0]
    elif isinstance(force_evals, dict):
        force_eval = force_evals
    else:
        raise ValueError("Multiwfn generated no &FORCE_EVAL section")

    dft = _section(force_eval, "DFT")
    _set_keyword(dft, "BASIS_SET_FILE_NAME", config["basis_file_name"])
    _set_keyword(dft, "POTENTIAL_FILE_NAME", config["potential_file_name"])
    _set_keyword(dft, "CHARGE", int(config["total_charge"]))
    _set_keyword(dft, "MULTIPLICITY", int(config["multiplicity"]))
    _set_keyword(dft, "UKS", bool(config["uks"]))

    mgrid = _section(dft, "MGRID")
    _set_keyword(mgrid, "CUTOFF", float(config["cutoff_ry"]))
    _set_keyword(mgrid, "REL_CUTOFF", float(config["rel_cutoff_ry"]))

    poisson = _section(dft, "POISSON")
    _set_keyword(poisson, "PERIODIC", str(config["poisson_periodicity"]).upper())
    _set_keyword(poisson, "POISSON_SOLVER", str(config["poisson_solver"]).upper())

    scf = _section(dft, "SCF")
    _set_keyword(scf, "SCF_GUESS", config["scf_guess"])
    _set_keyword(scf, "EPS_SCF", float(config["eps_scf"]))
    _set_keyword(scf, "MAX_SCF", int(config["max_scf"]))
    method = str(config["scf_method"]).upper()
    if method == "OT":
        scf.pop("+DIAGONALIZATION", None)
        _replace_section(scf, "OT", {
            "_": "T",
            "MINIMIZER": config["ot_minimizer"],
            "PRECONDITIONER": config["ot_preconditioner"],
        })
    else:
        scf.pop("+OT", None)
        _replace_section(scf, "DIAGONALIZATION", {"_": "T"})

    scf.pop("+SMEAR", None)
    if config["smearing"] is not None:
        smear = config["smearing"]
        _replace_section(scf, "SMEAR", {
            "_": "ON",
            "METHOD": str(smear["method"]).upper(),
            "ELECTRONIC_TEMPERATURE": float(smear["temperature_k"]),
        })
    scf.pop("+MIXING", None)
    if config["mixing"] is not None:
        mixing = config["mixing"]
        _replace_section(scf, "MIXING", {
            "_": "ON",
            "METHOD": str(mixing["method"]).upper(),
            "ALPHA": float(mixing["alpha"]),
            "NBUFFER": int(mixing["n_buffer"]),
        })
    if config["added_mos"] is None:
        scf.pop("ADDED_MOS", None)
    else:
        _set_keyword(scf, "ADDED_MOS", int(config["added_mos"]))

    xc = _section(dft, "XC")
    xc_functional = _section(xc, "XC_FUNCTIONAL")
    for key in list(xc_functional):
        if key.startswith("+"):
            xc_functional.pop(key, None)
    _replace_section(xc_functional, str(config["xc_functional"]).upper(), {})
    if config["dispersion_model"] is None:
        xc.pop("+VDW_POTENTIAL", None)
    else:
        pair = {"TYPE": config["dispersion_model"]}
        if config["dispersion_reference_functional"] is not None:
            pair["REFERENCE_FUNCTIONAL"] = config["dispersion_reference_functional"]
        if config["dispersion_parameter_file"] is not None:
            pair["PARAMETER_FILE_NAME"] = config["dispersion_parameter_file"]
        _replace_section(xc, "VDW_POTENTIAL", {
            "POTENTIAL_TYPE": "PAIR_POTENTIAL",
            "+PAIR_POTENTIAL": pair,
        })

    subsys = _section(force_eval, "SUBSYS")
    cell = _section(subsys, "CELL")
    cell_values = config["cell"]
    _set_keyword(cell, "ABC", [
        float(cell_values["a"]), float(cell_values["b"]), float(cell_values["c"])
    ])
    _set_keyword(cell, "ALPHA_BETA_GAMMA", [
        float(cell_values["alpha"]), float(cell_values["beta"]), float(cell_values["gamma"])
    ])
    _set_keyword(cell, "PERIODIC", str(config["cell_periodicity"]).upper())

    coord = _section(subsys, "COORD")
    atom_count, assigned_labels = _assign_kind_labels(coord, kind_definitions, atom_kind_labels)
    electron_count = sum(
        float(kind_definitions[label]["valence_electrons"]) for label in assigned_labels
    ) - int(config["total_charge"])
    multiplicity = int(config["multiplicity"])
    if (not math.isfinite(electron_count) or electron_count <= 0
            or not math.isclose(electron_count, round(electron_count), abs_tol=1e-8)):
        raise ValueError("valence electron count minus total_charge must be a positive integer")
    if (int(round(electron_count)) - (multiplicity - 1)) % 2 != 0:
        raise ValueError("KIND valence electron count / total_charge / multiplicity parity is inconsistent")
    kind_sections = []
    for label, definition in kind_definitions.items():
        kind_sections.append({
            "_": str(label),
            "ELEMENT": str(definition["element"]),
            "BASIS_SET": str(definition["basis_set"]),
            "POTENTIAL": str(definition["potential"]),
        })
    _replace_section(subsys, "KIND", kind_sections)

    print_section = _section(dft, "PRINT")
    for section in ("MO_CUBES", "E_DENSITY_CUBE", "ELF_CUBE", "V_HARTREE_CUBE", "MO_MOLDEN", "PDOS", "HIRSHFELD", "MULLIKEN"):
        print_section.pop("+" + section, None)
    requested = sorted(set(str(item).upper() for item in config["postprocessing"]))
    required = set()
    for item in requested:
        required.update(POSTPROCESSING_OUTPUTS[item])
    unknown_print = required - SUPPORTED_PRINT_SECTIONS
    if unknown_print:
        raise ValueError("No CP2K output configuration is defined for: " + ", ".join(sorted(unknown_print)))
    for section in sorted(required):
        # CP2K print sections use a print-level SECTION_PARAMETERS enum.
        # Set ON explicitly; a bare section can resolve to SILENT / not emit
        # the scientific output required by the downstream analysis.
        _replace_section(print_section, section, {"_": "ON"})
    return {
        "atom_count": atom_count,
        "assigned_atom_kind_labels": assigned_labels,
        "valence_electron_count_after_charge": electron_count,
        "kind_definitions": {
            label: {
                "element": str(value["element"]),
                "basis_set": str(value["basis_set"]),
                "potential": str(value["potential"]),
                "valence_electrons": float(value["valence_electrons"]),
            }
            for label, value in kind_definitions.items()
        },
        "requested_postprocessing": requested,
        "cp2k_print_sections": sorted(required),
        "cp2k_print_levels": {section: "ON" for section in sorted(required)},
    }


def _load_cp2k_tools():
    try:
        from cp2k_input_tools.generator import CP2KInputGenerator
        from cp2k_input_tools.parser import CP2KInputParser
        return CP2KInputParser, CP2KInputGenerator
    except ImportError:
        return None, None


def _parse_input(path: Path, parser_class: Any) -> Dict[str, Any]:
    parser = parser_class(key_trafo=str.upper)
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        tree = parser.parse(handle)
    if not isinstance(tree, dict):
        raise ValueError("cp2k-input-tools returned an invalid input AST")
    return tree


def _kind_coordinate_rows(subsys: Dict[str, Any]) -> list[Dict[str, Any]]:
    coord = _section(subsys, "COORD")
    _, rows = _atom_rows(coord)
    parsed = []
    for row in rows:
        if isinstance(row, str):
            tokens = row.split()
        elif isinstance(row, (list, tuple)):
            tokens = [str(item) for item in row]
        else:
            raise ValueError("Final coordinate AST contains an unsupported record")
        if len(tokens) < 4:
            raise ValueError("Final coordinate AST contains a malformed atom record")
        parsed.append({"_": tokens[0]})
    return parsed


def _coordinate_records(tree: Dict[str, Any]) -> list[tuple[str, tuple[float, float, float]]]:
    force_eval_raw = tree.get("+FORCE_EVAL")
    force_eval = force_eval_raw[0] if isinstance(force_eval_raw, list) and len(force_eval_raw) == 1 else force_eval_raw
    if not isinstance(force_eval, dict):
        raise ValueError("CP2K AST does not contain exactly one FORCE_EVAL")
    coord = _section(_section(force_eval, "SUBSYS"), "COORD")
    _, rows = _atom_rows(coord)
    records = []
    for row in rows:
        tokens = row.split() if isinstance(row, str) else [str(value) for value in row]
        if len(tokens) < 4:
            raise ValueError("CP2K coordinate row is incomplete")
        records.append((tokens[0], (float(tokens[1]), float(tokens[2]), float(tokens[3]))))
    if not records:
        raise ValueError("CP2K coordinate section is empty")
    return records


def _validate_final_ast(
    tree: Dict[str, Any],
    config: Mapping[str, Any],
    kind_definitions: Mapping[str, Mapping[str, Any]],
    expected_coordinates: Optional[Sequence[tuple[str, tuple[float, float, float]]]] = None,
) -> Dict[str, Any]:
    global_section = _section(tree, "GLOBAL")
    if str(global_section.get("PROJECT_NAME", "")) != str(config["project_name"]):
        raise ValueError("Final PROJECT differs from the approved CalculationPlan")
    if str(global_section.get("RUN_TYPE", "")).upper() != str(config["run_type"]).upper():
        raise ValueError("Final RUN_TYPE differs from the approved CalculationPlan")
    force_eval_raw = tree.get("+FORCE_EVAL")
    force_eval = force_eval_raw[0] if isinstance(force_eval_raw, list) and len(force_eval_raw) == 1 else force_eval_raw
    if not isinstance(force_eval, dict):
        raise ValueError("Final CP2K AST does not contain exactly one FORCE_EVAL")
    dft = _section(force_eval, "DFT")
    subsys = _section(force_eval, "SUBSYS")

    def _single_keyword_value(value: Any) -> Any:
        # cp2k-input-tools returns repeating CP2K keywords as one-item lists,
        # even when only one path is present in the generated input.
        if isinstance(value, (list, tuple)):
            return value[0] if len(value) == 1 else value
        return value

    actual_basis_file = _single_keyword_value(dft.get("BASIS_SET_FILE_NAME"))
    actual_potential_file = _single_keyword_value(dft.get("POTENTIAL_FILE_NAME"))
    if str(actual_basis_file) != str(config["basis_file_name"]):
        raise ValueError(f"Final BASIS_SET_FILE_NAME differs from the approved CalculationPlan: {actual_basis_file!r}")
    if str(actual_potential_file) != str(config["potential_file_name"]):
        raise ValueError(f"Final POTENTIAL_FILE_NAME differs from the approved CalculationPlan: {actual_potential_file!r}")
    if str(global_section.get("PRINT_LEVEL", "")).upper() != str(config["print_level"]).upper():
        raise ValueError("Final PRINT_LEVEL differs from the approved CalculationPlan")
    cell = _section(subsys, "CELL")
    poisson = _section(dft, "POISSON")
    scf = _section(dft, "SCF")
    xc = _section(dft, "XC")
    xc_functional = _section(xc, "XC_FUNCTIONAL")
    if str(cell.get("PERIODIC", "")).upper() != str(config["cell_periodicity"]).upper():
        raise ValueError("Final cell periodicity differs from the approved CalculationPlan")
    if str(poisson.get("PERIODIC", "")).upper() != str(config["poisson_periodicity"]).upper():
        raise ValueError("Final Poisson periodicity differs from the approved CalculationPlan")
    if str(poisson.get("POISSON_SOLVER", "")).upper() != str(config["poisson_solver"]).upper():
        raise ValueError("Final Poisson solver differs from the approved CalculationPlan")
    expected_cell = config["cell"]
    for keyword, values in (
        ("ABC", [expected_cell["a"], expected_cell["b"], expected_cell["c"]]),
        ("ALPHA_BETA_GAMMA", [expected_cell["alpha"], expected_cell["beta"], expected_cell["gamma"]]),
    ):
        actual = cell.get(keyword)
        if not isinstance(actual, (list, tuple)) or len(actual) != 3 or any(
            not math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-7)
            for a, b in zip(actual, values)
        ):
            raise ValueError(f"Final CELL {keyword} differs from the approved CalculationPlan")
    if int(dft.get("CHARGE", 10**9)) != int(config["total_charge"]):
        raise ValueError("Final CHARGE differs from the approved CalculationPlan")
    if int(dft.get("MULTIPLICITY", -1)) != int(config["multiplicity"]):
        raise ValueError("Final MULTIPLICITY differs from the approved CalculationPlan")
    if bool(dft.get("UKS", False)) != bool(config["uks"]):
        raise ValueError("Final UKS differs from the approved CalculationPlan")
    mgrid = _section(dft, "MGRID")
    for keyword in ("CUTOFF", "REL_CUTOFF"):
        if not math.isclose(float(mgrid.get(keyword, -1)), float(config["cutoff_ry"] if keyword == "CUTOFF" else config["rel_cutoff_ry"]), rel_tol=0, abs_tol=1e-8):
            raise ValueError(f"Final MGRID {keyword} differs from the approved CalculationPlan")
    actual_xc = {key[1:].upper() for key in xc_functional if key.startswith("+")}
    if actual_xc != {str(config["xc_functional"]).upper()}:
        raise ValueError("Final XC functional differs from the approved CalculationPlan")
    vdw = xc.get("+VDW_POTENTIAL")
    if config["dispersion_model"] is None:
        if vdw is not None:
            raise ValueError("Final input contains unapproved dispersion settings")
    else:
        if not isinstance(vdw, dict):
            raise ValueError("Final input is missing the approved dispersion section")
        pair = vdw.get("+PAIR_POTENTIAL")
        pair = pair[0] if isinstance(pair, list) and len(pair) == 1 else pair
        if not isinstance(pair, dict) or str(pair.get("TYPE", "")).upper() != str(config["dispersion_model"]).upper():
            raise ValueError("Final dispersion model differs from the approved CalculationPlan")
        if config["dispersion_reference_functional"] is not None and str(pair.get("REFERENCE_FUNCTIONAL", "")).upper() != str(config["dispersion_reference_functional"]).upper():
            raise ValueError("Final dispersion reference functional differs from the approved CalculationPlan")
        if config["dispersion_parameter_file"] is not None and str(pair.get("PARAMETER_FILE_NAME", "")) != str(config["dispersion_parameter_file"]):
            raise ValueError("Final dispersion parameter file differs from the approved CalculationPlan")
    if int(scf.get("MAX_SCF", -1)) != int(config["max_scf"]):
        raise ValueError("Final MAX_SCF differs from the approved CalculationPlan")
    if not math.isclose(float(scf.get("EPS_SCF", -1)), float(config["eps_scf"]), rel_tol=0, abs_tol=1e-14):
        raise ValueError("Final EPS_SCF differs from the approved CalculationPlan")
    method = str(config["scf_method"]).upper()
    if method == "OT":
        ot = scf.get("+OT")
        if not isinstance(ot, dict) or str(ot.get("_", "")).upper() not in {"T", "TRUE", "ON", ".TRUE."}:
            raise ValueError("Final SCF method differs from the approved OT configuration")
        if str(ot.get("MINIMIZER", "")).upper() != str(config["ot_minimizer"]).upper():
            raise ValueError("Final OT minimizer differs from the approved CalculationPlan")
        if str(ot.get("PRECONDITIONER", "")).upper() != str(config["ot_preconditioner"]).upper():
            raise ValueError("Final OT preconditioner differs from the approved CalculationPlan")
        if "+DIAGONALIZATION" in scf:
            raise ValueError("Final SCF contains unapproved DIAGONALIZATION")
    else:
        diagonalization = scf.get("+DIAGONALIZATION")
        if not isinstance(diagonalization, dict) or str(diagonalization.get("_", "")).upper() not in {"T", "TRUE", "ON", ".TRUE."}:
            raise ValueError("Final SCF does not contain the approved DIAGONALIZATION section")
        if "+OT" in scf:
            raise ValueError("Final SCF contains unapproved OT")
    smear = scf.get("+SMEAR")
    if config["smearing"] is None and smear is not None:
        raise ValueError("Final SCF contains unapproved smearing")
    if config["smearing"] is not None:
        if not isinstance(smear, dict) or str(smear.get("METHOD", "")).upper() != str(config["smearing"]["method"]).upper():
            raise ValueError("Final smearing method differs from the approved CalculationPlan")
        if not math.isclose(float(smear.get("ELECTRONIC_TEMPERATURE", -1)), float(config["smearing"]["temperature_k"]), rel_tol=0, abs_tol=1e-8):
            raise ValueError("Final smearing temperature differs from the approved CalculationPlan")
    mixing = scf.get("+MIXING")
    if config["mixing"] is None and mixing is not None:
        raise ValueError("Final SCF contains unapproved mixing")
    if config["mixing"] is not None:
        if not isinstance(mixing, dict) or str(mixing.get("METHOD", "")).upper() != str(config["mixing"]["method"]).upper():
            raise ValueError("Final mixing method differs from the approved CalculationPlan")
        if not math.isclose(float(mixing.get("ALPHA", -1)), float(config["mixing"]["alpha"]), rel_tol=0, abs_tol=1e-8):
            raise ValueError("Final mixing alpha differs from the approved CalculationPlan")
        if int(mixing.get("NBUFFER", -1)) != int(config["mixing"]["n_buffer"]):
            raise ValueError("Final mixing NBUFFER differs from the approved CalculationPlan")
    if config["added_mos"] is None and "ADDED_MOS" in scf:
        raise ValueError("Final SCF contains unapproved ADDED_MOS")
    if config["added_mos"] is not None and int(scf.get("ADDED_MOS", -1)) != int(config["added_mos"]):
        raise ValueError("Final ADDED_MOS differs from the approved CalculationPlan")
    kinds = subsys.get("+KIND")
    if not isinstance(kinds, list):
        raise ValueError("Final input must contain explicit repeated KIND sections")
    by_label = {str(item.get("_")): item for item in kinds if isinstance(item, dict)}
    if set(by_label) != set(kind_definitions):
        raise ValueError("Final KIND labels differ from the approved KIND definitions")
    final_coordinates = _coordinate_records(tree)
    assigned = {label for label, _ in final_coordinates}
    if assigned != set(kind_definitions):
        raise ValueError("Every configured KIND must be assigned to at least one coordinate, with no unconfigured coordinate labels")
    if expected_coordinates is not None:
        if len(final_coordinates) != len(expected_coordinates):
            raise ValueError("Final atom count differs from the raw Multiwfn-generated CP2K input")
        for index, ((expected_label, expected_xyz), (actual_label, actual_xyz)) in enumerate(zip(expected_coordinates, final_coordinates), 1):
            if any(not math.isclose(a, b, rel_tol=0, abs_tol=1e-9) for a, b in zip(expected_xyz, actual_xyz)):
                raise ValueError(f"AST serialization changed atom {index} coordinates")
            # KIND labels may be explicitly remapped by the approved plan; atom
            # order and coordinates, not the original label text, are immutable.
    for label, definition in kind_definitions.items():
        item = by_label[label]
        for field, key in (("element", "ELEMENT"), ("basis_set", "BASIS_SET"), ("potential", "POTENTIAL")):
            actual_value = item.get(key)
            if isinstance(actual_value, (list, tuple)):
                actual_value = actual_value[0] if len(actual_value) == 1 else actual_value
            if str(actual_value) != str(definition[field]):
                raise ValueError(f"Final KIND {label}.{field} differs from the approved value")
    print_section = dft.get("+PRINT", {})
    if not isinstance(print_section, dict):
        raise ValueError("Final DFT PRINT section is invalid")
    requested_sections = set()
    for task in (str(item).upper() for item in config["postprocessing"]):
        requested_sections.update(POSTPROCESSING_OUTPUTS[task])
    for section in SUPPORTED_PRINT_SECTIONS:
        has_section = "+" + section in print_section
        if has_section != (section in requested_sections):
            raise ValueError(f"Final CP2K print section {section} does not match the requested post-processing plan")
    return {
        "passed": True,
        "checks": [
            "CP2K syntax parsed by cp2k-input-tools",
            "cell and Poisson periodicity match CalculationPlan",
            "Poisson solver matches CalculationPlan",
            "EPS_SCF and MAX_SCF match CalculationPlan",
            "KIND labels, basis sets and pseudopotentials match CalculationPlan",
            "atom coordinates are assigned to all and only configured KIND labels",
            "cell lengths and angles match CalculationPlan",
            "charge, multiplicity, UKS, MGRID, SCF/OT/smearing/mixing and dispersion match CalculationPlan",
            "CP2K print sections match the requested post-processing outputs",
        ],
    }


def generate_cp2k_input_multiwfn(
    cif_path: str | Path,
    output_inp: str | Path,
    *,
    calculation_config: Mapping[str, Any],
    kind_definitions: Mapping[str, Mapping[str, Any]],
    menu_commands: Sequence[str],
    atom_kind_labels: Optional[Sequence[str]] = None,
    multiwfn_path: Optional[str | Path] = None,
    timeout_sec: int = 300,
    overwrite: bool = False,
) -> Dict[str, Any]:
    """Generate CP2K input using Multiwfn, then apply explicit config via CP2K AST.

    menu_commands are version-specific selections after the Multiwfn cp2k command
    and destination filename. They must be approved by the caller/CalculationPlan.
    No Multiwfn menu defaults and no legacy builder fallback are used.
    """
    source = Path(cif_path).expanduser().resolve()
    target = Path(output_inp).expanduser().resolve()
    if not source.is_file() or source.suffix.casefold() != ".cif":
        return _result("INPUT_INVALID", "cif_path must name an existing .cif file.", input_file=str(source))
    if target.suffix.casefold() != ".inp":
        return _result("INPUT_INVALID", "output_inp must use the .inp extension.", output_file=str(target))
    if target.exists() and not overwrite:
        return _result("INPUT_INVALID", "output_inp already exists; set overwrite=True to replace it.", output_file=str(target))
    validation_error = _validate_configuration(calculation_config, kind_definitions, menu_commands, atom_kind_labels)
    if validation_error:
        return _result("PARAMETER_NOT_CONFIGURED", validation_error, input_file=str(source), output_file=str(target))

    parser_class, generator_class = _load_cp2k_tools()
    if parser_class is None or generator_class is None:
        return _result(
            "UNSUPPORTED_WORKFLOW",
            'CP2K AST editing requires the optional dft extra: pip install "chem-scitoolkit[dft]".',
            input_file=str(source),
            input_sha256=sha256_file(source),
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    run_root = target.parent / f".{target.stem}.multiwfn"
    raw_name = f"{target.stem}.multiwfn.raw.inp"
    runner = MultiwfnRunner(multiwfn_path)
    commands = ["cp2k", raw_name, *[str(item) for item in menu_commands], "0"]
    run = runner.run_commands(
        source,
        commands,
        output_dir=run_root,
        timeout_sec=timeout_sec,
        expected_version=str(calculation_config["expected_multiwfn_version"]),
        expected_outputs=[raw_name],
        output_validators={raw_name: "cp2k_input"},
        workflow="cp2k-input-generation",
        effective_configuration={
            "expected_multiwfn_version": calculation_config["expected_multiwfn_version"],
            "target_cp2k_version": calculation_config["target_cp2k_version"],
            "calculation_config": dict(calculation_config),
            "kind_definitions": {key: dict(value) for key, value in kind_definitions.items()},
            "atom_kind_labels": list(atom_kind_labels) if atom_kind_labels is not None else None,
            "menu_commands": list(menu_commands),
        },
    )
    raw_path = Path(run.get("run_directory", run_root)) / raw_name
    result: Dict[str, Any] = {
        "status": run.get("status", "PROCESS_FAILED"),
        "message": run.get("message", "Multiwfn did not complete."),
        "tool": run,
        "input_files": [{"path": str(source), "sha256": sha256_file(source)}],
        "output_file": str(target),
        "target_cp2k_version": str(calculation_config["target_cp2k_version"]),
        "configuration": {
            "calculation": dict(calculation_config),
            "kind_definitions": {key: dict(value) for key, value in kind_definitions.items()},
            "atom_kind_labels": list(atom_kind_labels) if atom_kind_labels is not None else None,
            "menu_commands": list(menu_commands),
        },
    }
    if run.get("status") != "SUCCESS":
        result["raw_generated_input"] = str(raw_path) if raw_path.is_file() else None
        result["validation_report"] = {"passed": False, "reason": "Multiwfn generation did not produce a validated input."}
        return result

    observed_version = run.get("tool_version")
    expected_version = str(calculation_config["expected_multiwfn_version"]).casefold()
    if not observed_version:
        result.update({
            "status": "OUTPUT_INVALID",
            "message": "Multiwfn completed but its version banner could not be identified; menu compatibility cannot be asserted.",
            "validation_report": {"passed": False, "reason": "MULTIWFN_VERSION_UNIDENTIFIED"},
        })
        return result
    if expected_version not in str(observed_version).casefold():
        result.update({
            "status": "UNSUPPORTED_WORKFLOW",
            "message": f"Detected Multiwfn version {observed_version!r} does not match the configured menu version {calculation_config['expected_multiwfn_version']!r}.",
            "validation_report": {"passed": False, "reason": "MULTIWFN_VERSION_MISMATCH"},
        })
        return result

    raw_preserved = target.with_name(target.stem + ".multiwfn.raw.inp")
    if raw_preserved.exists() and not overwrite:
        result.update({"status": "INPUT_INVALID", "message": f"Raw Multiwfn artifact already exists: {raw_preserved}"})
        return result
    shutil.copy2(raw_path, raw_preserved)
    result["raw_generated_input"] = str(raw_preserved)
    result["input_files"].append({"path": str(raw_preserved), "sha256": sha256_file(raw_preserved)})

    try:
        tree = _parse_input(raw_preserved, parser_class)
        raw_coordinates = _coordinate_records(tree)
        applied = _apply_config(tree, calculation_config, kind_definitions, atom_kind_labels)
        generator = generator_class()
        temporary = target.with_name(target.name + ".tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            for line in generator.line_iter(tree):
                handle.write(str(line) + "\n")
        final_tree = _parse_input(temporary, parser_class)
        final_validation = _validate_final_ast(
            final_tree, calculation_config, kind_definitions,
            expected_coordinates=raw_coordinates,
        )
        temporary.replace(target)
    except Exception as exc:
        result.update({
            "status": "OUTPUT_INVALID",
            "message": f"Structured CP2K AST correction/validation failed: {type(exc).__name__}: {exc}",
            "validation_report": {"passed": False, "reason": f"{type(exc).__name__}: {exc}"},
        })
        return result

    report = {
        "status": "SUCCESS",
        "tool_name": "Multiwfn",
        "tool_version": observed_version,
        "source_cif": str(source),
        "source_cif_sha256": sha256_file(source),
        "raw_multiwfn_input": str(raw_preserved),
        "raw_multiwfn_input_sha256": sha256_file(raw_preserved),
        "final_cp2k_input": str(target),
        "final_cp2k_input_sha256": sha256_file(target),
        "target_cp2k_version": str(calculation_config["target_cp2k_version"]),
        "multiwfn_menu_sequence": list(commands),
        "multiwfn_version_probe": run.get("version_probe"),
        "multiwfn_run_record_path": run.get("run_record_path"),
        "multiwfn_run_record_sha256": run.get("run_record_sha256"),
        "multiwfn_returncode": run.get("returncode"),
        "approved_calculation_config": dict(calculation_config),
        "kind_definitions": {key: dict(value) for key, value in kind_definitions.items()},
        "atom_kind_labels": list(atom_kind_labels) if atom_kind_labels is not None else None,
        "applied_configuration": applied,
        "raw_atom_count": len(raw_coordinates),
        "final_atom_count": len(_coordinate_records(final_tree)),
        "atom_order_and_coordinates_preserved": True,
        "validation": final_validation,
        "note": "CP2K syntax was parsed with cp2k-input-tools; no CP2K executable or calculation was run.",
    }
    provenance_path = target.with_name(target.name + ".provenance.json")
    provenance_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result.update({
        "status": "SUCCESS",
        "message": "Multiwfn generated the raw CP2K input; approved values were applied through the CP2K AST and the final input reparsed.",
        "input_sha256": sha256_file(source),
        "raw_input_sha256": sha256_file(raw_preserved),
        "output_sha256": sha256_file(target),
        "provenance_path": str(provenance_path),
        "provenance_sha256": sha256_file(provenance_path),
        "validation_report": final_validation,
        "applied_configuration": applied,
    })
    return result
