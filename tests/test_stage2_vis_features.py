"""Predictors of model A (src/stage2/vis_features.py)."""
import os, sys, math
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src.stage2 import vis_features as VF


def test_vis_class():
    assert VF.vis_class(150) == 0
    assert VF.vis_class(200) == 1
    assert VF.vis_class(999) == 2
    assert VF.vis_class(1000) == 3
    assert VF.vis_class(9999) == 7


def test_solar_elevation_sofia():
    t_noon = dt.datetime(2026, 12, 21, 10, 30, tzinfo=dt.timezone.utc)
    t_night = dt.datetime(2026, 12, 21, 23, 0, tzinfo=dt.timezone.utc)
    assert 20 < VF.solar_elevation(42.69, 23.41, t_noon) < 26     # ~24 deg at the winter solstice
    assert VF.solar_elevation(42.69, 23.41, t_night) < -40


def test_features_missing_inputs_are_none():
    x = VF.features("LBSF", 42.69, 23.41, dt.datetime(2026, 12, 14, 19, tzinfo=dt.timezone.utc), 1.0,
                    {"vis": 4300, "t": -2, "td": -2, "wkt": 6, "ceil": 2300}, None, None, None, None)
    assert set(x) == set(VF.FEATURES)
    assert x["dd0"] == 0 and x["dd_tr"] is None and x["lvis_ifs"] is None and x["g_LBSF"] == 1.0
    assert x["cool3"] is None and x["inv850"] is None
    assert abs(x["lv0"] - math.log(4300)) < 1e-9
