# Multiwfn-first CP2K input generation and electronic-structure post-processing

## Scope and execution boundary

New workflows should call **generate_cp2k_input_multiwfn()**. Multiwfn reads the
actual CIF and creates the first CP2K input. chem-scitoolkit supplies the stable
Python interface, validates the executable run, applies only CalculationPlan
values through a structured CP2K AST, checks the resulting input and writes a
provenance record.

**CP2KInputBuilder.build_finite_system()** and **build_cp2k_from_cif()** remain
available for compatibility and as an explicitly selected alternative. The
Multiwfn path never falls back to either builder when Multiwfn is missing,
times out, or emits an invalid file.

No Multiwfn binary is distributed in this repository. Do not add the executable
or a private user installation path to Git.

## Multiwfn installation and executable resolution

Install Multiwfn separately from its official distribution. Configure one of:

- **MULTIWFN_EXECUTABLE** — full path to **Multiwfn.exe** or the Linux executable;
- **MultiwfnRunner(multiwfn_path=...)** — explicit path passed to the public API;
- an executable named **Multiwfn**, **Multiwfn.exe**, **Multiwfn_noGUI** or
  **Multiwfn_noGUI.exe** available on **PATH**.

An explicit path is authoritative. If it is invalid, the runner reports
**EXECUTABLE_NOT_FOUND** instead of silently selecting a different version.
No machine-specific Windows folders are embedded in the toolkit.

The runner calls the executable with an argument list (not a shell command),
uses the supported **-silent** flag, supplies menu input on stdin, captures
stdout/stderr, enforces a timeout, and gives every invocation a separate working
directory. Output filenames with spaces are supported. When an expected version
is supplied, it first opens a separate isolated session, sends only **q**, and
checks the reported version. A mismatch or unidentified version stops before
the scientific menu sequence is sent. The actual run repeats and records the
observed version.

Before selecting a menu profile, record the version shown by the installed
Multiwfn executable. The CP2K generator requires **expected_multiwfn_version**
in the CalculationPlan and rejects an unidentified or mismatched version.
Menu indices must be validated against that exact local installation.

## CIF to CP2K .inp

The documented Multiwfn interaction is:

1. Load the CIF (Multiwfn reads atomic coordinates and crystallographic cell).
2. Enter **cp2k** from the main menu (equivalent to the CP2K entry under the
   other-functions / export-file menu).
3. Enter the destination CP2K input filename.
4. Select the calculation task and settings.
5. Enter **0** to generate the CP2K input.

The user-facing interface is non-interactive: it passes this menu sequence
through stdin while launching Multiwfn with **-silent**. The current toolkit
requires **menu_commands** after the **cp2k** command and output filename. Those
choices are version-specific and must come from an approved CalculationPlan
or a locally validated menu profile; the toolkit does not assume Multiwfn
defaults for the task, basis or physical settings.

Official workflow description:
https://www.umsyar.com/587

### Example

The values below show the shape of the interface, not a recommended scientific
setup. Populate every field from the approved CalculationPlan. In particular,
the cell size, charge, multiplicity, XC, dispersion, cutoffs, SCF controls,
KIND labels, basis and pseudopotential are not selected by the toolkit.

~~~python
import os
from my_sci_toolkit.simulation.multiwfn import generate_cp2k_input_multiwfn

# Read these three objects from your approved project CalculationPlan.
calculation_config = approved_plan["calculation_config"]
kind_definitions = approved_plan["kind_definitions"]
menu_commands = approved_plan["multiwfn_menu_commands"]

result = generate_cp2k_input_multiwfn(
    "input/cluster.cif",
    "runs/cluster/cp2k.inp",
    calculation_config=calculation_config,
    kind_definitions=kind_definitions,
    menu_commands=menu_commands,
    # Include one label for every coordinate only when KIND labels differ
    # from the labels produced by Multiwfn from the CIF.
    atom_kind_labels=approved_plan.get("atom_kind_labels"),
    multiwfn_path=os.environ.get("MULTIWFN_EXECUTABLE"),
)

if result["status"] != "SUCCESS":
    raise RuntimeError(result["message"])
print(result["output_file"], result["output_sha256"])
print(result["provenance_path"])
~~~

### Required CalculationPlan fields

The current API requires explicit values for:

