from __future__ import annotations

import os
import hashlib
import textwrap
from pathlib import Path

import pytest

from my_sci_toolkit.simulation.multiwfn.runner import (
    MultiwfnRunner,
    bind_menu_commands,
    validate_scalar_density_cube,
    _validate_output,
)
from my_sci_toolkit.simulation.multiwfn.cp2k_input import (
    _apply_config,
    _assign_kind_labels,
    _validate_final_ast,
    generate_cp2k_input_multiwfn,
)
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


def _fake_multiwfn(path: Path) -> Path:
    path.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env python3
            import os
            import pathlib
            import sys
            import time

            print("Multiwfn 2026.7.15")
            stream = sys.stdin.read()
            mode = os.environ.get("MULTIWFN_FAKE_MODE", "success")
            if mode == "timeout":
                time.sleep(4)
            if mode == "write":
                name = os.environ.get("MULTIWFN_FAKE_OUTPUT", "result.molden")
                payload = os.environ.get("MULTIWFN_FAKE_PAYLOAD", "[Molden Format]\\\\n")
                pathlib.Path(name).write_text(payload, encoding="utf-8")
            if mode == "basin":
                print("Basin electron density integration completed")
            print("received menu input characters:", len(stream))
            sys.exit(int(os.environ.get("MULTIWFN_FAKE_RETURN_CODE", "0")))
            """
        ),
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_runner_discovers_env_executable_and_validates_output_sha(tmp_path, monkeypatch):
    exe = _fake_multiwfn(tmp_path / "Multiwfn fake")
    source = tmp_path / "input with spaces.cif"
    source.write_text("data_test\\n_cell_length_a 10\\n", encoding="utf-8")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(exe))
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "write")
    monkeypatch.setenv("MULTIWFN_FAKE_OUTPUT", "result file.molden")
    monkeypatch.setenv(
        "MULTIWFN_FAKE_PAYLOAD",
        "[Molden Format]\n[Atoms] AU\nC 1 6 0 0 0\n[MO]\nSym= A\nEne= -0.5\nSpin= Alpha\nOccup= 2.0\n",
    )
    cp2k_input = tmp_path / "source calculation.inp"
    cp2k_output = tmp_path / "source calculation.out"
    cp2k_input.write_text("&GLOBAL\n PROJECT test\n&END GLOBAL\n", encoding="utf-8")
    cp2k_output.write_text("CP2K| version 2025.2\n", encoding="utf-8")

    result = MultiwfnRunner().run_commands(
        source,
        ["cp2k", "target file.inp", "0"],
        output_dir=tmp_path / "work directory",
        expected_outputs=["result file.molden"],
        provenance_files={"original_cp2k_input": cp2k_input, "original_cp2k_output": cp2k_output},
        workflow="fake-version-test",
    )

    assert result["status"] == "SUCCESS"
    assert result["tool_version"] == "2026.7.15"
    assert result["returncode"] == 0
    output = Path(result["output_artifacts"][0]["path"])
    assert output.name == "result file.molden"
    assert result["output_artifacts"][0]["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert Path(result["run_record_path"]).is_file()
    assert Path(result["run_record_path"]).parent == Path(result["run_directory"])
    sources = {item["role"]: item["sha256"] for item in result["input_files"]}
    assert sources["original_cp2k_input"] == hashlib.sha256(cp2k_input.read_bytes()).hexdigest()
    assert sources["original_cp2k_output"] == hashlib.sha256(cp2k_output.read_bytes()).hexdigest()


@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_runner_does_not_accept_zero_return_code_without_expected_output(tmp_path, monkeypatch):
    exe = _fake_multiwfn(tmp_path / "Multiwfn")
    source = tmp_path / "input.cif"
    source.write_text("data_test\\n", encoding="utf-8")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(exe))
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "success")

    result = MultiwfnRunner().run_commands(source, ["1"], output_dir=tmp_path / "runs")
    assert result["returncode"] == 0
    assert result["status"] == "OUTPUT_MISSING"


@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_runner_reports_nonzero_exit_and_timeout(tmp_path, monkeypatch):
    exe = _fake_multiwfn(tmp_path / "Multiwfn")
    source = tmp_path / "input.cif"
    source.write_text("data_test\\n", encoding="utf-8")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(exe))
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "success")
    monkeypatch.setenv("MULTIWFN_FAKE_RETURN_CODE", "7")
    failed = MultiwfnRunner().run_commands(
        source, ["1"], output_dir=tmp_path / "failed", expected_outputs=["out.dat"]
    )
    assert failed["status"] == "PROCESS_FAILED"
    assert failed["returncode"] == 7

    monkeypatch.setenv("MULTIWFN_FAKE_RETURN_CODE", "0")
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "timeout")
    timed = MultiwfnRunner().run_commands(
        source, ["1"], output_dir=tmp_path / "timed", timeout_sec=1,
        expected_outputs=["out.dat"],
    )
    assert timed["status"] == "TIMEOUT"


@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_runner_validates_cube_and_molden_contents(tmp_path, monkeypatch):
    exe = _fake_multiwfn(tmp_path / "Multiwfn")
    source = tmp_path / "input.cif"
    source.write_text("data_test\\n", encoding="utf-8")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(exe))
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "write")
    monkeypatch.setenv("MULTIWFN_FAKE_OUTPUT", "bad.cube")
    monkeypatch.setenv("MULTIWFN_FAKE_PAYLOAD", "not a cube")

    invalid = MultiwfnRunner().run_commands(
        source, ["5"], output_dir=tmp_path / "invalid",
        expected_outputs=["bad.cube"],
    )
    assert invalid["status"] == "OUTPUT_INVALID"
    assert invalid["validation_report"]["passed"] is False

    monkeypatch.setenv("MULTIWFN_FAKE_OUTPUT", "result.molden")
    monkeypatch.setenv("MULTIWFN_FAKE_PAYLOAD", "[Molden Format]\\n[Atoms] AU\\nC 1 6 0 0 0\\n[MO]\\nSym= A\\nEne= -0.5\\nSpin= Alpha\\nOccup= 2.0\\n")
    valid = MultiwfnRunner().run_commands(
        source, ["5"], output_dir=tmp_path / "valid",
        expected_outputs=["result.molden"],
    )
    assert valid["status"] == "SUCCESS"


@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_runner_honours_authoritative_explicit_path_and_input_validation(tmp_path, monkeypatch):
    valid_exe = _fake_multiwfn(tmp_path / "Multiwfn")
    missing_exe = tmp_path / "missing" / "Multiwfn.exe"
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(valid_exe))
    assert MultiwfnRunner(missing_exe).executable_path is None

    bad_input = tmp_path / "missing.cif"
    result = MultiwfnRunner(valid_exe).run_commands(
        bad_input, ["1"], output_dir=tmp_path / "runs"
    )
    assert result["status"] == "INPUT_INVALID"


def test_finite_system_ast_application_preserves_sn_q14_and_limits_outputs():
    config = {
        "expected_multiwfn_version": "2026.7.15",
        "target_cp2k_version": "2025.2",
        "project_name": "CuSn_cluster",
        "print_level": "LOW",
        "run_type": "ENERGY",
        "cell": {"a": 24.0, "b": 24.0, "c": 24.0, "alpha": 90.0, "beta": 90.0, "gamma": 90.0},
        "cell_periodicity": "NONE",
        "poisson_periodicity": "NONE",
        "poisson_solver": "MT",
        "total_charge": 0,
        "multiplicity": 2,
        "uks": True,
        "xc_functional": "PBE",
        "dispersion_model": "DFTD3(BJ)",
        "dispersion_reference_functional": "PBE",
        "dispersion_parameter_file": "dftd3.dat",
        "cutoff_ry": 450,
        "rel_cutoff_ry": 60,
        "scf_guess": "ATOMIC",
        "scf_method": "DIAGONALIZATION",
        "eps_scf": 1e-7,
        "max_scf": 120,
        "ot_minimizer": None,
        "ot_preconditioner": None,
        "smearing": {"method": "FERMI_DIRAC", "temperature_k": 300},
        "mixing": {"method": "BROYDEN_MIXING", "alpha": 0.3, "n_buffer": 5},
        "added_mos": 12,
        "basis_file_name": "BASIS_MOLOPT",
        "potential_file_name": "GTH_POTENTIALS",
        "postprocessing": ["BADER", "ELF"],
    }
    kinds = {
        "Cu": {"element": "Cu", "basis_set": "DZVP-MOLOPT-SR-GTH", "potential": "GTH-PBE-q11", "valence_electrons": 11},
        "Sn": {"element": "Sn", "basis_set": "DZVP-MOLOPT-SR-GTH", "potential": "GTH-PBE-q14", "valence_electrons": 14},
    }
    tree = {
        "+GLOBAL": {},
        "+FORCE_EVAL": [{
            "+DFT": {
                "+MGRID": {},
                "+POISSON": {},
                "+SCF": {},
                "+XC": {"+XC_FUNCTIONAL": {"+PBE": {}}},
            },
            "+SUBSYS": {
                "+CELL": {},
                "+COORD": {"*": [["Cu", "0", "0", "0"], ["Sn", "1", "1", "1"]]},
            },
        }],
    }
    applied = _apply_config(tree, config, kinds, None)
    report = _validate_final_ast(tree, config, kinds)

    force_eval = tree["+FORCE_EVAL"][0]
    subsys = force_eval["+SUBSYS"]
    dft = force_eval["+DFT"]
    actual_kinds = {item["_"]: item for item in subsys["+KIND"]}
    assert actual_kinds["Sn"]["POTENTIAL"] == "GTH-PBE-q14"
    assert actual_kinds["Cu"]["POTENTIAL"] == "GTH-PBE-q11"
    assert subsys["+COORD"]["*"][1][0] == "Sn"
    assert dft["+POISSON"]["POISSON_SOLVER"] == "MT"
    assert dft["+POISSON"]["PERIODIC"] == "NONE"
    assert dft["+XC"]["+VDW_POTENTIAL"]["+PAIR_POTENTIAL"]["TYPE"] == "DFTD3(BJ)"
    assert set(applied["cp2k_print_sections"]) == {"E_DENSITY_CUBE", "MO_MOLDEN"}
    assert applied["cp2k_print_levels"] == {"E_DENSITY_CUBE": "ON", "MO_MOLDEN": "ON"}
    assert report["passed"] is True


def test_generation_fails_on_missing_scientific_parameters_before_tool_discovery(tmp_path, monkeypatch):
    source = tmp_path / "structure.cif"
    source.write_text("data_test\\n", encoding="utf-8")

    def unexpected_runner(*args, **kwargs):
        raise AssertionError("Multiwfn must not be invoked with incomplete scientific configuration")

    monkeypatch.setattr("my_sci_toolkit.simulation.multiwfn.cp2k_input.MultiwfnRunner", unexpected_runner)
    result = generate_cp2k_input_multiwfn(
        source,
        tmp_path / "generated.inp",
        calculation_config={"expected_multiwfn_version": "2026.7.15"},
        kind_definitions={},
        menu_commands=[],
    )
    assert result["status"] == "PARAMETER_NOT_CONFIGURED"
    assert not (tmp_path / "generated.inp").exists()



def test_missing_executable_is_an_explicit_status_not_a_builder_fallback(tmp_path, monkeypatch):
    source = tmp_path / "structure.cif"
    source.write_text("data_test\n", encoding="utf-8")
    monkeypatch.delenv("MULTIWFN_EXECUTABLE", raising=False)
    monkeypatch.setenv("PATH", "")
    runner = MultiwfnRunner()
    assert runner.executable_path is None
    result = runner.run_commands(source, ["cp2k"], output_dir=tmp_path / "runs")
    assert result["status"] == "EXECUTABLE_NOT_FOUND"


def test_postprocessing_rejects_wrong_input_classes_and_unverified_menu_profiles(tmp_path):
    cif = tmp_path / "structure.cif"
    cif.write_text("data_test\n", encoding="utf-8")
    density = tmp_path / "density.cube"
    density.write_text("cube\ncomment\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8\n", encoding="utf-8")

    assert run_bader_charge_analysis(cif)["status"] == "INPUT_INVALID"
    assert run_esp_surface_analysis(cif)["status"] == "INPUT_INVALID"
    assert generate_elf_grid(cif)["status"] == "INPUT_INVALID"
    assert calculate_cohp_fragments(cif)["status"] == "INPUT_INVALID"
    assert calculate_ldos_atom(cif, 1)["status"] == "INPUT_INVALID"
    assert calculate_pdos(cif, menu_commands=["1"], expected_outputs=["pdos.dat"], expected_multiwfn_version="2026.7.15")["status"] == "INPUT_INVALID"
    assert run_hirshfeld_charge_analysis(cif, menu_commands=["1"], expected_outputs=["hirshfeld.txt"])["status"] == "INPUT_INVALID"

    # Provenance is mandatory even before the installed-version menu profile is considered.
    assert run_bader_charge_analysis(
        density, density_kind="electron_density", expected_multiwfn_version="2026.7.15"
    )["status"] == "PARAMETER_NOT_CONFIGURED"
    cp2k_input = tmp_path / "calc.inp"
    cp2k_output = tmp_path / "calc.out"
    cp2k_input.write_text("&GLOBAL\\n PROJECT test\\n&END GLOBAL\\n", encoding="utf-8")
    cp2k_output.write_text("CP2K version 2025.2\\n", encoding="utf-8")
    sources = {"source_cp2k_input": cp2k_input, "source_cp2k_output": cp2k_output}
    assert run_bader_charge_analysis(
        density, density_kind="electron_density", expected_multiwfn_version="2026.7.15", **sources
    )["status"] == "PARAMETER_NOT_CONFIGURED"
    result_without_binary = run_bader_charge_analysis(
        density,
        density_kind="electron_density",
        grid_quality=3,
        valence_electrons={"Cu": 11, "Sn": 14},
        expected_atoms=[(1, "Cu"), (2, "Sn")],
        expected_electron_count=25,
        expected_total_charge=0,
        expected_multiwfn_version="2026.7.15",
        menu_commands=["17", "{grid_quality}", "7"],
        multiwfn_path=tmp_path / "missing" / "Multiwfn.exe",
        **sources,
    )
    assert result_without_binary["status"] == "EXECUTABLE_NOT_FOUND"


def test_esp_elf_and_ldos_require_installed_version_menu_profiles(tmp_path):
    sources = {"source_cp2k_input": "calc.inp", "source_cp2k_output": "calc.out"}
    molden = tmp_path / "wavefunction.molden"
    molden.write_text("[Molden Format]\n[Atoms] AU\nC 1 6 0 0 0\n[MO]\nSym= A\nEne= -0.5\nSpin= Alpha\nOccup= 2.0\n", encoding="utf-8")
    assert run_esp_surface_analysis(
        molden, surface_isodensity=0.001, expected_multiwfn_version="2026.7.15", **sources
    )["status"] == "UNSUPPORTED_WORKFLOW"
    assert generate_elf_grid(
        molden, expected_multiwfn_version="2026.7.15", **sources
    )["status"] == "UNSUPPORTED_WORKFLOW"
    assert calculate_ldos_atom(molden, 1, menu_commands=["10", "2"])["status"] == "PARAMETER_NOT_CONFIGURED"



@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_fake_multiwfn_then_real_cp2k_input_tools_ast_roundtrip(tmp_path, monkeypatch):
    pytest.importorskip("cp2k_input_tools.parser")
    cif = tmp_path / "real structure.cif"
    cif.write_text("data_synthetic\\n", encoding="utf-8")
    template = tmp_path / "multiwfn raw CP2K.inp"
    template.write_text(
        """&GLOBAL
  PROJECT raw_multiwfn
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
&END GLOBAL
&FORCE_EVAL
  METHOD Quickstep
  &DFT
    BASIS_SET_FILE_NAME BASIS_MOLOPT
    POTENTIAL_FILE_NAME GTH_POTENTIALS
    CHARGE 0
    MULTIPLICITY 1
    UKS .FALSE.
    &MGRID
      CUTOFF 400
      REL_CUTOFF 60
    &END MGRID
    &POISSON
      PERIODIC XYZ
      PSOLVER PERIODIC
    &END POISSON
    &SCF
      SCF_GUESS ATOMIC
      EPS_SCF 1.0E-6
      MAX_SCF 60
      &OT ON
        MINIMIZER DIIS
        PRECONDITIONER FULL_ALL
      &END OT
    &END SCF
    &XC
      &XC_FUNCTIONAL
        &PBE
        &END PBE
      &END XC_FUNCTIONAL
      &VDW_POTENTIAL
        POTENTIAL_TYPE PAIR_POTENTIAL
        &PAIR_POTENTIAL
          TYPE DFTD3
          PARAMETER_FILE_NAME dftd3.dat
          REFERENCE_FUNCTIONAL PBE
        &END PAIR_POTENTIAL
      &END VDW_POTENTIAL
    &END XC
  &END DFT
  &SUBSYS
    &CELL
      ABC 10 10 10
      ALPHA_BETA_GAMMA 90 90 90
      PERIODIC XYZ
    &END CELL
    &COORD
      Cu 0.0 0.0 0.0
      Sn 1.0 1.0 1.0
    &END COORD
    &KIND Cu
      ELEMENT Cu
      BASIS_SET DZVP-MOLOPT-SR-GTH
      POTENTIAL GTH-PBE-q11
    &END KIND
    &KIND Sn
      ELEMENT Sn
      BASIS_SET DZVP-MOLOPT-SR-GTH
      POTENTIAL GTH-PBE-q14
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
""",
        encoding="utf-8",
    )
    exe = tmp_path / "fake Multiwfn"
    exe.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env python3
            import os
            import pathlib
            import sys
            print("Multiwfn 2026.7.15")
            commands = sys.stdin.read().splitlines()
            if commands == ["q"]:
                sys.exit(0)
            if len(commands) < 3 or commands[0].strip().lower() != "cp2k":
                sys.exit(9)
            pathlib.Path(commands[1]).write_text(
                pathlib.Path(os.environ["MULTIWFN_CP2K_TEMPLATE"]).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            """
        ),
        encoding="utf-8",
    )
    exe.chmod(0o755)
    monkeypatch.setenv("MULTIWFN_CP2K_TEMPLATE", str(template))

    config = {
        "expected_multiwfn_version": "2026.7.15",
        "target_cp2k_version": "2025.2",
        "project_name": "CuSn_cluster",
        "print_level": "LOW",
        "run_type": "ENERGY",
        "cell": {"a": 24.0, "b": 24.0, "c": 24.0, "alpha": 90.0, "beta": 90.0, "gamma": 90.0},
        "cell_periodicity": "NONE",
        "poisson_periodicity": "NONE",
        "poisson_solver": "MT",
        "total_charge": 0,
        "multiplicity": 2,
        "uks": True,
        "xc_functional": "PBE",
        "dispersion_model": "DFTD3(BJ)",
        "dispersion_reference_functional": "PBE",
        "dispersion_parameter_file": "dftd3.dat",
        "cutoff_ry": 450,
        "rel_cutoff_ry": 60,
        "scf_guess": "ATOMIC",
        "scf_method": "DIAGONALIZATION",
        "eps_scf": 1e-7,
        "max_scf": 120,
        "ot_minimizer": None,
        "ot_preconditioner": None,
        "smearing": {"method": "FERMI_DIRAC", "temperature_k": 300},
        "mixing": {"method": "BROYDEN_MIXING", "alpha": 0.3, "n_buffer": 5},
        "added_mos": 12,
        "basis_file_name": "BASIS_MOLOPT",
        "potential_file_name": "GTH_POTENTIALS",
        "postprocessing": ["BADER", "ELF"],
    }
    kinds = {
        "Cu": {"element": "Cu", "basis_set": "DZVP-MOLOPT-SR-GTH", "potential": "GTH-PBE-q11", "valence_electrons": 11},
        "Sn": {"element": "Sn", "basis_set": "DZVP-MOLOPT-SR-GTH", "potential": "GTH-PBE-q14", "valence_electrons": 14},
    }
    result = generate_cp2k_input_multiwfn(
        cif,
        tmp_path / "generated" / "cp2k.inp",
        calculation_config=config,
        kind_definitions=kinds,
        menu_commands=["1", "1"],
        multiwfn_path=exe,
    )
    assert result["status"] == "SUCCESS", result
    assert Path(result["raw_generated_input"]).is_file()
    assert Path(result["output_file"]).is_file()
    assert Path(result["provenance_path"]).is_file()
    assert result["output_sha256"] == hashlib.sha256(Path(result["output_file"]).read_bytes()).hexdigest()
    final_text = Path(result["output_file"]).read_text(encoding="utf-8").upper()
    assert "GTH-PBE-Q14" in final_text
    assert "PERIODIC NONE" in final_text
    assert "POISSON_SOLVER MT" in final_text
    assert "DFTD3(BJ)" in final_text



