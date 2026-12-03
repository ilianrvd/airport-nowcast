"""Probe: does DWD MOSMIX / DMO still give visibility for our 5 airports?

One-off check (no outputs are published). Prints, for each airport:
the nearest MOSMIX stations, the issue time, and the first values of
VV (visibility, m), VV10 (P(vis < 1000 m), %), wwM (P(fog last 1 h), %).
Same for the DWD DMO station feeds, if they exist.

Run in GitHub Actions: opendata.dwd.de is not reachable from the cloud session.
"""
from __future__ import annotations

import io
import math
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

import requests

AIRPORTS = {  # ICAO: (lat, lon)
    "LBSF": (42.6967, 23.4114),
    "LBWN": (43.2322, 27.8250),
    "LBBG": (42.5697, 27.5153),
    "LBPD": (42.0678, 24.8508),
    "LBGO": (43.1514, 25.7128),
}
BASE = "https://opendata.dwd.de/weather/local_forecasts"
CATALOGUE = ("https://www.dwd.de/DE/leistungen/met_verfahren_mosmix/"
             "mosmix_stationskatalog.cfg?view=nasPublication&nn=16102")
PARAMS = ["VV", "VV10", "wwM", "wwM6", "wwMd", "N", "Neff", "TTT", "Td"]
NS = {"dwd": "https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd",
      "kml": "http://www.opengis.net/kml/2.2"}
S = requests.Session()
S.headers["User-Agent"] = "airport-nowcast-probe"


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def catalogue():
    """Return [(id, name, lat, lon)] from the MOSMIX station catalogue."""
    r = S.get(CATALOGUE, timeout=60)
    print(f"catalogue HTTP {r.status_code}, {len(r.content)} bytes")
    out = []
    for line in r.text.splitlines():
        # fixed-width: ID ICAO NAME LAT LON ELEV, lat/lon as deg.min
        m = re.match(r"^(\S+)\s+(\S+)\s+(.+?)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(-?\d+)\s*$", line)
        if not m:
            continue
        def dm(x):
            v = float(x); d = int(v); return d + (v - d) * 100 / 60
        out.append((m.group(1), f"{m.group(2)} {m.group(3).strip()}", dm(m.group(4)), dm(m.group(5))))
    print(f"catalogue stations parsed: {len(out)}")
    return out


def read_kmz(url):
    r = S.get(url, timeout=60)
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    root = ET.fromstring(z.read(z.namelist()[0]))
    issue = root.find(".//dwd:IssueTime", NS)
    vals = {}
    for fc in root.iter(f"{{{NS['dwd']}}}Forecast"):
        name = fc.get(f"{{{NS['dwd']}}}elementName")
        if name in PARAMS:
            v = fc.find("dwd:value", NS)
            vals[name] = (v.text or "").split()[:8] if v is not None else []
    models = [m.get(f"{{{NS['dwd']}}}name") for m in root.iter(f"{{{NS['dwd']}}}Model")]
    return {"issue": issue.text if issue is not None else None, "models": models, "vals": vals}, "ok"


def listing(url):
    r = S.get(url, timeout=60)
    print(f"listing {url} -> HTTP {r.status_code}")
    return re.findall(r'href="([^"?/][^"]*)"', r.text) if r.status_code == 200 else []


def main():
    cat = catalogue()
    picks = {}
    for icao, pos in AIRPORTS.items():
        near = sorted(((km(pos, (la, lo)), sid, nm) for sid, nm, la, lo in cat), key=lambda t: t[0])[:3]
        print(f"\n{icao}: nearest MOSMIX stations: " + "; ".join(f"{sid} {nm} {d:.1f} km" for d, sid, nm in near))
        picks[icao] = [sid for d, sid, nm in near if d < 30]

    for feed in ["mos/MOSMIX_L", "mos/MOSMIX_S"]:
        print(f"\n=== {feed} ===")
        for icao, sids in picks.items():
            for sid in sids[:1]:
                url = f"{BASE}/{feed}/single_stations/{sid}/kml/{feed.split('/')[1]}_LATEST_{sid}.kmz"
                if feed.endswith("_S"):
                    print(f"{icao} {sid}: MOSMIX_S is all-stations only, skipped")
                    continue
                d, st = read_kmz(url)
                print(f"{icao} {sid}: {st}")
                if d:
                    print(f"  issue={d['issue']} models={d['models']}")
                    for p in PARAMS:
                        print(f"  {p}: {d['vals'].get(p, 'MISSING')}")

    print("\n=== DMO ===")
    top = listing(f"{BASE}/dmo/")
    print("dmo entries:", top)
    for sub in top:
        sub = sub.strip("/")
        stations = listing(f"{BASE}/dmo/{sub}/single_stations/")
        print(f"{sub}: {len(stations)} station dirs")
        for icao, sids in picks.items():
            for sid in sids[:1]:
                files = listing(f"{BASE}/dmo/{sub}/single_stations/{sid}/kml/")
                latest = [f for f in files if "LATEST" in f] or files[-1:]
                if not latest:
                    print(f"{icao} {sid}: no DMO files")
                    continue
                d, st = read_kmz(f"{BASE}/dmo/{sub}/single_stations/{sid}/kml/{latest[0]}")
                print(f"{icao} {sid} {latest[0]}: {st}")
                if d:
                    print(f"  issue={d['issue']} models={d['models']}")
                    for p in PARAMS[:5]:
                        print(f"  {p}: {d['vals'].get(p, 'MISSING')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
