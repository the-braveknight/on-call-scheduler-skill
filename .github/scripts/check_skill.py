#!/usr/bin/env python3
"""Checks the on-call-scheduler skill against the authoring rules in CLAUDE.md.

Run from anywhere after every change to the skill, and fix until it passes:

    python3 .github/scripts/check_skill.py

It checks what a script can: the frontmatter, SKILL.md's size, the references and their
Contents lists, the related skills in Prerequisites and README.md, links and anchors, the
plugin manifests, the scripts (they compile, the example rules validate, and, when ortools
and openpyxl are installed, an example month solves, builds and passes the checker), and
`claude plugin validate`. It exits non-zero when any check fails. The review that needs
judgment is the checklist in CLAUDE.md.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "on-call-scheduler"
REFERENCES = SKILL / "references"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"

# Limits from the Agent Skills specification and Claude Code's skill loading.
MAX_NAME = 64
MAX_DESCRIPTION = 800  # below the specification's 1,024: the listing is paid on every turn
TRIGGER_WINDOW = 60  # some harnesses list only a description's first 60 characters
MAX_TAGS = 5
MAX_SKILL_LINES = 500
MAX_SKILL_TOKENS = 5000  # recommended for SKILL.md; also what compaction keeps
CHARS_PER_TOKEN = 4  # SkillEvaluator's estimate, over the whole file with its frontmatter
CONTENTS_AFTER_LINES = 100
SMOKE_EXAMPLE = "rules.nursing-en.json"  # solves to optimal in about a second

failures: list[str] = []


def fail(message: str) -> None:
    failures.append(message)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def relative(path: Path) -> str:
    return str(path.relative_to(ROOT))


def outside_code(text: str):
    """Yields (line number, line) for lines outside fenced code blocks."""
    in_code = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("```"):
            in_code = not in_code
            continue
        if not in_code:
            yield number, line


def slug(heading: str) -> str:
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def headings(text: str) -> list[str]:
    return [line.lstrip("#").strip() for _, line in outside_code(text) if re.match(r"#{1,6} ", line)]


def section(text: str, heading: str) -> str:
    start = text.find(f"\n## {heading}\n")
    if start == -1:
        return ""
    end = text.find("\n## ", start + 1)
    return text[start:end] if end != -1 else text[start:]


# MARK: - Frontmatter


def check_frontmatter(skill_text: str) -> str:
    match = re.match(r"---\n(.*?)\n---\n", skill_text, re.S)
    if not match:
        fail("SKILL.md: the frontmatter must open the file between --- lines")
        return ""

    fields, metadata = {}, {}
    for line in match.group(1).splitlines():
        nested = line.startswith("  ")
        key, separator, value = line.strip().partition(":")
        if not separator or not re.fullmatch(r"[a-z][a-z0-9_-]*", key):
            fail(f"frontmatter: keep each field on one line: {line[:60]}")
        elif nested and "metadata" in fields:
            metadata[key] = value.strip()
        elif not nested:
            fields[key] = value.strip()
        else:
            fail(f"frontmatter: only metadata holds nested fields: {line[:60]}")

    if set(fields) != {"name", "description", "license", "metadata"}:
        fail(f"frontmatter: holds only name, description, license and metadata, found {sorted(fields)}")
    if set(metadata) != {"author", "tags"}:
        fail(f"frontmatter: metadata holds only author and tags, found {sorted(metadata)}")
    tags = [tag.strip() for tag in metadata.get("tags", "").split(",") if tag.strip()]
    if not 1 <= len(tags) <= MAX_TAGS:
        fail(f"frontmatter: metadata.tags is 1 to {MAX_TAGS} comma-separated tags, found {len(tags)}")

    name = fields.get("name", "")
    if len(name) > MAX_NAME or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
        fail(f"frontmatter: name {name!r} must be at most {MAX_NAME} lowercase letters, digits and single hyphens")
    if name != SKILL.name:
        fail(f"frontmatter: name {name!r} must match the folder {SKILL.name!r}")
    if "anthropic" in name or "claude" in name:
        fail("frontmatter: name may not contain anthropic or claude")

    description = fields.get("description", "")
    if not 0 < len(description) <= MAX_DESCRIPTION:
        fail(f"frontmatter: description is {len(description)} characters, at most {MAX_DESCRIPTION}")
    if re.search(r"[<>]", description):
        fail("frontmatter: description may not contain angle brackets or XML tags")
    if re.match(r"(I|You|We|This skill)\b", description):
        fail("frontmatter: description is written in the third person, starting with what the skill does")
    trigger = description.find("Use when")
    if not 0 <= trigger <= TRIGGER_WINDOW - len("Use when"):
        fail(f"frontmatter: description says when to use the skill (Use when …) within its first {TRIGGER_WINDOW} characters")

    if shutil.which("ruby"):
        script = 'require "yaml"; YAML.safe_load(File.read(ARGV[0], encoding: "UTF-8")[/\\A---\\n(.*?)\\n---\\n/m, 1])'
        result = subprocess.run(["ruby", "-e", script, str(SKILL / "SKILL.md")], capture_output=True, text=True)
        if result.returncode != 0:
            fail(f"frontmatter: not valid YAML: {result.stderr.strip()[:200]}")
    elif os.environ.get("CI"):
        fail("frontmatter: CI needs ruby to parse the YAML")
    else:
        print("frontmatter: YAML not parsed, no ruby command")

    plugin = json.loads(read(ROOT / ".claude-plugin" / "plugin.json"))
    if fields.get("license") != plugin.get("license"):
        fail(f"frontmatter: license {fields.get('license')!r} must match plugin.json's {plugin.get('license')!r}")
    author = plugin.get("author", {}).get("name")
    if metadata.get("author") != author:
        fail(f"frontmatter: metadata.author {metadata.get('author')!r} must match plugin.json's author {author!r}")
    return description


# MARK: - SKILL.md size and sections


def check_skill_size(skill_text: str) -> None:
    lines = skill_text.count("\n")
    tokens = len(skill_text) / CHARS_PER_TOKEN
    if lines > MAX_SKILL_LINES:
        fail(f"SKILL.md: {lines} lines, under {MAX_SKILL_LINES}")
    if tokens > MAX_SKILL_TOKENS:
        fail(f"SKILL.md: about {tokens:.0f} tokens, under {MAX_SKILL_TOKENS}")
    for heading in ("Purpose", "Examples", "Troubleshooting", "Prerequisites", "Available Scripts",
                    "Limitations", "References", "Instructions"):
        if f"\n## {heading}\n" not in skill_text:
            fail(f"SKILL.md: no ## {heading} section")
    print(f"SKILL.md: {lines} lines, about {tokens:.0f} tokens")


# MARK: - References


def check_references(skill_text: str, readme_text: str) -> None:
    references_section = section(skill_text, "References")
    for path in sorted(REFERENCES.glob("*.md")):
        link = f"references/{path.name}"
        if f"]({link})" not in references_section:
            fail(f"{link}: not listed in SKILL.md's References table")
        if path.name not in readme_text:
            fail(f"{link}: not named in README.md's layout")
        text = read(path)
        if text.count("\n") <= CONTENTS_AFTER_LINES:
            continue
        listed = re.search(r"## Contents\n((?:- .*\n)+)", text)
        sections = [line[3:].strip() for _, line in outside_code(text) if line.startswith("## ") and line != "## Contents"]
        items = [line[2:].strip() for line in listed.group(1).splitlines()] if listed else []
        if items != sections:
            fail(f"{link}: its Contents list must match its ## headings, in order")


# MARK: - Related skills


def check_related_skills(skill_text: str, readme_text: str) -> None:
    """Checks that Prerequisites and README.md name exactly the skills Related skills lists."""
    related = re.findall(r"^- .*: `([\w-]+)` \(\[source\]\((https://github\.com/[^)]+)\)\)$",
                         section(skill_text, "Related skills"), re.M)
    prerequisites = section(skill_text, "Prerequisites")
    line = next((line for line in prerequisites.splitlines() if "(#related-skills)" in line), "")
    named = set(re.findall(r"`([\w-]+)`", line)) - {"npx"}
    names = {name for name, _ in related}
    if named != names:
        fail(f"SKILL.md: Prerequisites must name the related skills {sorted(names)}, not {sorted(named)}")
    works_well_with = section(readme_text.replace("\n### ", "\n## "), "Works well with")
    readme_sources = set(re.findall(r"\]\((https://github\.com/[^)]+)\)", works_well_with))
    sources = {source for _, source in related}
    if readme_sources != sources:
        fail(f"README.md: Works well with must link the related skills' sources {sorted(sources)}, not {sorted(readme_sources)}")


# MARK: - Links and anchors


def check_links() -> None:
    files = [ROOT / "README.md", ROOT / "CLAUDE.md", *sorted(SKILL.rglob("*.md"))]
    link = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
    for path in files:
        for number, line in outside_code(read(path)):
            for target in link.findall(line):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                file_part, _, anchor = target.partition("#")
                destination = (path.parent / file_part).resolve() if file_part else path
                if not destination.exists():
                    fail(f"{relative(path)}:{number}: no file for {target}")
                elif anchor and destination.suffix == ".md":
                    if anchor not in {slug(heading) for heading in headings(read(destination))}:
                        fail(f"{relative(path)}:{number}: no heading for #{anchor}")


def check_checklist_references(skill_text: str) -> None:
    """Checks the references and scripts that SKILL.md's checklists and tables name."""
    for number, line in enumerate(skill_text.splitlines(), 1):
        if not line.startswith(("- [", "|")):
            continue
        for name in re.findall(r"\b([a-z-]+\.md)\b", line):
            if name != "SKILL.md" and not (REFERENCES / name).exists():
                fail(f"SKILL.md:{number}: no reference named {name}")
        for script in re.findall(r"\bscripts/[\w.-]+\.py", line):
            if not (SKILL / script).exists():
                fail(f"SKILL.md:{number}: no script at {script}")
        for asset in re.findall(r"\brules\.[\w-]+\.json", line):
            if not (ASSETS / asset).exists():
                fail(f"SKILL.md:{number}: no example at assets/{asset}")


