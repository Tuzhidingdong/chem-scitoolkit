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
   - Formatting single or multi-panel figures according to Nature/JACS style standards (`my_sci_toolkit.viz.set_pub_style()`).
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

### 1. Multiwfn-first CP2K input generation

For new CP2K input workflows, prefer **generate_cp2k_input_multiwfn()**:

- Input must be the real CIF (or another format explicitly supported by Multiwfn); do not synthesize a geometry from incomplete text.
- Supply the approved CalculationPlan, exact KIND definitions, expected Multiwfn version and a locally validated version-specific menu command profile.
- Scientific choices (cell, boundary conditions, Poisson solver, XC, dispersion, cutoffs, SCF, charge, multiplicity, UKS, basis and pseudopotentials) must be explicit. Missing values return **PARAMETER_NOT_CONFIGURED**.
- The raw Multiwfn input is retained; only structured CP2K AST updates are allowed. The final input is reparsed and its SHA-256 is recorded.
- Multiwfn failure is a failure. Never silently fall back to **CP2KInputBuilder.build_finite_system()**.

**CP2KInputBuilder** and **build_cp2k_from_cif()** remain available as legacy/explicit backup interfaces for existing callers. They are not the preferred new workflow.

See [Multiwfn-first CP2K integration](../../../docs/MULTIWFN_CP2K_INTEGRATION.md) for required config fields, output-selection mapping and acceptance status.

### 2. Multiwfn electronic-structure post-processing

Use only the input type required by the requested analysis:

- **True Bader/QTAIM**: **run_bader_charge_analysis()** requires a scalar electron-density cube, explicit **density_kind="electron_density"** (or another explicitly allowed density field), an expected Multiwfn version and a menu sequence validated against the installed release. The runner performs a quit-only version preflight before sending any menu index. It preserves raw output. The population table must still be parsed and passed through **validate_bader_true_results()** for atom order and electron-count checks.
- **Hirshfeld**: **run_hirshfeld_charge_analysis()** is a separate method and requires a version-specific menu profile plus expected outputs. Never label Hirshfeld or a Hirshfeld calibration as Bader.
- **ELF**: **generate_elf_grid()** requires a wavefunction-bearing file and validates the generated cube.
- **ESP surface**: **run_esp_surface_analysis()** requires a wavefunction-bearing file and validates its cube output.
- **PDOS / LDOS**: require MO/occupation data from a compatible wavefunction file and declared output paths.
- **COHP / COOP / IBSI**: require wavefunction data, explicit fragment definitions and energy range. Select **bonding_method="COHP"**, **"COOP"** or **"IBSI"** and supply only menu commands validated against the installed version; no old hard-coded default menu sequence is assumed.
- **CIF coordinates alone are not a wavefunction or electron density**. Do not route a CIF into Bader, ELF, PDOS, LDOS or COHP.

**estimate_hirshfeld_charges()** and the deprecated **calibrate_bader_from_hirshfeld()** remain compatibility/estimate interfaces. They do not produce genuine Bader basin populations.

### 2. Publication-Grade Figure Styling (Nature / JACS Standard)
Enforce publication typography, axis tick marks, and color palettes:

```python
import matplotlib.pyplot as plt
from my_sci_toolkit.viz import set_pub_style, PALETTES

# Apply Nature/JACS styling: Arial font, tick marks inside, clean white background
set_pub_style(font_family="Arial", font_size=8, dpi=600)

fig, ax = plt.subplots(figsize=(3.3, 2.5), dpi=600)
# Use curated scientific palettes: PALETTES["nature"], PALETTES["jacs"], etc.
ax.plot(x, y, color=PALETTES["nature"][0], lw=1.2, label="Sample A")
ax.set_xlabel("Energy (eV)")
ax.set_ylabel("Intensity (a.u.)")
fig.savefig("figure_pub.png", dpi=600, bbox_inches="tight")
```

### 3. Assembling Multi-Panel Figures
Compose multiple subplots with standardized labels (a, b, c, d) and unified DPI:

