"""
Видимост и вероятност за видимост < 2000 / < 1000 m
====================================================
СТОЙНОСТ (точката на летището):
  1. лог-средно на ICON, MOSMIX и IFS (GFS не участва), до 10 km;
     от 03.12.2026 ICON няма VIS (DWD) и MOSMIX заема мястото му; LBGO няма станция →
     средно от ALADIN и IFS (VIS["aladin_icao"], решение на Илиан 03.12.2026);
     LBSF: IFS 2 : ALADIN 1, без MOSMIX (VIS["base_w"], VIS["mosmix_off"],
     13.12.2026 — MOSMIX е градската станция 15614, в архива 06–13.12 не дава < 1000 m);
  2. корекция от METAR в лог-скала, избледнява с τ = 3 ч;
  3. валеж → min(стойност, видимост при валеж по тип и интензивност);
  4. модел за мъгла — само В СВОЯТА ОБЛАСТ (виж по-долу): изместване +2 ч,
     рампа ±1 ч, тегло до 0.9 (0.6 за LBWN/LBBG), METAR ускорява/забавя рампата;
     часовете с DYNAMIC не участват. Ако METAR вече е FG, води METAR.

ВЕРОЯТНОСТ = максимум от явни източници (без сумиране, без изглаждане накрая).
Източникът на максимума → p_src. Суровата вероятност → p_lt1000_raw / p_lt2000_raw,
всички източници → p_cand1000 / p_cand2000.
ВРЕМЕННА КАЛИБРОВКА (10.12.2026, решение на Илиан): смесване с постоянството
  P = w · METAR + (1 − w) · P_сурова, w = exp(−h / τ), τ = VIS["persist_blend"]["tau_h"] = 3 ч,
  METAR = 100 при видимост под прага, иначе 0. Проба 29.10–09.12 (избор до 21.11, проверка след):
  умение спрямо постоянството за < 1000 m на 0.5 / 1 / 2 / 3 ч: −0.58 / −0.23 / −0.15 / +0.03 →
  +0.02 / +0.05 / +0.09 / +0.16. Заменя се от регресията в етап 2.
ВРЕМЕННО (11.12.2026, решение на Илиан, до етап 2): стойността не пренебрегва P(< 1000 m) —
  УМЕР и стойност > 4000 m → стойност − 3000 m; ВИС и стойност > 4500 m → стойност − 4000 m; BR при
  нова стойност 1000–5000 m без валеж (под 1000 m — FG). Вероятностите не се пипат; суровата стойност → vis_m_raw.
  VIS["value_follows_p"] = None изключва.
ТЕНДЕНЦИЯ ПО METAR (само бележка, не влиза в P): T−Td ≤ 1, видимостта пада, вятър ≤ 4 kt →
  fog_trend (в пробата хваща ~40 % от появите на 0.5–2 ч, но мъгла има само в 4–11 % от случаите).
  "околност"  дял на точките 5×5 (ICON + IFS, ~15 km) под прага; само суша;
              не участва в колона с валеж и до 6 ч при METAR ≥ 5 km с BKN/OVC
              на 1000–5000 ft (стратус над летището; 01.12.2026)
              (fr_land ≥ 0.5) с височина ±150 m от летището. За ICON клетка
              с облак до земята (ceiling < 60 m) се брои като под прага.
              От 03.12.2026 ICON е без видимост; от 11.12.2026 ICON клетката пак се брои по тавана
              (< 60 m), VIS["nb_icon_ceiling"] = "mean" (равни тегла с IFS, както до 03.12) или "max";
              None → околността е само от IFS. Случай LBPD 11.12: 11–12 от 16 клетки с таван < 60 m,
              а околността даваше 0 %.
              Таванът при наличен MOSMIX (вариант B, PR #60) е махнат на 06.12.2026: в нощта
              05/06.12 сигналът от IFS в LBSF се оказа верен, а MOSMIX изпусна мъглата.
  "METAR"     100, ако METAR е под прага, избледнява с τ = 3 ч.
  "MOSMIX"    VV10 на DWD = P(видимост < 1000 m) в станцията (само за < 1000 m;
              за < 2000 m идва чрез монотонността). От 03.12.2026.
  "валеж"     70, ако видимостта при валеж в колоната е под прага.
  "мъгла"     модел за мъгла в своята област, сигнал в прозорец ±1 ч (изместен):
              50 (< 2000) / 35 (< 1000); × 0.6 при cf_collapse; × 0.8 при borderline.
  "река"      LBGO с флаг river_regime, без валеж: 25.
  "ww"        ICON-EU ww 45/48 (мъгла) в клетката на летището в часа на колоната (± 30 мин):
              VIS["ww_fog"]["p"] = 30 и за двата прага (решение на Илиан 06.12.2026).
  "стойност"  ИЗКЛЮЧЕН от 11.12.2026 (FOG_PROB["value"] = None): вероятността води, стойността не я
              вдига (беше: стойност под прага → поне 50 %).
  Монотонност: P(< 1000) ≤ P(< 2000).

ОБЛАСТ НА МОДЕЛА ЗА МЪГЛА: няма валеж (флаг precip и METAR), METAR няма
BKN/OVC под 5000 ft (нисък стратус — насищането не е от изстиване).
"""

