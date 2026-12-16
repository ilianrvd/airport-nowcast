"""City SYNOP visibility (Sofia 15614) as a predictor of model A for LBSF (16.12.2026)."""
import datetime as dt
import math

import config.settings as S
from src.fetch.synop import decode, vis_code
from src.stage2 import shadow_vis as SV
from src.stage2 import vis_features as VF

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 14, 18, 30, tzinfo=UTC)


def test_vis_code():
    assert vis_code("05") == 500 and vis_code("50") == 5000 and vis_code("60") == 10000
    assert vis_code("85") == 55000 and vis_code("//") is None


def test_decode_visibility():
    assert decode("AAXX 15061 15614 12603 72301 11003 21008")["vis_m"] == 300
    assert decode("AAXX 15211 15614 42665 30000 10016 21003")["vis_m"] == 15000


def test_city_lvis():
    assert VF.city_lvis("LBGO", 300) == 0.0
    assert VF.city_lvis("LBSF", None) is None
    assert VF.city_lvis("LBSF", 20000) == 0.0
    assert math.isclose(VF.city_lvis("LBSF", 1000), math.log(0.1))
    assert math.isclose(VF.city_lvis("LBSF", 10), math.log(0.01))


def _syn(h, vis):
    return {"time": (T0 - dt.timedelta(hours=h)).isoformat(), "vis_m": vis}


def test_city_vis_takes_last_report_before_t0():
    syn = {"15614": [_syn(3.5, 8000), _syn(0.5, 600), _syn(-0.5, 9000)]}
    assert SV._city_vis(syn, "LBSF", T0, S) == 600          # the future report is ignored
    assert SV._city_vis(syn, "LBGO", T0, S) is None          # no city station
    assert SV._city_vis({"15614": [_syn(5, 600)]}, "LBSF", T0, S) is None   # too old
    assert SV._city_vis(None, "LBSF", T0, S) is None


def test_model_uses_city_feature():
    import json
    m = json.load(open(S.STAGE2_VIS["model"]))
    assert "s_lvis_city" in m["features"]
