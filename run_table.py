"""
Стъпка 2: вятър, пориви и T/Td за петте летища
==============================================
Чете cache/latest_inputs.json (от run_fetch.py) и ICON JSON-а, смята
таблицата и записва output/table.json. Печата текстова таблица.

Употреба:  python run_table.py               (всички летища)
           python run_table.py LBSF          (едно летище)
"""

import os, sys, json
import datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config.settings as S
from src.process.series import from_icon, from_openmeteo
from src.process.wind_temp import compute
from src.process.phenomenon import compute as phenomenon, sat_guard
from src.process.phase_cols import compute as phase_cols, apply_phase_to_wx
from src.process.visibility import compute as visibility
from src.process.cloud import compute as cloud
from src.process import fog_scenario as fs
from src.stage2 import shadow_cig, shadow_vis


def _metars(raw_list):
    out = []
    for m in raw_list or []:
        m = dict(m)
        if isinstance(m.get("time"), str):
            m["time"] = dt.datetime.fromisoformat(m["time"])
        out.append(m)
    return out


def load_inputs():
    with open(os.path.join(S.CACHE_DIR, "latest_inputs.json"), encoding="utf-8") as f:
        inp = json.load(f)
    icon = None
    if "icon" in inp:
        with open(os.path.join(S.CACHE_DIR, inp["icon"]["file"]), encoding="utf-8") as f:
            icon = json.load(f)
    return inp, icon


def load_aladin(inp):
    """ALADIN от кеша (само ако е в входните данни и файлът го има), иначе None."""
    ref = (inp or {}).get("aladin")
    if not ref:
        return None
    p = os.path.join(S.CACHE_DIR, ref["file"])
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def build(inp, icon, now, icaos):
    ala = load_aladin(inp)
    nc0, fg0 = inp.get("nowcast") or {}, inp.get("fog") or {}
    res = {"created": now.isoformat(), "inputs_created": inp.get("created"),
           "code_version": os.environ.get("GITHUB_SHA"),   # commit на кода (null при локално пускане)
           "icon_run": icon["run"] if icon else None,
           "meta": {
               "icon_run": icon["run"] if icon else None,
               # true → новият ICON run не се свали навреме (или DWD го няма) и е ползван предишният от кеша
               "icon_fallback": bool(inp.get("icon", {}).get("cache_fallback")),
               "ifs": bool(inp.get("ifs")), "gfs": bool(inp.get("gfs")),
               "aladin": bool(ala), "aladin_run": ala.get("run") if ala else None,
               "nowcast_radar": nc0.get("radar_time"), "nowcast_age_min": nc0.get("age_min"),
               "nowcast_stale": nc0.get("stale", True) if nc0 else True,
               "nowcast_method": nc0.get("method"),
               "mosmix_run": (inp.get("mosmix") or {}).get("run"),
               "fog_init": fg0.get("init"), "fog_stale": fg0.get("stale", True) if fg0 else True,
               "errors": inp.get("errors", {}),
           },
           "airports": {}}
    for icao in icaos:
        models = {}
        if icon:
            models["icon"] = from_icon(icon, icao)
        for k in ("ifs", "gfs"):
            if inp.get(k):
                models[k] = from_openmeteo(inp[k], icao)
        if ala and icao in ala.get("airports", {}):
            models["aladin"] = from_openmeteo(ala, icao)
        metars = _metars(inp.get("metar", {}).get(icao))
        nc = inp.get("nowcast")
        nc_ap = (nc or {}).get("airports", {}).get(icao) if (nc and not nc.get("stale")) else None
        nc_ap, sat_block = sat_guard(metars, nc_ap, now, S)
        a = compute(icao, metars, models, now, S, nowcast_ap=nc_ap)
        cols = [dt.datetime.fromisoformat(x["time"]) for x in a["cols"]]
        ph = phenomenon(metars, nc_ap, nc, models, cols, now, S)
        a["phenomenon_source"] = ph["source"]
        a["sat_block"] = sat_block
        for col, p in zip(a["cols"], ph["cols"]):
            col["wx"], col["wx_src"], col["rate"] = p["wx"], p["src"], p["rate"]
        phase_cols(models, a["cols"], metars, S.AIRPORTS[icao]["elev_m"])
        snow_thr = (S.PHENOMENON["snow_moderate"], S.PHENOMENON["snow_heavy"])
        for col in a["cols"]:
            if col.get("wx_src") != "M":
                # видимостта при валеж засега остава по класа за дъжд (решение 28.11)
                col["wx_vis"] = apply_phase_to_wx(col["wx"], col.get("phase"))
                col["wx"] = apply_phase_to_wx(col["wx"], col.get("phase"), col.get("rate"), snow_thr)
        fog = inp.get("fog")
        fog_ap = (fog or {}).get("airports", {}).get(icao)
        fog_ok = bool(fog and not fog.get("stale") and fog_ap and "error" not in fog_ap)
        a["vis_info"] = visibility(icao, a["cols"], metars, models, fog_ap, fog_ok, S,
                                   ifs_nb=inp.get("ifs_nb"), mosmix=inp.get("mosmix"))
        cloud(a["cols"], metars, models, nc_ap, S)
        # Stage 2 model A in shadow: stored only, the table does not use it (docs/plan.md, 15.12.2026)
        if S.STAGE2_VIS.get("shadow"):
            try:
                a["shadow_vis"] = shadow_vis.compute(icao, metars, models.get("icon"), inp.get("ifs"), a["cols"], S,
                                                     S.STAGE2_VIS["model"], synop=inp.get("synop"))
            except Exception as e:   # never break the table
                a["shadow_vis"] = {"error": f"{type(e).__name__}: {e}"}
        if S.STAGE2_CIG.get("shadow"):
            try:
                a["shadow_cig"] = shadow_cig.compute(icao, metars, models.get("icon"), inp.get("ifs"), a["cols"], S,
                                                     S.STAGE2_CIG["model"])
            except Exception as e:   # never break the table
                a["shadow_cig"] = {"error": f"{type(e).__name__}: {e}"}
        a["fog_model"] = None if not fog_ok else {
            "init": fog.get("init"), "summary": fog_ap.get("summary"), "flags": fog_ap.get("flags")}
        res["airports"][icao] = a
    return res


