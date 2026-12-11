"""Fog scenario tracking — shadow (decision of Ilian 10.12.2026, docs/plan.md, stage 1).

When the table first shows a red hour for fog (raw P(< 1000 m) >= p_red, 2-12 h ahead, no fog in
METAR now), the path to that hour (t, td, wind, low cloud per column) is frozen. Every run then
checks the path against METAR: regime -> deficit on the path -> near saturation -> first signs
(BR / vis < 5000 m) -> fog. The table is not changed; output is scenarios.json and an archive.

State between runs: one JSON file (kept in the actions cache like ICON).
"""
import math
import datetime as dt

STEPS = ["regime", "path", "saturation", "signs", "fog"]


def _t(s):
    return s if isinstance(s, dt.datetime) else dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def _iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def deficit(t, td):
    """T - Td; below 0 °C relative to ice (T minus frost point)."""
    if t is None or td is None:
        return None
    if t >= 0:
        return round(t - td, 2)
    e = 6.112 * math.exp(17.62 * td / (243.12 + td))
    lne = math.log(e / 6.112)
    tf = 272.62 * lne / (22.46 - lne)
    return round(t - tf, 2)


def is_fog(m):
    """Fog event: visibility < 1000 m with FG/FZFG (not MIFG/BCFG/PRFG/VCFG)."""
    vis = m.get("vis_m")
    if vis is None or vis >= 1000:
        return False
    for w in m.get("wx") or []:
        w = w.lstrip("+-")
        if w.endswith("FG") and not w.startswith(("MI", "BC", "PR", "VC")):
            return True
    return False


def low_ceiling(m, ft):
    c = m.get("ceiling_ft")
    return c is not None and c < ft


def _obs(m):
    return {"time": _iso(_t(m["time"])), "vis_m": m.get("vis_m"), "wx": list(m.get("wx") or []),
            "t": m.get("temp_c"), "td": m.get("dew_c"), "wind_kt": m.get("wind_kt"),
            "ceiling_ft": m.get("ceiling_ft")}


def find_red(cols, t0, cfg):
    lo, hi = cfg["lead_h"]
    for c in cols:
        if c.get("lead") == "METAR":
            continue
        t = _t(c["time"])
        lead = (t - t0).total_seconds() / 3600
        p = c["p_lt1000_raw"] if "p_lt1000_raw" in c else c.get("p_lt1000")   # raw from 10.12.2026
        if lo <= lead <= hi and (p or 0) >= cfg["p_red"]:
            return t
    return None


def freeze(icao, cols, now, X, cfg):
    path = []
    for c in cols:
        t = _t(c["time"])
        if c.get("lead") == "METAR" or t > X + dt.timedelta(hours=1):
            continue
        tt = c.get("t_raw", c.get("t"))
        td = c.get("td_raw", c.get("td"))
        path.append({"time": _iso(t), "t": tt, "td": td, "deficit": deficit(tt, td),
                     "wind_kt": c.get("wind_kt"), "low_cloud": c.get("low_cloud"),
                     "ceiling_ft": c.get("ceiling_ft"), "p_lt1000_raw": c.get("p_lt1000_raw")})
    return {"icao": icao, "phenomenon": "fog", "id": f"{icao}-{X:%Y%m%dT%H%MZ}",
            "X": _iso(X), "frozen_at": _iso(now), "path": path, "obs": [],
            "steps": {k: None for k in STEPS}, "status": "on_track", "reason": None,
            "eta": None, "deviated_at": None, "onset": None, "closed_at": None, "outcome": None}


def _path_at(sc, t):
    best, bd = None, None
    for p in sc["path"]:
        d = abs((_t(p["time"]) - t).total_seconds())
        if d <= 1800 and (bd is None or d < bd):
            best, bd = p, d
    return best


def _expected_low(p, ft):
    return bool(p) and p.get("low_cloud") in ("BKN", "OVC") and p.get("ceiling_ft") is not None and p["ceiling_ft"] < ft


