"""
airport-nowcast — конфигурация
==============================
Летищен nowcasting за петте международни летища. Експериментален продукт,
не е TAF. Спецификация: claude/летищен-nowcasting-спецификация.md в проекта.
"""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "cache")
ARCHIVE_DIR = os.path.join(BASE_DIR, "archive")
for _d in (CACHE_DIR, ARCHIVE_DIR):
    os.makedirs(_d, exist_ok=True)

# ------------------------------------------------------------
# Летища: ICAO → име, координати (°), височина на прага (m)
# ------------------------------------------------------------
AIRPORTS = {
    # rwy — курс на пистата (истински, °; по-малкият от двата): за компонентата по пистата
    "LBSF": {"name": "София",        "lat": 42.6952, "lon": 23.4064, "elev_m": 531, "rwy": 88},
    "LBBG": {"name": "Бургас",       "lat": 42.5696, "lon": 27.5152, "elev_m": 41,  "rwy": 43},
    "LBWN": {"name": "Варна",        "lat": 43.2321, "lon": 27.8251, "elev_m": 70,  "rwy": 89},
    "LBPD": {"name": "Пловдив",      "lat": 42.0678, "lon": 24.8508, "elev_m": 182, "rwy": 118},
    "LBGO": {"name": "Г. Оряховица", "lat": 43.1514, "lon": 25.7129, "elev_m": 87,  "rwy": 91},
}
ICAO_LIST = list(AIRPORTS)

# Хоризонт на таблицата
HORIZON_H = 12

# ------------------------------------------------------------
# METAR — AWC Data API
# ------------------------------------------------------------
METAR = {
    "url": "https://aviationweather.gov/api/data/metar",
    "hours": 4,          # колко часа назад (до 15.12.2026: 3; 4 → METAR от t0 − 3 ч за модел A в сянка)
    "stale_min": 60,     # METAR по-стар от това → само модели, с флаг
    # Резерва: когато AWC не върне нищо за летище или и вторият опит е по-стар от late_min.
    # 06.12.2026 (Илиан): OGIMET (друг доставчик) вместо obs/metar_latest.json на nowcasting-public,
    # защото airport-nowcast вече е собственик на METAR на живо и nowcasting-public спира своя файл.
    "fallback_url": "https://www.ogimet.com/cgi-bin/getmetar",
    "fallback_timeout": 15,
}

# ------------------------------------------------------------
# nowcasting-public — airports.json (Pages)
# ------------------------------------------------------------
NOWCAST = {
    "url": "https://ilianrvd.github.io/nowcasting-public/embed/data/airports.json",
    "max_age_min": 30,
}

# ------------------------------------------------------------
# Модел за мъгла — fog.json (Pages), веднъж на нощ, init 18Z, 18Z → 06Z
# ------------------------------------------------------------
FOG = {
    "url": "https://ilianrvd.github.io/fog-model-bulgaria/data/fog.json",
    "max_age_h": 14,          # init по-стар от това → не се ползва
}

# ------------------------------------------------------------
# fogNowcast — fog/fog_points.json (Pages, every 15 min). Archive only (decision 29.11.2026):
# predictor for the statistical model of the table; the table does not read it yet.
# ------------------------------------------------------------
FOGNOWCAST = {
    "url": "https://ilianrvd.github.io/fogNowcast/fog/fog_points.json",
    "timeout": 20,
    "max_age_min": 45,        # cadence 15 min; older -> "stale": true (still archived)
}

# ------------------------------------------------------------
# DWD MOSMIX_L — видимост по станции (03.12.2026: ICON-EU вече няма VIS)
# ------------------------------------------------------------
# Станциите са от каталога на MOSMIX (проба PR #51). LBGO няма станция (най-близо Пловдив, 138 km)
# → там видимостта остава от IFS (решение на Илиан, 03.12.2026).
MOSMIX = {
    "url": "https://opendata.dwd.de/weather/local_forecasts/mos/MOSMIX_L/single_stations/{id}/kml/MOSMIX_L_LATEST_{id}.kmz",
    "stations": {
        "LBSF": {"id": "15614", "dist_km": 5.7},
        "LBWN": {"id": "15552", "dist_km": 8.2},
        "LBBG": {"id": "15655", "dist_km": 10.0},
        "LBPD": {"id": "15625", "dist_km": 11.1},
    },
    # Колко часа напред се пазят: таблицата е до +12 ч, но output/mosmix.json го чете и таблицата за LBSF
    # в MultiConvect (12:00 местно до 00:00 след 3 дни, решение на Илиан 03.12.2026) → до +90 ч.
    "hours": 90,
    "timeout": 30,
    "max_age_h": 12,      # издава се на 6 ч (03/09/15/21Z) и излиза ~5 ч по-късно
}

