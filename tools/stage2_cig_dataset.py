"""
Training set of the stage 2 ceiling model (docs/plan.md, "Таван в сянка", 15.12.2026)
=====================================================================================
The same rows as tools/stage2_vis_dataset.py (airport x t0 every full hour x lead 0.5 ... 12 h, October-April) and
the same predictors, plus the observed ceiling and IFS low cloud, total cloud and precipitation at the valid time.

Usage:
  git clone --depth 1 -b archive-metar https://github.com/ilianrvd/fogNowcast ../archive-metar
  git clone --depth 1 -b archive-openmeteo https://github.com/ilianrvd/fogNowcast ../archive-openmeteo
  python tools/stage2_cig_dataset.py --metar ../archive-metar --om ../archive-openmeteo --out out/stage2_cig.csv.gz
Research only.
"""
import argparse
import bisect
import csv
import glob
import gzip
import os
import sys
import datetime as dt
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config.settings as S
from src.verify import metar as M
from src.stage2 import cig_features as CF
from src.stage2 import vis_features as VF
import stage2_vis_dataset as D

UTC = dt.timezone.utc
IFS_KEYS = ("vis_m", "rh", "cc_low", "cc", "precip_mm", "blh_m", "wind_kt", "t", "td")


def load_ifs_runs(om, icao):
    runs = defaultdict(dict)
    for p in sorted(glob.glob(os.path.join(om, "runs", "ecmwf_ifs", icao, "*.csv.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                runs[M.parse_t(r["run"])][M.parse_t(r["time"]).timestamp()] = {k: D._f(r.get(k)) for k in IFS_KEYS}
    return runs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metar", required=True)
    ap.add_argument("--om", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="t_from", default="2024-03-15")
    ap.add_argument("--to", dest="t_to", default="2026-05-01")
    args = ap.parse_args()
    t_from = dt.datetime.fromisoformat(args.t_from).replace(tzinfo=UTC)
    t_to = dt.datetime.fromisoformat(args.t_to).replace(tzinfo=UTC)
    icaos = list(S.AIRPORTS)
    obs = M.load(args.metar, icaos=icaos, t_from=t_from - dt.timedelta(days=1), t_to=t_to + dt.timedelta(days=1))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    cols = ["icao", "t0", "lead", "valid", "winter", "vis_obs", "cig_obs", "fog_obs", "cig0"] + CF.FEATURES
    n = 0
    with gzip.open(args.out, "wt", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(cols)
        for icao in icaos:
            ap_ = S.AIRPORTS[icao]
            runs = load_ifs_runs(args.om, icao)
            run_list = sorted(runs)
            icon = D.load_hourly(args.om, "icon_eu", icao, ("t", "t_925", "t_850"))
            t0 = t_from
            while t0 < t_to:
                t0n = t0
                t0 += dt.timedelta(hours=1)
                if t0n.month not in D.SEASON:
                    continue
                m0 = obs.get((icao, t0n))
                if m0 is None or m0.get("vis") is None:
                    continue
                m2 = obs.get((icao, t0n - dt.timedelta(hours=2)))
                m3 = obs.get((icao, t0n - dt.timedelta(hours=3)))
                k = bisect.bisect_right(run_list, t0n - dt.timedelta(hours=VF.IFS_DELAY_H)) - 1
                if k < 0:
                    continue
                run = runs[run_list[k]]
                i0 = run.get(t0n.timestamp())
                c0 = icon.get(t0n.timestamp())
                winter = t0n.year if t0n.month >= 7 else t0n.year - 1
                cig0 = CF.CIG_CAP if m0.get("ceil") is None else min(m0["ceil"], CF.CIG_CAP)
                for lead in D.LEADS:
                    tv = t0n + dt.timedelta(hours=lead)
                    ob = obs.get((icao, tv))
                    if ob is None or ob.get("vis") is None:
                        continue
                    iv = D.interp(run, tv.timestamp())
                    if iv is None:
                        continue
                    x = CF.features(icao, ap_["lat"], ap_["lon"], tv, lead, m0, m2, iv, i0, c0, metar_3h=m3)
                    cig = CF.CIG_CAP if ob.get("ceil") is None else min(ob["ceil"], CF.CIG_CAP)
                    w.writerow([icao, t0n.isoformat(), lead, tv.isoformat(), f"{winter}/{(winter + 1) % 100:02d}",
                                int(ob["vis"]), int(cig), int(bool(ob.get("fog"))), int(cig0)]
                               + ["" if x[f] is None else round(x[f], 4) for f in CF.FEATURES])
                    n += 1
            print(f"{icao}: rows so far {n}", flush=True)
    print("rows", n, "->", args.out)


if __name__ == "__main__":
    main()
