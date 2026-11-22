---
name: dotnet-prerelease-package-testing
description: "Use when testing or bumping a NuGet package in consumer apps."
version: 1.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [dotnet, nuget, prerelease, preview-package, downstream, dependency-bump, evals]
    related_skills: [github-pr-workflow, codebase-architecture-review]
---

# Testing and Bumping a Package in Downstream Consumers

The user changed a library they publish (PR preview, main-push alpha, or a release) and wants
to know whether an app that consumes it "still works", or wants the app's pin bumped. The
deliverable is a baseline-vs-new comparison backed by real build, test and eval output, then
(when asked) a pushed pin.

## When to Use

- "Test this preview in my <app>" / "see if everything still works" after a library change
- Bumping a consumer's pin to a PR preview, a main-push alpha, or a new stable release
- Checking a released library change against the apps that depend on it
- "Update <app A> and <app B> to vX" — several consumers, often on different old pins

Publishing the package (CI triggers, PR body, merging) is `github-pr-workflow`; this skill
starts once a version exists, or is about to.

## Step 1 — Know which feed holds the version

Read the library's CI workflow (`on:` triggers, `paths:` filters, each job's `if:`) before
promising anything. Typical split:

| Trigger | Feed | Version shape |
|---|---|---|
| PR push | GitHub Packages (`nuget.pkg.github.com/<owner>`) | `X.Y.Z-pr.<PR>.<run>.<height>` |
| push to main | nuget.org | `X.Y.Z-alpha.0.<height>` |
| `v*` tag | nuget.org | `X.Y.Z` |

"Wait for it to be on NuGet" usually means nuget.org. A PR preview never reaches nuget.org
until the PR merges — say so plainly and name the feed it *is* on. Confirm a version exists
rather than predicting it:

```bash
gh api "/users/<owner>/packages/nuget/<PackageId>/versions?per_page=5" --jq '.[].name'      # GitHub Packages
curl -s https://api.nuget.org/v3-flatcontainer/<packageid-lowercase>/index.json            # nuget.org
```

## Step 2 — Find and read the consumer

```bash
grep -rl --include=*.csproj --include=Directory.Packages.props "<PackageId>" ~/git | grep -v "/<library-repo>/"
```

- A repo that embeds the consumer as a **git submodule** has its own checkout; updating the
  consumer repo does not change it. Name it in the report as untouched.
- Read the consumer's `CLAUDE.md`/`README` for the build, test and eval commands, and for
  whether a run has **side effects** (real mailbox, real API writes). Fixture-driven runs are
  safe to execute; anything that acts on live systems needs the user's go-ahead first.
- Grep the consumer for every API the library change touched (enums it switches over,
  status checks, failure-reason handling) to predict compile breaks and behaviour changes
  before building.
- **When the bump skips releases, read every skipped release's changelog**, not only the
  newest, and map each behavioural entry to a consumer grep — the result becomes the commit
  body's "what reaches this app":
  ```bash
  awk '/^## \[<new>\]/{p=1} /^## \[<current>\]/{p=0} p' CHANGELOG.md | grep -E '^## |^### |^- \*\*'
  ```
- **Report adjacent consumer defects the change makes relevant, but do not fix them in the
  bump** — e.g. consumer code that calls the model directly and treats a null, unparseable or
  refused response as success. Offer the fix as a separate change.
- Never open `appsettings.local.json`, `.env` or user-secrets; only check they exist.

## Step 3 — Baseline on the current pin

Build and test **before** bumping, and note the most recent eval result already on disk
(`ls -t <evals>/bin/Debug/<tfm>/results | head`). Without a baseline "still works" is an
assertion.

- **If the newest on-disk eval predates the current pin, run a fresh baseline eval first**,
  so the comparison isolates this bump. Start it in the background while the feed indexes.
- **Do not restore or build a consumer while its eval runs** from `--no-build` binaries —
  assemblies load lazily from `bin/`, so a mid-run rebuild mixes versions. Work on another
  consumer meanwhile.
- With several consumers, finish first the one whose new source was already evaluated
  (build + tests only) and spend the waiting time on the other's baseline.
- Name the eval model's cost class (cheap Haiku vs Sonnet) before running and in the report.