# ------------------------------------------------------------
# Open-Meteo — IFS HRES 9 km и GFS
# ------------------------------------------------------------
OPEN_METEO = {
    "url": "https://api.open-meteo.com/v1/forecast",
    "meta_url": "https://api.open-meteo.com/data/{domain}/static/meta.json",
    "past_hours": 3,
    "forecast_hours": HORIZON_H + 2,
    "models": {
        "ifs": {
            "model": "ecmwf_ifs",
            # прогонът (за водещото време от run-а) — първият отговорил meta.json
            "meta": ["ecmwf_ifs", "ecmwf_ifs025"],
            "hourly": [
                "temperature_2m", "dew_point_2m", "relative_humidity_2m",
                "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
                "visibility", "cloud_cover", "cloud_cover_low",
                "weather_code", "precipitation", "snowfall",
                "boundary_layer_height",   # модел A (етап 2) в сянка
                "cloud_cover_mid", "cloud_cover_high",   # модел A: облачност нощем (16.12.2026)
            ],   # ecmwf_ifs в Open-Meteo не дава вятър по нива → 925/850 от ICON и GFS
        },
        "gfs": {
            "model": "gfs_seamless",
            "meta": ["ncep_gfs013", "ncep_gfs025"],     # seamless = GFS 0.11° (+HRRR в САЩ)
            "hourly": [
                "temperature_2m", "dew_point_2m",
                "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
                "cloud_cover_low", "weather_code", "precipitation",
                "freezing_level_height",
                "categorical_freezing_rain",    # 0/1 — само в архива (флаг на модела за FZRA)
            ] + [f"{v}_{p}hPa" for p in (1000, 950, 925, 900, 850, 800, 700)
                 for v in ("temperature", "relative_humidity", "geopotential_height")]
              + [f"wind_{v}_{p}hPa" for p in (950, 925, 900, 850) for v in ("speed", "direction")],   # 900/950 — за WS (20.11)
        },
    },
}

# ------------------------------------------------------------
# ALADIN (CHMI, Central Europe 2.3 km). Влиза във вятъра (WEIGHTS["wind"]); останалото — в архива
# за сравнение с ICON. Run на 6 ч; в архива се записва веднъж на run, 72 ч напред.
# ------------------------------------------------------------
ALADIN = {
    "model": "chmi_aladin_central_europe_2km",
    "meta_url": "https://api.open-meteo.com/data/chmi_aladin_central_europe_2km/static/meta.json",
    "run_every_h": 6,
    "forecast_hours": 72,
    "cell_selection": "land",      # за LBWN: клетка на суша
    # Околност само за архива: (2R+1)² точки около летището през ~2.3 km (решетката на ALADIN),
    # cell_selection=nearest. Служи да се види дали съседни клетки хващат мъгла, която точката пропуска.
    "nb": {"radius": 1, "step_lat": 0.021, "step_lon": 0.028,
           "hourly": ["visibility", "wind_speed_10m", "cloud_cover_low"],
           "forecast_hours": 24, "timeout": 25},     # 13.11: със 72 ч и 90 s изтичаше всеки път (+90 s към пускането)
    "hourly": [
        "temperature_2m", "dew_point_2m", "relative_humidity_2m",
        "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m",
        "visibility", "cloud_cover", "cloud_cover_low",
        "precipitation", "rain", "snowfall", "showers", "cape", "weather_code",
    ] + [f"{v}_{p}hPa" for p in (1000, 950, 925, 850, 800, 700, 600)
         for v in ("temperature", "relative_humidity", "geopotential_height")]
      + [f"wind_{v}_{p}hPa" for p in (950, 925, 900, 850, 700) for v in ("speed", "direction")],   # 900/950 — за WS (20.11)
}

