"""
ICON-EU от DWD Open Data — точки за петте летища, кеш по run
=============================================================
От 03.12.2026: новият поток на DWD на нативна мрежа (/weather/nwp/v1/m/icon-eu/), превърнат
с src/fetch/icon_native.py (копие на общия модул от nowcasting-public) в стойности в
центровете на клетките от старата регулярна мрежа 0.0625° — същите клетки и околност
като преди. Старият път с регулярна мрежа спря след 30.11.2026. VIS вече не се публикува:
полето остава в JSON-а с празни стойности (ICON_DWD["unpublished"]).
ICON-EU тръгва на 3 ч и се публикува ~2 ч 40 мин след началото на run-а.
Тегли се само при нов run: всички нужни GRIB файлове се свалят паралелно,
от всеки се взимат петте точки и файлът се изтрива. Свалянето има срок; каквото
не се свали, остава в cache/icon/icon_<YYYYMMDDHH>.partial.json за следващото пускане. Остава малък JSON:
cache/icon/icon_<YYYYMMDDHH>.json, който таблицата чете при всяко пускане.

Акумулираните полета (tot_prec, rain_*, snow_*) остават акумулирани от
началото на run-а — разликата по часове се смята в обработката.
`ceiling`, `hbas_con`, `htop_con` се пазят както идват (вероятно над MSL —
отворена задача); `hsurf` е в същия файл, за да се превърнат после.

Структура на JSON:
{"run": ISO, "steps": [h, …], "valid": [ISO, …],
 "airports": {icao: {"cell": [i, j], "cell_lat", "cell_lon",
                     "hsurf", "fr_land",
                     "sl": {field: [стойност по стъпка]},
                     "pl": {field: {"850": [..], …}},
                     "ml": {field: {"74": [..]}},          # моделни нива (06.12: qc на ниво 74)
                     "derived": {"vis_kunkel": [..],       # видимост по Kunkel от qc (само архив)
                                 "vis_sw": [..]},          # Stoelinga & Warner + Кошмидер (само архив)
                     "nb": {…, "qc_ml74": [[25 клетки] по стъпка], "vis_kunkel": [[..]]}}}}

06.12.2026: QC (облачна вода, kg/kg) на най-ниското моделно ниво 74 (≈10 m над земята) в
точката и околността и изчислена от нея видимост по формулата на 1D модела (Kunkel 1984,
fog-model-bulgaria: VIS = 144.7 · LWC^-0.65, LWC в g/m³, при LWC ≤ 0.005 → 10 km).
Само архив за етап 2 — таблицата не ги чете.
06.12.2026 (Илиан): + qi на ниво 74 и втора видимост vis_sw — затихване от облачна вода
(144.7·C^0.88), лед (327.8·C), дъжд (2.24·C^0.75) и сняг (10.36·C^0.7776) + димка от RH,
VIS = 3.912/β (Кошмидер), таван 1000 m при RH ≥ 98 % и вятър < 2 m/s. DWD няма qr/qs по нива:
дъждът и снегът са от интензитета на валежа (падане 5 и 1 m/s); налягането — от hsurf;
RH — от t_2m/td_2m. В околността без валеж.
"""

import os, re, json, math, time, logging, tempfile
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed

import threading

import numpy as np
import requests

from src.fetch import icon_native as icn

logger = logging.getLogger("fetch.icon_dwd")
_session = requests.Session()
_session.headers["User-Agent"] = "airport-nowcast/0.1"

# Старият път с регулярна мрежа (до 30.11.2026). Остава само за choose_icon_cells.py (стар инструмент).
PREFIX = "icon-eu_europe_regular-lat-lon"


def _fname_ti(run, field):
    return f"{PREFIX}_time-invariant_{run:%Y%m%d%H}_{field.upper()}.grib2.bz2"