def evaluate(sc, now, cfg):
    """Update steps/status of an open scenario from its observations. Returns True if it closes."""
    X = _t(sc["X"])
    obs = sorted(sc["obs"], key=lambda o: o["time"])
    if sc.get("onset") is None:
        for o in obs:
            if is_fog(o):
                on = _t(o["time"])
                sc["steps"]["fog"] = o["time"]
                sc["onset"] = o["time"]
                sc["status"] = "early" if on < X - dt.timedelta(hours=cfg["early_h"]) else "verified"
                sc["outcome"] = "fog"
                sc["eta"] = None
                break
    if sc.get("onset") is not None:
        return _fog_life(sc, obs, now, cfg)
    if now >= X + dt.timedelta(hours=cfg["close_after_h"]):
        sc["outcome"] = "no_fog"
        sc["closed_at"] = _iso(now)
        sc["phase"] = "closed"
        if sc["status"] not in ("deviating",):
            sc["status"] = "not_verified"
        return True

    run_cloud = run_wind = 0
    prev = []
    for o in obs:
        t = _t(o["time"])
        tl = (X - t).total_seconds() / 3600
        p = _path_at(sc, t)
        unexpected = low_ceiling(o, cfg["ceiling_ft"]) and not _expected_low(p, cfg["ceiling_ft"])
        windy = o.get("wind_kt") is not None and o["wind_kt"] > cfg["calm_kt"]
        run_cloud = run_cloud + 1 if unexpected else 0
        run_wind = run_wind + 1 if windy else 0
        dm = deficit(o.get("t"), o.get("td"))
        dp = p.get("deficit") if p else None
        older = [q for q in prev if (t - _t(q["time"])).total_seconds() >= 3000]
        d_prev = deficit(older[-1].get("t"), older[-1].get("td")) if older else None

        if sc["steps"]["regime"] is None and not windy and not unexpected:
            sc["steps"]["regime"] = o["time"]
        if sc["deviated_at"] is None and 0 <= tl <= cfg["kill_window_h"]:
            reason = None
            if run_cloud >= cfg["consecutive"]:
                reason = f"облак {o.get('ceiling_ft')} ft"
            elif run_wind >= cfg["consecutive"]:
                reason = f"вятър {o.get('wind_kt')} kt"
            elif (1 <= tl <= 2 and dm is not None and dp is not None and dm - dp > cfg["deficit_tol"]
                  and d_prev is not None and dm >= d_prev):
                reason = f"дефицит {dm:.1f} °C при {dp:.1f} по пътя, не пада"
            if reason:
                sc["deviated_at"], sc["reason"], sc["status"] = o["time"], reason, "deviating"
        if dm is not None and dp is not None and abs(dm - dp) <= cfg["deficit_tol"] and tl <= 4 \
                and sc["steps"]["path"] is None:
            sc["steps"]["path"] = o["time"]
        # saturation and first signs count at any time after the freeze (models are often late)
        if sc["steps"]["saturation"] is None and dm is not None and dm <= cfg["sat_deficit"] \
                and o.get("wind_kt") is not None and o["wind_kt"] <= cfg["sat_wind_kt"]:
            sc["steps"]["saturation"] = o["time"]
        wx = [w.lstrip("+-") for w in o.get("wx") or []]
        if sc["steps"]["signs"] is None and (
                "BR" in wx or (o.get("vis_m") is not None and o["vis_m"] < cfg["signs_vis_m"])):
            sc["steps"]["signs"] = o["time"]
        prev.append(o)

    if sc["status"] == "deviating":
        sc["eta"] = None
        return False
    sc["eta"], sc["status"] = None, "on_track"
    if obs:
        o = obs[-1]
        t = _t(o["time"])
        dm = deficit(o.get("t"), o.get("td"))
        p = _path_at(sc, t)
        dp = p.get("deficit") if p else None
        older = [q for q in obs[:-1] if (t - _t(q["time"])).total_seconds() >= 3000]
        if older and dm is not None and dp is not None and dm - dp > cfg["late_tol"]:
            q = older[-1]
            d0 = deficit(q.get("t"), q.get("td"))
            hours = (t - _t(q["time"])).total_seconds() / 3600
            rate = (d0 - dm) / hours if d0 is not None and hours > 0 else 0
            if rate > 0:
                eta = t + dt.timedelta(hours=min(6.0, max(0.0, (dm - cfg["sat_deficit"]) / rate)))
                if eta > X + dt.timedelta(minutes=30):
                    sc["status"], sc["eta"] = "late", _iso(eta)
    # ahead of the path: first signs (BR / < 5000 m) well before X → fog expected earlier.
    # Saturation alone is only recorded: a 1 °C deficit for hours is common without fog.
    ahead = None
    last = obs[-1] if obs else None
    still = last is not None and ("BR" in [w.lstrip("+-") for w in last.get("wx") or []] or (
        last.get("vis_m") is not None and last["vis_m"] < cfg["signs_vis_m"]))
    if sc["steps"]["signs"] and still:   # only while the signs last
        ahead = _t(sc["steps"]["signs"]) + dt.timedelta(hours=cfg["signs_to_fog_h"])
    if ahead is not None and ahead < X - dt.timedelta(hours=cfg["early_h"]):
        sc["status"], sc["eta"] = "early", _iso(max(ahead, now))
    if now > X and sc["status"] == "on_track":
        sc["status"] = "late"
    return False


