# Intake: what to ask, and how requests map to rules

## What to collect

- **Roster:** names exactly as they should appear; who is away; who joins or leaves mid-month. Ask about gender only if a preference depends on it.
- **Shifts:** name, hours and slots per day for each one. Ask about hours early; overlaps and rest rules depend on them. Ask which date a shift crossing midnight belongs to. ("Night 12 AM-8 AM on the 5th" can mean the night of 5th→6th or the early hours of the 5th.)
- **Combined days:** which pairs of shifts one person may do on the same date, if any. Also ask who works only combined days and who never does.
- **Firm rules:** dated days off, banned shifts or weekdays, pairs who must never share a shift, rest rules, and days already worked (these get locked).
- **Preferences,** split into strong and soft.
- **Fairness:** the total range per person, and whether it is counted in **shifts or hours**. This matters when shifts have different lengths. Ask which balances matter: nights, weekends, ER vs ward. Confirm the weekend days.
- **Open slots:** whether any cells are left for people outside the roster (another department, agency staff, locums), how many, and of which shifts. Most rotas have none.

Restate everything as **Firm / Strong / Soft** and get a yes before building.

## Turning requests into rules.json

| The user says | Rule | Firm or soft |
|---|---|---|
| "Dr X is off on the 14th" | `days_off: [14]` | firm |
| "X would rather not work the 14th" | `avoid_days` preference | soft |
| "X has a part-time job (e.g. pharma rep) in the evenings" | `avoid_shifts: ["EP"]` preference. Use `forbidden_shifts` only if X truly cannot come. | soft (usually) |
| "X can't do nights" | `forbidden_shifts` with the night codes | firm |
| "X never works Fridays" / "prefers no Fridays" | `forbidden_weekdays` / `avoid_weekdays` | firm / soft |
| "X lives out of town, only does double days" | `mode: "combined_only"`, plus `singles` for any single shift they still take | firm |
| "X never does two shifts in a day" | `mode: "single_only"` | firm |
| "X and Y must not be on the same ER shift" | `never_together` with those shifts | firm |
| "X and Y want the same shifts" | `pair_identical` | strong |
| "X starts on the 15th" / "leaves on the 20th" | `available_from` / `available_to`, plus their own `total_range` | firm |
| "X must have the ER evening on the 12th" | `must_work` | firm |
| "Mornings where possible for X" | `prefer_shifts` with the morning codes | soft |
| "A day off after a night" | `day_off_after_night` | soft |
| "No more than 3 days in a row" | `max_run: 3` | soft |
| "Spread the evenings out" | `spread` on that shift | soft |
| "Everyone gets 21-22" | `total_range: [21, 22]` | firm |
| "Equal nights / weekends" | `balance` on `nights` / `weekend` | strong |
| "At least 11 hours between shifts" | `min_rest_hours: 11` | firm |
| "Nobody starts a morning after a night" | `no_morning_after_night` (on by default) | firm |
| "Leave 6 nights for the agency" | `open_slots: {"count": 6, "shifts": ["N"]}` | firm |
| "Days 1-10 already happened" | `lock_through_day: 10` and solve with `--current` | firm |

## Capacity

`check_rules.py` does the arithmetic: slots per day × days − open slots, compared with the sum of everyone's ranges and with what each person's available days can hold. Raise any impossible load with the user before solving.
