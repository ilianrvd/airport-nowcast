"""Predictors of the stage 2 ceiling model (P(ceiling < 200 ... 3000 ft)), decision of Ilian 15.12.2026.

The same 22 predictors as model A for visibility (vis_features.FEATURES), plus IFS low cloud, total cloud and
precipitation at the valid time. The output of model A is NOT an input: the probe of 15.12.2026 (portal project files,
reports/2026-12-15-ceiling-model-probe/) showed it adds nothing, because the ceiling model already sees the same
predictors, so the link with fog comes from them. One logistic model per threshold (thresholds.py), with the
persistence terms relative to the ceiling now.
"""
import math

from . import vis_features as VF

THRESHOLDS_FT = [200, 500, 1000, 1500, 3000]
CIG_CAP = VF.CIG_CAP          # ft; no ceiling -> cap
CIG_FLOOR = 50.0

EXTRA = [
    "cc_low_ifs",   # IFS low cloud cover at the valid time, %
    "cc_ifs",       # IFS total cloud cover at the valid time, %
    "pr_ifs",       # IFS precipitation at the valid time, mm/h
]
FEATURES = VF.FEATURES + EXTRA


def cig_class(cig_ft):
    """Ordinal class: 0 = below 200 ft ... 5 = 3000 ft and more (no ceiling included)."""
    c = CIG_CAP if cig_ft is None else cig_ft
    return sum(1 for t in THRESHOLDS_FT if c >= t)


def lc0(cig_ft):
    """ln of the ceiling now, ft (no ceiling -> cap); the persistence input of the per-threshold models."""
    c = CIG_CAP if cig_ft is None else cig_ft
    return math.log(min(max(float(c), CIG_FLOOR), CIG_CAP))


def features(icao, lat, lon, t_valid, lead_h, metar0, metar_2h, ifs_valid, ifs_t0, icon_t0, metar_3h=None):
    """Dict of FEATURES (None where an input is missing)."""
    x = VF.features(icao, lat, lon, t_valid, lead_h, metar0, metar_2h, ifs_valid, ifs_t0, icon_t0, metar_3h=metar_3h)
    iv = ifs_valid or {}
    x["cc_low_ifs"] = iv.get("cc_low")
    x["cc_ifs"] = iv.get("cc")
    x["pr_ifs"] = iv.get("precip_mm")
    return x