# ------------------------------------------------------------
# ICON-EU — DWD Open Data (GRIB2)
# ------------------------------------------------------------
ICON_DWD = {
    # От 03.12.2026 новият поток на нативна мрежа (адресите са в src/fetch/icon_native.py);
    # старият път с регулярна мрежа спря след 30.11.2026.
    "base_url": "https://opendata.dwd.de/weather/nwp/v1/m/icon-eu/p/",
    # DWD вече не публикува VIS: полето остава в JSON-а с празни стойности, без сваляне
    "unpublished": ["vis"],
    "run_every_h": 3,
    "max_lag_runs": 4,       # колко стари run-а да пробва
    "cache_fallback_h": 24,  # няма нов пълен run в DWD (или листингът не се чете) → последният от кеша, до 24 ч
                             # (03.12.2026: DWD без 03–15Z; при 9 ч и после при 18 ч таблицата остана без ICON)
    "workers": 8,            # паралелни сваляния
    # Срок за ICON в едно пускане (27.11: бавен DWD → пълното сваляне надхвърли 15-те мин на
    # GitHub и всичко се загуби). Неизтегленото се пази и се допълва в следващото пускане.
    "budget_s": 360,
    "max_tries": 3,          # неуспешен файл се пробва до 3 пъти, после остава празен
    "single_level": [
        "u_10m", "v_10m", "vmax_10m", "t_2m", "td_2m", "vis", "ww",
        "ceiling", "clcl", "clct", "hbas_con", "htop_con", "cape_ml",
        "lpi_con_max", "tot_prec", "rain_gsp", "snow_gsp", "rain_con", "snow_con",
    ],
    "time_invariant": ["hsurf", "fr_land"],
    # Околност за вероятността за видимост: 5×5 клетки (~15 km при 0.0625°)
    "nb_radius": 2,
    # 29.11.2026 (decision 4 of the plan audit): + t_2m, td_2m, u_10m, v_10m, vmax_10m in the
    # neighbourhood, archive only (predictors for stage 2). Same GRIB files, no extra downloads.
    # 06.12.2026 (Илиан): + ww (код 45 = мъгла) в околността, само архив. Същият файл, без ново сваляне.
    "nb_fields": ["vis", "ceiling", "t_2m", "td_2m", "u_10m", "v_10m", "vmax_10m", "ww"],
    # Decimals kept in the neighbourhood (K, m/s): full float32 would add ~85 KB gz per run,
    # 0.01 adds ~25 KB (measured on icon_2026112909). vis/ceiling stay unrounded, as before.
    "nb_round": {"t_2m": 2, "td_2m": 2, "u_10m": 2, "v_10m": 2, "vmax_10m": 2,
                 "qc_ml74": 7, "qi_ml74": 7, "ww": 0},   # kg/kg: 1e-7 = 0.0001 g/kg, far below the fog threshold (~0.04 g/kg)
    # 06.12.2026 (Илиан): облачна вода QC на най-ниското моделно ниво (74, ≈10 m) в точката и
    # околността (nb "qc_ml74") + видимост по Kunkel (формулата на 1D модела) в "derived" и nb.
    # Само архив за етап 2 — таблицата не ги чете. ≈1 файл/стъпка, 15–70 KB.
    "model_level": {"qc": [74], "qi": [74]},   # qi: 06.12 for vis_sw
    "kunkel_from": ("qc", 74),
    # 06.12.2026 (Илиан): втора видимост vis_sw (Stoelinga & Warner + Кошмидер) от ниво 74, само архив
    "sw_from": 74,
    # Регулярната мрежа на ICON-EU (за координатите на околността без сваляне)
    "grid": {"lat0": 29.5, "lon0": -23.5, "d": 0.0625},
    # Профил за фазата (до 600 hPa) + вятър на 925/850/700 hPa
    "pressure_level": {
        "t":      [1000, 950, 925, 900, 850, 800, 700, 600],
        "relhum": [1000, 950, 925, 900, 850, 800, 700, 600],
        "fi":     [1000, 950, 925, 900, 850, 800, 700, 600],
        # 925/850 — за статистиката на вятъра; за WS по ICAO (0–500 m над пистата): 900 — LBSF (~470 m),
        # 950 — останалите летища (~400–540 m над терена)
        "u":      [950, 925, 900, 850, 700],
        "v":      [950, 925, 900, 850, 700],
    },
}

# ICON `ceiling`: над терена ("agl") или над морето ("msl").
# "msl" от 16.11.2026 (одит): архив 01–16.11, ICON срещу METAR при таван < 5000 ft —
# LBSF (hsurf 546 m, n 435): медианна разлика +506 m като "agl", −40 m като "msl"; и другите четири са по-добре с "msl".
# hbas_con / htop_con = −500 означава „няма конвекция“.
CEILING_REF = "msl"

# ------------------------------------------------------------
# Обработка: колони, тегла, корекции
# ------------------------------------------------------------
TIMELINE = {"step_min_0_6": 30, "step_h_6_12": 1, "horizon_h": HORIZON_H}

# Тегла на моделите по елемент (при липса се пренормират)
WEIGHTS = {
    # Вятър (скорост, посока, пориви): от 13.11.2026 ALADIN влиза със 0.4, GFS отпада (тегло 0).
    # ALADIN е най-добрият по скорост/посока в архива и единственият, видял фьона в LBSF (13.11).
    "wind": {"icon": 0.3, "ifs": 0.3, "aladin": 0.4, "gfs": 0.0},
    # Валеж (скорост на валежа) и ниска облачност: както преди (само ICON/IFS/GFS)
    "wx":   {"icon": 0.4, "ifs": 0.4, "gfs": 0.2},
    # 04.12.2026: GFS вън от температурата (уклон +1.6 K за 01.11–04.12, +3.7 K в последната седмица)
    "temp": {"icon": 0.5, "ifs": 0.5, "gfs": 0.0},
    "vis":  {"icon": 0.5, "ifs": 0.5, "gfs": 0.0},
}

