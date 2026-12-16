"""
History of SYNOP reports from OGIMET for training (stage 2, model A: city visibility for LBSF)
==============================================================================================
OGIMET display_synops2.php needs a session cookie (GET synops.phtml.en first) and allows only slow use:
one half-month per request, ~75 s pause, a 10 min wait on "quota". Newest first; resumable via --raw.
Output CSV (gzip): time, st, vis_m, temp_c, dew_c, wind_kt, raw — decoded with src.fetch.synop.decode.

Usage:
  python tools/synop_history.py --st 15614 --months 2024-03..2026-04 --raw /tmp/synop_raw --out data/synop_15614.csv.gz
Research only.
"""
import argparse
import calendar
import csv
import glob
import gzip
import os
import re
import sys
import time
import datetime as dt

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from src.fetch.synop import decode

B = "https://www.ogimet.com"
SEASON = {10, 11, 12, 1, 2, 3, 4}


def months(spec):
    a, b = spec.split("..")
    y, m = map(int, a.split("-"))
    y1, m1 = map(int, b.split("-"))
    out = []
    while (y, m) <= (y1, m1):
        if m in SEASON:
            out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return sorted(out, reverse=True)


def fetch(st, spec, raw_dir, pause=75):
    s = requests.Session()
    s.headers["User-Agent"] = "airport-nowcast research"
    s.get(f"{B}/synops.phtml.en", timeout=60)
    os.makedirs(raw_dir, exist_ok=True)
    for y, m in months(spec):
        last = calendar.monthrange(y, m)[1]
        for d0, d1 in ((1, 15), (16, last)):
            fn = os.path.join(raw_dir, f"{st}_{y}{m:02d}_{d0:02d}.txt")
            if os.path.exists(fn + ".none") or (os.path.exists(fn) and os.path.getsize(fn) > 0):
                continue
            q = {"lang": "en", "lugar": st, "tipo": "ALL", "ord": "REV", "nil": "SI", "fmt": "txt",
                 "ano": str(y), "mes": f"{m:02d}", "day": f"{d0:02d}", "hora": "00",
                 "anof": str(y), "mesf": f"{m:02d}", "dayf": f"{d1:02d}", "horaf": "23", "minf": "59", "send": "send"}
            t = ""
            for _ in range(6):
                try:
                    r = s.get(f"{B}/display_synops2.php", params=q, timeout=240,
                              headers={"Referer": f"{B}/synops.phtml.en"})
                    t = re.sub(r"<[^>]+>", "", r.text)
                    if "quota" in t:
                        time.sleep(600)
                        continue
                    break
                except requests.RequestException:
                    time.sleep(60)
            lines = [ln for ln in t.splitlines() if "AAXX" in ln]
            with open(fn, "w") as f:
                f.write("\n".join(lines))
            if not lines and "No hay" in t:
                open(fn + ".none", "w").close()
            print(st, y, m, d0, len(lines), flush=True)
            time.sleep(pause)


def parse(raw_dir, st, out):
    """Lines 'YYYYMMDDHHMM <wigos> <st> AAXX ...' -> CSV."""
    rows = {}
    for fn in sorted(glob.glob(os.path.join(raw_dir, f"{st}_*.txt"))):
        for line in open(fn, errors="ignore"):
            p = line.split(None, 3)
            if len(p) < 4 or p[2] != st or not p[3].startswith("AAXX"):
                continue
            t = dt.datetime.strptime(p[0], "%Y%m%d%H%M").replace(tzinfo=dt.timezone.utc)
            raw = p[3].strip()
            rows[t] = {"time": t.isoformat(), "st": st, "raw": raw, **decode(raw)}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    keys = ["time", "st", "vis_m", "temp_c", "dew_c", "wind_kt", "raw"]
    with gzip.open(out, "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for t in sorted(rows):
            w.writerow(rows[t])
    print(len(rows), "->", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--st", required=True)
    ap.add_argument("--months", default="2024-03..2026-04")
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--parse-only", action="store_true")
    a = ap.parse_args()
    if not a.parse_only:
        fetch(a.st, a.months, a.raw)
    parse(a.raw, a.st, a.out)


if __name__ == "__main__":
    main()