def print_table(a):
    cols = a["cols"]
    w = 7
    print(f"\n{a['icao']}  t0 {a['t0'][11:16]}Z  модели: {', '.join(a['models'])}"
          f"{'  СТАР METAR' if a['stale_metar'] else ''}")
    if a["metar_raw"]:
        print(f"  {a['metar_raw']}" + (f"  [METAR от {a['metar_source']}]" if a.get("metar_source") != "awc" else ""))
    c = a["correction"]
    print(f"  корекция: ΔS {c['ds']} kt, Δθ {c['dd']}°, ΔT {c['dt']}, ΔTd {c['dtd']}  "
          f"(METAR-и: {c['n_metar']})" + (f"  нулиране от {a['reset_at'][11:16]}Z" if a["reset_at"] else ""))
    print(f"{'':14}" + "".join(f"{x['time'][11:16]:>{w}}" for x in cols))
    print(f"{'':14}" + "".join(f"{x['lead']:>{w}}" for x in cols))

    def row(name, fn):
        print(f"{name:14}" + "".join(f"{fn(x):>{w}}" for x in cols))

    row("Вятър", lambda x: "—" if x["wind_kt"] is None else
        (f"VRB{x['wind_kt']:02d}" if x["wind_dir"] == "VRB" else f"{x['wind_dir']}/{x['wind_kt']:02d}"))
    row("Пориви kt", lambda x: "—" if x["gust_kt"] is None else str(x["gust_kt"]))
    row("T/Td °C", lambda x: "—" if x["t"] is None else f"{x['t']}/{x['td']}")
    row("Източник", lambda x: x["src"])
    row("Видимост m", lambda x: "—" if x.get("vis_m") is None else
        ("10km" if x["vis_m"] >= 10000 else str(x["vis_m"])))
    row("  източник", lambda x: x.get("vis_src") or "")
    row("P(<2000 m)", lambda x: "—" if x.get("p_lt2000") is None else f"{x['p_lt2000']}")
    row("  от", lambda x: (x.get("p_src2000") or "")[:6])
    row("P(<1000 m)", lambda x: "—" if x.get("p_lt1000") is None else f"{x['p_lt1000']}")
    row("  от", lambda x: (x.get("p_src1000") or "")[:6])
    row("Явление", lambda x: x.get("wx") or "—")
    row("  източник", lambda x: x.get("wx_src") or "")
    row("Таван ft", lambda x: x.get("ceiling_txt") or "—")
    row("  източник", lambda x: x.get("cloud_src") or "")
    row("Ниска обл.", lambda x: x.get("low_cloud") or "—")
    row("P(таван<1500)", lambda x: x.get("cig1500") or "—")
    row("P(таван<200)", lambda x: x.get("cig200") or "—")
    row("CB/TCU", lambda x: x.get("cb_tcu") or "—")
    row("Фаза (профил)", lambda x: x.get("phase") or "—")
    row("I ICON °C·m", lambda x: "—" if x.get("I_icon") is None else str(x["I_icon"]))
    row("P(обледяващ)", lambda x: x.get("icing") or "—")
    print(f"  nowcast източник: {a.get('phenomenon_source') or 'няма — само модели'}")
    vi = a.get("vis_info") or {}
    print(f"  околност: {vi.get('nb_points', 0)} точки след маската (суша, ±150 m)"
          + (f"; {vi['fog_note']}" if vi.get("fog_note") else "")
          + ("; само IFS (ICON без видимост)" if vi.get("nb_ifs_only") else "")
          + ("; ICON само по тавана (без видимост)" if vi.get("nb_icon_ceiling_only") else "")
          + ("; рисково по METAR (T−Td ≤ 1, видимостта пада, тихо)" if vi.get("fog_trend") else ""))
    fm = a.get("fog_model")
    if fm:
        s, f = fm.get("summary") or {}, fm.get("flags") or {}
        on = [k for k, v in f.items() if v]
        print(f"  модел за мъгла (init {fm['init'][11:16]}Z): "
              f"{'МЪГЛА ' + (s.get('onset') or '')[11:16] + '–' + (s.get('end') or '')[11:16] + 'Z, мин ' + str(s.get('min_vis_m')) + ' m' if s.get('fog') else 'ясно'}"
              f"{'; флагове: ' + ', '.join(on) if on else ''}")
    else:
        print("  модел за мъгла: не се ползва (няма свеж fog.json)")


