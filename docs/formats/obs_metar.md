# METAR: `obs/metar_latest.json`

Публикува се в Pages: https://ilianrvd.github.io/airport-nowcast/obs/metar_latest.json

airport-nowcast е собственик на METAR на живо (решение на Илиан от 06.12.2026, `docs/ownership.md` в ilianrvd.github.io). Файлът е за другите проекти. Съдържанието е същото като `obs/metar_latest.json` на nowcasting-public (`docs/formats/obs_metar.md` там), затова четящите сменят само адреса. Добавени са полетата от общия заглавен блок (`schema`, `run`, `cadence_min`).

Личен проект, не е официален продукт на сертифициран доставчик. Контакт: Илиан Манафов, ilianm@mail.bg.

Източник: Aviation Weather Center (AWC, `aviationweather.gov/api/data/metar`), същото изтегляне, което ползва таблицата (`src/fetch/metar.py`). Не се прави отделна заявка. Летища: LBSF, LBBG, LBWN, LBPD, LBGO. METAR и SPECI за последните 3 часа, най-старото първо. Обновява се с всяко пускане (на 30 мин, :12 и :42); Pages връща `Cache-Control: max-age=600`. Код: `tools/obs_metar.py`.

```json
{
  "schema": "airport-nowcast.obs_metar/1.0",
  "generated_at": "2026-12-06T14:13:05Z",
  "source": "awc",
  "run": null,
  "cadence_min": 30,
  "fetched_at": "2026-12-06T14:12:41Z",
  "reports": [
    {"id": "LBSF", "time": "2026-12-06T14:00:00Z", "t": 3, "td": 1,
     "wind_kt": 4, "wind_dir": 110, "vis_m": 10000, "rvr_m": null, "wx": [],
     "cloud_base_ft": 2500, "vv_ft": null,
     "raw": "LBSF 061400Z 11004KT 9999 BKN025 03/01 Q1021 NOSIG"}
  ]
}
```

| Поле | Описание |
|---|---|
| `schema` | `airport-nowcast.obs_metar/1.0`. |
| `generated_at` | Кога е записан файлът (UTC, ISO 8601, `Z`). |
| `source` | `awc`. |
| `run` | `null` (наблюдения, няма моделен рън). |
| `cadence_min` | 30. |
| `fetched_at` | Кога последно е успяло изтеглянето от AWC. При неуспех файлът се публикува пак със съобщенията от кеша (`cache/metar_last.json`, пази се между пусканията с `actions/cache`) и с оригиналните им `time`; `fetched_at` остава старо. Без нови и без кеширани съобщения файлът не се пише. |
| `id` | ICAO код. |
| `time` | Часът на наблюдението от съобщението, UTC. |
| `t`, `td` | °C, цели градуси (както в METAR). `null`, ако липсват. |
| `wind_kt` | Средна скорост в kt (MPS/KMH се превръщат). |
| `wind_dir` | Градуси, откъдето духа; `null` при VRB и при щил (00000KT). |
| `vis_m` | Преобладаваща видимост в метри; CAVOK и 9999 са 10000. |
| `rvr_m` | Най-ниската RVR в метри (`P`/`M` се игнорират), `null`, ако няма. |
| `wx` | Групите на явленията от основната част, както са в съобщението. Без тренд (TEMPO/BECMG) и без `RE…`. |
| `cloud_base_ft` | Основата на най-ниския слой BKN/OVC във футове; `null`, ако няма. |
| `vv_ft` | Вертикална видимост във футове; `null`, ако няма. |
| `raw` | Оригиналното съобщение. |

Всички полета са от самото съобщение (`raw`), със същите правила като в nowcasting-public. Таблицата ползва собствения си по-пълен парсер; този файл не я засяга.

## Преход

fogNowcast и fog-model-bulgaria минават към този адрес с отделни PR-и, а nowcasting-public спира своя `obs/metar_latest.json`. От 06.12.2026 резервата на таблицата при неуспех на AWC е OGIMET, не файлът на nowcasting-public.
