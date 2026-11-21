#!/usr/bin/env python3
"""Validate rules.json and check capacity before solving.

  python check_rules.py rules.json

Catches what would otherwise surface as a confusing solver failure: typos in
field names, names in preferences that are not on the roster, unknown shift
codes, and loads that cannot add up (more slots than the agreed totals allow,
or someone whose minimum is more than their available days can hold).
Ends with `RULES: ok` or `RULES: n problem(s)` (exit code 1). solve.py runs the
same checks and refuses to start on problems.
"""
from __future__ import annotations

import difflib
import itertools
import json
import sys

from schedule_io import WEEKDAYS, Config

TOP = {"title", "year", "month", "language", "rtl", "month_label", "sheet_name", "date_label",
       "day_label", "first_day", "last_day", "weekend", "fairness_unit", "total_range",
       "no_morning_after_night", "min_rest_hours", "shifts", "groups", "combos", "staff", "doctors",
       "never_together", "previous_month_nights", "lock_through_day", "locked_days",
       "change_weight", "open_slots", "preferences", "style", "notes"}
SHIFT = {"code", "label", "hours", "start", "end", "group", "kind", "slots"}
GROUP = {"id", "label", "layout", "unit_label", "color", "sub_color"}
PERSON = {"name", "mode", "singles", "combos", "days_off", "forbidden_shifts", "forbidden_weekdays",
          "available_from", "available_to", "total_range", "must_work", "notes"}
STYLE = {"font", "date_header", "border", "alt_row", "empty", "title_size", "column_width"}
PREFS = {  # type -> required fields (besides weight; `staff` defaults to "all")
    "pair_identical": {"staff"}, "avoid_weekdays": {"weekdays"}, "avoid_days": {"days"},
    "avoid_shifts": {"shifts"}, "prefer_shifts": {"shifts"}, "day_off_after_night": set(),
    "max_run": {"length"}, "spread": {"shift"}, "prefer_combined_on": {"weekdays"},
    "shift_before_combined": {"shift"}, "balance": {"measure"},
}
PREF_FIELDS = {"type", "weight", "staff", "label", "weekdays", "days", "shifts", "shift",
               "window", "length", "measure"}


def _unknown(keys, allowed, where, out):
    for k in sorted(set(keys) - allowed):
        hint = difflib.get_close_matches(k, allowed, n=1)
        out.append(f"{where}: unknown field '{k}'" + (f" (did you mean '{hint[0]}'?)" if hint else ""))


