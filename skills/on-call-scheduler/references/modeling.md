# How the solver works, and how to extend it

## The model

Every person-day picks **exactly one pattern** from that person's allowed list:
- `()` means off
- `('WA',)` is a single shift
- `('EA','WN')` is a combined day

`Model.allowed()` in `solve.py` builds that list. It removes days off, availability limits, forbidden shifts and weekdays, `must_work` and overlapping combos. As a result, most firm rules never become constraints at all. Days outside the model (locked days, or days outside `first_day`..`last_day`) are constants taken from `--current`.

Helper expressions (`has`, `work`, `night`, `morning`, `combined`, `measure`) work on model and constant days alike. That means rules spanning a locked day and a free one (e.g. no morning on the 11th after a night on the locked 10th) need no special case.

Constraints:
- **coverage:** per day and shift, staff on it + guests + open slots = slots
- **totals:** within the agreed range
- **no morning after a night**
- **no overlapping hours** across midnight, and `min_rest_hours` between dates
- **never_together**

Preferences become `(label, weight, expression)` terms in one minimised objective. The solver prints how much each label cost, which is the raw material for "what gave way".

## Adding a rule that rules.json doesn't cover

1. Add it in `solve.py`: a hard rule in `_rules()`, a penalty in `_preferences()`, or a pattern filter in `allowed()`. Build it from the helper expressions. For a penalty, use `self.bool_ge(expr)` for "1 when expr ≥ 1" and `self.add_obj(label, weight, expr)`.
2. Add the matching test in `check_schedule.py`: hard rules go in `staff_rules()` or `hours()`, preferences in `preferences()`. The checker reads only the sheet, so it re-derives the rule from the cells. Do not import from `solve.py`.
3. Prefer a new field in rules.json over a hard-coded name. Add the field to the allowed lists in `check_rules.py`, or the validator rejects it as a typo, and note it in `rules-format.md`.

Put every new constraint in an explicit loop of its own. When a script is patched by text replacement, a line can end up inside the wrong loop and apply to one day only. Catching that kind of slip is part of what the checker is for.

## Solver tips

- **Hard pairs can make feasibility slow to find.** Keep pair-matching as a heavy `pair_identical` penalty (~300) rather than a hard rule. Re-run with `--hint` from the last result until the mismatches reach 0.
- **Improve in passes:** `--hint previous.json --time 600`. Every run saves its best solution as it goes.
- **Infeasible:** `--soft coverage,totals,rest` turns those firm rules into huge penalties. The output names the slots that can't be filled (left empty with a grey fill in the sheet), the people outside their range, or the rest breaks. Test the user's relaxation options one at a time and report them. Don't drop a rule silently.
- **Days off and patterns are not softened by `--soft`.** If those are the suspects, try removing them one at a time in a copy of rules.json.
- **Pairs with unequal days off:** if one partner is off on a day the other works, their totals must differ by that amount, or they must split on another day.
- **Slow models:** `--workers 8` is the default. Fewer penalty terms (e.g. smaller `spread` windows) speed things up more than extra time does.
- Never kill processes with `pkill -f <name>` when that name also appears in the current command line; it kills the shell running it.
