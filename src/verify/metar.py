"""METAR for verification from fogNowcast's archive-metar branch (one source for all projects).

Layout: metar/<ICAO>/<YYYY-MM>.csv.gz, fields in fogNowcast docs/metar_archive.md.
Each report is placed on the 30-min grid of the table (nearest report within 15 min,
a routine METAR is preferred over a SPECI at the same distance).
"""
import csv
import glob
import gzip
import os
import re
import datetime as dt

UTC = dt.timezone.utc
SLOT_S = 1800
MAX_OFF_S = 900

# Precipitation in the present weather groups (no VC: in the vicinity is not at the airport).
_PRECIP = re.compile(r"^[+-]?(?:SH|TS|FZ)?(?:DZ|RA|SN|SG|PL|GR|GS|UP)+$")


def parse_t(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def _f(v):
    return None if v in ("", None, "None") else float(v)


def has_precip(wx):
    """True if any present weather group (space separated string or list) is precipitation."""
    if not wx:
        return False
    groups = wx.split() if isinstance(wx, str) else list(wx)
    for g in groups:
        g = g.strip()
        if g.startswith("VC"):
            continue
        if _PRECIP.match(g):          # also TSRA, SHSN, FZDZ; TS alone is not precipitation
            return True
    return False


def ceiling_ft(row):
    """Lowest BKN/OVC base or vertical visibility, ft; None = no ceiling."""
    vals = [v for v in (_f(row.get("cloud_base_ft")), _f(row.get("vv_ft"))) if v is not None]
    return min(vals) if vals else None


def parse_row(r):
    """One archive-metar row -> observation dict (None where the report does not give the value)."""
    wdir = _f(r.get("wind_dir"))
    wkt = _f(r.get("wind_kt"))
    return {
        "vis": _f(r.get("vis_m")),
        "fog": r.get("fog") == "1",
        "ceil": ceiling_ft(r),
        "t": _f(r.get("t")),
        "td": _f(r.get("td")),
        "wdir": wdir,                      # None at VRB and calm
        "wkt": wkt,
        "gust": _f(r.get("gust_kt")),
        "vrb_calm": wkt is not None and wdir is None,
        "precip": has_precip(r.get("wx") or ""),
        "wx": r.get("wx") or "",
        "qnh": _f(r.get("qnh_hpa")),
    }


def load(archive_dir, icaos=None, t_from=None, t_to=None):
    """{(icao, slot_datetime): obs} from archive_dir/metar/<ICAO>/*.csv.gz."""
    out, best = {}, {}
    for path in sorted(glob.glob(os.path.join(archive_dir, "metar", "*", "*.csv.gz"))):
        icao = os.path.basename(os.path.dirname(path))
        if icaos and icao not in icaos:
            continue
        month = os.path.basename(path)[:7]
        if t_from and month < t_from.strftime("%Y-%m"):
            continue
        if t_to and month > t_to.strftime("%Y-%m"):
            continue
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if not r.get("time") or r.get("vis_m") in (None, ""):
                    continue
                s = parse_t(r["time"]).timestamp()
                slot = int((s + MAX_OFF_S) // SLOT_S) * SLOT_S
                off = abs(s - slot)
                if off > MAX_OFF_S:
                    continue
                rank = (off, 0 if r.get("type") == "METAR" else 1)
                k = (icao, dt.datetime.fromtimestamp(slot, tz=UTC))
                if k not in best or rank < best[k]:
                    best[k] = rank
                    out[k] = parse_row(r)
    return out
