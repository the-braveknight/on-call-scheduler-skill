#!/usr/bin/env python3
"""Solve (or minimally repair) a monthly shift schedule with OR-Tools CP-SAT.

  python solve.py rules.json --out schedule.json
  python solve.py rules.json --out new.json --current rota.xlsx         # repair
  python solve.py rules.json --out s2.json --hint s1.json --time 600    # improve
  python solve.py rules.json --out diag.json --soft coverage,totals     # why infeasible?

Model: each person-day picks exactly one pattern from that person's allowed
list: () = off, ('WA',) = one shift, ('EA','WN') = a combined day. Days off,
forbidden shifts, single-only/combined-only rules and locked days therefore
just shorten the list. Preferences become weighted penalties in one objective.

With --current, locked days (`lock_through_day`, `locked_days`) are copied as
they are and every changed person-day costs `change_weight` (default 120), so
the solver changes as little as possible. If rules.json has `open_slots`,
names in --current that are not on the roster are treated as guests filling
open slots and stay where they are.

The best solution so far is written to --out every few seconds, so a run
stopped early still leaves a usable file. Exit code: 0 solved, 1 bad rules,
2 no solution.
"""
from __future__ import annotations

import argparse
import itertools
import sys
import time

from ortools.sat.python import cp_model

from check_rules import validate
from schedule_io import Config, day_pattern, load_schedule, names_in, order_cells, people, save_schedule

BIG = 10000