def fog_scenarios(res, inp, now):
    """Fog scenario tracking (shadow): never breaks the table."""
    cfg = S.FOG_SCENARIO
    try:
        state = {}
        if os.path.exists(cfg["state_file"]):
            with open(cfg["state_file"], encoding="utf-8") as f:
                state = json.load(f)
        state, closed = fs.update(state, res, inp.get("metar") or {}, now, cfg)
        with open(cfg["state_file"], "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        d = os.path.join(S.ARCHIVE_DIR, f"{now:%Y}", f"{now:%m}", f"{now:%d}")
        os.makedirs(d, exist_ok=True)
        for sc in closed:
            with open(os.path.join(d, f"scenario_{sc['icao']}_{sc['X'][:13].replace(':', '')}.json"),
                      "w", encoding="utf-8") as f:
                json.dump(sc, f, ensure_ascii=False, indent=1)
        out = {"schema": "fog_scenarios/1",
               "generated_at": fs._iso(now),
               "source": "airport-nowcast table.json + METAR (shadow, not shown in the table)",
               "run": res.get("icon_run"),
               "code_version": res.get("code_version"),
               "airports": {icao: fs.summary(sc) | {"path": sc["path"]} for icao, sc in state.get("active", {}).items()},
               "closed_this_run": [fs.summary(sc) for sc in closed]}
        with open(os.path.join(S.OUTPUT_DIR, "scenarios.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        for sc in state.get("active", {}).values():
            print(f"[fog_scenario] {sc['icao']} X={sc['X']} {sc['status']}")
    except Exception as e:  # shadow: report and continue
        print(f"[fog_scenario] error: {type(e).__name__}: {e}")


def main():
    icaos = [a.upper() for a in sys.argv[1:]] or S.ICAO_LIST
    now = dt.datetime.now(dt.timezone.utc)
    inp, icon = load_inputs()
    res = build(inp, icon, now, icaos)
    with open(os.path.join(S.OUTPUT_DIR, "table.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    # Архив на таблицата — за проверката срещу METAR
    import gzip
    d = os.path.join(S.ARCHIVE_DIR, f"{now:%Y}", f"{now:%m}", f"{now:%d}")
    os.makedirs(d, exist_ok=True)
    with gzip.open(os.path.join(d, f"table_{now:%H%M}.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    if icaos == S.ICAO_LIST:
        fog_scenarios(res, inp, now)
    for icao in icaos:
        print_table(res["airports"][icao])


if __name__ == "__main__":
    main()