# MARK: - Manifests


def check_manifests(description: str) -> None:
    plugin = json.loads(read(ROOT / ".claude-plugin" / "plugin.json"))
    marketplace = json.loads(read(ROOT / ".claude-plugin" / "marketplace.json"))
    entry = next((item for item in marketplace.get("plugins", []) if item.get("name") == SKILL.name), None)
    if entry is None:
        fail(f"marketplace.json: no plugin entry named {SKILL.name}")
        return
    if plugin.get("name") != SKILL.name:
        fail(f".claude-plugin/plugin.json: its name must be {SKILL.name!r}")
    if plugin.get("description") != description:
        fail("plugin.json: its description must match SKILL.md's")
    if entry.get("description") != description:
        fail("marketplace.json: the plugin entry's description must match SKILL.md's")

    codex_plugin = json.loads(read(ROOT / ".codex-plugin" / "plugin.json"))
    codex_marketplace = json.loads(read(ROOT / ".agents" / "plugins" / "marketplace.json"))
    codex_entry = next((item for item in codex_marketplace.get("plugins", []) if item.get("name") == SKILL.name), None)
    if codex_plugin.get("name") != SKILL.name:
        fail(f".codex-plugin/plugin.json: its name must be {SKILL.name!r}")
    if codex_plugin.get("description") != description:
        fail(".codex-plugin/plugin.json: its description must match SKILL.md's")
    if codex_plugin.get("license") != plugin.get("license"):
        fail(".codex-plugin/plugin.json: its license must match .claude-plugin/plugin.json's")
    if codex_entry is None:
        fail(f".agents/plugins/marketplace.json: no plugin entry named {SKILL.name}")
    elif codex_entry.get("source") != {"source": "local", "path": "./"}:
        fail(".agents/plugins/marketplace.json: the plugin entry's source must be the repository root")
    if not (SKILL / "agents" / "openai.yaml").exists():
        fail("agents/openai.yaml: missing; Codex reads the skill's display name from it")

    versions = {plugin.get("version"), marketplace.get("version"), entry.get("version"), codex_plugin.get("version")}
    if len(versions) != 1:
        fail(f"manifests: the four versions must agree, found {sorted(map(str, versions))}")


