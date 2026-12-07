"""Scores and 95 % intervals by day (bootstrap over days: the 30-min tables overlap, so cases of one
day are not independent). Same measures as fogNowcast docs/verification.md."""
import math
from collections import defaultdict

import numpy as np

N_BOOT = 1000
SEED = 20261207
REL_BINS = ((0.0, 0.1), (0.1, 0.3), (0.3, 0.6), (0.6, 1.01))


def circ_diff(a, b):
    """Forecast minus observed direction in -180..180 degrees."""
    return (a - b + 180.0) % 360.0 - 180.0


def contingency(fc, ob):
    """fc, ob: boolean arrays -> dict(hits, misses, fa, pod, far, csi)."""
    fc, ob = np.asarray(fc, bool), np.asarray(ob, bool)
    h = int((fc & ob).sum()); m = int((~fc & ob).sum()); f = int((fc & ~ob).sum())
    pod = h / (h + m) if h + m else None
    far = f / (h + f) if h + f else None
    csi = h / (h + m + f) if h + m + f else None
    return {"hits": h, "misses": m, "fa": f, "pod": pod, "far": far, "csi": csi}


def _csi(fc, ob):
    h = (fc & ob).sum(); d = h + (~fc & ob).sum() + (fc & ~ob).sum()
    return h / d if d else np.nan


def reliability(p, ob):
    out = []
    p, ob = np.asarray(p, float), np.asarray(ob, float)
    for lo, hi in REL_BINS:
        sel = (p >= lo) & (p < hi)
        n = int(sel.sum())
        out.append({"bin": [lo, min(hi, 1.0)], "n": n,
                    "p_mean": float(p[sel].mean()) if n else None,
                    "freq": float(ob[sel].mean()) if n else None})
    return out


def _by_day(days):
    idx = defaultdict(list)
    for i, d in enumerate(days):
        idx[d].append(i)
    return [np.array(v) for v in idx.values()]


def boot_ci(days, stat, *arrays, n=N_BOOT, seed=SEED):
    """95 % percentile interval of stat(*arrays) when whole days are resampled with replacement."""
    groups = _by_day(days)
    if len(groups) < 5:
        return None
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        pick = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        v = stat(*(a[pick] for a in arrays))
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    if len(vals) < n // 2:
        return None
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def _skill(score, ref):
    return 1.0 - score / ref if ref > 0 else np.nan


def prob_scores(days, p, ob, pers, thresholds=(0.3, 0.6)):
    """Probability p vs event ob, persistence pers (0/1). Brier, skill vs persistence with interval,
    CSI at the thresholds and for persistence, reliability."""
    p, ob, pers = (np.asarray(x, float) for x in (p, ob, pers))
    b, bp = float(np.mean((p - ob) ** 2)), float(np.mean((pers - ob) ** 2))
    bss = lambda p_, o_, s_: _skill(np.mean((p_ - o_) ** 2), np.mean((s_ - o_) ** 2))
    out = {"n": int(len(p)), "events": int(ob.sum()), "brier": b, "brier_pers": bp,
           "bss_pers": float(_skill(b, bp)), "bss_pers_ci": boot_ci(days, bss, p, ob, pers),
           "csi_pers": contingency(pers > 0.5, ob > 0.5)["csi"], "csi": {},
           "reliability": reliability(p, ob)}
    for thr in thresholds:
        c = contingency(p >= thr, ob > 0.5)
        dcsi = lambda p_, o_, s_, t=thr: _csi(p_ >= t, o_ > 0.5) - _csi(s_ > 0.5, o_ > 0.5)
        c["dcsi_pers_ci"] = boot_ci(days, dcsi, p, ob, pers)
        out["csi"][str(thr)] = c
    return out


def event_scores(days, fc, ob, pers):
    """Yes/no forecast vs event; CSI difference to persistence with interval."""
    fc, ob, pers = (np.asarray(x, bool) for x in (fc, ob, pers))
    c = contingency(fc, ob)
    c.update({"n": int(len(fc)), "events": int(ob.sum()),
              "csi_pers": contingency(pers, ob)["csi"],
              "dcsi_pers_ci": boot_ci(days, lambda f_, o_, s_: _csi(f_, o_) - _csi(s_, o_), fc, ob, pers)})
    return c


def cont_scores(days, fc, ob, pers, err=None):
    """Continuous element: MAE, bias, MAE of persistence, MAE skill vs persistence with interval.
    err(a, b) gives the error (default a - b; circ_diff for direction)."""
    err = err or (lambda a, b: a - b)
    fc, ob, pers = (np.asarray(x, float) for x in (fc, ob, pers))
    e, ep = err(fc, ob), err(pers, ob)
    mae, maep = float(np.mean(np.abs(e))), float(np.mean(np.abs(ep)))
    sk = lambda f_, o_, s_: _skill(np.mean(np.abs(err(f_, o_))), np.mean(np.abs(err(s_, o_))))
    return {"n": int(len(fc)), "mae": mae, "bias": float(np.mean(e)), "mae_pers": maep,
            "skill_pers": float(_skill(mae, maep)), "skill_pers_ci": boot_ci(days, sk, fc, ob, pers)}


def beats(ci):
    """'yes' if the whole 95 % interval is above 0, 'no' if below, else 'even' (None: too few days)."""
    if not ci:
        return None
    return "yes" if ci[0] > 0 else ("no" if ci[1] < 0 else "even")
