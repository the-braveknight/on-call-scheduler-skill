---
name: on-call-scheduler
description: Builds and repairs on-call and shift rotas. Use when someone wants a monthly duty rota for doctors, residents, nurses or other staff made from names, shift times, days off, rules and preferences; wants an existing rota checked for broken rules or fairness; or needs a swap, a day off, someone joining or leaving mid-month, or shifts redistributed. Solves with OR-Tools CP-SAT, writes an Excel sheet in Arabic or English, and re-checks every rule from the finished file. Not for appointment booking, room or equipment scheduling, or payroll. Applies even when the user never says schedule, such as a pasted list of names and days off or a request for a جدول خفارات.
license: MIT
metadata:
  author: Zaid Rahhawi
  tags: scheduling, rota, on-call, healthcare, or-tools
---

# On-call scheduler

## Purpose

Turns a department's people, shifts and rules into a monthly rota that meets every firm rule, honours as many preferences as possible, and says plainly what gave way. Everything agreed with the user goes into one `rules.json`. The bundled scripts validate it, solve it, write the sheet, and re-check the finished file. Any department, shift pattern or language works; only `rules.json` changes.

Terms used throughout:
- **Staff:** the people being scheduled.
- **Shift:** a named block of hours with a number of **slots** (cells) per day.
- **Combined day:** two shifts on one date.
- **Firm rules** must hold. **Preferences** are weighted penalties.
- **Open slots:** cells deliberately left for people outside the roster (agency staff, another department). They are optional.

## Examples

Two starting points in `assets/`:

| File | Shows |
|---|---|
| `rules.ward-er-ar.json` | Two wards and an ER, 12- and 8-hour shifts, combined days, combined-only staff, an Arabic right-to-left sheet |
| `rules.nursing-en.json` | Three 8-hour shifts, an 11-hour rest rule, agency night slots, a part-time nurse, an English sheet |

Typical requests:
- "Make January's rota for these 14 residents; Sara is off 10-12, Omar never does nights."
- "Dr Ali can't work on the 20th anymore, fix the table and change as little as possible."
- "Who can swap with Sara on Friday night?"
- "Is this rota fair on nights and weekends?"

## Principles

- **Settle the rules before building.** A rota built on half-agreed rules gets rebuilt. When the user says not to build until they approve, restate the rules and wait.
- **The solver places shifts.** Hand edits break as soon as one rule changes.
- **Only the checker decides correctness.** `check_schedule.py` reads the delivered .xlsx and imports nothing from the solver. Report "all rules met" only after it prints `ERRORS: none`.
- **Small requests get small changes.** People plan around the published sheet, so a swap or a day off moves a handful of cells, never the month.
- **Say what gave way,** with names and dates. When something is impossible, show it and offer the smallest relaxations. A rule is never dropped silently.
- **Prefer preferences.** A rule is firm only when breaking it is unacceptable. Too many firm rules make the month unsolvable and hide trade-offs the user should see.

## Troubleshooting

- A shift crossing midnight has two possible dates. "Night 12 AM-8 AM on the 5th" means `start: 24` for the night of 5th→6th, or `start: 0` for the early hours of the 5th. The choice changes which combined days and rest gaps are legal, so ask.
- A `balance` that includes someone who can't take part, such as a `nights` balance with a person who never works nights, can never close. Leave such people out of it.
- A combined-only person's total is 2 × combined days + single shifts. An odd total needs an odd number of singles, so give them a range rather than one number.
- A 300-second solve outlasts a normal command timeout. Run it in the background or with a longer timeout. The best solution so far is saved every few seconds.
- A name in the sheet that isn't on the roster is an error unless open slots exist. It is usually a typo, which the checker reports with the cell.
- Rebuilding a file someone else edited loses their formatting. Use `build_xlsx.py --onto` to change only the needed cells.
- Quick Look previews (`qlmanage`) ignore right-to-left, so an Arabic sheet's columns appear mirrored there; the file itself is correct.

## Prerequisites

