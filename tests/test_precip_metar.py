"""Temporary calibration of precipitation in the first hours (decision of Ilian 10.12.2026)."""
import os, sys
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.phenomenon import compute

NOW = dt.datetime(2026, 12, 10, 6, 0, tzinfo=dt.timezone.utc)
COLS = [NOW + dt.timedelta(minutes=30 * k) for k in range(0, 13)]          # 0 ... +6 h


def _nowcast(rate, r8=0):
    leads = [{"valid": t.strftime("%Y-%m-%dT%H:%MZ"), "lead_min": int((t - NOW).total_seconds() // 60),
              "rate_mmh_3km": rate, "dbz_max_3km": 20.0 if rate else 0.0, "dbz_max_10km": 20.0 if rate else 0.0,
              "convective": False} for t in COLS]
    return {"source": "h40b", "leads": leads, "lightning": {"r8": r8, "r16": r8}}


def _run(metar_wx, rate, r8=0):
    m0 = {"time": NOW, "wx": metar_wx, "clouds": [], "vv_ft": None}
    res = compute([m0], _nowcast(rate, r8), {"stale": False}, {}, COLS, NOW, S)
    return {round((t - NOW).total_seconds() / 3600, 1): c for t, c in zip(COLS, res["cols"])}


def test_dry_metar_removes_nowcast_rain_first_hour():
    c = _run([], 1.0)
    for h in (0.5, 1.0):
        assert c[h]["wx"] is None
    assert "RA" in (c[1.5]["wx"] or "") and "RA" in (c[3.0]["wx"] or "")


def test_dry_metar_keeps_lightning():
    c = _run([], 1.0, r8=3)
    assert c[0.5]["wx"] == "TS"


def test_metar_rain_held_up_to_3h():
    c = _run(["-RA"], 0.0)
    for h in (0.5, 2.0, 3.0):
        assert c[h]["wx"] == "-RA" and c[h]["src"] == "M"
    assert c[4.0]["wx"] is None


def test_switch_off(monkeypatch):
    monkeypatch.setitem(S.PHENOMENON, "dry_hold_h", 0)
    c = _run([], 1.0)
    assert "RA" in (c[0.5]["wx"] or "")
