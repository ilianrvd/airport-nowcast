import json, os, sys
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tools.manifest_json import build_manifest, iso_z

NOW = dt.datetime(2026, 11, 29, 19, 13, 5, tzinfo=dt.timezone.utc)
REQUIRED = {"schema", "generated_at", "source", "id", "name", "description", "url", "repo",
            "status", "cadence_min", "products"}


def _write(tmp_path, table):
    (tmp_path / "table.json").write_text(json.dumps(table), encoding="utf-8")


def test_manifest_from_table(tmp_path):
    _write(tmp_path, {"created": "2026-11-29T19:12:41.123456+00:00",
                      "meta": {"icon_run": "2026-11-29T12:00:00+00:00", "aladin_run": None}})
    m = build_manifest(tmp_path, NOW)
    assert REQUIRED <= set(m)
    assert m["generated_at"] == "2026-11-29T19:13:05Z" and m["cadence_min"] == 30
    assert m["run"] == {"icon_eu": "2026-11-29T12:00:00Z"}
    p = m["products"][0]
    assert p["path"] == "table.json" and p["generated_at"] == "2026-11-29T19:12:41Z"


def test_no_table_no_manifest(tmp_path):
    assert build_manifest(tmp_path, NOW) is None
    _write(tmp_path, {"meta": {}})
    assert build_manifest(tmp_path, NOW) is None


def test_iso_z():
    assert iso_z("2026-11-29T12:00:00Z") == "2026-11-29T12:00:00Z"
    assert iso_z("2026-11-29T14:00:00+02:00") == "2026-11-29T12:00:00Z"
    assert iso_z(None) is None