CORRECTION = {
    "tau_h": {"wind": 2.5, "temp": 2.5, "gust": 1.5},   # "temp" — само ако няма temp_tau
    # 04.12.2026: τ на корекцията на T по режим (ден/нощ по височината на слънцето; тихо ≤ calm_kt и
    # без BKN/OVC/VV по METAR в t0). Архив 01.11–04.12: MAE 1.12 → 1.05 / 1.19 → 1.12 (четни/нечетни дни).
    "temp_tau": {"day": 6, "night": 10, "calm_clear_night": 12, "calm_kt": 3},
    "metar_weights": [0.8, 0.15, 0.05],   # най-новият първи
    "max_metar_age_h": 2.0,               # по-стари METAR не влизат в грешката
    "speci_jump_dir": 60, "speci_jump_kt": 10, "speci_jump_t": 3,
    # нулиране при смяна на режима (ICON и IFS едновременно, в 2 ч прозорец)
    "reset_window_h": 2, "reset_dir": 60, "reset_dir_min_kt": 6, "reset_kt": 10,
    # Обръщане по пистата (21.11.2026, Илиан): ако моделите дават компонента по пистата с обратен
    # знак спрямо METAR (и двете ≥ flip_min_kt), посоката от METAR не се запазва — от тази колона
    # нататък корекцията на посоката е 0 (скоростта се коригира както досега).
    "dir_flip": {"min_kt": 2},
}

WIND = {"vrb_below_kt": 3, "gust_show_diff_kt": 10,
        # Конвективен порив от nowcasting-public (20.11.2026, опит — оценява се по архива):
        # конвективно ехо ≥ dbz в 3/10 km в прогнозата на nowcast за времето на колоната (≤ lead_max_min)
        # или мълнии в 16 km (за първите ltg_max_min) → порив ≥ max(min_kt, w850_frac × вятър на 850 hPa).
        # w850_frac 0.7: LBSF 18.11 и 19→20.11 — METAR G22–33 при 850 hPa 36–48 kt (отношение ~0.7).
        # Записва се "gust_src": "Н" в колоната.
        "conv_gust": {"lead_max_min": 120, "dbz": 45, "ltg_r16": 1, "ltg_max_min": 30,
                      "min_kt": 25, "w850_frac": 0.7, "match_min": 15, "show_above_kt": 5},
        # Предупреждение за срез на вятъра (WS) — 20.11.2026:
        # • модели: векторна разлика 10 m → 850 hPa ≥ diff_kt (среднопретеглено по моделите с 850 hPa;
        #   само за летищата в model_icao — за останалите 850 hPa е твърде високо над терена).
        #   LBSF, ALADIN 0–9 ч, 01–20.11: при „WS ALL RWY“ в METAR медиана 30 kt, без WS 13 kt;
        #   ≥ 20 kt хваща 26 от 30 часа с WS (103 часа сигнал без WS в METAR).
        # • METAR с WS → задържа се metar_hold_h;
        # • конвекция по nowcast (същото условие като конвективния порив).
        # 20.11 следобед: твърде често (~30% от колоните; тихо на земята, 850 hPa ~20 kt — без WS).
        # + условие вятър на 850 hPa ≥ w850_min_kt: хваща 21 от 30 часа с WS, сигнал без WS 27 ч (беше 104), ~11% от часовете.
        # 20.11 вечер (временно решение): тихо летище (1–2 kt), ICON 850 hPa ~25 kt → лъжлив WS.
        # + вятър на 10 m ≥ sfc_min_kt (прогнозата след корекцията): 19 от 30 часа с WS, без WS 20 ч, ~9%.
        # Да се преразгледа с истинския 900 hPa (тегли се от 20.11).
        # 08.12.2026 (Илиан, временно до калибрирането): + поне min_models модела поотделно с разлика ≥ diff_kt
        # и 850 hPa ≥ w850_min_kt. Повод: LBSF 08.12 15:13Z — WS 26–31 kt цялата нощ (850 hPa ~3100 ft над пистата).
        # Тази вечер условието го изпълняват и ICON, и ALADIN, и GFS → WS остава (docs/plan.md).
        # min_models 1 = старото поведение.
        "ws": {"diff_kt": 20, "w850_min_kt": 25, "sfc_min_kt": 5, "min_models": 2, "model_icao": ["LBSF"],
               "metar_hold_h": 3}}

