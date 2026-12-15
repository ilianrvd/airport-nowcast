"""Shadow run of the stage 2 ceiling model (decision of Ilian 15.12.2026), next to model A for visibility.

Computed with every table and stored in table.json under airports.<ICAO>.shadow_cig; the table itself does not use
it. Same live inputs as shadow_vis.py (METAR, IFS of the table, ICON-EU at t0), plus IFS cloud_cover_low,
cloud_cover and precipitation, which the table already downloads.
"""
import datetime as dt
import json

import numpy as np

from . import cig_features as CF
from . import curve_value as CV
from . import shadow_vis as SVIS
from . import thresholds as TH

MAX_LEAD_H = SVIS.MAX_LEAD_H
_CACHE = {}


def load_model(path):
    if path not in _CACHE:
        with open(path, encoding="utf-8") as f:
            _CACHE[path] = json.load(f)
    return _CACHE[path]


def _ifs_at(ifs_inp, icao, ts):
    base = SVIS._ifs_at(ifs_inp, icao, ts)
    if base is None:
        return None
    a = ifs_inp["airports"][icao]
    times = np.array([dt.datetime.fromisoformat(s).timestamp() for s in ifs_inp["times"]])
    g = lambda k: SVIS._interp(times, a.get(k), ts)
    base.update({"cc_low": g("cloud_cover_low"), "cc": g("cloud_cover"), "precip_mm": g("precipitation")})
    return base


def compute(icao, metars, icon_series, ifs_inp, cols, settings, model_path):
    """Dict for table.json, or None (no METAR)."""
    if not metars or metars[0].get("time") is None:
        return None
    model = load_model(model_path)
    m0 = metars[0]
    t0 = m0["time"]
    ap = settings.AIRPORTS[icao]
    md0 = SVIS._metar_dict(m0)
    md2 = SVIS._metar_dict(SVIS._metar_near(metars, t0 - dt.timedelta(hours=2)))
    md3 = SVIS._metar_dict(SVIS._metar_near(metars, t0 - dt.timedelta(hours=3)))
    i0 = SVIS._ifs_at(ifs_inp, icao, t0.timestamp())
    c0 = SVIS._icon_at(icon_series, t0.timestamp())
    feats, st = model["features"], model["scaling"]
    pred_model = {"thresholds_m": model["thresholds_ft"], "per_threshold": model["per_threshold"]}
    lc0 = CF.lc0(md0["ceil"])
    out_cols, missing = [], set()
    for c in cols:
        tv = dt.datetime.fromisoformat(c["time"])
        lead = (tv - t0).total_seconds() / 3600
        if lead <= 0 or lead > MAX_LEAD_H:
            continue
        x = CF.features(icao, ap["lat"], ap["lon"], tv, lead, md0, md2, _ifs_at(ifs_inp, icao, tv.timestamp()),
                        i0, c0, metar_3h=md3)
        row = []
        for f in feats:
            v = x.get(f)
            if v is None:
                missing.add(f)
                v = st["median"][f]
            row.append((v - st["mean"][f]) / st["std"][f])
        cum = TH.predict(np.array([row]), [lc0], [lead], pred_model)[0]
        out_cols.append({"time": c["time"], "lead_h": round(lead, 2),
                         **{f"p_lt{t}ft": round(100 * float(p)) for t, p in zip(model["thresholds_ft"], cum)},
                         **CV.cig_value(model["thresholds_ft"], [float(p) for p in cum])})
    return {"model": model.get("name"), "model_created": model.get("created"), "t0": t0.isoformat(),
            "missing": sorted(missing), "cols": out_cols}
