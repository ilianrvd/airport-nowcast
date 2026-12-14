"""Ordinal logistic model (src/stage2/ordinal.py): recovers known coefficients, curves do not cross."""
import os, sys
import numpy as np
from scipy.special import expit
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src.stage2 import ordinal


def _data(n=20000, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 2))
    beta, theta = np.array([1.5, -0.7]), np.array([-2.0, -0.5, 1.0])
    C = expit(theta[None, :] - (X @ beta)[:, None])
    u = rng.random(n)
    y = (u[:, None] > C).sum(axis=1)
    return X, y, beta, theta


def test_recovers_coefficients():
    X, y, beta, theta = _data()
    m = ordinal.fit(X, y, 4, l2=0.0)
    assert m["converged"]
    assert np.allclose(m["beta"], beta, atol=0.08)
    assert np.allclose(m["theta"], theta, atol=0.08)


def test_cumulative_increasing():
    X, y, _, _ = _data(2000)
    m = ordinal.fit(X, y, 4)
    C = ordinal.predict_cum(X, m)
    assert (np.diff(C, axis=1) >= 0).all()


def test_gradient_matches_numeric():
    from scipy.optimize import check_grad
    X, y, _, _ = _data(500)
    # reuse the internal objective through a tiny wrapper
    import src.stage2.ordinal as o
    captured = {}
    orig = o.minimize
    def spy(f, x0, **kw):
        captured["f"], captured["x0"] = f, x0
        return orig(f, x0, **kw)
    o.minimize = spy
    try:
        o.fit(X, y, 4)
    finally:
        o.minimize = orig
    f = captured["f"]
    x = captured["x0"] + 0.1
    err = check_grad(lambda p: f(p)[0], lambda p: f(p)[1], x)
    assert err < 1e-4
