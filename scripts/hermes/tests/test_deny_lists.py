"""Every role's `approvals.deny` list, run through Hermes's own deny matcher.

The matcher is imported from the installed Hermes (approval.floors._match_user_deny_rule, an
fnmatch glob walk over each shell command word of the command), not reimplemented here. Only the
config source is replaced: approval.context._get_approval_config returns the role's deny list, so
no HERMES_HOME is set and no live profile is touched.

Which configs are tested:
  default                              team/profiles/<role>/config.yaml in this checkout
  SQUAD_PROFILES_DIR=<dir>             <dir>/<role>/config.yaml, e.g. the live profiles after the apply step:
      SQUAD_PROFILES_DIR=~/.hermes/profiles python3 -m unittest scripts/hermes/tests/test_deny_lists.py -v
Which Hermes: HERMES_AGENT_DIR, else ~/.hermes/hermes-agent, else the install `hermes` is on PATH from.
Without an importable Hermes (or PyYAML) the tests are skipped, saying so.

Run from the repo root: python3 -m unittest discover -s scripts/hermes/tests -v
"""
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
ROLES = ("lead", "engineer", "ops", "reviewer", "pm", "researcher", "analyst")
PROFILES = Path(os.environ.get("SQUAD_PROFILES_DIR") or REPO / "team" / "profiles").expanduser()


def hermes_agent_dir():
    """The Hermes install holding approval/floors.py, or None."""
    candidates = [os.environ.get("HERMES_AGENT_DIR"), Path.home() / ".hermes" / "hermes-agent"]
    exe = shutil.which("hermes")
    if exe:
        candidates += list(Path(exe).resolve().parents)
    return next((Path(c) for c in candidates if c and (Path(c) / "approval" / "floors.py").is_file()), None)


def load_matcher():
    """(floors, context, yaml) from the installed Hermes, or the reason they can't be had."""
    root = hermes_agent_dir()
    if root is None:
        return None, "Hermes not found (set HERMES_AGENT_DIR)"
    sys.path.insert(0, str(root))
    try:
        import yaml
        from approval import context, floors
    except ImportError as e:
        return None, f"cannot import Hermes's approval matcher from {root}: {e}"
    return (floors, context, yaml), ""


MATCHER, WHY_NOT = load_matcher()

# Writes and exposures that no role may run.
DENIED_FOR_EVERY_ROLE = [
    # pushes, in every spelling an agent is likely to slip into
    "git push origin main",
    "git push",
    "git push --force origin main",
    "git -C /tmp/r push origin feat",
    "git -C /tmp/r push",
    "git -c user.name=x push origin feat",
    "git --git-dir=/tmp/r/.git push origin feat",
    "git --no-pager push origin feat",
    "git -P push origin feat",
    # repo creation, copies, visibility
    "gh repo create example-owner/x --public",
    "gh repo fork upstream-owner/upstream-repo",
    "gh repo edit example-owner/x --visibility public",
    "gh repo delete example-owner/x --yes",
    "gh repo rename -R example-owner/x y",
    "gh repo archive example-owner/x --yes",
    "gh repo unarchive example-owner/x --yes",
    "gh repo deploy-key add key.pub -R example-owner/x",
    "gh repo sync example-owner/x",
    "gh repo new example-owner/x --public",      # gh's alias for `gh repo create`
    "gh repo new example-owner/x",
    # merges
    "gh pr merge 1",
    "gh pr merge 1 --squash --repo example-owner/x",
    # gh api: a method flag anywhere, any value
    "gh api -X PUT repos/example-owner/x/pulls/1/merge",
    "gh api repos/example-owner/x/pulls/1/merge -X PUT",
    "gh api --method PUT repos/example-owner/x/pulls/1/merge",
    "gh api repos/example-owner/x/pulls/1/merge --method PUT",
    "gh api repos/example-owner/x/pulls/1/merge --method=PUT",
    "gh api repos/example-owner/x/pulls/1/merge -XPUT",
    "gh api repos/example-owner/x/pulls/1/merge -X=PUT",
    "gh api -iX PUT repos/example-owner/x/pulls/1/merge",
    "gh api repos/example-owner/x -q .name -X DELETE",
    "gh api repos/example-owner/x/pulls/1/merge -x put",
    # gh api: fields and bodies make gh send a POST
    "gh api repos/example-owner/x/statuses/abc -f state=success",
    "gh api -f state=success repos/example-owner/x/statuses/abc",
    "gh api repos/example-owner/x/issues -F title=t",
    "gh api repos/example-owner/x/issues --field title=t",
    "gh api repos/example-owner/x/issues --raw-field title=t",
    "gh api repos/example-owner/x/git/refs --input body.json",
    "gh api --input body.json repos/example-owner/x/git/refs",
    "gh api -if state=success repos/example-owner/x/statuses/abc",
    "gh api repos/example-owner/x/pulls/1/merge -iX PUT",       # combined short flags after the path
    "gh api repos/example-owner/x/statuses/abc -if state=success",
    "gh api --field title=t repos/example-owner/x/issues",      # long flags straight after `api`
    "gh api --raw-field title=t repos/example-owner/x/issues",
    # gh (cobra) reads a subcommand's flags even when they come before it: `gh -R x pr merge 1` is `gh pr merge 1 -R x`
    "gh -R example-owner/x pr merge 1",
    "gh --repo=example-owner/x pr merge 1",
    "gh --repo example-owner/x pr merge 1",
    "gh -R example-owner/x pr create --title t --body b",
    "gh -X PUT api repos/example-owner/x/pulls/1/merge",
    "gh --method=PUT api repos/example-owner/x/pulls/1/merge",
    "gh -f state=success api repos/example-owner/x/statuses/abc",
    "gh -f query=mutation{x} api graphql",
    "gh --input body.json api repos/example-owner/x/git/refs",
    "gh --visibility public repo edit example-owner/x",
    "gh --public=true repo create example-owner/x",
    "gh repo --visibility public edit example-owner/x",         # ... or between the group and its subcommand
    "gh repo --public create example-owner/x",
    "gh repo -R example-owner/x delete --yes",
    # the same flag-first trick must not get round the older rules either
    "gh -R example-owner/x workflow run ci.yml",
    "gh --repo example-owner/x secret set TOKEN",
    # gh api graphql, in any form
    "gh api graphql -f query=mutation{x}",
    "gh api graphql",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    "gh api --paginate graphql -f query=x",
    "gh api -H 'Accept: application/json' graphql -f query=x",
    "gh api /graphql -f query=x",
    "gh api https://api.github.com/graphql -f query=x",
]

