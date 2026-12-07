"""
Stage 1 verification of the table against METAR (docs/plan.md, decisions of 07.12.2026)
=======================================================================================
Truth: METAR from fogNowcast's archive-metar branch (one source for all projects).
Forecast: the archived tables (archive-YYYY-MM: YYYY/MM/DD/table_HHMM.json.gz).
Reference: persistence (the METAR at t0 stays). The table "beats" persistence only if the 95 %
interval of the skill (bootstrap over days) is above 0.

Elements (thresholds decided 07.12.2026):
  vis < 1000 / 2000 m   p_lt1000, p_lt2000: Brier, BSS, CSI at 0.3 (УМЕР) and 0.6 (ВИС), reliability
  vis < 5000 m          vis_m of the table (yes/no)
  fog                   p_lt1000 vs fog in archive-metar (< 1000 m with FG/FZFG)
  ceiling < 200 / 1500 ft  p_cig200, p_cig1500 (ceiling = lowest BKN/OVC or VV)
  T, Td                 MAE, bias, MAE skill
  wind speed            MAE, bias, MAE skill
  wind direction        circular error, only when METAR is not VRB/calm and >= vrb_below_kt
  VRB / calm            yes/no category (METAR without direction)
  gust                  P(gust in METAR) as yes/no; error only when both give a gust
  precipitation         precipitation in wx of the table vs METAR wx
By lead 0.5/1/2/3/6/12 h, all airports and per airport; continuous elements also by hour (UTC).

Usage (each archive branch as a git worktree or a plain checkout):
  git fetch origin archive-2026-11 archive-2026-12
  git worktree add ../arch-2026-11 archive-2026-11
  git worktree add ../arch-2026-12 archive-2026-12
  git clone --depth 1 -b archive-metar https://github.com/ilianrvd/fogNowcast ../archive-metar
  python tools/verify_table.py --metar ../archive-metar ../arch-2026-11 ../arch-2026-12 --out out/
  python tools/verify_table.py --metar ../archive-metar ../arch-2026-12 --from 2026-12-04 --icao LBSF
Writes out/verification.json and out/verification.md. Research only.
"""
import argparse
import datetime as dt
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config.settings as S
from src.verify import metar as M, pairs as P, scores as SC

UTC = dt.timezone.utc
SOURCE = ("airport-nowcast archived tables (archive-YYYY-MM); METAR: fogNowcast archive-metar "
          "(Iowa Environmental Mesonet); method: airport-nowcast docs/plan.md stage 1")
VRB_KT = S.WIND.get("vrb_below_kt", 3)
HOUR_BINS = [(h, h + 3) for h in range(0, 24, 3)]

# name -> (kind, label, function(row) -> tuple or None)
#   prob: (p, event, persistence_event)   event: (fc, event, pers)   cont: (fc, ob, pers)
def _lt(v, thr):
    return v is not None and v < thr


def _ceil_lt(v, thr):
    return v is not None and v < thr


def _need(*vals):
    return all(v is not None for v in vals)


