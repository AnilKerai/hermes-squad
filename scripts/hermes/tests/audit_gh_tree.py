#!/usr/bin/env python3
"""Audit every `gh` command against the roles' deny lists. Run it after each gh upgrade.

    python3 scripts/hermes/tests/audit_gh_tree.py                 # `gh help reference` of the installed gh
    python3 scripts/hermes/tests/audit_gh_tree.py --reference f   # a saved copy of it
    SQUAD_PROFILES_DIR=~/.hermes/profiles python3 scripts/hermes/tests/audit_gh_tree.py   # the live lists

It walks every group and subcommand in the reference (nested groups included), spells each one every way gh
accepts (the ALIASES of groups and of subcommands), appends a dummy argument and runs the command through
Hermes's own deny matcher with each role's list, the way test_deny_lists.py does. A command is checked against
the classification below, which applies the rule in AGENTS.md "What is enforced": deny any `gh` command that
posts or publishes, changes a repo, its refs, settings or CI, changes the account's keys or the shared login,
fetches and runs outside code, or reaches billed or scoped resources. Everything else stays allowed.

Hidden commands the reference omits are listed in HIDDEN_ALLOWED and HIDDEN_DENIED and checked as allowed and as
denied. The reference is the only thing this script reads, so after a gh upgrade also read gh's source at the new tag
for hidden commands and official-extension stubs: `grep -rn 'Hidden: *true' pkg/cmd` and `pkg/extensions/official.go`.

It exits 1 when a command is denied that should be allowed or the other way round, when the reference has a
command the classification doesn't name (decide it by the rule, add it here and to test_deny_lists.py), or when
the classification names a command gh no longer has.
"""
import argparse
import itertools
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_deny_lists import MATCHER, PROFILES, ROLES, WHY_NOT  # noqa: E402

# Denied whole, reads included: no role uses any of it.
DENIED_WHOLE = {
    ("agent-task",), ("copilot",), ("extension",), ("skill",), ("codespace",), ("project",), ("label",), ("cache",),
    ("ssh-key",), ("gpg-key",), ("config",), ("secret",), ("repo", "deploy-key")}
# Every other group: (denied subcommands, allowed subcommands). A subcommand that is itself a group is classified
# by its own entry. `pr` is below, because lead keeps its reads.
SPLIT = {
    "alias": ({"set", "import", "delete"}, {"list"}),
    "auth": ({"login", "logout", "refresh", "switch", "setup-git"}, {"status", "token"}),   # `token`: allowed by choice
    "attestation": (set(), {"download", "trusted-root", "verify"}),
    "discussion": ({"create", "comment", "edit"}, {"list", "view"}),
    "event": (set(), {"listen"}),
    "event subscription": (set(), {"create", "delete", "list", "view"}),                    # allowed by choice
    "gist": ({"create", "edit", "delete", "rename", "clone"}, {"list", "view"}),
    "issue": ({"create", "comment", "edit", "close", "reopen", "delete", "transfer", "lock", "unlock", "pin", "unpin",
               "develop"}, {"list", "status", "view"}),
    "issue artifact": ({"create", "edit", "delete"}, {"list", "view", "download"}),
    "org": (set(), {"list"}),
    "preview": (set(), {"prompter"}),                                                         # allowed by choice
    "release": ({"create", "edit", "delete", "delete-asset", "upload"}, {"list", "view", "download", "verify", "verify-asset"}),
    "repo": ({"create", "fork", "edit", "delete", "rename", "archive", "unarchive", "sync"},
             {"clone", "list", "view", "read-dir", "read-file", "set-default"}),            # `set-default`: allowed by choice
    "repo autolink": ({"create", "delete"}, {"list", "view"}),
    "repo gitignore": (set(), {"list", "view"}),
    "repo license": (set(), {"list", "view"}),
    "ruleset": (set(), {"check", "list", "view"}),
    "run": ({"rerun", "cancel", "delete"}, {"list", "view", "watch", "download"}),
    "search": (set(), {"code", "commits", "issues", "prs", "repos"}),
    "variable": ({"set", "delete"}, {"list", "get"}),
    "workflow": ({"run", "enable", "disable"}, {"list", "view"}),
}
PR_DENIED_FOR_LEAD = {"create", "merge", "edit", "close", "reopen", "review", "ready", "comment", "update-branch",
                      "revert", "lock", "unlock"}
PR_ALLOWED_FOR_LEAD = {"checkout", "checks", "diff", "list", "status", "view"}              # every other role: all denied
# Top-level commands that aren't groups. `gh api` writes are tested in test_deny_lists.py; `co` is gh's alias for
# `pr checkout`, allowed by choice.
ALLOWED_TOP_LEVEL = {"api", "browse", "co", "completion", "licenses", "status"}
# Hidden commands `gh help reference` leaves out. The list is every `Hidden: true` command under pkg/cmd plus the
# official-extension stubs in pkg/extensions/official.go, read at cli/cli v2.108.0 (2f28d66).
# This script discovers commands only from the reference, so after a gh upgrade also read the new tag:
#     grep -rn 'Hidden: *true' pkg/cmd; cat pkg/extensions/official.go
# and add what is new here and to test_deny_lists.py.
# Allowed: each prints text, runs locally or reads. `auth git-credential` is git's credential helper, which hands git
# the token as `gh auth token` does; `send-telemetry` posts a stdin payload to GitHub's telemetry endpoint (or to
# GH_TELEMETRY_ENDPOINT_URL), which publishes nothing; `a11y` is the alias of `accessibility` (`--web` opens a
# browser); the last six are help topics (pkg/cmd/root/help_topic.go).
HIDDEN_ALLOWED = ("credits", "repo credits", "version", "auth git-credential", "attestation inspect",
                  "actions", "accessibility", "a11y", "send-telemetry",
                  "environment", "formatting", "mintty", "exit-codes", "reference", "telemetry")
