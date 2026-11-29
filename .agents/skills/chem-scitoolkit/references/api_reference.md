# chem-scitoolkit Complete API Reference

This reference documents the modules, classes, and primary functions available in `chem-scitoolkit` (`my_sci_toolkit`).

---

## 1. Simulation (`my_sci_toolkit.simulation`)

### 1.1 CP2K (`my_sci_toolkit.simulation.cp2k`)
- **`generate_cp2k_input_multiwfn(cif_path, output_inp, calculation_config, kind_definitions, menu_commands, ...)`**:
  - Preferred new CP2K input path: Multiwfn reads CIF and produces the raw CP2K input; the optional `cp2k-input-tools` AST layer applies only approved CalculationPlan values, reparses the final input and records provenance/SHA-256.
  - Requires explicit Multiwfn version, CP2K target version, cell/boundary conditions, Poisson solver, charge/spin, XC/dispersion, cutoffs, SCF, basis/potential and post-processing request list. Missing scientific values fail with `PARAMETER_NOT_CONFIGURED`.
  - Multiwfn failures never fall back silently to the old builder. The raw `.inp` is retained beside the final `.inp`.
- **`CP2KInputBuilder.build_finite_system(...)` / `build_cp2k_from_cif(...)`**:
  - Retained as compatibility and explicitly selected backup interfaces; not the preferred new workflow.
  - Existing behavior and public signatures are preserved.
- **`parse_cp2k_hirshfeld_charges(log_path)`**:
  - Extracts atomic Hirshfeld charges, alpha/beta populations, and spin moments into a pandas DataFrame.
- **`load_bader_charges(charges_path)`**:
  - Ingests Bader charges from `bader_charges.csv` or `baderkit_results.json`.
- **`calibrate_bader_from_hirshfeld(hirshfeld_df, atom_valences, scaling_factors=None)`**:
  - Deprecated compatibility helper only. Its output is a calibrated Hirshfeld estimate, not a genuine density-basin Bader result.
- **`read_cp2k_energy_trajectory(ener_file_path)`**:
  - Parses `.ener` files returning `(time_ps, temp_k, total_energy_au)`.
- **`read_cp2k_colvar(colvar_file_path)`**:
  - Reads collective variable trajectories for metadynamics or biased simulations.

### 1.2 VASP (`my_sci_toolkit.simulation.vasp`)
- **`VASPInputBuilder`**: Generates INCAR, KPOINTS, POSCAR, and POTCAR configuration blocks.
- **`VASPParser`**: Parses OUTCAR, OSZICAR, and `vasprun.xml` for SCF convergence, forces, and final energy.

### 1.3 ORCA (`my_sci_toolkit.simulation.orca`)
- **`ORCAInputBuilder`**: Assembles ORCA input files supporting DFT (B3LYP, PBE0, wB97X-D3), MP2, DLPNO-CCSD(T), and implicit solvation (CPCM/SMD).
- **`ORCAParser`**: Extracts final single-point energies, harmonic frequencies, and thermochemical corrections (zero-point energy, enthalpy, Gibbs free energy).

