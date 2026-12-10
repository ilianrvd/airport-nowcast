"""Temporary calibration of P(ceiling < 1500 / 200 ft): blend with persistence, fog factor (Ilian 10.12.2026)."""
import os, sys, math
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.cloud import compute

T0 = dt.datetime(2026, 12, 6, 18, 0, tzinfo=dt.timezone.utc)
TS = np.array([(T0 + dt.timedelta(hours=h)).timestamp() for h in range(0, 13)])
PB = S.CLOUD["persist_blend"]


def _run(metar_ceil, icon_ceil_m, p_lt1000=0):
    icon = {"t": TS, "ceiling": np.full(len(TS), float(icon_ceil_m)), "clcl": np.full(len(TS), 90.0), "hsurf": 0.0,
            "hbas_con": np.full(len(TS), -500.0), "htop_con": np.full(len(TS), -500.0), "cape": np.zeros(len(TS))}
    cols = [{"time": (T0 + dt.timedelta(minutes=30 * k)).isoformat(), "wx": "", "p_lt1000": p_lt1000}
            for k in range(0, 25)]
    m0 = {"ceiling_ft": metar_ceil, "cavok": False, "nsc": False, "vv_ft": None,
          "clouds": [] if metar_ceil is None else [{"cover": "OVC", "base_ft": metar_ceil}]}
    compute(cols, [m0], {"icon": icon}, None, S)
    return {round((dt.datetime.fromisoformat(c["time"]) - T0).total_seconds() / 3600, 1): c for c in cols}


def test_clear_metar_damps_icon_low_ceiling():
    c = _run(None, 30)                       # ICON ceiling ~100 ft, METAR without ceiling
    for h in (1.0, 3.0):
        raw = c[h]["p_cig200_raw"]
        w = math.exp(-h / PB["tau_200_h"])
        assert c[h]["p_cig200"] == round((1 - w) * raw)
        assert c[h]["p_cig200"] < raw
        assert c[h]["p_cig1500"] >= c[h]["p_cig200"]


def test_low_ceiling_in_metar_stays_high():
    c = _run(100, 30)
    for h in (1.0, 3.0, 6.0):
        assert c[h]["p_cig200"] >= round(100 * math.exp(-h / PB["tau_200_h"]))


def test_fog_factor():
    c = _run(None, 3000, p_lt1000=80)      # high ICON ceiling, fog probability 80 %
    assert c[2.0]["p_cig200_raw"] < 80
    assert c[2.0]["p_cig200_raw"] >= round(S.CLOUD["fog_factor_200"] * 80)


def test_switch_off(monkeypatch):
    monkeypatch.setitem(S.CLOUD, "persist_blend", None)
    c = _run(None, 30)
    assert c[3.0]["p_cig200"] == c[3.0]["p_cig200_raw"]
