"""obs/metar_latest.json: live METAR for the other projects (airport-nowcast owns live METAR, decision 06.12.2026).

Same content as nowcasting-public obs/metar_latest.json (format: docs/formats/obs_metar.md), so the readers only
change the address. Built from the METAR that run_fetch.py already took from AWC (no extra request):
METAR/SPECI of the five airports for the last WINDOW_H hours, oldest first. Every field is read from the raw
message, as in nowcasting-public (src/ingest/metar.py build_report).

If the METAR fetch failed, the last good messages are published again from cache/metar_last.json (kept between
runs with actions/cache) with their original "time"; "fetched_at" stays at the last successful fetch.
Without new or cached messages no file is written (a 404 is better than an empty list that looks like "no reports").
Usage: python tools/obs_metar.py [output_dir]   (default output; reads cache/latest_inputs.json)
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
INPUTS = BASE / "cache" / "latest_inputs.json"
CACHE = BASE / "cache" / "metar_last.json"
SCHEMA = "airport-nowcast.obs_metar/1.0"
CADENCE_MIN = 30
WINDOW_H = 3
Z = "%Y-%m-%dT%H:%M:%SZ"

# ---- parser for the published fields (copy of nowcasting-public src/ingest/metar.py build_report) ----
_KT_PER_MS = 1.943844
_WIND = re.compile(r"^(VRB|\d{3}|///)(\d{2,3})(?:G(\d{2,3}))?(KT|MPS|KMH)$")
_VIS = re.compile(r"^(\d{4})(?:[NSEW]{1,2})?$")
_RVR = re.compile(r"^R\d{2}[LCR]?/([PM]?)(\d{4})(?:V[PM]?(\d{4}))?(?:[UDN])?$")
_TEMP = re.compile(r"^(M?\d{2})/(M?\d{2})?$")
_CLOUD = re.compile(r"^(FEW|SCT|BKN|OVC)(\d{3})")
_VV = re.compile(r"^VV(\d{3})$")
_WXTOK = re.compile(r"^(\+|-|VC)?(MI|BC|PR|DR|BL|SH|TS|FZ)?(DZ|RA|SN|SG|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PO|SQ|FC|SS|DS)*$")


def _t(tok):
    return -int(tok[1:]) if tok.startswith("M") else int(tok)


def build_report(icao, time, raw):
    """One message -> record of obs/metar_latest.json. Wind in kt; wind_dir null for VRB and calm;
    vis_m the prevailing visibility (CAVOK and 9999 = 10000); rvr_m the lowest RVR; wx the weather groups of
    the main part as written; cloud_base_ft the lowest BKN/OVC; vv_ft the vertical visibility. Missing -> null."""
    toks = raw.replace("=", "").split()
    out = {"id": icao, "time": time.strftime(Z),
           "t": None, "td": None, "wind_kt": None, "wind_dir": None, "vis_m": None,
           "rvr_m": None, "wx": [], "cloud_base_ft": None, "vv_ft": None, "raw": raw}
    rvrs, ceil, in_main = [], [], True
    for i, tok in enumerate(toks):
        if tok in ("RMK", "TEMPO", "BECMG"):
            in_main = False
        m = _WIND.match(tok) if in_main and out["wind_kt"] is None else None
        if m:
            d, sp, _g, u = m.groups()
            sp = int(sp)
            kt = sp if u == "KT" else sp * _KT_PER_MS if u == "MPS" else sp / 1.852
            out["wind_kt"] = int(round(kt))
            out["wind_dir"] = int(d) if d.isdigit() and not (sp == 0 and int(d) == 0) else None
            continue
        if not in_main or i == 0:
            continue
        if tok == "CAVOK":
            out["vis_m"] = 10000
        elif out["vis_m"] is None and _VIS.match(tok):
            v = int(_VIS.match(tok).group(1))
            out["vis_m"] = 10000 if v == 9999 else v
        elif _RVR.match(tok):
            rvrs.append(int(_RVR.match(tok).group(2)))
        elif _TEMP.match(tok) and out["t"] is None:
            a, b = _TEMP.match(tok).groups()
            out["t"] = _t(a)
            out["td"] = _t(b) if b else None
        elif _CLOUD.match(tok):
            cov, h = _CLOUD.match(tok).groups()
            if cov in ("BKN", "OVC"):
                ceil.append(int(h) * 100)
        elif _VV.match(tok):
            out["vv_ft"] = int(_VV.match(tok).group(1)) * 100
        elif tok not in ("METAR", "SPECI", "AUTO", "COR", "NSC", "NCD", "SKC", "CLR", "NSW") \
                and not tok.startswith("RE") and _WXTOK.match(tok) \
                and (_WXTOK.match(tok).group(2) or _WXTOK.match(tok).group(3)):
            out["wx"].append(tok)
    out["rvr_m"] = min(rvrs) if rvrs else None
    out["cloud_base_ft"] = min(ceil) if ceil else None
    return out


def _utc(s):
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def records_from_inputs(inputs):
    """[(icao, time, raw)] from cache/latest_inputs.json, or None if the METAR fetch failed."""
    if not inputs or not isinstance(inputs.get("metar"), dict) or "metar" in (inputs.get("errors") or {}):
        return None
    out = []
    for icao, msgs in inputs["metar"].items():
        for m in msgs or []:
            if m.get("raw") and m.get("time"):
                out.append((icao, _utc(m["time"]), m["raw"].strip()))
    return out


def build(inputs, cache, now):
    """-> (obs dict, new cache dict) or (None, None) without any messages."""
    recs = records_from_inputs(inputs)
    cached = [(r["icao"], _utc(r["time"]), r["raw"]) for r in (cache or {}).get("records", [])]
    if recs is None:
        fetched_at = _utc(cache["fetched_at"]) if cache and cache.get("fetched_at") else None
    else:
        fetched_at = _utc(inputs.get("created")) if inputs.get("created") else now
    merged = {(i, t, r): (i, t, r) for i, t, r in cached + (recs or [])}
    lo = now - timedelta(hours=WINDOW_H)
    keep = sorted((x for x in merged.values() if x[1] >= lo), key=lambda x: (x[1], x[0]))
    if fetched_at is None or not keep:
        return None, None
    obs = {"schema": SCHEMA, "generated_at": now.strftime(Z), "source": "awc", "run": None,
           "cadence_min": CADENCE_MIN, "fetched_at": fetched_at.strftime(Z),
           "reports": [build_report(i, t, r) for i, t, r in keep]}
    new_cache = {"fetched_at": fetched_at.strftime(Z),
                 "records": [{"icao": i, "time": t.strftime(Z), "raw": r} for i, t, r in keep]}
    return obs, new_cache


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "output")
    now = datetime.now(timezone.utc)
    obs, cache = build(_load(INPUTS), _load(CACHE), now)
    if obs is None:
        print("obs/metar_latest.json: no new and no cached METAR, not written")
        return
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    (out / "obs").mkdir(parents=True, exist_ok=True)
    (out / "obs" / "metar_latest.json").write_text(json.dumps(obs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"obs/metar_latest.json: {len(obs['reports'])} reports, fetched_at {obs['fetched_at']}")


if __name__ == "__main__":
    main()
