"""MOSMIX_L KMZ -> airport series; visibility uses VV in the value and VV10 as the "MOSMIX" probability."""
import io, os, sys, zipfile
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import src.fetch.mosmix as M
from src.process.visibility import mosmix_series, _base_vis

NOW = dt.datetime(2026, 12, 3, 20, 30, tzinfo=dt.timezone.utc)
KML = """<?xml version="1.0" encoding="ISO-8859-1"?>
<kml:kml xmlns:dwd="https://opendata.dwd.de/weather/lib/pointforecast_dwd_extension_V1_0.xsd"
 xmlns:kml="http://www.opengis.net/kml/2.2"><kml:Document><kml:ExtendedData><dwd:ProductDefinition>
<dwd:IssueTime>2026-12-03T15:00:00.000Z</dwd:IssueTime>
<dwd:ReferencedModel><dwd:Model dwd:name="ICON"/><dwd:Model dwd:name="ECMWF/IFS"/></dwd:ReferencedModel>
</dwd:ProductDefinition><dwd:ForecastTimeSteps>
<dwd:TimeStep>2026-12-03T16:00:00.000Z</dwd:TimeStep><dwd:TimeStep>2026-12-03T20:00:00.000Z</dwd:TimeStep>
<dwd:TimeStep>2026-12-03T21:00:00.000Z</dwd:TimeStep><dwd:TimeStep>2026-12-04T22:00:00.000Z</dwd:TimeStep>
</dwd:ForecastTimeSteps></kml:ExtendedData><kml:Placemark><kml:name>15614</kml:name><kml:ExtendedData>
<dwd:Forecast dwd:elementName="VV"><dwd:value> 9900.00 2800.00 2500.00 900.00</dwd:value></dwd:Forecast>
<dwd:Forecast dwd:elementName="VV10"><dwd:value> 4.00 20.00 22.00 60.00</dwd:value></dwd:Forecast>
<dwd:Forecast dwd:elementName="wwM"><dwd:value> - 1.00 1.00 5.00</dwd:value></dwd:Forecast>
<dwd:Forecast dwd:elementName="TTT"><dwd:value> 268.25 266.55 266.05 265.15</dwd:value></dwd:Forecast>
</kml:ExtendedData></kml:Placemark></kml:Document></kml:kml>"""


def _kmz():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("MOSMIX_L_2026120315_15614.kml", KML)
    return b.getvalue()


def test_parse_window_and_units():
    d = M.parse_kmz(_kmz(), NOW, 12, back_h=1)
    assert d["issue"] == "2026-12-03T15:00:00Z" and d["models"] == ["ICON", "ECMWF/IFS"]
    assert d["times"] == ["2026-12-03T20:00:00Z", "2026-12-03T21:00:00Z"]   # 16Z too old, +26 h too far
    assert d["vis_m"] == [2800, 2500] and d["p_lt1000"] == [20, 22]
    assert d["t2m"] == [-6.6, -7.1] and d["td2m"] == [None, None]


def test_fetch_stale_flag_and_series():
    class R:
        content = _kmz()
        def raise_for_status(self): pass
    M.requests.get = lambda *a, **k: R()
    cfg = {"url": "https://x/{id}.kmz", "stations": {"LBSF": {"id": "15614", "dist_km": 5.7}},
           "hours": 12, "timeout": 5, "max_age_h": 12}
    import tempfile
    out = M.fetch_mosmix(cfg, NOW, tempfile.mkdtemp())
    assert out["run"] == "2026-12-03T15:00:00Z" and out["generated_at"] and out["source"]
    a = out["airports"]["LBSF"]
    assert a["stale"] is False and a["station"] == "15614"
    s = mosmix_series(out, "LBSF")
    assert list(s["vis"]) == [9900, 2800, 2500] and list(s["p1000"]) == [4, 20, 22]   # 16Z kept (12 h back)
    assert mosmix_series(out, "LBGO") is None
    out["airports"]["LBSF"]["stale"] = True
    assert mosmix_series(out, "LBSF") is None


def test_base_vis_without_icon_uses_mosmix_and_ifs():
    import numpy as np
    t = np.array([0.0, 3600.0])
    models = {"mosmix": {"t": t, "vis": np.array([1000.0, 1000.0])},
              "ifs": {"t": t, "vis": np.array([10000.0, 10000.0])}}
    v = _base_vis(models, 1800.0, 10000)
    assert abs(v - 3162.3) < 1                       # log-mean of 1000 and 10000
    assert abs(_base_vis({"ifs": models["ifs"]}, 1800.0, 10000) - 10000) < 1   # LBGO: IFS only


def test_lbgo_mixes_aladin_and_ifs_others_ignore_aladin():
    import numpy as np
    t = np.array([0.0, 3600.0])
    ala = {"t": t, "vis": np.array([1000.0, 1000.0])}
    ifs = {"t": t, "vis": np.array([10000.0, 10000.0])}
    assert abs(_base_vis({"aladin": ala, "ifs": ifs}, 1800.0, 10000) - 3162.3) < 1


def test_write_public(tmp_path=None):
    import json, tempfile
    d = {"generated_at": "2026-12-03T20:30:00+00:00", "source": "s", "run": "2026-12-03T15:00:00Z", "errors": {"x": 1},
         "airports": {"LBSF": {"station": "15614", "dist_km": 5.7, "issue": "2026-12-03T15:00:00Z", "models": [],
                               "stale": False, "times": ["t"], "vis_m": [1], "p_lt1000": [2], "p_fog_1h": [0],
                               "t2m": [0.0], "td2m": [None], "from_cache": True}}}
    p = tempfile.mkdtemp() + "/mosmix.json"
    M.write_public(d, p)
    doc = json.load(open(p))
    assert doc["run"] == "2026-12-03T15:00:00Z" and doc["generated_at"] and doc["source"]
    assert "errors" not in doc and "from_cache" not in doc["airports"]["LBSF"]
    assert doc["airports"]["LBSF"]["vis_m"] == [1]
