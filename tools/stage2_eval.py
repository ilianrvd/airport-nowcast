"""
Stage 2: fixed evaluation of a candidate model against the table (methodology v1, docs/stage2-evaluation.md)
===========================================================================================================
Research only. Three steps:
  replay  current table code AND the candidate (shadow) on the archived table inputs   -> rows.jsonl.gz
  live    the published table AND the published shadow from the archived tables        -> rows.jsonl.gz
  score   the fixed scores and the acceptance verdict of docs/stage2-evaluation.md      -> scores.json, report.md

Both rows files hold, per run x airport x table column: run time, METAR t0, valid time, lead h = valid - run,
P(< 1000) and P(< 2000) of the table (pT1, pT2) and of the candidate (pC1, pC2).

Usage:
  git fetch origin archive-2026-11 archive-2026-12
  git worktree add ../arch-2026-11 archive-2026-11 && git worktree add ../arch-2026-12 archive-2026-12
  git clone --depth 1 -b archive-metar https://github.com/ilianrvd/fogNowcast ../archive-metar
  python tools/stage2_eval.py replay --arch ../arch-2026-11 ../arch-2026-12 --model config/model_a_vis.json \
      --synop data/synop_15614.csv.gz --from 2026-10-29 --out out/eval/rows.jsonl.gz
  python tools/stage2_eval.py live --arch ../arch-2026-12 --from 2026-12-15T07:00 --out out/eval/live.jsonl.gz
  python tools/stage2_eval.py score --rows out/eval/rows.jsonl.gz --metar ../archive-metar --out out/eval
"""
import argparse
import csv
import datetime as dt
import glob
import gzip
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

METHOD = "v1 (16.12.2026)"
THRESHOLDS = (1000, 2000)
BANDS = (("0–3 ч", 0.0, 3.0), ("3–6 ч", 3.0, 6.0), ("6–12 ч", 6.0, 12.0))
REL_BINS = (0.0, 0.05, 0.15, 0.30, 0.50, 0.70, 1.0001)
CAT = (0.3, 0.6)                 # УМЕР, ВИС
MIN_EVENT_DAYS = {"retro": 15, "live": 5}
MIN_LIVE_DAYS = 21               # the live shadow must run at least 3 weeks
AIRPORT_MIN_DAYS = 3
REL_MIN_N = 100
REL_TOL = 0.10
METAR_HOURS = 4.2                # the live table fetches 4 h of METAR (since 15.12.2026)
SYNOP_DELAY_MIN = 43             # a SYNOP reaches the live table ~43 min after the hour
UTC = dt.timezone.utc


