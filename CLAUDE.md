# on-call-scheduler

This repository is the `on-call-scheduler` agent skill. Agents read `skills/on-call-scheduler/SKILL.md`, its `references/`, and the output of its `scripts/`; people read `README.md`. It ships as a Claude Code plugin (`.claude-plugin/`), a Codex plugin (`.codex-plugin/` and `.agents/plugins/`) and through the skills CLI.

Every change to the skill ends with [the checks](#after-every-change), repeated until they pass.

## What the skill is for

- It turns a department's staff, shifts and rules into a monthly rota: intake, `rules.json`, validation, solving, the sheet, the independent check, the report, and minimal repairs afterwards.
- It is generic. Nothing in the skill names a hospital, a department or a person outside the examples in `assets/` and the requests in `references/intake.md`. A department's specifics live in its own `rules.json`.
- Out of scope: appointment booking, room or equipment scheduling, payroll, and multi-month planning.

## Skill best practices

These come from Anthropic's [skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), [skills in Claude Code](https://code.claude.com/docs/en/skills), the [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview) and the [Agent Skills specification](https://agentskills.io/specification), with [Codex's skills](https://learn.chatgpt.com/docs/build-skills) for what Codex reads. The guidance changes, so recheck the sources before changing the skill's structure or frontmatter.

**Frontmatter**

- Only `name`, `description`, `license` and `metadata`, in YAML that parses. `metadata` holds `author`, the name in `plugin.json`'s `author`, and `tags`, one to five comma-separated tags.
- `name` is the folder's name: at most 64 characters of lowercase letters, digits and single hyphens, without `anthropic` or `claude`.
- `description` is at most 800 characters, in the third person, with no angle brackets. It says what the skill does in one short sentence, then "Use when" inside the first 60 characters, then the triggers in the words users type, what it builds on, what it isn't for, and the requests that never say "schedule".

**Structure**

- The skill folder holds only what agents read and run: `SKILL.md`, `references/`, `scripts/`, `assets/` and `agents/openai.yaml`. Everything for people, including `evals/`, stays outside it.
- `SKILL.md`'s sections, in order: Purpose, Examples, Principles, Troubleshooting (the gotchas), Prerequisites, Available Scripts (`| Script | Purpose | Arguments |`), Limitations, References, Related skills, Instructions (the checklists, last, since an agent copies one into its response).
- Detail lives in `references/`, one topic per file, each listed in `SKILL.md`'s References table with when to read it, so references stay one level deep. A reference over 100 lines starts with a `## Contents` list of its `##` sections.
- Scripts are run, never read: `SKILL.md` gives their arguments and only their output enters the context. They print each failure in plain words, exit non-zero on failure, and never import each other across the solver/checker line: `check_schedule.py` imports only `schedule_io.py`, so a modelling bug can't vouch for itself.

**Content**

- Only what Claude doesn't already know: a rule, a field, a gotcha, or a reason that guides judgment. No explanations of Python, Excel or CP-SAT basics.
- One home per rule: a rule lives in one file, and `SKILL.md` carries at most one line for it.
- One term per concept, from this list: staff, shift, slot, combined day, firm rule, preference, open slot, guest, locked day, rules.json, the checker. No dates or history.
- A new `rules.json` field is added in four places together: the solver, the checker, `check_rules.py`'s allowed fields, and `references/rules-format.md`. A preference type also gets a row in `references/intake.md` when users ask for it in their own words.

## Making a change

1. Find every place the rule or name appears: `grep -rn "<term>" README.md CLAUDE.md .claude-plugin .codex-plugin .agents skills evals .github/scripts`.
2. Edit the rule's home first, then its line in `SKILL.md`, then `README.md` when what the skill covers changes. Keep the descriptions in `SKILL.md`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` and `.codex-plugin/plugin.json` identical.
3. When a script changes, try it on both examples in `assets/`, and on a sheet with a planted error that the checker must catch.
4. Run [the checks](#after-every-change).

## After every change

1. `python3 .github/scripts/check_skill.py` passes, with `ortools` and `openpyxl` installed. It checks:
   - the frontmatter against the limits above
   - `SKILL.md`'s lines, estimated tokens and sections
   - that every reference is in `SKILL.md`'s References table and `README.md`'s layout
   - that Prerequisites and `README.md`'s Works well with name exactly the related skills
   - every link and anchor, and every script, reference and example the checklists and tables name
   - that the descriptions and the four versions in the manifests agree
   - that every script compiles, both examples pass `check_rules.py`, and the nursing example solves, builds and passes the checker
   - `claude plugin validate .`
2. Review the diff:

   ```
   - [ ] Each rule has one home; SKILL.md carries at most one line for it
   - [ ] Nothing explains what Claude already knows
   - [ ] Nothing department-specific outside assets/ and intake.md's examples
   - [ ] Solver, checker, check_rules.py and rules-format.md agree on every field
   - [ ] README.md still describes what the skill covers
   ```

## Pull requests and releases

- Every change reaches `main` through a pull request from its own branch, carrying exactly one semver label; the PR label workflow refuses one without.

  | Label | When |
  |---|---|
  | `⚠️ semver/major` | A rules.json field or script argument changes so existing rules files or commands stop working |
  | `🆕 semver/minor` | A new field, preference, script option or reference that breaks nothing |
  | `🔨 semver/patch` | A fix, clearer wording or a better example |
  | `semver/none` | Nothing the skill does changes: the README, this file, CI, evals |

- The Validate workflow runs `.github/scripts/check_skill.py` on every pull request and push to `main`.
- A release is the Release workflow, run by hand on `main`. It takes the next version from the labels merged since the last release, writes it to the four version fields, commits, tags and publishes the notes. A major release is cut by hand.
- Commit, push or open a pull request only when asked.