class Model:
    def __init__(self, cfg: Config, current=None, hint=None, soft=()):
        self.cfg, self.cur, self.soft = cfg, current, set(soft)
        self.m = cp_model.CpModel()
        self.x = {}          # (person, t, pattern) -> BoolVar
        self.A = {}          # (person, t) -> allowed patterns (model days only)
        self.const = {}      # (person, t) -> fixed pattern (days outside the model)
        self.obj = []        # (label, weight, expr)
        self.unfilled = {}   # (t, code) -> IntVar, only with --soft coverage
        locked = cfg.locked_days()
        if locked and current is None:
            sys.exit("rules.json locks days but no --current schedule was given")
        self.model_days = [t for t in cfg.solve_days if t not in locked]
        self.names = [p["name"] for p in cfg.staff]
        self._patterns()
        self._coverage()
        self._rules()
        self._preferences()
        self._change_penalty()
        self._hints(hint or current)

    # ------------------------------------------------------------------ patterns
    def allowed(self, p: dict, t: int):
        cfg = self.cfg
        if (t in p.get("days_off", []) or cfg.weekday(t) in p.get("forbidden_weekdays", [])
                or not p.get("available_from", 1) <= t <= p.get("available_to", cfg.month_days)):
            return [()]
        mode = p.get("mode", "any")
        singles = p.get("singles", [] if mode == "combined_only" else cfg.codes)
        combos = p.get("combos", [] if mode == "single_only" else cfg.combos)
        forbidden = set(p.get("forbidden_shifts", []))
        out = []
        for pat in [()] + [(c,) for c in singles] + [tuple(c) for c in combos]:
            if set(pat) & forbidden:
                continue
            iv = [cfg.times(t, c) for c in pat]
            if any(a0 < b1 and b0 < a1 for (a0, a1), (b0, b1) in itertools.combinations(iv, 2)):
                continue
            out.append(tuple(c for c in cfg.codes if c in pat))
        must = {w["shift"] for w in p.get("must_work", []) if w["day"] == t}
        if must:
            out = [pat for pat in out if must <= set(pat)]
        return list(dict.fromkeys(out))

    def _patterns(self):
        cfg = self.cfg
        for p in cfg.staff:
            n = p["name"]
            for t in cfg.all_days:
                if t in self.model_days:
                    pats = self.allowed(p, t)
                    if not pats:
                        sys.exit(f"{n} has no allowed pattern on day {t}: check must_work against "
                                 f"forbidden shifts and combos")
                    self.A[n, t] = pats
                    for pat in pats:
                        self.x[n, t, pat] = self.m.NewBoolVar(f"{n}|{t}|{'+'.join(pat)}")
                    self.m.AddExactlyOne(self.x[n, t, pat] for pat in pats)
                else:
                    self.const[n, t] = day_pattern(self.cur, t, n, cfg) if self.cur else ()
            self.const[n, 0] = ("__night__",) if n in cfg.data.get("previous_month_nights", []) else ()

    # ------------------------------------------------------------------ expressions
    def _sum(self, n, t, pred):
        if (n, t) in self.A:
            return sum(self.x[n, t, pat] for pat in self.A[n, t] if pred(pat))
        return 1 if pred(self.const.get((n, t), ())) else 0

    def has(self, n, t, k):
        return self._sum(n, t, lambda pat: k in pat)

    def work(self, n, t):
        return self._sum(n, t, lambda pat: len(pat) > 0)

    def combined(self, n, t):
        return self._sum(n, t, lambda pat: len(pat) >= 2)

    def night(self, n, t):
        return self._sum(n, t, lambda pat: pat == ("__night__",) or any(
            c in self.cfg.shifts and self.cfg.is_night(c) for c in pat))

    def morning(self, n, t):
        return self._sum(n, t, lambda pat: any(c in self.cfg.shifts and self.cfg.is_morning(c) for c in pat))

    def measure(self, n, what):
        cfg, days = self.cfg, list(self.cfg.all_days)
        if what == "total":
            w = (lambda k: cfg.duration(k)) if cfg.fairness_unit == "hours" else (lambda k: 1)
            return sum(w(k) * self.has(n, t, k) for t in days for k in cfg.codes)
        if what == "nights":
            return sum(self.night(n, t) for t in days)
        if what == "combined":
            return sum(self.combined(n, t) for t in days)
        if what == "weekend":
            return sum(self.has(n, t, k) for t in days if cfg.is_weekend(t) for k in cfg.codes)
        if what in cfg.shifts:
            return sum(self.has(n, t, what) for t in days)
        if what in {g["id"] for g in cfg.groups}:
            return sum(self.has(n, t, k) for t in days for k in cfg.codes if cfg.group_of[k] == what)
        sys.exit(f"unknown balance measure '{what}'")

    def bool_ge(self, expr):
        """A BoolVar that must be 1 whenever expr >= 1."""
        if isinstance(expr, int):
            return 1 if expr >= 1 else 0
        c = self.m.NewBoolVar("")
        self.m.Add(c >= expr)
        return c

    def add_obj(self, label, weight, expr):
        if not (isinstance(expr, int) and expr == 0):
            self.obj.append((label, int(weight), expr))

    def guests(self, t, k):
        """Non-roster names holding cells of shift k on day t in --current."""
        day = (self.cur or {}).get("days", {}).get(str(t), {})
        return [n for n in names_in(day.get(k, [])) if not self.cfg.on_roster(n)]

    # ------------------------------------------------------------------ coverage
    def _coverage(self):
        cfg, m = self.cfg, self.m
        open_types = cfg.open_types()
        gaps, used = [], 0
        for t in cfg.all_days:
            day = (self.cur or {}).get("days", {}).get(str(t), {})
            for k in cfg.codes:
                g = len(self.guests(t, k))
                if g and k not in open_types:
                    sys.exit(f"day {t} {k}: '{self.guests(t, k)[0]}' is not on the roster and this shift "
                             f"has no open slots")
                if t not in self.model_days:
                    used += sum(1 for n in day.get(k, []) if n is None) + g
                    continue
                used += g
                need = cfg.slots(k) - g
                gap = 0
                if cfg.open_slots and k in open_types and need > 0:
                    gap = m.NewIntVar(0, need, f"open|{t}|{k}")
                    gaps.append(gap)
                miss = 0
                if "coverage" in self.soft and need > 0:
                    miss = m.NewIntVar(0, need, f"unfilled|{t}|{k}")
                    self.unfilled[t, k] = miss
                    self.add_obj("SOFTENED coverage: unfilled slots", BIG, miss)
                m.Add(sum(self.has(n, t, k) for n in self.names) + gap + miss == need)
        if cfg.open_slots:
            count = int(cfg.open_slots["count"])
            if used > count:
                sys.exit(f"{used} open slots already used or held by guests, but rules.json agrees {count}")
            m.Add(sum(gaps) == count - used)

    # ------------------------------------------------------------------ hard rules
    def _rules(self):
        cfg, m = self.cfg, self.m
        touch = set(self.model_days)
        for n in self.names:
            lo, hi = cfg.total_range(n)
            tot = self.measure(n, "total")
            for bound, sign in ((lo, 1), (hi, -1)):
                if bound is None:
                    continue
                if "totals" in self.soft:
                    s = m.NewIntVar(0, 1000, "")
                    m.Add(sign * (tot - bound) + s >= 0)
                    self.add_obj(f"SOFTENED totals: {n} {'below' if sign > 0 else 'above'} {bound}",
                                 BIG // 10, s)
                else:
                    m.Add(sign * (tot - bound) >= 0)
            for t in range(0, cfg.month_days):
                if t not in touch and t + 1 not in touch:
                    continue
                if cfg.data.get("no_morning_after_night", True):
                    e = self.night(n, t) + self.morning(n, t + 1)
                    if "rest" in self.soft:
                        self.add_obj(f"SOFTENED rest: {n} morning after night", BIG // 10, self.bool_ge(e - 1))
                    elif not isinstance(e, int):
                        m.Add(e <= 1)
                self._rest_across(n, t)
        for pair in cfg.data.get("never_together", []):
            a, b = pair["staff"]
            for t in self.model_days:
                for k in pair.get("shifts", cfg.codes):
                    m.Add(self.has(a, t, k) + self.has(b, t, k) <= 1)

    def _rest_across(self, n, t):
        """Forbid patterns on t and t+1 that overlap in time or leave less than
        `min_rest_hours` between the end of day t's work and day t+1's start."""
        if t < 1:
            return
        cfg = self.cfg
        rest = cfg.data.get("min_rest_hours", 0)
        pa = self.A.get((n, t), [self.const.get((n, t), ())])
        pb = self.A.get((n, t + 1), [self.const.get((n, t + 1), ())])
        for p in pa:
            for q in pb:
                if not p or not q:
                    continue
                end = max(cfg.times(t, c)[1] for c in p)
                start = min(cfg.times(t + 1, c)[0] for c in q)
                if start - end >= rest and not any(
                        a0 < b1 and b0 < a1 for a0, a1 in (cfg.times(t, c) for c in p)
                        for b0, b1 in (cfg.times(t + 1, c) for c in q)):
                    continue
                xa, xb = self.x.get((n, t, p), 1), self.x.get((n, t + 1, q), 1)
                if not (isinstance(xa, int) and isinstance(xb, int)):  # both fixed: checker reports it
                    self.m.Add(xa + xb <= 1)

    # ------------------------------------------------------------------ preferences
    def _preferences(self):
        cfg, days = self.cfg, self.model_days
        for pref in cfg.data.get("preferences", []):
            typ, w = pref["type"], pref.get("weight", 20)
            who = cfg.who(pref.get("staff", "all"))
            if typ == "pair_identical":
                a, b = who
                label = pref.get("label") or f"pair_identical: {a} & {b}"
                for t in days:
                    for k in cfg.codes:
                        diff = self.has(a, t, k) - self.has(b, t, k)
                        self.add_obj(label, w, self.bool_ge(diff))
                        self.add_obj(label, w, self.bool_ge(-diff))
                continue
            if typ == "balance":
                hi, lo = self.m.NewIntVar(0, 10000, ""), self.m.NewIntVar(0, 10000, "")
                for n in who:
                    v = self.measure(n, pref["measure"])
                    self.m.Add(hi >= v)
                    self.m.Add(lo <= v)
                self.add_obj(pref.get("label") or f"balance {pref['measure']} (max-min)", w, hi - lo)
                continue
            for n in who:
                label = pref.get("label") or f"{typ}: {n}"
                for t in days:
                    for term in self._pref_terms(typ, pref, n, t):
                        expr, weight = term if isinstance(term, tuple) else (term, w)
                        self.add_obj(label, weight, expr)

    def _pref_terms(self, typ, pref, n, t):
        """Penalty expressions for one person-day; an (expr, weight) pair overrides the weight."""
        cfg, w, last = self.cfg, pref.get("weight", 20), self.cfg.month_days
        if typ == "avoid_weekdays" and cfg.weekday(t) in pref["weekdays"]:
            yield self.work(n, t)
        elif typ == "avoid_days" and t in pref["days"]:
            yield self.work(n, t)
        elif typ == "avoid_shifts":
            yield sum(self.has(n, t, k) for k in pref["shifts"])
        elif typ == "prefer_shifts":
            yield sum(self.has(n, t, k) for k in cfg.codes if k not in pref["shifts"])
        elif typ == "day_off_after_night" and t < last:
            yield self.bool_ge(self.night(n, t) + self.work(n, t + 1) - 1)
        elif typ == "max_run" and t + pref["length"] <= last:
            L = pref["length"]
            yield self.bool_ge(sum(self.work(n, t + i) for i in range(L + 1)) - L)
        elif typ == "spread":
            k, win = pref["shift"], pref.get("window", 4)
            for g in range(1, win + 1):
                if t + g <= last:
                    yield (self.bool_ge(self.has(n, t, k) + self.has(n, t + g, k) - 1),
                           max(1, round(w * (win + 1 - g) / win)))
        elif typ == "prefer_combined_on" and cfg.weekday(t) not in pref["weekdays"]:
            yield self.combined(n, t)
        elif typ == "shift_before_combined" and t > 1:
            yield self.bool_ge(self.combined(n, t) - self.has(n, t - 1, pref["shift"]))

    def _change_penalty(self):
        if not self.cur:
            return
        w = int(self.cfg.data.get("change_weight", 120))
        for n in self.names:
            for t in self.model_days:
                pat = day_pattern(self.cur, t, n, self.cfg)
                if (n, t, pat) in self.x:
                    self.add_obj("changes from current schedule (person-days)", w, 1 - self.x[n, t, pat])

    def _hints(self, sched):
        if not sched:
            return
        for (n, t), pats in self.A.items():
            cur = day_pattern(sched, t, n, self.cfg)
            for pat in pats:
                self.m.AddHint(self.x[n, t, pat], 1 if pat == cur else 0)

    # ------------------------------------------------------------------ solution
    def schedule(self, value) -> dict:
        cfg = self.cfg
        out = {"year": cfg.year, "month": cfg.month, "days": {}}
        for t in cfg.all_days:
            prev = (self.cur or {}).get("days", {}).get(str(t))
            if t not in self.model_days:
                out["days"][str(t)] = prev or {k: [None] * cfg.slots(k) for k in cfg.codes}
                continue
            assigned = {k: self.guests(t, k) + [n for n in self.names
                                                if any(value(self.x[n, t, p]) for p in self.A[n, t] if k in p)]
                        for k in cfg.codes}
            out["days"][str(t)] = order_cells(cfg, assigned, prev)
        return out


class Saver(cp_model.CpSolverSolutionCallback):
    """Writes the best solution so far every few seconds."""

    def __init__(self, model: Model, path: str, every=5.0):
        super().__init__()
        self.model, self.path, self.every, self.last, self.count = model, path, every, 0.0, 0

    def on_solution_callback(self):
        self.count += 1
        if time.time() - self.last >= self.every:
            save_schedule(self.model.schedule(self.Value), self.path)
            self.last = time.time()
            print(f"  solution {self.count}: penalty {int(self.ObjectiveValue())} "
                  f"(bound {int(self.BestObjectiveBound())}) at {self.WallTime():.0f}s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rules")
    ap.add_argument("--out", required=True, help="schedule .json to write")
    ap.add_argument("--current", help="current schedule (.xlsx or .json) for repairs and locked days")
    ap.add_argument("--hint", help="schedule (.json or .xlsx) to start the search from")
    ap.add_argument("--time", type=float, default=300, help="time limit in seconds (default 300)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--soft", default="", help="comma list of coverage,totals,rest to soften (diagnosis)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    cfg = Config.load(args.rules)
    errors, _, _ = validate(cfg.data)
    if errors and not args.soft:
        print("rules.json has problems (run check_rules.py for details):")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    current = load_schedule(args.current, cfg)[0] if args.current else None
    if current:
        unknown = sorted(n for n in people(current) if not cfg.on_roster(n))
        if unknown and not cfg.open_slots:
            sys.exit(f"--current has names not on the roster: {unknown}. Fix the spelling in the sheet "
                     f"or add them to staff in rules.json.")
    hint = load_schedule(args.hint, cfg)[0] if args.hint else None

    t0 = time.time()
    model = Model(cfg, current, hint, [s for s in args.soft.split(",") if s])
    model.m.Minimize(sum(w * e for _, w, e in model.obj) if model.obj else 0)
    print(f"model: {len(model.names)} staff, {len(model.model_days)} days, {len(model.x)} pattern vars, "
          f"{len(model.obj)} penalty terms; built in {time.time() - t0:.1f}s", flush=True)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = args.time
    solver.parameters.num_workers = args.workers
    solver.parameters.random_seed = args.seed
    status = solver.Solve(model.m, Saver(model, args.out))
    name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        print(f"STATUS: {name} after {solver.WallTime():.0f}s")
        if status == cp_model.INFEASIBLE:
            print("No schedule satisfies every firm rule. Re-run with --soft coverage,totals,rest to see "
                  "which rules would have to give way, then offer the user the smallest relaxations.")
        else:
            print("No solution found in time. Try a longer --time, or --soft to find one faster.")
        sys.exit(2)

    save_schedule(model.schedule(solver.Value), args.out)
    print(f"STATUS: {name}  penalty {int(solver.ObjectiveValue())}  bound {int(solver.BestObjectiveBound())}  "
          f"time {solver.WallTime():.0f}s  -> {args.out}")
    paid = {}
    for label, w, e in model.obj:
        v = e if isinstance(e, int) else solver.Value(e)
        if v:
            cnt, pen = paid.get(label, (0, 0))
            paid[label] = (cnt + v, pen + w * v)
    if paid:
        print("Penalties paid (what gave way):")
        for label, (cnt, pen) in sorted(paid.items(), key=lambda kv: -kv[1][1]):
            print(f"  {label}: {cnt} x  (penalty {pen})")
    unf = [(t, k, solver.Value(v)) for (t, k), v in model.unfilled.items() if solver.Value(v)]
    if unf:
        print("Slots that cannot be filled: " + ", ".join(f"day {t} {k} x{c}" for t, k, c in unf))
    print("Next: build the sheet and run check_schedule.py on it before reporting.")


if __name__ == "__main__":
    main()