def _t(s):
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def _write_rows(path, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def read_rows(path):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# ----------------------------------------------------------------------------------------------- replay
def _input_paths(arch, t_from, t_to):
    seen = {}
    for a in arch:
        for p in glob.glob(os.path.join(a, "20[0-9][0-9]", "[01][0-9]", "[0-3][0-9]", "[0-9]*.json.gz")):
            seen.setdefault(p[len(a):], p)
    out = []
    for k in sorted(seen):
        day = "-".join(k.strip("/").split("/")[:3])
        if t_from <= day <= t_to:
            out.append(seen[k])
    return out


def replay(args):
    import config.settings as S
    import run_table

    S.STAGE2_VIS["model"] = os.path.abspath(args.model)
    S.STAGE2_VIS["shadow"] = True
    if hasattr(S, "STAGE2_CIG"):
        S.STAGE2_CIG["shadow"] = False

    def find(rel):
        for a in args.arch:
            p = os.path.join(a, rel + ".gz")
            if os.path.exists(p):
                return p
        return None

    cache = {}

    def load(rel):
        if rel not in cache:
            if len(cache) > 6:
                cache.clear()
            p = find(rel)
            cache[rel] = json.load(gzip.open(p)) if p else None
        return cache[rel]

    run_table.load_aladin = lambda inp: load(inp["aladin"]["file"]) if inp.get("aladin") else None
    icaos = list(S.ICAO_LIST)
    paths = _input_paths(args.arch, args.t_from, args.t_to)

    # every METAR seen in the inputs (one input holds only the last 3-4 h)
    met = {a: {} for a in icaos}
    for p in paths:
        try:
            d = json.load(gzip.open(p))
        except (OSError, ValueError):
            continue
        for a in icaos:
            for m in (d.get("metar") or {}).get(a) or []:
                if m.get("type", "METAR") == "METAR" or m["time"] not in met[a]:
                    met[a][m["time"]] = m
    met = {a: sorted((_t(t), m) for t, m in v.items()) for a, v in met.items()}

    synop = {}
    for path in args.synop or []:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("vis_m") not in ("", None):
                    synop.setdefault(r["st"], []).append((_t(r["time"]), {"time": r["time"], "vis_m": float(r["vis_m"])}))

    rows, n = [], 0
    for p in paths:
        try:
            inp = json.load(gzip.open(p))
        except (OSError, ValueError):
            continue
        now = _t(inp["created"])
        for a in icaos:
            ms = [m for t, m in reversed(met[a]) if now - dt.timedelta(hours=METAR_HOURS) <= t <= now]
            if ms:
                inp.setdefault("metar", {})[a] = ms
        if synop:
            syn = dict(inp.get("synop") or {})
            for st, obs in synop.items():
                syn[st] = [o for t, o in obs
                           if now - dt.timedelta(hours=4.5) <= t <= now - dt.timedelta(minutes=SYNOP_DELAY_MIN)]
            inp["synop"] = syn
        icon = load(inp["icon"]["file"]) if inp.get("icon") else None
        try:
            T = run_table.build(inp, icon, now, icaos)
        except Exception as e:   # one broken input must not stop the evaluation
            print("FAIL", p, repr(e)[:160], flush=True)
            continue
        for icao, a in T["airports"].items():
            if a.get("stale_metar"):
                continue
            sv = a.get("shadow_vis") or {}
            sc = {c["time"]: c for c in sv.get("cols") or []}
            m0 = (inp.get("metar", {}).get(icao) or [None])[0]
            v0 = None if not m0 else (10000 if m0.get("cavok") else m0.get("vis_m"))
            for c in a["cols"]:
                s = sc.get(c["time"])
                if s is None:
                    continue
                rows.append({"icao": icao, "run": inp["created"], "t0": sv.get("t0"), "valid": c["time"],
                             "h": round((_t(c["time"]) - now).total_seconds() / 3600, 2), "v0": v0,
                             "pT1": c.get("p_lt1000"), "pT2": c.get("p_lt2000"),
                             "pC1": s.get("p_lt1000"), "pC2": s.get("p_lt2000"),
                             "missing": sv.get("missing") or []})
        n += 1
        if n % 200 == 0:
            print(n, p[-32:], flush=True)
    _write_rows(args.out, rows)
    print("runs", n, "rows", len(rows), "->", args.out)


# ------------------------------------------------------------------------------------------------- live
def live(args):
    rows = []
    paths = []
    for a in args.arch:
        paths += glob.glob(os.path.join(a, "20[0-9][0-9]", "[01][0-9]", "[0-3][0-9]", "table_*.json.gz"))
    t_from = _t(args.t_from if "T" in args.t_from else args.t_from + "T00:00")
    if t_from.tzinfo is None:
        t_from = t_from.replace(tzinfo=UTC)
    for p in sorted(paths):
        try:
            d = json.load(gzip.open(p))
        except (OSError, ValueError):
            continue
        run = _t(d.get("inputs_created") or d["created"])
        if run < t_from:
            continue
        for icao, a in (d.get("airports") or {}).items():
            sv = a.get("shadow_vis") or {}
            if a.get("stale_metar") or not sv.get("cols"):
                continue
            sc = {c["time"]: c for c in sv["cols"]}
            v0 = None
            for c in a["cols"]:
                s = sc.get(c["time"])
                if s is None:
                    continue
                rows.append({"icao": icao, "run": run.isoformat(), "t0": sv.get("t0"), "valid": c["time"],
                             "h": round((_t(c["time"]) - run).total_seconds() / 3600, 2), "v0": v0,
                             "pT1": c.get("p_lt1000"), "pT2": c.get("p_lt2000"),
                             "pC1": s.get("p_lt1000"), "pC2": s.get("p_lt2000"),
                             "missing": sv.get("missing") or [], "code_version": d.get("code_version"),
                             "model_created": sv.get("model_created")})
    _write_rows(args.out, rows)
    print("rows", len(rows), "->", args.out)


# ------------------------------------------------------------------------------------------------ score
def auc(p, o):
    """Area under the ROC curve (ties counted half); None without both classes."""
    from scipy.stats import rankdata
    p, o = np.asarray(p, float), np.asarray(o, bool)
    n1 = int(o.sum()); n0 = len(o) - n1
    if n1 == 0 or n0 == 0:
        return None
    rk = rankdata(p)
    return float((rk[o].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def isotonic_fit(x, y):
    """Pool-adjacent-violators: non-decreasing step function y(x). Returns (block starts, block values)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ux, inv = np.unique(x, return_inverse=True)
    w = np.bincount(inv).astype(float)
    s = np.bincount(inv, weights=y)
    starts, vals, wts = [], [], []
    for i in range(len(ux)):
        starts.append(ux[i]); vals.append(s[i] / w[i]); wts.append(w[i])
        while len(vals) > 1 and vals[-2] > vals[-1]:
            ww = wts[-2] + wts[-1]
            v = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / ww
            starts.pop(); vals.pop(); wts.pop()
            vals[-1], wts[-1] = v, ww
    return np.array(starts), np.array(vals)


def isotonic_predict(model, x):
    starts, vals = model
    k = np.searchsorted(starts, np.asarray(x, float), side="right") - 1
    return vals[np.clip(k, 0, len(vals) - 1)]


def _bss(a, b, o):
    sb = np.mean((b - o) ** 2)
    return 1.0 - np.mean((a - o) ** 2) / sb if sb > 0 else np.nan


def _cat(p, o, thr):
    from src.verify.scores import contingency
    c = contingency(np.asarray(p) >= thr, np.asarray(o) > 0.5)
    return {k: c[k] for k in ("hits", "fa", "misses", "csi", "pod", "far")}


def _rel(p, o):
    out = []
    for lo, hi in zip(REL_BINS[:-1], REL_BINS[1:]):
        m = (p >= lo) & (p < hi)
        n = int(m.sum())
        out.append({"bin": [lo, min(hi, 1.0)], "n": n, "p": float(p[m].mean()) if n else None,
                    "freq": float(o[m].mean()) if n else None})
    return out


def block(days, o, pT, pC, pP, onset):
    """All scores of one group of cases (fixed by the methodology)."""
    from src.verify.scores import boot_ci
    o, pT, pC, pP = (np.asarray(x, float) for x in (o, pT, pC, pP))
    days = np.asarray(days)
    r = {"n": int(len(o)), "events": int(o.sum()), "event_days": int(len(set(days[o > 0.5]))),
         "brier_table": float(np.mean((pT - o) ** 2)) if len(o) else None,
         "brier_cand": float(np.mean((pC - o) ** 2)) if len(o) else None,
         "brier_pers": float(np.mean((pP - o) ** 2)) if len(o) else None}
    if len(o) == 0:
        return r
    r["bss_cand_vs_table"] = float(_bss(pC, pT, o))      # nan when the table is perfect
    r["bss_cand_vs_table_ci"] = boot_ci(days, _bss, pC, pT, o)
    r["bss_cand_vs_pers"] = float(_bss(pC, pP, o))
    r["bss_cand_vs_pers_ci"] = boot_ci(days, _bss, pC, pP, o)
    r["bss_table_vs_pers"] = float(_bss(pT, pP, o))
    r["bss_table_vs_pers_ci"] = boot_ci(days, _bss, pT, pP, o)
    for nm, m in (("onset", onset), ("persist", ~onset)):
        if m.sum() and o[m].sum():
            r[nm] = {"n": int(m.sum()), "events": int(o[m].sum()),
                     "bss_cand_vs_table": float(_bss(pC[m], pT[m], o[m])),
                     "bss_cand_vs_table_ci": boot_ci(days[m], _bss, pC[m], pT[m], o[m])}
    r["auc_onset_table"] = auc(pT[onset], o[onset])
    r["auc_onset_cand"] = auc(pC[onset], o[onset])
    r["cat"] = {str(t): {"table": _cat(pT, o, t), "cand": _cat(pC, o, t)} for t in CAT}
    r["cat"]["pers"] = _cat(pP, o, 0.5)
    r["rel_table"] = _rel(pT, o)
    r["rel_cand"] = _rel(pC, o)
    return r


def verdict(res, icaos, stage="retro"):
    """Acceptance rule of docs/stage2-evaluation.md for one threshold and lead band."""
    pooled = res["5 летища"]
    if pooled.get("event_days", 0) < MIN_EVENT_DAYS[stage]:
        return {"verdict": "малко данни", "reasons": [f"дни със събитие {pooled.get('event_days', 0)} < {MIN_EVENT_DAYS[stage]}"]}
    why = []
    ci = pooled.get("bss_cand_vs_table_ci")
    if stage == "retro":
        if not ci or ci[0] <= 0:
            why.append("1: BSS спрямо таблицата няма интервал изцяло над 0")
    else:
        if pooled.get("bss_cand_vs_table", -1) <= 0 or (ci and ci[1] < 0):
            why.append("1: BSS спрямо таблицата не е над 0")
    for ap in icaos:
        r = res.get(ap) or {}
        c = r.get("bss_cand_vs_table_ci")
        if r.get("event_days", 0) >= AIRPORT_MIN_DAYS and c and c[1] < 0:
            why.append(f"2: {ap} значимо по-лош")
    on = pooled.get("onset") or {}
    c = on.get("bss_cand_vs_table_ci")
    if c and c[1] < 0:
        why.append("3: при поява значимо по-лош")
    for b in pooled.get("rel_cand") or []:
        if b["n"] >= REL_MIN_N and abs(b["p"] - b["freq"]) > REL_TOL:
            why.append(f"4: надеждност {round(100 * b['bin'][0])}–{round(100 * b['bin'][1])} %: P {b['p']:.2f}, реално {b['freq']:.2f}")
    return {"verdict": "приет" if not why else "не", "reasons": why}


def evaluate(rows, truth, icaos, stage="retro", split=None):
    """rows: list of dicts (replay/live); truth: {(icao, datetime): visibility m}. Returns the scores dict."""
    keep = []
    for r in rows:
        v = truth.get((r["icao"], _t(r["valid"])))
        if v is None or r.get("pT1") is None or r.get("pC1") is None:
            continue
        v0 = truth.get((r["icao"], _t(r["t0"]))) if r.get("t0") else None
        if v0 is None:
            v0 = r.get("v0")
        if v0 is None:
            continue
        keep.append((r, v, v0))
    icao = np.array([r["icao"] for r, _, _ in keep])
    h = np.array([r["h"] for r, _, _ in keep], float)
    day = np.array([r["run"][:10] for r, _, _ in keep])
    vis = np.array([v for _, v, _ in keep], float)
    v0 = np.array([x for _, _, x in keep], float)
    P = {k: np.array([(r.get(k) or 0) / 100.0 for r, _, _ in keep], float) for k in ("pT1", "pT2", "pC1", "pC2")}
    days_sorted = sorted(set(day))
    split = split or (days_sorted[len(days_sorted) // 2] if days_sorted else None)
    out = {"stage": stage, "n": int(len(keep)), "days": len(days_sorted),
           "period": [days_sorted[0], days_sorted[-1]] if days_sorted else None, "split": split, "scores": {}}
    for thr, kT, kC in ((1000, "pT1", "pC1"), (2000, "pT2", "pC2")):
        o = (vis < thr).astype(float)
        pP = (v0 < thr).astype(float)
        onset = v0 >= thr
        for lab, h0, h1 in BANDS:
            sb = (h > h0) & (h <= h1)
            res = {}
            for ap in ("5 летища",) + tuple(icaos):
                m = sb if ap == "5 летища" else sb & (icao == ap)
                res[ap] = block(day[m], o[m], P[kT][m], P[kC][m], pP[m], onset[m])
            res["verdict"] = verdict(res, icaos, stage)
            if stage == "live" and len(days_sorted) < MIN_LIVE_DAYS:
                res["verdict"] = {"verdict": "малко данни",
                                  "reasons": [f"сянка {len(days_sorted)} дни < {MIN_LIVE_DAYS}"] + res["verdict"]["reasons"]}
            # reference: the table recalibrated (isotonic, first half) against the candidate (second half)
            tr, te = sb & (day < split), sb & (day >= split)
            if tr.sum() and te.sum() and o[tr].sum():
                iso = isotonic_fit(P[kT][tr], o[tr])
                pc = isotonic_predict(iso, P[kT][te])
                from src.verify.scores import boot_ci
                res["calibrated_table"] = {
                    "test_from": split, "events": int(o[te].sum()),
                    "brier_table": float(np.mean((P[kT][te] - o[te]) ** 2)),
                    "brier_table_cal": float(np.mean((pc - o[te]) ** 2)),
                    "brier_cand": float(np.mean((P[kC][te] - o[te]) ** 2)),
                    "bss_cand_vs_cal": float(_bss(P[kC][te], pc, o[te])),
                    "bss_cand_vs_cal_ci": boot_ci(day[te], _bss, P[kC][te], pc, o[te])}
            out["scores"][f"{thr}|{lab}"] = res
    return out


def _fmt(x, ci=None):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    s = f"{x:+.2f}".replace(".", ",")
    if ci:
        s += f" ({ci[0]:+.2f}…{ci[1]:+.2f})".replace(".", ",")
    return s


def report_md(sc, icaos, meta):
    L = [f"# Оценка на кандидат срещу таблицата ({'пускане наново' if sc['stage'] == 'retro' else 'сянка на живо'})", "",
         f"Методика {METHOD} (`docs/stage2-evaluation.md`). Генерирано {meta['generated_at']}, код {meta['commit']}.",
         f"Редове: `{meta['rows']}`; METAR: `{meta['metar']}`. Период {sc['period'][0]} – {sc['period'][1]} ({sc['days']} дни), {sc['n']} случая.", "",
         "BSS > 0 = кандидатът е по-добър; в скобите 95 % интервал (bootstrap по дни). „Поява“ = METAR в t0 над прага.", ""]
    for thr in THRESHOLDS:
        L += [f"## P(< {thr} m)", "",
              "| Срок | Дни със събитие | Brier табл. / канд. / пост. | BSS канд. спрямо табл. | Поява | Задържане | CSI 30 % канд. / табл. | Присъда |",
              "|---|---|---|---|---|---|---|---|"]
        for lab, _, _ in BANDS:
            res = sc["scores"][f"{thr}|{lab}"]; p = res["5 летища"]
            if not p.get("n"):
                continue
            on, pe = p.get("onset") or {}, p.get("persist") or {}
            c30 = p["cat"]["0.3"]
            v = res["verdict"]
            L.append(f"| {lab} | {p['event_days']} | {p['brier_table']:.4f} / {p['brier_cand']:.4f} / {p['brier_pers']:.4f} | "
                     f"{_fmt(p.get('bss_cand_vs_table'), p.get('bss_cand_vs_table_ci'))} | "
                     f"{_fmt(on.get('bss_cand_vs_table'), on.get('bss_cand_vs_table_ci'))} | "
                     f"{_fmt(pe.get('bss_cand_vs_table'), pe.get('bss_cand_vs_table_ci'))} | "
                     f"{(c30['cand']['csi'] or 0):.2f} / {(c30['table']['csi'] or 0):.2f} | {v['verdict']} |".replace(".", ","))
        L += ["", "По летища, BSS кандидат спрямо таблицата (дни със събитие):", "",
              "| Срок | " + " | ".join(icaos) + " |", "|---" * (len(icaos) + 1) + "|"]
        for lab, _, _ in BANDS:
            res = sc["scores"][f"{thr}|{lab}"]
            L.append(f"| {lab} | " + " | ".join(
                f"{_fmt(res[a].get('bss_cand_vs_table'), res[a].get('bss_cand_vs_table_ci'))} [{res[a].get('event_days', 0)}]"
                for a in icaos) + " |")
        L += ["", "Причини за „не“ / „малко данни“:", ""]
        for lab, _, _ in BANDS:
            v = sc["scores"][f"{thr}|{lab}"]["verdict"]
            if v["reasons"]:
                L.append(f"- {lab}: " + "; ".join(v["reasons"]))
        L += ["", "Надеждност 0–3 ч, 5 летища (клас: брой, средно P → реална честота):", ""]
        p = sc["scores"][f"{thr}|0–3 ч"]["5 летища"]
        for nm, key in (("таблица", "rel_table"), ("кандидат", "rel_cand")):
            L.append(f"- {nm}: " + "; ".join(
                f"{round(100 * b['bin'][0])}–{round(100 * b['bin'][1])} %: {b['n']}, {b['p']:.2f} → {b['freq']:.2f}"
                for b in p.get(key) or [] if b["n"]))
        L += ["", f"Калибрирана таблица (изотонично, учи до {sc['split']}, проверка след това), BSS кандидат спрямо нея:", ""]
        for lab, _, _ in BANDS:
            c = sc["scores"][f"{thr}|{lab}"].get("calibrated_table")
            if c:
                L.append(f"- {lab}: {_fmt(c['bss_cand_vs_cal'], c['bss_cand_vs_cal_ci'])} "
                         f"(Brier табл. {c['brier_table']:.4f}, калибрирана {c['brier_table_cal']:.4f}, кандидат {c['brier_cand']:.4f})")
        L.append("")
    return "\n".join(L) + "\n"


def _clean(x):
    """NaN -> None, so scores.json stays valid JSON."""
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, float) and np.isnan(x):
        return None
    return x


def score(args):
    import config.settings as S
    from src.verify import metar as M
    icaos = list(S.ICAO_LIST)
    rows = read_rows(args.rows)
    if not rows:
        sys.exit("no rows")
    t0 = min(_t(r["run"]) for r in rows) - dt.timedelta(days=1)
    t1 = max(_t(r["valid"]) for r in rows) + dt.timedelta(days=1)
    obs = M.load(args.metar, icaos=icaos, t_from=t0, t_to=t1)
    truth = {k: o.get("vis") for k, o in obs.items() if o.get("vis") is not None}
    sc = evaluate(rows, truth, icaos, stage=args.stage, split=args.split)
    try:
        commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True).stdout.strip() or None
    except OSError:
        commit = None
    meta = {"generated_at": dt.datetime.now(UTC).replace(microsecond=0).isoformat(), "commit": commit,
            "rows": os.path.basename(args.rows), "metar": "archive-metar (fogNowcast)"}
    os.makedirs(args.out, exist_ok=True)
    doc = {"generated_at": meta["generated_at"], "source": "tools/stage2_eval.py score", "run": None,
           "method": METHOD, "commit": commit, "rows": meta["rows"], **sc}
    with open(os.path.join(args.out, "scores.json"), "w", encoding="utf-8") as f:
        json.dump(_clean(doc), f, ensure_ascii=False, indent=1, allow_nan=False)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(sc, icaos, meta))
    for k, v in sc["scores"].items():
        print(k, v["verdict"]["verdict"], _fmt(v["5 летища"].get("bss_cand_vs_table"), v["5 летища"].get("bss_cand_vs_table_ci")))
    print("->", args.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("replay")
    a.add_argument("--arch", nargs="+", required=True)
    a.add_argument("--model", required=True, help="candidate model (config/model_a_vis.json format)")
    a.add_argument("--synop", nargs="*", default=None, help="SYNOP history CSV(s) for periods before the live fetch")
    a.add_argument("--from", dest="t_from", default="2026-10-29")
    a.add_argument("--to", dest="t_to", default="2099-12-31")
    a.add_argument("--out", required=True)
    b = sub.add_parser("live")
    b.add_argument("--arch", nargs="+", required=True)
    b.add_argument("--from", dest="t_from", default="2026-12-15T07:00")
    b.add_argument("--out", required=True)
    c = sub.add_parser("score")
    c.add_argument("--rows", required=True)
    c.add_argument("--metar", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--stage", choices=("retro", "live"), default="retro")
    c.add_argument("--split", default=None, help="first test day of the calibrated-table reference (default: middle)")
    args = ap.parse_args()
    {"replay": replay, "live": live, "score": score}[args.cmd](args)


if __name__ == "__main__":
    main()