def needed_steps(run, now, horizon_h):
    """Стъпките (часове от run-а), които покриват [now − 1 ч, now + horizon]."""
    h0 = (now - dt.timedelta(hours=1) - run).total_seconds() / 3600
    h1 = (now + dt.timedelta(hours=horizon_h) - run).total_seconds() / 3600
    return list(range(max(0, math.floor(h0)), math.ceil(h1) + 1))


def find_run(now, cfg, horizon_h):
    """Най-новият run, за който последната нужна стъпка е публикувана
    и за едно поле на земята, и за едно поле по нива."""
    base = now.replace(minute=0, second=0, microsecond=0)
    base -= dt.timedelta(hours=base.hour % cfg["run_every_h"])
    for k in range(cfg["max_lag_runs"] + 1):
        run = base - dt.timedelta(hours=cfg["run_every_h"] * k)
        steps = needed_steps(run, now, horizon_h)
        last = steps[-1]
        try:
            sl = icn.list_steps("T_2M", run)
            pl = icn.list_steps("T", run, 850)
        except requests.RequestException as e:
            logger.warning(f"листинг {run:%Y%m%d%H}: {e}")
            continue
        if last in sl and last in pl:
            return run, steps
        logger.info(f"run {run:%Y-%m-%d %H}Z не е пълен до стъпка {last} — пробвам предишния")
    return None, None


def _read_grib(path):
    import xarray as xr
    ds = xr.open_dataset(path, engine="cfgrib", backend_kwargs={"indexpath": ""})
    da = ds[list(ds.data_vars)[0]]
    lat = da["latitude"].values.astype(np.float64)
    lon = da["longitude"].values.astype(np.float64)
    data = np.asarray(da.values, dtype=np.float64)
    ds.close()
    if lon.max() > 180:
        lon = np.where(lon > 180, lon - 360, lon)
    return lat, lon, data


class DeadlineExceeded(Exception):
    """Срокът за ICON изтече — файлът не е свален (не се брои за неуспешен опит)."""


def _get(url, deadline=None):
    """Сваля файла; след deadline (time.monotonic()) прекъсва с DeadlineExceeded,
    вкл. по средата на бавно сваляне."""
    if deadline is not None and time.monotonic() > deadline:
        raise DeadlineExceeded(url)
    r = _session.get(url, timeout=(15, 60), stream=True)
    try:
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_content(1 << 16):
            if deadline is not None and time.monotonic() > deadline:
                raise DeadlineExceeded(url)
            buf += chunk
    finally:
        r.close()
    return bytes(buf)


# Тегла нативна мрежа → центровете на клетките (летища + околност). Общи за всички run-ове
# (същата мрежа 62), пазят се в cache/icon/ (в actions/cache).
_weights_dir = [None]
_remaps = {}
_remap_lock = threading.Lock()


def _grid_point(i, j, cfg=None):
    g = (cfg or {}).get("grid") or {"lat0": 29.5, "lon0": -23.5, "d": 0.0625}
    return g["lat0"] + i * g["d"], g["lon0"] + j * g["d"]


def _run_of(url):
    m = re.search(r"/r/(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/", url)
    return dt.datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M").replace(tzinfo=dt.timezone.utc)


def _download_points(url, cells, tmpdir, nb=None, deadline=None):
    """Сваля един GRIB (нативна мрежа), взима стойностите в клетките на старата регулярна мрежа
    (и в околността nb, ако е подадена: {icao: [(i, j), …]})."""
    vals_native, uuid = icn.decode(_get(url, deadline))
    keys = [(ic, c) for ic, c in cells.items()]
    if nb is not None:
        keys += [(ic, c) for ic, lst in nb.items() for c in lst]
    pts = sorted({tuple(c) for _, c in keys})
    with _remap_lock:
        r = _remaps.get(tuple(pts))
        if r is None:
            r = icn.Remap.for_points([_grid_point(*c) for c in pts], _weights_dir[0] or tmpdir)
            _remaps[tuple(pts)] = r
        icn.ensure_weights(r, _run_of(url), uuid, lambda u: _get(u, deadline))
    field = re.search(r"/p/([A-Z0-9_]+)/", url).group(1)
    arr = r.apply(vals_native, field)
    at = {c: k for k, c in enumerate(pts)}

    def val(c):
        v = float(arr[at[tuple(c)]])
        return None if not np.isfinite(v) else v

    vals = {icao: val(c) for icao, c in cells.items()}
    if nb is None:
        return None, None, vals
    nbv = {icao: [val(c) for c in lst] for icao, lst in nb.items()}
    return None, None, vals, nbv


