"""Model WS needs at least WIND["ws"]["min_models"] models that meet the condition on their own
(temporary rule until calibration, Ilian 08.12.2026)."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.wind_temp import _ws_count

TS = np.array([0.0, 3600.0])


def _model(w850, sfc=8.0, d850=300.0, dsfc=300.0):
    """Series with constant 10 m and 850 hPa wind (kt, direction in degrees)."""
    r850, rs = np.radians(d850), np.radians(dsfc)
    return {"t": TS, "u": np.full(2, -sfc * np.sin(rs)), "v": np.full(2, -sfc * np.cos(rs)),
            "w850": np.full(2, w850), "u850": np.full(2, -w850 * np.sin(r850)),
            "v850": np.full(2, -w850 * np.cos(r850))}


def test_default_is_two():
    assert S.WIND["ws"]["min_models"] == 2


def test_only_icon_meets_condition():
    models = {"icon": _model(35), "aladin": _model(20), "gfs": _model(18), "ifs": {"t": TS}}
    assert _ws_count(models, 0.0, 20, 25) == 1


def test_two_models_meet_condition():
    models = {"icon": _model(35), "aladin": _model(33), "gfs": _model(18)}
    assert _ws_count(models, 0.0, 20, 25) == 2


def test_strong_850_but_small_difference_does_not_count():
    # 850 hPa 30 kt, 10 m 15 kt from the same direction: difference 15 kt < 20 kt
    models = {"icon": _model(30, sfc=15), "aladin": _model(30, sfc=15)}
    assert _ws_count(models, 0.0, 20, 25) == 0
