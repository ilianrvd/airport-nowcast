"""DWD MOSMIX_L -> visibility for the airports (replaces ICON-EU VIS, gone from DWD after 30.11.2026).

Decision 03.12.2026 (Ilian): visibility from MOSMIX where DWD has a station at the airport,
otherwise IFS (LBGO has no MOSMIX station within 138 km). Probe: PR #51.

MOSMIX_L = DWD's statistical forecast (MOS on ICON + ECMWF/IFS) for single stations,
issued 4 times a day (03, 09, 15, 21 UTC), hourly to +240 h. Kept per airport, up to `hours` ahead:
  vis_m       VV    visibility, m
  p_lt1000    VV10  probability of visibility < 1000 m, %
  p_fog_1h    wwM   probability of fog within the last hour, %
  t2m, td2m   TTT, Td (degC)
Each station file is ~kB. The same data is published as output/mosmix.json (write_public) for other
projects: MultiConvect reads LBSF visibility from it (decision 03.12.2026, one source - one owner).
Format: docs/formats/mosmix_json.md.
"""
import datetime as dt
import io
import json
import logging
import os
import xml.etree.ElementTree as ET
import zipfile

import requests

logger = logging.getLogger("fetch.mosmix")

NS = {"dwd": "https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd"}
FIELDS = {"VV": "vis_m", "VV10": "p_lt1000", "wwM": "p_fog_1h", "TTT": "t2m", "Td": "td2m"}


def _num(s, key):
    if s in ("-", "", None):
        return None
    v = float(s)
    if key in ("t2m", "td2m"):
        return round(v - 273.15, 2)
    return round(v)


def parse_kmz(content, now, hours, back_h=12):
    """KMZ bytes -> {"issue", "models", "times", <field>: [...]} from now-back_h to now+hours.
    The past hours (from the issue on) are kept for the LBSF table, whose window can start before the fetch."""
    z = zipfile.ZipFile(io.BytesIO(content))
    root = ET.fromstring(z.read(z.namelist()[0]))
    issue = root.findtext(".//dwd:IssueTime", namespaces=NS)
    models = [m.get(f"{{{NS['dwd']}}}name") for m in root.iter(f"{{{NS['dwd']}}}Model")]
    steps = [s.text for s in root.iter(f"{{{NS['dwd']}}}TimeStep")]
    raw = {}
    for fc in root.iter(f"{{{NS['dwd']}}}Forecast"):
        key = FIELDS.get(fc.get(f"{{{NS['dwd']}}}elementName"))
        if key:
            raw[key] = (fc.findtext("dwd:value", namespaces=NS) or "").split()
    lo, hi = now - dt.timedelta(hours=back_h), now + dt.timedelta(hours=hours)
    keep = [k for k, s in enumerate(steps)
            if lo <= dt.datetime.fromisoformat(s.replace("Z", "+00:00")) <= hi]
    out = {"issue": issue.replace(".000Z", "Z") if issue else None, "models": models,
           "times": [steps[k].replace(".000Z", "Z") for k in keep]}
    for key in FIELDS.values():
        vals = raw.get(key, [])
        out[key] = [_num(vals[k], key) if k < len(vals) else None for k in keep]
    return out


def fetch_mosmix(cfg, now, cache_dir):
    """{"source", "generated_at", "run", "airports": {icao: {...}}}; airports without a station are absent."""
    cdir = os.path.join(cache_dir, "mosmix")
    os.makedirs(cdir, exist_ok=True)
    out = {"source": "DWD MOSMIX_L (opendata.dwd.de)", "generated_at": now.isoformat(),
           "run": None, "airports": {}, "errors": {}}
    for icao, st in cfg["stations"].items():
        url = cfg["url"].format(id=st["id"])
        try:
            r = requests.get(url, timeout=cfg["timeout"], headers={"User-Agent": "airport-nowcast/0.1"})
            r.raise_for_status()
            d = parse_kmz(r.content, now, cfg["hours"])
        except Exception as e:                  # one station failing does not stop the others
            logger.error(f"MOSMIX {icao} {st['id']}: {e}")
            out["errors"][icao] = str(e)
            path = os.path.join(cdir, f"{icao}.json")
            if os.path.exists(path):            # last good issue, if it still covers now
                with open(path, encoding="utf-8") as f:
                    d = json.load(f)
                d["from_cache"] = True
            else:
                continue
        else:
            with open(os.path.join(cdir, f"{icao}.json"), "w", encoding="utf-8") as f:
                json.dump(d, f)
        issue = d.get("issue")
        age_h = None
        if issue:
            age_h = (now - dt.datetime.fromisoformat(issue.replace("Z", "+00:00"))).total_seconds() / 3600
        d["station"], d["dist_km"] = st["id"], st["dist_km"]
        d["stale"] = bool(age_h is None or age_h > cfg["max_age_h"])
        out["airports"][icao] = d
        out["run"] = max(filter(None, [out["run"], issue]), default=None)
    if not out["errors"]:
        out.pop("errors")
    return out


def write_public(data, path):
    """output/mosmix.json: the fetched MOSMIX without per-run errors; generated_at, source, run on top."""
    doc = {"schema": "airport-nowcast.mosmix/1.0", "generated_at": data["generated_at"],
           "source": data["source"], "run": data["run"],
           "airports": {k: {f: v.get(f) for f in ("station", "dist_km", "issue", "models", "stale", "times",
                                                   *FIELDS.values())}
                        for k, v in data["airports"].items()}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    return doc
