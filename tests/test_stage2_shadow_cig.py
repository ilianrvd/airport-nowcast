"""Shadow run of the stage 2 ceiling model (src/stage2/shadow_cig.py): stored next to the table, never breaks it."""
import datetime as dt

import numpy as np

import config.settings as S
from src.stage2 import cig_features as CF
from src.stage2 import shadow_cig as SC

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 14, 18, 0, tzinfo=UTC)
MODEL = S.STAGE2_CIG["model"]


def _metar(h, vis, t, td, ceil, qnh=1019):
    return {"time": T0 - dt.timedelta(hours=h), "vis_m": vis, "cavok": False, "temp_c": t, "dew_c": td,
            "wind_kt": 3, "ceiling_ft": ceil, "qnh_hpa": qnh}


def _ifs(vis, rh=95.0, ccl=100.0):
    times = [(T0 + dt.timedelta(hours=k)).isoformat() for k in range(-3, 15)]
    n = len(times)
    return {"times": times, "airports": {"LBSF": {
        "visibility": [vis] * n, "relative_humidity_2m": [rh] * n, "boundary_layer_height": [80.0] * n,
        "temperature_2m": [-2.0] * n, "dew_point_2m": [-2.5] * n, "cloud_cover_low": [ccl] * n,
        "cloud_cover": [ccl] * n, "precipitation": [0.0] * n}}}


def _icon():
    t = np.array([(T0 + dt.timedelta(hours=k)).timestamp() for k in range(-3, 15)])
    z = np.zeros(len(t))
    return {"t": t, "t2m": z - 2.0, "profile": {925: (z + 800, z + 1.0, z + 50), 850: (z + 1500, z - 1.0, z + 50)}}


def _cols():
    return [{"time": (T0 + dt.timedelta(minutes=30 * k)).isoformat()} for k in range(0, 27)]


LOW = [_metar(0, 300, -2, -2, 100), _metar(0.5, 400, -2, -2, 100), _metar(2, 1500, -1, -2, 400),
       _metar(3, 4000, 0, -2, 800)]
HIGH = [_metar(0, 9999, 8, -6, None), _metar(0.5, 9999, 8, -6, None), _metar(2, 9999, 9, -6, None),
        _metar(3, 9999, 10, -6, None)]


def test_shape_and_monotonic():
    out = SC.compute("LBSF", LOW, _icon(), _ifs(800), _cols(), S, MODEL)
    assert out["t0"] == T0.isoformat() and out["missing"] == []
    assert 0 < out["cols"][0]["lead_h"] <= 0.5 and out["cols"][-1]["lead_h"] <= SC.MAX_LEAD_H
    for c in out["cols"]:
        p = [c[f"p_lt{t}ft"] for t in CF.THRESHOLDS_FT]
        assert p == sorted(p) and 0 <= p[0] and p[-1] <= 100


def test_low_now_vs_no_ceiling():
    low = SC.compute("LBSF", LOW, _icon(), _ifs(800), _cols(), S, MODEL)
    high = SC.compute("LBSF", HIGH, _icon(), _ifs(30000, 60.0, 0.0), _cols(), S, MODEL)
    assert low["cols"][0]["p_lt200ft"] >= 30 > 5 >= high["cols"][0]["p_lt200ft"]
    assert low["cols"][0]["p_lt500ft"] >= 90
    assert low["cols"][0]["p_lt1500ft"] >= 80 and high["cols"][0]["p_lt1500ft"] <= 10


def test_missing_inputs_filled_and_listed():
    out = SC.compute("LBSF", LOW[:1], None, None, _cols(), S, MODEL)
    assert {"cc_low_ifs", "lvis_ifs", "inv925"} <= set(out["missing"])
    assert out["cols"]


def test_no_metar():
    assert SC.compute("LBSF", [], None, None, _cols(), S, MODEL) is None


def test_classes():
    assert CF.cig_class(150) == 0 and CF.cig_class(1200) == 3 and CF.cig_class(None) == 5


def test_value_in_shadow():
    low = SC.compute("LBSF", LOW, _icon(), _ifs(800), _cols(), S, MODEL)
    high = SC.compute("LBSF", HIGH, _icon(), _ifs(30000, 60.0, 0.0), _cols(), S, MODEL)
    assert low["cols"][0]["cig_ft"] is not None and low["cols"][0]["cig_ft"] <= 500
    assert high["cols"][0]["cig_ft"] is None
