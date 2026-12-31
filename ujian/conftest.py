"""Shared by every test: the machine's own stop switch and refusal reporter are out of reach."""
import pytest


@pytest.fixture(autouse=True)
def own_stop_file(tmp_path, monkeypatch):
    """The suite says the same whether or not the owner has stopped outgoing actions on this machine; no test writes to the owner's list of refusals."""
    monkeypatch.setenv("PERANAN_HENTI", str(tmp_path / "stop"))
    monkeypatch.delenv("PERANAN_KELUAR_PY", raising=False)
