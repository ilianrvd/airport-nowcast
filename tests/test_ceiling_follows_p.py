"""Temporary rule: the ceiling value follows its probability (decision of Ilian 11.12.2026, until stage 2)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.cloud import _value_follows_p
from tests.test_ceiling_blend import _run

VF = S.CLOUD["value_follows_p"]


def test_lbpd_case_zero_ft_becomes_200():
    # LBPD 11.12.2026: METAR without ceiling, ICON cloud base ~10-40 m -> raw value 0 ft, P(< 200 ft) < 50 %
    c = _run(None, 10)
    hits = [col for h, col in c.items() if h >= 6 and col["p_cig200"] < 50]
    assert hits
    for col in hits:
        assert col["ceiling_ft"] == 200 and col["ceiling_txt"] == "200"
        assert col["ceiling_ft_raw"] < 200


def test_probabilities_unchanged(monkeypatch):
    on = _run(None, 10)
    monkeypatch.setitem(S.CLOUD, "value_follows_p", None)
    off = _run(None, 10)
    for h in on:
        assert on[h]["p_cig200"] == off[h]["p_cig200"]
        assert on[h]["p_cig1500"] == off[h]["p_cig1500"]
    assert any(off[h]["ceiling_ft"] is not None and off[h]["ceiling_ft"] < 200 for h in off)


def test_low_value_kept_when_p200_high():
    col = {"ceiling_ft": 100, "ceiling_txt": "VV 100", "p_cig200": 70, "p_cig1500": 80}
    _value_follows_p(col, VF)
    assert col["ceiling_ft"] == 100 and "ceiling_ft_raw" not in col


def test_vv_raised():
    col = {"ceiling_ft": 100, "ceiling_txt": "VV 100", "p_cig200": 40, "p_cig1500": 60}
    _value_follows_p(col, VF)
    assert col["ceiling_ft"] == 200 and col["ceiling_txt"] == "VV 200"


def test_high_capped_when_p1500_likely():
    for v, txt in ((None, "висока"), (3000, "3000")):
        col = {"ceiling_ft": v, "ceiling_txt": txt, "p_cig200": 10, "p_cig1500": 55}
        _value_follows_p(col, VF)
        assert col["ceiling_ft"] == 1500 and col["ceiling_txt"] == "1500" and col["ceiling_ft_raw"] == v


def test_unchanged_otherwise():
    for col in ({"ceiling_ft": None, "ceiling_txt": "висока", "p_cig200": 5, "p_cig1500": 30},
                {"ceiling_ft": 800, "ceiling_txt": "800", "p_cig200": 20, "p_cig1500": 70},
                {"ceiling_ft": 3000, "ceiling_txt": "3000", "p_cig200": 5, "p_cig1500": 49}):
        before = dict(col)
        _value_follows_p(col, VF)
        assert col == before


def test_switch_off():
    col = {"ceiling_ft": 0, "ceiling_txt": "0", "p_cig200": 30, "p_cig1500": 60}
    _value_follows_p(col, None)
    assert col["ceiling_ft"] == 0