def nearest_cell(lat_axis, lon_axis, lat, lon):
    return int(np.abs(lat_axis - lat).argmin()), int(np.abs(lon_axis - lon).argmin())


def load_cells(airports, cells_file, lat_axis, lon_axis):
    """Фиксираните клетки от config/icon_cells.json; липсващите → най-близката."""
    fixed = {}
    if os.path.exists(cells_file):
        with open(cells_file, encoding="utf-8") as f:
            fixed = json.load(f)
    cells = {}
    for icao, a in airports.items():
        if icao in fixed:
            cells[icao] = tuple(fixed[icao]["cell"])
        else:
            cells[icao] = nearest_cell(lat_axis, lon_axis, a["lat"], a["lon"])
            logger.info(f"{icao}: няма фиксирана клетка — ползвам най-близката {cells[icao]}")
    return cells


def _url(run, cfg, m):
    """URL на файла за липсващ запис m = {"kind", "field", "level", "step"}."""
    if m["kind"] == "ml":
        # model levels (lvt1/150): built here, the shared icon_native module stays untouched
        return (f"{icn.BASE}{m['field'].upper()}/lvt1/150/lv1/{int(m['level'])}/"
                f"r/{icn.run_str(run)}/s/{icn.step_str(m['step'])}.grib2")
    return icn.url(m["field"], run, m["step"], m["level"] if m["kind"] == "pl" else None)


def _ml_nb_key(field, level):
    """Key of a model-level field in the neighbourhood: qc, 74 -> "qc_ml74"."""
    return f"{field}_ml{int(level)}"


def _ml_nb_keys(cfg):
    return [_ml_nb_key(f, l) for f, levs in cfg.get("model_level", {}).items() for l in levs]


# Kunkel (1984), as in fog-model-bulgaria fog_model.lwc_to_visibility
KUNKEL_BETA = 144.7
KUNKEL_EXP = -0.65
KUNKEL_LWC_MIN_G = 0.005      # g/m3; below -> "clear" (10 km)
VIS_MAX_M = 10000.0


def kunkel_vis(qc, t_k, hsurf):
    """Visibility [m] from cloud water qc [kg/kg] at the lowest level. Air density from the
    standard-atmosphere pressure at hsurf and t_2m (K); None when qc is missing."""
    if qc is None:
        return None
    t = t_k if t_k is not None else 273.15
    p = 101325.0 * (1.0 - 2.25577e-5 * float(hsurf or 0.0)) ** 5.25588
    lwc_g = max(float(qc), 0.0) * p / (287.05 * t) * 1000.0
    if lwc_g <= KUNKEL_LWC_MIN_G:
        return VIS_MAX_M
    return round(min(KUNKEL_BETA * lwc_g ** KUNKEL_EXP, VIS_MAX_M), 1)


def add_kunkel_vis(work, cfg):
    """derived.vis_kunkel (point) and nb.vis_kunkel from qc on the level in cfg["kunkel_from"]."""
    src = cfg.get("kunkel_from")
    if not src:
        return work
    f, l = src
    key = _ml_nb_key(f, l)
    for a in work["airports"].values():
        qc = a.get("ml", {}).get(f, {}).get(str(l))
        if qc is None:
            continue
        t2 = a["sl"].get("t_2m") or [None] * len(qc)
        a.setdefault("derived", {})["vis_kunkel"] = [
            kunkel_vis(q, t, a.get("hsurf")) for q, t in zip(qc, t2)]
        nb = a.get("nb", {})
        if key in nb:
            hs = nb.get("hsurf") or []
            out = []
            for k, row in enumerate(nb[key]):
                if row is None:
                    out.append(None)
                    continue
                trow = (nb.get("t_2m") or [None] * len(nb[key]))[k] or [None] * len(row)
                out.append([kunkel_vis(q, t, hs[c] if c < len(hs) else None)
                            for c, (q, t) in enumerate(zip(row, trow))])
            nb["vis_kunkel"] = out
    return work


