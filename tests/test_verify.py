"""Stage 1 verification: METAR from archive-metar on the 30-min grid, pairs, scores, end to end."""
import csv
import gzip
import json
import os
import sys
import datetime as dt

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src.verify import metar as M, pairs as P, scores as SC
import tools.verify_table as V

UTC = dt.timezone.utc
FIELDS = ["time", "type", "vis_m", "vis_source", "rvr_m", "wx", "fog", "low_vis", "cloud_base_ft", "vv_ft",
          "clouds", "t", "td", "wind_dir", "wind_kt", "gust_kt", "qnh_hpa", "raw"]


def _metar_row(time, vis=9999, wx="", fog="0", base="", vv="", t=-4, td=-7, wdir="300", wkt=8, gust="", typ="METAR"):
    return {"time": time, "type": typ, "vis_m": vis, "vis_source": "metar", "rvr_m": "", "wx": wx, "fog": fog,
            "low_vis": "0", "cloud_base_ft": base, "vv_ft": vv, "clouds": "", "t": t, "td": td, "wind_dir": wdir,
            "wind_kt": wkt, "gust_kt": gust, "qnh_hpa": 1030, "raw": "x"}


def _write_metar(root, icao, month, rows):
    d = os.path.join(root, "metar", icao)
    os.makedirs(d, exist_ok=True)
    with gzip.open(os.path.join(d, f"{month}.csv.gz"), "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def test_precip_and_ceiling():
    assert M.has_precip("-SN")
    assert M.has_precip("BR -SHSN")
    assert M.has_precip("TSRA")
    assert M.has_precip("FZDZ")
    assert not M.has_precip("TS")
    assert not M.has_precip("VCSH")
    assert not M.has_precip("FG BR")
    assert M.ceiling_ft({"cloud_base_ft": "1200", "vv_ft": ""}) == 1200
    assert M.ceiling_ft({"cloud_base_ft": "", "vv_ft": "100"}) == 100
    assert M.ceiling_ft({"cloud_base_ft": "", "vv_ft": ""}) is None


def test_slot_prefers_nearest_and_metar(tmp_path):
    _write_metar(str(tmp_path), "LBSF", "2026-12", [
        _metar_row("2026-12-01T00:00:00Z", vis=8000),
        _metar_row("2026-12-01T00:10:00Z", vis=500, typ="SPECI"),    # same slot, farther -> ignored
        _metar_row("2026-12-01T00:40:00Z", vis=700, typ="SPECI"),    # slot 00:30, 10 min off
        _metar_row("2026-12-01T01:20:00Z", vis=600, wdir="", wkt=2),  # slot 01:30, VRB
    ])
    obs = M.load(str(tmp_path))
    t = lambda h, m: dt.datetime(2026, 12, 1, h, m, tzinfo=UTC)
    assert obs[("LBSF", t(0, 0))]["vis"] == 8000
    assert obs[("LBSF", t(0, 30))]["vis"] == 700
    assert obs[("LBSF", t(1, 30))]["vrb_calm"] is True
    assert ("LBSF", t(1, 0)) not in obs


def test_circ_diff():
    assert SC.circ_diff(10.0, 350.0) == 20.0
    assert SC.circ_diff(350.0, 10.0) == -20.0
    assert abs(SC.circ_diff(180.0, 0.0)) == 180.0


def test_scores_basic():
    days = [f"d{i % 10}" for i in range(100)]
    ob = np.array([1.0 if i % 10 == 0 else 0.0 for i in range(100)])
    perfect = SC.prob_scores(days, ob.copy(), ob, np.zeros(100))
    assert perfect["brier"] == 0.0 and perfect["bss_pers"] == 1.0
    assert perfect["csi"]["0.3"]["csi"] == 1.0
    c = SC.cont_scores(days, np.ones(100), np.zeros(100), np.full(100, 2.0))
    assert c["mae"] == 1.0 and c["bias"] == 1.0 and c["skill_pers"] == 0.5
    assert SC.beats(c["skill_pers_ci"]) == "yes"
    assert SC.beats(None) is None


def _table(t0, cols):
    return {"created": t0, "code_version": "abc1234", "airports": {"LBSF": {
        "icao": "LBSF", "t0": t0, "stale_metar": False, "cols": cols}}}


def test_end_to_end(tmp_path):
    # METAR: fog 00:00-02:00 every day, clear afterwards
    rows = []
    for day in range(1, 8):
        for h in range(0, 15):
            for m in (0, 30):
                fog = h < 2
                rows.append(_metar_row(f"2026-12-{day:02d}T{h:02d}:{m:02d}:00Z", vis=300 if fog else 9999,
                                       wx="FG" if fog else "", fog="1" if fog else "0", vv="100" if fog else "",
                                       t=-5 + h * 0.5))
    _write_metar(str(tmp_path / "am"), "LBSF", "2026-12", rows)
    # tables at 00:00 each day: perfect fog forecast and T, persistence will miss the clearance at +2/+3 h
    for day in range(1, 8):
        d = tmp_path / "arch" / "2026" / "12" / f"{day:02d}"
        d.mkdir(parents=True)
        t0 = dt.datetime(2026, 12, day, 0, 0, tzinfo=UTC)
        cols = []
        for lead, label in P.LEADS.items():
            vt = t0 + dt.timedelta(hours=lead)
            fog = vt.hour < 2
            cols.append({"time": vt.isoformat(), "lead": label, "p_lt1000": 100 if fog else 0,
                         "p_lt2000": 100 if fog else 0, "p_cig200": 100 if fog else 0, "p_cig1500": 100 if fog else 0,
                         "vis_m": 300 if fog else 10000, "ceiling_ft": 100 if fog else None,
                         "t": -5 + vt.hour * 0.5, "td": -7, "wind_dir": "300", "wind_kt": 8, "gust_kt": None, "wx": None})
        with gzip.open(d / "table_0000.json.gz", "wt", encoding="utf-8") as f:
            json.dump(_table(t0.isoformat(), cols), f)
    out = tmp_path / "out"
    V.main(["--metar", str(tmp_path / "am"), str(tmp_path / "arch"), "--out", str(out)])
    res = json.load(open(out / "verification.json", encoding="utf-8"))
    for k in ("generated_at", "source"):
        assert res[k]
    fog3 = res["elements"]["fog"]["leads"]["3"]["all"]
    assert fog3["brier"] == 0.0 and fog3["brier_pers"] == 1.0
    assert res["elements"]["cig_lt200"]["leads"]["2"]["all"]["brier"] == 0.0
    assert res["elements"]["t"]["leads"]["6"]["all"]["mae"] == 0.0
    assert res["code_versions"] == {"abc1234": 7 * 6}
    assert (out / "verification.md").read_text(encoding="utf-8").startswith("# Проверка")