# MARK: - Scripts


def run(arguments: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *arguments], cwd=cwd, capture_output=True, text=True, timeout=180)


def check_scripts() -> None:
    for path in sorted(SCRIPTS.glob("*.py")):
        try:
            compile(read(path), str(path), "exec")
        except SyntaxError as error:
            fail(f"{relative(path)}:{error.lineno}: does not compile: {error.msg}")
    for example in sorted(ASSETS.glob("rules.*.json")):
        result = run([str(SCRIPTS / "check_rules.py"), str(example)], SCRIPTS)
        if result.returncode != 0 or "RULES: ok" not in result.stdout:
            fail(f"{relative(example)}: check_rules.py fails:\n{result.stdout[-600:]}{result.stderr[-600:]}")

    probe = run(["-c", "import ortools, openpyxl"], ROOT)
    if probe.returncode != 0:
        message = "scripts: smoke test needs ortools and openpyxl (pip install ortools openpyxl)"
        if os.environ.get("CI"):
            fail(message)
        else:
            print(f"{message}; skipped")
        return
    example = ASSETS / SMOKE_EXAMPLE
    with tempfile.TemporaryDirectory() as work:
        schedule, sheet = Path(work) / "schedule.json", Path(work) / "rota.xlsx"
        steps = [
            [str(SCRIPTS / "solve.py"), str(example), "--out", str(schedule), "--time", "60"],
            [str(SCRIPTS / "build_xlsx.py"), str(example), str(schedule), str(sheet)],
            [str(SCRIPTS / "check_schedule.py"), str(example), str(sheet)],
        ]
        for step in steps:
            result = run(step, Path(work))
            if result.returncode != 0:
                fail(f"smoke test: {Path(step[0]).name} failed:\n{result.stdout[-800:]}{result.stderr[-800:]}")
                return
        if "ERRORS: none" not in result.stdout:
            fail("smoke test: check_schedule.py did not print ERRORS: none")
    print(f"scripts: {SMOKE_EXAMPLE} solves, builds and passes the checker")


# MARK: - Plugin


def check_plugin() -> None:
    if not shutil.which("claude"):
        print("plugin: skipped, no claude command; run claude plugin validate . yourself")
        return
    result = subprocess.run(["claude", "plugin", "validate", str(ROOT)], capture_output=True, text=True)
    output = result.stdout + result.stderr
    if result.returncode != 0 or "Validation passed" not in output:
        fail(f"claude plugin validate failed:\n{output.strip()[-800:]}")


def main() -> int:
    skill_text = read(SKILL / "SKILL.md")
    readme_text = read(ROOT / "README.md")

    description = check_frontmatter(skill_text)
    check_skill_size(skill_text)
    check_references(skill_text, readme_text)
    check_related_skills(skill_text, readme_text)
    check_links()
    check_checklist_references(skill_text)
    check_manifests(description)
    check_scripts()
    check_plugin()

    for message in failures:
        print(f"FAIL {message}")
    print("All checks passed." if not failures else f"{len(failures)} checks failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