# ── Stoelinga & Warner (1999) + Koschmieder, algorithm proposed by Ilian 06.12.2026 ──
RD = 287.058
SW_BETA_CLEAN = 0.065         # km-1, clean air
SW_VIS_MIN_M, SW_VIS_MAX_M = 10.0, 50000.0
SW_FOG_RH, SW_FOG_WS, SW_FOG_VIS = 98.0, 2.0, 1000.0    # shallow radiation fog cap
V_RAIN, V_SNOW = 5.0, 1.0     # m/s, fall speeds: precipitation rate -> concentration (no qr/qs in DWD v1)


def _rh(t_k, td_k):
    if t_k is None or td_k is None:
        return None
    es = lambda T: 6.112 * math.exp(17.62 * (T - 273.15) / (243.12 + T - 273.15))
    return min(100.0, 100.0 * es(td_k) / es(t_k))


def _rate_to_conc(rate_mm_h, v_fall):
    """Precipitation rate [mm/h] -> mass concentration [g/m3] for a fall speed [m/s]."""
    if not rate_mm_h or rate_mm_h <= 0:
        return 0.0
    return rate_mm_h / 3600.0 / v_fall * 1000.0


def sw_vis(qc, qi, t_k, td_k, u, v, hsurf, rain_mm_h=0.0, snow_mm_h=0.0):
    """Visibility [m]: extinction of cloud water, cloud ice, rain, snow (Stoelinga & Warner 1999,
    cloud water as Kunkel 1984) + haze from RH, Koschmieder 3.912/beta, cap 1000 m for shallow
    radiation fog (RH >= 98 % and wind < 2 m/s). Pressure from the standard atmosphere at hsurf
    (no PS download), RH from t_2m/td_2m, rain/snow from precipitation rates. None if qc is missing."""
    if qc is None:
        return None
    t = t_k if t_k is not None else 273.15
    p = 101325.0 * (1.0 - 2.25577e-5 * float(hsurf or 0.0)) ** 5.25588
    rho = p / (RD * t)
    c_cw = max(0.0, float(qc)) * rho * 1000.0
    c_ci = max(0.0, float(qi or 0.0)) * rho * 1000.0
    c_rw = _rate_to_conc(rain_mm_h, V_RAIN)
    c_sw = _rate_to_conc(snow_mm_h, V_SNOW)
    beta = (144.7 * c_cw ** 0.88 + 327.8 * c_ci + 2.24 * c_rw ** 0.75 + 10.36 * c_sw ** 0.7776)
    rh = _rh(t_k, td_k)
    haze = SW_BETA_CLEAN
    if rh is not None:
        rhc = min(rh, 99.5)
        if rhc > 70.0:
            haze = SW_BETA_CLEAN * (0.30 / (1.0 - rhc / 100.0)) ** 0.65
    vis = 3.912 / (beta + haze) * 1000.0
    vis = min(max(vis, SW_VIS_MIN_M), SW_VIS_MAX_M)
    if rh is not None and rh >= SW_FOG_RH and u is not None and v is not None \
            and math.hypot(u, v) < SW_FOG_WS:
        vis = min(vis, SW_FOG_VIS)
    return round(vis, 1)


def _rates(acc_lists, steps):
    """Hourly rates [mm/h] from accumulated fields (sum of the lists), interval ending at each step;
    the first step uses the following interval."""
    n = len(steps)
    tot = []
    for k in range(n):
        vals = [l[k] for l in acc_lists if l is not None and k < len(l)]
        tot.append(None if not vals or any(x is None for x in vals) else sum(vals))
    out = [None] * n
    for k in range(1, n):
        if tot[k] is not None and tot[k - 1] is not None and steps[k] > steps[k - 1]:
            out[k] = max(0.0, (tot[k] - tot[k - 1]) / (steps[k] - steps[k - 1]))
    if n > 1:
        out[0] = out[1]
    return [x or 0.0 for x in out]


