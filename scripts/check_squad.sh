#!/usr/bin/env bash
# Check that the squad is wired so the right role picks up the right card. Spends no tokens and
# changes nothing. Run via `./install.sh --check` (install.sh also runs it at the end).
#
#   FAIL  routing is broken: a card would sit unclaimed, go to the wrong role, or lack its skills,
#         or a role's deny list in this repo lacks an entry the squad requires
#   WARN  routing is wired but something the human must do is missing (sign-in, gateway, repos,
#         applying the repo's deny lists to the live profiles)
#
# Usage: scripts/check_squad.sh [role ...]     exit 1 if any FAIL
set -uo pipefail
roles=("$@"); [ ${#roles[@]} -eq 0 ] && roles=(lead engineer ops reviewer pm researcher analyst)
# Resolve the Hermes root exactly as Hermes does (hermes_constants.get_default_hermes_root):
# HERMES_HOME inside ~/.hermes means ~/.hermes itself; <root>/profiles/<name> means <root>.
# A HERMES_HOME elsewhere inside ~/.hermes is refused: Hermes would silently use the live home.
resolve_root() {
  local native="$HOME/.hermes" h hp np rel
  h="${HERMES_HOME:-$native}"
  hp="$(cd "$h" 2>/dev/null && pwd -P || echo "$h")"
  np="$(cd "$native" 2>/dev/null && pwd -P || echo "$native")"
  case "$hp/" in
    "$np/"*)
      rel="${hp#"$np"}"
      case "$rel" in
        ""|/profiles/*) echo "$np" ;;
        *) echo "refusing: HERMES_HOME=$h is inside $native, and Hermes treats any path there as $native itself (the live home). Use a directory outside $native." >&2; return 1 ;;
      esac ;;
    *) if [ "$(basename "$(dirname "$hp")")" = profiles ]; then dirname "$(dirname "$hp")"; else echo "$hp"; fi ;;
  esac
}
root="$(resolve_root)" || exit 2
echo "Hermes root: $root"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
git_root="${SQUAD_GIT_ROOT:-$HOME/git}"
fails=0; warns=0
pass() { echo "  PASS  $*"; }
fail() { echo "  FAIL  $*"; fails=$((fails + 1)); }
warn() { echo "  WARN  $*"; warns=$((warns + 1)); }
has() { [ "$(grep -c -- "$2" <<<"$1")" -gt 0 ]; }   # has <text> <pattern>, pipefail-safe
hasf() { [ "$(grep -cF -- "$2" <<<"$1")" -gt 0 ]; } # like has, but <pattern> is a fixed string (deny globs contain *)

# approvals.deny entries every role must carry. Hermes matches each as a lowercase fnmatch glob against every command
# word of a command (`cd x && git push` too). They guard against slips (pushes, repo changes, merges, `gh api` writes,
# issue/gist/alias writes, the rest of gh's writes and whole groups, gh's hidden official-extension stubs), not against
# an agent set on it: the GitHub token stays reachable. What they block and allow is proven by
# scripts/hermes/tests/test_deny_lists.py, which runs Hermes's own matcher; keep the two in step.
deny_all=("git push*" "git -C * push*" "git -c * push*" "git --* push*" "git -? push*"
  "gh repo create*" "gh repo new*" "gh repo fork*" "gh repo edit*" "gh repo delete*" "gh repo rename*" "gh repo archive*"
  "gh repo unarchive*" "gh repo deploy-key*" "gh repo sync*" "gh repo -*" "gh -*"
  "gh api -X*" "gh api * -X*" "gh api --method*" "gh api * --method*" "gh api -i[xf]*" "gh api * -i[xf]*"
  "gh api -f*" "gh api * -f*" "gh api --field*" "gh api * --field*" "gh api --raw-field*" "gh api * --raw-field*"
  "gh api --input*" "gh api * --input*" "gh api *graphql*"
  "gh issue create*" "gh issue new*" "gh issue comment*" "gh issue edit*" "gh issue close*" "gh issue reopen*"
  "gh issue delete*" "gh issue transfer*" "gh issue lock*" "gh issue unlock*" "gh issue pin*" "gh issue unpin*"
  "gh issue develop*" "gh issue -*" "gh issue artifact create*" "gh issue artifact new*" "gh issue artifact edit*"
  "gh issue artifact delete*" "gh issue artifact -*"
  "gh gist create*" "gh gist new*" "gh gist edit*" "gh gist delete*" "gh gist rename*" "gh gist clone*" "gh gist -*"
  "gh alias set*" "gh alias import*" "gh alias delete*" "gh alias -*"
  "gh agent*" "gh copilot*" "gh ext*" "gh skill*" "gh codespace*" "gh cs*" "gh project*" "gh label*" "gh cache*"
  "gh ssh-key*" "gh gpg-key*" "gh config*"
  "gh discussion create*" "gh discussion comment*" "gh discussion edit*" "gh discussion -*"
  "gh release create*" "gh release new*" "gh release edit*" "gh release delete*" "gh release upload*" "gh release -*"
  "gh run rerun*" "gh run cancel*" "gh run delete*" "gh run -*"
  "gh workflow enable*" "gh workflow disable*" "gh workflow -*"
  "gh variable delete*" "gh variable remove*" "gh variable -*"
  "gh repo autolink create*" "gh repo autolink new*" "gh repo autolink delete*" "gh repo autolink -*"
  "gh auth login*" "gh auth logout*" "gh auth refresh*" "gh auth switch*" "gh auth setup-git*" "gh auth -*"
  "gh aw*" "gh stack*" "gh webhook*")
# Everyone but lead loses `gh pr` altogether; lead keeps view/list/diff/checks/status/checkout and loses the writes.
deny_lead=("gh pr create*" "gh pr new*" "gh pr merge*" "gh pr edit*" "gh pr close*" "gh pr reopen*" "gh pr review*" "gh pr ready*"
  "gh pr comment*" "gh pr update-branch*" "gh pr revert*" "gh pr lock*" "gh pr unlock*" "gh pr -*")
deny_others=("gh pr *")
# deny_entries <config.yaml>: the approvals.deny entries of a config file, one per line, quotes removed.
deny_entries() {
  awk '/^approvals:/ { a = 1; next }
       a && /^[^ #]/ { a = 0 }
       a && /^  deny:[ ]*$/ { d = 1; next }
       d && !/^ *- / && !/^ *(#|$)/ { d = 0 }
       d && /^ *- / { s = $0; sub(/^ *- /, "", s)
                      if (s ~ /^".*"$/ || s ~ /^'"'"'.*'"'"'$/) s = substr(s, 2, length(s) - 2)
                      print s }' "$1"
}
# missing_deny <role> <entries, one per line>: the required entries for <role> that are not in <entries>.
missing_deny() {
  local role="$1" have="$2" e need=("${deny_all[@]}")
  if [ "$role" = lead ]; then need+=("${deny_lead[@]}"); else need+=("${deny_others[@]}"); fi
  for e in "${need[@]}"; do [ "$(grep -cFx -- "$e" <<<"$have")" -gt 0 ] || echo "$e"; done
}

echo "Roles (each card's assignee must be an installed profile with the kanban toolset)"
for p in "${roles[@]}"; do
  if [ ! -d "$root/profiles/$p" ]; then fail "$p: profile not installed (cards assigned to $p would never be claimed)"; continue; fi
  [ -f "$root/profiles/$p/distribution.yaml" ] || warn "$p: hand-built profile, not installed from this repo"
  tools="$(HERMES_HOME="$root" hermes -p "$p" config get platform_toolsets.cli 2>/dev/null)"
  model="$(HERMES_HOME="$root" hermes -p "$p" config get model.default 2>/dev/null | tail -1)"
  need=()
  case "$p" in
    engineer) need=(backend-conventions frontend-conventions) ;;
    ops) need=(azure-paas-iac) ;;
    reviewer) need=(sdlc-review backend-conventions frontend-conventions azure-paas-iac) ;;
    researcher|analyst) need=(grounded-citations) ;;
  esac
  # Check the files: `hermes skills list` truncates long names.
  missing=(); for s in ${need[@]+"${need[@]}"}; do
    ls "$root/profiles/$p/skills/"*/"$s/SKILL.md" >/dev/null 2>&1 || missing+=("$s"); done
  if ! has "$tools" "- kanban"; then fail "$p: no kanban toolset, so it can't read or finish cards"
  elif [ -z "$model" ] || [ "$model" = "null" ]; then fail "$p: no model set"
  elif [ ${#missing[@]} -gt 0 ]; then fail "$p: missing skills its cards pin or its SOUL names: ${missing[*]}"
  else pass "$p ($model)"; fi
  # Only lead publishes, and only through squad_publish.py: raw `git push` stays denied for everyone.
  deny="$(HERMES_HOME="$root" hermes -p "$p" config get approvals.deny 2>/dev/null)"
  case "$p" in
    lead)
      ok=1
      has "$tools" "- terminal" || { fail "lead: no terminal toolset, so it can't publish"; ok=0; }
      hasf "$deny" "git push*" || { fail "lead: raw git push not denied"; ok=0; }
      [ -f "$root/scripts/squad_publish.py" ] || { fail "squad_publish.py not installed (./install.sh --kanban)"; ok=0; }
      [ "$ok" = 1 ] && pass "lead publishes only through squad_publish.py" ;;
    engineer|ops|reviewer)
      if hasf "$deny" "git push*" && hasf "$deny" "gh pr *"; then pass "$p can't push or open PRs"
      else fail "$p: can push (only lead publishes)"; fi ;;
  esac
done

echo "Deny lists (a guard against slips, not a security boundary): the repo's lists, then the live profiles'"
for p in "${roles[@]}"; do
  src="$repo/team/profiles/$p/config.yaml"
  if [ ! -f "$src" ]; then fail "$p: no repo config at team/profiles/$p/config.yaml to check"; continue; fi
  miss="$(missing_deny "$p" "$(deny_entries "$src")")"
  if [ -n "$miss" ]; then fail "$p: team/profiles/$p/config.yaml approvals.deny is missing $(grep -c . <<<"$miss") of the required entries, e.g. $(head -3 <<<"$miss" | paste -sd';' - | sed 's/;/; /g')"; continue; fi
  [ -d "$root/profiles/$p" ] || continue   # not installed: the Roles check above already failed
  live="$(HERMES_HOME="$root" hermes -p "$p" config get approvals.deny 2>/dev/null | sed -E "s/^ *- //; s/^\"(.*)\"$/\1/; s/^'(.*)'$/\1/")"
  miss="$(missing_deny "$p" "$live")"
  if [ -z "$miss" ]; then pass "$p: repo and live deny lists carry every required entry"
  else warn "$p: live deny list is missing $(grep -c . <<<"$miss") of the required entries: python3 $repo/scripts/apply_deny.py $root/profiles/$p/config.yaml"; fi
done

echo "Dispatcher settings (default profile)"
get() { HERMES_HOME="$root" hermes config get "$1" 2>/dev/null | tail -1; }
[ "$(get kanban.default_assignee)" = "lead" ] && pass "unassigned cards go to lead" || fail "kanban.default_assignee is not lead"
case "$(get kanban.orchestrator_profile)" in ""|null|"''") pass "no global orchestrator (each lead owns its cards)" ;;
  *) fail "kanban.orchestrator_profile is set; lead and pm would not own their own cards" ;; esac
