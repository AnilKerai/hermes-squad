#!/usr/bin/env python3
"""Copy each role's approvals.deny list from this repo into a live profile config, and change nothing else.

    python3 scripts/apply_deny.py ~/.hermes/profiles/*/config.yaml
    python3 scripts/apply_deny.py --dry-run ~/.hermes/profiles/lead/config.yaml     # print the diff only

The role is the config's directory name (.../profiles/<role>/config.yaml), or --role. The list comes
from team/profiles/<role>/config.yaml in this checkout and REPLACES the target's: entries only the
target had are reported as removed. The target is edited as text, so every other key, comment and
line stays byte for byte; the old file is kept as config.yaml.bak-<time>. No dependencies.

`./install.sh --force-config` also syncs deny lists, but by replacing the whole config.yaml, which
rolls back everything else Hermes has since written there. This script exists to avoid that.
"""
import argparse
import difflib
import os
import re
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ITEM = re.compile(r"^(\s*)- (.*)$")
KEY = re.compile(r"^(\s+)deny:\s*(\[\s*\])?\s*$")


class Refused(Exception):
    """This config can't be edited safely; the message says why."""


def find_deny(lines):
    """(index of the `deny:` line, first and last-plus-one index of its items) under top-level `approvals:`."""
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "approvals:")
    except StopIteration:
        raise Refused("no top-level `approvals:` block") from None
    i = start + 1
    indent = None   # the indent of approvals' own keys: a `deny:` any deeper belongs to something else
    while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t#"):
        if lines[i].strip() and lines[i][0] != "#":
            indent = indent if indent is not None else re.match(r"\s*", lines[i]).group(0)
            m = KEY.match(lines[i])
            if m and m.group(1) == indent:
                break
        i += 1
    else:
        raise Refused("no `approvals: deny:` list")
    key, first, end = i, i + 1, i + 1
    j = first
    while j < len(lines) and (ITEM.match(lines[j]) or not lines[j].strip() or lines[j].lstrip().startswith("#")):
        if ITEM.match(lines[j]):
            end = j + 1   # a trailing comment or blank line belongs to what follows, not to the list
        j += 1
    return key, first, end


def deny_items(lines):
    """The entries of approvals.deny, quotes removed: one per list item."""
    key, first, end = find_deny(lines)
    items = []
    for line in lines[first:end]:
        m = ITEM.match(line)
        if m:
            text = m.group(2)
            items.append(text[1:-1] if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"" else text)
    return items


def apply(target_lines, source_lines):
    """target_lines with its deny items replaced by source_lines' (raw lines, re-indented to the target's)."""
    key, first, end = find_deny(target_lines)
    s_key, s_first, s_end = find_deny(source_lines)
    old = ITEM.match(target_lines[first]) if first < end else None
    indent = old.group(1) if old else re.match(r"\s*", target_lines[key]).group(0) + "  "
    items = [indent + source_lines[i].lstrip() for i in range(s_first, s_end) if ITEM.match(source_lines[i])]
    head = target_lines[:key] + [re.sub(r"\s*\[\s*\]\s*$", "", target_lines[key])]
    return head + items + target_lines[end:]


def process(path, role, dry_run):
    source = REPO / "team" / "profiles" / role / "config.yaml"
    if not source.is_file():
        raise Refused(f"no repo config for role {role!r} ({source}); use --role")
    if not path.is_file():
        raise Refused("no such file")
    real = path.resolve()   # a symlinked config is edited in place, not replaced by a plain file
    raw = real.read_bytes().decode("utf-8")
    before = raw.split("\n")
    wanted_lines = source.read_text(encoding="utf-8").split("\n")
    after = apply(before, wanted_lines)
    wanted, had = deny_items(wanted_lines), deny_items(before)
    if deny_items(after) != wanted:   # cannot happen unless the edit above is wrong: never write a surprise
        raise Refused("internal check failed: the edited list differs from the repo's")
    if after == before:
        print(f"{path}: {role}: unchanged ({len(wanted)} deny entries already match the repo)")
        return
    added, removed = [e for e in wanted if e not in had], [e for e in had if e not in wanted]
    print(f"{path}: {role}: +{len(added)} added, -{len(removed)} removed, {len(wanted) - len(added)} kept")
    for entry in removed:
        print(f"    removed (the repo's list lacks it): {entry}")
    if dry_run:
        sys.stdout.writelines(difflib.unified_diff([l + "\n" for l in before], [l + "\n" for l in after],
                                                   f"{path} (now)", f"{path} (after)"))
        return
    backup = real.with_name(f"{real.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(real, backup)
    temp = real.with_name(f".{real.name}.tmp-{os.getpid()}")
    temp.write_bytes("\n".join(after).encode("utf-8"))
    shutil.copymode(real, temp)
    os.replace(temp, real)
    print(f"    written; the old file is {backup.name}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("configs", nargs="+", type=Path, help="live config.yaml files (…/profiles/<role>/config.yaml)")
    ap.add_argument("--role", help="the role these configs belong to, when the directory name isn't it")
    ap.add_argument("--dry-run", action="store_true", help="print what would change as a diff; write nothing")
    args = ap.parse_args(argv)
    failed = 0
    for path in args.configs:
        role = args.role or Path(os.path.abspath(path)).parent.name
        try:
            process(path, role, args.dry_run)
        except Refused as e:
            print(f"{path}: {role}: refused: {e}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