## Step 4a — Consume a GitHub Packages preview (no credentials written anywhere)

Do not add an authenticated source with `--store-password-in-clear-text`; download the
packages instead, passing the token on stdin so it never lands in a file or `ps` output:

```bash
V=<version>; FEED=<abs scratch dir>/preview-feed; mkdir -p "$FEED"
for id in <every package id in the family>; do l=$(echo $id | tr A-Z a-z)
  printf 'header = "Authorization: Bearer %s"\n' "$(gh auth token)" | \
    curl -sSfL -K - -o "$FEED/$id.$V.nupkg" "https://nuget.pkg.github.com/<owner>/download/$l/$V/$l.$V.nupkg"
done
```

- Needs `read:packages` on the gh token (`gh auth status` lists scopes).
- Download **every** package in the family, not only the direct references — they depend
  on each other at the same version.
- Prove the package contains the change before testing it: .NET string literals are UTF-16,
  so search the DLL with Python (`s.encode('utf-16-le') in zipfile.ZipFile(p).read(dll)`),
  not `strings`.
- Restore once with the folder as an extra source, then run a **plain** `dotnet build` to
  prove day-to-day commands work from the global package cache with the repo's
  `nuget.config` untouched:
  ```bash
  dotnet restore <sln> --source "$FEED" --source https://api.nuget.org/v3/index.json
  dotnet build <sln>        # no --source: must succeed from ~/.nuget/packages
  ```
- **Do not commit a PR-preview pin.** It restores on no machine without the private feed.
  Leave it uncommitted and say so.

## Step 4b — Consume a nuget.org alpha or release

- New pushes take minutes to appear (validation + indexing). Poll the flat container for
  every package id until all list the version, bounded, rather than guessing:
  `for i in $(seq 1 28); do …grep -q '"<V>"'…; sleep 20; done`.
  The nuget.org web page lists a version before restore can see it, so the user saying "it's
  on NuGet now" still means poll.
- **Restore with `--no-http-cache`** when these package ids were restored in the last ~30
  minutes (e.g. the alpha just before the release): NuGet caches each id's version list, and
  the stale list fails with NU1102 "nearest version: <previous>".
- Check the version was **not** already in `~/.nuget/packages/<id>/<V>` beforehand, restore
  with only the repo's `nuget.config`, and confirm the source in
  `~/.nuget/packages/<id>/<V>/.nupkg.metadata` (a dotfile — a `*.nupkg.metadata` glob misses
  it). That proves the pin restores anywhere.

## Step 4c — Probe an unpublished library branch from a local feed (nothing committed, nothing pushed)

For "will the consumers still build on the library's next major" before any CI package exists:

- Scratch-clone the library branch, each consumer (`git clone <repo> <s>/x && git -C <s>/x checkout <sha>`), never
  touch `~/git/<repo>`. Record `git status --porcelain` + `rev-parse HEAD` of each real repo before and after.
- `dotnet pack <lib>.slnx -c Release -o <s>/feed -p:MinVerVersionOverride=5.0.0-probe.<n>`. MinVer 8 honours the
  override (read the version back from each `.nuspec`: `<version>` and the inter-package dependency ranges).
  Fresh `<n>` per repack (the global cache keys on id+version); never pack a plain `5.0.0`. Count `*.nupkg`
  (`.snupkg` doubles the file count). A clone of a local repo warns SourceLink/`origin` invalid on pack: ignore.
- In each consumer clone, bump every `<lib>*` reference with a regex on the exact old version and append
  `<add key="probe-feed" value="<s>/feed" />` to its `nuget.config` (keep nuget.org; add a mapping entry only if
  the repo uses mapping).
- Restore first with **only** the library pins moved and save the log: NU1605 names exactly which direct pins the
  new floors beat (here only `Microsoft.Extensions.DependencyInjection`, not `Configuration.Json` or `Options`).
  Raise only the flagged ones; the rest of a lower-pinned family restores fine, so say so rather than raising all.
- Order per consumer: `restore` -> `build --no-restore --no-incremental` -> `test --no-build`, an exit code after
  each. Prove the binaries are the probe's: sha256 of `bin/Debug/<tfm>/<Adapter>.dll` equals the one inside the
  `.nupkg`. Then run the card's literal `dotnet test` once so the day-to-day command is shown to work.
