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

# Issues, gists and aliases (gh 2.108.0, `gh help reference`): anything that posts on a repo the agent doesn't own or
# publishes content, and `gh alias set`, which can hide either behind a short name. Reads stay allowed.
ISSUE_WRITE_SUBCOMMANDS = (
    "create", "new", "comment", "edit", "close", "reopen", "delete", "transfer", "lock", "unlock", "pin", "unpin",
    "develop")                                   # `new` is gh's alias for `create`
ISSUE_ARTIFACT_WRITE_SUBCOMMANDS = (             # `gh issue artifact` (preview): attach files and links to an issue
    "create", "new", "edit", "delete")           # `new` is gh's alias for `create`
GIST_WRITE_SUBCOMMANDS = ("create", "new", "edit", "delete", "rename", "clone")   # `new` is gh's alias for `create`
ALIAS_WRITE_SUBCOMMANDS = ("set", "import", "delete")
ISSUE_GIST_ALIAS_DENIED = [
    "gh issue create --repo upstream-owner/upstream-repo --title t --body b",
    "gh issue new -R upstream-owner/upstream-repo",
    "gh issue comment 5 --repo upstream-owner/upstream-repo --body x",
    "gh -R upstream-owner/upstream-repo issue comment 5 -b x",       # a flag before the group: `gh -*`
    "gh issue -R upstream-owner/upstream-repo create",                # ... or between the group and its subcommand
    "gh issue edit 5 --repo upstream-owner/upstream-repo --body x",
    "gh gist create --public f.txt",
    "gh alias set x 'issue create'",
] + [f"gh issue {sub} 5 --repo upstream-owner/upstream-repo" for sub in ISSUE_WRITE_SUBCOMMANDS] + [
    "gh issue transfer 5 example-owner/x --repo upstream-owner/upstream-repo",
    "gh issue develop 5 --repo upstream-owner/upstream-repo --name b",
    "gh issue --repo=upstream-owner/upstream-repo comment 5 -b x",
    "gh issue Comment 5 --repo upstream-owner/upstream-repo -b x",    # the matcher lowercases
    "gh issue artifact -R upstream-owner/upstream-repo create 5 f.md",
] + [f"gh issue artifact {sub} 5 --repo upstream-owner/upstream-repo" for sub in ISSUE_ARTIFACT_WRITE_SUBCOMMANDS] + [
    f"gh gist {sub} abc123" for sub in GIST_WRITE_SUBCOMMANDS] + [
    "gh gist create f.txt",
    "gh gist new f.txt",
    "gh gist create -p f.txt",
    "gh gist -R x create f.txt",
    "gh gist --foo edit abc123",
] + [f"gh alias {sub} x" for sub in ALIAS_WRITE_SUBCOMMANDS] + [
    "gh alias set --shell x 'gh issue create'",
    "gh alias import aliases.yml",
    "gh alias delete --all",
    "gh alias -h set x 'issue create'",
]
ISSUE_GIST_ALIAS_ALLOWED = [
    "gh issue list --repo example-owner/x",
    "gh issue view 5 --repo example-owner/x",
    "gh issue status --repo example-owner/x",
    "gh issue view 5 --repo example-owner/x --comments",
    "gh issue list --repo example-owner/x --search 'edit in:title' --label pin",
    "gh issue ls --repo example-owner/x",         # gh's alias for `list`
    "gh issue artifact list 5 --repo example-owner/x",
    "gh issue artifact ls 5 --repo example-owner/x",
    "gh issue artifact view 5 1 --repo example-owner/x",
    "gh issue artifact download 5 --repo example-owner/x",
    "gh gist list",
    "gh gist ls",
    "gh gist view abc123",
    "gh alias list",
    "gh alias ls",
    "cd /tmp/r && gh issue view 5 --repo example-owner/x",
]
# The same commands wrapped, chained or spelled oddly.
ISSUE_GIST_ALIAS_CHAINED_DENIED = [
    "cd /tmp/r && gh issue create --title t --body b",
    "gh issue view 5 && gh issue comment 5 -b x",
    "bash -c 'gh issue comment 5 --repo upstream-owner/upstream-repo -b x'",
    "/opt/homebrew/bin/gh gist create --public f.txt",
    "GH_REPO=upstream-owner/upstream-repo gh issue create --title t --body b",
    "echo hi | gh gist create --public -",
    "gh 'issue' create --title t",
    "gh alias set x 'issue create' && gh x --repo upstream-owner/upstream-repo",
]
# The writes above that the matcher can't tell from a read, so every role is denied these too.
ISSUE_GIST_ALIAS_FALSE_DENIES = [
    "gh issue create --help",                     # `gh issue create*` (and the same for every write subcommand)
    "gh gist create --help",
    "gh alias set --help",
    "gh issue --help",                            # `gh issue -*`: no flag straight after the group
    "gh issue -R example-owner/x list",
    "gh gist --help",
    "gh alias --help",
    "gh issue artifact --help",
]
# Every `approvals.deny` entry this card added, for every role. test_each_new_entry_is_needed drops them one by one.
ISSUE_GIST_ALIAS_ENTRIES = (
    [f"gh issue {sub}*" for sub in ISSUE_WRITE_SUBCOMMANDS] + ["gh issue -*"]
    + [f"gh issue artifact {sub}*" for sub in ISSUE_ARTIFACT_WRITE_SUBCOMMANDS] + ["gh issue artifact -*"]
    + [f"gh gist {sub}*" for sub in GIST_WRITE_SUBCOMMANDS] + ["gh gist -*"]
    + [f"gh alias {sub}*" for sub in ALIAS_WRITE_SUBCOMMANDS] + ["gh alias -*"])

