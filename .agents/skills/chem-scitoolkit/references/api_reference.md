# chem-scitoolkit Complete API Reference

This reference documents the modules, classes, and primary functions available in `chem-scitoolkit` (`my_sci_toolkit`).

---

## 1. Simulation (`my_sci_toolkit.simulation`)

### 1.1 CP2K (`my_sci_toolkit.simulation.cp2k`)
- **`generate_cp2k_input_multiwfn(cif_path, output_inp, calculation_config, kind_definitions, menu_commands, ...)`**: preferred new CIF-to-CP2K route. Multiwfn reads the actual CIF and creates the raw CP2K input; `cp2k-input-tools` applies only explicitly approved CalculationPlan values through the AST parser/generator, reparses the final input, and records raw/final SHA-256 and provenance.
  - Requires explicit Multiwfn version, CP2K target version, cell/boundary conditions, Poisson solver, charge/spin, XC/dispersion, cutoffs, SCF, basis/potential, post-processing list and per-KIND valence metadata. Missing scientific values return `PARAMETER_NOT_CONFIGURED`.
  - Preserves exact pseudopotential labels (including Sn-q14); no silent fallback occurs. Raw Multiwfn input is retained.
- **`CP2KInputBuilder.build_finite_system(atoms, cell, *, kind_definitions, ...)` / `build_cp2k_from_cif(...)`**: retained for compatibility and explicit backup use. They are not the preferred new workflow; the Multiwfn path never silently falls back to them.
- **`validate_cp2k_executable(executable=None)`**: separately probes a CP2K binary with `--version` (default names: `cp2k`, `cp2k.psmp`, `cp2k.popt`, `cp2k.sopt`); never starts a scientific calculation.
- **`validate_cp2k_input(path, base_dir=None)`**: optional `cp2klint` validation; reports unavailable tool or the linter's actual result.
- **`validate_cp2k_output(path, run_type)`**: task-aware termination/SCF/final-energy/force/optimization checks. GEO_OPT requires final-step atomic forces and maximum/RMS force metrics. The legacy `CP2KParser.is_converged()` remains backward-compatible and is not a task-specific success gate.
- **`parse_cp2k_hirshfeld_charges(log_path)`**: extracts CP2K Hirshfeld charges and spin populations.
- **`parse_multiwfn_bader_output(stdout, valence_electrons=None)`**: parses Multiwfn's ordered normalized density-basin charge/volume table. Its `Charge` field is a net charge; when valence counts are supplied, `bader_population = valence_electrons - bader_net_charge`.
- **`load_bader_charges(path, valence_electrons=None)`**: loads CSV, JSON or Multiwfn text. JSON `atom_charges` are treated as net charges, not populations.
- **`validate_bader_true_results(df, expected_atoms, expected_electron_count=None, tolerance=..., expected_total_charge=None, charge_tolerance=None)`**: checks atom count/order, integral atom IDs, per-atom charge/population convention and independent population/net-charge residuals without charge redistribution.
- **`estimate_hirshfeld_charges(df, valence_electrons, scaling_factors)`**: explicitly approximate calibrated Hirshfeld estimate, not Bader.
- **`calibrate_bader_from_hirshfeld(..., scaling_factors=...)`**: deprecated compatibility alias; explicit scaling is required, residual is not neutralized, and values must not be reported as true Bader charges.
- **`normalize_cp2k_pdos(paths, ..., vacuum_reference_report=None)`**: optional `cp2k-output-tools` adapter preserving eV energy axis, projection columns, spin-channel mapping, broadening, source hashes and parser metadata. Vacuum alignment only accepts a full `validate_vacuum_energy_reference` report: CP2K `V_HARTREE_CUBE`, QS/GPW, MT with `POISSON PERIODIC NONE`, sign corrected, isolated-0D zero at infinity, stable plateau and explicit vacuum-minus-Fermi offset. The legacy boolean alone is not sufficient.
- **`read_cube(path, field_quantity="unspecified")`**, **`validate_cube_compatibility`**, **`subtract_cube_fields`**: scalar cube metadata, field-type, grid and atom-map validation and guarded subtraction.
- **`detect_vacuum_plateau`**, **`validate_vacuum_energy_reference`**: plateau measurement and fail-closed energy-reference checks. The latter requires source, QS/GPW method, Poisson solver/periodicity, sign correction, zero convention and eV offset; it rejects generic or periodic Hartree zeros.
- **`ase_vibrational_analysis(atoms, mode_scope, ...)`**: delegates local finite-difference frequency generation to ASE `Vibrations` using the attached calculator, selected indices and existing ASE constraints; returns signed cm⁻¹ frequencies and mass/constraint provenance. No remote displacement scheduling is included.
- **`ase_harmonic_thermochemistry(frequencies_cm1, temperature_K, mode_scope, ...)`**: delegates ZPE, internal-energy, entropy and Helmholtz corrections to ASE `HarmonicThermo`; returns eV and eV/K and records masses/constraint metadata and imaginary-mode policy. Input modes must already match the declared scope.

### 1.2 VASP (`my_sci_toolkit.simulation.vasp`)
- **`VASPInputBuilder`**: Generates INCAR, KPOINTS, POSCAR, and POTCAR configuration blocks.
- **`VASPParser`**: Parses OUTCAR, OSZICAR, and `vasprun.xml` for SCF convergence, forces, and final energy.

