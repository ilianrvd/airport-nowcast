"""manifest.json for the portal (docs/manifest.md in ilianrvd/ilianrvd.github.io).

Written at the end of every run into the same deploy, after table.json. If table.json is missing or
unreadable, no manifest is written: the portal then shows the previous one, whose generated_at tells how
old it is.
Usage: python tools/manifest_json.py [output_dir]   (default output)
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "https://github.com/ilianrvd/airport-nowcast"
DOC = REPO + "/blob/main/docs/formats/{}"
CADENCE_MIN = 30
Z = "%Y-%m-%dT%H:%M:%SZ"


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def iso_z(ts):
    """Any ISO 8601 time (e.g. datetime.isoformat() with +00:00 and microseconds) -> YYYY-MM-DDTHH:MM:SSZ."""
    if not ts:
        return None
    t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime(Z)


def build_manifest(out_dir, now=None):
    out = Path(out_dir)
    now = now or datetime.now(timezone.utc)
    table = _load(out / "table.json")
    if not table or not table.get("created"):
        return None
    meta = table.get("meta") or {}
    run = {k: iso_z(v) for k, v in (("icon_eu", meta.get("icon_run")), ("aladin", meta.get("aladin_run"))) if v}
    created = iso_z(table["created"])
    m = {"schema": "portal.manifest/1.0", "generated_at": now.strftime(Z), "source": "airport-nowcast",
         "id": "airport-nowcast",
         "name": {"bg": "Летищен nowcasting", "en": "Airport nowcasting"},
         "description": {"bg": "Таблица 0–12 ч за петте летища", "en": "0–12 h table for five airports"},
         "url": "https://ilianrvd.github.io/airport-nowcast/", "repo": REPO,
         "status": "experimental", "cadence_min": CADENCE_MIN}
    if run:
        m["run"] = run
    m["embed"] = {"url": "index.html", "min_height_px": 900, "gated": False}
    m["products"] = [{"id": "table", "path": "table.json", "format": "json",
                      "doc": DOC.format("table_json.md"), "cadence_min": CADENCE_MIN,
                      "generated_at": created, "data_time": created}]
    obs = _load(out / "obs" / "metar_latest.json")
    if obs and obs.get("generated_at"):
        m["products"].append({"id": "obs_metar", "path": "obs/metar_latest.json", "format": "json",
                              "doc": DOC.format("obs_metar.md"), "cadence_min": CADENCE_MIN,
                              "generated_at": obs["generated_at"], "data_time": obs.get("fetched_at")})
    m["consumes"] = [
        {"project": "nowcasting-public", "path": "embed/data/airports.json", "max_age_min": 30},
        {"project": "nowcasting-public", "path": "obs/metar_latest.json", "note": "fallback for AWC METAR"},
        {"project": "fog-model-bulgaria", "path": "data/fog.json", "max_age_min": 14 * 60},
        {"project": "fognowcast", "path": "fog/fog_points.json", "max_age_min": 45},
        {"project": "multiconvect", "path": "airports.json", "max_age_min": 12 * 60},
    ]
    return m


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "output")
    m = build_manifest(out)
    if m is None:
        print("manifest.json: table.json missing or without 'created', not written")
        return
    (out / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"manifest.json: table generated_at {m['products'][0]['generated_at']}, run {m.get('run')}")


if __name__ == "__main__":
    main()