# Видимост
VIS = {
    "max_m": 10000,
    # Без станция на MOSMIX (03.12.2026): стойността е средно от ALADIN и IFS (по 0.5), решение на Илиан
    # LBSF (13.12.2026): ALADIN вместо MOSMIX — архив 06–13.12, 1–12 ч, < 1000 m (23 часа):
    # IFS 2 : MOSMIX 1 CSI 0.00 (MOSMIX нито веднъж < 1000 m), IFS 2 : ALADIN 1 POD 0.65 / FAR 0.44 / CSI 0.43.
    "aladin_icao": ["LBGO", "LBSF"],
    # MOSMIX does not take part at all (value and P) at these airports: 15614 is the city station (NIMH), fog is rare there.
    "mosmix_off": ["LBSF"],
    # Тегла на моделите в стойността по летище (останалите — по 1). LBSF: IFS 2 : ALADIN 1 (13.12.2026;
    # до 13.12 IFS 2 : MOSMIX 1, решение 06.12.2026).
    "base_w": {"LBSF": {"ifs": 2.0, "aladin": 1.0}},
    "tau_h": 3.0,                       # корекция от METAR (лог-скала)
    # Модел за мъгла като коректор
    "fog_shift_h": 2.0,                 # моделът подранява ~2 ч → кривата се измества напред
    "fog_spread_h": 1.0,                # несигурност на момента ± (рампа 2 × spread)
    "fog_w_max": 0.9,                   # максимално тегло на модела за мъгла
    "fog_w_max_coast": 0.6,             # LBWN, LBBG: морска константа надценява мъглата
    "coastal": ["LBWN", "LBBG"],
    "metar_dd_fast": 1.0,               # T−Td ≤ 1 и падаща видимост → рампата напред
    "metar_dd_slow": 3.0,               # T−Td ≥ 3 → рампата се задържа (първите 3 ч)
    # Видимост при валеж (m), по интензивност: слаб / умерен / силен
    "precip_vis": {"RA": [8000, 5000, 2500], "RASN": [4000, 2000, 1000],
                   "SN": [3000, 1200, 600], "FZRA": [6000, 3000, 1500],
                   "DZ": [5000, 3000, 1500]},
    # ICON ceiling ≈ 0 като сигнал за мъгла (по IMPROVER)
    "ceiling_fog_m": 60,          # ICON ceiling под това = облак до земята
    "nb_elev_m": 150,             # околност: само клетки с височина ±150 m от летището
    # Модел, който в t0 дава мъгла (< model_max_m в точката или ≥ nb_share от околността),
    # докато METAR е ≥ metar_min_m, играе с тегло `floor` до hold_h ч, после линейно до 1 при release_h.
    # Основание: архив 29.10–15.11 — 0% реална мъгла след такова противоречие (ICON/IFS/ALADIN).
    # ОДИТ при прегледа след ~2 седмици (виж документа със състоянието).
    "contra": {"metar_min_m": 5000, "model_max_m": 1000, "nb_share": 0.5,
               "floor": 0.2, "hold_h": 6, "release_h": 12,
               "wind_min_kt": 8, "dd_min": 2.0},   # само при вятър ≥ 8 kt ИЛИ T−Td ≥ 2 °C (не-мъглоопасни условия)
    # METAR ≥ 5 km с BKN/OVC на 1000–5000 ft → околността не участва до hold_h ч (01.12.2026;
    # архив: 1 от 934 реално < 1000 m до 6 ч, 10 % след това). За калибриране.
    "nb_stratus": {"min_vis_m": 5000, "cig_min_ft": 1000, "cig_max_ft": 5000, "hold_h": 6},
    # ICON-EU ww 45/48 (fog / rime fog) at the airport cell -> source "ww" in P(< 1000 / < 2000 m), decision of
    # Ilian 06.12.2026. Archive 29.10-06.12, +3..+14 h, < 1000 m: LBSF POD 0.61 / FAR 0.67 / CSI 0.27 (table with
    # P >= 30: CSI 0.21), LBGO 0.44 / 0.75 / 0.19 (0.13), LBPD 0.86 / 0.91 / 0.09 (0.07). p ~ 1 - FAR in LBSF/LBGO.
    "ww_fog": {"codes": [45, 48], "p": 30, "match_min": 30},
    # ICON neighbourhood without visibility (DWD, since 03.12.2026): the cell still counts by its ceiling
    # (< ceiling_fog_m = cloud to the ground). "mean" = equal weights with IFS, as before 03.12; "max" = ICON
    # can only raise; None = ICON out (IFS only). Decision of Ilian 11.12.2026 (case LBPD 11.12 23-01Z:
    # ceiling < 60 m in 11-12 of 16 cells, neighbourhood 0 %).
    "nb_icon_ceiling": "mean",
    # Temporary, until model A of stage 2 (decision of Ilian 14.12.2026): IFS out of the neighbourhood source of
    # P(< 1000 / < 2000 m), ICON alone. Archive 31.10-14.12 (replay with the current code): the IFS share has a flat
    # reliability (30-60 % of the cells -> 6 % fog, >= 60 % -> 8 %), NNLS weight 0; without IFS Brier for
    # P(< 1000) all airports -0.0006 (95 % CI below 0), LBSF -0.0013; December alone neutral. The value, the
    # "contra" rule and the fog-model guard still use IFS. True = as before.
    "nb_p_ifs": False,
    # Temporary (decision of Ilian 11.12.2026, until stage 2, "simple, not scientific"): the value must not
    # ignore P(< 1000 m). УМЕР (P >= mid) and value > mid_above_m -> value - mid_minus_m (BR); ВИС (P >= high)
    # and value > high_above_m -> value - high_minus_m. Probabilities unchanged. Archive 04-11.12: the value
    # (MOSMIX/IFS) catches 8 % of the hours < 1000 m, P >= 30 catches 27 %. None = off.
    "value_follows_p": {"mid": 30, "mid_above_m": 4000, "mid_minus_m": 3000,
                        "high": 60, "high_above_m": 4500, "high_minus_m": 4000},
    # Temporary calibration (decision of Ilian 10.12.2026): blend P(< 1000 / < 2000 m) with persistence,
    # P = w * METAR + (1 - w) * P_raw, w = exp(-h / tau_h). Archive 29.10-09.12 (tau chosen up to 21.11,
    # checked after): BSS vs persistence for < 1000 m at 0.5 / 1 / 2 / 3 h from -0.58 / -0.23 / -0.15 / +0.03
    # to +0.02 / +0.05 / +0.09 / +0.16. None switches it off. Replaced by the stage 2 regression.
    "persist_blend": {"tau_h": 3.0},
    # METAR trend toward fog -> note in the table only (not in P): T-Td <= dd_max, visibility falling,
    # wind <= wind_max_kt. Archive: catches ~40 % of onsets at 0.5-2 h, but fog follows in only 4-11 %.
    "trend_note": {"dd_max": 1.0, "wind_max_kt": 4},
}

