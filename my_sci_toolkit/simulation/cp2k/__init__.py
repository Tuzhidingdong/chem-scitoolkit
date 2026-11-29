"""CP2K quantum chemistry and molecular dynamics package.

The preferred new CIF -> CP2K input workflow is
generate_cp2k_input_multiwfn(). CP2KInputBuilder remains available for
compatibility and explicit alternative use.
"""

from my_sci_toolkit.simulation.cp2k.builder import (
    CP2KInputBuilder,
    build_cp2k_from_cif,
    parse_cif_basic,
)
from my_sci_toolkit.simulation.multiwfn.cp2k_input import generate_cp2k_input_multiwfn
from my_sci_toolkit.simulation.cp2k.colvars import (
    generate_distance_colvar,
    generate_coordination_colvar,
    generate_metadynamics_free_energy_block,
)
from my_sci_toolkit.simulation.cp2k.dft_workflows import (
    validate_cp2k_executable,
    validate_cp2k_input,
    validate_cp2k_output,
    estimate_hirshfeld_charges,
    validate_bader_true_results,
    normalize_cp2k_pdos,
    read_cube,
    validate_cube_compatibility,
    subtract_cube_fields,
    detect_vacuum_plateau,
    validate_vacuum_energy_reference,
    ase_vibrational_analysis,
    ase_harmonic_thermochemistry,
)
from my_sci_toolkit.simulation.cp2k.parser import (
    CP2KParser,
    read_cp2k_colvar,
    read_cp2k_energy_trajectory,
    parse_cp2k_hirshfeld_charges,
    load_bader_charges,
    parse_multiwfn_bader_output,
    calibrate_bader_from_hirshfeld,
)

__all__ = [
    "CP2KInputBuilder",
    "build_cp2k_from_cif",
    "parse_cif_basic",
    "generate_cp2k_input_multiwfn",
    "generate_distance_colvar",
    "generate_coordination_colvar",
    "generate_metadynamics_free_energy_block",
    "validate_cp2k_executable",
    "validate_cp2k_input",
    "validate_cp2k_output",
    "estimate_hirshfeld_charges",
    "validate_bader_true_results",
    "normalize_cp2k_pdos",
    "read_cube",
    "validate_cube_compatibility",
    "subtract_cube_fields",
    "detect_vacuum_plateau",
    "validate_vacuum_energy_reference",
    "ase_vibrational_analysis",
    "ase_harmonic_thermochemistry",
    "CP2KParser",
    "read_cp2k_colvar",
    "read_cp2k_energy_trajectory",
    "parse_cp2k_hirshfeld_charges",
    "load_bader_charges",
    "parse_multiwfn_bader_output",
    "calibrate_bader_from_hirshfeld",
]
