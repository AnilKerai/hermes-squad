#!/usr/bin/env python3
"""Snapshot the live Hermes squad into this repo as installable profile distributions.

For each role it writes team/profiles/<role>/, a Hermes profile distribution:
  distribution.yaml  manifest: name, version, description, optional env vars
  SOUL.md            the role prompt
  config.yaml        the profile's config (model, thinking level, toolsets, approvals.deny, ...)
  profile.yaml       the routing description the kanban dispatcher reads
  skills/            the agent-made (local) skills the profile holds, as they are live
It also writes team/kanban.yaml (dispatcher settings that install.sh applies) and
team/skill-drift.md (which roles hold which version of each agent-made skill), and copies the
helper scripts from ~/.hermes/scripts/ to scripts/hermes/.

It never reads .env, auth.json, memories, sessions or state databases. It rewrites the home
directory to ~, then scans every file git would commit (tracked, plus untracked and not ignored)
and exits 1 if anything looks like a secret, an email, a phone number or an absolute home path.
The repo is public, so fix every hit before committing.

Private repo and employer names live only in .leakcheck.local, which is git-ignored: one
case-insensitive regex per line, no blank lines, '#' comments allowed. The script reads
<repo>/.leakcheck.local, else the main checkout's copy (a worktree lacks the main checkout's
untracked files). When it finds the file, the copied skill files get every match replaced by
[redacted] (a match's leading and trailing non-alphanumeric characters stay), and the scan
exits 1 on a match in any file's contents or path, reporting file, line and pattern number
but never the matched text. Without the file the scan prints a warning and skips that check.

Usage:  python3 scripts/snapshot_team.py      # then: git diff
Re-run after any SOUL/config/skill change so the change shows up as a reviewable diff.
For a release, bump VERSION first, then commit and tag v<version>.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEAM = REPO / "team"
HERMES = Path.home() / ".hermes"
PROFILES = ["lead", "engineer", "ops", "reviewer", "pm", "researcher", "analyst"]
AUTHOR = "Anil Kerai"
LICENSE = "MIT"
HERMES_REQUIRES = ">=0.22.0"
# Also skipped: runtime state the helper scripts write (e.g. .briefing_gate_state.json) and
# one-off local scripts that aren't part of the distribution.
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "*.bak*", ".usage.json*",
                              ".*_state.json", "research_wiki_seed_start.sh", "handbook_layout.py",
                              "handbook_migrate.py", "midwest_summit_watch.py",
                              # per-card cron gates (copies of sdlc-review's card_watch_gate.py) and their state
                              "watch_*_t_*.py", ".card_watch_*.json")
KANBAN_KEYS = [
    ("kanban.orchestrator_profile", "empty: each team's lead owns its own cards"),
    ("kanban.default_assignee", "unassigned cards go to the dev lead"),
    ("kanban.max_in_progress", "cards running at once across all boards"),
    ("kanban.auto_decompose", "the lead decomposes; no automatic decomposer"),
    ("kanban.review_dispatch", "finished cards move to the review lane"),
    ("kanban.failure_limit", "worker failures before a card blocks"),
    ("kanban.dispatch_interval_seconds", "dispatcher tick"),
    ("auxiliary.kanban_decomposer.provider", ""),
    ("auxiliary.kanban_decomposer.model", ""),
    ("gateway.multiplex_profiles", "one gateway process serves the default profile and every role"),
]

# Patterns that must never reach the (public) repo.
FORBIDDEN = {
    "absolute home path": re.compile(r"/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+"),
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"),
    "Langfuse key": re.compile(r"\b[ps]k-lf-[A-Za-z0-9-]{8,}"),
    "GitHub token": re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    "AWS key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Slack token": re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}"),
    "email address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}\b"),
    "phone number": re.compile(r"(?<![\w.])\+?44\d{9,10}\b"),
}
EMAIL_ALLOW = re.compile(r"@(example\.(com|org)|users\.noreply\.github\.com)$")
LEAKCHECK = ".leakcheck.local"
# Splits a private-name match into its boundary characters (not letters or digits) and the name.
BOUNDARY = re.compile(r"([^a-z0-9]*)(.*?)([^a-z0-9]*)", re.I | re.S)
Private = list[tuple[int, re.Pattern[str]]]  # (line number in .leakcheck.local, compiled regex)
# A pattern matching any of these would match the placeholder redact() writes (alone, or between boundaries).
PLACEHOLDER_SAMPLES = ("[redacted]", "a [redacted] a", "a[redacted]a")


def run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout


def yaml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def portable(text: str) -> str:
    """Rewrite the home directory to ~ so paths work on any machine."""
    return text.replace(str(Path.home()), "~")


def leakcheck_file(repo: Path) -> Path | None:
    """The private-name pattern file: <repo>'s own, else the main checkout's (worktrees lack it)."""
    candidates = [repo / LEAKCHECK]
    common = run("git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    if common:
        candidates.append(Path(common).parent / LEAKCHECK)
    return next((p for p in candidates if p.is_file()), None)


def load_private(repo: Path) -> Private:
    """(line number, regex) for each pattern in .leakcheck.local; empty when no file is found."""
    path = leakcheck_file(repo)
    if path is None:
        return []
    private = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        rx = re.compile(line, re.I | re.M)
        if any(rx.search(sample) for sample in PLACEHOLDER_SAMPLES):
            # redact() would never finish: each pass would re-match inside its own replacement.
            raise SystemExit(f"{LEAKCHECK} line {n}: the pattern matches the [redacted] placeholder; "
                             "make it more specific")
        private.append((n, rx))
    return private


def redact(text: str, private: Private) -> str:
    """Replace each private-name match with [redacted], keeping its boundary characters."""
    def mask(m: re.Match[str]) -> str:
        lead, _, trail = BOUNDARY.fullmatch(m.group(0)).groups()
        return f"{lead}[redacted]{trail}"
    for _, rx in private:
        # A match consumes its boundary characters, so a name right after another can survive one pass.
        while (done := rx.sub(mask, text)) != text:
            text = done
    return text


def description(profile: str) -> str:
    """The routing description from profile.yaml (a folded YAML string; no YAML lib needed)."""
    path = HERMES / "profiles" / profile / "profile.yaml"
    if not path.exists():
        return ""
    m = re.search(r"^description:\s*(['\"]?)(.*?)\1\s*$(?=\n\S|\Z)", path.read_text(), re.M | re.S)
    return re.sub(r"\s*\n\s*", " ", m.group(2)).replace("''", "'").strip() if m else ""


def local_skills(home: Path, profile: str) -> dict[str, Path]:
    """Agent-made skills: rows marked 'local' in `hermes skills list` (names may end in …)."""
    out = run("hermes", "-p", profile, "skills", "list", "--source", "local")
    prefixes = [cells[1].strip().rstrip("…") for line in out.splitlines()
                if "│ local" in line and len(cells := line.split("│")) > 2]
    found = {}
    for skill_md in sorted((home / "skills").glob("*/*/SKILL.md")):
        name = skill_md.parent.name
        if any(pre and name.startswith(pre) for pre in prefixes):
            found[name] = skill_md.parent
    return found


def manifest(profile: str, version: str, desc: str) -> str:
    env = [
        ("ANTHROPIC_API_KEY", "", "Anthropic API key. Not needed if you sign in once on the default "
                                  "profile (`hermes model`); profiles fall back to its credentials."),
        ("HERMES_LANGFUSE_PUBLIC_KEY", "", "Langfuse public key (optional tracing; needs the langfuse plugin)"),
        ("HERMES_LANGFUSE_SECRET_KEY", "", "Langfuse secret key (optional tracing)"),
        ("HERMES_LANGFUSE_BASE_URL", "https://cloud.langfuse.com", "Langfuse host (optional tracing)"),
        ("HERMES_LANGFUSE_ENV", f"hermes-{profile}", "Langfuse environment, one per role so cost groups by role"),
    ]
    lines = [f"name: {profile}", f"version: {version}", f"description: {yaml_str(desc)}",
             f"hermes_requires: {yaml_str(HERMES_REQUIRES)}", f"author: {yaml_str(AUTHOR)}",
             f"license: {LICENSE}", "env_requires:"]
    for name, default, text in env:
        lines += [f"  - name: {name}", f"    description: {yaml_str(text)}", "    required: false"]
        if default:
            lines.append(f"    default: {yaml_str(default)}")
    return "\n".join(lines) + "\n"


def kanban_settings() -> str:
    lines = ["# Dispatcher and gateway settings for the default profile (it hosts the kanban dispatcher).",
             "# `./install.sh --kanban` applies them with `hermes config set`. Generated; do not edit."]
    for key, why in KANBAN_KEYS:
        # -p default: a worker's HERMES_HOME is its own role profile, whose config is not the dispatcher's
        value = run("hermes", "-p", "default", "config", "get", key).strip().splitlines()
        value = value[-1].strip() if value else ""
        value = "" if value in ("null", "None") else value
        lines.append(f"{key}: {yaml_str(value)}" + (f"  # {why}" if why else ""))
    return "\n".join(lines) + "\n"


def tree_hash(d: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in d.rglob("*") if p.is_file()):
        h.update(str(f.relative_to(d)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()[:10]


def drift_report(hashes: dict[str, dict[str, str]]) -> str:
    out = ["# Agent-made skills: which role holds which version", "",
           "Generated by `scripts/snapshot_team.py`. Each role carries its own copy under",
           "`team/profiles/<role>/skills/`; more than one hash means the copies have drifted.", "",
           "| Skill | Versions (hash: roles) | Drift |", "|---|---|---|"]
    for name, per in sorted(hashes.items()):
        by_hash: dict[str, list[str]] = {}
        for prof, h in per.items():
            by_hash.setdefault(h, []).append(prof)
        versions = "; ".join(f"`{h}`: {', '.join(sorted(ps))}" for h, ps in by_hash.items())
        out.append(f"| `{name}` | {versions} | {'**yes**' if len(by_hash) > 1 else 'no'} |")
    return "\n".join(out) + "\n"


def scan(root: Path, private: Private | None = None) -> list[str]:
    """Every text file git would commit under root (tracked, or untracked and not ignored) checked
    against FORBIDDEN and the private patterns. Private hits name file, line and pattern, not the text."""
    if private is None:
        private = load_private(root)
    if not private:
        print(f"scan: WARNING: no {LEAKCHECK} found; private names were not checked")
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            capture_output=True, text=True, check=True).stdout
    problems = []
    for name in sorted(set(listed.split("\0")) - {""}):
        f = root / name
        parts = set(Path(name).parts)
        if not f.is_file() or {".git", "__pycache__", ".idea", "node_modules"} & parts or f.name == ".DS_Store" \
                or ".bak" in f.name:
            continue
        shown = redact(name, private)
        for n, rx in private:
            if rx.search(name):
                problems.append(f"{shown}: private name in path (pattern {n} of {LEAKCHECK})")
        try:
            text = f.read_text()
        except UnicodeDecodeError:
            continue  # images
        for label, rx in FORBIDDEN.items():
            for m in rx.finditer(text):
                if label == "email address" and EMAIL_ALLOW.search(m.group(0)):
                    continue
                line = text.count("\n", 0, m.start()) + 1
                problems.append(f"{shown}:{line}: {label}: {redact(redact(m.group(0), private)[:40], private)}")
        for n, rx in private:
            # The name starts after the match's leading boundary character, which may be the newline before it.
            lines = {text.count("\n", 0, m.start() + len(BOUNDARY.fullmatch(m.group(0)).group(1))) + 1
                     for m in rx.finditer(text)}
            problems += [f"{shown}:{line}: private name (pattern {n} of {LEAKCHECK})" for line in sorted(lines)]
    return problems


def main() -> int:
    version = (REPO / "VERSION").read_text().strip()
    private = load_private(REPO)
    if TEAM.exists():
        shutil.rmtree(TEAM)
    hashes: dict[str, dict[str, str]] = {}
    for p in PROFILES:
        home = HERMES / "profiles" / p
        d = TEAM / "profiles" / p
        d.mkdir(parents=True)
        desc = description(p)
        (d / "distribution.yaml").write_text(manifest(p, version, desc))
        (d / "SOUL.md").write_text(portable((home / "SOUL.md").read_text()))
        (d / "config.yaml").write_text(portable((home / "config.yaml").read_text()))
        (d / "profile.yaml").write_text(f"description: {yaml_str(desc)}\ndescription_auto: false\n")
        skills = local_skills(home, p)
        for name, src in skills.items():
            dest = d / "skills" / src.parent.name / name
            shutil.copytree(src, dest, ignore=SKIP)
            for f in dest.rglob("*"):
                if f.is_file() and f.suffix in {".md", ".py", ".sh", ".yaml", ".yml", ".json", ".txt"}:
                    f.write_text(redact(portable(f.read_text()), private))
            hashes.setdefault(name, {})[p] = tree_hash(dest)
        print(f"{p:11s} {version}  skills: {', '.join(skills) or '-'}")
    (TEAM / "kanban.yaml").write_text(kanban_settings())
    (TEAM / "skill-drift.md").write_text(drift_report(hashes))
    shutil.copytree(HERMES / "scripts", REPO / "scripts" / "hermes", dirs_exist_ok=True, ignore=SKIP)
    print("kanban settings, skill drift report and helper scripts captured")
    problems = scan(REPO, private)
    if problems:
        print("\nREFUSING: possible secrets, personal data or private names in the repo:", *problems, sep="\n  ")
        return 1
    print("scan: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
