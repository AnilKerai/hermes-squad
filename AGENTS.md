# AGENTS.md

This repo defines two Hermes Agent teams and installs them. `team/profiles/<role>/` holds seven Hermes profile distributions; `install.sh` installs them and wires up the kanban boards. The rest is documentation (`docs/`, `research/`). There is no application code and no build.

## Set the squad up on a machine

Run these in order, from the human's terminal or a top-level Hermes session. A delegated subagent can't complete them, because Hermes refuses kanban board and card changes from `delegate_task` children. Don't work around that guard. Steps marked **human** need a person (a browser sign-in, sudo, or access to private repos); stop and ask rather than working around them.

1. Hermes Agent v0.22 or later is installed (`hermes --version`). If not: `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash`.
2. **human**: sign in to Anthropic once on the default profile: `hermes model`, or `hermes auth add anthropic --no-browser` on a headless server. The roles fall back to the default profile's credentials. Never ask for, type or store keys yourself.
3. **human** (or with their go-ahead): clone the repos the dev squad will work on into `~/git/<repo>` (folder name = board name). Override that root with `SQUAD_GIT_ROOT`. Research output always goes to `~/git/research`, because the research roles' SOULs name that path.
4. Clone this repo and install: `git clone https://github.com/AnilKerai/hermes-squad ~/git/hermes-squad && cd ~/git/hermes-squad && ./install.sh --kanban`. Add `--extras` for the no-model morning digest and dashboard crons. A clone under `~/git` gets its own board like any repo, which is harmless. The run ends with a wiring check: fix every `FAIL` before going on.
5. **human** (it may need sudo on Linux): `hermes gateway install`. The gateway hosts the kanban dispatcher; without it no card is ever picked up.
6. `./install.sh --check` must end with `0 fail`. `WARN` lines name what is still missing. It spends no tokens and changes nothing.

`install.sh` skips any existing profile that wasn't installed from this repo. On a machine where these roles were built by hand (the author's), it changes nothing for them, which is intended. Don't delete or `--force` over those profiles.

Re-run after adding a repo to `~/git`: `scripts/hermes/kanban-repo-boards.sh`. To update after `git pull`: `./install.sh`.

## How cards reach the right role

Every card has an `assignee`: a profile name. The dispatcher (in the gateway) spawns that profile for it. Nothing routes by keywords or descriptions (`kanban.orchestrator_profile` is empty), so the assignee and the board are the whole routing decision:

| Work | Board | Assign to | What happens next |
|---|---|---|---|
| A change in one repo | that repo's board (slug = folder under `~/git`) | `lead`. Unassigned cards also go to `lead` (`kanban.default_assignee`) | `lead` writes `engineer` (application code) and `ops` (infrastructure) cards on the same board, each in its own worktree and branch. Finished cards go through the review lane to `reviewer`. When all children are done, `lead` checks the result against the original card |
| A change spanning repos | `cross-repo` | `lead` | Each child card sets `project=<repo>` and changes one repo |
| A product idea or research question | `research` | `pm`. Always set it explicitly, because the default assignee is `lead` | `pm` writes one `researcher` card per question plus an `analyst` card whose parents are those cards. All of them use workspace `dir:~/git/research` |

Creating a card (the [runbook](docs/runbook.md) has more):

```bash
hermes kanban --board <repo> create "<title>" --body-file card.md --assignee lead
hermes kanban --board research create "<title>" --body-file card.md --assignee pm --workspace dir:~/git/research
```

The card body is the only brief a worker gets: state the goal, constraints, and how to verify the result. When a feature is done, `lead` pushes its final branch and opens one PR through `~/.hermes/scripts/squad_publish.py`, which refuses the default branch and force-pushes. No other role is allowed to push and no role is allowed to merge (a guard against slips, not a lock: see "What is enforced" below). Humans merge the PR.

## What is enforced, and what is only instructed

