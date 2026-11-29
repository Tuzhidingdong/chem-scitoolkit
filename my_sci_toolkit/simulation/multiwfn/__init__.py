"""Multiwfn automated electronic structure pipeline.

Multiwfn is the preferred CP2K input generation and electronic-structure
post-processing backend. Install Multiwfn separately and configure its path;
no binary is bundled with this package.
"""

from my_sci_toolkit.simulation.multiwfn.runner import MultiwfnRunner
from my_sci_toolkit.simulation.multiwfn.cp2k_input import generate_cp2k_input_multiwfn
from my_sci_toolkit.simulation.multiwfn.charge_bader import (
    run_bader_charge_analysis,
    run_hirshfeld_charge_analysis,
    run_esp_surface_analysis,
    generate_elf_grid,
)
from my_sci_toolkit.simulation.multiwfn.cohp_dos import (
    calculate_cohp_fragments,
    calculate_ldos_atom,
    calculate_pdos,
)

__all__ = [
    "MultiwfnRunner",
    "generate_cp2k_input_multiwfn",
    "run_bader_charge_analysis",
    "run_hirshfeld_charge_analysis",
    "run_esp_surface_analysis",
    "generate_elf_grid",
    "calculate_cohp_fragments",
    "calculate_ldos_atom",
    "calculate_pdos",
]