def add_sw_vis(work, cfg):
    """derived.vis_sw (point, with rain/snow rates) and nb.vis_sw (neighbourhood, without
    precipitation: the nb has no precipitation fields)."""
    src = cfg.get("sw_from")
    if not src:
        return work
    lev = str(src)
    steps = work.get("steps", [])
    for a in work["airports"].values():
        ml = a.get("ml", {})
        qc = ml.get("qc", {}).get(lev)
        if qc is None:
            continue
        n = len(qc)
        qi = ml.get("qi", {}).get(lev) or [None] * n
        sl = a["sl"]
        g = lambda f: sl.get(f) or [None] * n
        rain = _rates([sl.get("rain_gsp"), sl.get("rain_con")], steps) if len(steps) == n else [0.0] * n
        snow = _rates([sl.get("snow_gsp"), sl.get("snow_con")], steps) if len(steps) == n else [0.0] * n
        a.setdefault("derived", {})["vis_sw"] = [
            sw_vis(qc[k], qi[k], g("t_2m")[k], g("td_2m")[k], g("u_10m")[k], g("v_10m")[k],
                   a.get("hsurf"), rain[k], snow[k]) for k in range(n)]
        nb = a.get("nb", {})
        kc, ki = _ml_nb_key("qc", src), _ml_nb_key("qi", src)
        if kc in nb:
            hs = nb.get("hsurf") or []
            out = []
            for k, row in enumerate(nb[kc]):
                if row is None:
                    out.append(None)
                    continue
                def cell(f, c):
                    r = (nb.get(f) or [None] * len(nb[kc]))[k]
                    return r[c] if r and c < len(r) else None
                out.append([sw_vis(row[c], cell(ki, c), cell("t_2m", c), cell("td_2m", c),
                                   cell("u_10m", c), cell("v_10m", c), hs[c] if c < len(hs) else None)
                            for c in range(len(row))])
            nb["vis_sw"] = out
    return work


def _step_entries(steps, cfg):
    """Записите (файловете) за стъпките steps, подредени по стъпка."""
    out = []
    skip = set(cfg.get("unpublished", []))          # полета, които DWD вече не публикува (vis)
    for s in steps:
        for f in cfg["single_level"]:
            if f in skip:
                continue
            out.append({"kind": "sl", "field": f, "level": None, "step": s, "tries": 0})
        for f, levs in cfg["pressure_level"].items():
            for l in levs:
                out.append({"kind": "pl", "field": f, "level": l, "step": s, "tries": 0})
        for f, levs in cfg.get("model_level", {}).items():
            for l in levs:
                out.append({"kind": "ml", "field": f, "level": l, "step": s, "tries": 0})
    return out


def _usable(cached, airports, cfg):
    """Кешът е в текущия формат: околност, същите летища, същите полета и нива."""
    ap = cached.get("airports", {})
    # every nb field present (29.11: new nb fields -> a cached run without them is fetched again)
    nb_keys = list(cfg.get("nb_fields", [])) + _ml_nb_keys(cfg)
    has_nb = all("nb" in a and all(f in a["nb"] for f in nb_keys) for a in ap.values())
    a0 = next(iter(ap.values()), {})
    same_fields = all(str(l) in a0.get("pl", {}).get(f, {})
                      for f, levs in cfg["pressure_level"].items() for l in levs)
    same_fields = same_fields and all(str(l) in a0.get("ml", {}).get(f, {})
                                      for f, levs in cfg.get("model_level", {}).items() for l in levs)
    return (has_nb or not nb_keys) and set(ap) == set(airports) and same_fields


