---
name: chem-scitoolkit
description: "Universal toolkit for computational chemistry, materials science, and Nature/JACS-grade publication graphics. Use this skill when the user asks to process DFT calculations (CP2K, VASP, ORCA), perform Bader/Hirshfeld charge analysis, compute adsorption energies, parse/plot PDOS/DOS/COHP, analyze battery cycling (GCD/dQ/dV/EIS), fit reaction kinetics, deconvolve spectra (XRD/FTIR/Raman/XPS), or generate publication-ready multi-panel scientific figures."
---

# chem-scitoolkit: Computational Chemistry & Publication Graphics Toolkit

`chem-scitoolkit` (`my_sci_toolkit`) is an end-to-end Python toolkit designed for computational chemists, materials scientists, and experimental researchers. It automates simulation input generation, quantum/classical output parsing, spectroscopic deconvolution, battery electrochemistry, and publication-ready visualization (Nature/JACS standard, Arial font, 600 DPI).

---

## When to Activate This Skill

Activate this skill whenever the task involves:
1. **Quantum Chemistry & DFT Workflows**:
   - Setting up or parsing **CP2K**, **VASP**, or **ORCA** calculations.
   - Performing **Bader charge partition**, **Hirshfeld charge extraction**, or topological QTAIM calibrations.
   - Extracting and plotting **PDOS / LPDOS** (projected density of states), **TDOS**, or **COHP/COOP** bonding spectra with Fermi level alignment ($E - E_F = 0$).
   - Calculating adsorption energies ($E_{\text{ads}} = E_{\text{slab+adsorbate}} - E_{\text{slab}} - E_{\text{adsorbate}}$).
2. **Spectroscopic Analysis & Deconvolution**:
   - **XRD**: Pattern plotting, peak matching, Rietveld background subtraction, Scherrer crystallite size calculation.
   - **FTIR & Raman**: Multi-peak fitting (Gaussian, Lorentzian, Voigt), baseline correction (ALS, polynomial), peak area integration.
   - **XPS & EPR**: C 1s charge calibration (284.8 eV), core-level doublet deconvolution, EPR $g$-factor determination.
3. **Electrochemistry & Battery Performance**:
   - Galvanostatic charge/discharge (GCD) profiles, differential capacity curves ($dQ/dV$), Coulombic efficiency, rate capability.
   - Electrochemical Impedance Spectroscopy (EIS) Nyquist/Bode plots and equivalent circuit fitting (Randles).
4. **Reaction Kinetics & Thermodynamics**:
   - Rate constant fitting (0th, 1st, 2nd, Avrami, pseudo-first order, Elovich).
   - Arrhenius activation energy ($E_a$) and Eyring transition state parameters ($\Delta H^\ddagger, \Delta S^\ddagger$).
   - Nucleation and growth kinetics (JMAK model).
   - Reaction energy profiles and free energy landscape visualization.
5. **Publication-Grade Scientific Visualization**:
   - Formatting single or multi-panel figures according to Nature/JACS style standards (`my_sci_toolkit.viz.apply_style()`).
   - Assembling subpanels (a, b, c, d...) with clean labels, unified typography (Arial), and high-resolution export (300/600 DPI `.tif`, `.png`, `.pdf`).

---

## Environment & Python Execution

In this workspace, always execute scripts with the project's Anaconda Python environment:
```powershell
& "D:\Software\Anacoda\python.exe" script.py
```

To run unit tests:
```powershell
& "D:\Software\Anacoda\python.exe" -m pytest tests/
```

---

## Core Module Structure

The package is organized under `my_sci_toolkit/`:

```text
my_sci_toolkit/
├── viz/             # Publication styles, plots (bar, decay, alpha, dos), figure collage
├── simulation/      # CP2K, VASP, ORCA, Multiwfn, LAMMPS builders, parsers & Slurm
├── spectro/         # XRD, FTIR, Raman, XPS, and EPR spectrum analysis
├── electrochem/     # GCD cycling, dQ/dV, CV, and EIS impedance
├── kinetics/        # Reaction rate fitting, Arrhenius, JMAK, energy profiles
├── core/            # Signal smoothing (Savitzky-Golay, ALS), peak detection, fitting
├── structure/       # CIF parsing, space groups, lattice transformations
├── md/              # Trajectory RDF, MSD, diffusion coefficients
└── io/              # Tabular data ingestion and structure export
```

For full API signatures and parameter tables, see [references/api_reference.md](./references/api_reference.md).

---

## Standard Runbooks & Workflows

