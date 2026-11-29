from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from my_sci_toolkit.simulation.cp2k import (
    CP2KInputBuilder,
    validate_cp2k_input,
    validate_cp2k_output,
    estimate_hirshfeld_charges,
    validate_bader_true_results,
    read_cube,
    validate_cube_compatibility,
    subtract_cube_fields,
    detect_vacuum_plateau,
    validate_vacuum_energy_reference,
    ase_harmonic_thermochemistry,
)
from my_sci_toolkit.viz import apply_figure_profile, add_panel_label, save_figure_profiled


def test_finite_builder_adds_explicit_cluster_controls_and_kind_specific_basis():
    builder = CP2KInputBuilder(project_name="synthetic_cluster", run_type="ENERGY")
    atoms = [("Cu_a", 0.0, 0.0, 0.0), ("Cu_b", 1.0, 0.0, 0.0)]
    kinds = {
        "Cu_a": {"element":"Cu","basis_set":"BASIS-A","potential":"POT-A","valence_electrons":11},
        "Cu_b": {"element":"Cu","basis_set":"BASIS-B","potential":"POT-B","valence_electrons":11},
    }
    text = builder.build_finite_system(
        atoms, {"a":12,"b":12,"c":12}, kind_definitions=kinds,
        cell_periodicity="NONE", poisson_periodicity="NONE", poisson_solver="MT",
        total_charge=0, multiplicity=1, center_coordinates=True,
        xc_functional="PBE", dispersion_model="DFTD3(BJ)",
        dispersion_reference_functional="PBE", cutoff_ry=450,
        scf_method="DIAGONALIZATION", smearing={"temperature_k":300},
        added_mos=6, mixing={"alpha":0.3}, print_sections=["E_DENSITY_CUBE","PDOS"],
    )
    assert "PERIODIC NONE" in text and "PSOLVER MT" in text
    assert "&KIND Cu_a" in text and "BASIS-A" in text
    assert "&KIND Cu_b" in text and "BASIS-B" in text
    assert "&DIAGONALIZATION T" in text
    assert "&SMEAR ON" in text and "&MIXING ON" in text
    assert "ELECTRONIC_TEMPERATURE [K] 300" in text
    assert "ADDED_MOS 6" in text and "&PDOS" in text
    assert text.index("    &END XC") < text.index("    &PRINT") < text.index("    &END PRINT") < text.index("  &END DFT")
    assert text.count("      Cu_") == 2


def test_triclinic_finite_cell_centers_coordinates_at_parallelepiped_center():
    builder = CP2KInputBuilder(project_name="triclinic_cluster", run_type="ENERGY")
    text = builder.build_finite_system(
        [("H", 0.0, 0.0, 0.0)],
        {"a":10,"b":10,"c":10,"alpha":90,"beta":90,"gamma":60},
        kind_definitions={"H":{"element":"H","basis_set":"B","potential":"P","valence_electrons":1}},
        total_charge=0, multiplicity=2, uks=True, center_coordinates=True,
    )
    coordinate_line = next(line for line in text.splitlines() if line.strip().startswith("H "))
    values = [float(value) for value in coordinate_line.split()[1:4]]
    assert values == pytest.approx([7.5, 4.3301270189, 5.0], abs=1e-8)


def test_finite_builder_rejects_missing_kind_bad_parity_and_ot_mixing():
    builder = CP2KInputBuilder(project_name="invalid_cluster", run_type="ENERGY")
    with pytest.raises(ValueError, match="KIND definitions"):
        builder.build_finite_system([("X",0,0,0)],{"a":10,"b":10,"c":10},kind_definitions={})
    kinds={"H":{"element":"H","basis_set":"B","potential":"P","valence_electrons":1}}
    with pytest.raises(ValueError, match="parity"):
        builder.build_finite_system([("H",0,0,0)],{"a":10,"b":10,"c":10},
                                    kind_definitions=kinds,total_charge=0,multiplicity=1)
    cu={"Cu":{"element":"Cu","basis_set":"B","potential":"P","valence_electrons":11}}
    with pytest.raises(ValueError, match="require DIAGONALIZATION"):
        builder.build_finite_system([("Cu",0,0,0)],{"a":10,"b":10,"c":10},
                                    kind_definitions=cu,mixing={"alpha":0.3})