[ "$(get kanban.review_dispatch)" = "true" ] && pass "review lane on (finished work goes to reviewer)" || fail "kanban.review_dispatch is off: finished cards skip review"
[ "$(get gateway.multiplex_profiles)" = "true" ] && pass "one gateway serves every role" || warn "gateway.multiplex_profiles is off: run a gateway per role, or apply team/kanban.yaml"

echo "Boards (one per repo so cards get that repo's worktree)"
boards="$(HERMES_HOME="$root" hermes kanban boards list 2>/dev/null | awk '{print ($1 == "●" ? $2 : $1)}')"
for b in research cross-repo; do has "$boards" "^$b\$" && pass "board $b" || fail "board $b missing (./install.sh --kanban)"; done
repos=0
for repo in "$git_root"/*/; do
  [ -d "$repo/.git" ] || continue; repos=$((repos + 1)); slug="$(basename "$repo")"
  has "$boards" "^$slug\$" || warn "repo $slug has no board, so it can't take cards yet (scripts/hermes/kanban-repo-boards.sh)"
done
[ "$repos" -gt 0 ] && pass "$repos repo(s) under $git_root checked" || warn "no git repos under $git_root yet: clone them, then run scripts/hermes/kanban-repo-boards.sh"
# Fixed path: the research roles' SOULs name ~/git/research, whatever SQUAD_GIT_ROOT is.
[ -d "$HOME/git/research" ] && pass "research output dir ~/git/research" || warn "~/git/research missing (the research roles write there)"
has "$(HERMES_HOME="$root" hermes cron list 2>/dev/null)" "Release finished kanban worktrees" && pass "worktree release cron" || warn "worktree release cron missing (./install.sh --kanban)"

echo "Things only the human can do"
if has "$(HERMES_HOME="$root" hermes auth list 2>/dev/null)" "anthropic" || [ -n "${ANTHROPIC_API_KEY:-}" ]; then pass "Anthropic credentials"
else warn "no Anthropic credentials: hermes model (or hermes auth add anthropic --no-browser on a server)"; fi
# The gateway's PID file records the home it serves; `hermes gateway status` can report another home's service.
pidf="$root/gateway.pid"
gpid="$(sed -n 's/.*"pid": *\([0-9][0-9]*\).*/\1/p' "$pidf" 2>/dev/null)"
ghome="$(sed -n 's/.*"hermes_home": *"\([^"]*\)".*/\1/p' "$pidf" 2>/dev/null)"
ghome="$(cd "${ghome:-/nonexistent}" 2>/dev/null && pwd -P)"
if [ -n "$gpid" ] && kill -0 "$gpid" 2>/dev/null && [ "$ghome" = "$root" ]; then pass "gateway running for this home (PID $gpid); it hosts the dispatcher"
else warn "no gateway running for $root, so nothing gets dispatched: hermes gateway install"; fi

echo
echo "$fails fail, $warns warn"
[ "$fails" -eq 0 ]
