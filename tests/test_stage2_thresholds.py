"""Per-threshold model A (src/stage2/thresholds.py)."""
import numpy as np

from src.stage2 import thresholds as TH


def test_extra_terms():
    e = TH.extra(np.log([600, 3000, 10000]), [0.0, 0.0, 2.0], 1000)
    assert e[:, 0].tolist() == [1, 0, 0]
    assert e[0, 1] == 1 and e[2, 1] == 0
    assert e[1, 2] > 0 > e[0, 2]


def test_fit_predict_monotonic_and_persistence():
    rng = np.random.default_rng(0)
    n = 4000
    lv0 = np.log(rng.choice([300, 800, 1500, 3000, 6000, 10000], n))
    lead = rng.choice([0.5, 3.0], n)
    keep = rng.random(n) < np.exp(-lead / 3)
    vis = np.where(keep, np.exp(lv0), 10000.0)
    Z = rng.normal(size=(n, 2))
    thr = [500, 1000, 5000]
    pt = TH.fit(Z, lv0, lead, vis, thr)
    m = {"thresholds_m": thr, "per_threshold": pt}
    P = TH.predict(Z, lv0, lead, m)
    assert (np.diff(P, axis=1) >= 0).all()
    fog_now = (np.exp(lv0) < 1000) & (lead == 0.5)
    clear_now = (np.exp(lv0) >= 6000) & (lead == 0.5)
    assert P[fog_now, 1].mean() > 0.6 > 0.1 > P[clear_now, 1].mean()
