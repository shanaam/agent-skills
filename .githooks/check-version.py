#!/usr/bin/env python3
"""Blocks a commit that changes skills/ without raising "version" in
.claude-plugin/plugin.json. claude.ai and Claude Code use that version to
decide whether there is anything new, so an unchanged version can leave the
synced copy stale.

Compares the staged plugin.json with the last pushed commit (the branch's
upstream, or HEAD when there is none), so one bump covers every commit in a
push and `git commit --amend` doesn't trip it.

Usage: python3 .githooks/check-version.py   (from the repo root; the
pre-commit hook runs it). Needs Python 3.8+.
"""

import json
import re
import subprocess
import sys

MANIFEST = ".claude-plugin/plugin.json"
# Dotted numbers with an optional semver pre-release (-rc.1) and build (+abc).
VERSION = re.compile(
    r"(\d+(?:\.\d+)*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def git(*args):
    try:
        result = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8", "replace").strip()


def fail_with(lines):
    print("check-version: %s" % lines[0], file=sys.stderr)
    for line in lines[1:]:
        print("  %s" % line, file=sys.stderr)
    sys.exit(1)


def version_key(version):
    """A sortable key for a version string, or None when it isn't one."""
    if not isinstance(version, str):
        return None
    match = VERSION.fullmatch(version.strip())
    if not match:
        return None
    release = [int(part) for part in match.group(1).split(".")]
    while len(release) > 1 and release[-1] == 0:
        release.pop()  # 1.0 and 1.0.0 are the same version
    pre = match.group(2)
    if pre is None:
        return (tuple(release), 1, ())
    identifiers = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part) for part in pre.split(".")
    )
    return (tuple(release), 0, identifiers)  # a pre-release sorts before its release


def next_patch(version):
    return re.sub(r"(\d+)(?!.*\d)", lambda match: str(int(match.group(1)) + 1), version, count=1)


def read_version(text):
    data = json.loads(text)
    return data.get("version") if isinstance(data, dict) else None


def main():
    base = git("rev-parse", "--verify", "-q", "@{upstream}")
    base_label = git("rev-parse", "--abbrev-ref", "@{upstream}") if base else None
    if not base:
        base = git("rev-parse", "--verify", "-q", "HEAD")
        base_label = "HEAD"
    if not base:
        return 0  # first commit: nothing to compare with

    changed_text = git("diff", "--cached", "--name-only", "--no-renames", base, "--", "skills/")
    changed = changed_text.split("\n") if changed_text else []
    if not changed:
        return 0

    shown = ", ".join(changed[:5])
    if len(changed) > 5:
        shown += ", and %d more" % (len(changed) - 5)

    staged_text = git("show", ":%s" % MANIFEST)
    if staged_text is None:
        fail_with(["skills/ changed, but %s is missing." % MANIFEST, "Changed: %s" % shown])
    try:
        new_version = read_version(staged_text)
    except ValueError as error:
        fail_with(["%s is not valid JSON (%s)." % (MANIFEST, str(error).splitlines()[0])])
    new_key = version_key(new_version)
    if new_key is None:
        fail_with([
            "skills/ changed, but %s has no valid version (found %s)."
            % (MANIFEST, json.dumps(new_version)),
            "Add one like \"version\": \"1.0.0\" and stage it.",
        ])

    old_text = git("show", "%s:%s" % (base, MANIFEST))
    try:
        old_version = read_version(old_text) if old_text is not None else None
    except ValueError:
        old_version = None
    old_key = version_key(old_version)
    if old_key is None:
        return 0  # first version: nothing to beat

    if new_key <= old_key:
        state = "is still" if new_key == old_key else "went down to"
        fail_with([
            "skills/ changed, but the version %s %s (%s has %s)."
            % (state, new_version, base_label, old_version),
            "Raise \"version\" in %s, e.g. to %s, and stage it." % (MANIFEST, next_patch(old_version)),
            "Changed: %s" % shown,
        ])
    return 0


if __name__ == "__main__":
    sys.exit(main())
