# mosmix.json

Публикува се при всяко пускане на `https://ilianrvd.github.io/airport-nowcast/mosmix.json`. Източник: DWD MOSMIX_L (статистическа прогноза на DWD върху ICON и ECMWF/IFS) за станциите при летищата. Собственик: airport-nowcast. Чете го MultiConvect за видимостта в таблицата за LBSF (решение на Илиан, 03.12.2026).

```json
{
  "schema": "airport-nowcast.mosmix/1.0",
  "generated_at": "2026-12-03T21:00:00+00:00",
  "source": "DWD MOSMIX_L (opendata.dwd.de)",
  "run": "2026-12-03T15:00:00Z",
  "airports": {
    "LBSF": {
      "station": "15614", "dist_km": 5.7,
      "issue": "2026-12-03T15:00:00Z", "models": ["ICON", "ECMWF/IFS"], "stale": false,
      "times": ["2026-12-03T20:00:00Z", "..."],
      "vis_m": [3400, "..."], "p_lt1000": [17, "..."], "p_fog_1h": [0, "..."],
      "t2m": [-5.1, "..."], "td2m": [-6.3, "..."]
    }
  }
}
```

- Летища: LBSF, LBWN, LBBG, LBPD. LBGO няма станция на MOSMIX.
- `times`: валидно време UTC, на час, от 12 ч назад (не по-рано от издаването) до +90 ч от пускането.
- `vis_m` (m, VV), `p_lt1000` (%, VV10 = P(видимост < 1000 m)), `p_fog_1h` (%, wwM = вероятност за мъгла през последния час), `t2m`, `td2m` (°C). `null` = няма стойност.
- `run` / `issue`: IssueTime на MOSMIX (03, 09, 15, 21 UTC; излиза около 5 ч по-късно). `stale: true`, ако е по-стара от 12 ч.

Личен проект, не е официален продукт на сертифициран доставчик.
