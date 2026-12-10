import os, sys
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process import fog_scenario as fs

CFG = S.FOG_SCENARIO
T0 = dt.datetime(2026, 12, 10, 18, 0, tzinfo=dt.timezone.utc)


def _cols(p_at_h=6, p=60):
    cols = [{"lead": "METAR", "time": T0.isoformat()}]
    for h in range(1, 13):
        t = T0 + dt.timedelta(hours=h)
        cols.append({"time": t.isoformat(), "p_lt1000_raw": p if h == p_at_h else 10,
                     "p_lt1000": 90, "t_raw": 2.0 - 0.3 * h, "td_raw": 0.5 - 0.1 * h,
                     "wind_kt": 2, "low_cloud": None, "ceiling_ft": None})
    return cols


def _m(t, vis=9999, wx=(), t_c=1.0, td=0.0, wind=2, cig=None):
    return {"time": t, "vis_m": vis, "wx": list(wx), "temp_c": t_c, "dew_c": td,
            "wind_kt": wind, "ceiling_ft": cig}


def _table(cols):
    return {"airports": {"LBSF": {"cols": cols}}}


def test_deficit_ice_below_zero():
    assert fs.deficit(2.0, 1.0) == 1.0
    assert fs.deficit(-5.0, -6.0) < 1.0      # frost point above dew point


def test_is_fog_excludes_shallow_and_vicinity():
    assert fs.is_fog(_m(T0, vis=300, wx=["FG"]))
    assert fs.is_fog(_m(T0, vis=300, wx=["FZFG"]))
    assert not fs.is_fog(_m(T0, vis=300, wx=["MIFG"]))
    assert not fs.is_fog(_m(T0, vis=300, wx=["VCFG"]))
    assert not fs.is_fog(_m(T0, vis=1500, wx=["FG"]))


def test_red_hour_uses_raw_probability():
    assert fs.find_red(_cols(p_at_h=6), T0, CFG) == T0 + dt.timedelta(hours=6)
    assert fs.find_red(_cols(p_at_h=1), T0, CFG) is None      # lead < 2 h
    assert fs.find_red(_cols(p=40), T0, CFG) is None


def test_freeze_and_same_event_not_refrozen():
    st, closed = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    sc = st["active"]["LBSF"]
    assert sc["X"] == "2026-12-11T00:00:00Z" and sc["status"] == "on_track" and not closed
    del st["active"]["LBSF"]
    st, _ = fs.update(st, _table(_cols(p_at_h=7)), {"LBSF": [_m(T0)]}, T0 + dt.timedelta(hours=1), CFG)
    assert "LBSF" not in st["active"]                  # within same_event_h of last X


def test_cloud_twice_in_window_deviates():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    ms = [_m(T0)] + [_m(T0 + dt.timedelta(hours=3, minutes=30 * k), cig=1500) for k in range(1, 3)]
    st, closed = fs.update(st, _table(_cols()), {"LBSF": ms}, T0 + dt.timedelta(hours=4, minutes=1), CFG)
    sc = st["active"]["LBSF"]
    assert sc["status"] == "deviating" and "облак" in sc["reason"] and not closed


def test_cloud_outside_window_ignored():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    ms = [_m(T0 + dt.timedelta(minutes=30 * k), cig=1500) for k in range(1, 3)]
    st, _ = fs.update(st, _table(_cols()), {"LBSF": ms}, T0 + dt.timedelta(hours=1, minutes=1), CFG)
    assert st["active"]["LBSF"]["status"] != "deviating"


def test_fog_closes_verified_or_early():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    on = T0 + dt.timedelta(hours=5, minutes=30)
    st, closed = fs.update(st, _table(_cols()), {"LBSF": [_m(on, vis=200, wx=["FG"])]},
                           on + dt.timedelta(minutes=5), CFG)
    assert closed[0]["outcome"] == "fog" and closed[0]["status"] == "verified"
    assert "LBSF" not in st["active"]

    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    on = T0 + dt.timedelta(hours=3)
    st, closed = fs.update(st, _table(_cols()), {"LBSF": [_m(on, vis=200, wx=["FG"])]},
                           on + dt.timedelta(minutes=5), CFG)
    assert closed[0]["status"] == "early"


def test_no_fog_closes_after_window():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    end = T0 + dt.timedelta(hours=6 + CFG["close_after_h"], minutes=1)
    st, closed = fs.update(st, _table(_cols()), {"LBSF": [_m(T0)]}, end, CFG)
    assert closed[0]["outcome"] == "no_fog" and closed[0]["status"] == "not_verified"


def test_no_freeze_when_fog_already_observed():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0, vis=200, wx=["FG"])]}, T0, CFG)
    assert not st["active"]
