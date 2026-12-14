"""
TAF archive for the five airports (branch archive-taf), from OGIMET
====================================================================
OGIMET (www.ogimet.com, display_metars2.php, tipo=FT) keeps the long TAFs of LBSF, LBBG, LBWN,
LBPD and LBGO (LBSF at least since 2006). IEM has no non-US TAFs and AWC keeps only ~30 days.

Layout of the branch (docs/formats/taf_archive.md):
  taf/<ICAO>/<YYYY-MM>.jsonl   one TAF per line, sorted by `received`
  taf/meta.json                generated_at, source, stations, start, last_month_fetched

Rules learned in the probe of 14.12.2026:
  * OGIMET answers with an empty page without its session cookie: open metars.phtml first.
  * A query across two calendar months returns nothing: one query = one station x one month.
  * One person runs OGIMET for free: one session, no parallel requests, PAUSE_S between them.

A month is merged with what is already in the file (never deleted), so a re-run is harmless.
An empty answer for a month that should have TAFs is retried once; if still empty, the month is
left as it is and the run ends with exit code 1 (so the workflow shows it).

Usage:
  python tools/archive_taf.py --out arch                       # daily: this month (+ last month on day 1-2)
  python tools/archive_taf.py --out arch --from 2026-10-28     # backfill from a date to today
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time

import requests

UTC = dt.timezone.utc
STATIONS = ["LBSF", "LBBG", "LBWN", "LBPD", "LBGO"]
START = dt.date(2026, 10, 28)       # first TAF valid for the first archived table (29.10.2026 06:30Z)
BASE = "https://www.ogimet.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) airport-nowcast-taf-archive"
PAUSE_S = 20
SOURCE = "OGIMET (www.ogimet.com), display_metars2.php tipo=FT"

_LINE = re.compile(r"^(\d{12}) (TAF\b.*)$")


def parse_ogimet(text):
    """OGIMET fmt=txt page -> list of (received datetime, one-line TAF text without '=')."""
    out, cur = [], None
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            if cur:
                out.append(cur)
            cur = [dt.datetime.strptime(m.group(1), "%Y%m%d%H%M").replace(tzinfo=UTC), m.group(2).strip()]
        elif cur and line.startswith(" ") and line.strip() and not line.lstrip().startswith("<"):
            cur[1] += " " + line.strip()
        elif cur:
            out.append(cur)
            cur = None
    if cur:
        out.append(cur)
    res = []
    for t, s in out:
        s = re.sub(r"\s+", " ", s).strip()
        res.append((t, s[:-1].strip() if s.endswith("=") else s))
    return res


def _day_time(ref, dd, hh, mm=0):
    """ddhh[mm] of a TAF -> datetime, in the month of ref or the one next to it."""
    y, m = ref.year, ref.month
    if dd < ref.day - 15:
        m += 1
    elif dd > ref.day + 15:
        m -= 1
    if m == 13:
        y, m = y + 1, 1
    elif m == 0:
        y, m = y - 1, 12
    return dt.datetime(y, m, dd, tzinfo=UTC) + dt.timedelta(hours=hh, minutes=mm)


def _iso(t):
    return None if t is None else t.strftime("%Y-%m-%dT%H:%MZ")


def record(received, raw):
    """One TAF -> archive record (header only; the groups stay in `raw`)."""
    tok = raw.split()
    i, kind = 1, "routine"
    while i < len(tok) and tok[i] in ("AMD", "COR", "RTD"):
        kind = tok[i]
        i += 1
    station = tok[i] if i < len(tok) else None
    i += 1
    issued = None
    if i < len(tok) and re.match(r"^\d{6}Z$", tok[i]):
        issued = _day_time(received, int(tok[i][:2]), int(tok[i][2:4]), int(tok[i][4:6]))
        i += 1
    nil = "NIL" in tok[i:i + 2]
    vfrom = vto = None
    if not nil and i < len(tok) and re.match(r"^\d{4}/\d{4}$", tok[i]):
        a, b = tok[i].split("/")
        ref = issued or received
        vfrom = _day_time(ref, int(a[:2]), int(a[2:]))
        vto = _day_time(ref, int(b[:2]), int(b[2:]))
    return {"station": station, "received": _iso(received), "issued": _iso(issued), "kind": kind,
            "nil": nil, "valid_from": _iso(vfrom), "valid_to": _iso(vto), "raw": raw}


def month_range(first, last):
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def month_bounds(y, m, first, last):
    """Days of month (y, m) inside [first, last]."""
    d0 = dt.date(y, m, 1)
    d1 = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    return max(d0, first), min(d1, last)


class Ogimet:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.s.get(f"{BASE}/metars.phtml.en", timeout=60)   # session cookie (without it: empty page)
        self.last = 0.0

    def month(self, station, d0, d1):
        """Raw text page for one station and days d0..d1 of one calendar month."""
        wait = PAUSE_S - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        q = {"lang": "en", "lugar": station, "tipo": "FT", "ord": "DIR", "nil": "SI", "fmt": "txt",
             "ano": d0.year, "mes": f"{d0.month:02d}", "day": f"{d0.day:02d}", "hora": "00",
             "anof": d1.year, "mesf": f"{d1.month:02d}", "dayf": f"{d1.day:02d}", "horaf": "23",
             "minf": "59", "send": "send"}
        r = self.s.get(f"{BASE}/display_metars2.php", params=q, timeout=180,
                       headers={"Referer": f"{BASE}/metars.phtml.en"})
        self.last = time.time()
        r.raise_for_status()
        return r.text


def load_month(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def merge(old, new):
    """Union by (received, raw), sorted by received. Nothing is deleted."""
    seen = {(r["received"], r["raw"]): r for r in old}
    for r in new:
        seen.setdefault((r["received"], r["raw"]), r)
    return sorted(seen.values(), key=lambda r: (r["received"], r["raw"]))


def write_month(path, recs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, path)


def default_first(out, today):
    """No archive yet -> START. Otherwise this month, and last month on day 1-2 (late TAFs)."""
    if not os.path.exists(os.path.join(out, "taf", "meta.json")):
        return START
    first = today.replace(day=1)
    if today.day <= 2:
        first = (first - dt.timedelta(days=1)).replace(day=1)
    return first


def run(out, first, last, client=None, log=print):
    client = client or Ogimet()
    failed = []
    for y, m in month_range(first, last):
        d0, d1 = month_bounds(y, m, first, last)
        for st in STATIONS:
            recs = []
            for attempt in (1, 2):
                text = client.month(st, d0, d1)
                recs = [record(t, s) for t, s in parse_ogimet(text) if s.split()[0] == "TAF"]
                recs = [r for r in recs if r["station"] == st]
                if recs:
                    break
                log(f"{st} {y}-{m:02d}: empty answer (try {attempt})")
                if attempt == 1:
                    time.sleep(60)
            path = os.path.join(out, "taf", st, f"{y}-{m:02d}.jsonl")
            if not recs:
                failed.append(f"{st} {y}-{m:02d}")
                continue
            old = load_month(path)
            merged = merge(old, recs)
            write_month(path, merged)
            log(f"{st} {y}-{m:02d} {d0.day:02d}..{d1.day:02d}: {len(recs)} TAF, {len(merged) - len(old)} new")
    meta_path = os.path.join(out, "taf", "meta.json")
    meta = {"generated_at": dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": SOURCE,
            "stations": STATIONS, "start": START.isoformat(), "last_fetch": [first.isoformat(), last.isoformat()],
            "failed": failed, "status": "research, not for operational use"}
    os.makedirs(os.path.dirname(meta_path), exist_ok=True)
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="checkout of the archive-taf branch")
    ap.add_argument("--from", dest="first", type=dt.date.fromisoformat)
    ap.add_argument("--to", dest="last", type=dt.date.fromisoformat)
    a = ap.parse_args()
    today = dt.datetime.now(UTC).date()
    last = a.last or today
    first = a.first or default_first(a.out, today)
    failed = run(a.out, first, last)
    if failed:
        print("no TAF from OGIMET for: " + ", ".join(failed), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
