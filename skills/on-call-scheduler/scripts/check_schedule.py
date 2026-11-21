#!/usr/bin/env python3
"""Independent checker: read the delivered workbook and test every rule.

  python check_schedule.py rules.json rota.xlsx
  python check_schedule.py rules.json rota.xlsx --source previous.xlsx   # locked days unchanged?
  python check_schedule.py rules.json rota.xlsx --json report.json

It rebuilds each person's days from the cells, never from the solver's memory,
and does not import solve.py, so a bug in the model cannot vouch for itself.
Firm rules are errors. Preferences that were not fully met are listed under
"What gave way". Warnings are worth mentioning but need no fix. The report
ends with `ERRORS: none` or the list of errors (exit code 1).
"""
from __future__ import annotations

import argparse
import itertools
import json
from collections import defaultdict

from schedule_io import Config, fmt_days, load_schedule, names_in


def overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


class Checker:
    def __init__(self, cfg: Config, sched: dict, info: dict):
        self.cfg, self.s, self.info = cfg, sched, info
        self.errors, self.warnings, self.gave_way = [], list(info.get("warnings", [])), []
        self.empties, self.guests = [], []
        self.work = defaultdict(lambda: defaultdict(list))  # person -> t -> [(code, index)]
        for t in cfg.all_days:
            for code, cells in sched["days"].get(str(t), {}).items():
                if code in cfg.shifts:
                    for i, n in enumerate(cells):
                        if n is not None:
                            self.work[n][t].append((code, i))

    def codes(self, n, t):
        return {c for c, _ in self.work[n].get(t, [])}

    def err(self, msg):
        self.errors.append(msg)

    # -------------------------------------------------------------- coverage
    def coverage(self):
        """Every cell holds a roster name, except agreed open slots, which may be
        empty or hold a guest from outside the roster."""
        cfg = self.cfg
        for t in cfg.all_days:
            day = self.s["days"].get(str(t))
            if day is None:
                self.err(f"day {t}: no row in the sheet")
                continue
            for k in cfg.codes:
                cells = day.get(k, [])
                for n in cells:
                    if n is None:
                        self.empties.append((t, k))
                    elif not cfg.on_roster(n):
                        self.guests.append((t, k, n))
                for n in {n for n in names_in(cells) if names_in(cells).count(n) > 1}:
                    self.err(f"day {t} {k}: {n} is in two cells of the same shift")
        if cfg.open_slots:
            count = int(cfg.open_slots["count"])
            used = len(self.empties) + len(self.guests)
            if used != count:
                self.err(f"{len(self.empties)} empty + {len(self.guests)} guest cells = {used}, "
                         f"agreed {count} open slots")
            for t, k in sorted({(e[0], e[1]) for e in self.empties + self.guests} - {
                    (t, k) for t in cfg.all_days for k in cfg.open_types()}):
                self.err(f"day {t} {k}: open or guest cell, but open slots were agreed only for "
                         f"{sorted(cfg.open_types())}")
        else:
            for t, k in self.empties:
                self.err(f"day {t} {k}: empty cell")
            for t, k, n in self.guests:
                self.err(f"day {t} {k}: '{n}' is not on the roster (typo, or add them to staff)")

    # -------------------------------------------------------------- hours and rest
    def hours(self):
        """For everyone in the sheet, guests included: no overlaps, enough rest,
        no morning after a night."""
        cfg = self.cfg
        rest = cfg.data.get("min_rest_hours", 0)
        prev_nights = set(cfg.data.get("previous_month_nights", []))
        for n in list(self.work):
            for t in sorted(self.work[n]):
                iv = [(c, cfg.times(t, c)) for c in self.codes(n, t)]
                for (c1, a), (c2, b) in itertools.combinations(iv, 2):
                    if overlap(a, b):
                        self.err(f"{n} day {t}: {c1} and {c2} overlap in time")
                nxt = [(c, cfg.times(t + 1, c)) for c in self.codes(n, t + 1)] if t < cfg.month_days else []
                if iv and nxt:
                    if any(overlap(a, b) for (_, a), (_, b) in itertools.product(iv, nxt)):
                        self.err(f"{n}: day {t} work overlaps day {t + 1} work")
                    elif min(b[0] for _, b in nxt) - max(a[1] for _, a in iv) < rest:
                        self.err(f"{n}: less than {rest} h rest between day {t} and day {t + 1}")
            if cfg.data.get("no_morning_after_night", True):
                for t in cfg.all_days:
                    night = any(cfg.is_night(c) for c in self.codes(n, t - 1)) if t > 1 else n in prev_nights
                    if night and any(cfg.is_morning(c) for c in self.codes(n, t)):
                        self.err(f"{n}: morning shift on day {t} right after a night")
            nights = [t for t in cfg.all_days if any(cfg.is_night(c) for c in self.codes(n, t))]
            b2b = [t for t in nights if t + 1 in nights]
            if b2b:
                self.warnings.append(f"{n}: back-to-back nights starting days {fmt_days(b2b)}")

    def units(self):
        """Someone on two shifts of a by_unit group stays in the same unit."""
        cfg = self.cfg
        for g in cfg.groups:
            if g.get("layout") != "by_unit":
                continue
            codes = {c for c in cfg.codes if cfg.group_of[c] == g["id"]}
            for n, days in self.work.items():
                for t, cells in days.items():
                    mine = [(c, i) for c, i in cells if c in codes]
                    if len(mine) > 1 and len({i for _, i in mine}) > 1:
                        self.err(f"{n} day {t}: two {g['label']} shifts in different units")

    def staff_rules(self):
        cfg = self.cfg
        for p in cfg.staff:
            n, mode = p["name"], p.get("mode", "any")
            singles = set(p.get("singles", [] if mode == "combined_only" else cfg.codes))
            combos = {frozenset(c) for c in p.get("combos", [] if mode == "single_only" else cfg.combos)}
            forbidden = set(p.get("forbidden_shifts", []))
            for t in cfg.all_days:
                cs = self.codes(n, t)
                if not cs:
                    continue
                if t in p.get("days_off", []):
                    self.err(f"{n} works on day {t}, a firm day off")
                if not p.get("available_from", 1) <= t <= p.get("available_to", cfg.month_days):
                    self.err(f"{n} works on day {t}, outside their available dates")
                if cfg.weekday(t) in p.get("forbidden_weekdays", []):
                    self.err(f"{n} works on {cfg.weekday(t)} {t}, a forbidden weekday")
                if cs & forbidden:
                    self.err(f"{n} day {t}: forbidden shift {sorted(cs & forbidden)}")
                if len(cs) == 1 and not cs <= singles:
                    self.err(f"{n} day {t}: a single {next(iter(cs))} is not allowed for them"
                             + (" (combined days only)" if mode == "combined_only" else ""))
                if len(cs) >= 2 and frozenset(cs) not in combos:
                    self.err(f"{n} day {t}: combination {'+'.join(sorted(cs))} is not allowed for them")
            for w in p.get("must_work", []):
                if w["shift"] not in self.codes(n, w["day"]):
                    self.err(f"{n} should work {w['shift']} on day {w['day']} but does not")
            lo, hi = cfg.total_range(n)
            tot = self.total(n)
            if (lo is not None and tot < lo) or (hi is not None and tot > hi):
                self.err(f"{n}: total {tot} {cfg.fairness_unit}, agreed {lo}-{hi}")
        for pair in cfg.data.get("never_together", []):
            a, b = pair["staff"]
            for t in cfg.all_days:
                both = self.codes(a, t) & self.codes(b, t) & set(pair.get("shifts", cfg.codes))
                if both:
                    self.err(f"{a} and {b} together on day {t} ({', '.join(sorted(both))})")

    def locked(self, source: dict):
        """Locked days (already worked) must match the earlier version cell for cell."""
        for t in sorted(self.cfg.locked_days()):
            a, b = source["days"].get(str(t), {}), self.s["days"].get(str(t), {})
            for k in self.cfg.codes:
                for i, (x, y) in enumerate(itertools.zip_longest(a.get(k, []), b.get(k, []))):
                    if x != y:
                        self.err(f"day {t} {k}#{i + 1} changed on a locked day: "
                                 f"{x or '(empty)'} -> {y or '(empty)'}")

    # -------------------------------------------------------------- stats
    def total(self, n):
        cfg = self.cfg
        if cfg.fairness_unit == "hours":
            return sum(cfg.duration(c) for t in self.work[n] for c in self.codes(n, t))
        return sum(len(self.codes(n, t)) for t in self.work[n])

    def stats(self, n):
        cfg = self.cfg
        days = sorted(t for t in self.work[n] if self.codes(n, t))
        run = best = 0
        for t in cfg.all_days:
            run = run + 1 if t in days else 0
            best = max(best, run)
        by_code = {c: sum(1 for t in days if c in self.codes(n, t)) for c in cfg.codes}
        row = {"name": n, "shifts": sum(by_code.values()),
               "hours": sum(cfg.duration(c) for t in days for c in self.codes(n, t))}
        if len(cfg.groups) > 1:
            for g in cfg.groups:
                row[g["id"]] = sum(v for c, v in by_code.items() if cfg.group_of[c] == g["id"])
        row.update(by_code)
        row["nights"] = sum(1 for t in days if any(cfg.is_night(c) for c in self.codes(n, t)))
        row["combined"] = sum(1 for t in days if len(self.codes(n, t)) > 1)
        row["days"] = len(days)
        row["longest_run"] = best
        row["weekend"] = sum(len(self.codes(n, t)) for t in days if cfg.is_weekend(t))
        return row

    # -------------------------------------------------------------- preferences
    def preferences(self):
        cfg = self.cfg
        works = lambda n, t: bool(self.codes(n, t))
        night = lambda n, t: any(cfg.is_night(c) for c in self.codes(n, t))
        for pref in cfg.data.get("preferences", []):
            typ = pref["type"]
            who = cfg.who(pref.get("staff", "all"))
            if typ == "pair_identical":
                a, b = who
                diff = [t for t in cfg.all_days if self.codes(a, t) != self.codes(b, t)]
                if diff:
                    self.gave_way.append(f"{a} & {b} differ on days {fmt_days(diff)}")
                continue
            if typ == "balance":
                key = pref["measure"]
                key = ("hours" if cfg.fairness_unit == "hours" else "shifts") if key == "total" else key
                nums = {n: self.stats(n).get(key, 0) for n in who}
                if nums and max(nums.values()) != min(nums.values()):
                    lo, hi = min(nums, key=nums.get), max(nums, key=nums.get)
                    self.gave_way.append(f"{pref['measure']} ranges {nums[lo]}-{nums[hi]} "
                                         f"({lo} lowest, {hi} highest)")
                continue
            what = {"avoid_weekdays": f"works on {'/'.join(pref.get('weekdays', []))}",
                    "avoid_days": "works on requested days off",
                    "avoid_shifts": f"has {'/'.join(pref.get('shifts', []))}",
                    "prefer_shifts": "has non-preferred shifts",
                    "day_off_after_night": "works the day after a night",
                    "max_run": f"works more than {pref.get('length')} days in a row from",
                    "spread": f"{pref.get('shift')} shifts close together",
                    "prefer_combined_on": "combined day on a non-preferred weekday",
                    "shift_before_combined": f"combined day without {pref.get('shift')} the day before",
                    }[typ]
            for n in who:
                bad = [t for t in cfg.all_days if self._missed(typ, pref, n, t, works, night)]
                if bad:
                    self.gave_way.append(f"{n}: {what} on days {fmt_days(bad)}")

    def _missed(self, typ, pref, n, t, works, night):
        cfg, cs, last = self.cfg, self.codes(n, t), self.cfg.month_days
        if typ == "avoid_weekdays":
            return bool(cs) and cfg.weekday(t) in pref["weekdays"]
        if typ == "avoid_days":
            return bool(cs) and t in pref["days"]
        if typ == "avoid_shifts":
            return bool(cs & set(pref["shifts"]))
        if typ == "prefer_shifts":
            return bool(cs - set(pref["shifts"]))
        if typ == "day_off_after_night":
            return t > 1 and night(n, t - 1) and works(n, t)
        if typ == "max_run":
            L = pref["length"]
            return t + L <= last and all(works(n, t + i) for i in range(L + 1))
        if typ == "spread":
            win = pref.get("window", 4)
            return pref["shift"] in cs and any(pref["shift"] in self.codes(n, t + g) for g in range(1, win + 1))
        if typ == "prefer_combined_on":
            return len(cs) > 1 and cfg.weekday(t) not in pref["weekdays"]
        if typ == "shift_before_combined":
            return len(cs) > 1 and t > 1 and pref["shift"] not in self.codes(n, t - 1)
        return False

    def run(self, source=None):
        self.coverage()
        self.hours()
        self.units()
        self.staff_rules()
        if source:
            self.locked(source)
        self.preferences()
        for raw, fixed in self.info.get("variants", {}).items():
            self.warnings.append(f"spelling '{raw}' read as '{fixed}'")
        return self