import math
import datetime as dt

import numpy as np

from .series import at, weighted


def _ln(x):
    return math.log(max(float(x), 50.0))


def _base_vis(models, ts, vmax, w=None, bw=None):
    """Log-mean of the model values; w — contra factors, bw — per-airport base weights (VIS["base_w"])."""
    vals = {}
    for n in ("icon", "mosmix", "aladin", "ifs"):
        if n in models:
            v = at(models[n], "vis", ts)
            if np.isfinite(v):
                vals[n] = _ln(min(v, vmax))
    if not vals:
        return float("nan")
    w, bw = w or {}, bw or {}
    return math.exp(weighted(vals, {n: 0.5 * w.get(n, 1.0) * bw.get(n, 1.0)
                                    for n in ("icon", "mosmix", "aladin", "ifs")}))


def mosmix_series(inp_mosmix, icao):
    """MOSMIX за летището → {"t", "vis", "p1000"}; None без станция или при стара издадена прогноза."""
    a = (inp_mosmix or {}).get("airports", {}).get(icao)
    if not a or a.get("stale") or not a.get("times"):
        return None
    t = np.array([dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() for s in a["times"]])
    f = lambda k: np.array([np.nan if v is None else v for v in a.get(k, [])], dtype=float)
    return {"t": t, "vis": f("vis_m"), "p1000": f("p_lt1000")}


def _ww_fog(ic, ts, cfg):
    """True, if ICON ww at the airport cell is a fog code (45/48) within ± match_min of ts. ww is a code:
    no interpolation; at :30 either neighbouring hour counts."""
    if ic is None or cfg is None or ic.get("ww") is None:
        return False
    t, ww = ic["t"], ic["ww"]
    near = np.isfinite(ww) & (np.abs(t - ts) <= cfg["match_min"] * 60)
    return bool(near.any() and np.isin(ww[near].astype(int), cfg["codes"]).any())


def _contra_factor(h, cC):
    """Тегло (дъно → 1) на модел, който в t0 противоречи на METAR: дъно до hold_h, после линейно до release_h."""
    if h <= cC["hold_h"]:
        return cC["floor"]
    if h >= cC["release_h"]:
        return 1.0
    return cC["floor"] + (1.0 - cC["floor"]) * (h - cC["hold_h"]) / (cC["release_h"] - cC["hold_h"])


def _precip_vis(wx, cfg):
    if not wx:
        return None
    best = None
    for g in wx.split():
        if "VC" in g:
            continue
        inten = 0 if g.startswith("-") else (2 if g.startswith("+") else 1)
        for typ in ("FZRA", "RASN", "SN", "DZ", "RA"):
            if typ in g:
                v = cfg["precip_vis"][typ][inten]
                best = v if best is None else min(best, v)
                break
    return best