@pytest.mark.skipif(os.name == "nt", reason="POSIX fake-executable process fixture")
def test_version_preflight_rejects_menu_profile_before_sending_menu_indices(tmp_path, monkeypatch):
    exe = _fake_multiwfn(tmp_path / "Multiwfn")
    source = tmp_path / "input.cif"
    source.write_text("data_test\n", encoding="utf-8")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(exe))
    monkeypatch.setenv("MULTIWFN_FAKE_MODE", "success")

    result = MultiwfnRunner().run_commands(
        source,
        ["cp2k", "production.inp", "menu-option-7"],
        output_dir=tmp_path / "version-check",
        expected_version="3.8",
        expected_outputs=["production.inp"],
    )
    assert result["status"] == "UNSUPPORTED_WORKFLOW"
    assert result["version_probe"]["tool_version"] == "2026.7.15"
    assert result["version_probe"]["command_sequence"] == ["q"]
    assert "run_directory" not in result



def test_menu_profile_binds_scientific_parameters_and_rejects_unbound_values():
    rendered, missing = bind_menu_commands(
        ["12", "{fragment_1}", "13", "{fragment_2}", "{energy_range}"],
        {
            "fragment_1": "e Cu",
            "fragment_2": "e Sn",
            "energy_range": "-10,5,0.05",
        },
    )
    assert missing == []
    assert rendered == ["12", "e Cu", "13", "e Sn", "-10,5,0.05"]

    rendered, missing = bind_menu_commands(
        ["10", "{atom_index}"],
        {"atom_index": "7", "grid_quality": "2"},
    )
    assert rendered is None
    assert missing == ["grid_quality"]

    rendered, missing = bind_menu_commands(
        ["10", "{atom_index}"],
        {"atom_index": "7\nq"},
    )
    assert rendered is None
    assert missing == ["atom_index"]



