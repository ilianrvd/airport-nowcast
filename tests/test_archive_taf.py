import os, sys, json
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tools.archive_taf as A

UTC = dt.timezone.utc
PAGE = """<html><pre>
# Query made at 12/14/2026 16:20:32 UTC
202612101100 TAF LBSF 101100Z 1012/1112 VRB04KT CAVOK
                      BECMG 1020/1022 3000 BR
                      PROB40 1102/1106 0400 FZFG SCT002 BKN008=
202612101835 TAF AMD LBSF 101835Z 1018/1118 32008KT 9999 BKN015 OVC030
         TEMPO 1103/1107 0200 FZFG VV002=
202612312300 TAF LBSF 312300Z 0100/0124 VRB03KT 9999 SCT030=
202512010500 TAF LBBG 010500Z NIL=
</pre></html>"""


def test_parse_and_record():
    t = A.parse_ogimet(PAGE)
    assert len(t) == 4
    assert t[0][1].endswith("BKN008") and "PROB40" in t[0][1] and "=" not in t[0][1]
    r = A.record(*t[1])
    assert (r["kind"], r["station"], r["issued"], r["valid_from"], r["valid_to"]) == \
        ("AMD", "LBSF", "2026-12-10T18:35Z", "2026-12-10T18:00Z", "2026-12-11T18:00Z")
    r = A.record(*t[2])            # valid into the next month and year
    assert (r["valid_from"], r["valid_to"]) == ("2027-01-01T00:00Z", "2027-01-02T00:00Z")
    r = A.record(*t[3])
    assert r["nil"] and r["valid_from"] is None and r["station"] == "LBBG"


def test_month_bounds_and_default(tmp_path):
    assert list(A.month_range(dt.date(2026, 10, 28), dt.date(2027, 1, 3))) == \
        [(2026, 10), (2026, 11), (2026, 12), (2027, 1)]
    assert A.month_bounds(2026, 10, dt.date(2026, 10, 28), dt.date(2026, 12, 14)) == \
        (dt.date(2026, 10, 28), dt.date(2026, 10, 31))
    assert A.default_first(str(tmp_path), dt.date(2026, 12, 14)) == A.START
    (tmp_path / "taf").mkdir()
    (tmp_path / "taf" / "meta.json").write_text("{}")
    assert A.default_first(str(tmp_path), dt.date(2026, 12, 14)) == dt.date(2026, 12, 1)
    assert A.default_first(str(tmp_path), dt.date(2027, 1, 2)) == dt.date(2026, 12, 1)


class Fake:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def month(self, st, d0, d1):
        self.calls.append((st, d0, d1))
        return self.pages.get(st, "")


def test_run_merges_and_reports_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    monkeypatch.setattr(A, "STATIONS", ["LBSF", "LBGO"])
    out = str(tmp_path)
    fake = Fake({"LBSF": PAGE})
    failed = A.run(out, dt.date(2026, 12, 1), dt.date(2026, 12, 14), client=fake, log=lambda *_: None)
    assert failed == ["LBGO 2026-12"]          # empty twice -> reported, file not created
    assert not os.path.exists(tmp_path / "taf" / "LBGO" / "2026-12.jsonl")
    p = tmp_path / "taf" / "LBSF" / "2026-12.jsonl"
    rows = [json.loads(l) for l in p.read_text().splitlines()]
    assert len(rows) == 3                       # the LBBG line is not LBSF
    A.run(out, dt.date(2026, 12, 1), dt.date(2026, 12, 14), client=fake, log=lambda *_: None)
    assert len(p.read_text().splitlines()) == 3 # re-run adds nothing
    meta = json.loads((tmp_path / "taf" / "meta.json").read_text())
    assert meta["source"].startswith("OGIMET") and meta["generated_at"].endswith("Z")