### 1. DFT Post-Processing: True Bader and Hirshfeld Charges
Use a density-basin calculation for true AIM/Bader charges. Do not call a scaled Hirshfeld estimate a Bader result.

```python
from my_sci_toolkit.simulation.multiwfn.charge_bader import run_bader_charge_analysis
from my_sci_toolkit.simulation.cp2k import (
    parse_cp2k_hirshfeld_charges,
    estimate_hirshfeld_charges,
    validate_bader_true_results,
)

# True AIM/Bader density-basin calculation. The result contains ordered
# atom IDs, elements, net charges and basin volumes from Multiwfn.
run = run_bader_charge_analysis("electron_density.cube", grid_quality=3)
if run["status"] != "success":
    raise RuntimeError(run.get("message", "Multiwfn Bader analysis failed"))
bader_df = run["bader_results"]

# Build these two values from the actual input structure and its declared
# valence-electron configuration before validating the population sum.
expected_atoms = ordered_atom_ids_and_elements
expected_electron_count = total_valence_electron_count_minus_system_charge
report = validate_bader_true_results(
    bader_df,
    expected_atoms=expected_atoms,
    expected_electron_count=expected_electron_count,
)

# Hirshfeld is a distinct partition. Any calibration is approximate and
# caller-supplied; it is not a Bader computation.
hirshfeld_df = parse_cp2k_hirshfeld_charges("calc.out")
estimate_df = estimate_hirshfeld_charges(
    hirshfeld_df,
    valence_electrons=caller_valence_electron_map,
    scaling_factors=caller_calibration_map,
)
```

- Multiwfn native text results can also be parsed with `parse_multiwfn_bader_output`, or loaded with `load_bader_charges`.
- Multiwfn's reported `Charge` is a net charge. Electron population is derived only with explicit valence-electron counts using `N_Bader = Z_valence - q_Bader`.
- Preserve the order reported by the density-basin calculation. Compare population sum against the expected electron count and report the residual; never redistribute residual charge to force neutrality.
- `calibrate_bader_from_hirshfeld` remains only as a deprecated compatibility alias. It requires explicit scaling factors and preserves, rather than redistributes, its approximate residual. New workflows should use `estimate_hirshfeld_charges` and label it approximate.

### 2. Publication-Grade Figure Styling (Nature / JACS Standard)
Enforce publication typography, axis tick marks, and color palettes:

```python
import matplotlib.pyplot as plt
from my_sci_toolkit.viz import apply_style, PALETTES

# Apply Nature/JACS styling: Arial font, tick marks inside, clean white background
apply_style(font_family="Arial", font_size=8)

fig, ax = plt.subplots(figsize=(3.3, 2.5), dpi=600)
# Use curated scientific palettes: PALETTES["nature"], PALETTES["jacs"], and PALETTES["subtle"]
ax.plot(x, y, color=PALETTES["nature"][0], lw=1.2, label="Sample A")
ax.set_xlabel("Energy (eV)")
ax.set_ylabel("Intensity (a.u.)")
fig.savefig("figure_pub.png", dpi=600, bbox_inches="tight")
```

### 3. Assembling Multi-Panel Figures
Combine image files into a labelled panel figure using the exported collage API:

```python
from my_sci_toolkit.viz import create_panel_collage

fig = create_panel_collage(
    ["fig_a.png", "fig_b.png", "fig_c.png", "fig_d.png"],
    rows=2,
    cols=2,
    labels=["a", "b", "c", "d"],
    save_path="Figure_composite.png",
    figsize=(7.0, 5.0),
)
```

### 4. Battery Cycling & Differential Capacity ($dQ/dV$)
```python
from my_sci_toolkit.electrochem import calculate_dqdv, plot_charge_discharge

# Calculate dQ/dV with smoothing
dqdv_df = calculate_dqdv(voltage=v_data, capacity=q_data, window_length=15, polyorder=3)
```

### 5. Spectroscopy Multi-Peak Deconvolution (XRD / Raman / FTIR)
```python
from my_sci_toolkit.spectro.vibrational import fit_peaks
from my_sci_toolkit.core.signal import baseline_als

# Subtract baseline using Asymmetric Least Squares
corrected_y = baseline_als(raw_y, lam=1e5, p=0.01)

# Fit overlapping peaks with Voigt/Gaussian profiles
fit_result = fit_peaks(x_data, corrected_y, model="voigt", peak_guesses=[520.0, 545.0])
```

---

## Agent Guidelines for Scientific Rigor