| Field | Meaning |
|---|---|
| **expected_multiwfn_version** | Exact version string or version substring expected from the executable banner |
| **target_cp2k_version** | Intended CP2K release (recorded; not proof of compatibility with a CP2K binary) |
| **project_name**, **print_level**, **run_type** | CP2K global section |
| **cell** | Explicit **a**, **b**, **c**, **alpha**, **beta**, **gamma** |
| **cell_periodicity**, **poisson_periodicity**, **poisson_solver** | Periodic boundary conditions and Poisson solver |
| **total_charge**, **multiplicity**, **uks** | Charge and spin state |
| **xc_functional** | Explicit XC functional |
| **dispersion_model**, **dispersion_reference_functional**, **dispersion_parameter_file** | Explicit dispersion choice; use **None** where dispersion is not approved |
| **cutoff_ry**, **rel_cutoff_ry** | MGRID cutoffs |
| **scf_guess**, **scf_method**, **eps_scf**, **max_scf** | SCF strategy and convergence settings |
| **ot_minimizer**, **ot_preconditioner** | Required for OT; set to **None** for diagonalization |
| **smearing**, **mixing**, **added_mos** | Explicit configuration or explicit **None** |
| **basis_file_name**, **potential_file_name** | CP2K data file names |
| **postprocessing** | Explicit list of requested outputs; use **[]** when no post-processing files are required |

Each **kind_definitions** item must supply **element**, **basis_set**, **potential**
and **valence_electrons**. The potential string is copied unchanged into the
final KIND section. For example, a Sn KIND using **GTH-PBE-q14** remains q14;
the toolkit never substitutes q4. When multiple KIND labels refer to the same
element, pass **atom_kind_labels** with one explicit label per coordinate.

The API checks electron-count / charge / multiplicity parity using the
valence-electron counts supplied for the selected KIND definitions. This check
does not replace scientific review of pseudopotential valence or spin state.

### Controlled CP2K AST correction

The raw Multiwfn input is kept as **<stem>.multiwfn.raw.inp**. If the optional
**chem-scitoolkit[dft]** extra is installed, the toolkit parses that file with
**cp2k-input-tools**, modifies only named sections and keywords, serializes the
AST, and parses the final .inp again. It does not do broad string replacement.

The AST layer sets the approved cell, periodicity/Poisson settings, XC,
dispersion, MGRID cutoffs, SCF, charge/spin, and all declared KIND blocks. It
does not invent a missing scientific value. If an input block cannot be parsed
or the resulting CP2K tree does not preserve the approved values, the result is
**OUTPUT_INVALID**.

**cp2k-input-tools 0.9.3** is part of the optional **dft** extra. That release
requires Python 3.10 or later:
https://pypi.org/project/cp2k-input-tools/0.9.3/

The AST parser uses the CP2K input schema bundled with that library. A successful
AST parse is not a real CP2K 2025 executable compatibility test. No CP2K
executable is launched by this API.

## CP2K 2025 / finite-cluster support matrix

| Requirement | Interface capability | Evidence boundary |
|---|---|---|
| CIF coordinates and cell | Multiwfn CIF loader is the first structure source | Menu not run against a real binary in this environment |
| Finite cluster / non-periodic | **cell_periodicity="NONE"** and **poisson_periodicity="NONE"** are explicitly set and rechecked | AST-level only; no CP2K 2025 binary parse/run |
| MT Poisson solver | **poisson_solver="MT"** is explicitly applied and rechecked | AST-level only |
| PBE or other declared XC | AST writes the supplied XC functional | CP2K version-specific runtime validation pending |
| D3(BJ) | **DFTD3(BJ)** and the explicitly supplied reference functional / parameter file are written | CP2K version-specific runtime validation pending |
| Cutoff / relative cutoff | Explicit MGRID values are written and reparsed | AST-level only |
| SCF / OT / diagonalization | Explicit SCF method and convergence settings are applied; OT and smearing/mixing combinations are gated | AST-level only |
| Cu / Sn KIND basis and pseudopotentials | Multiple explicit KIND sections are supported; exact strings are preserved | Requires local basis/potential files and actual CP2K 2025 validation |
| Sn-q14 | Preserved exactly when supplied in the approved Sn KIND; never rewritten to q4 | AST-level regression test only |
| Post-processing output requests | Print sections are added only for selected analysis requirements | Exact CP2K output naming/file production still requires a real calculation |

Do not report the CP2K 2025 matrix as fully accepted until a real CP2K 2025
input parser or executable validates the generated input in the target
environment. This integration task does not launch CP2K.

## Post-processing capability map

Different Multiwfn analyses require different input data. A CIF contains
coordinates and possibly a cell; it is not a wavefunction or electron-density
file.