def test_task_aware_output_validation_requires_normal_termination_and_task_evidence(tmp_path):
    log=tmp_path/"calc.out"
    header="CP2K version 2025.2\nSCF run converged\nENERGY| Total FORCE_EVAL ( QS ) energy (a.u.): -1.0\n"
    log.write_text(header,encoding="utf-8")
    assert validate_cp2k_output(log,"ENERGY")["status"]=="failed_or_incomplete"
    log.write_text(header+"PROGRAM ENDED AT now\n",encoding="utf-8")
    assert validate_cp2k_output(log,"ENERGY")["status"]=="passed"
    assert validate_cp2k_output(log,"GEO_OPT")["geometry_optimization_completed"] is False


def test_true_bader_validation_and_approximate_hirshfeld_estimate_are_distinct():
    bader=pd.DataFrame({"atom_id":[1,2],"element":["H","O"],"bader_population":[1.0,6.0]})
    result=validate_bader_true_results(bader,expected_atoms=[(1,"H"),(2,"O")],expected_electron_count=7.0)
    assert result["passed"] and result["method"]=="true_bader_density_basin"
    with pytest.raises(ValueError,match="atom order"):
        validate_bader_true_results(bader.iloc[::-1],expected_atoms=[(1,"H"),(2,"O")])
    hirshfeld=pd.DataFrame({"atom_id":[1,2],"element":["H","O"],"net_charge":[0.2,-0.1]})
    estimated=estimate_hirshfeld_charges(
        hirshfeld,valence_electrons={"H":1,"O":6},scaling_factors={"H":1.5,"O":2.0}
    )
    assert estimated["charge_method"].iloc[0]=="approximate_calibrated_hirshfeld_estimate"
    assert estimated["charge_residual"].iloc[0]==pytest.approx(0.1)
    assert "bader_population" not in estimated.columns


def test_cube_subtraction_requires_identical_grid_and_atom_mapping(tmp_path):
    def write_cube(path, atomic_number=1, origin="0 0 0", x_count=2, x_vector="1 0 0"):
        values=" ".join(str(0.1 * (i + 1)) for i in range(x_count * 4))
        path.write_text("\n".join([
            "cube synthetic", "density fixture", f"1 {origin}",
            f"{x_count} {x_vector}", "2 0 1 0", "2 0 0 1",
            f"{atomic_number} {atomic_number}.0 0.0 0.0 0.0", values,
        ])+"\n",encoding="utf-8")
    first=tmp_path/"first.cube"; second=tmp_path/"second.cube"
    write_cube(first); write_cube(second)
    a,b=read_cube(first),read_cube(second)
    assert validate_cube_compatibility(a,b)["compatible"]
    assert np.allclose(subtract_cube_fields(a,b),0)
    for kwargs, reason in [
        ({"atomic_number": 8}, "atom_mapping_mismatch"),
        ({"origin": "0.1 0 0"}, "origin_mismatch"),
        ({"x_count": 3}, "grid_dimensions_mismatch"),
        ({"x_vector": "1.1 0 0"}, "voxel_vectors_mismatch"),
    ]:
        write_cube(second, **kwargs)
        report = validate_cube_compatibility(a, read_cube(second))
        assert any(reason in item for item in report["reasons"])
        with pytest.raises(ValueError, match="incompatible"):
            subtract_cube_fields(a, read_cube(second))


def test_cube_coordinate_unit_sign_is_preserved_and_mixed_units_are_rejected(tmp_path):
    def write_cube(path, signed_count):
        path.write_text("\n".join([
            "cube", "unit fixture", "1 0 0 0",
            f"{signed_count} 1 0 0", f"{signed_count} 0 1 0", f"{signed_count} 0 0 1",
            "1 1.0 0.0 0.0 0.0", "0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8",
        ])+"\n",encoding="utf-8")
    ang=tmp_path/"angstrom.cube"; bohr=tmp_path/"bohr.cube"
    write_cube(ang,2); write_cube(bohr,-2)
    a,b=read_cube(ang),read_cube(bohr)
    assert a["coordinate_unit"]=="angstrom"
    assert b["coordinate_unit"]=="bohr"
    with pytest.raises(ValueError,match="coordinate_unit_mismatch"):
        subtract_cube_fields(a,b)
    mixed=tmp_path/"mixed.cube"
    mixed.write_text("\n".join([
        "cube","mixed fixture","1 0 0 0","2 1 0 0","-2 0 1 0","2 0 0 1",
        "1 1.0 0.0 0.0 0.0","0.1 0.2 0.3 0.4",
    ])+"\n",encoding="utf-8")
    with pytest.raises(ValueError,match="mixed coordinate-unit signs"):
        read_cube(mixed)


