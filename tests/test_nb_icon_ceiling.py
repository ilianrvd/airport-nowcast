"""ICON back in the neighbourhood by its ceiling when DWD gives no visibility (decision of Ilian 11.12.2026).
Case LBPD 11.12 23-01Z: ICON ceiling < 60 m in 11-12 of 16 cells, IFS clear, neighbourhood was 0 %."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute
from tests.test_vis_ifs_only import _inputs, ICAO, N

import pytest


@pytest.fixture(autouse=True)
def _ifs_in_neighbourhood(monkeypatch):
    """These tests cover IFS in the neighbourhood source of P (VIS["nb_p_ifs"] = True, as before 14.12.2026)."""
    monkeypatch.setitem(S.VIS, "nb_p_ifs", True)



def _run(icon_low_share, ifs_low_share):
    cols, metars, models, ifs_nb, mos = _inputs(icon_nb_vis=None, ifs_low_share=ifs_low_share, with_mosmix=False)
    nt = len(models["icon"]["t"])
    n_low = int(round(icon_low_share * N))
    models["icon"]["nb"]["ceiling"] = np.tile(np.array([20.0] * n_low + [1500.0] * (N - n_low)), (nt, 1))
    metars[0]["clouds"] = [{"cover": "BKN", "base_ft": 17000}]   # not stratus aloft (as LBPD 11.12)
    metars[0].update(wind_kt=2, dew_c=-5)                        # fog-prone: the "contra" rule stays off
    info = compute(ICAO, cols, metars, models, None, False, S, ifs_nb=ifs_nb, mosmix=mos)
    return cols, info


def _nb(cols, k=8):
    return cols[k]["p_cand1000"].get("околност")


def test_lbpd_case_icon_ceiling_counts():
    cols, info = _run(icon_low_share=0.72, ifs_low_share=0.0)
    assert info["nb_icon_ceiling_only"] and not info["nb_ifs_only"]
    assert 30 <= _nb(cols) <= 40                     # mean of ICON 72 % and IFS 0 %
    assert cols[8]["p_lt1000_raw"] >= 30


def test_mean_dilutes_ifs_signal():
    cols, _ = _run(icon_low_share=0.0, ifs_low_share=0.72)
    assert 30 <= _nb(cols) <= 40


def test_max_mode(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_icon_ceiling", "max")
    cols, _ = _run(icon_low_share=0.72, ifs_low_share=0.0)
    assert _nb(cols) >= 70
    cols, _ = _run(icon_low_share=0.0, ifs_low_share=0.72)
    assert _nb(cols) >= 70


def test_switch_off(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_icon_ceiling", None)
    cols, info = _run(icon_low_share=0.72, ifs_low_share=0.0)
    assert info["nb_ifs_only"] and not info["nb_icon_ceiling_only"]
    assert _nb(cols) == 0