# Облачност
CLOUD = {
    "high_ft": 5000,          # над това само „висока“
    "cap_ft": 6000,           # таван за лог-корекцията (≥ това = „няма нисък таван“)
    "tau_h": 3.0,             # корекция от METAR (LAMP: устойчивостта е силна 2–3 ч)
    "tau_h_collapse": 6.0,    # ICON сваля облачността, а METAR е BKN/OVC → по-бавно
    "collapse_drop": 0.5,     # спад на clcl на ICON за 2 ч
    # METAR количество → % (за корекцията на ниската облачност)
    "cover_pct": {"FEW": 19, "SCT": 44, "BKN": 75, "OVC": 100},
    # % → количество (окти): < 6 нищо, 6–31 FEW, 31–56 SCT, 56–94 BKN, > 94 OVC
    "pct_bins": [(6, None), (31, "FEW"), (56, "SCT"), (94, "BKN"), (101, "OVC")],
    # CB/TCU от ICON: hbas_con / htop_con са над морето (−500 = няма конвекция)
    "conv_ref": "msl", "cb_top_m": 6000, "tcu_top_m": 3000, "cb_cape": 500,
    # P(ceiling < 200 ft) >= fog_factor_200 * P(vis < 1000 m). archive-metar, Oct-Mar 2022-2026: only
    # 21-42 % of METARs with vis < 1000 m report a ceiling < 200 ft (decision of Ilian 10.12.2026).
    "fog_factor_200": 0.3,
    # Temporary calibration (decision of Ilian 10.12.2026): blend with persistence, w = exp(-h / tau).
    # Archive 29.10-10.12 (tau chosen up to 21.11, checked after): BSS vs persistence
    # < 1500 ft at 0.5 / 1 / 2 / 3 h from -0.14 / -0.02 / +0.05 / +0.15 to +0.08 / +0.14 / +0.23 / +0.28;
    # < 200 ft from -2.9 ... -0.8 to +0.02 ... +0.16 (only ~8 airport-days with the event). None = off.
    "persist_blend": {"tau_1500_h": 3.0, "tau_200_h": 15.0},
    # Temporary (decision of Ilian 11.12.2026, until stage 2): the ceiling value follows its probability.
    # P(< 200 ft) < p200_max -> value not below floor_ft; P(< 1500 ft) >= p1500_min -> value at most cap_ft
    # (also instead of "high"). Probabilities unchanged. Case LBPD 11.12 23-01Z: 0 ft at 7 km vis with
    # P(< 200 ft) 29-39 % (ICON cloud base 10-40 m only) -> 200 ft. None = off.
    "value_follows_p": {"p200_max": 50, "floor_ft": 200, "p1500_min": 50, "cap_ft": 1500},
}