def test_vacuum_plateau_and_energy_reference_require_cp2k_source_sign_and_zero():
    plateau=detect_vacuum_plateau(
        [0,1,2,3,4],[1.0,2.0,2.001,2.0,2.001],
        z_min=1,z_max=4,max_spread=0.01,max_abs_slope=0.01,
    )
    assert plateau["passed"]
    metadata = {
        "potential_source": "CP2K_V_HARTREE_CUBE",
        "electronic_method": "QS",
        "basis_formalism": "GPW",
        "poisson_solver": "MT",
        "poisson_periodicity": "NONE",
        "potential_sign_corrected": True,
    }
    accepted=validate_vacuum_energy_reference(
        potential_quantity="electrostatic_potential",
        reference_zero="isolated_0d_mt_zero_at_infinity",
        plateau_report=plateau,reference_energy_eV=3.2,**metadata,
    )
    assert accepted["supported"]
    assert accepted["vacuum_minus_fermi_eV"] == pytest.approx(3.2)
    assert accepted["plateau_report"]["passed"]

    # A generic Hartree/density cube or an unspecified zero must not pass.
    rejected=validate_vacuum_energy_reference(
        potential_quantity="density",
        reference_zero="unknown",plateau_report=plateau,reference_energy_eV=3.2,
        **metadata,
    )
    assert not rejected["supported"]
    bad_sign=validate_vacuum_energy_reference(
        potential_quantity="electrostatic_potential",
        reference_zero="isolated_0d_mt_zero_at_infinity",
        plateau_report=plateau,reference_energy_eV=3.2,
        **{**metadata, "potential_sign_corrected": False},
    )
    assert not bad_sign["supported"]
    missing_source=validate_vacuum_energy_reference(
        potential_quantity="electrostatic_potential",
        reference_zero="isolated_0d_mt_zero_at_infinity",
        plateau_report=plateau,reference_energy_eV=3.2,
        poisson_solver="MT",poisson_periodicity="NONE",potential_sign_corrected=True,
    )
    assert not missing_source["supported"]

    unstable = detect_vacuum_plateau(
        [0, 1, 2, 3, 4], [1.0, 1.4, 1.8, 2.2, 2.6],
        z_min=1, z_max=4, max_spread=0.01, max_abs_slope=0.01,
    )
    assert not unstable["passed"]
    no_plateau = validate_vacuum_energy_reference(
        potential_quantity="electrostatic_potential",
        reference_zero="isolated_0d_mt_zero_at_infinity",
        plateau_report=unstable, reference_energy_eV=3.2,**metadata,
    )
    assert not no_plateau["supported"]
    with pytest.raises(ValueError, match="finite"):
        detect_vacuum_plateau(
            [0, 1, 2], [1.0, 1.0, 1.0],
            z_min=0, z_max=2, max_spread=float("nan"), max_abs_slope=0.01,
        )


def test_explicit_figure_profile_can_export_and_reject_unknown_keys(tmp_path):
    profile={"background":"white","width_in":3.3,"height_in":2.4,"font_family":"Arial",
             "font_size":7,"palette":"nature","dpi":300,"panel_label_size":8}
    assert apply_figure_profile(profile)["dpi"]==300
    fig,ax=plt.subplots()
    add_panel_label(ax,"a",profile)
    target=save_figure_profiled(fig,tmp_path/"synthetic.png",profile,metadata={"Creator":"synthetic-test"})
    assert target.exists()
    assert fig.get_size_inches()[0]==pytest.approx(3.3)
    plt.close(fig)
    with pytest.raises(ValueError,match="unknown figure profile"):
        apply_figure_profile({"project_default":True})