```python
from my_sci_toolkit.viz import assemble_collage

panels = [
    {"image": "fig_a.png", "label": "a"},
    {"image": "fig_b.png", "label": "b"},
    {"image": "fig_c.png", "label": "c"},
    {"image": "fig_d.png", "label": "d"},
]
# Assemble a 2x2 publication collage at 600 DPI
assemble_collage(panels, layout=(2, 2), output_path="Figure_composite.png", dpi=600)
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

1. **Physical Conservation Laws**: Ensure total Bader charge neutralizes the overall cell charge (or net ionic balance) when performing slab or cluster analyses.
2. **Fermi Level Alignment**: Always align PDOS / LPDOS energy axes to the Fermi energy ($E - E_F = 0$) and specify the energy unit (eV).
3. **Figure Resolution**: Default all final exported figures to **600 DPI** (`.tif` or `.png`) with transparent or pure white backgrounds.
4. **Reproducibility**: When scripting data processing or plotting workflows, write self-contained Python scripts that can be re-run directly via CLI.


## Explicit finite-system CP2K and DFT post-processing interfaces

- Use **generate_cp2k_input_multiwfn()** as the preferred new path. The caller must provide the approved, version-specific Multiwfn menu sequence and every scientific CalculationPlan parameter. The API retains the raw generated .inp, applies exact AST edits using **cp2k-input-tools**, reparses the final input, and records input/output hashes. No CP2K process is started.
- **CP2KInputBuilder.build_finite_system()** and **build_cp2k_from_cif()** are retained for compatibility and explicit alternative use. Never silently fall back to them after a Multiwfn failure.
- For finite non-periodic clusters, supply **cell_periodicity="NONE"**, **poisson_periodicity="NONE"** and the approved **poisson_solver="MT"** explicitly. No padded box dimensions are inferred by the toolkit.
- The KIND map must provide element, basis set, exact pseudopotential label and valence electron count. Preserve the approved Sn pseudopotential exactly (for example, **GTH-PBE-q14**); never change q14 to q4.
- **validate_cp2k_output()** checks task-specific output completion separately from scheduler exit status. This package does not launch HPC jobs or CP2K calculations.
- True Bader results must originate from density-basin analysis and pass **validate_bader_true_results()** for atom order/population validity. **estimate_hirshfeld_charges()** is an explicitly approximate Hirshfeld estimate. **calibrate_bader_from_hirshfeld()** remains only for compatibility and must never be described as a true Bader calculation.
- **normalize_cp2k_pdos()** delegates broadening to the optional **cp2k-output-tools** executable. Preserve spin-channel, projection, eV energy-axis and source-hash metadata. Vacuum alignment requires an independently validated vacuum plateau and explicit vacuum-minus-Fermi offset.
- Cube scalar-field subtraction is allowed only after grid dimensions, origin, voxel vectors and ordered atom mappings match. Cube syntax alone cannot determine whether a field is electron density or electrostatic potential.
- **ase_harmonic_thermochemistry()** is a thin ASE HarmonicThermo wrapper. Declare the selected mode subspace, frozen-atom scope, temperature and imaginary-mode policy. Input frequencies must already correspond to that declared subspace.
- Only add post-processing output requests that match the user's stated analysis. The Multiwfn-first CP2K mapping is Bader/density difference → **E_DENSITY_CUBE ON**; Hirshfeld/ELF/PDOS/LDOS/COHP/COOP/IBSI/ESP surface → **MO_MOLDEN ON**. Each CP2K print section is explicitly enabled, not merely inserted. CP2K 2025.2 also has native **HIRSHFELD** and **ELF_CUBE** print sections, but this path chooses Molden orbitals so Multiwfn performs the requested post-processing. Do not request all large files unconditionally.
- For **PSOLVER=MT**, consult the CP2K 2025.2 POISSON reference: MT is intended for 0D/2D and CP2K warns that results are wrong if the cell is smaller than twice the cluster size. The current API records the explicitly supplied cell and solver but does not infer/approve the cell margin; the CalculationPlan must carry that scientific geometry check.
- Multiwfn menu availability can differ by release. A wrapper returning **UNSUPPORTED_WORKFLOW** is preferable to guessing menu indices. See the integration guide for real-binary acceptance boundaries.


- Versioned Multiwfn post-processing menu profiles must use the wrapper placeholders: `{surface_isodensity}`, `{grid_quality}`, `{atom_index}`, or `{fragment_1}` / `{fragment_2}` / `{energy_range}` as appropriate. Missing placeholders stop with `PARAMETER_NOT_CONFIGURED`; multi-line menu values are rejected. The runner records the resulting command sequence.

- Every CP2K-derived Multiwfn post-processing call must supply both `source_cp2k_input` and `source_cp2k_output`; the runner validates the files and records both SHA-256 values alongside the immediate analysis-input hash. Missing lineage is not reported as a complete successful analysis.