def _fog_lookup(fog_ap, ts, shift_h):
    if not fog_ap or not fog_ap.get("hours"):
        return None
    tq = ts - shift_h * 3600
    best = None
    for h in fog_ap["hours"]:
        th = dt.datetime.fromisoformat(h["valid"].replace("Z", "+00:00")).timestamp()
        if abs(th - tq) <= 1800:
            best = h
    return best


def _onset_ts(fog_ap, shift_h):
    on = (fog_ap or {}).get("summary", {}).get("onset")
    if not on:
        return None
    return dt.datetime.fromisoformat(on.replace("Z", "+00:00")).timestamp() + shift_h * 3600


# ---------- околност ----------
def _mask(hsurf, fr_land, elev, cfg):
    return (np.isfinite(hsurf) & (np.abs(hsurf - elev) <= cfg["nb_elev_m"])
            & np.isfinite(fr_land) & (fr_land >= 0.5))


def _row_at(t_axis, mat, ts):
    """Ред (по клетки) от матрица време × клетки, линейно във времето."""
    if mat is None or mat.size == 0:
        return None
    if ts < t_axis[0] or ts > t_axis[-1]:
        return None
    k = int(np.searchsorted(t_axis, ts))
    if k == 0:
        return mat[0]
    a = (ts - t_axis[k - 1]) / (t_axis[k] - t_axis[k - 1])
    return (1 - a) * mat[k - 1] + a * mat[k]


def _nb_fraction(ic_series, ifs_nb, mask, ts, thr, cfg, w=None, per_model=False, ceiling_ref="agl"):
    """Дял (0–1) на точките под прага: ICON и IFS с равни тегла (или w — тегла по модел);
    NaN, ако няма данни. per_model=True връща {"icon": f, "ifs": f} вместо средното."""
    w = w or {}
    fr, names = [], []
    # ICON without visibility (DWD, since 03.12.2026): the cell still counts by its ceiling
    # (cloud to the ground) — VIS["nb_icon_ceiling"] "mean" / "max"; None = ICON out without visibility.
    ceil_mode = cfg.get("nb_icon_ceiling")
    icon_ceil_only = False
    if ic_series is not None and ic_series.get("nb") is not None:
        nb = ic_series["nb"]
        v = _row_at(ic_series["t"], nb["vis"], ts) if nb["vis"].size else None
        c = _row_at(ic_series["t"], nb["ceiling"], ts) if nb["ceiling"].size else None
        if c is not None and ceiling_ref == "msl":    # ceiling над морето → над терена на клетката
            c = c - nb["hsurf"]
        has_v = v is not None and bool((mask & np.isfinite(v)).any())
        if has_v:
            ok = mask & np.isfinite(v)
            low = v < thr
            if c is not None:
                low = low | (np.isfinite(c) & (c < cfg["ceiling_fog_m"]))
            fr.append(float(low[ok].mean())); names.append("icon")
        elif ceil_mode and c is not None:
            ok = mask & np.isfinite(c)
            if ok.any():
                low = c < cfg["ceiling_fog_m"]
                fr.append(float(low[ok].mean())); names.append("icon")
                icon_ceil_only = True
    if ifs_nb is not None:
        v = _row_at(ifs_nb["t"], ifs_nb["vis"], ts)
        if v is not None:
            ok = mask & np.isfinite(v)
            if ok.any():
                fr.append(float((v[ok] < thr).mean())); names.append("ifs")
    if per_model:
        return dict(zip(names, fr))
    if not fr:
        return float("nan")
    if icon_ceil_only and ceil_mode == "max":
        return float(max(fr))
    ws = [w.get(n, 1.0) for n in names]
    return float(np.average(fr, weights=ws)) if sum(ws) > 0 else float(np.mean(fr))