def test_ase_wrapper_requires_explicit_mode_scope_and_optional_runtime():
    with pytest.raises(ValueError,match="selected_atom_indices"):
        ase_harmonic_thermochemistry([100,200],temperature_K=298.15,mode_scope="adsorbate_subspace")
    try:
        result=ase_harmonic_thermochemistry([100,200,300],temperature_K=298.15,mode_scope="full_system")
    except ImportError:
        pytest.skip("ASE optional dependency is not installed in the CI core environment")
    assert result["thermochemistry_engine"]=="ASE HarmonicThermo"
    assert result["temperature_K"]==298.15
    assert result["ideal_gas_treatment"] is False


def test_cp2k_input_linter_wrapper_reports_optional_dependency(monkeypatch,tmp_path):
    source=tmp_path/"input.inp"
    source.write_text("&GLOBAL\n&END GLOBAL\n",encoding="utf-8")
    monkeypatch.setattr("my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",lambda name: None)
    with pytest.raises(FileNotFoundError,match="cp2klint"):
        validate_cp2k_input(source)



def test_cp2k_task_success_criteria_are_distinct_and_require_final_geo_forces(tmp_path):
    log = tmp_path / "task.out"
    base = (
        "CP2K version 2025.2\nSCF run converged\n"
        "ENERGY| Total FORCE_EVAL ( QS ) energy (a.u.): -10.0\n"
    )
    log.write_text(base, encoding="utf-8")
    assert validate_cp2k_output(log, "ENERGY")["status"] == "failed_or_incomplete"

    log.write_text(base + "PROGRAM ENDED AT now\nWARNING test warning\n", encoding="utf-8")
    energy = validate_cp2k_output(log, "ENERGY")
    assert energy["status"] == "passed"
    assert energy["warning_count"] == 1

    forces = "ATOMIC FORCES in [a.u.]\n atom force rows\n"
    log.write_text(base + forces + "PROGRAM ENDED AT now\n", encoding="utf-8")
    energy_force = validate_cp2k_output(log, "ENERGY_FORCE")
    assert energy_force["status"] == "passed"
    assert energy_force["atomic_forces_present"] is True

    geo_banner_only = base + "GEOMETRY OPTIMIZATION COMPLETED\nPROGRAM ENDED AT now\n"
    log.write_text(geo_banner_only, encoding="utf-8")
    assert validate_cp2k_output(log, "GEO_OPT")["status"] == "failed_or_incomplete"

    # Metrics from a previous optimization step cannot satisfy the final force block.
    stale_metrics = base + forces + "MAXIMUM FORCE [a.u.] 0.1\nRMS FORCE [a.u.] 0.01\n"
    stale_metrics += forces + "GEOMETRY OPTIMIZATION COMPLETED\nPROGRAM ENDED AT now\n"
    log.write_text(stale_metrics, encoding="utf-8")
    assert validate_cp2k_output(log, "GEO_OPT")["status"] == "failed_or_incomplete"

    valid_geo = base + forces + "MAXIMUM FORCE [a.u.] 0.0001\nRMS FORCE [a.u.] 0.00001\n"
    valid_geo += "GEOMETRY OPTIMIZATION COMPLETED\nPROGRAM ENDED AT now\n"
    log.write_text(valid_geo, encoding="utf-8")
    report = validate_cp2k_output(log, "GEO_OPT")
    assert report["status"] == "passed"
    assert report["final_force_metrics_present"] is True

    log.write_text(valid_geo + "FATAL ERROR: synthetic failure\n", encoding="utf-8")
    assert validate_cp2k_output(log, "GEO_OPT")["status"] == "failed_or_incomplete"