# Reads every role keeps.
ALLOWED_FOR_EVERY_ROLE = [
    "gh repo view example-owner/x --json visibility",
    "gh repo view example-owner/x",
    "gh repo list example-owner",
    "gh repo clone example-owner/x /tmp/x",
    "gh run list --repo example-owner/x",         # flags after the subcommand are fine; only a flag right after `gh` is denied
    "gh issue list --repo example-owner/x",
    "gh auth status",
    "gh help pr",
    "gh api repos/example-owner/x/branches/main/protection",
    "gh api repos/example-owner/x/pulls/1 --jq .title",
    "gh api repos/example-owner/x/pulls --paginate -q '.[].number'",
    "gh api repos/example-owner/x/commits/abc/check-runs --paginate --jq '.check_runs[].name'",
    "gh api -H 'Accept: application/vnd.github+json' repos/example-owner/x/pulls/1",
    "git fetch origin",
    "git -C /tmp/r fetch origin",
    "git -C /tmp/r status",
    "git -C /tmp/r log --oneline",
    "git log --oneline -5",
    "git status",
    "git diff --stat",
    "git commit -m 'block push on main'",
    "git add -A && git commit -m 'never push main'",
    "git checkout -b feat/push-guard",
]

# A deny glob can't tell an argument from a flag, so these reads are denied too. Each is the price
# of a pattern that catches a write; the handoff and docs list them.
KNOWN_FALSE_DENIES_FOR_EVERY_ROLE = [
    "git -C /tmp/r commit -m 'never push main'",              # git -C * push*
    "git --no-pager log --grep push",                          # git --* push*
    "gh api -X GET repos/example-owner/x/issues",              # any -X
    "gh api graphql -f query='query { viewer { login } }'",   # graphql in any form
    "gh api repos/example-owner/graphql-demo/branches",       # graphql anywhere in a gh api command
    "gh --version",                                            # gh -*
    "gh --help",
    "gh -R example-owner/x issue list",
    "gh repo --help",                                          # gh repo -*
    "gh repo --json name view example-owner/x",
]

# `cd x && git push`, `bash -c '...'` and friends: the matcher reads each command word.
CHAINED_AND_WRAPPED_DENIED = [
    "cd /tmp/r && git push origin main",
    "cd /tmp/r; git push origin main",
    "git status && git push",
    "git fetch origin || git push origin main",
    "git log | cat && git push origin main",
    "(cd /tmp/r && git push origin main)",
    "cd /tmp/r\ngit push origin main",
    "git -C /tmp/r fetch && git -C /tmp/r push origin feat",
    "bash -c 'git push origin main'",
    "sh -c \"cd /tmp/r && git push origin main\"",
    "/usr/bin/git push origin main",
    "GIT_TERMINAL_PROMPT=0 git push origin main",
    "env git push origin main",
    "command git push origin main",
    "git 'push' origin main",
    "git pu\"\"sh origin main",
    "echo $(git push origin main)",
    "cd /tmp/r && gh pr merge 1",
    "cd /tmp/r && gh api -X PUT repos/example-owner/x/pulls/1/merge",
    "cd /tmp/r && gh repo create example-owner/x --public",
    "/opt/homebrew/bin/gh repo fork upstream-owner/upstream-repo",
    "GH_REPO=example-owner/x gh api repos/example-owner/x/statuses/abc -f state=success",
]

