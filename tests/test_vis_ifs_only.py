"""IFS-only neighbourhood (ICON without visibility since 03.12.2026) cannot by itself raise
P(vis) above УМЕР when MOSMIX exists (LBSF 05.12.2026 18:42Z case, variant B)."""
import os, sys
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute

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


def test_ifs_only_capped_with_mosmix():
    cols, info = _run(icon_nb_vis=None)
    cap = S.VIS["nb_ifs_only_max_with_mosmix"]
    late = [c for c in cols[7:]]          # after nb_stratus hold (6 h) the neighbourhood is active
    assert info["nb_ifs_only"] and info["nb_ifs_capped"]
    assert all(c["p_lt2000"] <= cap and c["p_lt1000"] <= cap for c in late)
    assert all(c["fog2000"] != "ВИС" and c["fog1000"] != "ВИС" for c in late)


def test_no_cap_without_mosmix():
    cols, info = _run(icon_nb_vis=None, with_mosmix=False)
    assert info["nb_ifs_only"] and not info["nb_ifs_capped"]
    assert max(c["p_lt2000"] for c in cols[7:]) >= 60


def test_no_cap_when_icon_has_visibility():
    cols, info = _run(icon_nb_vis=500.0)
    assert not info["nb_ifs_only"] and not info["nb_ifs_capped"]
    assert max(c["p_lt2000"] for c in cols[7:]) >= 60
