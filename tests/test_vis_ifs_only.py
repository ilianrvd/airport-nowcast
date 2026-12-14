"""IFS-only neighbourhood (ICON without visibility since 03.12.2026): the signal is NOT capped when
MOSMIX exists. Variant B (PR #60) was withdrawn 06.12.2026: in LBSF 05/06.12 fog formed as IFS showed,
while MOSMIX (city station 15614) gave P(< 1000 m) 0-3 %."""
import os, sys
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute

import pytest


@pytest.fixture(autouse=True)
def _ifs_in_neighbourhood(monkeypatch):
    """These tests cover IFS in the neighbourhood source of P (VIS["nb_p_ifs"] = True, as before 14.12.2026)."""
    monkeypatch.setitem(S.VIS, "nb_p_ifs", True)


ICAO = "LBSF"
T0 = dt.datetime(2026, 12, 5, 19, 0, tzinfo=dt.timezone.utc)
HOURS = range(0, 13)
TIMES = [T0 + dt.timedelta(hours=h) for h in HOURS]
TS = np.array([t.timestamp() for t in TIMES])
N = 25                                   # 5×5 neighbourhood
ELEV = S.AIRPORTS[ICAO]["elev_m"]


def _inputs(icon_nb_vis, ifs_low_share=0.7, with_mosmix=True):
    nt = len(TS)
    icon_vis = np.full((nt, N), np.nan) if icon_nb_vis is None else np.full((nt, N), float(icon_nb_vis))
    icon = {"t": TS, "vis": np.full(nt, 20000.0),
            "nb": {"hsurf": np.full(N, float(ELEV)), "fr_land": np.ones(N),
                   "vis": icon_vis, "ceiling": np.full((nt, N), 1000.0)}}
    ifs_point = {"t": TS, "vis": np.full(nt, 15000.0)}
    n_low = int(round(ifs_low_share * N))
    row = [500.0] * n_low + [20000.0] * (N - n_low)
    ifs_nb = {"times": [t.isoformat() for t in TIMES],
              "airports": {ICAO: {"visibility": [row for _ in TIMES]}}}
    mos = None
    if with_mosmix:
        mos = {"issue": "2026-12-05T15:00:00Z", "airports": {ICAO: {
            "issue": "2026-12-05T15:00:00Z", "times": [t.isoformat().replace("+00:00", "Z") for t in TIMES],
            "vis_m": [12000.0] * len(TIMES), "p_lt1000": [1.0] * len(TIMES)}}}
    cols = [{"time": t.isoformat(), "wx": ""} for t in TIMES]
    metar = {"vis_m": 9999, "cavok": False, "wx": [], "vv_ft": None, "temp_c": -4, "dew_c": -6,
             "wind_kt": 8, "clouds": [{"cover": "BKN", "base_ft": 3200}]}
    return cols, [metar], {"icon": icon, "ifs": ifs_point}, ifs_nb, mos


def _run(**kw):
    cols, metars, models, ifs_nb, mos = _inputs(**kw)
    info = compute(ICAO, cols, metars, models, None, False, S, ifs_nb=ifs_nb, mosmix=mos)
    return cols, info


def test_ifs_only_not_capped_with_mosmix(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_icon_ceiling", None)      # ICON out without visibility (IFS only)
    cols, info = _run(icon_nb_vis=None)
    assert info["nb_ifs_only"]
    assert max(c["p_lt2000"] for c in cols[7:]) >= 60   # after nb_stratus hold (6 h)


def test_ifs_only_without_mosmix(monkeypatch):
    monkeypatch.setitem(S.VIS, "nb_icon_ceiling", None)
    cols, info = _run(icon_nb_vis=None, with_mosmix=False)
    assert info["nb_ifs_only"]
    assert max(c["p_lt2000"] for c in cols[7:]) >= 60


def test_icon_with_visibility():
    cols, info = _run(icon_nb_vis=500.0)
    assert not info["nb_ifs_only"]
    assert max(c["p_lt2000"] for c in cols[7:]) >= 60


def test_lbsf_value_weights_ifs2_aladin1():
    from src.process.visibility import _base_vis
    import math
    ts = TS[3]
    models = {"ifs": {"t": TS, "vis": np.full(len(TS), 1000.0)},
              "aladin": {"t": TS, "vis": np.full(len(TS), 8000.0)}}
    v = _base_vis(models, ts, 10000, None, S.VIS["base_w"]["LBSF"])
    assert abs(v - math.exp((2 * math.log(1000) + math.log(8000)) / 3)) < 1   # 2000 m
    assert abs(_base_vis(models, ts, 10000) - math.sqrt(1000 * 8000)) < 1     # equal weights elsewhere


def test_lbsf_without_mosmix():
    assert "LBSF" in S.VIS["mosmix_off"] and "LBSF" in S.VIS["aladin_icao"]
    cols, metars, models, ifs_nb, mos = _inputs(icon_nb_vis=None, ifs_low_share=0.0)
    mos["airports"][ICAO]["p_lt1000"] = [45.0] * len(TIMES)
    compute(ICAO, cols, metars, models, None, False, S, ifs_nb=ifs_nb, mosmix=mos)
    assert all("MOSMIX" not in (c.get("p_cand1000") or {}) for c in cols)
