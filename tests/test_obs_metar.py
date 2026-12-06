import os, sys
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tools.obs_metar import build, build_report

NOW = dt.datetime(2026, 12, 6, 14, 13, 5, tzinfo=dt.timezone.utc)
RAW1 = "LBSF 061400Z 00000KT 0300 R09/0600N FG VV001 M01/M01 Q1030 NOSIG"
RAW2 = "LBGO 061300Z 27012G25KT CAVOK 05/M02 Q1018 TEMPO -RA"


def _inputs(err=False):
    d = {"created": "2026-12-06T14:12:41.5+00:00", "errors": {},
         "metar": {"LBSF": [{"raw": RAW1, "time": "2026-12-06T14:00:00+00:00"}],
                   "LBGO": [{"raw": RAW2, "time": "2026-12-06T13:00:00+00:00"},
                            {"raw": "LBGO 061000Z 27005KT 9999 FEW030 03/M03 Q1019",
                             "time": "2026-12-06T10:00:00+00:00"}]}}
    if err:
        d["errors"]["metar"] = "timeout"
        d.pop("metar")
    return d


def test_report_fields():
    r = build_report("LBSF", NOW, RAW1)
    assert (r["vis_m"], r["rvr_m"], r["wx"], r["vv_ft"], r["wind_dir"], r["wind_kt"], r["t"], r["td"]) == \
        (300, 600, ["FG"], 100, None, 0, -1, -1)
    g = build_report("LBGO", NOW, RAW2)
    assert g["vis_m"] == 10000 and g["wx"] == [] and g["wind_dir"] == 270 and g["wind_kt"] == 12


def test_build_header_and_window():
    obs, cache = build(_inputs(), None, NOW)
    assert obs["schema"] == "airport-nowcast.obs_metar/1.0" and obs["cadence_min"] == 30 and obs["run"] is None
    assert obs["generated_at"] == "2026-12-06T14:13:05Z" and obs["fetched_at"] == "2026-12-06T14:12:41Z"
    assert [r["id"] for r in obs["reports"]] == ["LBGO", "LBSF"]      # 10:00 is outside the 3 h window
    assert len(cache["records"]) == 2


def test_fetch_failed_uses_cache():
    _, cache = build(_inputs(), None, NOW)
    obs, _ = build(_inputs(err=True), cache, NOW + dt.timedelta(minutes=30))
    assert obs["fetched_at"] == "2026-12-06T14:12:41Z" and len(obs["reports"]) == 2


def test_nothing_no_file():
    assert build(_inputs(err=True), None, NOW) == (None, None)
