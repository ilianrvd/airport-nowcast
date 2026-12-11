"""Temporary rule: the visibility value does not ignore P(< 1000 m) (decision of Ilian 11.12.2026, until stage 2)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import _value_follows_p

VF = S.VIS["value_follows_p"]


def _col(vis, p, wx=""):
    return {"vis_m": vis, "p_lt1000": p, "wx": wx}


def _run(*cols):
    cols = [_col(9999, 0)] + list(cols)
    _value_follows_p(cols, VF)
    return cols[1:]


def test_mid():
    c = _run(_col(10000, 30), _col(7000, 59), _col(4000, 45))
    assert c[0]["vis_m"] == 7000 and c[0]["vis_m_raw"] == 10000 and c[0]["wx"] == ""   # BR only < 5000 m
    assert c[1]["vis_m"] == 4000 and c[1]["wx"] == "BR"
    assert c[2]["vis_m"] == 4000 and "vis_m_raw" not in c[2]                           # not above 4000


def test_high():
    c = _run(_col(10000, 60), _col(7000, 80), _col(4500, 90))
    assert c[0]["vis_m"] == 6000
    assert c[1]["vis_m"] == 3000 and c[1]["wx"] == "BR"
    assert c[2]["vis_m"] == 4500 and "vis_m_raw" not in c[2]


def test_low_p_unchanged_and_probability_untouched():
    c = _run(_col(10000, 29), _col(8000, 70))
    assert c[0]["vis_m"] == 10000
    assert c[1]["p_lt1000"] == 70


def test_precip_no_br():
    c = _run(_col(7000, 70, wx="-RA"))
    assert c[0]["vis_m"] == 3000 and c[0]["wx"] == "-RA"


def test_now_column_and_switch_off():
    cols = [_col(9999, 100), _col(10000, 90)]
    _value_follows_p(cols, VF)
    assert cols[0]["vis_m"] == 9999
    cols = [_col(9999, 0), _col(10000, 90)]
    _value_follows_p(cols, None)
    assert cols[1]["vis_m"] == 10000


def test_high_below_1000_gets_fg():
    from src.process.visibility import _consistency
    cols = [_col(9999, 0), dict(_col(4800, 75), wx_src="N", t_raw=1.0, td_raw=0.5)]
    _value_follows_p(cols, VF)
    _consistency(cols)
    assert cols[1]["vis_m"] == 800 and cols[1]["wx"] == "FG"