def ifs_nb_series(inp_ifs_nb, icao):
    if not inp_ifs_nb or icao not in inp_ifs_nb.get("airports", {}):
        return None
    a = inp_ifs_nb["airports"][icao]
    t = np.array([dt.datetime.fromisoformat(s).timestamp() for s in inp_ifs_nb["times"]])
    vis = np.array([[np.nan if v is None else v for v in row] for row in a["visibility"]], dtype=float)
    return {"t": t, "vis": vis}


def compute(icao, cols, metars, models, fog_ap, fog_ok, settings, ifs_nb=None, mosmix=None):
    cfg, P = settings.VIS, settings.FOG_PROB
    mos = None if icao in cfg.get("mosmix_off", []) else mosmix_series(mosmix, icao)
    models = dict(models)                # само за видимостта; другите елементи не виждат промените
    if mos is not None:
        models["mosmix"] = mos
    if icao not in cfg.get("aladin_icao", []):   # ALADIN влиза във видимостта само там, където няма MOSMIX
        models.pop("aladin", None)
    vmax = cfg["max_m"]
    bw = cfg.get("base_w", {}).get(icao)   # per-airport model weights for the value (LBSF: IFS 2, MOSMIX 1)
    elev = settings.AIRPORTS[icao]["elev_m"]
    t0 = dt.datetime.fromisoformat(cols[0]["time"]).timestamp()
    m0 = metars[0] if metars else None
    m1 = metars[1] if metars and len(metars) > 1 else None
    flags = (fog_ap or {}).get("flags", {}) or {}
    shift, spread = cfg["fog_shift_h"], cfg["fog_spread_h"]

    # --- област на модела за мъгла
    metar_precip = bool(m0 and any(x in g for g in m0.get("wx", [])
                                   for x in ("RA", "SN", "DZ", "PL", "GR", "GS")))
    metar_low = bool(m0 and any(c["cover"] in ("BKN", "OVC") and c.get("base_ft") is not None
                                and c["base_ft"] < 5000 for c in m0.get("clouds", [])))
    ns = cfg["nb_stratus"]
    m0_cig = min([cl["base_ft"] for cl in (m0 or {}).get("clouds", [])
                  if cl.get("cover") in ("BKN", "OVC") and cl.get("base_ft") is not None] + [10 ** 6])
    m0_vis = (10000 if m0.get("cavok") else m0.get("vis_m")) if m0 else None
    stratus_aloft = bool(m0 and m0.get("vv_ft") is None and m0_vis is not None and m0_vis >= ns["min_vis_m"]
                         and ns["cig_min_ft"] <= m0_cig < ns["cig_max_ft"])
    in_domain = bool(fog_ok and fog_ap and fog_ap.get("hours")
                     and not flags.get("precip") and not metar_precip and not metar_low)
    fog_note = None
    if fog_ok and fog_ap and not in_domain:
        why = [w for w, c in (("валеж в ICON", flags.get("precip")), ("валеж в METAR", metar_precip),
                              ("нисък таван в METAR", metar_low)) if c]
        fog_note = "моделът за мъгла е извън областта си: " + ", ".join(why)

    w_max = cfg["fog_w_max_coast"] if icao in cfg["coastal"] else cfg["fog_w_max"]
    if flags.get("cf_collapse"):          # ICON сваля облачността → честа фалшива мъгла
        w_max *= P["cf_collapse_factor"]
    onset = _onset_ts(fog_ap, shift) if in_domain else None

    # --- маска на околността (обща за ICON и IFS — същите точки)
    ic = models.get("icon")
    mask = None
    if ic is not None and ic.get("nb") is not None:
        mask = _mask(ic["nb"]["hsurf"], ic["nb"]["fr_land"], elev, cfg)
    ifs_s = ifs_nb_series(ifs_nb, icao) if mask is not None else None

    # --- METAR
    v_m = m0.get("vis_m") if m0 else None

    # --- модел, който в t0 противоречи на METAR (дава мъгла, METAR ≥ 5 km), играе с малко тегло
    #     (архив 29.10–15.11: такива сигнали не са дали реална мъгла нито веднъж в следващите 12 ч)
    # Само когато условията НЕ са за мъгла: вятър ≥ wind_min_kt ИЛИ T−Td ≥ dd_min (при тих вятър и T≈Td
    # радиационната мъгла идва при още добра видимост — LBGO 06.11: 6–9 km, вятър 0–3 kt, T−Td 0–1 → верен сигнал).
    cC = cfg.get("contra")
    contra = set()
    dd_c = (m0["temp_c"] - m0["dew_c"]) if (m0 and m0.get("temp_c") is not None
                                            and m0.get("dew_c") is not None) else None
    wind_c = m0.get("wind_kt") if m0 else None
    not_fogprone = bool((wind_c is not None and wind_c >= (cC or {}).get("wind_min_kt", 8))
                        or (dd_c is not None and dd_c >= (cC or {}).get("dd_min", 2.0)))
    if cC and v_m is not None and v_m >= cC["metar_min_m"] and not_fogprone:
        for n in ("icon", "ifs"):
            if n in models:
                pv0 = at(models[n], "vis", t0)
                if np.isfinite(pv0) and pv0 < cC["model_max_m"]:
                    contra.add(n)
        if mask is not None:
            for n, f in _nb_fraction(ic, ifs_s, mask, t0, cC["model_max_m"], cfg, per_model=True,
                                     ceiling_ref=settings.CEILING_REF).items():
                if f >= cC["nb_share"]:
                    contra.add(n)

    def wts(h):
        f = _contra_factor(max(h, 0.0), cC) if contra else 1.0
        return {n: (f if n in contra else 1.0) for n in ("icon", "mosmix", "ifs")}

    base0 = _base_vis(models, t0, vmax, wts(0.0), bw)
    E = (_ln(min(v_m, vmax)) - _ln(base0)) if (v_m and np.isfinite(base0)) else 0.0
    dd = (m0["temp_c"] - m0["dew_c"]) if (m0 and m0.get("temp_c") is not None
                                          and m0.get("dew_c") is not None) else None
    falling = bool(m0 and m1 and m0.get("vis_m") and m1.get("vis_m") and m0["vis_m"] < m1["vis_m"])
    metar_fg = bool(v_m is not None and v_m < 1000)

    # --- предпазители срещу грешка на модела за мъгла (FOG_GUARD)
    G = getattr(settings, "FOG_GUARD", None)
    fog_off = None                       # причина: моделът е извън следата спрямо METAR
    if G and in_domain and m0 and m0.get("temp_c") is not None and m0.get("dew_c") is not None:
        f0 = _fog_lookup(fog_ap, t0, 0.0)
        if f0 and f0.get("t2m") is not None and f0.get("td2m") is not None:
            dT = f0["t2m"] - m0["temp_c"]
            dDD = (f0["t2m"] - f0["td2m"]) - (m0["temp_c"] - m0["dew_c"])
            if dT <= -G["t_cold_k"] or dDD <= -G["dd_low_k"]:
                fog_off = f"модел T {f0['t2m']:.1f}/{f0['td2m']:.1f} срещу METAR {m0['temp_c']}/{m0['dew_c']}"
    clear_hold = bool(G and in_domain and v_m is not None and v_m >= G["clear_m"])

    def fog_blocked(h, nb_pct=None):
        """True → моделът за мъгла не участва в тази колона."""
        if fog_off:
            return True
        if clear_hold and h <= G["hold_h"]:
            return not (nb_pct is not None and nb_pct >= G["support_nb"])
        return False

    # ICON neighbourhood without visibility → ICON by ceiling only (VIS["nb_icon_ceiling"]) or IFS only (table note)
    icon_nb_vis = bool(ic is not None and ic.get("nb") is not None and ic["nb"]["vis"].size
                       and np.isfinite(ic["nb"]["vis"]).any())
    icon_nb_ceil = bool(not icon_nb_vis and cfg.get("nb_icon_ceiling") and ic is not None
                        and ic.get("nb") is not None and ic["nb"]["ceiling"].size
                        and np.isfinite(ic["nb"]["ceiling"]).any())
    nb_ifs_only = bool(mask is not None and ifs_s is not None and not icon_nb_vis and not icon_nb_ceil)
    nb_icon_ceiling_only = bool(mask is not None and icon_nb_ceil)

    # Persistence blend (temporary calibration) and the METAR trend note (note only, not in P)
    pb = cfg.get("persist_blend")
    tn = cfg.get("trend_note")
    fog_trend = bool(tn and dd is not None and dd <= tn["dd_max"] and falling and m0
                     and m0.get("wind_kt") is not None and m0["wind_kt"] <= tn["wind_max_kt"])

    for k, c in enumerate(cols):
        ts = dt.datetime.fromisoformat(c["time"]).timestamp()
        h = (ts - t0) / 3600

        # ===== СТОЙНОСТ =====
        pv = _precip_vis(c.get("wx_vis", c.get("wx")) if c.get("wx_src") != "M" else None, cfg)
        if k == 0 and v_m is not None:
            c["vis_m"], c["vis_src"], c["fog_w"] = int(v_m), "M", 0.0
        else:
            base = _base_vis(models, ts, vmax, wts(h), bw)
            if not np.isfinite(base):
                c["vis_m"], c["vis_src"], c["fog_w"] = None, None, 0.0
            else:
                v = math.exp(_ln(base) + E * math.exp(-h / cfg["tau_h"]))
                src = "К" if abs(E * math.exp(-h / cfg["tau_h"])) > 0.05 else "N"
                w = 0.0
                fr = _fog_lookup(fog_ap, ts, shift) if in_domain else None
                if fr and fog_blocked(h, None if mask is None else 100.0 * _nb_fraction(
                        ic, ifs_s, mask, ts, 1000, cfg, w=wts(h), ceiling_ref=settings.CEILING_REF)):
                    fr = None
                if fr and fr.get("vis_m") is not None and onset is not None and not metar_fg \
                        and fr.get("regime") != "DYNAMIC":
                    ramp = (ts - (onset - spread * 3600)) / (2 * spread * 3600)
                    w = w_max * min(max(ramp, 0.0), 1.0)
                    if dd is not None and h <= 3:
                        if dd <= cfg["metar_dd_fast"] and falling and onset - ts <= 2 * 3600:
                            w = min(w + 0.3, w_max)
                        elif dd >= cfg["metar_dd_slow"]:
                            w *= 0.5
                    if w > 0 and fr["vis_m"] < v:
                        v = math.exp((1 - w) * _ln(v) + w * _ln(min(fr["vis_m"], vmax)))
                        src = "Ф"
                    else:
                        w = 0.0
                if pv is not None and pv < v:
                    v, src = pv, ("Н" if c.get("wx_src") == "Н" else "N")
                v = min(v, vmax)
                c["vis_m"] = int(round(v / 100.0) * 100) if v < 5000 else int(round(v / 1000.0) * 1000)
                c["vis_src"], c["fog_w"] = src, round(w, 2)

        # ===== ВЕРОЯТНОСТ =====
        # Околността не участва:
        # (1) при валеж в колоната (от който и да е източник) — архив 01.11–01.12, околност P ≥ 30:
        #     реално < 1000 m 2.2 % срещу 14 % без валеж; видимостта при валеж — от източника „валеж“;
        # (2) до nb_stratus["hold_h"] ч, ако METAR в t0 е ≥ min_vis_m с BKN/OVC на 1000–5000 ft —
        #     стратусът е над летището, а моделът го сваля до земята (LBGO 01.12: IFS 380–500 m в
        #     околността, облачно без валеж, METAR 9999 BKN023). Архив: 1 от 934 (0.1 %) до 6 ч,
        #     10 % след 6 ч. За калибрирането (docs/plan.md).
        precip_col = any(x in (c.get("wx") or "") for x in ("RA", "SN", "DZ", "PL", "GR", "GS")) \
            or (stratus_aloft and h <= cfg["nb_stratus"]["hold_h"])
        res = {}
        for thr, key in ((2000, "2000"), (1000, "1000")):
            cand = {}
            if v_m is not None:
                cand["METAR"] = (100.0 * math.exp(-h / cfg["tau_h"])) if v_m < thr else 0.0
            if mos is not None and thr == 1000:
                pm = at(mos, "p1000", ts)
                if np.isfinite(pm):
                    cand["MOSMIX"] = pm
            if mask is not None and not precip_col:
                # IFS out of the neighbourhood source of P (temporary, VIS["nb_p_ifs"] = False, see settings)
                f = _nb_fraction(ic, ifs_s if cfg.get("nb_p_ifs", True) else None, mask, ts, thr, cfg,
                                 w=wts(h), ceiling_ref=settings.CEILING_REF)
                if np.isfinite(f):
                    cand["околност"] = 100.0 * f
            if pv is not None and pv < thr:
                cand["валеж"] = P["precip"]
            if in_domain:
                sig = False
                for d in (-spread, 0.0, spread):
                    fr = _fog_lookup(fog_ap, ts + d * 3600, shift)
                    if fr and fr.get("vis_m") is not None and fr["vis_m"] < thr and fr.get("regime") != "DYNAMIC":
                        sig = True
                if sig and fog_off:
                    cand["мъгла"] = min(G["p_offtrack"], P["fog_2000"] if thr == 2000 else P["fog_1000"])
                elif sig and fog_blocked(h, cand.get("околност")):
                    pass
                elif sig:
                    p = P["fog_2000"] if thr == 2000 else P["fog_1000"]
                    if flags.get("cf_collapse"):
                        p *= P["cf_collapse_factor"]
                    if flags.get("borderline") and thr == 1000:
                        p *= P["borderline_factor"]
                    cand["мъгла"] = p
            if k > 0 and _ww_fog(ic, ts, cfg.get("ww_fog")):
                cand["ww"] = float(cfg["ww_fog"]["p"])
            if flags.get("river_regime") and not metar_precip and not flags.get("precip"):
                cand["река"] = P["river"]
            # Source "стойност" switched off 11.12.2026 (Ilian: the probability leads, the value must not
            # set it; archive: value < 1000 m with P raised to 50 % only by this source -> 12 % fog).
            if P.get("value") and k > 0 and c.get("vis_m") is not None and c["vis_m"] < thr:
                cand["стойност"] = P["value"]
            if cand:
                src = max(cand, key=cand.get)
                res[key] = (cand[src], src if cand[src] >= 1 else None, cand)
            else:
                res[key] = (None, None, cand)

        p2, s2, cand2 = res["2000"]
        p1, s1, cand1 = res["1000"]
        if p1 is not None and p2 is not None and p1 > p2:
            p2, s2 = p1, s1
        # raw probabilities (max of the sources) and every source, kept for verification and stage 2
        c["p_lt2000_raw"] = None if p2 is None else round(p2)
        c["p_lt1000_raw"] = None if p1 is None else round(p1)
        c["p_cand2000"] = {n: round(v) for n, v in cand2.items()}
        c["p_cand1000"] = {n: round(v) for n, v in cand1.items()}
        # Temporary calibration (decision of Ilian 10.12.2026): blend with persistence,
        # P = w * METAR + (1 - w) * P_raw, w = exp(-h / tau). See VIS["persist_blend"].
        if pb and k > 0 and v_m is not None:
            w = math.exp(-h / pb["tau_h"])
            if p2 is not None:
                p2 = w * (100.0 if v_m < 2000 else 0.0) + (1 - w) * p2
                s2 = s2 if p2 >= 1 else None
            if p1 is not None:
                p1 = w * (100.0 if v_m < 1000 else 0.0) + (1 - w) * p1
                s1 = s1 if p1 >= 1 else None
            if p1 is not None and p2 is not None and p1 > p2:
                p2, s2 = p1, s1
        # "Now" column = the observation: P is 100 / 0 from the METAR, not the max of the forecast sources
        # (LBBG 12.12 18:42Z: METAR 6000 -RASN, MOSMIX VV10 45 % -> "УМЕР" for fog in the now column).
        if k == 0 and v_m is not None:
            p2, s2 = (100.0, "METAR") if v_m < 2000 else (0.0, None)
            p1, s1 = (100.0, "METAR") if v_m < 1000 else (0.0, None)
        c["p_lt2000"] = None if p2 is None else round(p2)
        c["p_lt1000"] = None if p1 is None else round(p1)
        c["p_src2000"], c["p_src1000"] = s2, s1
        c["fog2000"] = _deg(p2, P)
        c["fog1000"] = _deg(p1, P)

    _value_follows_p(cols, cfg.get("value_follows_p"))
    _consistency(cols)
    return {"fog_in_domain": in_domain, "fog_note": fog_note,
            "fog_offtrack": fog_off, "fog_clear_hold": clear_hold,
            "nb_points": int(mask.sum()) if mask is not None else 0,
            "contra": sorted(contra),
            "nb_ifs_only": nb_ifs_only,
            "nb_icon_ceiling_only": nb_icon_ceiling_only,
            "fog_trend": fog_trend,
            "persist_tau_h": pb["tau_h"] if pb else None,
            "mosmix": None if mos is None else (mosmix or {}).get("airports", {}).get(icao, {}).get("issue")}


