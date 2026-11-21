# On-call Scheduler

[![Validate](https://github.com/the-braveknight/on-call-scheduler-skill/actions/workflows/validate.yml/badge.svg)](https://github.com/the-braveknight/on-call-scheduler-skill/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

An [agent skill](https://agentskills.io) that teaches Claude and Codex to build, check and repair monthly on-call and shift rotas for doctors, residents, nurses or any other staff. It delivers them as an Excel sheet in Arabic or English.

Tell the agent who works, which shifts exist, who is off and what everyone prefers. It agrees the rules with you, solves the month with a constraint solver, writes the sheet, and re-checks every rule from the finished file. Then it tells you what it couldn't give anyone, with names and dates.

## How it works

- **One rules file.** Everything you agree with the agent goes into `rules.json`: shifts and hours, who may do which combined days, days off, banned shifts, pairs who must or mustn't work together, rest rules, fair totals, and weighted preferences. A validator catches typos and impossible loads before anything is solved.
- **A solver, not hand placement.** [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver) meets every firm rule and trades the preferences off by their weights. Changing one rule re-balances the whole month.
- **An independent checker.** It reads the delivered spreadsheet, not the solver's memory, and tests every rule again. The agent reports a rota as correct only when the checker says so.
- **Small changes stay small.** For a swap, a new day off or someone joining mid-month, the agent repairs the published rota. Days already worked stay locked, every changed cell has a cost, and you get a before/after table of exactly what moved.
- **Any department.** Wards and ER with 12- and 8-hour shifts, three 8-hour nursing shifts, combined days, agency or other-department open slots, right-to-left Arabic or left-to-right English. Only `rules.json` changes.

## Installation

**Claude Code**

```
/plugin marketplace add the-braveknight/on-call-scheduler-skill
/plugin install on-call-scheduler@on-call-scheduler-skill
```

**Codex**

```bash
codex plugin marketplace add the-braveknight/on-call-scheduler-skill
codex plugin add on-call-scheduler@on-call-scheduler-skill
```

**skills CLI**

```bash
npx skills add https://github.com/the-braveknight/on-call-scheduler-skill --skill on-call-scheduler
```

**Manually**

Copy `skills/on-call-scheduler/` into `~/.claude/skills/` for Claude Code or `~/.agents/skills/` for Codex, for all your projects. To share it with a team, copy it into a repository's `.claude/skills/` or `.agents/skills/` instead.

The scripts need Python 3 with `ortools` and `openpyxl` (`pip install ortools openpyxl`). The agent installs them when they're missing. ortools has no wheels for the newest Python releases yet; a Python 3.12 virtual environment works.

## Usage

The agent loads the skill when a task matches it, or when asked: `/on-call-scheduler` in Claude Code, `$on-call-scheduler` in Codex. For example:

- "Make January's on-call rota for these 14 residents. Sara is off 10-12, Omar never does nights, everyone gets 22 or 23 shifts."
- "Maryam works as a pharma rep in the evenings, try not to give her ER evenings."
- "Dr Ali can't work on the 20th anymore. Fix the table and change as little as possible."
- "A new nurse starts on the 15th; take shifts from the others fairly."
- "Who can swap with Sara on Friday night?"
- "Is this rota fair on nights and weekends?"
- "ابي جدول خفارات لشهر شباط"

## What it covers

| Area | Covers |
|---|---|
| Intake | The questions to ask, and how everyday requests become firm rules or preferences |
| Rules | Shifts and the date of a shift crossing midnight, combined days, days off, banned shifts and weekdays, availability windows, pairs, rest hours, open slots |
| Preferences | Identical pairs, avoided days, weekdays and shifts, preferred shifts, a day off after a night, run length, spacing, balance of nights, weekends and units |
| Solving | Capacity checks, CP-SAT with weighted penalties, diagnosing an impossible month, improving a result |
| Changes | Minimal repairs, locked days, someone joining or leaving, swap questions, files edited by others |
| The sheet | One right-to-left or left-to-right sheet with grouped headers, consistent styling and print setup |
| Checking | Every firm rule from the delivered file, a per-person table, what gave way, warnings |

Not covered: appointment booking, room or equipment scheduling, payroll, and multi-month planning.

### Works well with

- [Anthropic's xlsx skill](https://github.com/anthropics/skills): spreadsheet work beyond the standard rota sheet, such as charts, summaries or extra sheets

## Repository layout

```
.claude-plugin/                 Claude Code plugin and marketplace manifests
.codex-plugin/                  Codex plugin manifest
.agents/plugins/                Codex marketplace
skills/on-call-scheduler/
├── SKILL.md                    purpose, principles, troubleshooting, scripts, checklists
├── agents/openai.yaml          the skill's name in Codex
├── assets/                     two example rules files: wards + ER in Arabic, nursing in English
├── scripts/check_rules.py      validates rules.json and checks capacity
├── scripts/solve.py            solves or repairs the month with CP-SAT
├── scripts/build_xlsx.py       writes the sheet, or edits an existing one in place
├── scripts/check_schedule.py   re-checks every rule from the delivered sheet
├── scripts/diff_schedules.py   the before/after table of changed cells
├── scripts/schedule_io.py      what the scripts share: dates, shifts, names, layout
└── references/                 read when a task reaches their topic
    ├── intake.md               what to ask, and requests mapped to rules
    ├── rules-format.md         every field in rules.json
    ├── modeling.md             how the solver works, tips, adding a rule
    ├── repair.md               changing a published rota, swap questions
    └── house-style.md          the sheet's layout
evals/                          test prompts and graders for claude plugin eval
.github/                        validation, the semver label check, releases
CLAUDE.md                       authoring rules for changing the skill
```

## Contributing

Issues and pull requests are welcome. [CLAUDE.md](CLAUDE.md) holds the rules every change follows, whether an agent or a person writes it. Before pushing, run:

```bash
pip install ortools openpyxl
python3 .github/scripts/check_skill.py
```

Each pull request carries one semver label, which sets the next release's version.

## License

MIT. See [LICENSE](LICENSE).
