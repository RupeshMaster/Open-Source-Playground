#!/usr/bin/env python3
"""Build and run every program in examples/ and check it against its README.

Each language folder is checked in two ways:

1. Every example file must build and run without errors.
2. If the folder's README.md has an "Expected Output" section, the first
   example file the README names above that section must print exactly
   that text.

Examples are run without keyboard input. A program that needs input, a
browser or anything else this script cannot provide can opt out by putting
the text "check-examples: skip" in a comment within its first 20 lines.

Files that Git ignores (compiled programs, for instance) are left alone.

Usage:
    python3 scripts/check_examples.py            # check every folder
    python3 scripts/check_examples.py python go  # check some folders
    python3 scripts/check_examples.py --strict   # a missing compiler is an error

To support a new language, add its file extension to RUNNERS below.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"
TIMEOUT_SECONDS = 120
SKIP_MARKER = "check-examples: skip"
PROGRAM = "program.exe" if os.name == "nt" else "program"
OPT_OUT_HINT = (
    "Examples are run without keyboard input. If this one needs input, add a "
    f'comment with the text "{SKIP_MARKER}" near the top of the file.'
)
# What programs in various languages print when they read past the end of input.
END_OF_INPUT_SIGNS = ("EOFError", "EOF when reading", "NoSuchElementException", "unexpected EOF")

# Files that sit next to the examples but are not programs.
NOT_PROGRAMS = {
    ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".lock", ".csv", ".xml",
    ".h", ".hpp", ".html", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg",
}


def dotnet_runs_single_files():
    """Only .NET 10 and later can build a lone .cs file without a project."""
    if not shutil.which("dotnet"):
        return False
    try:
        version = subprocess.run(
            ["dotnet", "--version"], capture_output=True, text=True, timeout=60
        ).stdout
        return int(version.split(".")[0]) >= 10
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def node_runs_typescript():
    """Node.js runs .ts files directly from version 22.18."""
    if not shutil.which("node"):
        return False
    try:
        version = subprocess.run(
            ["node", "--version"], capture_output=True, text=True, timeout=60
        ).stdout
        major, minor = (int(part) for part in version.lstrip("v").split(".")[:2])
        return (major, minor) >= (22, 18)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


# For each extension: the tool it needs, and a function that returns the
# commands to run. `src` is the file name (commands run inside its folder) and
# `tmp` is a scratch folder for build output. Only the output of the last
# command is compared with the README.
RUNNERS = {
    ".py": ("python3", lambda src, tmp: [[sys.executable, src]]),
    ".js": ("node", lambda src, tmp: [["node", src]]),
    ".ts": ("node-typescript", lambda src, tmp: [["node", src]]),
    ".sh": ("bash", lambda src, tmp: [["bash", src]]),
    ".rb": ("ruby", lambda src, tmp: [["ruby", src]]),
    ".go": ("go", lambda src, tmp: [["go", "run", src]]),
    ".java": (
        "javac",
        lambda src, tmp: [
            ["javac", "-d", tmp, src],
            ["java", "-cp", tmp, Path(src).stem],
        ],
    ),
    ".c": (
        "gcc",
        lambda src, tmp: [
            ["gcc", "-std=c11", "-Wall", "-o", os.path.join(tmp, PROGRAM), src],
            [os.path.join(tmp, PROGRAM)],
        ],
    ),
    ".cpp": (
        "g++",
        lambda src, tmp: [
            ["g++", "-std=c++17", "-Wall", "-o", os.path.join(tmp, PROGRAM), src],
            [os.path.join(tmp, PROGRAM)],
        ],
    ),
    ".rs": (
        "rustc",
        lambda src, tmp: [
            ["rustc", "-o", os.path.join(tmp, PROGRAM), src],
            [os.path.join(tmp, PROGRAM)],
        ],
    ),
    ".swift": (
        "swiftc",
        lambda src, tmp: [
            ["swiftc", "-o", os.path.join(tmp, PROGRAM), src],
            [os.path.join(tmp, PROGRAM)],
        ],
    ),
    ".cs": (
        "dotnet",
        lambda src, tmp: [
            ["dotnet", "build", src, "-o", tmp],
            ["dotnet", os.path.join(tmp, Path(src).stem + ".dll")],
        ],
    ),
}

TOOL_CHECKS = {"dotnet": dotnet_runs_single_files, "node-typescript": node_runs_typescript}
TOOL_HINTS = {"dotnet": ".NET SDK 10 or later", "node-typescript": "Node.js 22.18 or later"}


class Report:
    def __init__(self):
        self.errors = 0
        self.warnings = 0

    def _annotate(self, level, path, message):
        # GitHub shows these next to the file in the pull request.
        if os.environ.get("GITHUB_ACTIONS") == "true":
            text = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::{level} file={path}::{text}")

    def ok(self, path, message):
        print(f"  PASS  {path}: {message}")

    def note(self, path, message):
        print(f"  NOTE  {path}: {message}")

    def skip(self, path, message):
        self.warnings += 1
        print(f"  SKIP  {path}: {message}")
        self._annotate("warning", path, message)

    def fail(self, path, message):
        self.errors += 1
        print(f"  FAIL  {path}: {message}")
        self._annotate("error", path, message)


def tool_available(tool):
    check = TOOL_CHECKS.get(tool)
    if check:
        return check()
    if tool == "python3":
        return True
    return shutil.which(tool) is not None


def run_example(folder, steps):
    """Run the build and run commands. Returns (ok, output_or_error)."""
    env = dict(
        os.environ,
        DOTNET_NOLOGO="1",
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        PYTHONUTF8="1",  # so examples can print emoji on Windows too
    )
    result = None
    for command in steps:
        shown = " ".join([Path(command[0]).name] + command[1:2])
        try:
            result = subprocess.run(
                command,
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return False, (
                f"`{shown}` did not finish in {TIMEOUT_SECONDS} seconds.\n{OPT_OUT_HINT}"
            )
        except OSError as error:
            return False, f"could not start `{command[0]}`: {error}"
        if result.returncode != 0:
            details = (result.stderr + result.stdout).decode("utf-8", "replace").strip()
            message = f"`{shown}` failed with exit code {result.returncode}\n{details}"
            if command is steps[-1] and any(sign in details for sign in END_OF_INPUT_SIGNS):
                message += f"\n{OPT_OUT_HINT}"
            return False, message
    return True, result.stdout.decode("utf-8", "replace")


def normalise(text):
    """Ignore line-ending style, trailing spaces and trailing blank lines."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def documented_output(text, example_names):
    """Find a README's expected output and the example it describes.

    Returns (file_name, expected_text), or None when the README has no
    "Expected Output" section with a code block in it. file_name is None when
    the README names no example above that section.
    """
    heading = re.search(
        r"^#+[^\n]*\bExpected Output\b[^\n]*$", text, re.MULTILINE | re.IGNORECASE
    )
    if not heading:
        return None
    # The code block has to belong to this section, not to a later one.
    section = text[heading.end():]
    next_heading = re.search(r"^#+ ", section, re.MULTILINE)
    first_fence = re.search(r"^```", section, re.MULTILINE)
    if not first_fence or (next_heading and next_heading.start() < first_fence.start()):
        return None
    block = re.search(r"^```[^\n]*\n(.*?)^```[ \t]*$", section, re.MULTILINE | re.DOTALL)
    if not block:
        return None

    before = text[: heading.start()]
    first_name, first_position = None, len(before)
    for name in example_names:
        match = re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", before)
        if match and match.start() < first_position:
            first_name, first_position = name, match.start()
    return first_name, block.group(1)


