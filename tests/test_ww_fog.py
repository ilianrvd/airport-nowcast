"""ICON ww 45/48 at the airport cell -> source "ww" in P(< 1000 / < 2000 m) (decision of Ilian 06.12.2026)."""
import os, sys
import datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute

ICAO = "LBGO"                     # no MOSMIX station, no neighbourhood in this test
T0 = dt.datetime(2026, 12, 6, 18, 0, tzinfo=dt.timezone.utc)
HOURS = list(range(0, 13))
TS = np.array([(T0 + dt.timedelta(hours=h)).timestamp() for h in HOURS])


def _run(ww_hours):
    ww = np.array([45.0 if h in ww_hours else 0.0 for h in HOURS])
    icon = {"t": TS, "vis": np.full(len(TS), np.nan), "ww": ww}
    ifs = {"t": TS, "vis": np.full(len(TS), 20000.0)}
    cols = [{"time": (T0 + dt.timedelta(minutes=30 * k)).isoformat(), "wx": ""} for k in range(0, 25)]
    metar = {"vis_m": 9999, "cavok": False, "wx": [], "vv_ft": None, "temp_c": 2, "dew_c": 1,
             "wind_kt": 2, "clouds": []}
    compute(ICAO, cols, [metar], {"icon": icon, "ifs": ifs}, None, False, S)
    return {round((dt.datetime.fromisoformat(c["time"]) - T0).total_seconds() / 3600, 1): c for c in cols}


def test_ww_fog_gives_source():
    c = _run({4})
    for h in (3.5, 4.0, 4.5):
        assert c[h]["p_src1000"] == "ww" and c[h]["p_lt1000_raw"] == S.VIS["ww_fog"]["p"]
        assert c[h]["p_lt2000"] >= c[h]["p_lt1000"]
    assert c[2.0]["p_src1000"] != "ww" and c[6.0]["p_src1000"] != "ww"


def test_no_ww_no_source():
    c = _run(set())
    assert all(x["p_src1000"] != "ww" for x in c.values())


def test_not_in_metar_column():
    c = _run({0})
    assert c[0.0]["p_src1000"] != "ww"
