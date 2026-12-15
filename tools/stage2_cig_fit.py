"""
Stage 2 ceiling model: fit and leave-one-winter-out check (docs/plan.md, "Таван в сянка", 15.12.2026)
====================================================================================================
One logistic model per threshold (200, 500, 1000, 1500, 3000 ft; src/stage2/thresholds.py) with persistence terms
relative to the ceiling now, on all airports; checked on the winter left out against persistence (METAR at t0).
Scores for P(< 200 ft) and P(< 1500 ft): Brier, BSS vs persistence (95 % bootstrap over days), reliability, CSI.

Usage:
  python tools/stage2_cig_fit.py --data out/stage2_cig.csv.gz --out out/stage2_cig
Writes <out>/model_a_cig.json (fitted on all winters), <out>/report.json, <out>/report.md.
Research only.
"""
import argparse
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src.stage2 import cig_features as CF
from src.stage2 import thresholds as TH
import stage2_vis_fit as F

THR_EVAL = {"<200 ft": CF.THRESHOLDS_FT.index(200), "<1500 ft": CF.THRESHOLDS_FT.index(1500)}


def lc0(d):
    return np.log(d["cig0"].astype(float).clip(CF.CIG_FLOOR, CF.CIG_CAP).values)


def fit(d, feats, l2):
    X, st = F.prep(d, feats)
    pt = TH.fit(X, lc0(d), d["lead"].values, d["cig_obs"].values, CF.THRESHOLDS_FT, l2=l2)
    return pt, st


def predict(d, feats, pt, st):
    X, _ = F.prep(d, feats, st)
    return TH.predict(X, lc0(d), d["lead"].values, {"thresholds_m": CF.THRESHOLDS_FT, "per_threshold": pt})


def evaluate(d, C, label):
    res = {}
    days = d["t0"].str[:10].values
    for tname, k in THR_EVAL.items():
        thr = CF.THRESHOLDS_FT[k]
        o = (d["cig_obs"].values < thr).astype(float)
        pers = (d["cig0"].values < thr).astype(float)
        for lg, leads in F.LEAD_GROUPS.items():
            m = d["lead"].isin(leads).values
            for ap in ["5 летища", "LBSF"]:
                mm = m & ((d["icao"].values == "LBSF") if ap == "LBSF" else True)
                res[f"{label} | {tname} | {ap} | {lg}"] = F.scores(days[mm], C[mm, k], o[mm], pers[mm])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--l2", type=float, default=1e-5)
    args = ap.parse_args()
    feats = CF.FEATURES
    d = pd.read_csv(args.data)
    os.makedirs(args.out, exist_ok=True)
    report = {"features": feats, "rows": int(len(d)), "winters": d.groupby("winter").size().to_dict(), "checks": {}}
    for test in ("2024/25", "2025/26"):
        tr, te = d[d["winter"] != test], d[d["winter"] == test].reset_index(drop=True)
        pt, st = fit(tr, feats, args.l2)
        report["checks"].update(evaluate(te, predict(te, feats, pt, st), f"проверка {test}"))
        print("fitted without", test, "converged", all(m["converged"] for m in pt), flush=True)
    pt, st = fit(d, feats, args.l2)
    model = {"name": "model_a_cig", "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "thresholds_ft": CF.THRESHOLDS_FT, "features": feats, "scaling": st,
             "kind": "per_threshold", "extra_features": TH.EXTRA, "persistence": "ln ceiling now, ft (cap 5000)",
             "per_threshold": pt,
             "train": {"winters": sorted(d["winter"].unique().tolist()), "rows": int(len(d))},
             "source": "fogNowcast archive-metar (IEM) and archive-openmeteo (Open-Meteo, CC BY 4.0)",
             "status": "research, not for operational use"}
    json.dump(model, open(os.path.join(args.out, "model_a_cig.json"), "w"), ensure_ascii=False, indent=1)
    report["coefficients_200ft"] = dict(zip(feats + TH.EXTRA, [round(float(b), 3) for b in pt[0]["beta"]]))
    json.dump(report, open(os.path.join(args.out, "report.json"), "w"), ensure_ascii=False, indent=1)
    f2 = lambda x: "—" if x is None else f"{x:.2f}"
    lines = ["# Модел за тавана: проверка с изпускане на зима", "",
             "| проверка | праг | летища | срок | случаи | събития | BSS спрямо постоянството (95 %) | CSI 30 % | CSI 60 % | CSI постоянство |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for k, s in report["checks"].items():
        lab, thr, apn, lg = k.split(" | ")
        b = s["bss_pers"]
        lines.append(f"| {lab} | {thr} | {apn} | {lg} | {s['n']} | {s['events']} | {f2(b[0])} ({f2(b[1])}…{f2(b[2])}) | "
                     f"{f2(s['30']['CSI'])} | {f2(s['60']['CSI'])} | {f2(s['pers_CSI'])} |")
    open(os.path.join(args.out, "report.md"), "w").write("\n".join(lines) + "\n")
    print("done")


if __name__ == "__main__":
    main()
