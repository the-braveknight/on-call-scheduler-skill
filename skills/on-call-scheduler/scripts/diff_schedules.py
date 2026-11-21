#!/usr/bin/env python3
"""List exactly which cells differ between two versions of a schedule.

  python diff_schedules.py rules.json before.xlsx after.xlsx

Use it for the before/after table after a repair, and to see what someone
changed on a copy they sent back. Names are normalised first, so spelling
variants are not reported as changes (they are listed separately).
"""
from __future__ import annotations

import argparse
import itertools
from collections import Counter

from schedule_io import Config, load_schedule, norm_name


def diff(cfg: Config, a: dict, b: dict):
    rows = []
    for t in cfg.all_days:
        da, db = a["days"].get(str(t), {}), b["days"].get(str(t), {})
        for k in cfg.codes:
            for i, (x, y) in enumerate(itertools.zip_longest(da.get(k, []), db.get(k, []))):
                if norm_name(x) != norm_name(y):
                    rows.append((t, k, i, x, y))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rules")
    ap.add_argument("before")
    ap.add_argument("after")
    args = ap.parse_args()
    cfg = Config.load(args.rules)
    a, ia = load_schedule(args.before, cfg)
    b, ib = load_schedule(args.after, cfg)
    rows = diff(cfg, a, b)
    cells = ib.get("cells", {}) or ia.get("cells", {})
    head = {(c["code"], c["index"]): c["sub"] for c in cfg.columns()}
    head = {k: (v if list(head.values()).count(v) == 1 else f"{v} #{k[1] + 1}") for k, v in head.items()}
    print(f"{len(rows)} cell(s) differ")
    if rows:
        print("| Day | Weekday | Shift | Cell | Before | After |")
        print("|---|---|---|---|---|---|")
        for t, k, i, x, y in rows:
            print(f"| {t} | {cfg.weekday(t)} | {head.get((k, i), k)} | {cells.get((t, k, i), '')} "
                  f"| {x or '(empty)'} | {y or '(empty)'} |")
        gain, lose = Counter(), Counter()
        for _, _, _, x, y in rows:
            if x:
                lose[x] += 1
            if y:
                gain[y] += 1
        print("\nNet change per person:")
        for n in sorted(set(gain) | set(lose)):
            print(f"  {n}: +{gain[n]} / -{lose[n]}")
    variants = {**ia.get("variants", {}), **ib.get("variants", {})}
    if variants:
        print("\nSpelling variants read as roster names: " +
              ", ".join(f"'{k}' -> '{v}'" for k, v in variants.items()))


if __name__ == "__main__":
    main()