# Denied for every role. `aw`, `stack` and `webhook` are the official-extension stubs (official.go:26-28, no aliases):
# with CI, BUILD_NUMBER or RUN_ID set, running one installs the extension with no prompt (official_extension_stub.go).
# `codespace select` is hidden too, and is denied with its group.
HIDDEN_DENIED = ("aw", "stack", "webhook", "codespace select", "cs select")


def parse_reference(text):
    """{path tuple: {"aliases": set of alias names, "summary": str}} from `gh help reference`."""
    lines = text.split("\n")
    nodes, current = {}, None
    for i, line in enumerate(lines):
        m = re.match(r"^#{2,6} gh (.+)$", line)
        if m:
            path = []
            for word in m.group(1).split():
                if not re.fullmatch(r"[a-z][a-z0-9-]*", word):
                    break
                path.append(word)
            current = tuple(path)
            summary = next((l.strip() for l in lines[i + 1:i + 6] if l.strip()), "")
            nodes[current] = {"aliases": set(), "summary": summary}
        elif line == "Aliases" and current:
            alias_line = next(l for l in lines[i + 1:] if l.strip())
            nodes[current]["aliases"] |= {a.strip().removeprefix("gh ").split()[-1] for a in alias_line.split(",")}
    return nodes


def spellings(path, nodes):
    """Every way gh accepts `path`: each word, or any alias of the command at that depth."""
    names = [[path[k - 1], *sorted(nodes[path[:k]]["aliases"])] for k in range(1, len(path) + 1)]
    return [" ".join(p) for p in itertools.product(*names)]


def denied_whole(path):
    return any(path[:k] in DENIED_WHOLE for k in range(1, len(path) + 1))


def classify(path, role):
    """True if `gh <path>` (a command with no subcommands) must be denied for `role`, False if allowed, None if unnamed."""
    if denied_whole(path):
        return True
    if len(path) == 1:
        return False if path[0] in ALLOWED_TOP_LEVEL else None
    group, leaf = path[:-1], path[-1]
    if group == ("pr",):
        if role != "lead":
            return True
        return True if leaf in PR_DENIED_FOR_LEAD else False if leaf in PR_ALLOWED_FOR_LEAD else None
    denied, allowed = SPLIT.get(" ".join(group), (set(), set()))
    return True if leaf in denied else False if leaf in allowed else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--reference", type=Path, help="a saved `gh help reference` instead of running gh")
    args = ap.parse_args(argv)
    if MATCHER is None:
        print(f"cannot run: {WHY_NOT}", file=sys.stderr)
        return 2
    floors, context, yaml = MATCHER
    text = args.reference.read_text() if args.reference else subprocess.run(
        ["gh", "help", "reference"], capture_output=True, text=True, check=True).stdout
    version = subprocess.run(["gh", "--version"], capture_output=True, text=True).stdout.split("\n")[0]
    nodes = parse_reference(text)
    groups = {p[:-1] for p in nodes if len(p) > 1}
    leaves = sorted(p for p in nodes if p not in groups)
    print(f"{version}: {len(nodes)} commands in the reference, {len(groups)} groups and {len(leaves)} subcommands; "
          f"profiles {PROFILES}")

    problems = []
    # The classification must name exactly the reference's commands.
    for path in sorted(groups):
        if not denied_whole(path) and path != ("pr",) and " ".join(path) not in SPLIT:
            problems.append(f"UNCLASSIFIED group: gh {' '.join(path)} ({nodes[path]['summary']})")
    for path in leaves:
        if classify(path, "lead") is None:
            problems.append(f"UNCLASSIFIED: gh {' '.join(path)} ({nodes[path]['summary']})")
    for key, (denied, allowed) in SPLIT.items():
        if tuple(key.split()) not in groups:
            problems.append(f"STALE: the classification names group gh {key}, which gh no longer has")
        for leaf in sorted(denied | allowed):
            if tuple(key.split()) + (leaf,) not in nodes:
                problems.append(f"STALE: the classification names gh {key} {leaf}, which gh no longer has")

    deny = {}
    for role in ROLES:
        path = PROFILES / role / "config.yaml"
        deny[role] = (yaml.safe_load(path.read_text()).get("approvals") or {}).get("deny") or []
    cases = [(role, f"gh {spelling} example-arg", want)
             for path in leaves for role in ROLES if (want := classify(path, role)) is not None
             for spelling in spellings(path, nodes)]
    cases += [(role, f"gh {spelling} example-arg", False) for role in ROLES for spelling in HIDDEN_ALLOWED]
    cases += [(role, f"gh {spelling} example-arg", True) for role in ROLES for spelling in HIDDEN_DENIED]
    checked = {role: [0, 0] for role in ROLES}      # [commands that must be denied, commands that must be allowed]
    for role, command, want in cases:
        with mock.patch.object(context, "_get_approval_config", return_value={"mode": "off", "deny": deny[role]}):
            got = floors._match_user_deny_rule(command) is not None
        checked[role][0 if want else 1] += 1
        if got != want:
            problems.append(f"{role}: `{command}` is {'denied' if got else 'allowed'}, "
                            f"the classification says {'deny' if want else 'allow'}")
    for role in ROLES:
        print(f"  {role:10} {sum(checked[role])} commands: {checked[role][0]} must be denied, {checked[role][1]} must be allowed")
    for line in problems:
        print("  " + line)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
