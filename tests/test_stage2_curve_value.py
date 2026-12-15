"""Value and TEMPO from the probability curve (src/stage2/curve_value.py, decision 11.12.2026)."""
import math

from src.stage2 import curve_value as CV

VT = [200, 500, 1000, 2000, 3000, 5000, 8000]
CT = [200, 500, 1000, 1500, 3000]


def test_quantile_log_interpolation():
    x, f = CV.quantile(VT, [0.1, 0.2, 0.4, 0.6, 0.7, 0.8, 0.9], 0.5)
    assert f is None and math.isclose(x, math.sqrt(1000 * 2000), rel_tol=1e-9)
    assert CV.quantile(VT, [0.6] * 7, 0.5) == (200, "below")
    assert CV.quantile(VT, [0.0] * 6 + [0.2], 0.5) == (None, "above")


def test_vis_value_fog_with_tempo():
    # median between 2000 and 3000 m, 30 % at 500-1000 m -> "2400 BR TEMPO 700 FG"
    v = CV.vis_value(VT, [0.05, 0.25, 0.35, 0.45, 0.55, 0.7, 0.85])
    assert 2000 <= v["vis_m"] <= 3000 and v["vis_wx"] == "BR"
    assert v["vis_tempo_m"] is not None and v["vis_tempo_m"] < 1000 and v["vis_tempo_wx"] == "FG"


def test_vis_value_no_tempo_when_close():
    v = CV.vis_value(VT, [0.0, 0.0, 0.0, 0.1, 0.4, 0.6, 0.9])
    assert 3000 <= v["vis_m"] <= 5000 and v["vis_tempo_m"] is None


def test_vis_value_clear():
    v = CV.vis_value(VT, [0.0] * 6 + [0.05])
    assert v == {"vis_m": 9999, "vis_wx": None, "vis_tempo_m": None, "vis_tempo_wx": None}


def test_cig_value():
    assert CV.cig_value(CT, [0.0, 0.0, 0.05, 0.1, 0.2]) == {"cig_ft": None, "cig_tempo_ft": None}
    c = CV.cig_value(CT, [0.35, 0.6, 0.8, 0.9, 0.95])
    assert 200 <= c["cig_ft"] <= 500 and c["cig_tempo_ft"] is not None and c["cig_tempo_ft"] < 200
    assert CV.cig_value(CT, [0.7, 0.9, 1, 1, 1])["cig_ft"] == 100
