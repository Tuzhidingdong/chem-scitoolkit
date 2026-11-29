# CST development and CI validation status

**Base:** `main` at `87a061b309bbb9fdf4461d2d1d2873dbfd8681fb`  
**Development branch:** `dft-finite-cluster-production-interfaces`  
**Latest implementation commit:** `61c15cb3998ae909d1c855771b8e4a4cda1bbe49`  
**Draft PR:** https://github.com/Tuzhidingdong/chem-scitoolkit/pull/1

## CST-1…CST-7 implementation status

| ID | Status | Implemented evidence / regression coverage |
|---|---|---|
| CST-1 | Implemented; mock-tested | Reused additive `CP2KInputBuilder.build_finite_system`; legacy builder unchanged. Explicit finite cell, `PERIODIC NONE`, per-KIND basis/potential, charge/multiplicity/UKS/parity and ENERGY/ENERGY_FORCE/GEO_OPT are covered. `validate_cp2k_input` wraps optional `cp2klint`; `validate_cp2k_executable` independently probes `--version`. Builder/linter/executable tests use synthetic fixtures and mocks. |
| CST-2 | Implemented; synthetic-log tested | Task-aware validator separates normal termination, SCF, final energy, atomic forces, GEO_OPT completion and final-step MAXIMUM/RMS FORCE. ENERGY, ENERGY_FORCE and GEO_OPT success/failure/incomplete paths are covered. Legacy `CP2KParser.is_converged()` remains unchanged. |
| CST-3 | Implemented; parser/validator tested | Native Multiwfn normalized AIM/Bader charge-volume output is parsed in atom order. Net charge is kept distinct from electron population; population is derived only from explicit valence-electron counts. Per-atom charge/population convention and aggregate population/net-charge residuals are validated without redistribution. Hirshfeld scaling is explicitly approximate, deprecated under its legacy name, requires explicit calibration and no longer applies hidden defaults or neutralization. |
| CST-4 | Implemented; mocked adapter tested | Existing `cp2k-output-tools/cp2k_pdos` route is reused. eV energy grid, projection columns, per-source spin mapping, broadening parameters, source SHA-256 and parser version are retained. Fermi alignment is distinct from vacuum alignment; vacuum alignment requires a validated reference report. |
| CST-5 | Implemented; synthetic cube/profile tested | Cube field quantity, grid dimensions, origin, voxel vectors, coordinate unit, ordered atom coordinates/nuclear charges and atom count are checked before subtraction. Plateau detection checks finite values, spread and slope. Vacuum alignment requires identified CP2K `V_HARTREE_CUBE`, QS/GPW, MT with `POISSON PERIODIC NONE`, sign correction, isolated-0D zero at infinity, a passed plateau and an explicit vacuum-minus-Fermi eV offset. The old boolean alone cannot authorize alignment. |
| CST-6 | Implemented; ASE numerical tests executed | Local ASE `Vibrations` wrapper uses the attached ASE calculator and explicit selected/frozen atom scope; ASE `HarmonicThermo` supplies ZPE, thermal energy, entropy and Helmholtz corrections. Units, masses, constraint metadata, imaginary-mode policy and subspace are recorded/tested. No remote displacement scheduling is included. |
| CST-7 | Implemented; synthetic export tests executed | Existing Matplotlib style is extended with opt-in figure profiles for opaque/transparent backgrounds, typography/point sizes, dimensions/column width, axes/ticks, palette, panel labels, DPI, metadata and raster/vector output. Defaults remain unchanged unless a profile is applied. |

Implementation and software-test evidence are not scientific validation. No real CP2K or Multiwfn scientific calculation was run.

## Implementation commits

- `92e8068539a22a2af7cf8cf09c803eeac5af9d0e` — task-aware CP2K output, Bader parsing/validation, ASE and cube/figure coverage.
- `dcd6231edb776062a8899c2015408f5cb9ce92f0` — independent CP2K executable/version probe; cube mismatch assertion correction.
- `61c15cb3998ae909d1c855771b8e4a4cda1bbe49` — require physically defensible CP2K vacuum-reference evidence for PDOS alignment.

## Tests and CI

Workflow: `.github/workflows/ci.yml`  
Command: `pip install -e ".[dev]"`, followed by `pytest tests/ -v`.

Latest full matrix for implementation head `61c15cb3998ae909d1c855771b8e4a4cda1bbe49`:
https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46218239127

| Runner | Result |
|---|---|
| Python 3.10.22 | Success — 42 passed, 1 warning |
| Python 3.11.18 | Success — 42 passed, 1 warning |
| Python 3.12.16 | Success — 42 passed, 1 warning |

All three jobs completed dependency installation and the full `pytest tests/ -v` suite. ASE is installed in the `dev` extra, so numerical tests using a synthetic ASE calculator and ASE HarmonicThermo execute rather than skip. The warning is the expected `DeprecationWarning` exercised by the legacy Hirshfeld compatibility test.

## Remaining validation limits

- CP2K executable/version probing is mock-tested; no CP2K binary calculation was started.
- `cp2klint`, `cp2k_pdos` and the Multiwfn executable are optional external tools and were not run against live installations in this CI. Their wrapper behavior and parser contracts are tested using mocks/synthetic output.
- Cube, CP2K output and Multiwfn input fixtures are synthetic. No representative real project calculation was scientifically validated.
- The CP2K vacuum-reference gate checks declared provenance, sign correction, Poisson configuration, zero convention and plateau evidence. The caller must derive these facts from the actual CP2K input/output; a metadata report is not a replacement for inspecting the physical calculation.
- No production DFT calculation, external CP2K/Multiwfn run, HPC/Slurm submission or remote displacement task was launched.
- PR #1 remains open and Draft, and has not been merged.