- Python 3 with `ortools` and `openpyxl`: `python3 -c "import ortools, openpyxl" || pip install ortools openpyxl` (add `--break-system-packages` on a managed Python). ortools has no wheels for the newest Python releases. If pip finds none, run `uv venv --python 3.12 .venv && uv pip install --python .venv ortools openpyxl` and use `.venv/bin/python`.
- The [related skill](#related-skills) `xlsx`, only for work beyond the standard sheet; ask the user once to install it if missing (`npx skills add <source> --skill xlsx`) and carry on.

## Available Scripts

Each is in this skill's `scripts/`. Run them by full path from the user's folder, where the working files live. Read only their output, not their code. Each exits non-zero on failure.

| Script | Purpose | Arguments |
|---|---|---|
| `scripts/check_rules.py` | Validates rules.json: typos with suggestions, unknown names, impossible loads, capacity | `rules.json` |
| `scripts/solve.py` | Solves or repairs the month; prints what gave way | `rules.json --out s.json [--current rota.xlsx] [--hint s.json] [--time 300] [--soft coverage,totals,rest]` |
| `scripts/build_xlsx.py` | Writes the sheet, or edits an existing workbook in place | `rules.json s.json out.xlsx [--onto existing.xlsx]` |
| `scripts/check_schedule.py` | Re-checks every rule from the .xlsx; per-person table, what gave way | `rules.json rota.xlsx [--source previous.xlsx] [--json report.json]` |
| `scripts/diff_schedules.py` | Before/after table of changed cells | `rules.json before.xlsx after.xlsx` |

## Limitations

- One month per run, with the same shifts, hours and slots on every day of that month.
- One sheet per rota; no totals section, charts or extra sheets unless built separately.
- Rules `rules.json` can't express need code in both `solve.py` and `check_schedule.py` ([extending](references/modeling.md#adding-a-rule-that-rulesjson-doesnt-cover)).

## References

Read a reference only when the task reaches its row or a checklist names it.

| Reference | Read when |
|---|---|
| [intake.md](references/intake.md) | Gathering the rules, or turning a request into a rule |
| [rules-format.md](references/rules-format.md) | Writing or changing rules.json |
| [modeling.md](references/modeling.md) | A solve is infeasible or slow, or a rule needs new code |
| [repair.md](references/repair.md) | Changing a published rota, a swap question, or checking a file someone sent back |
| [house-style.md](references/house-style.md) | The sheet's layout, colours or language |

## Related skills

Load it when its task comes up; this skill's layout and rules win over its examples:
- Spreadsheet work beyond the standard rota sheet, such as charts, summaries or extra sheets: `xlsx` ([source](https://github.com/anthropics/skills))

## Instructions

Copy the task's checklist into the response and tick items off when done. Each `.md` file named is in `references/`.

**New rota**

```
- [ ] Intake: roster, shifts and hours, combined days, firm rules, preferences, fairness, open slots (intake.md)
- [ ] Restate the rules as Firm / Strong / Soft and get a yes
- [ ] Write rules.json from the closer example in assets/ (rules-format.md)
- [ ] scripts/check_rules.py prints RULES: ok; fix and re-run until it does
- [ ] scripts/solve.py, in the background for long runs; on INFEASIBLE re-run with --soft and offer options (modeling.md)
- [ ] scripts/build_xlsx.py; render a preview when the layout changed (house-style.md)
- [ ] scripts/check_schedule.py prints ERRORS: none; fix, rebuild and re-check until it does
- [ ] Report: pass or fail in one line, per-person table, rules met, what gave way, the next small fix
```

**Change a published rota**

```
- [ ] Update rules.json and set lock_through_day (repair.md)
- [ ] scripts/check_rules.py prints RULES: ok
- [ ] scripts/solve.py --current rota.xlsx
- [ ] scripts/build_xlsx.py --onto rota.xlsx
- [ ] scripts/check_schedule.py --source rota.xlsx prints ERRORS: none
- [ ] Show the before/after table from scripts/diff_schedules.py
```

**Answer a question about a rota**

```
- [ ] Read the current .xlsx with scripts/check_schedule.py, never from memory of a solve
- [ ] For a swap question, test each one-for-one exchange with the checker and list those that pass, with their downsides (repair.md)
```