- Resolution evidence: keys of `libraries` in every project's `obj/project.assets.json` (library pins, the
  adapter SDK, the lowered pins) plus `logs` empty. The Web-SDK DemoUi gets DI from the shared framework, so it
  has no DI entry: not an omission.
- Cleanup: delete the scratch clones and feed, and `rm -rf ~/.nuget/packages/<lib id lowercase>*/5.0.0-probe.*`
  (list them first; `.nupkg.metadata` there names the scratch feed as source).
- A card may name a package by its project name (`...Infrastructure.Anthropic`): read the real PackageId from the
  `dotnet pack` output (`[redacted].ModelHarness.Anthropic`). To compile a CHANGELOG snippet, extract the fenced
  block from the release section with a script, `textwrap.dedent` it, and wrap each Before/After half in its own `{ }`
  scope in a top-level-statements probe (both halves declare the same variable), so the text that ships is what compiles.

## Step 4d — Probe a vendor SDK's new telemetry through the eval capture (offline)

When a bump moves a vendor SDK major (Anthropic 12 -> 13 added its own spans on
`com.anthropic.sdk.csharp`), the green build says nothing about what the evals record.
[redacted]' `OpenTelemetryTraceCapture` listens to every source and counts any
`gen_ai.operation.name == "chat"` span's usage tags, so a second chat span double-counts.

- Throwaway console in scratch, one copy per library version (`-p:HarnessVersion=`; guard the
  5.x-only `ConfigureClient` with `#if`), refs: the adapter, `.Infrastructure`, `.Resilience`,
  `[redacted].[redacted]`. Python `http.server` stub on 127.0.0.1 returning a canned
  Messages JSON (known `usage`; a second mode returns `tool_use` first); log client address,
  `anthropic-version` and auth header per request. Fake key; strip `ANTHROPIC_*` from the env,
  then set only `ANTHROPIC_BASE_URL` for a 4.x control (its `ConfigureClient` is dead).
- A bare `ClaudeModelClient` call is not enough: with no harness chat span the SDK span is the
  only one (168 tokens on 5.0.0, 0 on 4.1.0). Compose as the eval runner does
  (`AddStandardModelHarness` + `WithOtelTracer(true, name)` + `WithResilientModel(ClaudeModelClient)`)
  and run a plain and a tool-use scenario: 5.0.0 read 2x tokens (336 / 576), tool calls and
  cost were not doubled, 4.1.0 read 168 / 288.
