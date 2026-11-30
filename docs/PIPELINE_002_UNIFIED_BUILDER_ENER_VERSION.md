# Pipeline 002 unified CP2K Builder + energy Reader version

## Version identity

- Runtime implementation commit: 2f5a65d62529ba1477a185dd6d13c9a233fbdf06
- Integration branch: integration/002-unified-builder-ener-20261130
- Builder source baseline: PR #1 exact commit fcdb0405b0336a50bab46947039a700505a2a00a
- Reader migration source: PR #5 exact commit 9fdc9d8010b854fd0a79daf912738150d4044f05
- Delivery PR: https://github.com/Tuzhidingdong/chem-scitoolkit/pull/9

The runtime implementation commit is installable directly; do not pin a moving branch name.

## Installation

Install the exact unified runtime implementation:

    python -m pip install "git+https://github.com/Tuzhidingdong/chem-scitoolkit.git@2f5a65d62529ba1477a185dd6d13c9a233fbdf06"

For a source checkout with the repository's test dependencies:

    git clone https://github.com/Tuzhidingdong/chem-scitoolkit.git
    cd chem-scitoolkit
    git checkout 2f5a65d62529ba1477a185dd6d13c9a233fbdf06
    python -m pip install -e ".[dev]"
    pytest tests/ -v

No new runtime or optional dependency was introduced by the Reader migration.

## Unified API surface

### CP2K Builder / validation (from PR #1)

- CP2KInputBuilder.build_finite_system(...): builds finite molecular/cluster CP2K inputs with explicit per-KIND basis/pseudopotential assignment, finite-cell and Poisson settings, charge/multiplicity/UKS, SCF and requested task controls.
- validate_cp2k_executable(...): version-only executable probe; does not start a calculation.
- validate_cp2k_input(...): optional cp2klint input validation.
- validate_cp2k_output(...): task-aware output evidence checks.

### CP2K MD energy Reader (ported from PR #5)

- read_cp2k_energy_file(path): returns a DataFrame with exactly seven named fields, in file order:
  1. step
  2. time_fs
  3. kinetic_energy_au
  4. temperature_k
  5. potential_energy_au
  6. conserved_quantity_au
  7. used_time_s
- Column 5, Pot.[a.u.], maps to potential_energy_au.
- Column 6, Cons Qty[a.u.], maps to conserved_quantity_au. This conserved quantity is ensemble-dependent and must not be described universally as the physical-system total energy.
- The legacy read_cp2k_energy_trajectory(path) remains public and retains its exact three-array order and values: (time_ps, temperature_k, conserved_quantity_au). Time remains converted from fs to ps; its third array remains the original sixth input column.

Both Reader functions are exported from my_sci_toolkit.simulation.cp2k. The integrated test imports the Builder and Reader from that same public package surface and calls both.

## Validation

The repository CI workflow is .github/workflows/ci.yml. It installs .[dev] and runs pytest tests/ -v on Python 3.10, 3.11 and 3.12. The final integration HEAD's workflow URLs and per-job outcomes are recorded in the delivery PR and Issue #8.

The .ener fixtures are synthetic test data. They validate parser mapping and API compatibility, not a real CP2K calculation.

## Explicit limitations

- BASIS/POTENTIAL file-level L2 validation is not implemented by this integration.
- cp2klint syntax validation is distinct from verifying real BASIS/POTENTIAL files or running CP2K.
- No real CP2K executable calculation, HPC/SSH access, Slurm submission or scientific-data validation was performed.
- Multiwfn PR #2 is not included.
- The original PR #1 and PR #5 branches remain unchanged; this integration does not merge into main.
- Pipeline 001 and 003 must pin the exact delivered commit SHA only after the user approves the handoff; no downstream repository dependency was changed here.
