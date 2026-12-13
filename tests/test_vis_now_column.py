"""The "now" column shows the observation: P(< 1000 / < 2000 m) = 100 / 0 from the METAR (LBBG 12.12.2026)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process.visibility import compute
from tests.test_vis_ifs_only import _inputs, ICAO


def _run(metar_vis):
    S.VIS["mosmix_off"], saved = [], S.VIS.get("mosmix_off", [])
    try:
        return _run_inner(metar_vis)
    finally:
        S.VIS["mosmix_off"] = saved


def _run_inner(metar_vis):
    cols, metars, models, ifs_nb, mos = _inputs(icon_nb_vis=None, ifs_low_share=0.0)
    mos["airports"][ICAO]["p_lt1000"] = [45.0] * len(mos["airports"][ICAO]["p_lt1000"])
    metars[0]["vis_m"] = metar_vis
    compute(ICAO, cols, metars, models, None, False, S, ifs_nb=ifs_nb, mosmix=mos)
    return cols


def test_now_column_clear_metar():
    c = _run(6000)
    assert c[0]["p_lt1000"] == 0 and c[0]["p_lt2000"] == 0 and c[0]["fog1000"] == "НИС"
    assert c[0]["p_lt1000_raw"] == 45            # raw forecast sources kept


def test_now_column_fog_metar():
    c = _run(400)
    assert c[0]["p_lt1000"] == 100 and c[0]["p_src1000"] == "METAR"