- Add an all-sources `ActivityListener` filtered on `Activity.Current.TraceId` right after
  `Start()` to list every stopped activity, and repeat once without it to prove the listener
  is not what creates the SDK span (the capture's own `Sample` already records the trace).
- Report token totals that rise with no model change as this, not noise; thresholds that gate
  on tokens would be the real casualty (here none do: only the report's token line).

## Step 4d — Probe what an SDK major does behind an adapter (no model, loopback only)

When the bump moves a vendor SDK major (Anthropic 12 -> 13) the repo's tests cannot see request headers or
the SDK's own telemetry. Prove both with a scratch console outside the repo (`dotnet restore --source
~/.nuget/packages` keeps it offline; packages already restored are enough):

- An `HttpListener` on `127.0.0.1:<free port>` answers `POST /v1/messages` with a canned Messages JSON
  (`usage` 100/20). Record header NAMES, the `anthropic-version` value and `Authorization` starts-with
  `Bearer ` only. Point the adapter at it with `ConfigureClient = o => o with { BaseUrl = …, MaxRetries = 0 }`
  (5.x applies the hook; 4.x ignored it, so the before-control reads the SDK's `ANTHROPIC_BASE_URL` env var
  instead, set inside the probe). Run the same probe on both versions: before = `2023-06-01` + `X-Api-Key`,
  after = `2026-10-21` + Bearer, same body keys.
- Add an `ActivityListener` (`ShouldListenTo = _ => true`) next to `OpenTelemetryTraceCapture.Start()/Stop()` and
  print every stopped activity with its `gen_ai.*` tags. Anthropic 13 emits `anthropic.messages.create` on
  `com.anthropic.sdk.csharp` with `gen_ai.operation.name=chat` and usage tags; [redacted] 0.4.0's capture sums
  every `chat` span, so a bare call reads 120 and the real harness run reads exactly 2x (harness `chat` span +
  SDK span). The control is `OpenTelemetry = false` in the hook. A bare client call cannot show the doubling,
  because the harness `chat` span comes from its tracer: run a temporary test in the Evals project that passes
  the stub-pointed client to `ModelHarnessAgentRunner(config, model)` and compare `trace.Cost.TotalTokens` with
  stub requests x 120. Delete the test afterwards.

## Step 4e — Prove a capture/token fix in the consumer's own runner (no model, loopback only)

When the bump is the [redacted] release that fixes the doubled eval token count (0.4.0 -> 0.5.0), the
card wants the fix shown at its cause in the consumer, not just a green build:

- Two scratch clones (main at the baseline sha, the bump commit) under the scratch dir; no `appsettings.local.json`
  (`find <clone> -name appsettings.local.json` = 0). Copy one throwaway xUnit test into each clone's Evals project.
- The test loads the real case with `new FileSystemCaseRepository(AppContext.BaseDirectory).LoadCasesAsync(<subject>, ct)`,
  runs the consumer's real `ModelHarnessAgentRunner(config)` (config in memory: `Agent:Provider=Anthropic`, a fake
  `Anthropic:ApiKey`), and writes `trace.Cost.TotalTokens`, tool-call names and `trace.Metadata` to a file named by an env
  var (xunit stdout is hidden under `dotnet test`). `trace.ToolCalls` needs `.Count()`, not `.Count`. Add an all-sources
  `ActivityListener` to print the tree of activities whose `TraceId.ToHexString() == trace.RunId`; repeat once with it
  off (env switch) to show the listener does not change the total.
- Stub (Python `http.server` on 127.0.0.1:0) answers `POST /v1/messages` from a script: `tool_use` x2, then the final
  structured JSON as a `text` block. Log per request: path, `anthropic-version`, auth header name only, body keys, last
  message block types, usage returned. Run `dotnet test --no-build --filter FullyQualifiedName~<Probe>` with
  `ANTHROPIC_BASE_URL=http://127.0.0.1:<port>`, `HTTPS_PROXY` at a dead port, `NO_PROXY=127.0.0.1`, and every
  `ANTHROPIC*`/`LANGFUSE*` var stripped from the inherited env. Expect stub request count = model calls and
  `agent_status=Done`.
- Result on [redacted]: stub usage 100/20 + 110/22 + 123/45 = 420; [redacted] 0.4.0 read 840, 0.5.0 read 420,
  tool calls 2 on both, span tree identical (SDK `anthropic.messages.create` still nested under each harness `chat`
  span) — only the capture's counting changed. Hash `bin/.../[redacted].[redacted].Framework.dll` against the
  `.nupkg` (the DLL is named `.Framework`, not the package id).
- Cold-cache proof: when the new version is already in `~/.nuget/packages` before you start, restore a clone of the
  bump commit with `NUGET_PACKAGES=<empty scratch dir> dotnet restore --no-http-cache`, then build and filtered-test
  with the same variable set. `.nupkg.metadata` in that dir naming nuget.org (contentHash equal to the global copy)
  shows the pin restores anywhere.
- Delete the clones and the cold package dir afterwards; keep the stub, the test source and the outputs in scratch so
  the reviewer can read them. macOS `sed -i` needs `''` — edit with Python instead. Paths in a `for` loop over probe
  outputs must be absolute (the shell is not in the output dir).

## Step 5 — Bump, build, test, eval, compare

- Bump every package of the family to the **same** version. `replace_all` on the exact old
  version string is safe only after checking no unrelated package shares it.
- Confirm resolution per project from `obj/project.assets.json` (Python: keys of
  `libraries` starting with the package prefix), not from the csproj.
- Run build (warnings count), unit tests (pass count), then the model-in-the-loop evals —
  the consumer's real check. Prefer the configured cheap model; one run per case is enough
  for a regression check.
- When restore fails, `dotnet test --no-build` still "passes" on the old binaries — check the
  restore and build exit codes before trusting any test output.
- Compare runs with `scripts/compare_eval_runs.py <old-run-dir> <new-run-dir> --labels <old>
  <new> [--log <eval-stdout>]`: it diffs `report.md` with timing/token/cost removed and prints
  per case status, tool-call count, tokens, interventions and failure reason; `--log`
  summarises JSON trace events (statuses, stop reasons, sensor errors). A readiness flag
  present in both runs is pre-existing — say so instead of chasing it.
- **Explain a token delta before calling it noise.** When per-case tokens move both ways and
  the rises track tool-call count with unchanged statuses, it is the model's research depth,
  not the library — name the cases that moved.
- State when the changed code path was **not exercised** by the run (e.g. no cut-short
  responses), so a green result is not oversold.
- **Do not re-run paid evals when the code is identical.** After a merge compare trees
  (`[ "$(git rev-parse origin/main^{tree})" = "$(git rev-parse <tested-sha>^{tree})" ]`); for a
  release tag, `git diff --stat <tested-sha> v<X>` showing only `CHANGELOG.md` is the same
  proof. Build + tests then suffice — but only for a consumer that already ran that source; a
  consumer coming from an older pin needs baseline and new evals.

## Step 6 — Pin and push (when asked)

- **Match each repo's own bump-commit style — the user's repos differ.** Find prior bumps by
  file, not keyword (`git log --format='%h %s' -6 -- '*.csproj' Directory.Packages.props`),
  then read two with `git show -s --format=%B <sha>`. Shapes in use:
  - `Pin <lib> to the <V> preview` for a test pin, later `Upgrade to <lib> <V> (stable)`,
    which names the test-pin commit it replaces and says whether the release adds behaviour.
  - `chore(deps): bump <lib> <old> -> <new>`, whose body lists which of the releases' changes
    reach this consumer and which do not, and why.
  Every body ends with verification evidence (restore source, warnings, test count, eval
  verdict and token spread) and what was not exercised.
- **Sweep the consumer for the old version string** (`grep -rn "<old>" --include=*.md
  --include=*.csproj --include=*.cs .`) and update current-state mentions (a status line, a
  csproj comment). Reword comments to name no version so they cannot go stale; leave
  historical notes ("from 2.0.0 the enforcer…") alone.
- **Push consumer pin bumps directly to main — no PR.** The user wants PRs for library
  changes, not for downstream version bumps.
- **Check the consumer has CI before waiting on it** (`ls .github/workflows`); a `CLAUDE.md`
  "CI pipeline" line may sit under *Planned*. Without CI, say the push was not re-verified on
  a clean machine.
- Stage only the files the bump touched (version pins and swept mentions); leave eval
  results and unrelated changes out.
- Delete the local preview feed folder afterwards.

## Report shape

A table: Check | old version | new version (build, tests, evals, run outcomes, report diff);
for several consumers, one column per consumer (bump, commit, restore source, build, tests,
evals). Then how the package was obtained, exactly what changed in each consumer, what was
not covered (unexercised paths, missing CI, eval spend), adjacent defects found, and the next
pin to make (e.g. move to the stable when it is tagged).

## Pitfalls

- **Attaching probe sources to a kanban card.** `kanban_attach` takes one unwrapped base64 string (newlines are
  rejected) and `kanban_attach_url` blocks loopback (SSRF). The terminal tool masks JWT-shaped runs, and base64
  of `{"id"` starts `eyJ`, so a printed line shows `eyJpZC...`: print `base64 | fold -w 64`, find the masked
  line with `grep -n eyJ`, and print its tail with Python in 4-char groups. Attach plain text only (a gzip
  transcribed by hand came out invalid), then `cmp` each file against its `stored_path` from
  `kanban_attachments`.

- **`Conflict` on a `.snupkg` push step after the `.nupkg` step is benign** — `dotnet nuget
  push *.nupkg` also uploads the sibling `.snupkg`, so a second explicit symbols push finds
  them present and `--skip-duplicate` skips. Verify by counting "Your package was pushed".
- **Bound every wait with a counted `for` loop** around the check (CI status, feed
  indexing) so the tool call ends before its timeout.
- **Never compute the published version** (merge commits and `paths:` filters change the
  height) — read it from the publish job log or the feed.
