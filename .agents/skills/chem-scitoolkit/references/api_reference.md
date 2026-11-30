# chem-scitoolkit Complete API Reference

This reference documents the modules, classes, and primary functions available in `chem-scitoolkit` (`my_sci_toolkit`).

---

## 1. Simulation (`my_sci_toolkit.simulation`)

### 1.1 CP2K (`my_sci_toolkit.simulation.cp2k`)
- **`CP2KInputBuilder.build_finite_system(atoms, cell, *, kind_definitions, ...)`**: additive molecular/cluster input builder; supports explicit cell/Poisson periodicity, coordinate centering, per-KIND basis and pseudopotential, charge/multiplicity/UKS, XC/dispersion, cutoff, OT/diagonalization, smearing, added MOs, mixing, print sections and ENERGY/ENERGY_FORCE/GEO_OPT. The legacy `build_from_structure` API is unchanged.
- **`validate_cp2k_executable(executable=None)`**: separately probes a CP2K binary with `--version` (default names: `cp2k`, `cp2k.psmp`, `cp2k.popt`, `cp2k.sopt`); never starts a scientific calculation.
- **`validate_cp2k_input(path, base_dir=None)`**: optional `cp2klint` validation; reports unavailable tool or the linter's actual result.
- **`validate_cp2k_output(path, run_type)`**: task-aware termination/SCF/final-energy/force/optimization checks. GEO_OPT requires final-step atomic forces and maximum/RMS force metrics. The legacy `CP2KParser.is_converged()` remains backward-compatible and is not a task-specific success gate.
- **`parse_cp2k_hirshfeld_charges(log_path)`**: extracts CP2K Hirshfeld charges and spin populations.
- **`parse_multiwfn_bader_output(stdout, valence_electrons=None)`**: parses Multiwfn's ordered normalized density-basin charge/volume table. Its `Charge` field is a net charge; when valence counts are supplied, `bader_population = valence_electrons - bader_net_charge`.
- **`load_bader_charges(path, valence_electrons=None)`**: loads CSV, JSON or Multiwfn text. JSON `atom_charges` are treated as net charges, not populations.
- **`validate_bader_true_results(df, expected_atoms, expected_electron_count=None, tolerance=..., expected_total_charge=None, charge_tolerance=None)`**: checks atom count/order, integral atom IDs, per-atom charge/population convention and independent population/net-charge residuals without charge redistribution.
- **`estimate_hirshfeld_charges(df, valence_electrons, scaling_factors)`**: explicitly approximate calibrated Hirshfeld estimate, not Bader.
- **`calibrate_bader_from_hirshfeld(..., scaling_factors=...)`**: deprecated compatibility alias; explicit scaling is required, residual is not neutralized, and values must not be reported as true Bader charges.
- **`read_cp2k_energy_file(ener_file_path)`**: reads all seven CP2K MD `.ener` columns into a DataFrame named `step`, `time_fs`, `kinetic_energy_au`, `temperature_k`, `potential_energy_au`, `conserved_quantity_au`, and `used_time_s`. The fifth field `Pot.[a.u.]` is potential energy; the sixth `Cons Qty[a.u.]` is the ensemble-dependent conserved quantity.
- **`read_cp2k_energy_trajectory(ener_file_path)`**: retains the legacy three-array tuple `(time_ps, temperature_k, conserved_quantity_au)`; time is converted from fs to ps and the third array keeps the original sixth `.ener` column. Use the named reader when all seven fields are required.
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

### 1.4 Multiwfn (`my_sci_toolkit.simulation.multiwfn`)
- **`MultiwfnRunner`**: discovers and invokes the optional Multiwfn executable.
- **`run_bader_charge_analysis(cube_file, multiwfn_path=None, grid_quality=3, valence_electrons=None)`**: runs electron-density AIM basin generation and mixed-grid integration, then parses the native normalized atom-charge/volume table. It returns parsed results only when the subprocess succeeds and the output table is parseable.
- **`run_esp_surface_analysis`**, **`generate_elf_grid`**: existing surface and ELF commands.
- **`calculate_cohp_fragments`**, **`calculate_ldos_atom`**: existing orbital-resolved bonding and DOS helpers.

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
