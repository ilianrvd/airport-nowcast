"""
Валеж от nowcasting-public (airports.json) срещу METAR — при сух METAR сега
============================================================================
Въпрос: когато METAR на летището е без валеж, а airports.json дава валеж
(`rate_mmh_3km` > 0 — средно в кръг с РАДИУС 3 km около летището, не височина),
колко често валежът се сбъдва и от какво зависи.

За всяко архивирано пускане и летище, ако последният METAR (до 75 мин) е без валеж:
  за водещи времена 0/30/60/120/180 мин — „сбъдване“ = валеж в METAR в ±30 мин
  около t0 + lead (t0 = radar_time на nowcast-а). Валеж = RA/SN/DZ/GR/GS/PL/SG/UP/IC,
  без VC/DR/BL/RE.
Разбивки: източник в t0 (`source`), max dBZ в 3 km, mm/h в 3 km, T на METAR,
тегло на радара, летище. База: същото, когато nowcast дава 0 (климатология при сух METAR).

Употреба (архивът — месечни клонове archive-YYYY-MM като git worktree):
  python tools/verify_nowcast_precip.py ../arch-2026-11 ../arch-2026-12
  python tools/verify_nowcast_precip.py ../arch-2027-04 --from 2027-04-01
Първо пускане: 09.12.2026 (29.10–09.12) — отчетът е в проекта „Nowcasting Public“.
"""

import gzip, json, glob, re, os, argparse, collections
import datetime as dt

PREC = re.compile(r"(RA|SN|DZ|GR|GS|PL|SG|UP|IC)")
LEADS = (0, 30, 60, 120, 180)


def is_prec(m):
    return any(PREC.search(w) and not w.startswith(("VC", "DR", "BL", "RE"))
               for w in (m.get("wx") or []))


def T(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archives", nargs="+")
    ap.add_argument("--from", dest="t0", default="")
    ap.add_argument("--to", dest="t1", default="9999")
    ap.add_argument("--window", type=int, default=30, help="± мин около срока за METAR")
    ap.add_argument("--metar-age", type=int, default=75, help="max възраст на текущия METAR, мин")
    a = ap.parse_args()

    files = sorted({f for d in a.archives for f in glob.glob(os.path.join(d, "*", "*", "*", "*.json.gz"))
                    if not os.path.basename(f).startswith("table")})
    met = collections.defaultdict(dict)
    runs = []
    for f in files:
        d = json.load(gzip.open(f))
        for icao, ms in (d.get("metar") or {}).items():
            for m in ms:
                met[icao][T(m["time"])] = (is_prec(m), m.get("temp_c"))
        nc = d.get("nowcast") or {}
        if nc.get("airports") and not nc.get("stale") and a.t0 <= d["created"][:10] <= a.t1:
            runs.append((T(d["created"]), T(nc["radar_time"]), nc["airports"]))
    mt = {k: sorted(v.items()) for k, v in met.items()}
    print(f"{len(files)} файла, {len(runs)} пускания с nowcast")

    def last_before(icao, t):
        r = None
        for tt, v in mt[icao]:
            if tt <= t:
                r = (tt, v)
            else:
                break
        return r if r and (t - r[0]).total_seconds() <= a.metar_age * 60 else None

    def window(icao, v):
        xs = [x for tt, x in mt[icao] if abs((tt - v).total_seconds()) <= a.window * 60]
        return None if not xs else any(p for p, _ in xs)

    agg = collections.defaultdict(lambda: [0, 0])
    for created, t0, aps in runs:
        for icao, ap_ in aps.items():
            if icao not in mt:
                continue
            cur = last_before(icao, created)
            if not cur or cur[1][0]:
                continue                                   # METAR сега с валеж — не е този случай
            temp = cur[1][1]
            for L in ap_["leads"]:
                m = L["lead_min"]
                if m not in LEADS:
                    continue
                ok = window(icao, t0 + dt.timedelta(minutes=m))
                if ok is None:
                    continue
                r = L.get("rate_mmh_3km")
                k = "nowcast>0" if r else ("nowcast=0" if r is not None else None)
                if k:
                    for key in (("база", "всички", m), ("база", k, m)):
                        agg[key][0] += ok; agg[key][1] += 1
                    if ap_["source"] == "h40b":
                        agg[("база", "h40b " + k, m)][0] += ok; agg[("база", "h40b " + k, m)][1] += 1
                if not r:
                    continue
                dbz = L.get("dbz_max_3km") or 0
                db = "<15" if dbz < 15 else "15-20" if dbz < 20 else "20-25" if dbz < 25 else "25-30" if dbz < 30 else "≥30"
                rb = "<0.2" if r < 0.2 else "0.2-0.5" if r < 0.5 else "0.5-1" if r < 1 else "≥1"
                tb = "T≤1" if temp is not None and temp <= 1 else "T>1"
                rw = "≥0.5" if (L.get("radar_weight") or 0) >= 0.5 else "<0.5"
                for key in (("общо", "", m), ("източник", ap_["source"], m), ("dBZ max 3km", db, m),
                            ("mm/h 3km", rb, m), ("T на METAR", tb, m), ("тегло радар", rw, m),
                            ("летище", icao, m)):
                    agg[key][0] += ok; agg[key][1] += 1

    def show(title, groups):
        print(f"\n{title}  (сбъдване % / брой) при водещо време {LEADS} мин")
        for g in groups:
            cells = []
            for m in LEADS:
                h, n = agg.get((title, g, m), (0, 0))
                cells.append(f"{100 * h / n:4.0f}%/{n:<5d}" if n else f"{'—':>10s}")
            print(f"  {g:16s}", " ".join(cells))

    print("\nСух METAR сега, nowcast дава валеж в кръга 3 km:")
    show("общо", [""])
    show("източник", ["radar_ro", "radar_iabg", "h40b", "icon_ltg", "icon", "none"])
    show("dBZ max 3km", ["<15", "15-20", "20-25", "25-30", "≥30"])
    show("mm/h 3km", ["<0.2", "0.2-0.5", "0.5-1", "≥1"])
    show("T на METAR", ["T≤1", "T>1"])
    show("тегло радар", ["≥0.5", "<0.5"])
    show("летище", sorted({k[1] for k in agg if k[0] == "летище"}))
    show("база", ["всички", "nowcast=0", "nowcast>0", "h40b nowcast=0", "h40b nowcast>0"])


if __name__ == "__main__":
    main()