def print_report(ch: Checker):
    cfg = ch.cfg
    print(f"Checked {cfg.month_days} days, {len(cfg.staff)} staff.")
    rows = [ch.stats(p["name"]) for p in cfg.staff]
    cols = list(rows[0]) if rows else []
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) for c in cols}
    print("\nPer person:")
    print("  " + "  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  " + "  ".join(str(r[c]).ljust(widths[c]) for c in cols))
    if cfg.open_slots:
        print(f"\nOpen slots: {len(ch.empties)} empty"
              + (", " + ", ".join(f"{t} {k}" for t, k in ch.empties) if ch.empties else ""))
        if ch.guests:
            print("Guests in open slots: " + ", ".join(f"{n} ({t} {k})" for t, k, n in ch.guests))
    print("\nWhat gave way (preferences not fully met):")
    for g in ch.gave_way or ["nothing"]:
        print(f"  - {g}")
    if ch.warnings:
        print("\nWarnings:")
        for w in ch.warnings:
            print(f"  - {w}")
    print()
    if ch.errors:
        print(f"ERRORS: {len(ch.errors)}")
        for e in ch.errors:
            print(f"  - {e}")
    else:
        print("ERRORS: none")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rules")
    ap.add_argument("schedule", help="the delivered .xlsx (a .json works but is not the delivered file)")
    ap.add_argument("--source", help="earlier version: locked days must match it")
    ap.add_argument("--json", help="also write the report as JSON")
    args = ap.parse_args()
    cfg = Config.load(args.rules)
    sched, info = load_schedule(args.schedule, cfg)
    if not args.schedule.lower().endswith((".xlsx", ".xlsm")):
        info["warnings"].append("checked a .json, not the delivered .xlsx; check the .xlsx before reporting")
    source = load_schedule(args.source, cfg)[0] if args.source else None
    ch = Checker(cfg, sched, info).run(source)
    print_report(ch)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"errors": ch.errors, "warnings": ch.warnings, "gave_way": ch.gave_way,
                       "staff": [ch.stats(p["name"]) for p in cfg.staff]}, f, ensure_ascii=False, indent=1)
    raise SystemExit(1 if ch.errors else 0)


if __name__ == "__main__":
    main()