def test_multiwfn_bader_parser_keeps_atom_order_charge_convention_and_volume(tmp_path):
    from my_sci_toolkit.simulation.cp2k import load_bader_charges, parse_multiwfn_bader_output

    stdout = (
        "Normalization factor of the integral of electron density is 1.000000\n"
        "The atomic charges after normalization and atomic volumes:\n"
        "1 (O) Charge: -1.152490 Volume: 135.408 Bohr^3\n"
        "2 (H) Charge: 0.590414 Volume: 22.105 Bohr^3\n"
    )
    result = parse_multiwfn_bader_output(stdout, valence_electrons={"O": 6, "H": 1})
    assert result["atom_id"].tolist() == [1, 2]
    assert result["element"].tolist() == ["O", "H"]
    assert result["bader_net_charge"].tolist() == pytest.approx([-1.152490, 0.590414])
    assert result["bader_population"].tolist() == pytest.approx([7.152490, 0.409586])
    assert result["bader_volume_bohr3"].tolist() == pytest.approx([135.408, 22.105])
    assert result["charge_method"].unique().tolist() == ["true_multiwfn_density_basin"]
    assert result.attrs["normalization_factor"] == pytest.approx(1.0)
    assert "bader_net_charge = valence_electrons - bader_population" in result.attrs["charge_convention"]
    output_file = tmp_path / "multiwfn_bader.out"
    output_file.write_text(stdout, encoding="utf-8")
    loaded = load_bader_charges(output_file, valence_electrons={"O": 6, "H": 1})
    assert loaded["bader_net_charge"].tolist() == pytest.approx([-1.152490, 0.590414])
    assert loaded["bader_population"].tolist() == pytest.approx([7.152490, 0.409586])


def test_multiwfn_bader_parser_rejects_missing_table_nonsequential_atoms_and_missing_valence():
    from my_sci_toolkit.simulation.cp2k import parse_multiwfn_bader_output

    with pytest.raises(ValueError, match="lacks"):
        parse_multiwfn_bader_output("Multiwfn completed without an AIM table")
    malformed = (
        "The atomic charges after normalization and atomic volumes:\n"
        "2 (H) Charge: 0.1 Volume: 20.0 Bohr^3\n"
    )
    with pytest.raises(ValueError, match="input atom order"):
        parse_multiwfn_bader_output(malformed)
    valid = (
        "The atomic charges after normalization and atomic volumes:\n"
        "1 (O) Charge: -0.1 Volume: 20.0 Bohr^3\n"
    )
    with pytest.raises(ValueError, match="missing explicit valence"):
        parse_multiwfn_bader_output(valid, valence_electrons={"H": 1})


def test_bader_loader_does_not_mislabel_json_net_charges_as_populations(tmp_path):
    import json
    from my_sci_toolkit.simulation.cp2k import load_bader_charges

    source = tmp_path / "baderkit_results.json"
    source.write_text(json.dumps({"atom_results": {
        "atom_charges": [-0.2, 0.2], "elements": ["O", "H"]
    }}), encoding="utf-8")
    frame = load_bader_charges(source, valence_electrons={"O": 6, "H": 1})
    assert frame["bader_net_charge"].tolist() == pytest.approx([-0.2, 0.2])
    assert frame["bader_population"].tolist() == pytest.approx([6.2, 0.8])


def test_bader_validator_rejects_fractional_atom_ids_and_population_residual():
    data = pd.DataFrame({
        "atom_id": [1.5, 2], "element": ["H", "O"], "bader_population": [1.0, 6.0]
    })
    with pytest.raises(ValueError, match="finite integers"):
        validate_bader_true_results(data, expected_atoms=[(1, "H"), (2, "O")])
    data["atom_id"] = [1, 2]
    with pytest.raises(ValueError, match="residual"):
        validate_bader_true_results(
            data, expected_atoms=[(1, "H"), (2, "O")], expected_electron_count=8.0
        )


def test_cube_field_quantity_and_nuclear_charge_are_part_of_compatibility(tmp_path):
    def write_cube(path, nuclear_charge):
        path.write_text("\n".join([
            "cube", "tagged scalar field", "1 0 0 0", "2 1 0 0",
            "2 0 1 0", "2 0 0 1", f"1 {nuclear_charge} 0 0 0",
            "0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8",
        ]) + "\n", encoding="utf-8")
    density_path, potential_path, altered_path = (
        tmp_path / "density.cube", tmp_path / "potential.cube", tmp_path / "altered.cube"
    )
    write_cube(density_path, 1.0)
    write_cube(potential_path, 1.0)
    write_cube(altered_path, 1.1)
    density = read_cube(density_path, field_quantity="electron_density")
    potential = read_cube(potential_path, field_quantity="electrostatic_potential")
    assert "field_quantity_mismatch" in validate_cube_compatibility(density, potential)["reasons"]
    with pytest.raises(ValueError, match="field_quantity_mismatch"):
        subtract_cube_fields(density, potential)
    altered = read_cube(altered_path, field_quantity="electron_density")
    assert any("atom_mapping_mismatch" in r for r in validate_cube_compatibility(density, altered)["reasons"])
    with pytest.raises(ValueError, match="tolerance"):
        validate_cube_compatibility(density, density, tolerance=float("nan"))


