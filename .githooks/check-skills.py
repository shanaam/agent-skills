#!/usr/bin/env python3
"""Checks every skills/<folder>/SKILL.md under a repo root against the skill
rules claude.ai's marketplace sync enforces. Claude Code's own validator
(`claude plugin validate`, even with --strict) does not catch these, and one
failing skill fails the sync for the whole plugin. Also flags a SKILL.md left
at the repo root, outside skills/, where neither the plugin nor the
~/.claude/skills symlink would pick it up.

Usage: python3 .githooks/check-skills.py [repo-root]   (defaults to .)
The pre-commit hook runs it on the staged copy of the repo.
Needs Python 3.8+ and PyYAML (`pip install pyyaml`, or run it through
`uv run --no-project --with pyyaml python`).
"""

import glob
import os
import re
import sys

try:
    import yaml
except ImportError:
    sys.exit(
        "check-skills: PyYAML is missing. Install it with `pip install pyyaml`, "
        "or run this script with `uv run --no-project --with pyyaml python`."
    )

MAX_NAME = 64
MAX_DESCRIPTION = 1024
RESERVED_WORDS = ("claude", "anthropic")
FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
NAME_PATTERN = re.compile(r"[a-z0-9-]{1,%d}" % MAX_NAME)


def yaml_error_text(error):
    mark = getattr(error, "problem_mark", None)
    problem = getattr(error, "problem", None)
    if mark is not None and problem:
        # The frontmatter starts on the file's second line, after the opening ---.
        return "%s at line %d column %d" % (problem, mark.line + 2, mark.column + 1)
    return " ".join(str(error).split())


def problems_for(path, folder):
    try:
        with open(path, encoding="utf-8", newline="") as file:
            text = file.read()
    except UnicodeDecodeError:
        return ["file is not valid UTF-8"]

    match = FRONTMATTER.match(text)
    if not match:
        return ["no frontmatter: the file must start with a --- block"]

    try:
        frontmatter = yaml.safe_load(match.group(1))
    except yaml.YAMLError as error:
        return [
            "frontmatter is not valid YAML (%s). "
            "Quote values that contain \": \", e.g. description: '...'" % yaml_error_text(error)
        ]
    if not isinstance(frontmatter, dict):
        return ["frontmatter is not a key: value mapping"]

    problems = []
    name = frontmatter.get("name")
    description = frontmatter.get("description")

    if not isinstance(name, str) or not name:
        problems.append("name is missing or not a string")
    else:
        if name != folder:
            problems.append("name '%s' must match its folder '%s'" % (name, folder))
        if not NAME_PATTERN.fullmatch(name):
            problems.append("name must be 1-%d lowercase letters, digits, or hyphens" % MAX_NAME)
        for word in RESERVED_WORDS:
            if word in name:
                problems.append("name contains the reserved word '%s'" % word)

    if not isinstance(description, str) or not description.strip():
        problems.append("description is missing or not a string")
    else:
        if len(description) > MAX_DESCRIPTION:
            problems.append(
                "description is %d characters (max %d)" % (len(description), MAX_DESCRIPTION)
            )
        if re.search(r"[<>]", description):
            problems.append(
                "description contains < or > (no XML-style tags; write {app} instead of <app>)"
            )
    return problems


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    skills = sorted(glob.glob(os.path.join(root, "skills", "*", "SKILL.md")))
    strays = sorted(glob.glob(os.path.join(root, "*", "SKILL.md")))
    if not skills and not strays:
        print("check-skills: no skills/<folder>/SKILL.md files found under %s" % root)
        return 0

    failures = []
    for path in skills:
        folder = os.path.basename(os.path.dirname(path))
        problems = problems_for(path, folder)
        if problems:
            failures.append(("skills/%s" % folder, problems))
    for path in strays:
        folder = os.path.basename(os.path.dirname(path))
        failures.append(
            (folder, ["skill is outside skills/, so it won't sync or load; move it to skills/%s/" % folder])
        )

    if not failures:
        print("check-skills: all %d skills pass claude.ai's skill rules" % len(skills))
        return 0

    print(
        "check-skills: %d of %d skills would fail claude.ai's marketplace sync:"
        % (len(failures), len(skills) + len(strays)),
        file=sys.stderr,
    )
    for folder, problems in failures:
        for problem in problems:
            print("  %s/SKILL.md: %s" % (folder, problem), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
