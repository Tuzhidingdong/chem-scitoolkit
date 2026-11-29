from __future__ import annotations

import pytest

from my_sci_toolkit.simulation.cp2k.dft_workflows import normalize_cp2k_pdos


def test_pdos_wrapper_fails_explicitly_when_optional_cli_is_missing(monkeypatch):
    monkeypatch.setattr("my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",lambda name: None)
    with pytest.raises(FileNotFoundError,match="cp2k_pdos"):
        normalize_cp2k_pdos(["synthetic.pdos"])


def test_pdos_wrapper_requires_validated_vacuum_plateau(monkeypatch,tmp_path):
    executable=tmp_path/"cp2k_pdos"
    executable.write_text("",encoding="utf-8")
    executable.chmod(0o755)
    pdos=tmp_path/"input.pdos"
    pdos.write_text("synthetic",encoding="utf-8")
    monkeypatch.setattr("my_sci_toolkit.simulation.cp2k.dft_workflows.shutil.which",lambda name: str(executable))
    with pytest.raises(ValueError,match="validated plateau"):
        normalize_cp2k_pdos([pdos],energy_alignment="vacuum",vacuum_minus_fermi_eV=1.0)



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