def test_ase_wrapper_preserves_metadata_units_and_matches_ase_harmonic_thermo():
    from ase import units
    from ase.thermochemistry import HarmonicThermo

    frequencies = np.asarray([100.0, 200.0, 350.0])
    temperature = 298.15
    direct = HarmonicThermo(vib_energies=frequencies * units.invcm)
    expected_zpe = direct.get_ZPE_correction()
    expected_internal = direct.get_internal_energy(temperature)
    expected_entropy = direct.get_entropy(temperature)
    expected_free = direct.get_helmholtz_energy(temperature)

    result = ase_harmonic_thermochemistry(
        frequencies,
        temperature_K=temperature,
        mode_scope="full_system",
        masses_amu=[1.0, 16.0],
        constraint_metadata={"fixed_atoms": [1], "source": "synthetic"},
    )
    assert result["frequency_unit"] == "cm^-1"
    assert result["energy_unit"] == "eV"
    assert result["masses_amu"] == [1.0, 16.0]
    assert result["constraint_metadata"]["fixed_atoms"] == [1]
    assert result["zpe_eV"] == pytest.approx(expected_zpe)
    assert result["internal_energy_eV"] == pytest.approx(expected_internal)
    assert result["entropy_eV_per_K"] == pytest.approx(expected_entropy)
    assert result["helmholtz_free_energy_eV"] == pytest.approx(expected_free)

    adsorbate = ase_harmonic_thermochemistry(
        [-25.0, 100.0, 200.0],
        temperature_K=temperature,
        mode_scope="adsorbate_subspace",
        selected_atom_indices=[0],
        frozen_atom_indices=[1],
        masses_amu=[1.0, 16.0],
        imaginary_mode_policy="exclude",
    )
    assert adsorbate["imaginary_mode_count"] == 1
    assert adsorbate["frequencies_cm1"] == [100.0, 200.0]
    with pytest.raises(ValueError, match="imaginary modes"):
        ase_harmonic_thermochemistry(
            [-25.0, 100.0], temperature_K=temperature,
            mode_scope="full_system", imaginary_mode_policy="error"
        )
    with pytest.raises(ValueError, match="outside masses"):
        ase_harmonic_thermochemistry(
            [100.0], temperature_K=temperature,
            mode_scope="adsorbate_subspace", selected_atom_indices=[2],
            masses_amu=[1.0, 16.0]
        )


def test_figure_profile_exports_vector_formats_with_metadata(tmp_path):
    from my_sci_toolkit.viz import save_figure_profiled

    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    profile = {"background": "transparent", "font_size": 8, "dpi": 120}
    pdf = save_figure_profiled(fig, tmp_path / "profile.pdf", profile, metadata={"Creator": "CST-test"})
    svg = save_figure_profiled(fig, tmp_path / "profile.svg", profile, metadata={"Creator": "CST-test"})
    assert pdf.is_file() and pdf.stat().st_size > 0
    assert svg.is_file() and svg.stat().st_size > 0
    plt.close(fig)

