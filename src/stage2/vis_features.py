"""Predictors of model A for visibility / fog (docs/plan.md, "Изтеглен график за видимостта и мъглата").

The same functions serve the training set (archives) and, later, the shadow run (live inputs), so that the
model sees the same numbers in both. Inputs are plain dicts; None = missing.

  metar0, metar_2h : METAR at t0 and 2 h before {"vis", "t", "td", "wkt", "ceil"}
  ifs_valid        : IFS run (available at t0) at the valid time {"vis_m", "rh", "cc_low", "blh_m", "wind_kt", "t", "td"}
  ifs_t0           : the same run at t0 {"t", "td"}
  icon_t0          : ICON-EU at t0 {"t", "t_925", "wind_kt_925"}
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
    "dd0",          # T - Td now (METAR), capped at 10
    "dd_tr",        # T - Td now minus 2 h ago (negative = moistening)
    "wind0",        # wind now, kt (capped 20)
    "lcig0",        # ln ceiling now, ft (no ceiling -> 5000)
    "lvis_ifs",     # ln IFS visibility at the valid time
    "rh_ifs",       # IFS RH 2 m at the valid time
    "ccl_ifs",      # IFS low cloud % at the valid time
    "lblh_ifs",     # ln IFS boundary layer height at the valid time (stability)
    "wind_ifs",     # IFS wind 10 m at the valid time
    "dd_err",       # T - Td now: METAR minus IFS (model error now)
    "inv925",       # ICON T925 - T2m at t0 (> 0 = inversion)
    "w925",         # ICON wind 925 hPa at t0, kt
    "llead",        # ln(1 + lead h)
    "sun",          # solar elevation at the valid time, deg (clipped -10..40)
    "g_sea", "g_LBSF", "g_LBGO",   # airport group (LBPD = reference)
]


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


def features(icao, lat, lon, t_valid, lead_h, metar0, metar_2h, ifs_valid, ifs_t0, icon_t0):
    """Dict of FEATURES (None where an input is missing)."""
    m0, m2 = metar0 or {}, metar_2h or {}
    iv, i0, c0 = ifs_valid or {}, ifs_t0 or {}, icon_t0 or {}
    dd = lambda a: None if a.get("t") is None or a.get("td") is None else min(max(a["t"] - a["td"], 0.0), 10.0)
    dd0, dd2 = dd(m0), dd(m2)
    lv0 = _ln(m0.get("vis"), VIS_CAP)
    ll = math.log1p(lead_h)
    grp = AIRPORT_GROUP.get(icao, "LBPD")
    inv = None
    if c0.get("t_925") is not None and c0.get("t") is not None:
        inv = c0["t_925"] - c0["t"]
    dd_i0 = dd(i0)
    return {
        "lv0": lv0,
        "lv0_lead": None if lv0 is None else lv0 * ll,
        "dd0": dd0,
        "dd_tr": None if dd0 is None or dd2 is None else dd0 - dd2,
        "wind0": None if m0.get("wkt") is None else min(m0["wkt"], 20.0),
        "lcig0": _ln(CIG_CAP if m0.get("ceil") is None else m0["ceil"], CIG_CAP, floor=50.0),
        "lvis_ifs": _ln(iv.get("vis_m"), VIS_CAP, floor=50.0),
        "rh_ifs": iv.get("rh"),
        "ccl_ifs": iv.get("cc_low"),
        "lblh_ifs": _ln(iv.get("blh_m"), floor=10.0),
        "wind_ifs": None if iv.get("wind_kt") is None else min(iv["wind_kt"], 30.0),
        "dd_err": None if dd0 is None or dd_i0 is None else dd0 - dd_i0,
        "inv925": inv,
        "w925": c0.get("wind_kt_925"),
        "llead": ll,
        "sun": max(-10.0, min(40.0, solar_elevation(lat, lon, t_valid))),
        "g_sea": 1.0 if grp == "sea" else 0.0,
        "g_LBSF": 1.0 if grp == "LBSF" else 0.0,
        "g_LBGO": 1.0 if grp == "LBGO" else 0.0,
    }