### 1.3 ORCA (`my_sci_toolkit.simulation.orca`)
- **`ORCAInputBuilder`**: Assembles ORCA input files supporting DFT (B3LYP, PBE0, wB97X-D3), MP2, DLPNO-CCSD(T), and implicit solvation (CPCM/SMD).
- **`ORCAParser`**: Extracts final single-point energies, harmonic frequencies, and thermochemical corrections (zero-point energy, enthalpy, Gibbs free energy).

### 1.4 Multiwfn (my_sci_toolkit.simulation.multiwfn)

- **MultiwfnRunner**: resolves the external executable through explicit path, MULTIWFN_EXECUTABLE or PATH; uses -silent in isolated work directories; performs a quit-only read-only version preflight before version-bound menu profiles; captures stdout/stderr/return code; validates declared outputs and records input/output SHA-256.
- **generate_cp2k_input_multiwfn**: preferred CP2K input generator. Requires CIF, complete approved CalculationPlan fields, exact KIND definitions and expected Multiwfn version/menu profile. Keeps raw Multiwfn input, final AST-generated CP2K .inp and provenance JSON.
- **run_bader_charge_analysis(cube_file, ...)**: true Multiwfn electron-density basin/QTAIM workflow. Requires a scalar electron-density Cube, explicit density kind, grid quality, expected Multiwfn version/menu profile, element valence-electron map, ordered expected atom IDs/elements and expected electron count. Parses the normalized density-basin charge/volume table and validates atom order, electron population and net-charge residual through validate_bader_true_results. No Hirshfeld estimation is substituted.
- **run_hirshfeld_charge_analysis(wavefunction_file, ...)**: distinct Hirshfeld analysis; requires wavefunction-bearing input, version-validated menu profile, expected output files and source CP2K .inp/.out. The result is never represented as Bader.
- **generate_elf_grid / run_esp_surface_analysis**: require signature-checked wavefunction-bearing input, expected Multiwfn version, profile with grid-quality/surface-isodensity placeholder, expected output Cube and source CP2K .inp/.out.
- **calculate_pdos / calculate_ldos_atom**: require wavefunction/occupation data, explicit output files, expected version and CP2K source files; LDOS profile binds one-based atom index.
- **calculate_cohp_fragments**: supports COHP, COOP and IBSI; requires wavefunction data, explicit fragment 1/2 definitions, energy range, expected version, output contract and original CP2K .inp/.out. Menu profile binds the fragment/energy arguments.
- Input checks: a CIF is not a wavefunction or density Cube. Scalar Cube files are checked for a complete finite numeric grid; wavefunction files are checked for format/occupation/orbital signatures, not only suffix.
- Provenance: every completed post-processing call records the immediate analysis input plus source CP2K .inp and .out paths and SHA-256, the actual substituted menu commands, tool version, stdout/stderr, return code and output hashes. No Artifact registry is maintained in this toolkit; the calling Pipeline owns artifact registration and lineage.
- Menu profiles are version-sensitive. Unvalidated or mismatched releases fail closed; no historic hard-coded numeric sequence is assumed compatible across versions.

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
- **`apply_style(theme="nature", font_family="Arial", font_size=8)`**:
  - Applies the existing global Matplotlib style. Profiles are opt-in through `apply_figure_profile(profile)`; defaults are unchanged until explicitly called.
- **`apply_figure_profile(profile)`**, **`add_panel_label(ax, label, profile=None)`**, **`save_figure_profiled(fig, path, profile, metadata=None)`**:
  - Configurable background, fonts/point sizes, dimensions, line/axis/tick rules, palette, panel-label size, DPI, metadata and PNG/TIFF/PDF/SVG/EPS exports.
- **`PALETTES`**:
  - Available palettes: `PALETTES["nature"]`, `PALETTES["jacs"]` and `PALETTES["subtle"]`.

### 2.2 Plotting (`my_sci_toolkit.viz.plots`)
- **`plot_completion_time_bar(categories, values, errors=None, ...)`**: Publication bar charts with error bars and value labels.
- **`plot_decay_curve(t, y, fit_y=None, ...)`**: Reaction/decay time-series plots.
- **`plot_conversion_alpha(t, alpha, ...)`**: Kinetic conversion degree curves.

### 2.3 Collage & Panel Assembly (`my_sci_toolkit.viz.collage`)
- **`create_panel_collage(image_paths, rows, cols, labels=None, save_path=None, figsize=None)`**:
  - Combines image files into a labelled panel figure. Use this actual public name; `assemble_collage` is not exported by this package.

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

## Multiwfn-first CP2K finite-system output map

- Bader / density difference: `E_DENSITY_CUBE ON` (GPW density is valence-electron density; identify density_kind explicitly).
- ELF, Hirshfeld, ESP, PDOS, LDOS, COHP, COOP and IBSI: `MO_MOLDEN ON` so Multiwfn performs the corresponding wavefunction post-processing. CP2K's native ELF/Hirshfeld outputs are distinct options and are not substituted for the Multiwfn path.
- Only add outputs requested in the CalculationPlan. CP2K print subsections are explicitly switched ON; a bare empty subsection is not treated as a sufficient output request.
- For finite MT calculations, the plan must carry an explicit cell dimension decision. CP2K 2025 documentation restricts MT to appropriate 0D/2D systems and warns that the cell must be at least twice the cluster size.