def _load(path, airports, cfg):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            cached = json.load(f)
    except (OSError, ValueError) as e:
        logger.warning(f"{os.path.basename(path)}: не се чете ({e}) — тегли се наново")
        return None
    if not _usable(cached, airports, cfg):          # нови полета/нива или стар формат → наново
        return None
    cached.setdefault("missing", [])
    return cached


def _skeleton(run, airports, cfg, cells_file, deadline):
    """Нов прогон без стъпки: клетките, hsurf и fr_land (от нативната мрежа, в клетките на
    старата регулярна мрежа)."""
    g = cfg.get("grid") or {"lat0": 29.5, "lon0": -23.5, "d": 0.0625}
    lat_ax = g["lat0"] + g["d"] * np.arange(657)       # старата мрежа на ICON-EU: 657 × 1377
    lon_ax = g["lon0"] + g["d"] * np.arange(1377)
    cells = load_cells(airports, cells_file, lat_ax, lon_ax)
    R = cfg.get("nb_radius", 2)
    nbc = {ic: [(i + di, j + dj) for di in range(-R, R + 1) for dj in range(-R, R + 1)]
           for ic, (i, j) in cells.items()}
    with tempfile.TemporaryDirectory() as tmp:
        hs, hs_nb = _download_points(icn.url("HSURF", run, 0), cells, tmp, nbc, deadline)[2:]
        frl, frl_nb = _download_points(icn.url("FR_LAND", run, 0), cells, tmp, nbc, deadline)[2:]
    hsurf, hsurf_nb = hs, hs_nb
    nb_fields = cfg.get("nb_fields", [])
    res = {ic: {"cell": list(cells[ic]),
                "cell_lat": round(float(lat_ax[cells[ic][0]]), 6),
                "cell_lon": round(float(lon_ax[cells[ic][1]]), 6),
                "hsurf": hsurf[ic],
                "fr_land": frl[ic],
                "sl": {f: [] for f in cfg["single_level"]},
                "pl": {f: {str(l): [] for l in levs} for f, levs in cfg["pressure_level"].items()},
                "ml": {f: {str(l): [] for l in levs} for f, levs in cfg.get("model_level", {}).items()},
                # Околност R×R: координати, маска (hsurf, fr_land) и полетата nb_fields
                "nb": {"cells": [list(c) for c in nbc[ic]],
                       "lat": [round(float(lat_ax[c[0]]), 6) for c in nbc[ic]],
                       "lon": [round(float(lon_ax[c[1]]), 6) for c in nbc[ic]],
                       "hsurf": hsurf_nb[ic],
                       "fr_land": frl_nb[ic],
                       **{f: [] for f in nb_fields},
                       **{k: [] for k in _ml_nb_keys(cfg)}}}
           for ic in airports}
    return {"run": run.isoformat(), "steps": [], "valid": [], "failed_files": 0,
            "missing": [], "airports": res}


def _add_steps(work, run, steps, cfg):
    """Добавя в края стъпките от steps, които липсват (празни + записи в missing).
    Липсващи файлове за стъпки преди steps[0] вече не са нужни — отпадат."""
    old = work["steps"]
    new = [s for s in steps if not old or s > old[-1]]
    for a in work["airports"].values():
        for f in a["sl"]:
            a["sl"][f] += [None] * len(new)
        for levs in a["pl"].values():
            for l in levs:
                levs[l] += [None] * len(new)
        for levs in a.get("ml", {}).values():
            for l in levs:
                levs[l] += [None] * len(new)
        for f in list(cfg.get("nb_fields", [])) + _ml_nb_keys(cfg):
            a["nb"][f] += [None] * len(new)
    work["steps"] = old + new
    work["valid"] = [(run + dt.timedelta(hours=s)).isoformat() for s in work["steps"]]
    work["missing"] = [m for m in work["missing"] if m["step"] >= steps[0]] + _step_entries(new, cfg)
    return new