def unignored_paths(folder):
    """Return the paths inside a folder that Git does not ignore.

    Paths are relative to the folder and use forward slashes. Returns None
    when Git cannot tell (no Git, or the folder is not in a repository).
    """
    try:
        listed = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "."],
            cwd=folder,
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return [name for name in listed.split("\0") if name]


def example_files(folder):
    """Return the example programs in a folder, and the names of its subfolders."""
    paths = unignored_paths(folder)
    if paths is None:
        paths = [
            path.relative_to(folder).as_posix()
            for path in folder.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ]
    files = sorted(
        folder / name
        for name in paths
        if "/" not in name
        and not name.startswith(".")
        and (folder / name).is_file()
        and Path(name).suffix.lower() not in NOT_PROGRAMS
    )
    subfolders = sorted(
        {name.split("/")[0] for name in paths if "/" in name and not name.startswith(".")}
    )
    return files, subfolders


def find_folder(name):
    """Accept both "python" and a path such as "examples/python/"."""
    for candidate in (EXAMPLES_DIR / name, Path(name)):
        folder = candidate.resolve()
        if folder.is_dir() and folder.parent == EXAMPLES_DIR:
            return folder
    return None


def opts_out(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as source:
            head = [source.readline() for _ in range(20)]
    except OSError:
        return False
    return SKIP_MARKER in "".join(head).lower()


def check_folder(folder, strict, report):
    print(f"\n{folder.name}/")
    outputs = {}
    examples, subfolders = example_files(folder)
    for name in subfolders:
        report.note(
            (folder / name).relative_to(EXAMPLES_DIR.parent).as_posix() + "/",
            "not checked: only files directly inside a language folder are run",
        )

    for path in examples:
        shown = path.relative_to(EXAMPLES_DIR.parent).as_posix()
        if opts_out(path):
            report.note(shown, f'not checked: the file asks to be skipped ("{SKIP_MARKER}")')
            continue
        runner = RUNNERS.get(path.suffix.lower())
        if not runner:
            report.skip(
                shown,
                f"not checked: no runner for '{path.suffix or path.name}' files yet "
                "(add one to RUNNERS in scripts/check_examples.py)",
            )
            continue
        tool, make_steps = runner
        if not tool_available(tool):
            message = f"{TOOL_HINTS.get(tool, tool)} is not installed"
            if strict:
                report.fail(shown, message)
            else:
                report.skip(shown, f"not checked: {message}")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            ok, output = run_example(folder, make_steps(path.name, tmp))
        if ok:
            outputs[path.name] = output
            report.ok(shown, "builds and runs")
        else:
            report.fail(shown, output)

    readme = folder / "README.md"
    if not readme.is_file():
        return
    shown = readme.relative_to(EXAMPLES_DIR.parent).as_posix()
    documented = documented_output(
        readme.read_text(encoding="utf-8", errors="replace"), [path.name for path in examples]
    )
    if documented is None:
        return
    name, expected = documented
    if name is None:
        report.skip(
            shown,
            "has an Expected Output section but names no example file above it, "
            "so the output was not compared",
        )
        return
    if name not in outputs:
        return  # The example was skipped or already reported as failing.
    if normalise(outputs[name]) == normalise(expected):
        report.ok(shown, f"Expected Output matches what {name} prints")
    else:
        report.fail(
            shown,
            f"Expected Output does not match what {name} prints.\n"
            f"--- README says ---\n{normalise(expected)}\n"
            f"--- {name} prints ---\n{normalise(outputs[name])}",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folders", nargs="*", help="folders inside examples/ (default: all)")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail when a compiler or interpreter is missing instead of skipping",
    )
    args = parser.parse_args()

    if args.folders:
        folders = [find_folder(name) for name in args.folders]
        missing = [name for name, folder in zip(args.folders, folders) if folder is None]
        if missing:
            parser.error(f"no such folder in examples/: {', '.join(missing)}")
    else:
        folders = sorted(path for path in EXAMPLES_DIR.iterdir() if path.is_dir())

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    report = Report()
    for folder in folders:
        check_folder(folder, args.strict, report)

    print(f"\n{report.errors} failed, {report.warnings} skipped")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
