"""Model A as one logistic model per visibility threshold (decision of Ilian 15.12.2026).

The single ordinal model (ordinal.py) shares the coefficients between the thresholds and so underestimates the higher
thresholds when the visibility is already reduced (vis now 2-3 km: P(< 5000 m) in 0.5 h 40-48 % against 82-90 %
observed). Here every threshold t has its own coefficients plus three persistence terms relative to t:
  below_t      = vis now < t
  below_t_s    = below_t x exp(-lead / 2)
  ratio_t_s    = clip(ln(vis now / t), -3, 3) x exp(-lead / 2)
  below_t_vs, ratio_t_vs: the same with exp(-lead / 0.7) (the first hour)
The curve P(< t) is made non-decreasing in t afterwards (running maximum), so it never crosses itself.
"""
import numpy as np

from . import ordinal

EXTRA = ["below_t", "below_t_s", "ratio_t_s", "below_t_vs", "ratio_t_vs"]


def extra(lv0, lead, t):
    """(n, 5) persistence terms relative to threshold t; lv0 = ln(visibility now, m) without NaN."""
    lv0, lead = np.asarray(lv0, float), np.asarray(lead, float)
    b = (np.exp(lv0) < t).astype(float)
    s = np.exp(-lead / 2.0)
    v = np.exp(-lead / 0.7)
    r = np.clip(lv0 - np.log(t), -3, 3)
    return np.column_stack([b, b * s, r * s, b * v, r * v])


def fit(Z, lv0, lead, vis_obs, thresholds, l2=1e-5):
    """Z standardized shared features, lv0 raw ln visibility now (filled). Returns list of {beta, theta}."""
    out = []
    for t in thresholds:
        X = np.column_stack([Z, extra(lv0, lead, t)])
        y = (np.asarray(vis_obs) >= t).astype(int)          # class 0 = below t
        m = ordinal.fit(X, y, 2, l2=l2)
        out.append({"beta": [float(b) for b in m["beta"]], "theta": [float(x) for x in m["theta"]],
                    "converged": m["converged"]})
    return out


def predict(Z, lv0, lead, model):
    """(n, K-1) P(vis < threshold), for a model dict with "per_threshold" (or the old shared "beta"/"theta")."""
    if "per_threshold" not in model:
        return ordinal.predict_cum(Z, model)
    cols = []
    for t, m in zip(model["thresholds_m"], model["per_threshold"]):
        X = np.column_stack([Z, extra(lv0, lead, t)])
        cols.append(ordinal.predict_cum(X, m)[:, 0])
    return np.maximum.accumulate(np.column_stack(cols), axis=1)
