"""Tests for multi-code simulation builders (CP2K, VASP, ORCA, LAMMPS, SLURM)."""

import pytest
from pathlib import Path
from my_sci_toolkit.simulation.cp2k import CP2KInputBuilder
from my_sci_toolkit.simulation.vasp import VASPInputBuilder
from my_sci_toolkit.simulation.orca import ORCAInputBuilder
from my_sci_toolkit.simulation.slurm import generate_slurm_script


def test_cp2k_builder_from_structure():
    builder = CP2KInputBuilder(project_name="water_test", run_type="GEO_OPT", functional="PBE")
    cell = {"a": 12.0, "b": 12.0, "c": 12.0, "alpha": 90.0, "beta": 90.0, "gamma": 90.0}
    atoms = [("O", 0.0, 0.0, 0.0), ("H", 0.75, 0.58, 0.0), ("H", -0.75, 0.58, 0.0)]

    inp_text = builder.build_from_structure(cell, atoms)
    assert "&GLOBAL" in inp_text
    assert "PROJECT water_test" in inp_text
    assert "&FORCE_EVAL" in inp_text
    assert "ABC 12.0000 12.0000 12.0000" in inp_text
    assert "O " in inp_text and "0.000000" in inp_text
    assert "&KIND O" in inp_text
    assert "&KIND H" in inp_text


def test_vasp_builder():
    builder = VASPInputBuilder(incar_params={"ENCUT": 520, "ISIF": 3}, kpoints_mesh=(4, 4, 1))
    incar_str = builder.build_incar()
    kpoints_str = builder.build_kpoints()

    assert "ENCUT        = 520" in incar_str
    assert "ISIF         = 3" in incar_str
    assert "4 4 1" in kpoints_str


def test_orca_builder():
    builder = ORCAInputBuilder(method="B3LYP", basis="def2-TZVP", task="Opt")
    atoms = [("C", 0.0, 0.0, 0.0), ("O", 0.0, 0.0, 1.15)]
    orca_str = builder.build_from_coordinates(atoms)

    assert "! B3LYP def2-TZVP Opt" in orca_str
    assert "* xyz 0 1" in orca_str
    assert "C" in orca_str and "O" in orca_str


def test_slurm_script_generator():
    slurm_cp2k = generate_slurm_script(job_name="cp2k_calc", software="cp2k", nodes=2, ntasks_per_node=32)
    assert "#SBATCH -J cp2k_calc" in slurm_cp2k
    assert "#SBATCH -N 2" in slurm_cp2k
    assert "mpirun -np 64 cp2k.popt" in slurm_cp2k

    slurm_vasp = generate_slurm_script(job_name="vasp_calc", software="vasp", nodes=1, ntasks_per_node=64)
    assert "mpirun -np 64 vasp_std" in slurm_vasp


def test_legacy_hirshfeld_calibration_is_deprecated_and_preserves_residual():
    import pandas as pd
    from my_sci_toolkit.simulation.cp2k import calibrate_bader_from_hirshfeld

    hirsh_data = {
        "atom_id": [1, 2],
        "element": ["H", "O"],
        "net_charge": [0.2, -0.1]
    }
    df = pd.DataFrame(hirsh_data)
    valences = {"H": 1.0, "O": 6.0}
    with pytest.warns(DeprecationWarning, match="not a true Bader"):
        estimate = calibrate_bader_from_hirshfeld(
            df, atom_valences=valences, scaling_factors={"H": 1.5, "O": 2.0}
        )

    assert "bader_net_charge" in estimate.columns
    assert "bader_population" in estimate.columns
    assert len(estimate) == 2
    assert estimate["charge_method"].iloc[0] == "legacy_approximate_calibrated_hirshfeld_not_true_bader"
    # No default chemical-specific scale or automatic residual redistribution.
    assert estimate["bader_net_charge"].sum() == pytest.approx(0.1)
    with pytest.raises(ValueError, match="explicit scaling_factors"):
        calibrate_bader_from_hirshfeld(df, atom_valences=valences)



