"""Shadow run of model A for visibility / fog (decision of Ilian 15.12.2026: shadow as soon as possible).

Computed with every table and stored in table.json under airports.<ICAO>.shadow_vis; the table itself does not use
it. The same predictors as the training set (src/stage2/vis_features.py), from the live inputs:
  METAR      the table's METAR list (t0, t0 - 2 h, t0 - 3 h; METAR["hours"] covers 3 h back)
  IFS        the Open-Meteo IFS input of the table (newest run, 7-13 h old, as in training)
  ICON       ICON-EU (DWD native) at t0: T2m and T at 925 / 850 hPa
"""
import json
import math
import os
import datetime as dt

import numpy as np

from . import thresholds as TH
from . import curve_value as CV
from . import vis_features as VF

UTC = dt.timezone.utc
MAX_LEAD_H = 12.5
_MODEL = None


def load_model(path):
    global _MODEL
    if _MODEL is None or _MODEL.get("_path") != path:
        with open(path, encoding="utf-8") as f:
            _MODEL = json.load(f)
        _MODEL["_path"] = path
    return _MODEL


def _metar_dict(m):
    if not m:
        return None
    vis = 10000 if m.get("cavok") else m.get("vis_m")
    return {"vis": vis, "t": m.get("temp_c"), "td": m.get("dew_c"), "wkt": m.get("wind_kt"),
            "ceil": m.get("ceiling_ft"), "qnh": m.get("qnh_hpa")}


def _metar_near(metars, t, tol_min=15):
    best = None
    for m in metars or []:
        if m.get("time") is None:
            continue
        d = abs((m["time"] - t).total_seconds()) / 60
        if d <= tol_min and (best is None or d < best[0]):
            best = (d, m)
    return best[1] if best else None


def _interp(times, vals, ts, log=False):
    if vals is None:
        return None
    y = np.array([np.nan if v is None else v for v in vals], dtype=float)
    ok = np.isfinite(y) & ((y > 0) if log else True)
    if ok.sum() < 2 or ts < times[ok][0] or ts > times[ok][-1]:
        return None
    if log:
        return float(math.exp(np.interp(ts, times[ok], np.log(y[ok]))))
    return float(np.interp(ts, times[ok], y[ok]))


def _ifs_at(ifs_inp, icao, ts):
    a = (ifs_inp or {}).get("airports", {}).get(icao)
    if not a:
        return None
    times = np.array([dt.datetime.fromisoformat(s).timestamp() for s in ifs_inp["times"]])
    g = lambda k, log=False: _interp(times, a.get(k), ts, log)
    return {"vis_m": g("visibility", True), "rh": g("relative_humidity_2m"),
            "blh_m": g("boundary_layer_height", True), "t": g("temperature_2m"), "td": g("dew_point_2m"),
            "cc": g("cloud_cover"), "cc_mid": g("cloud_cover_mid"), "cc_high": g("cloud_cover_high"),
            "cc_low": g("cloud_cover_low")}


def _icon_at(ic, ts):
    if ic is None:
        return None
    from src.process.series import at
    out = {"t": at(ic, "t2m", ts)}
    for p, key in ((925, "t_925"), (850, "t_850")):
        prof = (ic.get("profile") or {}).get(p)
        out[key] = at({"t": ic["t"], "T": prof[1]}, "T", ts) if prof is not None else float("nan")
    return {k: (None if not np.isfinite(v) else float(v)) for k, v in out.items()}


def _city_vis(synop, icao, t0, settings):
    """Visibility (m) of the city SYNOP for icao: last report at or before t0, not older than the max age."""
    cfg = getattr(settings, "STAGE2_VIS", {})
    st = cfg.get("synop_city", {}).get(icao)
    if not st or not synop:
        return None
    best = None
    for o in synop.get(st) or []:
        try:
            t = dt.datetime.fromisoformat(o["time"])
        except (KeyError, TypeError, ValueError):
            continue
        if o.get("vis_m") is None or t > t0 or (t0 - t).total_seconds() > 3600 * cfg.get("synop_max_age_h", 4):
            continue
        if best is None or t > best[0]:
            best = (t, o["vis_m"])
    return None if best is None else best[1]


def compute(icao, metars, icon_series, ifs_inp, cols, settings, model_path, synop=None):
    """Dict for table.json, or None (stale METAR / no model)."""
    if not metars or metars[0].get("time") is None:
        return None
    model = load_model(model_path)
    m0 = metars[0]
    t0 = m0["time"]
    ap = settings.AIRPORTS[icao]
    md0 = _metar_dict(m0)
    md2 = _metar_dict(_metar_near(metars, t0 - dt.timedelta(hours=2)))
    md3 = _metar_dict(_metar_near(metars, t0 - dt.timedelta(hours=3)))
    i0 = _ifs_at(ifs_inp, icao, t0.timestamp())
    c0 = _icon_at(icon_series, t0.timestamp())
    cv = _city_vis(synop, icao, t0, settings)
    feats, st = model["features"], model["scaling"]
    out_cols, missing = [], set()
    for c in cols:
        tv = dt.datetime.fromisoformat(c["time"])
        lead = (tv - t0).total_seconds() / 3600
        if lead <= 0 or lead > MAX_LEAD_H:
            continue
        x = VF.features(icao, ap["lat"], ap["lon"], tv, lead, md0, md2, _ifs_at(ifs_inp, icao, tv.timestamp()),
                        i0, c0, metar_3h=md3, city_vis_m=cv)
        row, raw = [], {}
        for f in feats:
            v = x.get(f)
            if v is None:
                missing.add(f)
                v = st["median"][f]
            raw[f] = v
            row.append((v - st["mean"][f]) / st["std"][f])
        lv0 = raw.get("lv0", st["median"]["lv0"])
        cum = TH.predict(np.array([row]), [lv0], [lead], model)[0]
        out_cols.append({"time": c["time"], "lead_h": round(lead, 2),
                         **{f"p_lt{t}": round(100 * float(p)) for t, p in zip(model["thresholds_m"], cum)},
                         **CV.vis_value(model["thresholds_m"], [float(p) for p in cum])})
    return {"model": model.get("name"), "model_created": model.get("created"), "t0": t0.isoformat(),
            "missing": sorted(missing), "cols": out_cols}
