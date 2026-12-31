# 04 Learnings

Each entry: what happened → why → what changed. Newest last. "Squad fix" = a change to SOUL/config/skills; "brief fix" = a change to how cards are written.

## Setup (11 Oct)

1. **Hermes already does "agent teams"; Bots are something else.** Kanban (durable board, dispatcher, review lane) runs the work; Bot Mode is chat with the same profiles. Both are built on profiles. → Built on Kanban.
2. **The Triage decomposer is a separate model call, not the lead.** It routes by profile *description*, ignoring the lead's SOUL. → Assign cards to the team's lead directly, so its own judgment frames the work; descriptions say what each role *refuses*.
3. **`hermes project create --board` doesn't link a board to its repo.** Cards defaulted to `scratch`, which is deleted at completion, so code would have been lost. → `kanban-repo-boards.sh` links boards the way the dashboard does; checked that new cards get `<repo>/.worktrees/<id>`.
4. **Projects are per-profile.** A lead creating `project=<repo>` cards resolves against its own projects database and silently falls back to scratch. → The script copies the project records to the team profiles.
5. **`default_assignee` does three jobs**: the desktop's default assignee, routing unassigned ready cards, and catching decomposer misroutes. → Set to `lead`, never an implementer. Archive probe cards before starting the gateway.

## First runs (11 Oct)

