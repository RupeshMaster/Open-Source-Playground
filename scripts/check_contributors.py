#!/usr/bin/env python3
"""Check that the entries in CONTRIBUTORS.md are written the way the guide asks.

An entry is a heading with your name linked to your GitHub profile, followed
by optional detail lines:

    ### [Your Name](https://github.com/your-username)
    - **Fun Fact**: Something interesting about you!
    - **Favorite Programming Language**: Your favorite language

Entries go between the "Our Amazing Contributors" heading and the
"Add your name above this line!" line. The check reports entries that would
not display properly, leftover template text and profiles listed twice.

Usage:
    python3 scripts/check_contributors.py          # check CONTRIBUTORS.md
    python3 scripts/check_contributors.py FILE     # check another file
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "CONTRIBUTORS.md"

SECTION_HEADING = re.compile(r"^##\s+.*\bContributors\s*$", re.IGNORECASE)
MARKER = "add your name above this line"
EXAMPLE_HEADING = "### [Your Name](https://github.com/your-username)"

ENTRY_HEADING = re.compile(r"^### \[([^\[\]]+)\]\(([^()\s]+)\)$")
PROFILE_URL = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/?$")
DETAIL = re.compile(r"^[-*+] \*\*([^*]+)\*\*:(.*)$")
LIST_ITEM = re.compile(r"^[-*+] \S")
RULE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")

PLACEHOLDER_NAMES = {"your name"}
PLACEHOLDER_LOGINS = {"yourusername", "your-username", "username"}
PLACEHOLDER_VALUES = {
    "something interesting about you!",
    "your favorite language",
    "your city/country (optional)",
    "yyyy-mm-dd",
}


def check(text):
    """Return (number_of_entries, problems); problems are (line_number, message)."""
    lines = text.splitlines()
    problems = []

    start = next((i for i, line in enumerate(lines) if SECTION_HEADING.match(line)), None)
    if start is None:
        return 0, [(1, 'the "## Our Amazing Contributors" heading is missing')]
    marker = next(
        (i for i in range(start + 1, len(lines)) if MARKER in lines[i].lower()), None
    )
    if marker is None:
        problems.append(
            (
                start + 1,
                'the "*Add your name above this line!*" line is missing; '
                "it marks where the list of contributors ends",
            )
        )
        end = next(
            (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines)
        )
    else:
        end = marker

    in_code_block = False
    in_comment = False
    in_entry = False
    entries = 0
    profiles = {}

    for index in range(start + 1, end):
        number = index + 1
        raw = lines[index]
        stripped = raw.strip()

        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not stripped:
            continue

        # Notes for contributors written as <!-- HTML comments --> are not shown.
        if in_comment or stripped.startswith("<!--"):
            in_comment = "-->" not in stripped
            continue

        indent = len(raw) - len(raw.lstrip(" \t"))
        if "\t" in raw[:indent] or indent >= 4:
            problems.append(
                (number, "this line is indented, so Markdown shows it as code; remove the spaces at the start")
            )
        elif indent and stripped.startswith("#"):
            problems.append((number, "remove the spaces in front of the heading"))

        if RULE.match(stripped):
            in_entry = False
            continue

        if stripped.startswith("#"):
            in_entry = True
            match = ENTRY_HEADING.match(stripped)
            if not match:
                if re.match(r"^#{1,2} |^#{4,} ", stripped) and ENTRY_HEADING.match(
                    "### " + stripped.lstrip("#").strip()
                ):
                    problems.append((number, "start the heading with exactly three # characters"))
                else:
                    problems.append(
                        (number, f"this heading is not written like: {EXAMPLE_HEADING}")
                    )
                continue
            entries += 1
            name, url = match.group(1).strip(), match.group(2)
            profile = PROFILE_URL.match(url)
            if name.lower() in PLACEHOLDER_NAMES:
                problems.append((number, 'replace "Your Name" with your own name'))
            if not profile:
                problems.append(
                    (
                        number,
                        f'"{url}" is not a GitHub profile link; '
                        "it should look like https://github.com/your-username",
                    )
                )
                continue
            login = profile.group(1).lower()
            if login in PLACEHOLDER_LOGINS:
                problems.append((number, "replace the example profile link with your own"))
            elif login in profiles:
                problems.append(
                    (number, f"this GitHub profile is already listed on line {profiles[login]}")
                )
            else:
                profiles[login] = number
            continue

        detail = DETAIL.match(stripped)
        if detail:
            label, value = detail.group(1).strip(), detail.group(2).strip()
            if not in_entry:
                problems.append(
                    (number, f"this line needs a heading above it, like: {EXAMPLE_HEADING}")
                )
            if not value:
                problems.append((number, f'"{label}" is empty; fill it in or delete the line'))
            elif value.lower() in PLACEHOLDER_VALUES:
                problems.append(
                    (number, f'"{label}" still has the template text; write your own or delete the line')
                )
            continue

        if LIST_ITEM.match(stripped):
            if not in_entry:
                problems.append(
                    (number, f"this line needs a heading above it, like: {EXAMPLE_HEADING}")
                )
            continue

        problems.append(
            (
                number,
                "this line is not part of an entry; an entry is a heading like "
                f"{EXAMPLE_HEADING} followed by lines like - **Fun Fact**: ...",
            )
        )

    if marker is not None:
        for index in range(marker + 1, len(lines)):
            if re.match(r"^\s{0,3}#{1,6} \[", lines[index]):
                problems.append(
                    (index + 1, 'move this entry above the "Add your name above this line!" line')
                )

    return entries, sorted(problems)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    arguments = sys.argv[1:]
    if "-h" in arguments or "--help" in arguments:
        print(__doc__.strip())
        return 0
    path = Path(arguments[0]).resolve() if arguments else DEFAULT_FILE
    if not path.is_file():
        print(f"{path}: no such file")
        return 1

    try:
        shown = path.relative_to(ROOT).as_posix()
    except ValueError:
        shown = str(path)
    entries, problems = check(path.read_text(encoding="utf-8", errors="replace"))
    for number, message in problems:
        print(f"{shown}:{number}: {message}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error file={shown},line={number}::{message}")

    print(
        f"{shown}: {entries} contributor{'' if entries == 1 else 's'}, "
        f"{len(problems)} problem{'' if len(problems) == 1 else 's'}"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