def _deg(p, P):
    if p is None:
        return None
    return "ВИС" if p >= P["degree"]["high"] else ("УМЕР" if p >= P["degree"]["mid"] else "НИС")


def _value_follows_p(cols, vf):
    """Temporary (decision of Ilian 11.12.2026, until stage 2): the value must not ignore P(< 1000 m).
    Degree УМЕР (P >= mid) and value > mid_above_m -> value - mid_minus_m; ВИС (P >= high) and value >
    high_above_m -> value - high_minus_m. BR is added when the new value is 1000-5000 m and there is no
    precipitation (below 1000 m FG comes from _consistency). Probabilities are not changed; the raw value -> vis_m_raw. vf = None switches it off."""
    if not vf:
        return
    for k, c in enumerate(cols):
        if k == 0 or c.get("vis_m") is None or c.get("p_lt1000") is None:
            continue
        p, v = c["p_lt1000"], c["vis_m"]
        if p >= vf["high"] and v > vf["high_above_m"]:
            nv = v - vf["high_minus_m"]
        elif vf["mid"] <= p < vf["high"] and v > vf["mid_above_m"]:
            nv = v - vf["mid_minus_m"]
        else:
            continue
        c["vis_m_raw"], c["vis_adj"] = v, "p"
        c["vis_m"] = int(round(nv / 100.0) * 100) if nv < 5000 else int(round(nv / 1000.0) * 1000)
        wx = c.get("wx") or ""
        if 1000 <= c["vis_m"] < 5000 and "BR" not in wx and not any(x in wx for x in ("RA", "SN", "DZ", "FG")):
            c["wx"] = (wx + " BR").strip()


def _consistency(cols):
    """FG при < 1000 m, BR при 1000–5000 m и T−Td ≤ 2, без валеж от METAR."""
    for k, c in enumerate(cols):
        if k == 0 or c.get("wx_src") == "M" or c.get("vis_m") is None:
            continue
        wx = c.get("wx") or ""
        has_precip = any(x in wx for x in ("RA", "SN", "DZ"))
        dd = (c["t_raw"] - c["td_raw"]) if c.get("t_raw") is not None and c.get("td_raw") is not None else None
        add = None
        if c["vis_m"] < 1000 and not has_precip:
            add = "FG" if (c.get("t_raw") is None or c["t_raw"] > 0) else "FZFG"
        elif 1000 <= c["vis_m"] < 5000 and dd is not None and dd <= 2:
            add = "BR"
        if add and add not in wx:
            c["wx"] = (wx + " " + add).strip()
