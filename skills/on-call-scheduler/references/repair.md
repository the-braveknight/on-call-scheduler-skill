# Changes during the month

People plan around the published sheet, so a change (a swap, a day off, someone joining, leaving or returning) should move as few cells as possible.

## Minimal repair

Copy and tick:

```
- [ ] rules.json updated, lock_through_day set; check_rules.py prints RULES: ok
- [ ] solve.py --current rota.xlsx
- [ ] build_xlsx.py --onto rota.xlsx
- [ ] check_schedule.py --source rota.xlsx prints ERRORS: none
- [ ] before/after table from diff_schedules.py shown to the user
```

1. Update `rules.json` (the new day off, `available_from`/`available_to`, etc.). Set `lock_through_day` to the last day already worked.
2. Solve against the current sheet:
   ```bash
   python3 scripts/solve.py rules.json --out new.json --current rota.xlsx --time 120
   ```
   Locked days are copied as they are. Every changed person-day costs `change_weight`, and each name keeps its column where it can. Guests in open slots stay where they are. If the sheet has a name that isn't on the roster and there are no open slots, the solver stops: fix the spelling or add the person first.
3. Write the result. Editing in place keeps the file's formatting and any edits the user made:
   ```bash
   python3 scripts/build_xlsx.py rules.json new.json rota_v2.xlsx --onto rota.xlsx
   ```
4. Check against the previous version. This also confirms the locked days did not move:
   ```bash
   python3 scripts/check_schedule.py rules.json rota_v2.xlsx --source rota.xlsx
   ```
5. Show the before/after table:
   ```bash
   python3 scripts/diff_schedules.py rules.json rota.xlsx rota_v2.xlsx
   ```

## Someone joining mid-month

- Add them with `available_from` and their own `total_range`.
- Lower each donor's `total_range` by their share. Split evenly unless told otherwise.
- A combined-only donor never ends up with half a combined day, because that pattern isn't in their list.

## "Who can swap with X?"

- Try every one-for-one exchange: X's shift for each other person's shift that day (or the day they suggest).
- Apply each exchange to a copy and run the checker on it.
- List the exchanges that pass, each with its downside from "what gave way".

The user picks one; only then edit the real file.

## Filling open slots afterwards

When outside people (another department, agency staff) put their names in the open slots, check the returned file with `check_schedule.py`. Guests count toward the open slots and are checked for overlaps, rest and morning-after-night like everyone else. To see exactly what they changed, compare it with the version you sent using `diff_schedules.py`.
