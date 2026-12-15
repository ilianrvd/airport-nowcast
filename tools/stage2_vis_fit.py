"""
Model A for visibility / fog: fit and leave-one-winter-out check (stage 2, docs/plan.md)
========================================================================================
Reads the training set of tools/stage2_vis_dataset.py, fits one logistic model per threshold
(200 ... 8000 m, src/stage2/thresholds.py) on all airports and checks it on the winter left out, against persistence (METAR at t0).
Scores for P(< 1000 m) and P(< 2000 m) by lead: Brier, BSS vs persistence (95 % bootstrap over days),
reliability, POD / FAR / CSI at 30 % and 60 %.

Usage:
  python tools/stage2_vis_fit.py --data out/stage2_vis.csv.gz --out out/stage2_vis
Writes <out>/model_a_vis.json (coefficients, fitted on all winters), <out>/report.json, <out>/report.md.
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
from src.stage2 import thresholds as TH
from src.stage2 import vis_features as VF

LEAD_GROUPS = {"0.5–2 ч": (0.5, 1, 2), "3–6 ч": (3, 4, 6), "9–12 ч": (9, 12), "всички": (0.5, 1, 2, 3, 4, 6, 9, 12)}
THR_EVAL = {"<1000": VF.THRESHOLDS_M.index(1000), "<2000": VF.THRESHOLDS_M.index(2000)}
BINS = [(0, .1), (.1, .3), (.3, .6), (.6, 1.01)]


def prep(d, feats, stats=None):
    X = d[feats].astype(float)
    if stats is None:
        med = X.median()
        Xf = X.fillna(med)
        stats = {"median": med.to_dict(), "mean": Xf.mean().to_dict(), "std": Xf.std().replace(0, 1).to_dict()}
    Xf = X.fillna(pd.Series(stats["median"]))
    Z = (Xf - pd.Series(stats["mean"])) / pd.Series(stats["std"])
    return Z.values, stats


def lv0_filled(d, stats):
    return d["lv0"].astype(float).fillna(stats["median"]["lv0"]).values


def boot_bss(days, p, o, pers, n=1000, seed=1):
    df = pd.DataFrame({"d": days, "e": (p - o) ** 2, "r": (pers - o) ** 2})
    g = df.groupby("d").agg(e=("e", "sum"), r=("r", "sum"))
    e, r = g["e"].values, g["r"].values
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(n):
        k = rng.integers(0, len(e), len(e))
        bs.append(1 - e[k].sum() / r[k].sum() if r[k].sum() > 0 else np.nan)
    point = 1 - e.sum() / r.sum() if r.sum() > 0 else None
    return point, float(np.nanpercentile(bs, 2.5)), float(np.nanpercentile(bs, 97.5))


def scores(days, p, o, pers):
    out = {"n": int(len(o)), "events": int(o.sum()), "brier": float(np.mean((p - o) ** 2)),
           "brier_pers": float(np.mean((pers - o) ** 2))}
    out["bss_pers"] = boot_bss(days, p, o, pers)
    for thr in (0.3, 0.6):
        f = p >= thr
        H, F, Mi = int((f & (o == 1)).sum()), int((f & (o == 0)).sum()), int((~f & (o == 1)).sum())
        out[f"{int(thr * 100)}"] = {"POD": H / (H + Mi) if H + Mi else None, "FAR": F / (H + F) if H + F else None,
                                    "CSI": H / (H + F + Mi) if H + F + Mi else None}
    H, F, Mi = int(((pers == 1) & (o == 1)).sum()), int(((pers == 1) & (o == 0)).sum()), int(((pers == 0) & (o == 1)).sum())
    out["pers_CSI"] = H / (H + F + Mi) if H + F + Mi else None
    out["rel"] = [{"bin": f"{int(a * 100)}–{min(int(b * 100), 100)}", "n": int(((p >= a) & (p < b)).sum()),
                   "p": float(p[(p >= a) & (p < b)].mean()) if ((p >= a) & (p < b)).any() else None,
                   "obs": float(o[(p >= a) & (p < b)].mean()) if ((p >= a) & (p < b)).any() else None}
                  for a, b in BINS]
    return out


def evaluate(d, C, label):
    res = {}
    days = d["t0"].str[:10].values
    for tname, k in THR_EVAL.items():
        thr = VF.THRESHOLDS_M[k]
        o_all = (d["vis_obs"].values < thr).astype(float)
        pers_all = (np.exp(d["lv0"].values) < thr).astype(float)
        for lg, leads in LEAD_GROUPS.items():
            m = d["lead"].isin(leads).values
            for ap in ["5 летища", "LBSF"]:
                mm = m & ((d["icao"].values == "LBSF") if ap == "LBSF" else True)
                res[f"{label} | {tname} | {ap} | {lg}"] = scores(days[mm], C[mm, k], o_all[mm], pers_all[mm])
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--l2", type=float, default=1e-5)   # 1e-3 shrank the persistence terms (15.12)
    ap.add_argument("--features", nargs="*", default=None)
    args = ap.parse_args()
    feats = args.features or VF.FEATURES
    d = pd.read_csv(args.data)
    os.makedirs(args.out, exist_ok=True)
    report = {"features": feats, "rows": int(len(d)), "winters": d.groupby("winter").size().to_dict(), "checks": {}}
    for test in ("2024/25", "2025/26"):
        tr, te = d[d["winter"] != test], d[d["winter"] == test]
        Xtr, st = prep(tr, feats)
        pt = TH.fit(Xtr, lv0_filled(tr, st), tr["lead"].values, tr["vis_obs"].values, VF.THRESHOLDS_M, l2=args.l2)
        Xte, _ = prep(te, feats, st)
        C = TH.predict(Xte, lv0_filled(te, st), te["lead"].values, {"thresholds_m": VF.THRESHOLDS_M, "per_threshold": pt})
        report["checks"].update(evaluate(te.reset_index(drop=True), C, f"проверка {test}"))
        print("fitted without", test, "converged", all(m["converged"] for m in pt), flush=True)
    X, st = prep(d, feats)
    pt = TH.fit(X, lv0_filled(d, st), d["lead"].values, d["vis_obs"].values, VF.THRESHOLDS_M, l2=args.l2)
    model = {"name": "model_a_vis", "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "thresholds_m": VF.THRESHOLDS_M, "features": feats, "scaling": st,
             "kind": "per_threshold", "extra_features": TH.EXTRA, "per_threshold": pt,
             "train": {"winters": sorted(d["winter"].unique().tolist()), "rows": int(len(d))},
             "source": "fogNowcast archive-metar (IEM) and archive-openmeteo (Open-Meteo, CC BY 4.0)",
             "status": "research, not for operational use"}
    json.dump(model, open(os.path.join(args.out, "model_a_vis.json"), "w"), ensure_ascii=False, indent=1)
    i1000 = VF.THRESHOLDS_M.index(1000)
    report["coefficients"] = dict(zip(feats + TH.EXTRA, [round(float(b), 3) for b in pt[i1000]["beta"]]))
    json.dump(report, open(os.path.join(args.out, "report.json"), "w"), ensure_ascii=False, indent=1)
    # short markdown
    f2 = lambda x: "—" if x is None else f"{x:.2f}"
    lines = ["# Модел A, видимост: проверка с изпускане на зима", "",
             "| проверка | праг | летища | срок | случаи | събития | BSS спрямо постоянството (95 %) | CSI 30 % | CSI 60 % | CSI постоянство |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for k, s in report["checks"].items():
        lab, thr, apn, lg = k.split(" | ")
        b = s["bss_pers"]
        lines.append(f"| {lab} | {thr} | {apn} | {lg} | {s['n']} | {s['events']} | {f2(b[0])} ({f2(b[1])}…{f2(b[2])}) | "
                     f"{f2(s['30']['CSI'])} | {f2(s['60']['CSI'])} | {f2(s['pers_CSI'])} |")
    lines += ["", "Коефициенти за прага 1000 m (стандартизирани; + = по-висока видимост):", ""]
    lines += [f"- `{k}`: {v:+.3f}" for k, v in report["coefficients"].items()]
    open(os.path.join(args.out, "report.md"), "w").write("\n".join(lines) + "\n")
    print("done")


if __name__ == "__main__":
    main()
