"""Shared helpers for the on-call-scheduler scripts.

Everything more than one script needs lives here, so the solver, the sheet
builder and the checker agree on dates, shift times, names and the column
layout. The checker never imports the solver; it reads the finished file
through `read_xlsx`.

Data shapes
-----------
rules.json -> `Config` (format: references/rules-format.md)
schedule   -> {"year": 2026, "month": 12,
               "days": {"1": {"WA": ["Ali", "Sara"], "EN": ["Omar", null], ...}, ...}}
              Each list is in column order: index i is the i-th column of that
              shift (for a by_unit group, unit i+1). null is an empty cell.
"""
from __future__ import annotations

import calendar
import datetime as dt
import difflib
import json
import re
from pathlib import Path

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
LANG = {
    "ar": {
        "weekdays": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
        "months": ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران",
                   "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"],
        "date": "التاريخ", "day": "اليوم", "title": "جدول الخفارات", "sheet": "الجدول", "shifts": "الخفارات",
    },
    "en": {
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "months": list(calendar.month_name)[1:],
        "date": "Date", "day": "Day", "title": "Duty rota", "sheet": "Rota", "shifts": "Shifts",
    },
}
LRM = "‎"  # left-to-right mark: keeps English hours in order inside Arabic text
FIRST_DATA_ROW = 5
MORNING_KINDS = {"morning", "day"}  # kinds that may not follow a night


# --------------------------------------------------------------------------- names
def norm_name(value) -> str:
    """Normalise a cell value to a comparable name: first line only, no
    direction marks or tatweel, one alef form, single spaces."""
    if value is None:
        return ""
    s = str(value).split("\n")[0]
    s = s.replace("‎", "").replace("‏", "").replace("ـ", "")
    s = re.sub("[أإآ]", "ا", s)
    return re.sub(r"\s+", " ", s).strip()


def name_key(value) -> str:
    """A looser key, used only to match spelling variants to the roster."""
    s = norm_name(value).replace("ة", "ه").replace("ى", "ي")
    s = re.sub(r"^(د\.?|دكتور|Dr\.?)\s*", "", s, flags=re.I)
    return s.replace(" ", "").lower()