@pytest.fixture
def cp2k_ener_fixture(tmp_path):
    """Synthetic seven-column CP2K MD energy output with distinct field values."""
    ener_path = tmp_path / "synthetic.ener"
    ener_path.write_text(
        "# Step Nr. Time[fs] Kin.[a.u.] Temp[K] Pot.[a.u.] Cons Qty[a.u.] UsedTime[s]\n"
        "0 0.0 1.25 300.0 -2.50 -1.10 0.010\n"
        "1 0.5 1.50 310.0 -2.75 -1.05 0.020\n"
        "2 1.0 1.75 320.0 -3.00 -0.95 0.030\n",
        encoding="utf-8",
    )
    return ener_path


def test_cp2k_energy_file_reader_maps_all_seven_fields(cp2k_ener_fixture):
    from my_sci_toolkit.simulation.cp2k import read_cp2k_energy_file

    df = read_cp2k_energy_file(cp2k_ener_fixture)

    assert list(df.columns) == [
        "step",
        "time_fs",
        "kinetic_energy_au",
        "temperature_k",
        "potential_energy_au",
        "conserved_quantity_au",
        "used_time_s",
    ]
    assert df["step"].tolist() == [0, 1, 2]
    assert df["time_fs"].tolist() == [0.0, 0.5, 1.0]
    assert df["kinetic_energy_au"].tolist() == [1.25, 1.50, 1.75]
    assert df["temperature_k"].tolist() == [300.0, 310.0, 320.0]
    assert df["potential_energy_au"].tolist() == [-2.50, -2.75, -3.00]
    assert df["conserved_quantity_au"].tolist() == [-1.10, -1.05, -0.95]
    assert df["used_time_s"].tolist() == [0.010, 0.020, 0.030]


def test_cp2k_energy_legacy_tuple_keeps_order_and_units(cp2k_ener_fixture):
    from my_sci_toolkit.simulation.cp2k import read_cp2k_energy_trajectory

    time_ps, temperature_k, conserved_quantity_au = read_cp2k_energy_trajectory(cp2k_ener_fixture)

    assert time_ps == pytest.approx([0.0, 0.0005, 0.001])
    assert temperature_k.tolist() == [300.0, 310.0, 320.0]
    # The third legacy item remains the sixth .ener column: Cons Qty[a.u.].
    assert conserved_quantity_au.tolist() == [-1.10, -1.05, -0.95]


def test_cp2k_energy_file_reader_rejects_wrong_column_count(tmp_path):
    from my_sci_toolkit.simulation.cp2k import read_cp2k_energy_file

    ener_path = tmp_path / "malformed.ener"
    ener_path.write_text("0 0.0 1.25 300.0 -2.50 -1.10\n", encoding="utf-8")

    with pytest.raises(ValueError, match="exactly 7 data columns"):
        read_cp2k_energy_file(ener_path)


def test_unified_finite_builder_and_energy_reader_share_one_public_install(cp2k_ener_fixture):
    from my_sci_toolkit.simulation.cp2k import CP2KInputBuilder, read_cp2k_energy_file

    builder = CP2KInputBuilder(project_name="unified_smoke", run_type="ENERGY")
    input_text = builder.build_finite_system(
        [("H", 0.0, 0.0, 0.0)],
        {"a": 10, "b": 10, "c": 10},
        kind_definitions={
            "H": {
                "element": "H",
                "basis_set": "BASIS-H",
                "potential": "POT-H",
                "valence_electrons": 1,
            }
        },
        total_charge=0,
        multiplicity=2,
        uks=True,
    )
    energy = read_cp2k_energy_file(cp2k_ener_fixture)

    assert "RUN_TYPE ENERGY" in input_text
    assert "&KIND H" in input_text
    assert energy["potential_energy_au"].iloc[0] == pytest.approx(-2.50)
    assert energy["conserved_quantity_au"].iloc[0] == pytest.approx(-1.10)
