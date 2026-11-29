"""Bader charge, ESP electrostatic potential, and ELF analysis via Multiwfn."""

from pathlib import Path
from typing import Dict, Any, Optional
from my_sci_toolkit.simulation.multiwfn.runner import MultiwfnRunner
from my_sci_toolkit.simulation.cp2k.parser import parse_multiwfn_bader_output


def run_bader_charge_analysis(
    cube_file: str | Path,
    multiwfn_path: Optional[str | Path] = None,
    *,
    grid_quality: int = 3,
    valence_electrons: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Run Multiwfn AIM/Bader basin integration and parse its atomic charge table.

    Grid quality is 1 (low), 2 (medium), or 3 (high). A run is accepted only
    when Multiwfn returns its normalized atomic charge/volume table; raw stdout
    remains in the returned mapping for provenance.
    """
    if grid_quality not in {1, 2, 3}:
        raise ValueError("grid_quality must be 1, 2 or 3")
    runner = MultiwfnRunner(multiwfn_path)
    # Menu path: 17 basin analysis -> 1 generate basins -> 1 electron density
    # -> grid quality -> 7 mixed-grid AIM integration -> 3 approximate boundary
    # refinement -> 1 electron-density integration -> 0 return.
    commands = ["17", "1", "1", str(grid_quality), "7", "2", "1", "0"]
    result = runner.run_commands(input_file=cube_file, commands=commands)
    if result.get("status") != "success":
        return result
    if result.get("returncode") != 0:
        return {**result, "status": "error", "message": "Multiwfn exited with a non-zero return code"}
    try:
        parsed = parse_multiwfn_bader_output(
            str(result.get("stdout", "")), valence_electrons=valence_electrons
        )
    except (TypeError, ValueError) as exc:
        return {**result, "status": "parse_error", "message": str(exc)}
    return {
        **result,
        "analysis": "true_multiwfn_density_basin",
        "bader_results": parsed,
    }

def run_esp_surface_analysis(
    wfn_or_fchk: str | Path,
    multiwfn_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Automate electrostatic potential (ESP) mapped on vdW surface."""
    runner = MultiwfnRunner(multiwfn_path)
    # Menu commands for quantitative molecular surface analysis: 12 -> 0
    commands = [
        "12",  # Quantitative surface analysis
        "0",   # Start analysis with default 0.001 a.u. isodensity
    ]
    return runner.run_commands(input_file=wfn_or_fchk, commands=commands)


def generate_elf_grid(
    fchk_file: str | Path,
    grid_quality: int = 2,  # 1: Low, 2: Medium, 3: High
    multiwfn_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Generate Electron Localization Function (ELF) 3D cube file."""
    runner = MultiwfnRunner(multiwfn_path)
    # Menu 5 -> 9 (ELF) -> grid quality
    commands = [
        "5",   # Output and calculate grid data
        "9",   # Electron Localization Function (ELF)
        str(grid_quality),
        "2",   # Export to cube file
    ]
    return runner.run_commands(input_file=fchk_file, commands=commands)