# --------------------------------------------------------------------------- config
class Config:
    """rules.json with derived lookups. Structural problems raise ValueError;
    check_rules.py does the fuller validation and capacity check."""

    def __init__(self, data: dict, path: str | None = None):
        self.data = data
        self.path = path
        self.year = int(data["year"])
        self.month = int(data["month"])
        self.month_days = calendar.monthrange(self.year, self.month)[1]
        self.first_day = int(data.get("first_day", 1))
        self.last_day = int(data.get("last_day", self.month_days))
        self.weekend = set(data.get("weekend", ["Fri", "Sat"]))
        self.fairness_unit = data.get("fairness_unit", "shifts")
        self.language = data.get("language", "en")
        self.lang = LANG.get(self.language, LANG["en"])
        self.rtl = bool(data.get("rtl", self.language == "ar"))
        self.shift_list = data["shifts"]
        self.shifts = {s["code"]: s for s in self.shift_list}
        self.codes = [s["code"] for s in self.shift_list]
        self.group_of = {s["code"]: s.get("group", "all") for s in self.shift_list}
        self.groups = data.get("groups") or [
            {"id": g, "label": self.lang["shifts"] if g == "all" else g, "layout": "by_shift"}
            for g in dict.fromkeys(self.group_of.values())]
        self.combos = [tuple(c) for c in data.get("combos", [])]
        self.staff = data.get("staff", data.get("doctors", []))
        self.person = {p["name"]: p for p in self.staff}
        self._roster = {name_key(p["name"]): p["name"] for p in self.staff}
        self.open_slots = data.get("open_slots") or None
        self._check()

    @classmethod
    def load(cls, path) -> "Config":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), str(path))

    def _check(self):
        problems = []
        for s in self.shift_list:
            for key in ("code", "label", "start", "end", "kind", "slots"):
                if key not in s:
                    problems.append(f"shift {s.get('code', '?')} is missing '{key}'")
        names = [p.get("name") for p in self.staff]
        if None in names:
            problems.append("a staff entry has no 'name'")
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            problems.append(f"duplicate staff names: {sorted(dupes)}")
        if len({name_key(n) for n in names if n}) != len([n for n in names if n]):
            problems.append("two staff names differ only by spelling; make them distinct")
        if problems:
            raise ValueError("rules.json problems:\n  " + "\n  ".join(problems))

    # calendar ---------------------------------------------------------------
    def date(self, t: int) -> dt.date:
        return dt.date(self.year, self.month, t)

    def weekday(self, t: int) -> str:
        return WEEKDAYS[self.date(t).weekday()]

    def weekday_label(self, t: int) -> str:
        return self.lang["weekdays"][self.date(t).weekday()]

    def month_label(self) -> str:
        return self.data.get("month_label", f"{self.lang['months'][self.month - 1]} {self.year}")

    def is_weekend(self, t: int) -> bool:
        return self.weekday(t) in self.weekend

    @property
    def all_days(self):
        return range(1, self.month_days + 1)

    @property
    def solve_days(self):
        return range(self.first_day, self.last_day + 1)

    def locked_days(self) -> set:
        lt = int(self.data.get("lock_through_day", 0))
        return set(self.data.get("locked_days", [])) | set(range(1, lt + 1))

    # shifts -----------------------------------------------------------------
    def slots(self, code: str) -> int:
        return int(self.shifts[code]["slots"])

    def times(self, t: int, code: str):
        """(start, end) of shift `code` on day t as absolute hours (t * 24 + hour).

        Hours count from midnight at the start of the shift's date, so start 24
        means midnight at the end of that day (the night of t -> t+1). Absolute
        hours turn overlaps and rest gaps across midnight into plain arithmetic.
        """
        s = self.shifts[code]
        return t * 24 + s["start"], t * 24 + s["end"]

    def duration(self, code: str) -> int:
        return self.shifts[code]["end"] - self.shifts[code]["start"]

    def kind(self, code: str) -> str:
        return self.shifts[code]["kind"]

    def is_night(self, code) -> bool:
        return self.kind(code) == "night"

    def is_morning(self, code) -> bool:
        return self.kind(code) in MORNING_KINDS

    def open_types(self) -> set:
        return set((self.open_slots or {}).get("shifts", self.codes))

    # staff ------------------------------------------------------------------
    def resolve(self, raw):
        """Map a cell value to a roster name. Returns (name, how): 'exact',
        'variant' (spelling fixed), 'unknown' (not on the roster) or 'empty'."""
        n = norm_name(raw)
        if not n:
            return None, "empty"
        if n in self.person:
            return n, "exact"
        for p in self.staff:
            if norm_name(p["name"]) == n:
                return p["name"], "exact"
        k = name_key(n)
        if k in self._roster:
            return self._roster[k], "variant"
        close = difflib.get_close_matches(k, list(self._roster), n=1, cutoff=0.88)
        if close:
            return self._roster[close[0]], "variant"
        return n, "unknown"

    def on_roster(self, name) -> bool:
        return name in self.person

    def who(self, spec) -> list:
        """A preference's `staff` field: a name, a list of names, or "all"."""
        if spec in (None, "all"):
            return [p["name"] for p in self.staff]
        return [spec] if isinstance(spec, str) else list(spec)

    def total_range(self, name):
        lo, hi = self.person[name].get("total_range", self.data.get("total_range", [None, None]))
        return lo, hi

    # layout -----------------------------------------------------------------
    def columns(self):
        """Sheet columns after date and day, in order. Each item:
        {"code", "index", "group", "sub"}; `index` is the position in that
        shift's list for the day."""
        cols = []
        for g in self.groups:
            codes = [c for c in self.codes if self.group_of[c] == g["id"]]
            if g.get("layout") == "by_unit":
                unit_label = g.get("unit_label", g["label"])
                for i in range(max((self.slots(c) for c in codes), default=0)):
                    for c in codes:
                        if i < self.slots(c):
                            cols.append({"code": c, "index": i, "group": g["id"],
                                         "sub": f"{unit_label} {i + 1} {self.shifts[c]['label']}"})
            else:
                for c in codes:
                    for i in range(self.slots(c)):
                        cols.append({"code": c, "index": i, "group": g["id"],
                                     "sub": self.shifts[c]["label"]})
        return cols


# --------------------------------------------------------------------------- schedule helpers
def names_in(cells):
    return [n for n in cells if n is not None]


def day_pattern(schedule: dict, t: int, name: str, cfg: Config | None = None) -> tuple:
    """Shift codes `name` works on day t (in config order when cfg is given)."""
    day = schedule["days"].get(str(t), {})
    codes = cfg.codes if cfg else list(day)
    return tuple(c for c in codes if name in day.get(c, []))


def people(schedule: dict) -> set:
    return {n for day in schedule["days"].values() for cells in day.values() for n in names_in(cells)}


def load_schedule(path, cfg: Config):
    """Load a schedule from .json or .xlsx. Returns (schedule, info)."""
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        return read_xlsx(p, cfg)
    with open(p, encoding="utf-8") as f:
        return json.load(f), {"variants": {}, "unknown": set(), "cells": {}, "warnings": []}


