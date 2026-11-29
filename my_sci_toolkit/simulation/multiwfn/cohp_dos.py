"""DOS/LDOS and fragment bonding workflows through Multiwfn."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from my_sci_toolkit.simulation.multiwfn.runner import MultiwfnRunner, bind_menu_commands, validate_wavefunction_file


_WAVEFUNCTION_EXTENSIONS = {".wfn", ".wfx", ".molden", ".fchk", ".fch", ".mwfn"}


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


def _validate_wavefunction_file(path: str | Path) -> Optional[Dict[str, Any]]:
    source = Path(path).expanduser()
    if not source.is_file() or source.is_symlink():
        return {"status": "INPUT_INVALID", "message": "A wavefunction-bearing regular file is required.", "input_file": str(source)}
    if source.suffix.casefold() not in _WAVEFUNCTION_EXTENSIONS:
        return {
            "status": "INPUT_INVALID",
            "message": f"{source.suffix!r} is not a supported wavefunction format; coordinates or a CIF alone are insufficient.",
            "input_file": str(source.resolve()),
        }
    valid, reason = validate_wavefunction_file(source)
    if not valid:
        return {
            "status": "INPUT_INVALID",
            "message": f"Wavefunction content failed {reason}.",
            "input_file": str(source.resolve()),
        }
    return None


def calculate_cohp_fragments(
    wfn_file: str | Path,
    fragment_1: str = "",
    fragment_2: str = "",
    energy_range: str = "",
    multiwfn_path: Optional[str | Path] = None,
    *,
    menu_commands: Optional[Sequence[str]] = None,
    expected_outputs: Optional[Sequence[str | Path]] = None,
    expected_multiwfn_version: Optional[str] = None,
    output_dir: Optional[str | Path] = None,
    timeout_sec: int = 300,
    bonding_method: str = "COHP",
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run a caller-approved version-specific COHP/COOP/IBSI workflow.

    The historic hard-coded menu sequence is not assumed compatible with every
    Multiwfn release. Until a sequence has been checked against the installed
    version, this function fails closed rather than sending stale menu indices.
    """
    invalid = _validate_wavefunction_file(wfn_file)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not str(fragment_1).strip() or not str(fragment_2).strip() or not str(energy_range).strip():
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "COHP/COOP/IBSI requires explicit fragment_1, fragment_2 and energy_range values.",
        }
    method = str(bonding_method).upper()
    if method not in {"COHP", "COOP", "IBSI"}:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "bonding_method must be COHP, COOP or IBSI."}
    if not expected_outputs:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_outputs is required to validate the bonding-analysis result."}
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required to bind the bonding menu profile to an installed release."}
    if not menu_commands:
        return {
            "status": "UNSUPPORTED_WORKFLOW",
            "message": "COHP/COOP/IBSI menu indices and output names are version-sensitive; supply a locally validated menu_commands profile and expected_outputs.",
        }
    bound_commands, missing = bind_menu_commands(
        menu_commands,
        {
            "fragment_1": fragment_1,
            "fragment_2": fragment_2,
            "energy_range": energy_range,
        },
    )
    if missing:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "The bonding menu profile must include {fragment_1}, {fragment_2} and {energy_range} placeholders.",
            "missing_menu_parameters": missing,
        }
    result = MultiwfnRunner(multiwfn_path).run_commands(
        input_file=wfn_file,
        commands=bound_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=expected_outputs,
        workflow="cohp-coop-fragments",
        effective_configuration={
            "fragment_1": fragment_1,
            "fragment_2": fragment_2,
            "energy_range": energy_range,
            "bonding_method": method,
            "expected_multiwfn_version": expected_multiwfn_version,
            "menu_commands": list(menu_commands),
        },
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = method.lower()
    return result


def calculate_ldos_atom(
    molden_file: str | Path,
    atom_index: int,
    multiwfn_path: Optional[str | Path] = None,
    *,
    menu_commands: Optional[Sequence[str]] = None,
    expected_outputs: Optional[Sequence[str | Path]] = None,
    expected_multiwfn_version: Optional[str] = None,
    output_dir: Optional[str | Path] = None,
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Calculate atom-projected LDOS from a wavefunction-bearing file.

    A caller must name the expected result file. The menu path follows the
    existing 10 -> 2 -> atom-component selection wrapper, but still needs a
    real-version integration check before being treated as production validated.
    """
    invalid = _validate_wavefunction_file(molden_file)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    try:
        parsed_atom_index = int(atom_index)
    except (TypeError, ValueError):
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "atom_index is a required one-based positive atom index."}
    if isinstance(atom_index, bool) or parsed_atom_index < 1:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "atom_index is a required one-based positive atom index."}
    if not expected_outputs:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_outputs is required so LDOS success is not inferred from the process return code."}
    if not expected_multiwfn_version:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "expected_multiwfn_version is required for the LDOS menu profile."}
    if not menu_commands:
        return {"status": "UNSUPPORTED_WORKFLOW", "message": "LDOS requires a menu sequence checked against the installed Multiwfn version."}
    bound_commands, missing = bind_menu_commands(
        menu_commands, {"atom_index": str(parsed_atom_index)}
    )
    if missing:
        return {
            "status": "PARAMETER_NOT_CONFIGURED",
            "message": "LDOS menu profile must contain the {atom_index} placeholder.",
            "missing_menu_parameters": missing,
        }
    result = MultiwfnRunner(multiwfn_path).run_commands(
        input_file=molden_file,
        commands=bound_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=expected_outputs,
        workflow="ldos-atom",
        effective_configuration={"atom_index": parsed_atom_index, "expected_multiwfn_version": expected_multiwfn_version, "menu_commands": list(menu_commands)},
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = "local_density_of_states"
    return result


def calculate_pdos(
    wavefunction_file: str | Path,
    *,
    menu_commands: Sequence[str],
    expected_outputs: Sequence[str | Path],
    expected_multiwfn_version: str,
    multiwfn_path: Optional[str | Path] = None,
    output_dir: Optional[str | Path] = None,
    timeout_sec: int = 300,
    source_cp2k_input: Optional[str | Path] = None,
    source_cp2k_output: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Run a configured PDOS workflow against a wavefunction file."""
    invalid = _validate_wavefunction_file(wavefunction_file)
    if invalid:
        return invalid
    if _source_provenance(source_cp2k_input, source_cp2k_output) is None:
        return _missing_source_provenance()
    if not menu_commands or not expected_outputs:
        return {"status": "PARAMETER_NOT_CONFIGURED", "message": "PDOS requires explicit menu_commands and expected_outputs."}
    result = MultiwfnRunner(multiwfn_path).run_commands(
        wavefunction_file,
        menu_commands,
        output_dir=output_dir,
        timeout_sec=timeout_sec,
        expected_version=expected_multiwfn_version,
        expected_outputs=expected_outputs,
        workflow="pdos",
        effective_configuration={"expected_multiwfn_version": expected_multiwfn_version, "menu_commands": list(menu_commands)},
        provenance_files=_source_provenance(source_cp2k_input, source_cp2k_output),
    )
    result["analysis_method"] = "projected_density_of_states"
    return result