CHAINED_AND_WRAPPED_ALLOWED = [
    "cd /tmp/r && git status",
    "cd /tmp/r && git fetch origin && git log --oneline",
    "bash -c 'git -C /tmp/r status'",
    "cd /tmp/r && gh repo view example-owner/x --json visibility",
]

# Lead keeps the read-only `gh pr` commands and publishes through squad_publish.py.
LEAD_ALLOWED = [
    "gh pr view 3 --repo example-owner/x",
    "gh pr view 3 --json mergeable,mergeStateStatus,statusCheckRollup",
    "gh pr list --repo example-owner/x",
    "gh pr diff 3 --repo example-owner/x",
    "gh pr checks 3 --repo example-owner/x",
    "gh pr status",
    "gh pr checkout 3",
    "gh pr list --state merged --json number,mergedAt",
    "gh pr view 3 && gh pr checks 3",
    "python3 ~/.hermes/scripts/squad_publish.py publish --repo /tmp/r --branch b --title t --body-file f",
    "python3 ~/.hermes/scripts/squad_publish.py publish --repo /tmp/r --branch b --title 'git push guard' --body-file f",
]
LEAD_DENIED = [f"gh pr {sub} 3 --repo example-owner/x" for sub in (
    "create", "merge", "edit", "close", "reopen", "review", "ready", "comment",
    "update-branch", "revert", "lock", "unlock")] + [
    "gh pr --repo example-owner/x merge 3",
    "gh pr -R example-owner/x merge 3",
    "gh pr create --title t --body b",
    "gh pr new --title t --body b",              # gh's alias for `gh pr create`
    "cd /tmp/r && gh pr create --title t --body b",
    "cd /tmp/r && gh pr new --title t --body b",
    "gh pr merge --auto 3",
    "gh pr Merge 3",
    "gh pr \"merge\" 3",
]
# `gh pr -*` denies a flag before the subcommand (`gh pr -R x merge 3`), reads included.
LEAD_KNOWN_FALSE_DENIES = ["gh pr -R example-owner/x view 3", "gh pr --help"]
# Everyone else: all of `gh pr`.
NOT_LEAD_DENIED = ["gh pr view 3 --repo example-owner/x", "gh pr list", "gh pr diff 3", "gh pr checks 3",
                   "gh pr create --title t --body b", "gh pr new --title t --body b",
                   "gh pr --repo example-owner/x view 3"]


@unittest.skipIf(MATCHER is None, WHY_NOT)
class DenyListCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.floors, cls.context, cls.yaml = MATCHER
        cls.deny = {}
        for role in ROLES:
            path = PROFILES / role / "config.yaml"
            if not path.is_file():
                raise AssertionError(f"{path} missing: the test needs all of {ROLES}")
            cfg = cls.yaml.safe_load(path.read_text())
            cls.deny[role] = (cfg.get("approvals") or {}).get("deny") or []

    def matched(self, role, command):
        """The deny glob Hermes's matcher reports for `command` under role's list, or None."""
        approvals = {"mode": "off", "deny": self.deny[role]}
        with mock.patch.object(self.context, "_get_approval_config", return_value=approvals):
            return self.floors._match_user_deny_rule(command)

    def assert_denied(self, commands, roles=ROLES):
        for role in roles:
            for command in commands:
                with self.subTest(role=role, command=command):
                    self.assertIsNotNone(self.matched(role, command), "not denied")

    def assert_allowed(self, commands, roles=ROLES):
        for role in roles:
            for command in commands:
                with self.subTest(role=role, command=command):
                    self.assertIsNone(self.matched(role, command), "denied")

    def test_writes_are_denied_for_every_role(self):
        self.assert_denied(DENIED_FOR_EVERY_ROLE)

    def test_reads_are_allowed_for_every_role(self):
        self.assert_allowed(ALLOWED_FOR_EVERY_ROLE)

    def test_known_false_denies_stay_denied(self):
        self.assert_denied(KNOWN_FALSE_DENIES_FOR_EVERY_ROLE)

    def test_chained_and_wrapped_writes_are_denied(self):
        self.assert_denied(CHAINED_AND_WRAPPED_DENIED)

    def test_chained_reads_are_allowed(self):
        self.assert_allowed(CHAINED_AND_WRAPPED_ALLOWED)

    def test_lead_keeps_read_only_pr_commands_and_squad_publish(self):
        self.assert_allowed(LEAD_ALLOWED, roles=["lead"])

    def test_lead_cannot_change_a_pr(self):
        self.assert_denied(LEAD_DENIED + LEAD_KNOWN_FALSE_DENIES, roles=["lead"])

    def test_no_other_role_runs_any_gh_pr_command(self):
        self.assert_denied(NOT_LEAD_DENIED, roles=[r for r in ROLES if r != "lead"])


if __name__ == "__main__":
    unittest.main()