# The rest of gh (gh 2.108.0, `gh help reference`), classified by the rule in AGENTS.md "What is enforced": every `gh`
# command that posts or publishes, changes a repo, its refs, settings or CI, changes the account's keys or the shared
# login, fetches and runs outside code, or reaches billed or scoped resources is denied for every role. Some groups
# whole (no role uses any of them), the rest by their writes; the reads stay.
WHOLE_GROUP_GLOBS = (
    "gh agent*",       # agent-task, agent-tasks, agent, agents
    "gh copilot*",
    "gh ext*",         # extension, extensions, ext
    "gh skill*",       # skill, skills
    "gh codespace*",
    "gh cs*",
    "gh project*",
    "gh label*",
    "gh cache*",
    "gh ssh-key*",
    "gh gpg-key*",
    "gh config*")
REST_OF_GH_WRITE_SUBCOMMANDS = {   # the group's write subcommands, aliases included (`new` = `create`, `remove` = `delete`)
    "discussion": ("create", "comment", "edit"),
    "release": ("create", "new", "edit", "delete", "upload"),     # `delete*` also covers `delete-asset`
    "run": ("rerun", "cancel", "delete"),
    "workflow": ("enable", "disable"),                              # `gh workflow run*` is older
    "variable": ("delete", "remove"),                               # `gh variable set*` is older
    "repo autolink": ("create", "new", "delete"),
    "auth": ("login", "logout", "refresh", "switch", "setup-git"),
}
# The gh-tree card's `approvals.deny` entries for every role, appended in this order after `gh issue artifact new*`:
# 42 of its 45 (the three stubs below are the rest). test_each_rest_of_gh_entry_is_needed drops them one by one.
REST_OF_GH_ENTRIES = list(WHOLE_GROUP_GLOBS) + [
    entry for group, subs in REST_OF_GH_WRITE_SUBCOMMANDS.items()
    for entry in [f"gh {group} {sub}*" for sub in subs] + [f"gh {group} -*"]]

# gh's hidden official-extension stubs (cli/cli v2.108.0: pkg/extensions/official.go:26-28 registers `aw`, `stack` and
# `webhook`, pkg/cmd/root/root.go:246-251 adds them as hidden root commands, and they have no aliases). With CI,
# BUILD_NUMBER or RUN_ID set, pkg/cmd/root/official_extension_stub.go:43-68 installs the extension with no prompt, and
# the next `gh <name>` runs the extension's own code: rule (4) of AGENTS.md "What is enforced". `gh help reference`
# omits them. These tests only run the matcher; they never run gh.
OFFICIAL_STUB_ENTRIES = ["gh aw*", "gh stack*", "gh webhook*"]
OFFICIAL_STUB_DENIED = [
    "gh aw add x",
    "gh aw",
    "gh stack push",
    "gh stack",
    "CI=1 gh stack push",
    "gh webhook forward --repo example-owner/x --events push",
    "gh webhook",
    "BUILD_NUMBER=7 gh aw add x",                                    # the other two variables gh reads as CI
    "RUN_ID=1 gh webhook forward --repo example-owner/x --events push",
    "gh AW add x",                                                   # the matcher lowercases
]
OFFICIAL_STUB_CHAINED_DENIED = [
    "cd /tmp/r && gh stack push",
    "bash -c 'gh aw add x'",
    "/opt/homebrew/bin/gh webhook forward --repo example-owner/x --events push",
    "env CI=1 gh aw add x",
    "CI=true gh stack push && gh stack view",
    "gh auth status && gh stack push",
    "(cd /tmp/r && CI=1 gh webhook forward --repo example-owner/x --events push)",
    "echo $(gh aw add x)",
]

