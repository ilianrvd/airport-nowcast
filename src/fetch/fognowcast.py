"""fogNowcast -> fog/fog_points.json (corrected model + last observation per point), archive only.

Decision 29.11.2026 (Ilian): the fogNowcast output is a predictor for the table's statistical model,
so airport-nowcast archives it as an input on every run, exactly as fetched at that moment.
The table does not use it yet. Only the five airports are kept (the 21 NTU stations are archived
by fogNowcast's own inputs); the header (schema, generated_at, source, run, t0, inputs, ...) is kept as is.
Format: fogNowcast docs/fog_points.md.
"""
import datetime as dt
import logging
import time

import requests

logger = logging.getLogger("fetch.fognowcast")


def fetch_fog_points(cfg, airports, now):
    r = requests.get(cfg["url"], params={"t": int(time.time())}, timeout=cfg["timeout"],
                     headers={"User-Agent": "airport-nowcast/0.1", "Cache-Control": "no-cache"})
    r.raise_for_status()
    data = r.json()
    out = {k: v for k, v in data.items() if k != "points"}
    out["points"] = [p for p in data.get("points", []) if p.get("id") in airports]
    gen = data.get("generated_at")
    age = None
    if gen:
        age = (now - dt.datetime.fromisoformat(gen.replace("Z", "+00:00"))).total_seconds() / 60
    out["fetched_at"] = now.isoformat()
    out["age_min"] = round(age) if age is not None else None
    out["stale"] = bool(age is None or age > cfg["max_age_min"])
    missing = sorted(set(airports) - {p["id"] for p in out["points"]})
    if missing:
        logger.warning(f"fog_points.json: no airports {', '.join(missing)}")
    if out["stale"]:
        logger.info(f"fog_points.json: generated_at {gen} is {age and round(age)} min old")
    return out