def _fog_life(sc, obs, now, cfg):
    """After onset: follow the fog until it lifts (consecutive non-fog METAR) or max_fog_h."""
    on = _t(sc["onset"])
    after = [o for o in obs if _t(o["time"]) >= on]
    vis = [o["vis_m"] for o in after if is_fog(o) and o.get("vis_m") is not None]
    sc["fog_min_vis_m"] = min(vis) if vis else None
    sc["phase"] = "fog"
    run, first = 0, None
    for o in after:
        if is_fog(o):
            run, first = 0, None
            continue
        run += 1
        first = first or o["time"]
        if run >= cfg["consecutive"] and sc.get("fog_end") is None:
            sc["fog_end"] = first
    if sc.get("fog_end") or now >= on + dt.timedelta(hours=cfg["max_fog_h"]):
        sc["phase"] = "closed"
        sc["closed_at"] = _iso(now)
        if sc.get("fog_end"):
            sc["fog_hours"] = round((_t(sc["fog_end"]) - on).total_seconds() / 3600, 1)
        return True
    return False


def table_now(cols, X, now, cfg):
    """What the table says in this run about the frozen event: its red hour now and P(< 1000) around X.
    For the analysis: is the frozen scenario better than simply the latest table?"""
    red = None
    for c in cols or []:
        if c.get("lead") == "METAR":
            continue
        t = _t(c["time"])
        p = c["p_lt1000_raw"] if "p_lt1000_raw" in c else c.get("p_lt1000")
        if t >= now and (t - now).total_seconds() <= cfg["lead_h"][1] * 3600 and (p or 0) >= cfg["p_red"]:
            red = t
            break
    at_x, best, p_max = None, None, None
    for c in cols or []:
        if c.get("lead") == "METAR":
            continue
        t = _t(c["time"])
        d = abs((t - X).total_seconds())
        p = c["p_lt1000_raw"] if "p_lt1000_raw" in c else c.get("p_lt1000")
        if d <= 7200 and p is not None:
            p_max = p if p_max is None else max(p_max, p)
        if d <= 1800 and (best is None or d < best):
            best, at_x = d, c
    return {"red": _iso(red),
            "p_raw_at_x": at_x.get("p_lt1000_raw") if at_x else None,
            "p_at_x": at_x.get("p_lt1000") if at_x else None,
            "p_raw_max_x2h": p_max}


def _log(sc, now, cols=None, cfg=None):
    """One line per run: how the scenario unfolds (for the analysis)."""
    h = sc.setdefault("history", [])
    row = {"at": _iso(now), "status": sc["status"], "phase": sc.get("phase", "before"),
           "eta": sc.get("eta"), "steps_done": sum(1 for k in STEPS if sc["steps"].get(k)),
           "last_obs": sc["obs"][-1]["time"] if sc["obs"] else None}
    if cfg is not None:
        row["table_now"] = table_now(cols, _t(sc["X"]), now, cfg)
    h.append(row)


def summary(sc):
    done = sum(1 for k in STEPS if sc["steps"].get(k))
    return {k: sc[k] for k in ("id", "icao", "phenomenon", "X", "frozen_at", "status", "reason", "eta",
                               "deviated_at", "onset", "closed_at", "outcome", "steps")} | {
        "phase": sc.get("phase", "before"), "fog_end": sc.get("fog_end"), "fog_hours": sc.get("fog_hours"),
        "fog_min_vis_m": sc.get("fog_min_vis_m"),
        "steps_done": done, "steps_total": len(STEPS)}


def update(state, table, metars_by_icao, now, cfg):
    """One run. state: {"active": {icao: scenario}, "last_X": {icao: iso}}.
    Returns (state, closed scenarios)."""
    state = state or {}
    active = state.setdefault("active", {})
    last_x = state.setdefault("last_X", {})
    closed = []
    for icao, ap in (table.get("airports") or {}).items():
        ms = sorted((m for m in metars_by_icao.get(icao) or [] if m.get("time")), key=lambda m: _t(m["time"]))
        sc = active.get(icao)
        if sc:
            seen = {o["time"] for o in sc["obs"]}
            for m in ms:
                o = _obs(m)
                if o["time"] not in seen and _t(o["time"]) >= _t(sc["frozen_at"]) - dt.timedelta(minutes=40):
                    sc["obs"].append(o)
                    seen.add(o["time"])
            done = evaluate(sc, now, cfg)
            _log(sc, now, ap.get("cols"), cfg)
            if done:
                closed.append(sc)
                del active[icao]
            continue
        if not ms or is_fog(ms[-1]):
            continue
        X = find_red(ap.get("cols") or [], now, cfg)
        if X is None:
            continue
        lx = last_x.get(icao)
        if lx and abs((X - _t(lx)).total_seconds()) <= cfg["same_event_h"] * 3600:
            continue
        sc = freeze(icao, ap.get("cols") or [], now, X, cfg)
        sc["obs"] = [_obs(m) for m in ms[-1:]]
        evaluate(sc, now, cfg)
        _log(sc, now, ap.get("cols"), cfg)
        active[icao] = sc
        last_x[icao] = sc["X"]
    return state, closed
