"""IFS out of the neighbourhood source of P (temporary until model A, decision of Ilian 14.12.2026)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from tests.test_nb_icon_ceiling import _run, _nb


def test_default_is_icon_only():
    assert S.VIS["nb_p_ifs"] is False


def test_ifs_signal_alone_gives_no_neighbourhood(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_p_ifs", False)
    cols, _ = _run(icon_low_share=0.0, ifs_low_share=0.72)
    assert _nb(cols) == 0


def test_icon_signal_not_diluted_by_ifs(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_p_ifs", False)
    cols, _ = _run(icon_low_share=0.72, ifs_low_share=0.0)
    assert _nb(cols) >= 70
