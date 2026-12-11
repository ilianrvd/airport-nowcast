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


def test_fog_onset_then_followed_until_it_lifts():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    on = T0 + dt.timedelta(hours=5, minutes=30)
    ms = [_m(on, vis=200, wx=["FG"])]
    st, closed = fs.update(st, _table(_cols()), {"LBSF": ms}, on + dt.timedelta(minutes=5), CFG)
    sc = st["active"]["LBSF"]
    assert not closed and sc["status"] == "verified" and sc["phase"] == "fog" and sc["onset"]
    ms += [_m(on + dt.timedelta(hours=3), vis=100, wx=["FZFG"]),
           _m(on + dt.timedelta(hours=6), vis=3000, wx=["BR"]),
           _m(on + dt.timedelta(hours=6, minutes=30), vis=6000)]
    st, closed = fs.update(st, _table(_cols()), {"LBSF": ms}, on + dt.timedelta(hours=6, minutes=35), CFG)
    sc = closed[0]
    assert sc["outcome"] == "fog" and sc["phase"] == "closed"
    assert sc["fog_end"] == fs._iso(on + dt.timedelta(hours=6)) and sc["fog_hours"] == 6.0
    assert sc["fog_min_vis_m"] == 100
    assert [h["phase"] for h in sc["history"]] == ["before", "fog", "closed"]


def test_fog_early_onset():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    on = T0 + dt.timedelta(hours=3)
    st, _ = fs.update(st, _table(_cols()), {"LBSF": [_m(on, vis=200, wx=["FG"])]},
                      on + dt.timedelta(minutes=5), CFG)
    assert st["active"]["LBSF"]["status"] == "early"


def test_signs_well_before_x_mean_ahead():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0, t_c=3, td=0)]}, T0, CFG)
    assert st["active"]["LBSF"]["status"] == "on_track"
    br = T0 + dt.timedelta(hours=2)
    st, _ = fs.update(st, _table(_cols()), {"LBSF": [_m(br, vis=4000, wx=["BR"])]},
                      br + dt.timedelta(minutes=5), CFG)
    sc = st["active"]["LBSF"]
    assert sc["steps"]["signs"] == fs._iso(br)
    assert sc["status"] == "early" and sc["eta"] == fs._iso(br + dt.timedelta(hours=1.5))


def test_signs_close_to_x_stay_on_track():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0, t_c=3, td=0)]}, T0, CFG)
    br = T0 + dt.timedelta(hours=5)
    st, _ = fs.update(st, _table(_cols()), {"LBSF": [_m(br, vis=4000, wx=["BR"], t_c=-1.5, td=-1.6)]},
                      br + dt.timedelta(minutes=5), CFG)
    assert st["active"]["LBSF"]["status"] == "on_track"


def test_no_fog_closes_after_window():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    end = T0 + dt.timedelta(hours=6 + CFG["close_after_h"], minutes=1)
    st, closed = fs.update(st, _table(_cols()), {"LBSF": [_m(T0)]}, end, CFG)
    assert closed[0]["outcome"] == "no_fog" and closed[0]["status"] == "not_verified"
    assert closed[0]["phase"] == "closed"


def test_no_freeze_when_fog_already_observed():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0, vis=200, wx=["FG"])]}, T0, CFG)
    assert not st["active"]


def test_history_keeps_what_the_table_says_now():
    st, _ = fs.update({}, _table(_cols()), {"LBSF": [_m(T0)]}, T0, CFG)
    h = st["active"]["LBSF"]["history"][-1]["table_now"]
    assert h["red"] == "2026-12-11T00:00:00Z" and h["p_raw_at_x"] == 60 and h["p_at_x"] == 90
    later = T0 + dt.timedelta(hours=1)
    st, _ = fs.update(st, _table(_cols(p=20)), {"LBSF": [_m(later)]}, later, CFG)   # the table dropped it
    h = st["active"]["LBSF"]["history"][-1]["table_now"]
    assert h["red"] is None and h["p_raw_at_x"] == 20 and h["p_raw_max_x2h"] == 20
    assert st["active"]["LBSF"]["X"] == "2026-12-11T00:00:00Z"    # the frozen scenario stays
