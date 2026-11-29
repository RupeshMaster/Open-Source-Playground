#!/usr/bin/env python3
"""Check that links in the project's Markdown documentation still work.

By default this checks the documentation the project maintains (the README
files, CONTRIBUTING.md, CONTRIBUTORS.md and everything under examples/), not
the notes contributors add for practice. For each file it checks that:

- links to other files point at a file or folder that exists, with the
  same upper and lower case letters (GitHub is case-sensitive), and
- links to a heading (`#some-heading`) match a heading in the target file,
  using the same anchor names GitHub generates.

Links to websites are not opened, so the check needs no network access.

Usage:
    python3 scripts/check_links.py              # check the project documentation
    python3 scripts/check_links.py --all        # check every Markdown file in Git
    python3 scripts/check_links.py README.md    # check some files
"""

import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
PROJECT_DOCS = ["README*.md", "CONTRIBUTING.md", "CONTRIBUTORS.md", "CODE_OF_CONDUCT.md", "examples/**/*.md"]

FENCE = re.compile(r"^ {0,3}(```+|~~~+)")
INLINE_CODE = re.compile(r"`[^`\n]*`")
# [text](target) and ![alt](target); the target may be wrapped in <>.
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>\n]*>|[^)\s]*)(?:\s+\"[^\"]*\")?\s*\)")
# [label]: target
DEFINITION = re.compile(r"^ {0,3}\[[^\]\n]+\]:\s*(<[^>\n]*>|\S+)")
HTML_ANCHOR = re.compile(r"""<[^>]*\b(?:id|name)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.*?)[ \t]*#*[ \t]*$")
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)


def project_docs():
    return sorted({path for pattern in PROJECT_DOCS for path in ROOT.glob(pattern)})


def all_markdown_files():
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--", "*.md"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8")
        return sorted(ROOT / name for name in listed.split("\0") if name)
    except (OSError, subprocess.CalledProcessError):
        return sorted(
            path for path in ROOT.rglob("*.md") if ".git" not in path.relative_to(ROOT).parts
        )


def lines_outside_code(path):
    """Yield (line_number, line) for lines that are not in a fenced code block."""
    fence = None
    text = path.read_text(encoding="utf-8", errors="replace")
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                continue
            yield number, line
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
            fence = None


def anchor_name(heading):
    """Return the anchor GitHub generates for the text of a heading.

    GitHub lowercases the text, keeps letters, digits, combining marks,
    underscores, hyphens and spaces, and then turns each space into a hyphen.
    Emoji are dropped, but the invisible marks that follow some of them (as in
    "⚙️" or "1️⃣") stay, which is why such anchors start with a hyphen or mark.
    """
    kept = []
    for character in heading.lower():
        category = unicodedata.category(character)
        if character in "- \u200c\u200d" or category[0] in "LM" or category in ("Nd", "Nl", "Pc"):
            kept.append(character)
    return "".join(kept).replace(" ", "-")


def heading_anchors(path):
    """Return the anchors GitHub generates for the headings of a file."""
    anchors = set()
    seen = {}
    for _, line in lines_outside_code(path):
        # Anchors written by hand: <a name="top"></a> or <h2 id="top">.
        anchors.update(name.lower() for name in HTML_ANCHOR.findall(line))
        match = HEADING.match(line)
        if not match:
            continue
        text = match.group(1)
        text = re.sub(r"!?\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\([^)]*\)", r"\1", text)  # links
        text = re.sub(r"<[^>]+>", "", text)  # inline HTML
        text = re.sub(r"[`*]", "", text)
        slug = anchor_name(text)
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        anchors.add(slug if count == 0 else f"{slug}-{count}")
    return anchors


def link_targets(line):
    """Return the targets of the links on a line, in order, without repeats."""
    line = INLINE_CODE.sub("", line)
    targets = []
    definition = DEFINITION.match(line)
    if definition:
        targets.append(definition.group(1))
    # Search again from just inside each match, so that an image used as the
    # text of a link, [![alt](image.png)](page.md), is found as well.
    position = 0
    seen = set()
    while True:
        match = LINK.search(line, position)
        if not match:
            break
        if match.end() not in seen:
            seen.add(match.end())
            targets.append(match.group(1))
        position = match.start() + 1
    return [target.strip("<>").strip() for target in targets]


def spelled_differently(linked):
    """Return the real name of the first part of a path that differs in case.

    On Windows and macOS a link to readme.md opens README.md, but on GitHub
    it is a broken link. Returns None when every part matches exactly.
    """
    try:
        parts = Path(os.path.normpath(linked)).relative_to(ROOT).parts
    except ValueError:
        return None
    folder = ROOT
    for part in parts:
        try:
            names = os.listdir(folder)
        except OSError:
            return None
        if part not in names:
            for name in names:
                if name.lower() == part.lower():
                    return name
            return None
        folder = folder / part
    return None


def check_file(path, anchor_cache):
    problems = []
    for number, line in lines_outside_code(path):
        for target in link_targets(line):
            if not target or EXTERNAL.match(target):
                continue
            file_part, _, anchor = target.partition("#")
            file_part = unquote(file_part.split("?")[0])

            if file_part.startswith("/"):
                linked = ROOT / file_part.lstrip("/")
            elif file_part:
                linked = path.parent / file_part
            else:
                linked = path
            if not linked.exists():
                problems.append((number, f"link to '{target}': no such file or folder"))
                continue
            real_name = spelled_differently(linked)
            if real_name:
                problems.append(
                    (
                        number,
                        f"link to '{target}': the name is spelled '{real_name}' "
                        "(upper and lower case must match)",
                    )
                )
                continue

            anchor = unquote(anchor).lower()
            if not anchor or not linked.is_file() or linked.suffix.lower() != ".md":
                continue
            key = linked.resolve()
            if key not in anchor_cache:
                anchor_cache[key] = heading_anchors(linked)
            if anchor not in anchor_cache[key]:
                message = f"link to '{target}': no heading with that anchor"
                close = [name for name in sorted(anchor_cache[key]) if name.strip("-") == anchor.strip("-")]
                if close:
                    message += f" (did you mean '#{close[0]}'?)"
                problems.append((number, message))
    return problems


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    arguments = sys.argv[1:]
    if "-h" in arguments or "--help" in arguments:
        print(__doc__.strip())
        return 0
    if "--all" in arguments:
        files = all_markdown_files()
    else:
        files = [Path(name).resolve() for name in arguments] or project_docs()

    anchor_cache = {}
    total = 0
    for path in files:
        if not path.is_file():
            print(f"{path}: no such file")
            total += 1
            continue
        try:
            shown = path.relative_to(ROOT).as_posix()
        except ValueError:
            shown = str(path)
        for number, message in check_file(path, anchor_cache):
            total += 1
            print(f"{shown}:{number}: {message}")
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print(f"::error file={shown},line={number}::{message}")

    print(
        f"Checked {len(files)} Markdown file{'' if len(files) == 1 else 's'}: "
        f"{total} broken link{'' if total == 1 else 's'}"
    )
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