These are guards against slips, not a security boundary. Every role runs as your own `gh` login (repo and workflow scopes) and `git` credentials, and an agent can reach that token: `gh auth token`, a script it writes, a Python `subprocess`. Nothing below stops an agent that sets out to get around it.

**The rule for `gh`.** Every role is denied any `gh` command that does one of these: (1) posts or publishes on GitHub; (2) changes a repo, its refs, settings, CI or Actions state outside `squad_publish.py`; (3) changes the account's keys or the one login every role shares; (4) fetches and runs outside code or another agent, or makes gh run a command no glob sees; (5) reaches billed or scoped resources the login can't reach today. Everything else stays allowed, and so does each exception recorded under "Not covered". Needing write access to the target repo is not a reason to leave a command open: `gh discussion create` posts publicly on any repo with discussions and needs none. Every command in `gh help reference` (gh 2.108.0) was classified against this once, and so was every hidden command in gh's source at v2.108.0 (see the exceptions below); a command gh adds later is not (see "Not covered").

**Enforced** by each role's `approvals.deny` (Hermes refuses the command even with `approvals.mode: off`), for all seven roles unless noted:
- `git push`, also with options before it (`git -C <path> push`, `git -c … push`, `git --no-pager push`).
- `gh repo create` (and its alias `new`), `fork`, `edit`, `delete`, `rename`, `archive`, `unarchive`, `deploy-key`, `sync`.
- Every `gh api` write: `-X`/`--method` in any position, `-f`/`-F`/`--field`/`--raw-field`/`--input` (gh sends a POST when it has fields), and any `gh api` command naming `graphql`.
- A flag straight after `gh` or after `gh repo` (`gh -R <repo> pr merge 1`, `gh -X PUT api …`, `gh --visibility public repo edit …`, `gh repo --public create …`). gh reads a subcommand's flags there, so every other `gh` glob, the older `gh workflow run`/`gh secret`/`gh variable set` ones included, would miss it.
- Every write of `gh issue` (`create` and its alias `new`, `comment`, `edit`, `close`, `reopen`, `delete`, `transfer`, `lock`, `unlock`, `pin`, `unpin`, `develop`, and `gh issue artifact create` (and its alias `new`)/`edit`/`delete`), of `gh gist` (`create` and its alias `new`, `edit`, `delete`, `rename`, `clone`) and of `gh alias` (`set`, `import`, `delete`), so an agent can't post on a repo it doesn't own (an upstream project, say), publish a gist, or hide either behind an alias. A flag between the group and its subcommand (`gh issue -R <repo> create`) is denied too. Reads stay: `gh issue list`, `view`, `status`, `gh issue artifact list`, `view`, `download`, `gh gist list`, `view`, `gh alias list`.
- Whole groups of `gh`, reads included, because no role uses any of them. One glob each also covers the group's aliases and a flag before a subcommand:
  - `gh agent-task` (aliases `agent-tasks`, `agent`, `agents`): `create` hands a task to the Copilot coding agent, which pushes a branch and opens a PR, getting round the push and `gh pr` denies.
  - `gh copilot`: downloads and runs the Copilot CLI, an agent with its own shell tools.
  - `gh extension` (`extensions`, `ext`): installs code from any repo that then runs as `gh <name>`.
  - `gh skill` (`skills`): installs agent skills from any repo; `publish` creates a release and adds a topic.
  - `gh codespace` (`cs`): billed cloud VMs, file copy and public ports. The login lacks the `codespace` scope today.
  - `gh project`: project and item writes, `item-add` of an upstream issue. The login lacks the `project` scope today. Both are denied anyway, so the guard doesn't depend on a scope you may add for your own use.
  - `gh label` (a repo's labels) and `gh cache` (Actions caches): repo and Actions state.
  - `gh ssh-key` and `gh gpg-key`: add a credential to the account.
  - `gh config`: an editor, pager or browser setting makes ordinary `gh` commands run any command, and `api_host` redirects gh.
  - `gh aw`, `gh stack`, `gh webhook`: hidden stubs for GitHub's official extensions (`github/gh-aw`, `github/gh-stack`, `cli/gh-webhook`) that `gh help reference` leaves out and that have no aliases. With `CI`, `BUILD_NUMBER` or `RUN_ID` set, running one installs the extension with no prompt, and the next `gh <name>` runs the extension's own code (`pkg/extensions/official.go:26-28`, `pkg/cmd/root/official_extension_stub.go:43-68`, cli/cli v2.108.0).
- The writes of seven more groups, each with a `-*` entry for a flag between the group and its subcommand (`gh run -R <repo> rerun 1`):
  - `gh discussion` (`create`, `comment`, `edit`): public on any repo with discussions, and needs no write access.
  - `gh release` (`create` and its alias `new`, `edit`, `delete`, which also covers `delete-asset`, and `upload`): `create` makes a tag on the remote, which gets round the `git push` deny, and releases are a human step ("Changing a role", step 3).
  - `gh run` (`rerun`, `cancel`, `delete`): `rerun` can re-run a deploy, the reason `gh workflow run` is denied.
  - `gh workflow` (`enable`, `disable`; `run` was already denied): `disable` silently stops CI.
  - `gh variable` (`delete` and its alias `remove`; `set` was already denied) and `gh repo autolink` (`create` and its alias `new`, `delete`).
  - `gh auth` (`login`, `logout`, `refresh`, `switch`, `setup-git`): every role shares the one login, and signing in is a human step (setup step 2).
  - `gh workflow -*` and `gh variable -*` also close a hole in the older entries: `gh workflow -R <repo> run ci.yml` and `gh variable -R <repo> set Y` got past `gh workflow run*` and `gh variable set*`.
  - Reads stay: `gh discussion list`/`view`, `gh release list`/`view`/`download`/`verify`/`verify-asset`, `gh run list`/`view` (`--log-failed` included)/`watch`/`download`, `gh workflow list`/`view`, `gh variable list`/`get`, `gh repo autolink list`/`view`, `gh auth status`.
- `gh pr *` for every role except `lead`. `lead` keeps `gh pr view`, `list`, `diff`, `checks`, `status`, `checkout`, and is denied `create` (and its alias `new`), `merge`, `edit`, `close`, `reopen`, `review`, `ready`, `comment`, `update-branch`, `revert`, `lock`, `unlock` and any `gh pr` with a flag before the subcommand.

`lead` publishes through `squad_publish.py`, which runs `git push` and `gh pr create` as subprocesses the globs never see. The script itself refuses the default branch, refspec-like names, dirty worktrees and non-fast-forward pushes, and never merges (`scripts/hermes/tests/test_squad_publish.py`).

**How the matcher reads a command** (Hermes v1.1.2, from the source): each entry is a case-insensitive `fnmatch` glob (`approval/floors.py:61`; `*` also matches spaces and `/`), tried against the whole command and against the rest of the command from each command word the shell would run (`approval/detection/deny_projection.py:55-80`; the approval gate calls it before the yolo/`off` bypass, `approval/gate.py:1705`). So `cd /tmp/r && git push`, `bash -c 'git push'`, `FOO=1 git push` and `/usr/bin/git push` are all denied, while `git commit -m 'never push main'` is not.

**What the tests prove.** `scripts/hermes/tests/test_deny_lists.py` runs that matcher, imported from the installed Hermes, over every role's list: the writes that must be denied (plain, chained and wrapped), the reads that must stay allowed, and the costs below. `scripts/check_squad.sh` fails when a repo copy lacks a required entry and warns when a live profile does. `scripts/hermes/tests/audit_gh_tree.py` classifies every command in `gh help reference` (nested groups included) as denied or allowed by the rule above, runs each spelling of it (the aliases of groups and of subcommands) through the same matcher with each role's list, checks the hidden commands listed below as allowed or denied, and fails on a mismatch or a command nobody has classified.

**Costs.** A glob can't tell an argument from a flag, so these reads are denied too (the tests pin them): `gh api -X GET …`, any `gh api` command with `graphql` in it (queries and repo names included), `gh pr -R <repo> view` for `lead`, `gh --version`, `gh --help`, `gh repo --help`, `gh -R <repo> issue list` and any other `gh` or `gh repo` command with a flag in that position (put the flag after the subcommand: `gh issue list -R <repo>`), `--help` of any denied subcommand of `gh issue`, `gh issue artifact`, `gh gist`, `gh alias`, `gh discussion`, `gh release`, `gh run`, `gh workflow`, `gh variable`, `gh repo autolink` or `gh auth` (`gh issue create --help`, `gh release create --help`), any command of those groups with a flag before its subcommand (`gh issue -R <repo> list`, `gh run -R <repo> list`, `gh issue --help`; put the flag after the subcommand), every command of a whole-denied group, reads included (`gh extension list`, `gh label list`, `gh config get editor`; to turn prompts off use `GH_PROMPT_DISABLED=1` instead of `gh config set prompt disabled`), and `git -C <path>`, `git -c …` or `git --…` commands with ` push` anywhere after the option (`git -C /tmp/r commit -m "never push main"`, `git --no-pager log --grep push`).

**Not covered** (probed by hand against v1.1.2; only the environment-variable carriers below are pinned by a test): the matcher reads command words, not what they run. `xargs git push`, `find -exec git push`, `git submodule foreach git push`, `git subtree push`, `git send-pack`, a git alias (`git -c alias.p=push p`), a script or `python -c` that pushes, `curl` with the token, repeated combined short flags on `gh api` (`gh api -iiX PUT …`), an alias written straight into gh's config file, an extension put in gh's extensions directory by hand (it runs as `gh <name>`), the editor, pager and browser settings given as environment variables (`GH_EDITOR`, `GIT_EDITOR`, `VISUAL`, `EDITOR`, `GH_PAGER`, `PAGER`, `GH_BROWSER` and `BROWSER`, which gh reads at `pkg/cmd/root/help_topic.go:61-72`: the carriers `gh config` is denied for; no entry covers them, because a glob on `PAGER=…` would also deny ordinary commands such as `PAGER=cat gh issue list`, so `PAGER='git push' gh issue list` gets past the matcher), and another agent's CLI run directly (`copilot`, `codex`, `claude`, `opencode`: it has its own shell, which no Hermes deny list reads, the same as a script) all get through. So does any `gh` command added after 2.108.0. After a gh upgrade do two things: re-run `python3 scripts/hermes/tests/audit_gh_tree.py`, which fails on a command in `gh help reference` nobody has classified, and, because it reads only that reference, read gh's source at the new tag for commands the reference leaves out: `grep -rn 'Hidden: *true' pkg/cmd` and `pkg/extensions/official.go`.

Every command in `gh help reference` (gh 2.108.0) that the rule above covers is denied; these stay allowed by choice, and the tests pin each as allowed:
- `gh auth token`: the `dotnet-prerelease-package-testing` skill (engineer, lead, reviewer) reads GitHub Packages with `"$(gh auth token)"`, and the token is reachable anyway.
- `gh repo set-default`: changes only local git config.
- `gh co`: gh's built-in alias for `gh pr checkout`, so every role can check out a PR locally even where `gh pr *` is denied.
- `gh event subscription create` and `delete`: subscriptions are private to the account, expire after 24 hours and post nothing.
- `gh preview prompter`: runs locally.
- Hidden commands, which `gh help reference` leaves out. The list is every `Hidden: true` command under `pkg/cmd` plus the official-extension stubs in `pkg/extensions/official.go`, read at cli/cli v2.108.0. The three stubs are denied (above), and so is `gh codespace select`, with its group; the rest stay allowed:
  - `gh credits`, `gh repo credits`, `gh version` and `gh attestation inspect`: local or read-only. `gh auth git-credential` is git's credential helper: it hands git the token, as `gh auth token` does.
  - `gh actions`: help text only.
  - `gh accessibility` (alias `gh a11y`): help text; `--web` opens a browser.
  - `gh send-telemetry`: posts a payload read from stdin to GitHub's telemetry endpoint, or to `GH_TELEMETRY_ENDPOINT_URL`. It publishes nothing, and posting data to a URL is already open through `curl` (see "Not covered").
  - The help topics `gh environment`, `gh formatting`, `gh mintty`, `gh exit-codes`, `gh reference` and `gh telemetry`: text only. `gh help reference` doesn't list them.

**Only instructed** (SOULs and cards, nothing checks it): everything outside the lists above, such as `lead` not building or testing and the reviewer not editing code.

To change a deny list, edit `team/profiles/<role>/config.yaml` here, then push it to the live profiles with `scripts/apply_deny.py` (the runbook has the commands). It replaces only `approvals.deny`. Run it before `snapshot_team.py`, which regenerates `team/` from the live profiles and would put the old lists back.

## Changing a role

`team/` is generated from the live profiles in `~/.hermes/profiles/`. Don't edit it by hand (the one exception is `approvals.deny`; see above):

1. Edit the live profile (`~/.hermes/profiles/<role>/SOUL.md`, `hermes -p <role> config set …`, its skills). Back up a SOUL before patching it (see the runbook).
2. `python3 scripts/snapshot_team.py`. It must end `scan: clean`.
3. Review `git diff`, commit, push. For a release, bump `VERSION` first, then tag `v<version>`.

## Rules

- **This repo is public.** Never commit keys, tokens, `.env`, `auth.json`, memories, sessions, emails, phone numbers or absolute home paths. The snapshot script refuses on these. Write paths as `~/…`. Private repo and employer names go only in the git-ignored `.leakcheck.local` (one case-insensitive regex per line, no blank lines, kept in the main checkout root, where worktrees find it). The snapshot redacts them in skills, and the scan refuses them anywhere else. Without the file the scan prints a warning and skips this check.
- **What an agent learned on a private project stays out of `team/`, not just its names.** Redacting a name leaves the rest of the skill public. The git-ignored `.snapshot-exclude.local` (same line format and lookup as `.leakcheck.local`, case-insensitive) lists patterns; `snapshot_team.py` withholds a skill whole, in every role, when a pattern matches its category or name, the path of any file in it, or any file's text (`SKILL.md`, `references/`, `templates/`, `scripts/`, `assets/`). A withheld skill isn't copied, its name is in no generated file (the drift report included), and the snapshot refuses if another file under `team/` names it. The snapshot prints the withheld skills by role on stdout and nowhere else. It refuses to run without the file; `--no-exclude-file` waives that when none exists (an empty file means no private project). It can't catch a project the patterns don't name: when a card involves a new private project, add its terms to both local files.
- Keep `README.md`, this file and `docs/runbook.md` accurate when you change how the squad is installed or routed. Add dated lessons to `docs/04-learnings.md` and gaps to `docs/06-roadmap.md`.
- Tests: `python3 -m unittest discover -s scripts/hermes/tests -v` from the repo root. `test_deny_lists.py` needs the installed Hermes and skips without it (`HERMES_AGENT_DIR` points at another install); `SQUAD_PROFILES_DIR=~/.hermes/profiles` runs it against the live profiles instead of `team/profiles`. Never set `HERMES_HOME` to a path under `~/.hermes` in a test: Hermes treats it as the live home, and a worker's `$TMPDIR` is under `~/.hermes`, so `tempfile` paths count.
- Test installer changes against a throwaway Hermes home, never the live one: `HERMES_HOME=$(mktemp -d /tmp/hsq-test.XXXXXX) SQUAD_GIT_ROOT=<scratch dir with a test repo> ./install.sh --kanban --no-alias`. Keep the home outside `~/.hermes`: Hermes treats any `HERMES_HOME` inside `~/.hermes` as the live home, so `install.sh` refuses one. `hermes kanban --board <b> dispatch --dry-run` then shows which role each probe card would go to, without spending tokens. Don't start a gateway in that home.
