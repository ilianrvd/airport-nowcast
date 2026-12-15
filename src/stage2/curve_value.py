"""Value and TEMPO from the probability curve P(< x) (decision of Ilian 11.12.2026, docs/plan.md "Схема за етап 2").

value = the x where the curve reaches 50 % (median), log interpolation between thresholds.
TEMPO = the x where the curve reaches 30 %, shown only when it differs enough from the value:
        below half of the value, or across an operational threshold the value does not cross
        (visibility 1000 m; ceiling 200 and 1500 ft).
Only in the shadow for now; the table keeps its own value until Ilian decides.
"""
import math

VIS_CROSS_M = (1000,)
CIG_CROSS_FT = (200, 1500)


def quantile(thresholds, cum, q):
    """x with P(< x) = q. cum[k] = P(< thresholds[k]) as fractions, non-decreasing.
    Returns (x, flag): flag "below" when q is reached already below the lowest threshold,
    "above" when the curve stays under q up to the highest threshold (x = None)."""
    if cum[0] >= q:
        return thresholds[0], "below"
    for k in range(1, len(thresholds)):
        if cum[k] >= q:
            p0, p1 = cum[k - 1], cum[k]
            w = 0.0 if p1 <= p0 else (q - p0) / (p1 - p0)
            lx = math.log(thresholds[k - 1]) + w * (math.log(thresholds[k]) - math.log(thresholds[k - 1]))
            return math.exp(lx), None
    return None, "above"


def round_vis(x):
    """METAR-like steps: 50 m below 800 m, 100 m below 5000 m, 1000 m above."""
    if x < 800:
        return int(round(x / 50.0) * 50)
    if x < 5000:
        return int(round(x / 100.0) * 100)
    return int(min(round(x / 1000.0) * 1000, 9999))


def round_cig(x):
    return int(max(round(x / 100.0) * 100, 100))


def _tempo(value, tempo, cross):
    if tempo is None:
        return False
    if value is None:
        return any(tempo < c for c in cross)
    return tempo < value / 2.0 or any(tempo < c <= value for c in cross)


def vis_value(thresholds_m, cum):
    """{"vis_m", "vis_tempo_m", "vis_wx", "vis_tempo_wx"}; vis_m 9999 when the curve stays under 50 %."""
    x50, f50 = quantile(thresholds_m, cum, 0.5)
    x30, f30 = quantile(thresholds_m, cum, 0.3)
    val = 9999 if f50 == "above" else (round_vis(x50 if f50 is None else x50 / 2.0))
    tmp = None if f30 == "above" else round_vis(x30 if f30 is None else x30 / 2.0)
    wx = lambda v: None if v is None else ("FG" if v < 1000 else "BR" if v <= 5000 else None)
    show = _tempo(None if f50 == "above" else val, tmp, VIS_CROSS_M)
    return {"vis_m": val, "vis_wx": wx(val),
            "vis_tempo_m": tmp if show else None, "vis_tempo_wx": wx(tmp) if show else None}


def cig_value(thresholds_ft, cum):
    """{"cig_ft", "cig_tempo_ft"}; cig_ft None = no ceiling below the highest threshold (3000 ft)."""
    x50, f50 = quantile(thresholds_ft, cum, 0.5)
    x30, f30 = quantile(thresholds_ft, cum, 0.3)
    val = None if f50 == "above" else round_cig(x50 if f50 is None else x50 / 2.0)
    tmp = None if f30 == "above" else round_cig(x30 if f30 is None else x30 / 2.0)
    show = _tempo(val, tmp, CIG_CROSS_FT)
    return {"cig_ft": val, "cig_tempo_ft": tmp if show else None}