def save_schedule(schedule: dict, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(schedule, f, ensure_ascii=False, indent=1)


def order_cells(cfg: Config, assigned: dict, previous: dict | None = None) -> dict:
    """Place names into column positions for one day.

    `assigned` maps shift code -> names (any order); missing names become empty
    cells. Each name keeps the column it had in `previous` where possible (so a
    repair shows only real changes), and someone on two shifts of a by_unit
    group (ward morning + ward night) gets the same unit for both.
    """
    previous = previous or {}
    out = {}
    for g in cfg.groups:
        codes = [c for c in cfg.codes if cfg.group_of[c] == g["id"]]
        cells = {c: [None] * cfg.slots(c) for c in codes}
        pending = {c: names_in(assigned.get(c, [])) for c in codes}

        def prev_index(name, c):
            lst = previous.get(c, [])
            return lst.index(name) if name in lst else None

        if g.get("layout") == "by_unit":
            both = {}
            for c in codes:
                for n in pending[c]:
                    both.setdefault(n, []).append(c)
            for n, cs in both.items():
                if len(cs) < 2:
                    continue
                cand = [prev_index(n, c) for c in cs if prev_index(n, c) is not None]
                cand += list(range(max(len(cells[c]) for c in cs)))
                for i in cand:
                    if all(i < len(cells[c]) and cells[c][i] is None for c in cs):
                        for c in cs:
                            cells[c][i] = n
                            pending[c].remove(n)
                        break
        for c in codes:
            rest = []
            for n in pending[c]:
                i = prev_index(n, c)
                if i is not None and i < len(cells[c]) and cells[c][i] is None:
                    cells[c][i] = n
                else:
                    rest.append(n)
            for n in rest:
                cells[c][cells[c].index(None)] = n
        out.update(cells)
    return out


# --------------------------------------------------------------------------- xlsx
def _day_of(value, cfg: Config):
    if value is None:
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        return value.day
    if isinstance(value, (int, float)):
        v = int(value)
        return v if 1 <= v <= cfg.month_days else None
    m = re.match(r"\s*(\d{1,2})(?:\D|$)", str(value))
    if m and 1 <= int(m.group(1)) <= cfg.month_days:
        return int(m.group(1))
    return None


def read_xlsx(path, cfg: Config, sheet: str | None = None):
    """Rebuild the schedule from the cells of a workbook in the house layout.

    Returns (schedule, info) where info has:
      variants: {spelling found: roster name} that were fixed
      unknown:  names not on the roster (typos, new staff, or guests in open slots)
      cells:    {(t, code, index): "D7"} for reporting
      warnings: header mismatches and unreadable rows
    """
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    cols = cfg.columns()
    info = {"variants": {}, "unknown": set(), "cells": {}, "warnings": []}

    for j, col in enumerate(cols):
        head = norm_name(ws.cell(row=FIRST_DATA_ROW - 1, column=3 + j).value)
        want = norm_name(col["sub"])
        if head and want and head != want:
            info["warnings"].append(f"column {3 + j}: header '{head}' but rules.json expects '{want}'")

    sched = {"year": cfg.year, "month": cfg.month, "days": {}}
    for r in range(FIRST_DATA_ROW, ws.max_row + 1):
        t = _day_of(ws.cell(row=r, column=1).value, cfg)
        if t is None:
            continue
        if str(t) in sched["days"]:
            info["warnings"].append(f"row {r}: day {t} appears twice; kept the first")
            continue
        day = {c: [] for c in cfg.codes}
        for j, col in enumerate(cols):
            cell = ws.cell(row=r, column=3 + j)
            info["cells"][(t, col["code"], len(day[col["code"]]))] = cell.coordinate
            name, how = cfg.resolve(cell.value)
            if how == "variant":
                info["variants"][norm_name(cell.value)] = name
            elif how == "unknown":
                info["unknown"].add(name)
            day[col["code"]].append(name)
        sched["days"][str(t)] = day
    missing = [t for t in cfg.all_days if str(t) not in sched["days"]]
    if missing:
        info["warnings"].append(f"no row found for days {fmt_days(missing)}")
    return sched, info


def fmt_days(days) -> str:
    """[1, 2, 3, 5, 7, 8] -> '1-3, 5, 7-8'"""
    days = sorted(set(days))
    out, i = [], 0
    while i < len(days):
        j = i
        while j + 1 < len(days) and days[j + 1] == days[j] + 1:
            j += 1
        out.append(str(days[i]) if i == j else f"{days[i]}-{days[j]}")
        i = j + 1
    return ", ".join(out)
