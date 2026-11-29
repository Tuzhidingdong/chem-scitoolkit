from __future__ import annotations

import pytest

from my_sci_toolkit.simulation.cp2k.dft_workflows import (
    detect_vacuum_plateau,
    normalize_cp2k_pdos,
    validate_vacuum_energy_reference,
)


def test_pdos_wrapper_fails_explicitly_when_optional_cli_is_missing(monkeypatch):
    monkeypatch.setattr("my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",lambda name: None)
    with pytest.raises(FileNotFoundError,match="cp2k_pdos"):
        normalize_cp2k_pdos(["synthetic.pdos"])


def test_pdos_wrapper_requires_full_defensible_vacuum_report(monkeypatch, tmp_path):
    from types import SimpleNamespace

    executable = tmp_path / "cp2k_pdos"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    pdos = tmp_path / "input.pdos"
    pdos.write_text("synthetic", encoding="utf-8")
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: str(executable),
    )

    # A legacy boolean alone does not authorize an electrostatic reference.
    with pytest.raises(ValueError, match="validated CP2K V_HARTREE_CUBE"):
        normalize_cp2k_pdos(
            [pdos], energy_alignment="vacuum",
            vacuum_minus_fermi_eV=1.0, vacuum_plateau_validated=True,
        )

    plateau = detect_vacuum_plateau(
        [0, 1, 2, 3], [1.0, 2.0, 2.001, 2.0],
        z_min=1, z_max=3, max_spread=0.01, max_abs_slope=0.01,
    )
    report = validate_vacuum_energy_reference(
        potential_quantity="electrostatic_potential",
        potential_source="CP2K_V_HARTREE_CUBE",
        electronic_method="QS",
        basis_formalism="GPW",
        poisson_solver="MT",
        poisson_periodicity="NONE",
        potential_sign_corrected=True,
        reference_zero="isolated_0d_mt_zero_at_infinity",
        plateau_report=plateau,
        reference_energy_eV=1.0,
    )
    assert report["supported"]

    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="Energy_[eV] H_s\n-1.0 0.1\n0.0 0.4\n1.0 0.2\n",
            stderr="",
        ),
    )
    aligned = normalize_cp2k_pdos(
        [pdos], energy_alignment="vacuum",
        vacuum_minus_fermi_eV=1.0, vacuum_reference_report=report,
    )
    assert aligned["data"]["Energy_[eV]"].tolist() == pytest.approx([-2.0, -1.0, 0.0])
    assert aligned["metadata"]["vacuum_reference_report"]["potential_source"] == "CP2K_V_HARTREE_CUBE"

    with pytest.raises(ValueError, match="does not match"):
        normalize_cp2k_pdos(
            [pdos], energy_alignment="vacuum",
            vacuum_minus_fermi_eV=2.0, vacuum_reference_report=report,
        )


def test_pdos_success_preserves_energy_projection_spin_hash_and_broadening(monkeypatch, tmp_path):
    import hashlib
    from types import SimpleNamespace
    from my_sci_toolkit.simulation.cp2k import normalize_cp2k_pdos

    executable = tmp_path / "cp2k_pdos"
    executable.write_text("synthetic executable", encoding="utf-8")
    executable.chmod(0o755)
    pdos = tmp_path / "H_1.pdos"
    pdos.write_bytes(b"synthetic PDOS source")
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",
        lambda name: str(executable),
    )
    monkeypatch.setattr(
        "my_sci_toolkit.simulation.cp2k.dft_workflows.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="Energy_[eV] H_s\n-1.0 0.1\n0.0 0.4\n1.0 0.2\n",
            stderr="",
        ),
    )
    result = normalize_cp2k_pdos(
        [pdos], sigma_hartree=0.03, grid_step_hartree=0.002, spin_channels=["alpha"]
    )
    assert result["data"]["Energy_[eV]"].tolist() == [-1.0, 0.0, 1.0]
    assert "H_s" in result["metadata"]["projection_columns"]
    assert result["metadata"]["spin_channels"] == ["alpha"]
    assert result["metadata"]["spin_channels_by_source"][str(pdos)] == "alpha"
    assert result["metadata"]["source_sha256"][str(pdos)] == hashlib.sha256(pdos.read_bytes()).hexdigest()
    assert result["metadata"]["sigma_hartree"] == 0.03
    assert result["metadata"]["grid_step_hartree"] == 0.002
    assert result["metadata"]["energy_unit"] == "eV"
