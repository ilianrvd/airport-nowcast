"""Predictors of model A for visibility / fog (docs/plan.md, "Изтеглен график за видимостта и мъглата").

The same functions serve the training set (archives) and, later, the shadow run (live inputs), so that the
model sees the same numbers in both. Inputs are plain dicts; None = missing.

  metar0, metar_2h, metar_3h : METAR at t0, 2 h and 3 h before {"vis", "t", "td", "wkt", "ceil", "qnh"}
  city_vis_m       : visibility of the city SYNOP (LBSF: Sofia 15614) last available before t0, or None
  ifs_valid        : IFS run (available at t0) at the valid time {"vis_m", "rh", "cc_low", "blh_m", "wind_kt", "t", "td",
                     "cc", "cc_mid", "cc_high"} (cloud cover %)
  ifs_t0           : the same run at t0 {"t", "td", "cc"}
  icon_t0          : ICON-EU at t0 {"t", "t_925", "t_850"}

Set chosen on 15.12.2026 (leave-one-winter-out probe of Ilian's list, reports/2026-12-14-stage2-model-a/
predictors-2026-12-15/ in the portal project files): added T850 - T2m, 3 h cooling, QNH and its 3 h tendency, hour
(sin/cos, instead of the solar elevation); not helping: u/v wind, lagged visibility 3/6/24 h, precipitation in 24 h,
850 hPa - surface shear, ICON wind 925, IFS wind and low cloud; season (sin/cos of the day) overfits on two winters.
16.12.2026 (Ilian): + IFS cloud cover (total, mid/high and low at night, clearing since t0). IFS is the best of IFS / ICON /
ALADIN for clear sky against METAR this winter (AUC 0.80 / 0.78 / 0.79, LBSF at night 0.77 / 0.71 / 0.68).
"""
import math
import datetime as dt

THRESHOLDS_M = [200, 500, 1000, 2000, 3000, 5000, 8000]
VIS_CAP = 10000.0
CIG_CAP = 5000.0          # ft; no ceiling -> cap
IFS_DELAY_H = 7           # an IFS run is in the table 7-13 h after its start (archive 10-13.12.2026)

AIRPORT_GROUP = {"LBWN": "sea", "LBBG": "sea", "LBSF": "LBSF", "LBGO": "LBGO", "LBPD": "LBPD"}

FEATURES = [
    "lv0",          # ln visibility now (METAR)
    "lv0_lead",     # ln visibility now x ln(1 + lead): persistence fading with the lead
    "lv0_short",    # ln visibility now x exp(-lead / 2): the first 1-2 h
    "dd0",          # T - Td now (METAR), capped at 10
    "dd_tr",        # T - Td now minus 2 h ago (negative = moistening)
    "ddtr_short",   # dd_tr x exp(-lead / 3)
    "wind0",        # wind now, kt (capped 20)
    "lcig0",        # ln ceiling now, ft (no ceiling -> 5000)
    "lvis_ifs",     # ln IFS visibility at the valid time
    "rh_ifs",       # IFS RH 2 m at the valid time
    "lblh_ifs",     # ln IFS boundary layer height at the valid time (stability)
    "dd_err",       # T - Td now: METAR minus IFS (model error now)
    "inv925",       # ICON T925 - T2m at t0 (> 0 = inversion)
    "inv850",       # ICON T850 - T2m at t0
    "llead",        # ln(1 + lead h)
    "g_sea", "g_LBSF",   # airport group (LBPD and LBGO = reference)
    "cool3",        # T now minus 3 h ago (METAR; negative = cooling)
    "qnh0",         # QNH now, hPa
    "dqnh3",        # QNH now minus 3 h ago
    "hr_s", "hr_c", # hour of the valid time, sin / cos
    "cc_ifs",       # IFS total cloud cover at the valid time, 0-1
    "cc_ifs_n",     # cc_ifs at night (valid hour outside 07-15 UTC)
    "ccmh_ifs_n",   # max(IFS mid, high cloud) at night, 0-1
    "ccl_ifs_n",    # IFS low cloud at night, 0-1
    "clear_ifs",    # IFS total cloud at t0 minus at the valid time (> 0 = clearing)
    "s_lvis_city",  # LBSF: ln(visibility of Sofia SYNOP 15614 / 10 km), 0 elsewhere (16.12.2026)
]
# The live IFS input of the table has no boundary layer height (14.12.2026): variant for the check on this winter.
FEATURES_NO_BLH = [f for f in FEATURES if f != "lblh_ifs"]


def vis_class(vis_m):
    """Ordinal class: 0 = below 200 m ... 7 = 8000 m and more."""
    return sum(1 for t in THRESHOLDS_M if vis_m >= t)


