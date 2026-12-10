"""Replay the fog scenario tracking over archived runs (inputs + table), as it would have run live.

Usage: python tools/replay_fog_scenarios.py ../arch-2026-11 ../arch-2026-12 [--out scenarios_replay.jsonl]
(git worktrees / clones of the archive-YYYY-MM branches)
"""
import os, sys, glob, gzip, json, argparse
import datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import config.settings as S
from src.process import fog_scenario as fs


def runs(dirs):
    for d in dirs:
        for tab in sorted(glob.glob(os.path.join(d, "20*", "*", "*", "table_*.json.gz"))):
            hhmm = os.path.basename(tab)[6:10]
            inp = os.path.join(os.path.dirname(tab), f"{hhmm}.json.gz")
            if not os.path.exists(inp):
                continue
            try:
                with gzip.open(tab, "rt", encoding="utf-8") as f:
                    table = json.load(f)
                with gzip.open(inp, "rt", encoding="utf-8") as f:
                    metar = json.load(f).get("metar") or {}
            except (OSError, ValueError):
                continue
            yield fs._t(table["created"]), table, metar


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--out", default="scenarios_replay.jsonl")
    a = ap.parse_args()
    state, closed = {}, []
    for now, table, metar in sorted(runs(a.dirs), key=lambda r: r[0]):
        state, c = fs.update(state, table, metar, now, S.FOG_SCENARIO)
        closed += c
    with open(a.out, "w", encoding="utf-8") as f:
        for sc in closed:
            f.write(json.dumps(sc, ensure_ascii=False) + "\n")
    print(f"closed scenarios: {len(closed)}; still open: {len(state.get('active', {}))}")
    for sc in closed:
        s = fs.summary(sc)
        print(f"{s['icao']} X={s['X'][5:16]} frozen {s['frozen_at'][5:16]} → {s['status']:13s} "
              f"outcome={s['outcome']:6s} onset={(s['onset'] or '')[5:16]:11s} "
              f"deviated={(s['deviated_at'] or '')[5:16]:11s} {s['reason'] or ''} steps {s['steps_done']}/5")


if __name__ == "__main__":
    main()