def validate(data: dict):
    """Return (errors, warnings, capacity_lines) for a rules.json dict."""
    errors, warnings, cap = [], [], []
    try:
        cfg = Config(data)
    except (KeyError, ValueError) as e:
        return [str(e)], warnings, cap
    codes = set(cfg.codes)
    names = set(cfg.person)
    _unknown(data, TOP, "rules.json", errors)
    if "doctors" in data:
        warnings.append("'doctors' is read as 'staff'; rename it to 'staff'")
    _unknown(data.get("style", {}), STYLE, "style", errors)
    for s in cfg.shift_list:
        _unknown(s, SHIFT, f"shift {s['code']}", errors)
        if s["end"] <= s["start"]:
            errors.append(f"shift {s['code']}: end must be after start (use 24+ for times after midnight)")
    groups = {g["id"] for g in cfg.groups}
    for g in data.get("groups", []):
        _unknown(g, GROUP, f"group {g.get('id', '?')}", errors)
    for c, g in cfg.group_of.items():
        if data.get("groups") and g not in groups:
            errors.append(f"shift {c}: group '{g}' is not in groups")
    for combo in cfg.combos:
        if not set(combo) <= codes:
            errors.append(f"combo {list(combo)} uses an unknown shift")
        elif any(cfg.times(1, a)[0] < cfg.times(1, b)[1] and cfg.times(1, b)[0] < cfg.times(1, a)[1]
                 for a, b in itertools.combinations(combo, 2)):
            warnings.append(f"combo {list(combo)} has overlapping hours and will never be used")
    for w in data.get("weekend", []):
        if w not in WEEKDAYS:
            errors.append(f"weekend: '{w}' is not one of {WEEKDAYS}")

    for p in cfg.staff:
        where = f"staff '{p['name']}'"
        _unknown(p, PERSON, where, errors)
        if p.get("mode", "any") not in ("any", "single_only", "combined_only"):
            errors.append(f"{where}: mode must be any, single_only or combined_only")
        for field in ("singles", "forbidden_shifts"):
            bad = set(p.get(field, [])) - codes
            if bad:
                errors.append(f"{where}: {field} has unknown shifts {sorted(bad)}")
        for combo in p.get("combos", []):
            if not set(combo) <= codes:
                errors.append(f"{where}: combo {combo} uses an unknown shift")
        bad = [d for d in p.get("days_off", []) if not 1 <= d <= cfg.month_days]
        if bad:
            errors.append(f"{where}: days_off {bad} are not in the month")
        for w in p.get("must_work", []):
            if w.get("shift") not in codes or not 1 <= w.get("day", 0) <= cfg.month_days:
                errors.append(f"{where}: must_work {w} needs a valid day and shift")
        for w in p.get("forbidden_weekdays", []):
            if w not in WEEKDAYS:
                errors.append(f"{where}: forbidden_weekdays '{w}' is not one of {WEEKDAYS}")

    for pair in data.get("never_together", []):
        missing = set(pair.get("staff", [])) - names
        if len(pair.get("staff", [])) != 2 or missing:
            errors.append(f"never_together {pair}: needs two roster names" +
                          (f"; not on roster: {sorted(missing)}" if missing else ""))
    missing = set(data.get("previous_month_nights", [])) - names
    if missing:
        errors.append(f"previous_month_nights: not on roster: {sorted(missing)}")

    for i, pref in enumerate(data.get("preferences", []), 1):
        typ = pref.get("type")
        where = f"preference {i} ({typ})"
        if typ not in PREFS:
            hint = difflib.get_close_matches(str(typ), PREFS, n=1)
            errors.append(f"{where}: unknown type" + (f" (did you mean '{hint[0]}'?)" if hint else ""))
            continue
        _unknown(pref, PREF_FIELDS, where, errors)
        for f in PREFS[typ] - set(pref):
            errors.append(f"{where}: missing '{f}'")
        missing = [n for n in cfg.who(pref.get("staff", "all")) if n not in names]
        if missing:
            errors.append(f"{where}: not on roster: {missing}")
        if typ == "pair_identical" and len(cfg.who(pref.get("staff"))) != 2:
            errors.append(f"{where}: needs exactly two names in 'staff'")
        for f in ("shifts",):
            bad = set(pref.get(f, [])) - codes
            if bad:
                errors.append(f"{where}: unknown shifts {sorted(bad)}")
        if "shift" in pref and pref["shift"] not in codes:
            errors.append(f"{where}: unknown shift '{pref['shift']}'")

    if cfg.open_slots:
        bad = cfg.open_types() - codes
        if bad:
            errors.append(f"open_slots: unknown shifts {sorted(bad)}")
        if "count" not in cfg.open_slots:
            errors.append("open_slots: needs 'count'")
    if errors:
        return errors, warnings, cap

    # ---------------------------------------------------------------- capacity
    days = cfg.month_days
    n_open = int((cfg.open_slots or {}).get("count", 0))
    hours = cfg.fairness_unit == "hours"
    per_day = sum(cfg.slots(c) * (cfg.duration(c) if hours else 1) for c in cfg.codes)
    need = per_day * days
    unit = "hours" if hours else "shifts"
    if n_open:
        if hours:
            warnings.append("open slots are not subtracted in the hours capacity check")
        else:
            need -= n_open
    cap.append(f"{need} {unit} to hand out ({per_day}/day x {days} days"
               + (f" - {n_open} open slots)" if n_open and not hours else ")"))
    los = [cfg.total_range(p["name"])[0] for p in cfg.staff]
    his = [cfg.total_range(p["name"])[1] for p in cfg.staff]
    if cfg.staff:
        cap.append(f"{len(cfg.staff)} staff: average {need / len(cfg.staff):.1f} {unit} each")
    if None not in los and sum(los) > need:
        errors.append(f"minimum totals add up to {sum(los)} {unit} but only {need} exist; lower some minimums")
    if None not in his and sum(his) < need:
        errors.append(f"maximum totals add up to {sum(his)} {unit} but {need} must be covered; "
                      f"raise some maximums, add staff or agree open slots")
    if None not in los and None not in his:
        cap.append(f"agreed ranges allow {sum(los)}-{sum(his)} {unit} in total")
    locked = cfg.locked_days()
    for p in cfg.staff:
        lo = cfg.total_range(p["name"])[0]
        if lo is None:
            continue
        free = [t for t in cfg.all_days
                if t not in p.get("days_off", [])
                and p.get("available_from", 1) <= t <= p.get("available_to", days)
                and cfg.weekday(t) not in p.get("forbidden_weekdays", [])]
        allowed = [c for c in cfg.codes if c not in p.get("forbidden_shifts", [])]
        if not allowed:
            errors.append(f"staff '{p['name']}': every shift is forbidden")
            continue
        per = (max(cfg.duration(c) for c in allowed) if hours else 1)
        two = p.get("mode", "any") != "single_only" and (p.get("combos", cfg.combos) or [])
        top = len(free) * per * (2 if two else 1)
        if not locked and top < lo:
            errors.append(f"staff '{p['name']}': minimum {lo} {unit} but at most {top} fit in their "
                          f"{len(free)} available days")
    return errors, warnings, cap


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            sys.exit(f"rules.json is not valid JSON: {e}")
    errors, warnings, cap = validate(data)
    for line in cap:
        print(line)
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"problem: {e}")
    print("RULES: ok" if not errors else f"RULES: {len(errors)} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