| Analysis | Required input | Toolkit interface | Current completion semantics |
|---|---|---|---|
| Bader / QTAIM density basin | Scalar electron-density .cube, explicit density_kind, grid_quality, valence-electron map, ordered expected atoms/electron count, expected version and version-validated menu profile | **run_bader_charge_analysis(...)** | Parses the normalized Multiwfn atom charge/volume table, derives populations from explicit valences, and calls validate_bader_true_results for atom order and population/net-charge residuals. Missing scientific validation inputs return PARAMETER_NOT_CONFIGURED. |
| Hirshfeld | Wavefunction-bearing file, expected version and version-specific menu profile | **run_hirshfeld_charge_analysis()** | Requires caller-supplied menu commands and expected outputs; labels the method Hirshfeld, never Bader. |
| ELF grid | Wavefunction .wfn, .wfx, .molden, .fchk, .fch or .mwfn, expected version and validated menu profile | **generate_elf_grid()** | Requires caller-supplied version-specific menu commands and validates an ELF cube output; grid_quality defaults to 2 (medium). |
| ESP surface | Wavefunction-bearing file, expected version, validated menu profile and explicit positive surface isodensity (a.u.) | **run_esp_surface_analysis()** | Requires caller-supplied version-specific menu commands and validates the declared surface cube. |
| PDOS | Wavefunction-bearing file, expected version and validated menu profile | **calculate_pdos()** | Requires explicit menu commands and expected output files; CP2K `MO_MOLDEN ON` is the configured prerequisite. |
| LDOS | Wavefunction-bearing file, one-based atom index, expected version and validated menu profile | **calculate_ldos_atom()** | Requires caller-supplied menu commands and declared output files. |
| COHP / COOP | Wavefunction-bearing file and explicit fragment definitions | **calculate_cohp_fragments()** | Requires caller-supplied version-specific menu commands and expected outputs; stale hard-coded sequence is not silently used. |
| IBSI | Wavefunction-bearing file and defined interacting fragments | **calculate_cohp_fragments(..., bonding_method="IBSI", menu_commands=..., expected_outputs=...)** | Reuses the generic fragment bonding workflow with a caller-supplied IBSI menu profile; no default sequence is assumed. |
| Cube reading / difference density | Scalar cube files with compatible grid and atom mapping | Existing **read_cube()**, **validate_cube_compatibility()**, **subtract_cube_fields()** | Toolkit-side numeric validation; not a Multiwfn algorithm. |

True Bader charges must originate from Multiwfn density-basin integration (or
another genuine Bader basin implementation), then be parsed to a table with
atom IDs, elements and basin populations and passed through
**validate_bader_true_results()**. Hirshfeld values and calibrated Hirshfeld
estimates are distinct methods and must not be labelled Bader.

Wavefunction-bearing inputs are checked for their actual format signatures and
orbital blocks (Molden [MO], FCHK MO coefficients, WFN/WFX records), not just
their filename suffix. Scalar density Cube files are checked for atom/grid
headers and a complete finite numeric field. The Bader wrapper additionally
requires the caller to declare the field as an electron-density field; file
syntax alone cannot distinguish density from another scalar Cube quantity.

The Bader, ELF, ESP and LDOS wrappers require menu command profiles checked
against the installed Multiwfn version. ESP additionally requires an explicit
surface isodensity in atomic units. The Hirshfeld, PDOS and COHP wrappers
also require the exact output contract from that version. They do not assume
that the historical hard-coded menu indices are stable and do not accept a
zero exit code as proof that a result file exists.

## CP2K output selection driven by post-processing needs

The generator includes only requested CP2K print sections and sets their section print level to `ON`. Merely inserting a print subsection without an explicit level can leave the required file unrequested at the selected global print level.

| Requested analysis | CP2K output request |
|---|---|
| BADER / DENSITY_DIFFERENCE | **E_DENSITY_CUBE** |
| HIRSHFELD | **MO_MOLDEN ON** |
| ELF | **MO_MOLDEN ON** |
| LDOS / COHP / COOP / IBSI | **MO_MOLDEN ON** |
| ESP_SURFACE | **MO_MOLDEN ON** (Multiwfn derives the surface potential from wavefunction data) |
| PDOS | **MO_MOLDEN ON** (Multiwfn post-processes orbital data; no incomplete CP2K **&PDOS** block is emitted) |

No post-processing output is requested unless the CalculationPlan explicitly
contains a **postprocessing** list. Review disk size and whether the CP2K method
can produce each requested file before submitting a calculation.

## Structured statuses and provenance

Runner/generator statuses are:

- **SUCCESS**
- **EXECUTABLE_NOT_FOUND**
- **INPUT_INVALID**
- **UNSUPPORTED_WORKFLOW**
- **PARAMETER_NOT_CONFIGURED**
- **TIMEOUT**
- **PROCESS_FAILED**
- **OUTPUT_MISSING**
- **OUTPUT_INVALID**

Every invocation receives a unique working directory. The run record contains
the Multiwfn executable path and detected version, input paths and SHA-256,
command/menu sequence, effective configuration, stdout/stderr, return code,
output file paths and SHA-256 values, validators and status. The CP2K
generation provenance additionally preserves the original CIF SHA-256, raw
Multiwfn input SHA-256, final CP2K input SHA-256, CalculationPlan values,
KIND definitions and requested print sections.