def test_executable_path_resolution_supports_paths_with_spaces_and_windows_exe_names(tmp_path, monkeypatch):
    executable = tmp_path / "Program Files" / "Multiwfn.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"placeholder executable path for resolver test")
    monkeypatch.setenv("MULTIWFN_EXECUTABLE", str(executable))
    runner = MultiwfnRunner()
    assert runner.executable_path == executable.resolve()

    monkeypatch.delenv("MULTIWFN_EXECUTABLE")
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.multiwfn.runner.shutil.which",
        lambda name: str(executable) if name == "Multiwfn.exe" else None,
    )
    discovered = MultiwfnRunner()
    assert discovered.executable_path == executable.resolve()



def test_cif_atom_labels_map_to_element_kind_definitions_without_cross_element_mixup():
    coordinate_section = {
        "*": [
            ["Cu1", "0.0", "0.0", "0.0"],
            ["Sn2", "1.0", "1.0", "1.0"],
        ]
    }
    kinds = {
        "Cu": {"element": "Cu", "basis_set": "BASIS_CU", "potential": "GTH-PBE-q11", "valence_electrons": 11},
        "Sn": {"element": "Sn", "basis_set": "BASIS_SN", "potential": "GTH-PBE-q14", "valence_electrons": 14},
    }
    atom_count, labels = _assign_kind_labels(coordinate_section, kinds, None)
    assert atom_count == 2
    assert labels == ["Cu", "Sn"]
    assert coordinate_section["*"][0][0] == "Cu"
    assert coordinate_section["*"][1][0] == "Sn"