ELEMENTS = {
    "vis_lt1000": ("prob", "видимост < 1000 m",
                   lambda r: (r["fc"]["p_lt1000"], _lt(r["ob"]["vis"], 1000), _lt(r["pers"]["vis"], 1000))
                   if _need(r["fc"]["p_lt1000"], r["ob"]["vis"], r["pers"]["vis"]) else None),
    "vis_lt2000": ("prob", "видимост < 2000 m",
                   lambda r: (r["fc"]["p_lt2000"], _lt(r["ob"]["vis"], 2000), _lt(r["pers"]["vis"], 2000))
                   if _need(r["fc"]["p_lt2000"], r["ob"]["vis"], r["pers"]["vis"]) else None),
    "vis_lt5000": ("event", "видимост < 5000 m (стойност)",
                   lambda r: (_lt(r["fc"]["vis"], 5000), _lt(r["ob"]["vis"], 5000), _lt(r["pers"]["vis"], 5000))
                   if _need(r["fc"]["vis"], r["ob"]["vis"], r["pers"]["vis"]) else None),
    "fog": ("prob", "мъгла (< 1000 m с FG/FZFG), по p_lt1000",
            lambda r: (r["fc"]["p_lt1000"], r["ob"]["fog"], r["pers"]["fog"])
            if r["fc"]["p_lt1000"] is not None else None),
    "cig_lt200": ("prob", "таван < 200 ft",
                  lambda r: (r["fc"]["p_cig200"], _ceil_lt(r["ob"]["ceil"], 200), _ceil_lt(r["pers"]["ceil"], 200))
                  if r["fc"]["p_cig200"] is not None else None),
    "cig_lt1500": ("prob", "таван < 1500 ft",
                   lambda r: (r["fc"]["p_cig1500"], _ceil_lt(r["ob"]["ceil"], 1500), _ceil_lt(r["pers"]["ceil"], 1500))
                   if r["fc"]["p_cig1500"] is not None else None),
    "t": ("cont", "T (°C)",
          lambda r: (r["fc"]["t"], r["ob"]["t"], r["pers"]["t"]) if _need(r["fc"]["t"], r["ob"]["t"], r["pers"]["t"]) else None),
    "td": ("cont", "Td (°C)",
           lambda r: (r["fc"]["td"], r["ob"]["td"], r["pers"]["td"]) if _need(r["fc"]["td"], r["ob"]["td"], r["pers"]["td"]) else None),
    "wind_kt": ("cont", "скорост на вятъра (kt)",
                lambda r: (r["fc"]["wkt"], r["ob"]["wkt"], r["pers"]["wkt"]) if _need(r["fc"]["wkt"], r["ob"]["wkt"], r["pers"]["wkt"]) else None),
    "wind_dir": ("dir", "посока на вятъра (°), без VRB/щил",
                 lambda r: (r["fc"]["wdir"], r["ob"]["wdir"], r["pers"]["wdir"])
                 if _need(r["fc"]["wdir"], r["ob"]["wdir"], r["pers"]["wdir"], r["ob"]["wkt"]) and r["ob"]["wkt"] >= VRB_KT else None),
    "vrb_calm": ("event", "VRB / щил",
                 lambda r: (r["fc"]["vrb_calm"], r["ob"]["vrb_calm"], r["pers"]["vrb_calm"])
                 if r["ob"]["wkt"] is not None and r["pers"]["wkt"] is not None else None),
    "gust": ("event", "порив в METAR",
             lambda r: (r["fc"]["gust"] is not None, r["ob"]["gust"] is not None, r["pers"]["gust"] is not None)),
    "gust_kt": ("cont", "порив (kt), когато и двете го дават",
                lambda r: (r["fc"]["gust"], r["ob"]["gust"], r["pers"]["gust"]) if _need(r["fc"]["gust"], r["ob"]["gust"], r["pers"]["gust"]) else None),
    "precip": ("event", "валеж",
               lambda r: (r["fc"]["precip"], r["ob"]["precip"], r["pers"]["precip"])),
}


def score_group(kind, rows_vals):
    if not rows_vals:
        return None
    days = [d for d, _ in rows_vals]
    a, b, c = (np.array([v[i] for _, v in rows_vals]) for i in range(3))
    if kind == "prob":
        return SC.prob_scores(days, a.astype(float), b.astype(float), c.astype(float))
    if kind == "event":
        return SC.event_scores(days, a, b, c)
    if kind == "dir":
        return SC.cont_scores(days, a, b, c, err=SC.circ_diff)
    return SC.cont_scores(days, a, b, c)


def evaluate(rows, icaos):
    out = {}
    for name, (kind, label, fn) in ELEMENTS.items():
        el = {"kind": kind, "label": label, "leads": {}}
        for lead in P.LEADS:
            lr = [(r, fn(r)) for r in rows if r["lead"] == lead]
            lr = [(r, v) for r, v in lr if v is not None]
            entry = {"all": score_group(kind, [(r["day"], v) for r, v in lr]), "airports": {}}
            for icao in icaos:
                entry["airports"][icao] = score_group(kind, [(r["day"], v) for r, v in lr if r["icao"] == icao])
            if kind in ("cont", "dir"):
                entry["by_hour_utc"] = {
                    f"{h0:02d}-{h1:02d}": score_group(kind, [(r["day"], v) for r, v in lr if h0 <= r["valid"].hour < h1])
                    for h0, h1 in HOUR_BINS}
            el["leads"][str(lead)] = entry
        out[name] = el
    return out


def _fmt(v, nd=2):
    return "–" if v is None else f"{v:.{nd}f}"


def _ci(ci):
    return "–" if not ci else f"[{ci[0]:+.2f}; {ci[1]:+.2f}]"


BEATS_BG = {"yes": "да", "no": "не (по-лоша)", "even": "наравно", None: "малко дни"}