# Вероятност за видимост: максимум от явни източници (%), до калибрирането
# Предпазители срещу грешка на модела за мъгла в таблицата (22.11.2026; корекцията на режима е в проекта на модела)
# 1) Модел извън следата: в текущия час T на модела ≥ t_cold_k по-студена от METAR или T−Td ≥ dd_low_k
#    по-малка → до новия прогон моделът не задава видимостта и дава най-много p_offtrack (LBPD 21→22.11:
#    модел 2.7 °C, реално 7–13 °C).
# 2) Без скок от ясно: при видимост в METAR ≥ clear_m моделът сам не дава мъгла в първите hold_h часа,
#    освен при подкрепа от околността ≥ support_nb % (LBGO 20→21.11: „мъгла след час“ цяла нощ при 9999,
#    T−Td 1–2; METAR 01–21.11: ≥ 9000 → < 1000 за 30 мин 1 от 4862).
# Повторение 01–22.11 (998 пускания): P(<1000) ≥ 30 — фалшиви 4165 → 3442 (−17%), реални без загуба (573);
# видимост < 1000 — фалшиви 1739 → 1582. Подкрепа от METAR T−Td ≤ 1 + тих вятър не добавя реални часове.
FOG_GUARD = {"t_cold_k": 3.0, "dd_low_k": 2.0, "p_offtrack": 10,
             "clear_m": 9000, "hold_h": 1.0, "support_nb": 30}

FOG_PROB = {
    "precip": 70,                 # видимост при валеж под прага
    "fog_2000": 50, "fog_1000": 35,   # модел за мъгла в областта си (верификация: ~49 % при 2000 m)
    "cf_collapse_factor": 0.6,    # ICON сваля облачността → фалшива мъгла
    "borderline_factor": 0.8,     # минималната видимост на модела е 900–1100 m (само за < 1000)
    "river": 25,                  # LBGO, речен режим, без валеж — долна граница
    # Was 50: computed value below the threshold -> at least УМЕР. Switched off 11.12.2026 (Ilian: the
    # probability leads, the value follows it; archive 29.10-11.12: P 50-59 % with value < 1000 m -> 12 % fog).
    "value": None,
    "degree": {"high": 60, "mid": 30},   # ВИС ≥ 60 > УМЕР ≥ 30 > НИС
}

# Явление
PHENOMENON = {
    "radar_sources": ["radar_ro", "radar_iabg"],   # тези „виждат“ слабия валеж
    "match_min": 15,             # колона ↔ срок от airports.json (± мин)
    "ts_max_lead_min": 30,       # мълниите важат за сроковете 0 и +30 мин
    # Temporary calibration (decision of Ilian 10.12.2026), archive 29.10-10.12, precipitation CSI:
    # 0.5 h table 0.47 -> METAR 0.71, 1 h 0.47 -> 0.62; 3 h table 0.45 -> table OR METAR 0.50; after 3 h the table wins.
    "dry_hold_h": 1.0,           # METAR without precipitation -> no precipitation up to 1 h (TS/VCTS stay); 0 = off
    "metar_hold_h": 3.0,         # precipitation in METAR held up to 3 h with any source (was 1 h, satellite/model only)
    "metar_ts_hold_h": 1.0,      # TS-only METAR group held up to 1 h with satellite/model (the old rule)
    "dz_hold_h": 2.0,            # DZ от METAR се задържа и при радар (не го вижда)
    # интензивност на дъжда (mm/h, WMO): под rain_min → няма валеж
    "rain_min": 0.1, "rain_moderate": 2.5, "rain_heavy": 7.6,
    # интензитет на снега (mm/h водно съдържание; 28.11.2026): < 1.0 слаб, 1.0–2.5 умерен, > 2.5 силен
    "snow_moderate": 1.0, "snow_heavy": 2.5,
    "conv_share": 0.5,           # дял конвективен валеж в ICON → SH
    "ts_ww": [95, 96, 97, 98, 99],
    # METAR без валеж и без BKN/OVC < 5000 ft → цялото влияние на H40B се маха (валеж, видимост,
    # CB/TCU и порив от ехото); мълниите остават; радарът не се пипа (решение 25.11.2026)
    # Праг (25.11): маха се само слабото ехо; ≥ keep_rate mm/h или конвективно ≥ keep_conv_dbz остава (CB)
    # Ноември, METAR без BKN/OVC < 5000 ft: H40B < 2.5 mm/h → валеж в METAR 0–12 %, 2.5–5 → 27 %, ≥ 5 → 80 %.
    # TREND не участва (решение 26.11: често остава забравен).
    "sat_guard": {"sources": ["h40b"], "low_ft": 5000, "keep_rate": 2.5, "keep_conv_dbz": 35},
}

