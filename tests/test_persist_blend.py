"""Temporary calibration of P(< 1000 / < 2000 m): blend with persistence (decision of Ilian 10.12.2026)."""
import os, sys, math
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute

ICAO = "LBGO"                     # no MOSMIX station, no neighbourhood in this test
T0 = dt.datetime(2026, 12, 6, 18, 0, tzinfo=dt.timezone.utc)
HOURS = list(range(0, 13))
TS = np.array([(T0 + dt.timedelta(hours=h)).timestamp() for h in HOURS])
TAU = S.VIS["persist_blend"]["tau_h"]


def _run(vis_m, ww_hours, prev_vis=None, dd=1, wind=2):
    ww = np.array([45.0 if h in ww_hours else 0.0 for h in HOURS])
    icon = {"t": TS, "vis": np.full(len(TS), np.nan), "ww": ww}
    ifs = {"t": TS, "vis": np.full(len(TS), 20000.0)}
    cols = [{"time": (T0 + dt.timedelta(minutes=30 * k)).isoformat(), "wx": ""} for k in range(0, 25)]
    m0 = {"vis_m": vis_m, "cavok": False, "wx": [], "vv_ft": None, "temp_c": 2, "dew_c": 2 - dd,
          "wind_kt": wind, "clouds": []}
    metars = [m0] + ([dict(m0, vis_m=prev_vis)] if prev_vis else [])
    info = compute(ICAO, cols, metars, {"icon": icon, "ifs": ifs}, None, False, S)
    return info, {round((dt.datetime.fromisoformat(c["time"]) - T0).total_seconds() / 3600, 1): c for c in cols}


def test_clear_metar_damps_model_sources():
    _, c = _run(9999, {4})
    raw = c[4.0]["p_lt1000_raw"]
    assert raw == S.VIS["ww_fog"]["p"] and c[4.0]["p_cand1000"]["ww"] == raw
    w = math.exp(-4.0 / TAU)
    assert c[4.0]["p_lt1000"] == round((1 - w) * raw)
    assert c[4.0]["p_lt2000"] >= c[4.0]["p_lt1000"]


def test_fog_in_metar_stays_high():
    _, c = _run(400, set())
    for h in (0.5, 1.0, 2.0):
        w = math.exp(-h / TAU)
        assert c[h]["p_lt1000"] >= round(100 * w)
        assert c[h]["p_lt1000"] >= c[h]["p_lt1000_raw"]


def test_switch_off(monkeypatch):
    monkeypatch.setitem(S.VIS, "persist_blend", None)
    _, c = _run(9999, {4})
    assert c[4.0]["p_lt1000"] == c[4.0]["p_lt1000_raw"]


def test_trend_note_only():
    info, c = _run(6000, set(), prev_vis=9000, dd=1, wind=2)
    assert info["fog_trend"]
    info2, c2 = _run(6000, set(), prev_vis=9000, dd=3, wind=2)
    assert not info2["fog_trend"]
    info3, _ = _run(6000, set(), prev_vis=5000, dd=1, wind=2)     # visibility rising
    assert not info3["fog_trend"]
