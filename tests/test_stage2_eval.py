"""Fixed evaluation of stage 2 candidates (tools/stage2_eval.py, docs/stage2-evaluation.md)."""
import datetime as dt
import importlib.util
import os

import numpy as np

_p = os.path.join(os.path.dirname(__file__), "..", "tools", "stage2_eval.py")
_spec = importlib.util.spec_from_file_location("stage2_eval", _p)
E = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(E)

UTC = dt.timezone.utc
ICAOS = ["LBSF", "LBGO"]


def test_isotonic_pav():
    m = E.isotonic_fit([0.0, 0.1, 0.2, 0.3], [0, 1, 0, 1])
    p = E.isotonic_predict(m, [0.0, 0.1, 0.2, 0.3, 0.9, -1.0])
    assert list(p) == [0.0, 0.5, 0.5, 1.0, 1.0, 0.0]
    x = np.random.default_rng(0).random(500)
    y = (np.random.default_rng(1).random(500) < x).astype(float)
    q = E.isotonic_predict(E.isotonic_fit(x, y), np.sort(x))
    assert np.all(np.diff(q) >= 0) and q.min() >= 0 and q.max() <= 1


def test_auc():
    assert E.auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0
    assert E.auc([0.9, 0.8, 0.2, 0.1], [0, 0, 1, 1]) == 0.0
    assert E.auc([0.5, 0.5], [0, 1]) == 0.5
    assert E.auc([0.1, 0.2], [0, 0]) is None


def _rows(n_days=20, cand_good=True):
    """Synthetic: every day one fog night at both airports; the candidate is sharper than the table."""
    rows, truth = [], {}
    rng = np.random.default_rng(5)
    t = dt.datetime(2026, 11, 1, tzinfo=UTC)
    for d in range(n_days):
        for hh in range(0, 24):
            run = t + dt.timedelta(days=d, hours=hh, minutes=12)
            t0 = run.replace(minute=0)
            for icao in ICAOS:
                fog_now = 2 <= hh <= 6
                truth[(icao, t0)] = 500 if fog_now else 9000
                for k in range(1, 13):
                    v = t0 + dt.timedelta(hours=k)
                    fog = 2 <= v.hour <= 6
                    truth[(icao, v)] = 500 if fog else 9000
                    pc = 97 if fog else 2
                    pt = 50 + int(rng.integers(-20, 20)) if fog else 25
                    if not cand_good:
                        pc, pt = pt, pc
                    rows.append({"icao": icao, "run": run.isoformat(), "t0": t0.isoformat(), "valid": v.isoformat(),
                                 "h": round((v - run).total_seconds() / 3600, 2), "v0": truth[(icao, t0)],
                                 "pT1": pt, "pT2": pt, "pC1": pc, "pC2": pc})
    return rows, truth


def test_evaluate_and_verdict_accepts_a_better_candidate():
    rows, truth = _rows()
    sc = E.evaluate(rows, truth, ICAOS)
    r = sc["scores"]["1000|0–3 ч"]
    p = r["5 летища"]
    assert p["event_days"] == 20 and p["bss_cand_vs_table"] > 0.5
    assert p["bss_cand_vs_table_ci"][0] > 0
    assert r["verdict"]["verdict"] == "приет", r["verdict"]
    assert "calibrated_table" in r


def test_verdict_rejects_a_worse_candidate():
    rows, truth = _rows(cand_good=False)
    sc = E.evaluate(rows, truth, ICAOS)
    v = sc["scores"]["1000|0–3 ч"]["verdict"]
    assert v["verdict"] == "не" and any(s.startswith("1:") for s in v["reasons"])


def test_verdict_too_few_days():
    rows, truth = _rows(n_days=6)
    sc = E.evaluate(rows, truth, ICAOS)
    assert sc["scores"]["1000|0–3 ч"]["verdict"]["verdict"] == "малко данни"


def test_report_renders():
    rows, truth = _rows()
    sc = E.evaluate(rows, truth, ICAOS)
    md = E.report_md(sc, ICAOS, {"generated_at": "x", "commit": "abc", "rows": "r", "metar": "m"})
    assert "P(< 1000 m)" in md and "приет" in md


def test_live_needs_three_weeks():
    rows, truth = _rows(n_days=20)
    sc = E.evaluate(rows, truth, ICAOS, stage="live")
    v = sc["scores"]["1000|0–3 ч"]["verdict"]
    assert v["verdict"] == "малко данни" and v["reasons"][0].startswith("сянка 20 дни")