### 1.4 Multiwfn (`my_sci_toolkit.simulation.multiwfn`)
- **`MultiwfnRunner`**: Resolves an external executable using explicit path, `MULTIWFN_EXECUTABLE` or PATH; launches `-silent` in an isolated per-run directory; records version, commands, stdout/stderr, return code and SHA-256; validates declared outputs before `SUCCESS`.
- **`generate_cp2k_input_multiwfn`**: Preferred CP2K input generator. Needs CIF, complete approved CalculationPlan fields, explicit KIND definitions and version-specific menu commands; keeps raw Multiwfn input and final AST-corrected `.inp` plus provenance.
- **`run_bader_charge_analysis(cube_file, density_kind, menu_commands)`**: Performs Multiwfn density-basin/Bader workflow only on a validated scalar Cube that the caller explicitly identifies as electron density. Menu commands must be checked against the installed release and paired with an explicit expected Multiwfn version; a read-only preflight identifies the version before any menu index is sent. Current wrapper preserves the raw console result; parsing atom populations and calling `validate_bader_true_results` remain a separate step.
- **`run_hirshfeld_charge_analysis(wavefunction_file, menu_commands, expected_outputs)`**: A separate Hirshfeld path; never reported as Bader.
- **`generate_elf_grid`, `run_esp_surface_analysis`**: Require signature-checked wavefunction input, an expected Multiwfn version, and a menu profile; validate the generated cube output. ESP additionally requires an explicit surface isodensity.
- **`calculate_pdos`, `calculate_ldos_atom`**: Require signature-checked wavefunction/occupation data, expected Multiwfn version, a version-validated menu profile and declared output paths.
- **`calculate_cohp_fragments`**: Supports `bonding_method="COHP"`, `"COOP"` or `"IBSI"`; it requires a wavefunction, explicit fragment definitions and energy range, expected Multiwfn version, version-validated menu commands and expected output files. The historical hard-coded sequence is not assumed compatible across releases.
- **Limit**: A CIF is not a wavefunction or electron-density cube. Wavefunction and scalar Cube inputs are checked for structural content, not only filename suffix. Multiwfn menu profiles must be validated against the installed release and provide its explicit expected version. See `docs/MULTIWFN_CP2K_INTEGRATION.md`.

### 1.5 LAMMPS (`my_sci_toolkit.simulation.lammps`)
- **`LAMMPSInputBuilder`**: Generates `.in` scripts for NVE, NVT, NPT MD simulations with thermostating/barostating.
- **`LAMMPSDataBuilder`**: Generates data topology files from coordinate structures.

### 1.6 Machine-Learned Interatomic Potentials (`my_sci_toolkit.simulation.ml_potentials`)
- **`training`**: Formats datasets for NEP (GPUMD), NequIP, MACE, and DeepMD.
- **`ase_dynamics`**: ASE calculator wrapper to run MLIP molecular dynamics.

### 1.7 Slurm HPC Integration (`my_sci_toolkit.simulation.slurm`)
- **`generate_slurm_script(job_name, nodes, ntasks, partition, time, commands)`**:
  - Generates ready-to-submit `.slurm` or `.sh` submission scripts for high-performance computing clusters.

---

## 2. Visualization (`my_sci_toolkit.viz`)

### 2.1 Style & Palettes (`my_sci_toolkit.viz.style`)
- **`set_pub_style(font_family="Arial", font_size=8, dpi=600)`**:
  - Configures matplotlib rcParams for publication: tick marks inside, sans-serif fonts, high DPI.
- **`PALETTES`**:
  - Curated color dictionaries: `PALETTES["nature"]`, `PALETTES["jacs"]`, `PALETTES["muted"]`, `PALETTES["science"]`.

### 2.2 Plotting (`my_sci_toolkit.viz.plots`)
- **`plot_completion_time_bar(categories, values, errors=None, ...)`**: Publication bar charts with error bars and value labels.
- **`plot_decay_curve(t, y, fit_y=None, ...)`**: Reaction/decay time-series plots.
- **`plot_conversion_alpha(t, alpha, ...)`**: Kinetic conversion degree curves.

### 2.3 Collage & Panel Assembly (`my_sci_toolkit.viz.collage`)
- **`assemble_collage(panels, layout, output_path, dpi=600, labels="a,b,c...")`**:
  - Combines individual figure panels into a unified multi-panel figure with aligned subplot indices.

---

## 3. Electrochemistry (`my_sci_toolkit.electrochem`)

- **`plot_charge_discharge(df, cycle_col, v_col, q_col, cycles_to_plot=[1, 2, 5, 10])`**:
  - Visualizes GCD voltage profiles across specific cycle numbers.
- **`calculate_dqdv(voltage, capacity, window_length=15, polyorder=3)`**:
  - Computes differential capacity $dQ/dV$ curves with Savitzky-Golay derivative filtering to identify redox peaks.
- **`fit_nyquist_eis(freq, z_real, z_imag, circuit_model="R-C-R")`**:
  - Fits impedance spectra to extract charge-transfer resistance ($R_{\text{ct}}$) and SEI film resistance ($R_{\text{sei}}$).

---

## 4. Spectroscopy (`my_sci_toolkit.spectro`)

- **`plot_xrd_pattern(two_theta, intensity, hkl_labels=None)`**:
  - Formats XRD diffraction patterns with standard $2\theta$ angles.
