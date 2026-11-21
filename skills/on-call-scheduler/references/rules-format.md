# rules.json format

One file holds everything agreed with the user. Every script reads it, so a rule written here is enforced by the solver and tested by the checker. `check_rules.py` validates it. Two working examples are in `assets/`.

## Contents
- Month, language and layout
- Shifts and the date convention
- Staff
- Firm rules
- Open slots (optional)
- Preferences
- Choosing weights
- Style

## Month, language and layout

| Field | Meaning |
|---|---|
| `title` | Sheet title (row 1). |
| `year`, `month` | The month being scheduled. |
| `language` | `"ar"` or `"en"` (default). Sets weekday and month names, the header text and the default text direction. |
| `rtl` | Right-to-left sheet. Default: true for Arabic. |
| `month_label` | Row 2 text. Default: month name + year in the chosen language. |
| `first_day`, `last_day` | The range the solver may change. Default: the whole month. |
| `weekend` | Default `["Fri","Sat"]`. Weekdays are written `Mon`…`Sun`. |
| `fairness_unit` | `"shifts"` (default) or `"hours"`. Used by `total_range` and the `total` balance. |
| `total_range` | `[lo, hi]` per person for the whole month, locked days included. |
| `groups` | Optional column groups, in order: `{"id","label","layout","unit_label","color","sub_color"}`. With `layout: "by_unit"` the columns read Ward 1 morning, Ward 1 night, Ward 2 morning…; with `"by_shift"`, all slots of a shift sit side by side. Without `groups`, every shift goes under one header. |
| `sheet_name`, `date_label`, `day_label` | Optional overrides for the header text. |

## Shifts and the date convention

```json
{"code": "EN", "label": "طوارئ ليلي", "hours": "12 AM - 8 AM",
 "start": 24, "end": 32, "group": "er", "kind": "night", "slots": 2}
```

- `start`/`end` are hours counted from midnight at the **start** of the shift's date. `start: 24` means midnight at the end of that day, so "EN on the 5th" is the night of 5th→6th. If the department dates that shift by the morning it ends, use `start: 0, end: 8` instead. Ask the user which.
- `kind`: `morning`, `day`, `evening` or `night`. "No morning after a night" forbids a `morning` or `day` shift right after a `night`. Nights are counted by `kind`.
- `hours`: the header text.
- `group`: which column group the shift belongs to (optional).
- `slots`: cells per day. Each shift has the same hours and slots every day of the month.

`combos` lists the allowed combined days, e.g. `[["EA","WN"],["WA","WN"]]`. Leave it out if nobody works two shifts on one date. A combo whose hours overlap is never used.

## Staff

```json
{"name": "مصطفى أحمد", "mode": "combined_only", "singles": ["EP"],
 "days_off": [3, 4], "forbidden_shifts": ["WN"], "forbidden_weekdays": ["Fri"],
 "available_from": 10, "available_to": 31, "total_range": [12, 13],
 "must_work": [{"day": 12, "shift": "EP"}], "combos": [["EA","WN"]]}
```

| Field | Firm rule |
|---|---|
| `name` | Exactly as it should appear in the sheet. |
| `mode` | `any` (default), `single_only` (never two shifts on one date) or `combined_only` (works only combined days, plus any `singles` listed). |
| `singles`, `combos` | Override the allowed single shifts and combined days for this person. |
| `days_off` | Dates with no shift at all. |
| `forbidden_shifts`, `forbidden_weekdays` | Never these shifts / never on these weekdays. |
| `available_from`, `available_to` | Joining or leaving mid-month. Give such a person their own `total_range`. |
| `total_range` | Overrides the global range. |
| `must_work` | A shift they must have on a given date. |
| `notes` | Free text; ignored by the scripts. |

Hours someone can't work because of another job are expressed as shifts: `avoid_shifts` (a preference) or `forbidden_shifts` (firm).

## Firm rules

| Field | Meaning |
|---|---|
| `no_morning_after_night` | Default `true`. |
| `min_rest_hours` | Minimum gap between the end of one date's work and the start of the next date's work. Default 0. A combined day on one date counts as one block. |
| `previous_month_nights` | Names who worked the last night of the previous month, so they get no morning on the 1st. |
| `never_together` | `[{"staff": [a, b], "shifts": ["EA","EP","EN"]}]` |
| `lock_through_day`, `locked_days` | Days already worked; copied unchanged from `--current`. |
| `change_weight` | Penalty per changed person-day in a repair (default 120). |

Overlapping hours, on one date or across midnight, are always forbidden.

## Open slots (optional)

```json
"open_slots": {"count": 6, "shifts": ["N"]}
```

The solver leaves exactly `count` cells of those shifts empty for people outside the roster. Leave this out when the roster covers everything, which is the usual case. When open slots exist, a name in the sheet that isn't on the roster is read as a guest filling one: it counts toward `count`, stays in place during repairs, and is still checked for overlaps and rest. Without open slots, an unknown name is an error (usually a typo).

## Preferences

Each preference is `{"type": ..., "weight": W, "staff": ..., ...}`. `staff` is a name, a list of names, or `"all"` (the default). An optional `label` names it in the solver output.

| type | Extra fields | Penalised per… |
|---|---|---|
| `pair_identical` | `staff: [a, b]` | shift where one works and the other doesn't |
| `avoid_weekdays` | `weekdays` | date worked on those weekdays |
| `avoid_days` | `days` | requested day off that is worked |
| `avoid_shifts` | `shifts` | shift of those types |
| `prefer_shifts` | `shifts` | shift not in the list |
| `day_off_after_night` | – | date worked right after a night |
| `max_run` | `length` | window of `length`+1 consecutive working dates |
| `spread` | `shift`, `window` (default 4) | two of that shift within `window` dates (closer costs more) |
| `prefer_combined_on` | `weekdays` | combined day on any other weekday |
| `shift_before_combined` | `shift` | combined day without that shift the date before |
| `balance` | `measure` | unit of (max − min) across `staff` |

`balance` measures: `total`, `nights`, `combined`, `weekend`, a group id (e.g. `er`) or a shift code. Leave out people who can't take part. For example, someone who never works nights shouldn't be in a `nights` balance, or the range can never close.

## Choosing weights

Weights that have worked:

| Kind of preference | Weight |
|---|---|
| Near-firm | 150-300 |
| Strong | 60-150 |
| Soft | 5-40 |
| `balance` (per unit) | 100-500 |
| Repair `change_weight` | 120 |

If one preference keeps losing to a weaker one, adjust the weights, and tell the user about the trade-off.

## Style

An optional `style` object overrides the sheet defaults: `font`, `date_header`, `border`, `alt_row`, `empty`, `title_size`, `column_width`. Group colours are set on each group.