def _fetch_missing(work, run, cfg, deadline):
    """Сваля файловете от work["missing"] паралелно до срока. Неуспешен файл се пробва до
    max_tries пъти: при HTTP грешка — веднага в същото пускане (ако има време), при грешка
    на мрежата — в следващото. После остава None и се брои във failed_files.
    Неизтеглените заради срока остават в missing."""
    res = work["airports"]
    idx = {s: k for k, s in enumerate(work["steps"])}
    cells = {ic: tuple(a["cell"]) for ic, a in res.items()}
    nbc = {ic: [tuple(c) for c in a["nb"]["cells"]] for ic, a in res.items()}
    nb_fields = cfg.get("nb_fields", [])
    nb_round = cfg.get("nb_round", {})
    max_tries = cfg.get("max_tries", 3)
    todo, timed_out = work["missing"], []

    with tempfile.TemporaryDirectory() as tmp:
        while todo:
            retry = []
            with ThreadPoolExecutor(max_workers=cfg["workers"]) as ex:
                futs = {ex.submit(_download_points, _url(run, cfg, m), cells, tmp,
                                  nbc if ((m["kind"] == "sl" and m["field"] in nb_fields)
                                          or m["kind"] == "ml") else None,
                                  deadline): m for m in todo}
                for fut in as_completed(futs):
                    m = futs[fut]
                    try:
                        out_ = fut.result()
                    except DeadlineExceeded:
                        timed_out.append(m)
                        continue
                    except Exception as e:
                        m = dict(m, tries=m.get("tries", 0) + 1)
                        logger.debug(f"{os.path.basename(_url(run, cfg, m))} (опит {m['tries']}): {e}")
                        if m["tries"] >= max_tries:
                            work["failed_files"] = work.get("failed_files", 0) + 1
                        elif isinstance(e, requests.HTTPError):
                            retry.append(m)          # отговор от DWD (напр. 404) — веднага отново
                        else:
                            timed_out.append(m)      # мрежа/изчакване (бавен DWD) — в следващото пускане
                        continue
                    k, vals = idx[m["step"]], out_[2]
                    if len(out_) == 4:
                        nbk = _ml_nb_key(m["field"], m["level"]) if m["kind"] == "ml" else m["field"]
                        nd = nb_round.get(nbk)
                        for ic, lst in out_[3].items():
                            if nd is not None:
                                lst = [None if v is None else round(v, nd) for v in lst]
                            res[ic]["nb"][nbk][k] = lst
                    for ic, v in vals.items():
                        if m["kind"] == "sl":
                            res[ic]["sl"][m["field"]][k] = v
                        elif m["kind"] == "ml":
                            res[ic]["ml"][m["field"]][str(m["level"])][k] = v
                        else:
                            res[ic]["pl"][m["field"]][str(m["level"])][k] = v
            if deadline is not None and time.monotonic() > deadline:
                timed_out += retry               # повторните опити — в следващото пускане
                break
            todo = retry

    order = {s: k for k, s in enumerate(work["steps"])}
    work["missing"] = sorted(timed_out, key=lambda m: order.get(m["step"], 0))
    return work


def _write(path, data):
    data["fetched"] = dt.datetime.now(dt.timezone.utc).isoformat()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _cache_fallback(now, cfg, cache_dir):
    """Последният пълен прогон в кеша, ако не е по-стар от cache_fallback_h. Ползва се,
    когато DWD няма нов пълен run или листингът не се чете (26.11, 12:12Z) и когато новият
    run не се свали в срока (27.11, 03:12Z и 03:42Z — бавен DWD). Частичните файлове
    (*.partial.json) не се ползват."""
    max_h = cfg.get("cache_fallback_h", 0)
    d = os.path.join(cache_dir, "icon")
    best = None
    for fn in os.listdir(d) if os.path.isdir(d) else []:
        mm = re.match(r"^icon_(\d{10})\.json$", fn)
        if not mm:
            continue
        run = dt.datetime.strptime(mm.group(1), "%Y%m%d%H").replace(tzinfo=dt.timezone.utc)
        if (now - run).total_seconds() <= max_h * 3600 and (best is None or run > best[0]):
            best = (run, os.path.join(d, fn))
    if not best:
        return None
    with open(best[1], encoding="utf-8") as f:
        cached = json.load(f)
    cached["cache_fallback"] = True
    logger.warning(f"ICON: ползвам {best[0]:%Y-%m-%d %H}Z от кеша")
    return best[1], cached