No local Artifact registry is created. The calling Project Pipeline remains
responsible for Artifact registration and Project Run lineage.

## Local real-Multiwfn acceptance (not performed in this repository task)

On a host with a licensed/authorized Multiwfn installation:

1. Set **MULTIWFN_EXECUTABLE** to the installed executable.
2. Run a small real CIF through **generate_cp2k_input_multiwfn()** with the exact
   installed version and a locally checked menu command profile.
3. Verify the raw generated .inp, final .inp, CP2K AST parse, atom order,
   cell, Poisson settings, XC, D3(BJ), MGRID, SCF, Cu/Sn KIND values and Sn-q14.
4. Run the Bader workflow with a genuine electron-density cube and a locally
   validated menu_commands profile; inspect the raw basin report. Do not use a CIF or abstract as a substitute for density.
5. Run ELF/ESP with a valid wavefunction file and verify the resulting cube.
6. For PDOS/LDOS/COHP/Hirshfeld, use the matching input file type and locally
   validated version-specific menu profile, then inspect all expected outputs.
7. Retain **run_record.json**, **.provenance.json**, stdout/stderr and the input /
   output SHA-256 values.

Report this separately from synthetic tests. No real Multiwfn run, CP2K input
execution or CP2K calculation is implied by the tests in this repository.


## CP2K 2025.2 schema references used for the output map

The following CP2K 2025.2 reference pages define the relevant input vocabulary and
physical restrictions:

- [POISSON](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/POISSON.html): \`PERIODIC NONE\` is valid. \`MT\` is available for 0D and 2D systems; CP2K warns that results are wrong if the cell is smaller than twice the cluster size.
- [PAIR_POTENTIAL](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/KG_METHOD/XC/VDW_POTENTIAL/PAIR_POTENTIAL.html): \`DFTD3(BJ)\` is a valid D3 Becke-Johnson damping type; \`REFERENCE_FUNCTIONAL\` supplies the functional-dependent parameters.
- [SCF](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/SCF.html): CP2K exposes separate DIAGONALIZATION, MIXING, OT and SMEAR subsections.
- [MO_MOLDEN](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/MO_MOLDEN.html): writes orbital data in Molden format; section parameters include ON/OFF/print-level modes.
- [E_DENSITY_CUBE](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/E_DENSITY_CUBE.html): emits electronic density; for GPW it is valence-electron density, not an all-electron density.
- [ELF_CUBE](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/ELF_CUBE.html): is the dedicated ELF grid output.
- [HIRSHFELD](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/HIRSHFELD.html): requests Hirshfeld population analysis; this output is not Bader/QTAIM density-basin integration.
- [V_HARTREE_CUBE](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/DFT/PRINT/V_HARTREE_CUBE.html): is the Hartree potential generated by total density and has a documented sign convention. The present ESP pathway avoids treating this raw grid as a standalone physical ESP surface; it requests Molden orbital data for Multiwfn.

These documentation checks support the input vocabulary only. The committed
regression tests exercise a synthetic CP2K input template against
\`cp2k-input-tools\`; no CP2K 2025 executable has accepted the final generated
file in this environment. The MT cell-size warning is documented as a required
scientific check by the CalculationPlan owner; the toolkit currently records
the requested cell and Poisson options but does not infer a safe cell margin
from a CIF on its own.


## Version-specific menu parameter binding

Analysis menu profiles are not arbitrary numeric strings detached from the wrapper arguments. The toolkit substitutes required single-line placeholders into the approved menu profile before launching Multiwfn:

- ESP surface profile: `{surface_isodensity}` (atomic units).
- ELF profile: `{grid_quality}` (1, 2 or 3).
- LDOS profile: `{atom_index}` (one-based).
- COHP / COOP / IBSI profile: `{fragment_1}`, `{fragment_2}` and `{energy_range}`.

A profile missing one of its required placeholders returns `PARAMETER_NOT_CONFIGURED`. Multi-line values and menu lines are rejected to prevent a scientific parameter from injecting additional menu answers. The wrapper records both the template menu sequence and the actual bound command sequence through the Multiwfn run record. The menu sequence itself remains version-specific and must be checked against the exact installed release before it is used.


## CP2K source-file provenance required for post-processing

All high-level post-processing wrappers require both `source_cp2k_input` and `source_cp2k_output` in addition to the immediate Multiwfn analysis input (density Cube or wavefunction file). These two paths must name existing regular files. The runner records each source role, path, byte size and SHA-256 in the same run record as the Multiwfn input, menu commands, stdout/stderr, return code and analysis outputs. Missing CP2K provenance returns `PARAMETER_NOT_CONFIGURED`; missing/unreadable source files return `INPUT_INVALID`. This links a Bader/ELF/ESP/DOS/charge result back to the CP2K input and output that produced the intermediate electronic-structure data.