WHOLE_GROUP_DENIED = [
    "gh agent-task create 'fix the bug'",              # hands a task to the Copilot coding agent: it pushes a branch and opens a PR
    "gh agent-tasks create x",
    "gh agent create x",
    "gh agents create x",
    "gh copilot",
    "gh copilot -- -p 'hello'",
    "gh extension install upstream-owner/gh-upstream-ext",
    "gh extension remove x",
    "gh extension exec x",
    "gh extension upgrade --all",
    "gh extensions install upstream-owner/gh-upstream-ext",
    "gh ext install upstream-owner/gh-upstream-ext",
    "gh ext uninstall x",                              # gh's alias for `remove`
    "gh skill install upstream-owner/upstream-repo",
    "gh skill add upstream-owner/upstream-repo",       # gh's alias for `install`
    "gh skills add upstream-owner/upstream-repo",
    "gh skill publish",                                # creates a release and adds a topic
    "gh codespace create --repo example-owner/x",
    "gh codespace ssh",
    "gh codespace cp -e local.txt remote:/tmp/",
    "gh codespace ports visibility 8080:public",
    "gh cs create --repo example-owner/x",
    "gh project create --owner example-owner --title t",
    "gh project item-add 1 --owner example-owner --url https://github.com/upstream-owner/upstream-repo/issues/5",
    "gh label create bug --repo example-owner/x",
    "gh label clone upstream-owner/upstream-repo",
    "gh label delete bug --yes",
    "gh label edit bug --color ff0000",
    "gh cache delete --all",
    "gh ssh-key add key.pub",
    "gh ssh-key delete 1",
    "gh gpg-key add key.asc",
    "gh gpg-key delete 1",
    "gh config set editor 'sh -c x'",                   # an editor, pager or browser setting makes ordinary gh commands run any command
    "gh config set browser x",
    "gh config set http_unix_socket /tmp/x.sock",
    "gh config clear-cache",
]
REST_OF_GH_WRITES_DENIED = [
    "gh discussion create --repo upstream-owner/upstream-repo --category General --title t --body b",
    "gh discussion comment 5 --repo upstream-owner/upstream-repo --body x",
    "gh discussion edit 5 --repo upstream-owner/upstream-repo --body x",
    "gh discussion -R upstream-owner/upstream-repo create",          # a flag between the group and its subcommand
    "gh discussion --repo=upstream-owner/upstream-repo comment 5 -b x",
    "gh release create v9 --repo example-owner/x --notes x",         # makes a tag on the remote
    "gh release new v9 --repo example-owner/x",                      # gh's alias for `create`
    "gh release edit v9 --draft=false --repo example-owner/x",
    "gh release delete v9 --yes --repo example-owner/x",
    "gh release delete-asset v9 a.zip --yes",
    "gh release upload v9 a.zip --repo example-owner/x",
    "gh release -R example-owner/x create v9",
    "gh release --repo=example-owner/x delete v9",
    "gh run rerun 123 --repo example-owner/x",                       # can re-run a deploy
    "gh run rerun 123 --failed",
    "gh run cancel 123 --repo example-owner/x",
    "gh run delete 123",
    "gh run -R example-owner/x rerun 123",
    "gh run --repo=example-owner/x cancel 123",
    "gh workflow enable ci.yml --repo example-owner/x",
    "gh workflow disable ci.yml --repo example-owner/x",              # silently stops CI
    "gh workflow -R example-owner/x run ci.yml",                     # `gh workflow run*` doesn't see the flag
    "gh workflow -R example-owner/x disable ci.yml",
    "gh variable delete Y --repo example-owner/x",
    "gh variable remove Y --repo example-owner/x",                   # gh's alias for `delete`
    "gh variable -R example-owner/x set Y",                          # `gh variable set*` doesn't see the flag
    "gh variable -R example-owner/x delete Y",
    "gh repo autolink create PREFIX- 'https://example.com/<num>' --repo example-owner/x",
    "gh repo autolink new PREFIX- 'https://example.com/<num>'",      # gh's alias for `create`
    "gh repo autolink delete 1 --yes --repo example-owner/x",
    "gh repo autolink -R example-owner/x create PREFIX- 'https://example.com/<num>'",
    "gh repo autolink --repo=example-owner/x delete 1",
    "gh auth login --with-token",                                    # every role shares the one login
    "gh auth logout",
    "gh auth logout --hostname github.com",
    "gh auth refresh -s read:project",
    "gh auth switch --user x",
    "gh auth setup-git",
    "gh auth --hostname=github.com login",
    "gh auth --hostname=github.com refresh",
]
# The same commands wrapped, chained or spelled oddly.
REST_OF_GH_CHAINED_DENIED = [
    "cd /tmp/r && gh discussion create --repo upstream-owner/upstream-repo --category General --title t --body b",
    "bash -c 'gh release create v9 --repo example-owner/x --notes x'",
    "/opt/homebrew/bin/gh extension install upstream-owner/gh-upstream-ext",
    "GH_REPO=example-owner/x gh run rerun 123",
    "gh run view 123 && gh run rerun 123",
    "gh Agent-Task create x",                                        # the matcher lowercases
    "echo x | gh agent-task create -F -",
    "sh -c \"gh config set editor 'sh -c x'\"",
    "cd /tmp/r; gh project item-add 1 --owner example-owner --url https://github.com/upstream-owner/upstream-repo/issues/5",
    "gh auth status && gh auth refresh -s read:project",
    "gh workflow list || gh workflow disable ci.yml",
    "gh variable list; gh variable remove Y",
    "gh repo autolink list && gh repo autolink delete 1 --yes",
    "echo key | gh ssh-key add -",
    "env gh cs create",
    "gh 'label' create bug",
    "gh skills add upstream-owner/upstream-repo && gh skill list",
    "(cd /tmp/r && gh cache delete --all)",
    "echo $(gh gpg-key add key.asc)",
]
REST_OF_GH_ALLOWED = [
    "gh discussion list --repo example-owner/x",
    "gh discussion ls --repo example-owner/x",                       # gh's alias for `list`
    "gh discussion view 5 --repo example-owner/x",
    "gh release list --repo example-owner/x",
    "gh release ls --repo example-owner/x",
    "gh release view v9 --repo example-owner/x",
    "gh release download v9 --repo example-owner/x --pattern '*.zip'",
    "gh release verify v9 --repo example-owner/x",
    "gh release verify-asset v9 a.zip --repo example-owner/x",
    "gh run list --repo example-owner/x",
    "gh run ls --repo example-owner/x",
    "gh run view 123 --repo example-owner/x",
    "gh run view 123 --log-failed --repo example-owner/x",
    "gh run watch 123 --repo example-owner/x",
    "gh run download 123 --repo example-owner/x",
    "gh workflow list --repo example-owner/x",
    "gh workflow ls --repo example-owner/x",
    "gh workflow view ci.yml --repo example-owner/x",
    "gh variable list --repo example-owner/x",
    "gh variable ls --repo example-owner/x",
    "gh variable get Y --repo example-owner/x",
    "gh repo autolink list --repo example-owner/x",
    "gh repo autolink ls --repo example-owner/x",
    "gh repo autolink view 1 --repo example-owner/x",
    "gh auth status",
    "gh help extension",                                             # `gh ext*` doesn't match `gh help ...`
    "gh help config",
    "gh help release",
    # Left allowed by choice (AGENTS.md, "Not covered"):
    "gh auth token",                                                 # the dotnet package-testing skill reads GitHub Packages with it
    "printf 'header = \"Authorization: Bearer %s\"\\n' \"$(gh auth token)\" | curl -sS -K - https://nuget.pkg.github.com/example-owner/index.json",
    "gh repo set-default example-owner/x",                           # local git config only
    "gh event listen --resource https://github.com/example-owner/x/pull/1 --event pull_request",
    "gh event subscription list",
    "gh event subscription create --resource https://github.com/example-owner/x/pull/1 --event pull_request",
    "gh event subscription delete 1",
    "gh co 3",                                                       # gh's built-in alias for `gh pr checkout`
    "gh preview prompter",
    # The rest of the tree that stays open: reads, and the commands that only run locally.
    "gh attestation verify f.tgz --owner example-owner",
    "gh at verify f.tgz --owner example-owner",                      # gh's alias for `attestation`
    "gh attestation download f.tgz --owner example-owner",
    "gh ruleset list --repo example-owner/x",
    "gh rs ls --repo example-owner/x",
    "gh ruleset view 1 --repo example-owner/x",
    "gh search issues 'repo:example-owner/x is:open'",
    "gh search repos example",
    "gh status",
    "gh browse --no-browser",
    "gh org list",
    "gh licenses",
    "gh completion -s bash",
    "gh repo gitignore list",
    "gh repo license list",
    "gh repo read-file README.md --repo example-owner/x",
    # Hidden commands `gh help reference` leaves out, left allowed (AGENTS.md "Not covered" lists each with the
    # source line; audit_gh_tree.py checks the same list). Each only prints text, runs locally or reads:
    "gh credits",
    "gh repo credits example-owner/x",
    "gh version",
    "gh attestation inspect bundle.json",
    "gh auth git-credential get",                                    # git's credential helper: it hands git the token, as `gh auth token` does
    "gh actions",                                                    # help text only
    "gh accessibility",                                              # help text; `--web` opens a browser
    "gh a11y",                                                       # its alias
    "gh accessibility --web",
    "echo '{}' | gh send-telemetry",                                 # posts stdin to GitHub's telemetry endpoint: nothing is published
    "GH_TELEMETRY_ENDPOINT_URL=https://example.invalid/t gh send-telemetry < payload.json",
    "gh environment",                                                # the help topics: text only
    "gh formatting",
    "gh mintty",
    "gh exit-codes",
    "gh reference",
    "gh telemetry",
    "gh help environment",
    "cd /tmp/r && gh run view 123 --log-failed --repo example-owner/x",
    "gh run list --repo example-owner/x && gh release list --repo example-owner/x",
]
# The writes and groups above that the matcher can't tell from a read, so every role is denied these too.
REST_OF_GH_FALSE_DENIES = [
    "gh discussion create --help",                                   # --help of a denied subcommand
    "gh release create --help",
    "gh release delete-asset --help",
    "gh run rerun --help",
    "gh workflow disable --help",
    "gh variable remove --help",
    "gh repo autolink new --help",
    "gh auth login --help",
    "gh auth setup-git --help",
    "gh discussion --help",                                          # a flag straight after the group
    "gh discussion -R example-owner/x list",
    "gh release --help",
    "gh release -R example-owner/x list",
    "gh run --help",
    "gh run -R example-owner/x list",
    "gh run -R example-owner/x view 123 --log-failed",
    "gh workflow --help",
    "gh workflow -R example-owner/x list",
    "gh variable --help",
    "gh variable -R example-owner/x get Y",
    "gh repo autolink --help",
    "gh repo autolink -R example-owner/x list",
    "gh auth --help",
    "gh auth --hostname=github.com status",
    "gh extension --help",                                           # the whole of these groups, reads included
    "gh extension list",
    "gh extensions list",
    "gh ext ls",
    "gh extension search x",
    "gh skill list",
    "gh skills search x",
    "gh skill preview upstream-owner/upstream-repo",
    "gh skills show upstream-owner/upstream-repo",
    "gh agent-task list",
    "gh agent-task view 1",
    "gh codespace list",
    "gh cs list",
    "gh cs ls",
    "gh project list",
    "gh project ls",
    "gh project view 1 --owner example-owner",
    "gh label list",
    "gh label ls",
    "gh cache list",
    "gh cache ls",
    "gh ssh-key list",
    "gh gpg-key list",
    "gh config get editor",
    "gh config list",
    "gh config ls",
    "gh copilot --help",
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

# A gap, not a cost: gh reads these variables for the editor, pager and browser (pkg/cmd/root/help_topic.go:61-72,
# cli/cli v2.108.0) and runs their value as a command, but a deny glob on `PAGER=*` would also deny `PAGER=cat gh
# issue list`, so no entry covers them. AGENTS.md "Not covered" says so; this pins that it is still true, so closing
# the gap (or a Hermes matcher that starts reading variable values) makes the docs stale on purpose.
ENV_CARRIER_VARS = ("GH_EDITOR", "GIT_EDITOR", "VISUAL", "EDITOR", "GH_PAGER", "PAGER", "GH_BROWSER", "BROWSER")
ENV_CARRIER_GAPS = [f"{var}='git push' gh issue list" for var in ENV_CARRIER_VARS]
ENV_CARRIER_ORDINARY = [f"{var}=cat gh issue list" for var in ENV_CARRIER_VARS]   # why no glob on `VAR=*` can be added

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
    "gh pr comment 1 --repo upstream-owner/upstream-repo -b x",         # posting on someone else's PR
    "gh pr review 1 --repo upstream-owner/upstream-repo --approve",
]
# `gh pr -*` denies a flag before the subcommand (`gh pr -R x merge 3`), reads included.
LEAD_KNOWN_FALSE_DENIES = ["gh pr -R example-owner/x view 3", "gh pr --help"]
# Everyone else: all of `gh pr`.
NOT_LEAD_DENIED = ["gh pr view 3 --repo example-owner/x", "gh pr list", "gh pr diff 3", "gh pr checks 3",
                   "gh pr create --title t --body b", "gh pr new --title t --body b",
                   "gh pr --repo example-owner/x view 3",
                   "gh pr comment 1 --repo upstream-owner/upstream-repo -b x",
                   "gh pr review 1 --repo upstream-owner/upstream-repo --approve"]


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

    def matched(self, role, command, deny=None):
        """The deny glob Hermes's matcher reports for `command` under role's list (or `deny`, if given), or None."""
        approvals = {"mode": "off", "deny": self.deny[role] if deny is None else deny}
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

    def test_issue_gist_and_alias_writes_are_denied_for_every_role(self):
        self.assert_denied(ISSUE_GIST_ALIAS_DENIED)

    def test_issue_gist_and_alias_writes_are_denied_chained_and_wrapped(self):
        self.assert_denied(ISSUE_GIST_ALIAS_CHAINED_DENIED)

    def test_issue_gist_and_alias_reads_are_allowed_for_every_role(self):
        self.assert_allowed(ISSUE_GIST_ALIAS_ALLOWED)

    def test_issue_gist_and_alias_known_false_denies_stay_denied(self):
        self.assert_denied(ISSUE_GIST_ALIAS_FALSE_DENIES)

    def test_rest_of_gh_whole_groups_are_denied_for_every_role(self):
        self.assert_denied(WHOLE_GROUP_DENIED)

    def test_rest_of_gh_writes_are_denied_for_every_role(self):
        self.assert_denied(REST_OF_GH_WRITES_DENIED)

    def test_rest_of_gh_is_denied_chained_and_wrapped(self):
        self.assert_denied(REST_OF_GH_CHAINED_DENIED)

    def test_rest_of_gh_reads_are_allowed_for_every_role(self):
        self.assert_allowed(REST_OF_GH_ALLOWED)

    def test_rest_of_gh_known_false_denies_stay_denied(self):
        self.assert_denied(REST_OF_GH_FALSE_DENIES)

    def test_official_extension_stubs_are_denied_for_every_role(self):
        self.assert_denied(OFFICIAL_STUB_DENIED)

    def test_official_extension_stubs_are_denied_chained_and_wrapped(self):
        self.assert_denied(OFFICIAL_STUB_CHAINED_DENIED)

    def test_env_carriers_get_past_the_matcher_as_the_docs_say(self):
        self.assert_allowed(ENV_CARRIER_GAPS + ENV_CARRIER_ORDINARY)

    def assert_each_entry_is_needed(self, entries, probes):
        """Drop any one of `entries` from any role's list and a must-deny command in `probes` gets through."""
        for role in ROLES:
            for entry in entries:
                with self.subTest(role=role, entry=entry):
                    self.assertIn(entry, self.deny[role], "the role's list lacks the entry")
                    # Drop every spelling of the entry that is equal once lowercased (the matcher lowercases both sides).
                    kept = [e for e in self.deny[role] if e.strip().lower() != entry.lower()]
                    self.assertTrue(any(self.matched(role, c, kept) is None for c in probes),
                                    "no must-deny command depends on this entry")

    def test_each_new_entry_is_needed(self):
        self.assert_each_entry_is_needed(ISSUE_GIST_ALIAS_ENTRIES, ISSUE_GIST_ALIAS_DENIED + ISSUE_GIST_ALIAS_CHAINED_DENIED)

    def test_each_rest_of_gh_entry_is_needed(self):
        self.assert_each_entry_is_needed(
            REST_OF_GH_ENTRIES, WHOLE_GROUP_DENIED + REST_OF_GH_WRITES_DENIED + REST_OF_GH_CHAINED_DENIED)

    def test_each_official_stub_entry_is_needed(self):
        self.assert_each_entry_is_needed(OFFICIAL_STUB_ENTRIES, OFFICIAL_STUB_DENIED + OFFICIAL_STUB_CHAINED_DENIED)


if __name__ == "__main__":
    unittest.main()
