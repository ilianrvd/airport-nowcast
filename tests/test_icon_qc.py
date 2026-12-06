"""06.12.2026: QC on the lowest model level (74) + visibility by Kunkel, archive only."""
import os, sys, json, time
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import src.fetch.icon_dwd as I
from tests.test_icon_deadline import _setup, CFG, NOW, AIRPORTS, STEPS, FILES_PER_STEP, RUN

QCFG = dict(CFG, model_level={"qc": [74]}, kunkel_from=("qc", 74), nb_round={"qc_ml74": 7},
            single_level=["t_2m", "vis"], nb_fields=["vis", "t_2m"])


def test_kunkel_vis_matches_1d_model_formula():
    assert I.kunkel_vis(None, 270.0, 500) is None
    assert I.kunkel_vis(0.0, 270.0, 500) == 10000.0
    assert I.kunkel_vis(3e-6, 270.0, 0) == 10000.0          # LWC 0.004 g/m3 <= 0.005 -> clear
    # sea level, 273.15 K: rho = 1.2922 kg/m3; qc 1e-4 kg/kg -> LWC 0.12922 g/m3
    v = I.kunkel_vis(1e-4, 273.15, 0)
    assert abs(v - 144.7 * 0.12922 ** -0.65) < 1.0          # ~550 m
    # higher terrain -> thinner air -> less LWC for the same qc -> better visibility
    assert I.kunkel_vis(1e-4, 273.15, 550) > v


def test_model_level_url():
    m = {"kind": "ml", "field": "qc", "level": 74, "step": 5}
    assert I._url(RUN, QCFG, m) == ("https://opendata.dwd.de/weather/nwp/v1/m/icon-eu/p/QC/lvt1/150/lv1/74/"
                                     "r/2026-11-27T00:00/s/PT005H00M.grib2")


def test_qc_fetched_stored_and_kunkel_added(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    calls = []

    def fake(url, cells, tmpdir, nb=None, deadline=None):
        calls.append(url)
        v = 1.23456789e-4 if "/p/QC/" in url else 273.15
        vals = {ic: v for ic in cells}
        return (None, None, vals) if nb is None else (None, None, vals, {ic: [v] * len(l) for ic, l in nb.items()})

    monkeypatch.setattr(I, "_download_points", fake)
    p, d = I.fetch_icon(NOW, AIRPORTS, QCFG, 12, str(tmp_path), "none.json", deadline=time.monotonic() + 60)
    assert "missing" not in d
    assert len([u for u in calls if "/p/QC/lvt1/150/lv1/74/" in u]) == len(STEPS)
    a = json.load(open(p))["airports"]["LBSF"]
    assert a["ml"]["qc"]["74"] == [1.23456789e-4] * len(STEPS)
    assert a["nb"]["qc_ml74"] == [[0.0001235]] * len(STEPS)          # rounded to 1e-7 in the nb
    vk = a["derived"]["vis_kunkel"]
    assert len(vk) == len(STEPS) and all(300 < v < 1000 for v in vk)
    assert len(a["nb"]["vis_kunkel"]) == len(STEPS) and all(300 < r[0] < 1000 for r in a["nb"]["vis_kunkel"])


def test_cached_run_without_qc_is_fetched_again(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    p, d = I.fetch_icon(NOW, AIRPORTS, dict(CFG, nb_fields=["vis", "t_2m"]), 12, str(tmp_path), "none.json",
                        deadline=time.monotonic() + 60)
    assert "ml" not in d["airports"]["LBSF"] or not d["airports"]["LBSF"]["ml"]
    calls = _setup(monkeypatch, tmp_path)
    p, d = I.fetch_icon(NOW, AIRPORTS, QCFG, 12, str(tmp_path), "none.json", deadline=time.monotonic() + 60)
    assert any("/p/QC/" in u for u in calls)
    assert d["airports"]["LBSF"]["ml"]["qc"]["74"] == [1.0] * len(STEPS)