6. **"I can't see the output"**: the work is on a branch in a hidden worktree; `main` looks unchanged until merge.
7. **Hermes only removes a worktree whose commits are pushed**, and engineers never push, so worktrees lingered and held their branch (the IDE couldn't check it out). → A no-model cron releases finished cards' worktrees and keeps the branches.
8. **New worktrees branch from whatever the main checkout has checked out.** → Be on `main` when creating cards.
9. **CLAUDE.md/AGENTS.md are write-protected for headless workers**, and nobody can approve, so the card blocks. → Off for engineer (and later ops) only; reviewer scrutinises those diffs; standing rule to keep them current.
10. **A comment alone doesn't resume a blocked card**: comment then unblock. Capability blocks (protected files, missing credentials) don't clear with more input.
11. **Stale ignored build output broke the build after a layout change** (duplicate assembly attributes). → `git clean -fdX` before building a merged layout change.

## Two teams (11 Oct)

12. **Kanban routing config is global; boards isolate work, not teams.** A set `orchestrator_profile` *overrides* the root card's owner, so the dev lead would own research Triage cards. → Cleared; each team's lead owns its cards by assignment.
13. **Cards agents create default to scratch even when the board has a default folder** (only `dir`/`worktree` cards inherit it). → pm SOUL passes `workspace_kind="dir"` on every card.
14. **Parallel researchers share one citation ledger by default** and would overwrite each other's. → A ledger per card.
14b. **Triage works better as a human holding pen than as an auto-decompose queue.** The generic decomposer bypasses the lead's framing. → `kanban.auto_decompose: false`; rough ideas wait in Triage until promoted; executable work goes straight to the lead.

## Observability (11 Oct)

15. **Langfuse keys in `.env` do nothing on their own**: tracing needs the plugin enabled per profile plus the SDK. Clones copy keys only at creation. → `sync_langfuse_env.py`; `HERMES_LANGFUSE_ENV=hermes-<profile>` keeps Hermes traces apart from app traces in the shared project.
16. **Langfuse now prices Claude 5.5 natively** (15 Oct), and the v2 metrics API returns cost per role in one request; paging raw observations hits the rate limit. Use Langfuse's `totalCost`, not hand estimates from token counts: mine assumed a fixed cache read/write split and came out at ~$180 against Langfuse's $228.

## Cost and control (11–15 Oct)

17. **Research cost came from context size, not the model.** The researchers spent ~$72 over 1,730 calls averaging ~230K tokens each, mostly re-reading context. Compression never fired (50% of a 1M window). Every role had inherited `xhigh` thinking from the clone, and researchers attached a verbatim quote to every source. → Researcher on `medium`, compressing at 120K via Haiku; analyst compresses at 150K; quote checking left to the analyst. *Not yet measured.*
18. **Blocking a running card doesn't stop its worker**: the process keeps spending. → Stop it with `reclaim`, then park with `schedule`; a requeued worker starts fresh from the card, comments and files on disk.
19. **Hermes's "not a recognized config key" warning for `agent.reasoning_effort` is wrong.** Every surface reads it, including kanban workers (checked in the source).
20. **I wrongly ruled out Haiku** without checking the current release. Haiku 5.5 (Oct 2026) costs about 1/20 of Sonnet 5.5. → Check current releases and prices before ruling a tier out; A/B test it for researchers.

## Roles and guardrails (15 Oct)

21. **Split a profile for different tools, credentials, model or risk; use a skill when only the knowledge differs.** → `ops` became a profile; frontend/backend became skills, not profiles (FE+BE features would add handoffs that lose context).
22. **Every agent shares the real `$HOME`, so your `az` login was reachable by every role**, the researcher included. → `approvals.deny` per role: ops and reviewer read and validate only; the other roles have no cloud CLIs. These rules are matched per shell segment and apply even with approvals off; a raw `subprocess` gets around them.
23. **Pinned skills must exist on every profile the card visits**: review runs on the same card, so the reviewer needs them too.

## Review of the squad (15 Oct)

24. **The card loop works; the improvement loop is manual.** 53/65 cards done, no crashes; 19/19 approvals cite checks the reviewer ran; one real defect caught; 2 genuine escalations.
25. **One review skip**: an engineer used `kanban_complete` because a parent card was waiting on it. The lesson lived only in the lead's memory. → Rule added to engineer and ops SOULs.
26. **Cloning copied stale memory into three roles**, injecting wrong facts into every run. → Cleared (backups kept). Clones copy memory: audit it after creating a profile.
27. **My review missed the biggest gap, which the research team had already found**: `AGENTS.md` pointer files mean workers never get repo standards. Lesson: read the existing research before reviewing.
28. **Agent-made skills drift between per-profile copies** (`dotnet-prerelease-package-testing`: dev profiles hold the older version). The snapshot script now reports drift.

## Loops, digest and briefings (16 Oct)

29. **Kanban links run both ways, so "created without me" needs a graph walk.** A lead's own card is the *child* of the implementation card it waits on, so "has a human parent" misses most decomposition. → The digest counts a card as decomposition only when it reaches a human-created card through lead/pm-created cards; engineer follow-ups, and anything hung off them, count as created without you. Last 24 h: 6 of those vs 10 decomposition cards.
30. **Measure before writing a goal card.** A mutation-score goal for katas looked ideal, but Stryker.NET 5.0 doesn't support Microsoft Testing Platform (stryker-net#3094) and, with code and tests in one assembly, it mutates `Katas.Testing` instead. → Coverage of production files was used instead (baseline: ABCGame 81% lines, FizzBuzz `Program.cs` 31%, MagicSquare 74% branches; the rest 100%).
31. **Cron `deliver: origin` from the desktop app resolves to `local`**: there is no live delivery channel without a messaging platform. → WhatsApp for the digest and briefings.

## Portability and publishing (17 Oct)

32. **Absolute home paths tie a role to one machine.** The pm, researcher and analyst SOULs hard-coded `/Users/<me>/git/research` in four places, which doesn't exist on a Linux server. → Changed to `~/git/research`. Kanban expands `~` for `dir` workspaces (`resolve_workspace` returns the absolute path; checked in the source). The snapshot now rewrites the home directory and refuses to finish on any absolute home path left in the repo.
33. **A profile distribution installs only from a repo whose root holds `distribution.yaml`.** Hermes v0.22.2 has no subdirectory sources, so `hermes profile install github.com/...` can't reach one role in a seven-role repo. → Install each role from its folder in a local clone. `hermes profile update` re-reads the recorded folder, so updating is `git pull && ./install.sh`.
34. **A freshly installed distribution has no bundled skills until the role first starts.** Right after install the reviewer had no `sdlc-review` and the researchers had no `grounded-citations`, both of which their SOULs name. → `install.sh` seeds them with the same sync `hermes profile create` runs (`HERMES_HOME=<profile> hermes --run-module tools.skills_sync`).
35. **`kanban-repo-boards.sh` had silently broken.** It ran Hermes's managed Python without `hermes_bootstrap`, so `hermes_cli` stopped importing once a dependency moved (`No module named 'ruamel'`). → It now asks `hermes --print-runtime-command` for the interpreter and imports `hermes_bootstrap` first. Testing the install in a throwaway `HERMES_HOME` caught this, along with two installer bugs: a pipefail + `grep -q` check that created duplicate crons, and the board script assuming every dev role was installed.
36. **Check git history, not just HEAD, before making a repo public.** All 56 blobs ever committed were scanned for keys, emails, phone numbers, GUIDs, IPs and absolute paths. They were clean apart from home paths, so no history rewrite was needed.
37. **Routing is decided by the assignee and the board alone, so install can be verified without spending tokens.** In a throwaway Hermes home, `hermes kanban --board <b> dispatch --dry-run` sent an unassigned repo card to `lead` (via `default_assignee`), an `engineer` card to `engineer` with a worktree and branch in that repo, a research card to `pm` with workspace `~/git/research`, and a cross-repo card to `lead`. → `./install.sh --check` checks the static half: roles, kanban toolset, pinned skills, dispatcher settings, a board per repo, cron, sign-in and gateway. Against the live squad it found `hermes-squad` itself had no board. `gateway.multiplex_profiles` was missing from the published settings and is now included.
38. **An agent given only the repo URL got the roles installed but not the boards. The test also showed a sandbox in the wrong place points at the live home.** A fresh subagent followed `AGENTS.md`. Two things stopped or misled it: a `HERMES_HOME` inside `~/.hermes`, which Hermes resolves to `~/.hermes` itself (`get_default_hermes_root`), so the installer and Hermes disagreed about the home; and Hermes refuses kanban writes from `delegate_task` children. Only the existence of the hand-built profiles kept the live home safe. → `install.sh`, `check_squad.sh` and `kanban-repo-boards.sh` resolve the root the way Hermes does, refuse a `HERMES_HOME` inside `~/.hermes`, and point every `hermes` call at the root. The gateway check reads the `hermes_home` in `gateway.pid` instead of `hermes gateway status`, which reported the machine's live service. `AGENTS.md` says to install from a top-level session.
39. **A subagent's `export`s leaked into the parent's terminal session.** After the delegated test, my own shell had the child's `HOME`, `HERMES_HOME` and `SQUAD_GIT_ROOT`, so `~` pointed at the sandbox. → Before trusting the shell after a delegated task that exports variables, check `env`. Better, tell the child to set variables per command instead of exporting them.


## Simplicity (18 Oct)

40. **Only the engineer was told to keep things simple, and nothing enforced it.** The lead, which locks in the design through Decisions, had no simplicity rule. The reviewer could request changes only for defects, so an over-built solution that worked got approved. → Lead: the simplest design that meets the acceptance criteria, and any new project, dependency, abstraction or moving part needs a one-line justification in Decisions. Reviewer: unneeded complexity counts as a defect, but only when the reviewer can name the simpler change that meets the same criteria; otherwise it's a non-blocking note. Engineer and ops: the smallest change that meets the card, and anything new gets justified in the handoff.

## Database conventions (18 Oct)

41. **Database knowledge belongs in a skill, not a new role.** A React Native + Supabase app repo ran ten migrations (037–046) through lead → engineer → reviewer without a data specialist. The gaps were knowledge, not ownership: an INSERT policy without `WITH CHECK` let a user spend another user's credit, and Supabase's default privileges exposed a server-only view. A separate role would have added a handoff between schema and code cards. → A Database section in `backend-conventions` (append-only migrations, additive deploy order, RLS + `WITH CHECK`, trigger-guarded immutable columns, revokes on server-only objects and `SECURITY DEFINER` functions, negative pgTAP tests, migrations only applied by the human). Its description no longer says ".NET" only: the lead had pinned nothing on most Supabase cards. The reviewer loads it for any schema or migration diff. Revisit a data role only if a role needs different permissions, such as read-only prod database access.

## Ready check and integration (18 Oct)

42. **"Enough spec" was implicit, and the lead signed off whole features from handoffs it couldn't check.** The lead blocked only when it noticed ambiguity, and it has no terminal, so its final "criteria met" read claims. The reviewer can't fill that gap: it never edits code, so it can't merge branches. The lead had already found the fix itself and used it ad hoc (on three cards in one app repo): a merge card for the engineer in the lead's own worktree. → Lead step 2 is a ready check: problem, acceptance criteria, out of scope, constraints, no open product decision. If the owner is needed, block once with every question and a recommended answer for each. Step 7 makes the merge card the rule for any feature with two or more branches in one repo, carrying the original card's acceptance criteria, so the reviewer verifies the whole feature on the merged branch. The human merges one branch. Delivery stays manual on purpose until the team is settled.

## Bug hunts are planned by the lead, run by engineers, verified by the reviewer (20 Oct)

43. **A read-only lead can't run a bug hunt, and no one checked the hunt's output before it became fix cards.** On model-harness an unassigned "bug hunt" card went to the lead (the default assignee), which has no terminal, web or delegation. It hunted alone in one pass: 81 file reads, 76 of 141 source files, 1 of 15 docs, ~15 min, ~$5. It filed 16 cards straight from reading the code. An independent audit (parallel verifiers, a probe test per finding, live API checks) found:
    - 15 of 16 cards were real.
    - One card was a false claim from memory: an Anthropic 400 that no longer happens.
    - A documented security bug had been called "a product decision" because two tests pinned it, although EXTENDING.md says the opposite.
    - About 13 more bugs, including a default model id that 404s on every call.
    - **7 of the 16 cards specified a fix narrower than the bug.** One fix broke 19 tests through a test fake; others missed sibling call sites.

    The review lane couldn't have caught the narrow fixes: it checks an implementation against its card, and the hunt card itself was completed by the lead, never reviewed. The reviewer was not the weak link. Its 5 change requests in the batch were all real, including a PII leak in a fix decision the audit had approved. → New `bug-hunt` skill (lead, engineer, reviewer):
    - The lead splits the hunt into areas, with one engineer fact-finding card each.
    - The engineer proves every finding with a probe that passes on unmodified code, cites a doc before calling anything intended, and works out each fix's scope by applying it in a scratch copy and running the full suite.
    - Findings go through review: the reviewer re-runs the probes, checks fix scope on P1/P2 findings, and spot-checks uncovered files.
    - The lead then writes fix cards whose Decisions cover the full fix scope.
    - New rules in the lead SOUL: unverified claims never go into a card's Evidence, and "intended" or "product decision" needs a doc, ADR or CHANGELOG citation.

    How we'll know it worked: replay the new process on model-harness @ a8d0267 (ground truth: ~/.hermes/evals/model-harness-bughunt-a8d0267) and measure how many of the known bugs it finds.

## The squad publishes its own PRs (1 Nov)

44. **Earned trust moved publishing from the human to the lead, with the rule in code, not globs.** Branches stayed local, so every feature ended with the human fast-forwarding, pushing and cleaning worktrees. Private repos on GitHub Free have no branch protection, and every role uses the human's `gh` login (repo and workflow scopes), so nothing server-side stops a push to `main` or a `gh pr merge`. Deny globs alone are weak: `git push origin HEAD:main` and `git -C <repo> push` slip past `git push * main`-style patterns. → Only `lead` publishes, through `squad_publish.py`: it refuses the default branch, `main`/`master`, `HEAD` resolving to them, `+`/`:` refspecs, dirty worktrees and non-fast-forward pushes, pushes `refs/heads/<b>:refs/heads/<b>`, opens one PR (or returns the open one) and never merges. Raw `git push`, `git -C * push*`, `gh pr merge` and `gh api` writes are denied for `lead`, and engineer, ops and reviewer deny `git push` and `gh pr`. Hermes matches deny globs against the command the agent types, not inside scripts it runs, so the script is the one door; `lead` got the `terminal` toolset for it, with "never build or test" kept as a SOUL rule. Hermes' `completion_contract` PR gate was not used: it needs required checks, which those repos can't have.
45. **A profile's terminal has `HERMES_HOME=<root>/profiles/<role>`**, which holds no kanban boards. Helper scripts that read the boards must resolve the Hermes root (the grandparent of a profile home), or they silently see zero cards. The lead found this while planning the `squad_publish` card and filed the fix on its own.
46. **The snapshot scanner read gitignored `node_modules`** (from the defuddle plugin's `npm ci`) and refused on third-party emails. → It skips `node_modules` like `__pycache__`.

## Test-first is a rule, not an optional skill (22 Nov)

47. **TDD depended on the engineer picking a skill off the index.** The engineer SOUL said "add or update tests for new behaviour", which tests written after the code satisfy. Hermes' bundled `test-driven-development` skill was installed in the engineer profile, but no SOUL or card mentioned it, so it ran only when the engineer chose it (3 loads since 13 Oct). The reviewer re-ran the tests but never checked that they had ever failed. Bundled skills also don't appear in `team/`, because the snapshot copies only agent-made skills, so reading the repo gave no sign of it either way. → Engineer step 2a: for new behaviour or a bug fix, load `test-driven-development`, write the test first, watch it fail, and list the red and green runs in `tests_run`; state the reason when no test can fail first (docs, config, dependency bumps, covered refactors) rather than blocking. The reviewer treats a missing red run as a missing-test finding and checks doubtful ones in a scratch copy with the base version of the non-test files. The lead's Verify line names what the new test must show. A practice the squad must always follow belongs in a SOUL; a skill alone is a suggestion.

    How we'll know it worked: the next engineer handoffs on feature and fix cards carry a red run in `tests_run`, and reviewer verdicts mention checking it. Not A/B tested before rollout.

## A card title can stop its card from ever starting (22 Nov)

48. **A version number in a card title broke the card's branch name.** Hermes names a worktree card's branch `<repo>/<id>-<title slug>`. The slug keeps `.` and is cut at 40 characters, and only `-` is trimmed from its end. So a title like `Bump <Org>.<Package> 0.4.0 -> 0.5.0 (<repo>)` was cut right after `0.`, giving `…-0.4.0---0.`, which git rejects. `git worktree add` failed twice and the dispatcher parked the card as blocked before any worker ran. It hit three cards in an afternoon: two the default agent filed, and one the lead made for an engineer. This is upstream bug NousResearch/hermes-agent#136683, which has open fix PRs (#130500 and others). The `kanban_create` tool takes no branch and doesn't return the branch name, and `kanban_show` doesn't show it. → Lead SOUL ("Before you dispatch"): keep version numbers out of titles and put them in the body. After `kanban_create`, read the `branch:` line from `hermes kanban show`, and replace any card whose branch ends in `.`. The default agent's card-filing notes (`sdlc-review`) say the same, and give the fix: `--workspace worktree --branch <repo>/<short-slug>` on the CLI. Once upstream ships the fix, delete the SOUL rule.

    How we'll know it worked: no `spawn_failed … is not a valid branch name` events on lead-created cards. Check with `sqlite3 ~/.hermes/kanban/boards/*/kanban.db "select task_id from task_events where kind='spawn_failed' and payload like '%valid branch name%'"`. Not A/B tested before rollout.

## The publish script trusted gh to pick the repo (31 Dec)

49. **`squad_publish.py` pushed to `origin` explicitly but ran every `gh` call with no repo, so `gh` chose it.** With no `gh repo set-default`, `gh` picks the base repo from the remotes, and its order puts `upstream` ahead of `origin` (a comment in the gh source says the order is always `upstream`, `github`, `origin`). On a fresh project clone, `gh repo view` resolved to the public upstream repo when `upstream` was the only remote. With both remotes, the open-PR lookup (`pr list --head <b>`) could have returned an unrelated upstream PR that shares the branch name, and `pr create` could have aimed at the wrong repo. → The script reads `OWNER/NAME` from `git remote get-url origin` (github.com URLs in the https, scp-style ssh and `ssh://` forms, with or without `.git`), refuses with `refused: origin is not a GitHub repo: <url>` before any fetch or push when it can't (credentials in the URL are masked in the message), and passes it to every `gh` call: `--repo OWNER/NAME` for `pr list` and `pr create`, and as the argument of `gh repo view`, which has no `--repo` flag. It sets no default repo and writes no git config. The tests' fake `gh` rejects `--repo` on `repo view`, as the real one does, and their `origin` is a github.com URL served from a local bare repo through a stub `GIT_SSH`.

## Deny lists are the only guard, so they get tests (31 Dec)

50. **The deny lists had holes that SOULs and cards papered over.** The reviewer read the live profiles: `analyst`, `pm` and `researcher` denied no push, no `gh pr` and no `gh api` write; no role denied `gh repo create`, `fork`, `edit` or `delete`, so a slip could have made a public copy; and `lead`'s `gh api * -X *` needs a token before the flag, so `gh api -X PUT …/merge` got through, as did `gh api graphql -f query='mutation { mergePullRequest … }'`, a POST with no `-X`. Nobody had run the globs through Hermes's matcher. Reading it (`approval/floors.py:61`, `approval/detection/deny_projection.py:55-80`, v1.1.2): each entry is a lowercase `fnmatch` glob run over the whole command and over the tail from every command word, so `cd x && git push` is caught, and a glob can't tell a flag from an argument. → Every role now denies pushes (also `git -C`/`-c`/`--…` before `push`), the `gh repo` writes (`new` is gh's alias for `create`, so it is denied too) and every `gh api` write form (a method flag in any position, `-f`/`-F`/`--field`/`--raw-field`/`--input`, `graphql`). Everyone but `lead` denies `gh pr *`; `lead` keeps the read-only `gh pr` commands and is denied `gh pr new` as well as `create`. The first round missed that cobra reads a subcommand's flags before the subcommand name, so `gh -R x pr merge 1` and `gh -X PUT api …/merge` matched none of the globs (and `gh -R x workflow run` got round the older `gh workflow run*` too): every role now denies `gh -*` and `gh repo -*`, at the price of `gh --version`. The reviewer found it by running read-only probes against the real `gh` (`gh -q .full_name api repos/…`), not by reading the globs. `test_deny_lists.py` runs Hermes's own matcher over each list with the commands that must be denied, the reads that must stay allowed and the false denies we accept (`gh api -X GET`, any `graphql`, `git -C x commit -m "never push main"`). `check_squad.sh` fails when a repo copy lacks a required entry. Still open, because a glob reads command words and not what they run: `xargs git push`, `find -exec`, git aliases, scripts, `curl` with the token, and other `gh` writes (`gh issue`, `gh release`, `gh gist`, `gh alias`). The deny lists guard against slips; the token is reachable.

    The live profiles' `config.yaml` has drifted from the repo's (another `_config_version`, extra plugins, a `voice` block), so `install.sh --force-config` would roll all of that back to sync one list. → `scripts/apply_deny.py` replaces only `approvals.deny`, as text, and keeps a backup.

    How we'll know it worked: `SQUAD_PROFILES_DIR=~/.hermes/profiles python3 -m unittest scripts/hermes/tests/test_deny_lists.py` passes after each deny-list change, and `./install.sh --check` shows no deny-list WARN. Not A/B tested; the tests prove what the globs block, not what an agent would try.
