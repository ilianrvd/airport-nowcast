# `manifest.json` — манифест за портала

Публикува се в Pages: https://ilianrvd.github.io/airport-nowcast/manifest.json. Формат `portal.manifest/1.0`, описан в [ilianrvd.github.io/docs/manifest.md](https://github.com/ilianrvd/ilianrvd.github.io/blob/main/docs/manifest.md). От него порталът и проверката на час (`health.json`) четат свежестта на таблицата.

Личен проект, не е официален продукт на сертифициран доставчик.

Пише се в края на всяко пускане (`tools/manifest_json.py`), след `table.json`, в същия deploy. Ако `table.json` липсва или няма `created`, манифест не се пише и в Pages остава предишният. Неговото `generated_at` показва колко е стар.

| Поле | Откъде |
|---|---|
| `generated_at` | Времето на писане на манифеста (UTC, `YYYY-MM-DDTHH:MM:SSZ`). |
| `cadence_min` | 30 (пускане на всеки 30 мин от cron-job.org). |
| `run.icon_eu`, `run.aladin` | `meta.icon_run` и `meta.aladin_run` от `table.json`. Полето липсва, ако прогонът не е известен. |
| `products[0]` | `table.json`: `generated_at` и `data_time` са `created` на таблицата, приведено до UTC с `Z`. |
| `products[1]` | `obs/metar_latest.json` ([obs_metar.md](obs_metar.md)), ако е записан в това пускане: `generated_at` от файла, `data_time` = `fetched_at`. |
| `consumes[]` | Какво чете таблицата от другите проекти и колко старо приема (праговете от `config/settings.py`). |
