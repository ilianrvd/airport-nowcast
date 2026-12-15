"""Cumulative (ordinal) logistic regression with shared coefficients, numpy + scipy only.

P(y <= k | x) = sigmoid(theta_k - x . beta), k = 0..K-2, theta increasing.
Class k = "visibility below threshold k+1 and not below threshold k" (class 0 = below the lowest threshold).
P(vis < thr_j) = P(y <= j). One model for all thresholds keeps the curves from crossing (decision of 11.12.2026).
"""
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit


def _theta(raw):
    """Unconstrained parameters -> increasing thresholds (first free, then exp increments)."""
    return np.concatenate([[raw[0]], raw[0] + np.cumsum(np.exp(raw[1:]))])


def _cum(X, beta, theta):
    """(n, K-1) matrix of P(y <= k)."""
    return expit(theta[None, :] - (X @ beta)[:, None])


def fit(X, y, n_classes, l2=1e-3, w=None, maxiter=2000):
    """X (n, p) standardized features, y int classes 0..n_classes-1. Returns dict(beta, theta, nll)."""
    n, p = X.shape
    K = n_classes
    w = np.ones(n) if w is None else np.asarray(w, float)
    # initial thresholds from the marginal cumulative frequencies
    cf = np.clip(np.cumsum(np.bincount(y, minlength=K))[:-1] / n, 1e-4, 1 - 1e-4)
    t0 = np.log(cf / (1 - cf))
    raw0 = np.concatenate([[t0[0]], np.log(np.maximum(np.diff(t0), 1e-3))])
    par0 = np.concatenate([np.zeros(p), raw0])
    Y = np.zeros((n, K)); Y[np.arange(n), y] = 1.0

    def f(par):
        beta, raw = par[:p], par[p:]
        th = _theta(raw)
        C = _cum(X, beta, th)                                    # (n, K-1)
        P = np.diff(np.concatenate([np.zeros((n, 1)), C, np.ones((n, 1))], axis=1), axis=1)
        P = np.clip(P, 1e-12, None)
        nll = -(w * np.log(P[np.arange(n), y])).sum() / w.sum() + l2 * (beta ** 2).sum()
        # gradient: d log P_y / d eta, eta_k = theta_k - x.beta
        dC = C * (1 - C)                                          # dC_k / d eta_k
        G = np.zeros((n, K - 1))                                  # d log P_y / d eta_k
        for k in range(K - 1):
            G[:, k] = (Y[:, k] - Y[:, k + 1]) * dC[:, k] / P[np.arange(n), y]
        Gw = (w[:, None] * G) / w.sum()
        # d nll / d eta_k = -G_k;  d eta_k / d beta = -x;  d eta_k / d theta_k = 1
        g_beta = (Gw.sum(axis=1) @ X) + 2 * l2 * beta
        g_th = -Gw.sum(axis=0)
        # chain rule theta(raw): theta_k = raw0 + sum_{j<=k, j>=1} exp(raw_j)
        J = np.zeros((K - 1, K - 1)); J[:, 0] = 1.0
        for k in range(1, K - 1):
            J[k:, k] = np.exp(raw[k])
        g_raw = g_th @ J
        return nll, np.concatenate([g_beta, g_raw])

    res = minimize(f, par0, jac=True, method="L-BFGS-B", options={"maxiter": maxiter})
    return {"beta": res.x[:p], "theta": _theta(res.x[p:]), "nll": float(res.fun), "converged": bool(res.success)}


def predict_cum(X, model):
    """(n, K-1) P(vis < threshold_k) for standardized X."""
    return _cum(X, np.asarray(model["beta"]), np.asarray(model["theta"]))
