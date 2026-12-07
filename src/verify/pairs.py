"""Pairs "table column vs METAR" from the archived tables (archive-YYYY-MM: YYYY/MM/DD/table_HHMM.json.gz).

One case = table x airport x lead. t0 is the airport's t0 in the table; tables with a stale METAR
are skipped (their t0 is not an observation). Persistence = the METAR at t0 (from archive-metar,
the same source as the truth) stays for the whole lead.
"""
import glob
import gzip
import json
import os

from .metar import parse_t, has_precip

# Leads of the plan (0.5/1/2/3/6/12 h) -> column label in the table.
LEADS = {0.5: "+0:30", 1: "+1:00", 2: "+2:00", 3: "+3:00", 6: "+6:00", 12: "+12"}


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def forecast(col):
    """Table column -> forecast dict on the same scale as the observation."""
    wdir = col.get("wind_dir")
    p = lambda k: None if col.get(k) is None else float(col[k]) / 100.0
    return {
        "p_lt1000": p("p_lt1000"),
        "p_lt2000": p("p_lt2000"),
        "p_cig200": p("p_cig200"),
        "p_cig1500": p("p_cig1500"),
        "vis": _num(col.get("vis_m")),
        "ceil": _num(col.get("ceiling_ft")),      # None = no ceiling (text "висока" or none)
        "t": _num(col.get("t")),
        "td": _num(col.get("td")),
        "wkt": _num(col.get("wind_kt")),
        "wdir": None if wdir in (None, "VRB") else _num(wdir),
        "vrb_calm": wdir == "VRB" or _num(col.get("wind_kt")) == 0,
        "gust": _num(col.get("gust_kt")),
        "precip": has_precip(col.get("wx") or ""),
    }


def table_paths(dirs):
    out = []
    for d in dirs:
        out += glob.glob(os.path.join(d, "**", "table_*.json.gz"), recursive=True)
    # the same table can be in two monthly branches (archive-2026-11 also holds 29-31.10)
    seen, uniq = set(), []
    for p in sorted(out):
        key = os.path.relpath(p, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(p)))))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def collect(paths, obs, t_from=None, t_to=None, icaos=None):
    """List of cases: dict(icao, t0, day, lead, valid, code_version, fc, ob, pers)."""
    rows, n_tables, n_stale = [], 0, 0
    label_to_lead = {v: k for k, v in LEADS.items()}
    for path in paths:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        n_tables += 1
        cv = d.get("code_version") or "unknown"
        for icao, a in (d.get("airports") or {}).items():
            if icaos and icao not in icaos:
                continue
            if a.get("stale_metar"):
                n_stale += 1
                continue
            t0 = parse_t(a["t0"])
            if (t_from and t0 < t_from) or (t_to and t0 >= t_to):
                continue
            pers = obs.get((icao, t0))
            if pers is None:
                continue
            for col in a.get("cols", []):
                lead = label_to_lead.get(col.get("lead"))
                if lead is None:
                    continue
                valid = parse_t(col["time"])
                ob = obs.get((icao, valid))
                if ob is None:
                    continue
                rows.append({"icao": icao, "t0": t0, "day": t0.date().isoformat(), "lead": lead,
                             "valid": valid, "code_version": cv, "fc": forecast(col), "ob": ob,
                             "pers": pers})
    return rows, {"tables": n_tables, "stale_metar_skipped": n_stale}