def test_scalar_cube_validation_accepts_negative_voxel_count_unit_marker(tmp_path):
    cube = tmp_path / "density.cube"
    cube.write_text(
        "cube title\ncomment\n0 0 0 0\n-2 1 0 0\n2 0 1 0\n2 0 0 1\n"
        "0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8\n",
        encoding="utf-8",
    )
    assert validate_scalar_density_cube(cube) == (True, "VALID_SCALAR_DENSITY_GRID")


def test_cp2k_output_validator_accepts_unnamed_end_sections_for_ast_followup(tmp_path):
    cp2k_input = tmp_path / "minimal.inp"
    cp2k_input.write_text(
        "&GLOBAL\n&END\n&FORCE_EVAL\n&SUBSYS\n&END\n&END\n",
        encoding="utf-8",
    )
    assert _validate_output(cp2k_input, "cp2k_input") == (True, "VALID")



def test_bader_wrapper_parses_density_basin_table_and_runs_true_validation(tmp_path, monkeypatch):
    from my_sci_toolkit.simulation.multiwfn import charge_bader

    cube = tmp_path / "density.cube"
    cube.write_text(
        "cube title\ncomment\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n"
        + "0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8\n",
        encoding="utf-8",
    )
    cp2k_input = tmp_path / "calc.inp"
    cp2k_output = tmp_path / "calc.out"
    cp2k_input.write_text("&GLOBAL\n PROJECT bader\n&END GLOBAL\n", encoding="utf-8")
    cp2k_output.write_text("CP2K version 2025.2\n", encoding="utf-8")

    class FakeRunner:
        def __init__(self, executable=None):
            self.executable = executable

        def run_commands(self, **kwargs):
            assert kwargs["expected_version"] == "2026.7.15"
            return {
                "status": "SUCCESS",
                "stdout": (
                    "Atomic charges after normalization and atomic volumes\n"
                    "1 (Cu) Charge: 0.1 Volume: 12.0 Bohr^3\n"
                    "2 (Sn) Charge: -0.1 Volume: 10.0 Bohr^3\n"
                    "Normalization factor of the integral of electron density is 1.0\n"
                ),
                "stderr": "",
                "returncode": 0,
                "input_files": kwargs["provenance_files"],
            }

    monkeypatch.setattr(charge_bader, "MultiwfnRunner", FakeRunner)
    result = charge_bader.run_bader_charge_analysis(
        cube,
        menu_commands=["17", "1", "{grid_quality}", "7"],
        expected_multiwfn_version="2026.7.15",
        density_kind="valence_electron_density",
        grid_quality=3,
        valence_electrons={"Cu": 11, "Sn": 14},
        expected_atoms=[(1, "Cu"), (2, "Sn")],
        expected_electron_count=25,
        expected_total_charge=0,
        source_cp2k_input=cp2k_input,
        source_cp2k_output=cp2k_output,
    )
    assert result["status"] == "SUCCESS"
    assert result["bader_validation"]["passed"] is True
    assert list(result["bader_results"]["bader_population"]) == pytest.approx([10.9, 14.1])
    assert list(result["bader_results"]["atom_id"]) == [1, 2]
