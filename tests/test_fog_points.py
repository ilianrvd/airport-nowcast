"""fogNowcast fog_points.json: only the airports are kept, header unchanged, age and stale flag."""
import os, sys
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import src.fetch.fognowcast as F

NOW = dt.datetime(2026, 11, 29, 16, 0, tzinfo=dt.timezone.utc)
CFG = {"url": "https://example/fog/fog_points.json", "timeout": 5, "max_age_min": 45}
AIRPORTS = {"LBSF": {}, "LBBG": {}}


class _R:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def _doc(gen):
    return {"schema": "fognowcast.fog_points/1.0", "generated_at": gen, "source": "x",
            "run": {"icon_eu": "2026-11-29T06:00:00Z"}, "t0": "2026-11-29T15:00:00Z",
            "points": [{"id": "LBSF", "series": [{"lead_h": 0, "deficit": 1.2}]},
                       {"id": "NTU:9", "series": []}]}


def _run(gen):
    F.requests.get = lambda *a, **k: _R(_doc(gen))
    return F.fetch_fog_points(CFG, AIRPORTS, NOW)


def test_airports_only_and_header():
    out = _run("2026-11-29T15:50:30Z")
    assert [p["id"] for p in out["points"]] == ["LBSF"]
    assert out["generated_at"] == "2026-11-29T15:50:30Z" and out["run"]["icon_eu"].startswith("2026-11-29T06")
    assert out["points"][0]["series"][0]["deficit"] == 1.2
    assert out["age_min"] == 10 and out["stale"] is False


def test_stale():
    out = _run("2026-11-29T14:00:00Z")
    assert out["age_min"] == 120 and out["stale"] is True


if __name__ == "__main__":
    test_airports_only_and_header()
    test_stale()
    print("ok")