- **`plot_xrd_stack(patterns_list, offset=100.0)`**:
  - Waterfall stacked plots for in-situ or multi-sample XRD.
- **`calculate_scherrer_size(two_theta_deg, fwhm_deg, wavelength_angstrom=1.5406)`**:
  - Computes mean crystallite domain size using the Scherrer equation.
- **`fit_peaks(x, y, model="voigt", peak_guesses=None)`**:
  - Deconvolutes overlapping vibrational/optical peaks (FTIR, Raman, XPS).

---

## 5. Kinetics & Thermodynamics (`my_sci_toolkit.kinetics`)

- **`fit_reaction_kinetics(time, concentration, order=1)`**:
  - Computes rate constants ($k$), determination coefficient ($R^2$), and half-life ($t_{1/2}$).
- **`fit_arrhenius_activation_energy(temperatures_k, rate_constants)`**:
  - Fits $\ln k \text{ vs } 1/T$ to derive activation energy ($E_a$) and pre-exponential factor ($A$).
- **`simulate_nucleation_growth(time, k, n)`**:
  - Simulates phase transformation kinetics using the Avrami-Erofeev / JMAK model ($\alpha(t) = 1 - \exp(-(kt)^n)$).
- **`ReactionEnergyProfile(intermediates, energies)`**:
  - Generates reaction pathway energy diagrams with transition states ($\text{TS}$) and reaction intermediates.


## 1.8 Multiwfn-first CP2K / post-processing API

The preferred entry point for new workflows is `my_sci_toolkit.simulation.multiwfn.generate_cp2k_input_multiwfn()`. It returns a structured status and, on success, the raw Multiwfn input path/SHA, final CP2K `.inp` path/SHA, applied CalculationPlan settings, validation report and provenance JSON path/SHA. The caller remains responsible for supplying an approved menu profile for the installed Multiwfn version. The optional AST layer requires `chem-scitoolkit[dft]` (cp2k-input-tools 0.9.3; Python 3.10+).

Available post-processing wrappers are `run_bader_charge_analysis`, `run_hirshfeld_charge_analysis`, `generate_elf_grid`, `run_esp_surface_analysis`, `calculate_pdos`, `calculate_ldos_atom` and `calculate_cohp_fragments`. Their required input types and output-validation behavior are documented in the Multiwfn integration guide. In particular, Bader requires electron density (not just coordinates), while ELF/ESP/PDOS/LDOS/COHP require a compatible wavefunction-bearing file. Hirshfeld values must never be treated as Bader basin populations.



### CP2K output prerequisites (Multiwfn-first generator)


- Bader / density difference: `E_DENSITY_CUBE ON` (GPW exports valence density; label the density kind in the Bader wrapper).
- ELF and Hirshfeld: `MO_MOLDEN ON` for the Multiwfn-first pathway. CP2K 2025.2 also provides native `ELF_CUBE` and `HIRSHFELD` print sections, but they are not selected by this Multiwfn-driven configuration.
- ESP surface, PDOS, LDOS, COHP, COOP and IBSI: `MO_MOLDEN ON` for wavefunction/orbital data; complete the post-processing with the matching Multiwfn wrapper.
- Each print block is explicitly set to section parameter `ON`; no output is assumed from a bare empty print subsection.
- For CP2K 2025.2 finite-system MT, provide the approved cell dimensions. The manual restricts MT to 0D/2D and warns that the cell must not be smaller than twice the cluster size. The package records the selected cell but does not infer or approve the minimum cell margin.


- Menu profiles for ESP/ELF/LDOS/fragment bonding bind explicit scientific arguments with placeholders `{surface_isodensity}`, `{grid_quality}`, `{atom_index}`, `{fragment_1}`, `{fragment_2}`, and `{energy_range}`. Required placeholders are enforced before launch. Multiwfn's run record stores the actual substituted sequence.

- All CP2K-derived post-processing functions accept `source_cp2k_input` and `source_cp2k_output`. Both are required for reproducible results; the runner records role, path, size and SHA-256 for each, alongside the immediate Multiwfn input. Missing source lineage returns `PARAMETER_NOT_CONFIGURED`.
