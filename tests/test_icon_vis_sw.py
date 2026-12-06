"""06.12.2026: second visibility vis_sw (Stoelinga & Warner + Koschmieder), archive only."""
import os, sys, json, time, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import src.fetch.icon_dwd as I
from tests.test_icon_deadline import _setup, CFG, NOW, AIRPORTS, STEPS

T = 273.15


def test_clear_air_dry():
    # RH < 70 %: only clean air 0.065 km-1 -> 60 km, capped at 50 km
    assert I.sw_vis(0.0, 0.0, T + 10, T - 5, 5.0, 0.0, 0) == 50000.0


def test_haze_never_below_about_4_km():
    v = I.sw_vis(0.0, 0.0, T, T, 5.0, 0.0, 0)                 # RH 100 -> cap 99.5, windy
    assert abs(v - 3912 / (0.065 * 60 ** 0.65)) < 5 and v > 4000


def test_cloud_water_stoelinga_warner():
    rho = 101325.0 / (287.058 * T)
    qc = 0.05 / 1000.0 / rho                                   # C_cw = 0.05 g/m3
    v = I.sw_vis(qc, 0.0, T, T - 5, 5.0, 0.0, 0)
    beta = 144.7 * 0.05 ** 0.88 + 0.065 * (0.30 / (1 - I._rh(T, T - 5) / 100)) ** 0.65
    assert abs(v - 3912 / beta) < 1 and v < 400               # far below Kunkel of the 1D model (~1000 m)


def test_radiation_fog_cap():
    td = T - 0.2                                               # RH ~ 98.6 %
    assert I.sw_vis(0.0, 0.0, T, td, 1.0, 1.0, 0) == 1000.0    # calm -> cap
    assert I.sw_vis(0.0, 0.0, T, td, 3.0, 0.0, 0) > 4000       # 3 m/s -> no cap


def test_snow_rate_reduces_visibility():
    v0 = I.sw_vis(0.0, 0.0, T - 2, T - 4, 5.0, 0.0, 500)
    v1 = I.sw_vis(0.0, 0.0, T - 2, T - 4, 5.0, 0.0, 500, snow_mm_h=1.0)
    assert v1 < 1500 < v0


def test_rates_from_accumulated():
    assert I._rates([[0, 1, 3], [0, 0, 1]], [2, 3, 4]) == [1.0, 1.0, 3.0]
    assert I._rates([[0, None, 3]], [2, 3, 4]) == [0.0, 0.0, 0.0]


def test_fetch_writes_vis_sw(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)

    def fake(url, cells, tmpdir, nb=None, deadline=None):
        v = {"/p/QC/": 0.0, "/p/QI/": 0.0, "/p/T_2M/": T, "/p/TD_2M/": T - 0.1,
             "/p/U_10M/": 0.5, "/p/V_10M/": 0.5}
        x = next((val for k, val in v.items() if k in url), 1.0)
        vals = {ic: x for ic in cells}
        return (None, None, vals) if nb is None else (None, None, vals, {ic: [x] * len(l) for ic, l in nb.items()})

    monkeypatch.setattr(I, "_download_points", fake)
    cfg = dict(CFG, single_level=["t_2m", "td_2m", "u_10m", "v_10m", "vis"],
               nb_fields=["vis", "t_2m", "td_2m", "u_10m", "v_10m"],
               model_level={"qc": [74], "qi": [74]}, kunkel_from=("qc", 74), sw_from=74)
    p, d = I.fetch_icon(NOW, AIRPORTS, cfg, 12, str(tmp_path), "none.json", deadline=time.monotonic() + 60)
    a = json.load(open(p))["airports"]["LBSF"]
    assert a["ml"]["qi"]["74"] == [0.0] * len(STEPS)
    assert a["derived"]["vis_sw"] == [1000.0] * len(STEPS)          # calm, saturated -> radiation fog cap
    assert a["derived"]["vis_kunkel"] == [10000.0] * len(STEPS)     # no cloud water
    assert a["nb"]["vis_sw"] == [[1000.0]] * len(STEPS)