# Статична поправка по летище и час (B_stat). Празно до калибрирането.
STATIC_BIAS = {}

OUTPUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Фиксирани клетки на ICON (i = индекс по ширина, j = по дължина).
# Попълва се от choose_icon_cells.py; празно → най-близката клетка.
ICON_CELLS_FILE = os.path.join(BASE_DIR, "config", "icon_cells.json")


# SYNOP (22.11.2026): Черни връх — само архив: пориви/WS/фьон в LBSF и проектът за вятъра
# 15614 (16.12.2026): видимостта в града е предиктор на модел A за LBSF (STAGE2_VIS["synop_city"])
SYNOP = {"url": "https://www.ogimet.com/cgi-bin/getsynop", "stations": ["15613", "15614"],   # 15613 — Черни връх (2290 m), 15614 — София НИМХ
         "hours": 4, "timeout": 20}

# MultiConvect (отделен проект) — категории за конвекция около летищата, 0–48 h; само архив (23.11.2026)
MULTICONVECT = {"url": "https://ilianrvd.github.io/multiconvect/airports.json", "timeout": 20,
                "max_age_h": 12}   # рън на 6 ч + ~5 ч закъснение

# Следене на сценария за мъгла — сянка (решение на Илиан 10.12.2026, docs/plan.md, етап 1).
# Замразява пътя до първия червен час (сурова p_lt1000_raw) и го следи по METAR. Не променя таблицата.
FOG_SCENARIO = {
    "p_red": 50,              # % — червен час по суровата P(< 1000 m)
    "lead_h": (2, 12),        # червеният час трябва да е 2–12 ч напред
    "same_event_h": 6,        # ново червено в X ± 6 ч не е нов сценарий
    "kill_window_h": 3,       # отмяна само в последните 3 ч преди X
    "calm_kt": 4.9,           # режим: вятър ≤ 4,9 kt (Илиан, 26.11)
    "ceiling_ft": 3000,       # облак под 3000 ft, който сценарият не очаква (проба 09.12: 5000 ft губи мъгли)
    "consecutive": 2,         # облак/вятър в 2 поредни METAR
    "deficit_tol": 1.5,       # °C над пътя при X − 2…−1 ч и не пада → отклонение
    "late_tol": 1.0,          # °C над пътя, но пада → закъснява, нов час по скоростта на спадане
    "sat_deficit": 1.0,       # °C — близо до насищане
    "sat_wind_kt": 3,
    "signs_vis_m": 5000,      # първи знаци: BR или видимост < 5000 m
    "close_after_h": 3,       # затваря се при мъгла или X + 3 ч
    "early_h": 1,             # мъгла > 1 ч преди X → изпреварва
    "signs_to_fog_h": 1.5,    # BR / < 5000 m → мъгла обикновено след ~1,5 ч (проба 09.12); изпреварва, ако е > 1 ч преди X
    "max_fog_h": 18,          # след началото: следим мъглата до разсейване (2 поредни METAR без мъгла) или 18 ч
    "state_file": os.path.join(CACHE_DIR, "fog_scenarios_state.json"),
}


# Етап 2, модел A за видимост/мъгла: само в сянка (Илиан 15.12.2026). Записва се в table.json
# (airports.<ICAO>.shadow_vis), таблицата не го ползва. Модел: tools/stage2_vis_fit.py върху минали зими.
STAGE2_VIS = {
    "shadow": True,
    "model": os.path.join(BASE_DIR, "config", "model_a_vis.json"),
    # SYNOP station whose visibility is a predictor (16.12.2026, LBSF only); last report <= max age before t0
    "synop_city": {"LBSF": "15614"},
    "synop_max_age_h": 4,
}

# Етап 2, модел за тавана P(< 200 … 3000 ft): само в сянка (Илиан 15.12.2026). Записва се в table.json
# (airports.<ICAO>.shadow_cig), таблицата не го ползва. Модел: tools/stage2_cig_fit.py върху минали зими.
STAGE2_CIG = {
    "shadow": True,
    "model": os.path.join(BASE_DIR, "config", "model_a_cig.json"),
}