1. **Charge bookkeeping**: Compare validated Bader electron-population sums with the expected electron count or declared system charge. Preserve the measured residual and atom order; never force neutrality by redistributing per-atom residuals.
2. **Fermi Level Alignment**: Always align PDOS / LPDOS energy axes to the Fermi energy ($E - E_F = 0$) and specify the energy unit (eV).
3. **Figure Resolution**: Default all final exported figures to **600 DPI** (`.tif` or `.png`) with transparent or pure white backgrounds.
4. **Reproducibility**: When scripting data processing or plotting workflows, write self-contained Python scripts that can be re-run directly via CLI.


## Explicit finite-system CP2K and DFT post-processing interfaces

- Use \`CP2KInputBuilder.build_finite_system\` only with explicit structure, charge, multiplicity, cell/Poisson periodicity and KIND-specific element, basis and pseudopotential definitions. Different KIND labels may represent the same element with different basis/potential assignments. Open-shell parity validation requires explicit valence-electron metadata.
- Use \`validate_cp2k_executable()\` for a version-only CP2K executable probe; it invokes \`--version\` and never starts a calculation. Use \`validate_cp2k_input(path, base_dir=...)\` separately for optional \`cp2klint\` syntax/KIND/data-file checks. A successful input lint is not evidence that a CP2K binary is installed.
- Use \`validate_cp2k_output\` with the requested task type. Program termination, SCF convergence, force output and geometry-optimization completion are separate checks. A scheduler's COMPLETED state is not scientific success.
- True Bader results must originate from a density-basin calculation and pass atom-order/population validation. \`estimate_hirshfeld_charges\` is explicitly approximate and requires caller-supplied calibration values. The legacy \`calibrate_bader_from_hirshfeld\` name remains for API compatibility, emits a deprecation warning and must not be described as a Bader calculation.
- \`normalize_cp2k_pdos\` delegates broadening to the optional \`cp2k-output-tools\` executable. Preserve spin-channel, projection, eV energy-axis and source-hash metadata. Vacuum alignment requires the full \`vacuum_reference_report\` returned by \`validate_vacuum_energy_reference\`; the legacy \`vacuum_plateau_validated=True\` boolean alone never authorizes an energy shift.
- Cube scalar-field subtraction is allowed only after grid dimensions, origin, voxel vectors and ordered atom mappings match. Cube syntax alone cannot determine whether a field is electron density or electrostatic potential.
- \`ase_vibrational_analysis\` delegates local finite-difference mode generation to ASE \`Vibrations\` using the attached calculator and selected atom indices; it records signed cm⁻¹ frequencies, masses and existing constraints. It does not submit or schedule remote displacements.
- \`ase_harmonic_thermochemistry\` delegates ZPE, thermal energy, entropy and Helmholtz corrections to ASE \`HarmonicThermo\`. Declare the mode subspace, masses/constraints, temperature and imaginary-mode policy; input frequencies must already match the declared scope.
- Use \`apply_figure_profile\` only when the user or caller explicitly selects a profile. Existing figure styling defaults are unchanged when no profile is applied. Do not hard-code a particular journal, composition or chemical system as the universal default.


### CP2K finite-system output acceptance
- Build finite molecular/cluster inputs with `CP2KInputBuilder.build_finite_system`. Supply explicit cell, charge, multiplicity and per-KIND basis/pseudopotential assignments; use `PERIODIC NONE` for isolated systems. The legacy `build_from_structure` entry point remains available.
- Validate each output against its requested task with `validate_cp2k_output(path, run_type)`. ENERGY requires final energy, ENERGY_FORCE additionally requires atomic forces, and GEO_OPT additionally requires a completed optimization and final maximum/RMS force metrics. A scheduler-completed job or SCF marker alone is not scientific success.
- Run `validate_cp2k_input(path, base_dir=...)` when `cp2k-input-tools` is installed to check syntax and KIND/data-file references. Missing optional tooling is an explicit unavailable state, not a validation pass.

### PDOS and cube-field evidence
- `normalize_cp2k_pdos` preserves the eV grid, projection columns, input spin-channel mapping, broadening settings, source hashes and parser version. Fermi and vacuum alignment are separate. Vacuum alignment requires a validator report establishing CP2K `V_HARTREE_CUBE`, QS/GPW, `POISSON` MT/`PERIODIC NONE`, sign correction, isolated-0D zero at infinity and a stable plateau, plus the vacuum-minus-Fermi offset.
- Tag cube data with `field_quantity="electron_density"`, `"electrostatic_potential"` or `"spin_density"` when known. Grid compatibility includes origin, voxel vectors, ordered atom coordinates, nuclear charges, units and field quantity. Do not infer an electrostatic vacuum zero from a generic Hartree cube.