def report_md(res):
    L = [f"# Проверка на таблицата срещу METAR (етап 1)", "",
         f"generated_at: {res['generated_at']} · период {res['period'][0]} … {res['period'][1]} · "
         f"таблици {res['counts']['tables']} · случаи {res['counts']['cases']} · дни {res['counts']['days']}", "",
         "Мярка: постоянството (METAR в t0 остава). „Бие“ = 95 % интервал на умението (bootstrap по дни) е над 0. "
         "Изследване, не за оперативна употреба.", ""]
    for name, el in res["elements"].items():
        L += [f"## {el['label']}", ""]
        if el["kind"] == "prob":
            L += ["| срок ч | n | случаи | Brier | Brier пост. | BSS [95 %] | CSI 0.3 | CSI 0.6 | CSI пост. | бие ли |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for lead, e in el["leads"].items():
                a = e["all"]
                if not a:
                    continue
                L.append(f"| {lead} | {a['n']} | {a['events']} | {_fmt(a['brier'], 4)} | {_fmt(a['brier_pers'], 4)} | "
                         f"{_fmt(a['bss_pers'])} {_ci(a['bss_pers_ci'])} | {_fmt(a['csi']['0.3']['csi'])} | "
                         f"{_fmt(a['csi']['0.6']['csi'])} | {_fmt(a['csi_pers'])} | {BEATS_BG[SC.beats(a['bss_pers_ci'])]} |")
        elif el["kind"] == "event":
            L += ["| срок ч | n | случаи | POD | FAR | CSI | CSI пост. | ΔCSI [95 %] | бие ли |", "|---|---|---|---|---|---|---|---|---|"]
            for lead, e in el["leads"].items():
                a = e["all"]
                if not a:
                    continue
                L.append(f"| {lead} | {a['n']} | {a['events']} | {_fmt(a['pod'])} | {_fmt(a['far'])} | {_fmt(a['csi'])} | "
                         f"{_fmt(a['csi_pers'])} | {_ci(a['dcsi_pers_ci'])} | {BEATS_BG[SC.beats(a['dcsi_pers_ci'])]} |")
        else:
            L += ["| срок ч | n | MAE | уклон | MAE пост. | умение [95 %] | бие ли |", "|---|---|---|---|---|---|---|"]
            for lead, e in el["leads"].items():
                a = e["all"]
                if not a:
                    continue
                L.append(f"| {lead} | {a['n']} | {_fmt(a['mae'])} | {_fmt(a['bias'], 2)} | {_fmt(a['mae_pers'])} | "
                         f"{_fmt(a['skill_pers'])} {_ci(a['skill_pers_ci'])} | {BEATS_BG[SC.beats(a['skill_pers_ci'])]} |")
        L.append("")
    L += ["## Версии на кода в периода", "", "| code_version | случаи |", "|---|---|"]
    L += [f"| `{cv[:7]}` | {n} |" for cv, n in res["code_versions"].items()]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("tables", nargs="+", help="checkouts of archive-YYYY-MM branches")
    ap.add_argument("--metar", required=True, help="checkout of fogNowcast archive-metar")
    ap.add_argument("--from", dest="t_from", help="t0 from (YYYY-MM-DD, UTC)")
    ap.add_argument("--to", dest="t_to", help="t0 before (YYYY-MM-DD, UTC)")
    ap.add_argument("--icao", nargs="*", help="airports (default: all in the tables)")
    ap.add_argument("--code-version", nargs="*", help="only tables with these code_version prefixes")
    ap.add_argument("--out", default="verification_out")
    a = ap.parse_args(argv)
    t_from = dt.datetime.fromisoformat(a.t_from).replace(tzinfo=UTC) if a.t_from else None
    t_to = dt.datetime.fromisoformat(a.t_to).replace(tzinfo=UTC) if a.t_to else None
    icaos = set(a.icao) if a.icao else None

    obs = M.load(a.metar, icaos, t_from, (t_to + dt.timedelta(hours=13)) if t_to else None)
    rows, counts = P.collect(P.table_paths(a.tables), obs, t_from, t_to, icaos)
    if a.code_version:
        rows = [r for r in rows if any(r["code_version"].startswith(p) for p in a.code_version)]
    if not rows:
        sys.exit("no cases: check the paths and the period")
    airports = sorted({r["icao"] for r in rows})
    t0s = sorted(r["t0"] for r in rows)
    res = {
        "schema": "airport-nowcast.verification/1.0",
        "generated_at": dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": SOURCE,
        "status": "research, not for operational use",
        "period": [t0s[0].strftime("%Y-%m-%dT%H:%MZ"), t0s[-1].strftime("%Y-%m-%dT%H:%MZ")],
        "airports": airports,
        "leads_h": list(P.LEADS),
        "reference": "persistence (METAR at t0)",
        "ci": f"95 % percentile, bootstrap over days, {SC.N_BOOT} resamples",
        "counts": dict(counts, cases=len(rows), days=len({r["day"] for r in rows})),
        "code_versions": dict(Counter(r["code_version"] for r in rows).most_common()),
        "elements": evaluate(rows, airports),
    }
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "verification.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "verification.md"), "w", encoding="utf-8") as f:
        f.write(report_md(res))
    print(f"{len(rows)} cases, {res['counts']['days']} days -> {a.out}/verification.json, verification.md")


if __name__ == "__main__":
    main()