def test_bader_runner_uses_aim_integration_menu_and_validates_parsed_results(monkeypatch, tmp_path):
    import importlib

    module = importlib.import_module("my_sci_toolkit.simulation.multiwfn.charge_bader")
    calls = {}
    stdout = (
        "Normalization factor of the integral of electron density is 1.000000\n"
        "The atomic charges after normalization and atomic volumes:\n"
        "1 (O) Charge: -0.2 Volume: 40.0 Bohr^3\n"
    )
    cube = tmp_path / "density.cube"
    cube.write_text(
        "cube title\ncomment\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n"
        "0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8\n",
        encoding="utf-8",
    )
    cp2k_input = tmp_path / "calc.inp"
    cp2k_output = tmp_path / "calc.out"
    cp2k_input.write_text("&GLOBAL\n PROJECT test\n&END GLOBAL\n", encoding="utf-8")
    cp2k_output.write_text("CP2K version 2025.2\n", encoding="utf-8")

    class FakeRunner:
        def __init__(self, executable):
            calls["executable"] = executable

        def run_commands(self, **kwargs):
            calls["input_file"] = kwargs["input_file"]
            calls["commands"] = kwargs["commands"]
            calls["expected_version"] = kwargs["expected_version"]
            return {"status": "SUCCESS", "returncode": 0, "stdout": stdout, "stderr": ""}

    monkeypatch.setattr(module, "MultiwfnRunner", FakeRunner)
    result = module.run_bader_charge_analysis(
        cube,
        grid_quality=2,
        valence_electrons={"O": 6},
        expected_atoms=[(1, "O")],
        expected_electron_count=6.2,
        expected_total_charge=-0.2,
        expected_multiwfn_version="2026.7.15",
        density_kind="valence_electron_density",
        menu_commands=["17", "1", "1", "{grid_quality}", "7", "2", "1", "0"],
        source_cp2k_input=cp2k_input,
        source_cp2k_output=cp2k_output,
    )
    assert result["status"] == "SUCCESS"
    assert result["analysis"] == "true_multiwfn_density_basin"
    assert calls["commands"] == ["17", "1", "1", "2", "7", "2", "1", "0"]
    assert calls["expected_version"] == "2026.7.15"
    assert result["bader_validation"]["passed"] is True
    assert result["bader_results"]["bader_population"].iloc[0] == pytest.approx(6.2)

    class UnparseableRunner(FakeRunner):
        def run_commands(self, **kwargs):
            return {"status": "SUCCESS", "returncode": 0, "stdout": "no table", "stderr": ""}

    monkeypatch.setattr(module, "MultiwfnRunner", UnparseableRunner)
    failed = module.run_bader_charge_analysis(
        cube,
        grid_quality=2,
        valence_electrons={"O": 6},
        expected_atoms=[(1, "O")],
        expected_electron_count=6.2,
        expected_total_charge=-0.2,
        expected_multiwfn_version="2026.7.15",
        density_kind="valence_electron_density",
        menu_commands=["17", "1", "1", "{grid_quality}", "7", "2", "1", "0"],
        source_cp2k_input=cp2k_input,
        source_cp2k_output=cp2k_output,
    )
    assert failed["status"] in {"OUTPUT_INVALID", "PROCESS_FAILED"}

def test_finite_builder_supports_each_requested_task_type_without_changing_legacy_api():
    builder = CP2KInputBuilder(project_name="synthetic_task", run_type="ENERGY")
    kinds = {"H": {"element": "H", "basis_set": "BASIS-H", "potential": "POT-H", "valence_electrons": 1}}
    atoms = [("H", 0.0, 0.0, 0.0)]
    for task in ("ENERGY", "ENERGY_FORCE", "GEO_OPT"):
        output = builder.build_finite_system(
            atoms, {"a": 10, "b": 10, "c": 10},
            kind_definitions=kinds, total_charge=0, multiplicity=2, uks=True,
            run_type=task,
        )
        assert f"RUN_TYPE {task}" in output
        assert "BASIS-H" in output and "POT-H" in output
        assert ("&GEO_OPT" in output) is (task == "GEO_OPT")
    # Existing public entry point is still callable with the original signature.
    legacy = builder.build_from_structure(
        {"a": 10, "b": 10, "c": 10},
        [("H", 0.0, 0.0, 0.0)],
    )
    assert "RUN_TYPE ENERGY" in legacy


def test_cp2k_input_linter_propagates_base_dir_and_missing_datafile_failures(monkeypatch, tmp_path):
    from types import SimpleNamespace

    source = tmp_path / "input.inp"
    source.write_text("&GLOBAL\n&END GLOBAL\n", encoding="utf-8")
    base_dir = tmp_path / "cp2k-data"
    calls = []
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: "/mock/cp2klint",
    )
    responses = iter([
        SimpleNamespace(returncode=1, stdout="", stderr="Missing BASIS_MOLOPT entry"),
        SimpleNamespace(returncode=0, stdout="input valid", stderr=""),
    ])
    def fake_run(command, **kwargs):
        calls.append(command)
        return next(responses)
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.subprocess.run",
        fake_run,
    )
    failed = validate_cp2k_input(source, base_dir=base_dir)
    assert failed["status"] == "failed"
    assert failed["returncode"] == 1
    assert calls[0] == ["/mock/cp2klint", "--base-dir", str(base_dir), str(source)]
    passed = validate_cp2k_input(source, base_dir=base_dir)
    assert passed["status"] == "passed"



