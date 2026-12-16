"""Shadow run of model A (src/stage2/shadow_vis.py): stored next to the table, never breaks it."""
import datetime as dt

import numpy as np
import pytest

import config.settings as S
from src.stage2 import shadow_vis as SV

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 14, 18, 0, tzinfo=UTC)


def _metar(h, vis, t, td, qnh=1019):
    return {"time": T0 - dt.timedelta(hours=h), "vis_m": vis, "cavok": False, "temp_c": t, "dew_c": td,
            "wind_kt": 3, "ceiling_ft": None, "qnh_hpa": qnh}


def _ifs(vis, rh=95.0):
    times = [(T0 + dt.timedelta(hours=k)).isoformat() for k in range(-3, 15)]
    n = len(times)
    return {"times": times, "airports": {"LBSF": {
        "visibility": [vis] * n, "relative_humidity_2m": [rh] * n, "boundary_layer_height": [80.0] * n,
        "temperature_2m": [-2.0] * n, "dew_point_2m": [-2.5] * n, "cloud_cover": [10.0] * n,
        "cloud_cover_low": [5.0] * n, "cloud_cover_mid": [0.0] * n, "cloud_cover_high": [10.0] * n}}}


def _icon():
    t = np.array([(T0 + dt.timedelta(hours=k)).timestamp() for k in range(-3, 15)])
    z = np.zeros(len(t))
    return {"t": t, "t2m": z - 2.0, "profile": {925: (z + 800, z + 1.0, z + 50), 850: (z + 1500, z - 1.0, z + 50)}}


def _cols():
    return [{"time": (T0 + dt.timedelta(minutes=30 * k)).isoformat()} for k in range(0, 27)]


METARS_FOG = [_metar(0, 600, -2, -2), _metar(0.5, 900, -2, -2), _metar(2, 3000, -1, -2), _metar(3, 6000, 0, -2)]
METARS_DRY = [_metar(0, 9999, 8, -6), _metar(0.5, 9999, 8, -6), _metar(2, 9999, 9, -6), _metar(3, 9999, 10, -6)]


SYNOP = {"15614": [{"time": (T0 - dt.timedelta(hours=1)).isoformat(), "vis_m": 2000}]}


def test_shape_and_monotonic():
    out = SV.compute("LBSF", METARS_FOG, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"], synop=SYNOP)
    assert out["t0"] == T0.isoformat() and out["missing"] == []
    assert 0 < out["cols"][0]["lead_h"] <= 0.5 and out["cols"][-1]["lead_h"] <= SV.MAX_LEAD_H
    for c in out["cols"]:
        p = [c[f"p_lt{t}"] for t in (200, 500, 1000, 2000, 3000, 5000, 8000)]
        assert p == sorted(p) and 0 <= p[0] and p[-1] <= 100


def test_fog_now_vs_dry():
    fog = SV.compute("LBSF", METARS_FOG, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"])
    dry = SV.compute("LBSF", METARS_DRY, _icon(), _ifs(30000, 60.0), _cols(), S, S.STAGE2_VIS["model"])
    assert fog["cols"][0]["p_lt1000"] >= 30 > 5 >= dry["cols"][0]["p_lt1000"]
    assert fog["cols"][0]["p_lt2000"] >= 60


def test_missing_inputs_filled_and_listed():
    out = SV.compute("LBSF", METARS_FOG[:1], None, None, _cols(), S, S.STAGE2_VIS["model"])
    assert {"lvis_ifs", "inv925", "cool3", "dqnh3"} <= set(out["missing"])
    assert out["cols"]


def test_no_metar():
    assert SV.compute("LBSF", [], None, None, _cols(), S, S.STAGE2_VIS["model"]) is None


def test_value_in_shadow():
    fog = SV.compute("LBSF", METARS_FOG, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"])
    dry = SV.compute("LBSF", METARS_DRY, _icon(), _ifs(30000, 60.0), _cols(), S, S.STAGE2_VIS["model"])
    assert fog["cols"][0]["vis_m"] < 2000 and fog["cols"][0]["vis_wx"] in ("FG", "BR")
    assert dry["cols"][0]["vis_m"] == 9999


def test_city_synop_missing_is_reported_only_for_lbsf():
    out = SV.compute("LBSF", METARS_FOG, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"])
    assert out["missing"] == ["s_lvis_city"]
    out = SV.compute("LBGO", METARS_FOG, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"])
    assert "s_lvis_city" not in (out or {}).get("missing", [])


def test_city_fog_raises_p1000():
    lo = SV.compute("LBSF", METARS_DRY, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"],
                    synop={"15614": [{"time": (T0 - dt.timedelta(hours=1)).isoformat(), "vis_m": 9000}]})
    hi = SV.compute("LBSF", METARS_DRY, _icon(), _ifs(800), _cols(), S, S.STAGE2_VIS["model"],
                    synop={"15614": [{"time": (T0 - dt.timedelta(hours=1)).isoformat(), "vis_m": 300}]})
    assert hi["cols"][1]["p_lt1000"] >= lo["cols"][1]["p_lt1000"]