def solar_elevation(lat, lon, t):
    """Solar elevation, degrees (NOAA approximation, enough for day/night/twilight)."""
    doy = t.timetuple().tm_yday
    hour = t.hour + t.minute / 60.0
    g = 2 * math.pi / 365.0 * (doy - 1 + (hour - 12) / 24.0)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    tst = hour * 60 + eqt + 4 * lon
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    return math.degrees(math.asin(max(-1.0, min(1.0, cz))))


def _ln(x, cap=None, floor=1.0):
    if x is None:
        return None
    x = float(x)
    if cap is not None:
        x = min(x, cap)
    return math.log(max(x, floor))


CITY_SYNOP = {"LBSF"}      # airports with a city SYNOP predictor (16.12.2026)


def city_lvis(icao, vis_m):
    """ln(vis/10 km), capped to [ln(0.01), 0]; 0 for airports without a city SYNOP, None if missing."""
    if icao not in CITY_SYNOP:
        return 0.0
    if vis_m is None:
        return None
    return math.log(min(max(vis_m, 100.0), 10000.0) / 10000.0)


def features(icao, lat, lon, t_valid, lead_h, metar0, metar_2h, ifs_valid, ifs_t0, icon_t0, metar_3h=None,
             city_vis_m=None):
    """Dict of FEATURES (None where an input is missing)."""
    m0, m2, m3 = metar0 or {}, metar_2h or {}, metar_3h or {}
    iv, i0, c0 = ifs_valid or {}, ifs_t0 or {}, icon_t0 or {}
    dd = lambda a: None if a.get("t") is None or a.get("td") is None else min(max(a["t"] - a["td"], 0.0), 10.0)
    dd0, dd2 = dd(m0), dd(m2)
    lv0 = _ln(m0.get("vis"), VIS_CAP)
    ll = math.log1p(lead_h)
    grp = AIRPORT_GROUP.get(icao, "LBPD")
    inv = inv8 = None
    if c0.get("t") is not None:
        inv = None if c0.get("t_925") is None else c0["t_925"] - c0["t"]
        inv8 = None if c0.get("t_850") is None else c0["t_850"] - c0["t"]
    hr = t_valid.hour + t_valid.minute / 60.0
    dd_i0 = dd(i0)
    night = 0.0 if 7 <= t_valid.hour <= 15 else 1.0
    pc = lambda v: None if v is None else v / 100.0
    ccv, ccm, cch, ccl, cc0 = pc(iv.get("cc")), pc(iv.get("cc_mid")), pc(iv.get("cc_high")), pc(iv.get("cc_low")), pc(i0.get("cc"))
    return {
        "lv0": lv0,
        "lv0_lead": None if lv0 is None else lv0 * ll,
        "lv0_short": None if lv0 is None else lv0 * math.exp(-lead_h / 2.0),
        "dd0": dd0,
        "dd_tr": None if dd0 is None or dd2 is None else dd0 - dd2,
        "ddtr_short": None if dd0 is None or dd2 is None else (dd0 - dd2) * math.exp(-lead_h / 3.0),
        "wind0": None if m0.get("wkt") is None else min(m0["wkt"], 20.0),
        "lcig0": _ln(CIG_CAP if m0.get("ceil") is None else m0["ceil"], CIG_CAP, floor=50.0),
        "lvis_ifs": _ln(iv.get("vis_m"), VIS_CAP, floor=50.0),
        "rh_ifs": iv.get("rh"),
        "lblh_ifs": _ln(iv.get("blh_m"), floor=10.0),
        "dd_err": None if dd0 is None or dd_i0 is None else dd0 - dd_i0,
        "inv925": inv,
        "inv850": inv8,
        "llead": ll,
        "g_sea": 1.0 if grp == "sea" else 0.0,
        "g_LBSF": 1.0 if grp == "LBSF" else 0.0,
        "cool3": None if m0.get("t") is None or m3.get("t") is None else m0["t"] - m3["t"],
        "qnh0": m0.get("qnh"),
        "dqnh3": None if m0.get("qnh") is None or m3.get("qnh") is None else m0["qnh"] - m3["qnh"],
        "hr_s": math.sin(2 * math.pi * hr / 24.0),
        "hr_c": math.cos(2 * math.pi * hr / 24.0),
        "s_lvis_city": city_lvis(icao, city_vis_m),
        "cc_ifs": ccv,
        "cc_ifs_n": None if ccv is None else ccv * night,
        "ccmh_ifs_n": None if ccm is None or cch is None else max(ccm, cch) * night,
        "ccl_ifs_n": None if ccl is None else ccl * night,
        "clear_ifs": None if ccv is None or cc0 is None else cc0 - ccv,
    }