def test_bader_validator_checks_population_charge_convention_and_total_charge_residual():
    result = pd.DataFrame({
        "atom_id": [1, 2],
        "element": ["H", "O"],
        "valence_electrons": [1.0, 6.0],
        "bader_net_charge": [-0.1, 0.1],
        "bader_population": [1.1, 5.9],
    })
    report = validate_bader_true_results(
        result,
        expected_atoms=[(1, "H"), (2, "O")],
        expected_electron_count=7.0,
        expected_total_charge=0.0,
    )
    assert report["passed"]
    assert report["population_residual"] == pytest.approx(0.0)
    assert report["charge_residual"] == pytest.approx(0.0)

    inconsistent = result.copy()
    inconsistent.loc[1, "bader_population"] = 6.0
    with pytest.raises(ValueError, match="charge convention"):
        validate_bader_true_results(inconsistent, expected_atoms=[(1, "H"), (2, "O")])

    nonneutral = result.copy()
    nonneutral.loc[1, "bader_net_charge"] = 0.2
    nonneutral.loc[1, "bader_population"] = 5.8
    with pytest.raises(ValueError, match="net-charge residual"):
        validate_bader_true_results(
            nonneutral,
            expected_atoms=[(1, "H"), (2, "O")],
            expected_total_charge=0.0,
        )


def test_ase_vibrational_analysis_uses_ase_finite_differences_and_selected_atoms(tmp_path):
    from ase import Atoms
    from ase.calculators.calculator import Calculator, all_changes
    from my_sci_toolkit.simulation.cp2k import ase_vibrational_analysis

    class HarmonicCalculator(Calculator):
        implemented_properties = ["energy", "forces"]

        def calculate(self, atoms=None, properties=("energy", "forces"), system_changes=all_changes):
            super().calculate(atoms, properties, system_changes)
            positions = atoms.get_positions()
            self.results["energy"] = 0.5 * float((positions ** 2).sum())
            self.results["forces"] = -positions

    atoms = Atoms("H2", positions=[[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    atoms.calc = HarmonicCalculator()
    result = ase_vibrational_analysis(
        atoms,
        mode_scope="adsorbate_subspace",
        selected_atom_indices=[0],
        frozen_atom_indices=[1],
        name=tmp_path / "ase-vib",
    )
    assert len(result["frequencies_cm1"]) == 3
    assert all(np.isfinite(result["frequencies_cm1"]))
    assert result["frequency_unit"] == "cm^-1"
    assert result["selected_atom_indices"] == [0]
    assert result["frozen_atom_indices"] == [1]
    assert result["masses_amu"] == pytest.approx(atoms.get_masses())
    assert result["vibration_engine"] == "ASE Vibrations finite differences"
    with pytest.raises(ValueError, match="selected_atom_indices"):
        ase_vibrational_analysis(atoms, mode_scope="adsorbate_subspace", name=tmp_path / "missing")



def test_cp2k_executable_version_probe_is_separate_from_input_lint(monkeypatch):
    from types import SimpleNamespace
    from my_sci_toolkit.simulation.cp2k import validate_cp2k_executable

    calls = []
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: "/mock/cp2k.psmp" if name == "cp2k.psmp" else None,
    )
    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(
            returncode=0,
            stdout="CP2K version 2025.2\nSource code revision git:deadbeef\ncp2kflags: libint libxc",
            stderr="",
        )
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.subprocess.run",
        fake_run,
    )
    report = validate_cp2k_executable()
    assert report["status"] == "passed"
    assert report["executable"] == "/mock/cp2k.psmp"
    assert report["cp2k_version"] == "2025.2"
    assert calls == [["/mock/cp2k.psmp", "--version"]]

    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: None,
    )
    missing = validate_cp2k_executable()
    assert missing["status"] == "unavailable"

    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: "/mock/cp2k",
    )
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="failed"),
    )
    failed = validate_cp2k_executable("cp2k")
    assert failed["status"] == "failed"