def fetch_icon(now, airports, cfg, horizon_h, cache_dir, cells_file, deadline=None):
    """Връща (път до JSON, dict). Ако run-ът вече е в кеша — само го чете.

    icon_<run>.json съдържа само пълни данни. Каквото не се свали до срока (deadline,
    time.monotonic()), се пази в icon_<run>.partial.json и следващото пускане тегли само
    липсващите файлове. Докато новите данни не са пълни, се ползва пълният файл за
    същия run (по-късите стъпки), а ако го няма — предишният пълен прогон от кеша."""
    d = os.path.join(cache_dir, "icon")
    os.makedirs(d, exist_ok=True)
    _weights_dir[0] = d
    run, steps = find_run(now, cfg, horizon_h)
    if run is None:
        logger.warning("ICON: няма нов пълен run в DWD")
        fb = _cache_fallback(now, cfg, cache_dir)
        if fb:
            return fb
        raise RuntimeError("ICON-EU: няма пълен run в последните run-ове")
    main_path = os.path.join(d, f"icon_{run:%Y%m%d%H}.json")
    part_path = os.path.join(d, f"icon_{run:%Y%m%d%H}.partial.json")
    main = _load(main_path, airports, cfg)
    part = _load(part_path, airports, cfg)
    if main is not None and part is None and all(s in main["steps"] for s in steps):
        logger.info(f"ICON {run:%Y-%m-%d %H}Z от кеша")
        return main_path, main

    work = part if part is not None else (json.loads(json.dumps(main)) if main is not None else None)
    try:
        if work is None:
            work = _skeleton(run, airports, cfg, cells_file, deadline)
            src = "нов"
        else:
            src = "продължение" if part is not None else "от кеша +"
        _add_steps(work, run, steps, cfg)
        n = len(work["missing"])
        if n:
            logger.info(f"ICON {run:%Y-%m-%d %H}Z ({src}): {n} файла, стъпки {steps[0]}–{steps[-1]}")
            _fetch_missing(work, run, cfg, deadline)
    except Exception as e:                        # неизменните полета не се свалиха (вкл. срокът)
        logger.warning(f"ICON {run:%Y-%m-%d %H}Z: {type(e).__name__}: {e}")
        if work is None or not work.get("airports"):
            work = None

    if work is not None and not work["missing"]:
        if work.get("failed_files"):
            logger.warning(f"ICON: {work['failed_files']} файла не се свалиха след "
                           f"{cfg.get('max_tries', 3)} опита (полето липсва или мрежа)")
        work.pop("missing", None)
        add_kunkel_vis(work, cfg)
        add_sw_vis(work, cfg)
        _write(main_path, work)
        if os.path.exists(part_path):
            os.remove(part_path)
        return main_path, work

    if work is not None:
        _write(part_path, work)
        logger.warning(f"ICON {run:%Y-%m-%d %H}Z: срокът изтече, остават {len(work['missing'])} "
                       f"файла — продължава в следващото пускане")
    if main is not None:
        logger.warning(f"ICON {run:%Y-%m-%d %H}Z: ползвам кешираните стъпки {main['steps'][0]}–"
                       f"{main['steps'][-1]} без новите")
        main["pending_steps"] = True
        return main_path, main
    fb = _cache_fallback(now, cfg, cache_dir)
    if fb:
        return fb
    if work is not None:                          # няма нищо по-добро — частичните данни
        logger.warning("ICON: няма пълен прогон в кеша — ползвам частичния")
        work["partial"] = True
        return part_path, work
    raise RuntimeError(f"ICON-EU {run:%Y-%m-%d %H}Z: не се свали, а в кеша няма прогон")
