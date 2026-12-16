"""
Training set of model A for visibility / fog (stage 2, docs/plan.md, "Изтеглен график за видимостта и мъглата")
==============================================================================================================
One row = airport x t0 (every full hour with a METAR) x lead (0.5, 1, 2, 3, 4, 6, 9, 12 h), October-April.
Inputs (all from fogNowcast archive branches):
  archive-metar        metar/<ICAO>/<YYYY-MM>.csv.gz       truth and METAR predictors
  archive-openmeteo    runs/ecmwf_ifs/<ICAO>/<YYYY-MM>.csv.gz   IFS single runs (real lead, from 2024-03-14)
                       hf/icon_eu/<ICAO>/<YYYY-MM>.csv.gz       ICON-EU historical forecast (state at t0 only)
The IFS run is the newest one started at least IFS_DELAY_H before t0, as in the live table.
City SYNOP (LBSF: Sofia 15614, --synop, from tools/synop_history.py): the last report at least SYNOP_DELAY_MIN
before t0 (it reaches the live table ~43 min after the hour) and not older than STAGE2_VIS["synop_max_age_h"].

Usage:
  git clone --depth 1 -b archive-metar https://github.com/ilianrvd/fogNowcast ../archive-metar
  git clone --depth 1 -b archive-openmeteo https://github.com/ilianrvd/fogNowcast ../archive-openmeteo
  python tools/stage2_vis_dataset.py --metar ../archive-metar --om ../archive-openmeteo \
      --synop data/synop_15614.csv.gz --out out/stage2_vis.csv.gz
Research only.
"""
import argparse
import bisect
import csv
import glob
import gzip
import math
import os
import sys
import datetime as dt
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config.settings as S
from src.verify import metar as M
from src.stage2 import vis_features as VF

UTC = dt.timezone.utc
LEADS = [0.5, 1, 2, 3, 4, 6, 9, 12]
SEASON = {10, 11, 12, 1, 2, 3, 4}
SYNOP_DELAY_MIN = 45


def load_synop(paths):
    """{station: (sorted times, visibilities)} from synop_history.py CSVs."""
    out = {}
    for p in paths or []:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("vis_m") in ("", None):
                    continue
                out.setdefault(r["st"], []).append((dt.datetime.fromisoformat(r["time"]), float(r["vis_m"])))
    return {st: ([t for t, _ in sorted(v)], [x for _, x in sorted(v)]) for st, v in out.items()}


def city_vis(synop, st, t0):
    if not st or st not in synop:
        return None
    ts, vs = synop[st]
    k = bisect.bisect_right(ts, t0 - dt.timedelta(minutes=SYNOP_DELAY_MIN)) - 1
    if k < 0 or (t0 - ts[k]).total_seconds() > 3600 * S.STAGE2_VIS.get("synop_max_age_h", 4):
        return None
    return vs[k]


def _f(v):
    return None if v in ("", None) else float(v)


def load_ifs_runs(om, icao):
    """{run_datetime: {valid_ts: row}} from runs/ecmwf_ifs."""
    runs = defaultdict(dict)
    for p in sorted(glob.glob(os.path.join(om, "runs", "ecmwf_ifs", icao, "*.csv.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                run = M.parse_t(r["run"])
                runs[run][M.parse_t(r["time"]).timestamp()] = {k: _f(r.get(k)) for k in
                                                                ("vis_m", "rh", "cc_low", "blh_m", "wind_kt", "t", "td", "cc", "cc_mid", "cc_high")}
    return runs


def load_hourly(om, model, icao, keys):
    out = {}
    for p in sorted(glob.glob(os.path.join(om, "hf", model, icao, "*.csv.gz"))):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[M.parse_t(r["time"]).timestamp()] = {k: _f(r.get(k)) for k in keys}
    return out


def interp(series, ts, log_keys=("vis_m", "blh_m")):
    """Linear (log for visibility and BLH) interpolation between full hours; None if a neighbour is missing."""
    h0 = math.floor(ts / 3600) * 3600
    a = series.get(h0)
    if ts == h0:
        return a
    b = series.get(h0 + 3600)
    if a is None or b is None:
        return None
    w = (ts - h0) / 3600
    out = {}
    for k in a:
        x, y = a[k], b[k]
        if x is None or y is None:
            out[k] = None
        elif k in log_keys and x > 0 and y > 0:
            out[k] = math.exp((1 - w) * math.log(x) + w * math.log(y))
        else:
            out[k] = (1 - w) * x + w * y
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metar", required=True)
    ap.add_argument("--om", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="t_from", default="2024-03-15")
    ap.add_argument("--to", dest="t_to", default="2026-05-01")
    ap.add_argument("--icao", nargs="*", default=None)
    ap.add_argument("--synop", nargs="*", default=None, help="city SYNOP history CSV(s) from tools/synop_history.py")
    args = ap.parse_args()
    synop = load_synop(args.synop)
    t_from = dt.datetime.fromisoformat(args.t_from).replace(tzinfo=UTC)
    t_to = dt.datetime.fromisoformat(args.t_to).replace(tzinfo=UTC)
    icaos = args.icao or list(S.AIRPORTS)
    obs = M.load(args.metar, icaos=icaos, t_from=t_from - dt.timedelta(days=1), t_to=t_to + dt.timedelta(days=1))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    cols = ["icao", "t0", "lead", "valid", "winter", "vis_obs", "cls", "fog_obs"] + VF.FEATURES
    n = 0
    with gzip.open(args.out, "wt", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(cols)
        for icao in icaos:
            ap_ = S.AIRPORTS[icao]
            runs = load_ifs_runs(args.om, icao)
            run_list = sorted(runs)
            icon = load_hourly(args.om, "icon_eu", icao, ("t", "t_925", "t_850"))
            t0 = t_from
            while t0 < t_to:
                t0n = t0
                t0 += dt.timedelta(hours=1)
                if t0n.month not in SEASON:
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
                cv = city_vis(synop, S.STAGE2_VIS.get("synop_city", {}).get(icao), t0n)
                winter = t0n.year if t0n.month >= 7 else t0n.year - 1
                for lead in LEADS:
                    tv = t0n + dt.timedelta(hours=lead)
                    ob = obs.get((icao, tv))
                    if ob is None or ob.get("vis") is None:
                        continue
                    iv = interp(run, tv.timestamp())
                    if iv is None:
                        continue
                    x = VF.features(icao, ap_["lat"], ap_["lon"], tv, lead, m0, m2, iv, i0, c0, metar_3h=m3,
                                    city_vis_m=cv)
                    w.writerow([icao, t0n.isoformat(), lead, tv.isoformat(), f"{winter}/{(winter + 1) % 100:02d}",
                                int(ob["vis"]), VF.vis_class(ob["vis"]), int(bool(ob.get("fog")))]
                               + ["" if x[f] is None else round(x[f], 4) for f in VF.FEATURES])
                    n += 1
            print(f"{icao}: rows so far {n}", flush=True)
    print("rows", n, "->", args.out)


if __name__ == "__main__":
    main()
