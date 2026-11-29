import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_examples  # noqa: E402

README = """# Python Examples

## How to Run
```bash
cd examples/python
python hello.py
```

## Expected Output
```
Hello, World!
```

## Tools
```bash
python -m this
```
"""


class DocumentedOutput(unittest.TestCase):
    def test_finds_the_block_and_the_first_named_example(self):
        self.assertEqual(
            check_examples.documented_output(README, ["extra.py", "hello.py"]),
            ("hello.py", "Hello, World!\n"),
        )

    def test_first_named_example_wins(self):
        text = README.replace("python hello.py", "python hello.py\npython extra.py")
        self.assertEqual(check_examples.documented_output(text, ["extra.py", "hello.py"])[0], "hello.py")

    def test_a_longer_file_name_is_not_mistaken_for_a_shorter_one(self):
        text = README.replace("python hello.py", "python say-hello.py")
        self.assertEqual(check_examples.documented_output(text, ["hello.py"])[0], None)

    def test_example_named_only_below_the_section_does_not_count(self):
        text = README.replace("python hello.py", "python main.py").replace("python -m this", "python hello.py")
        self.assertEqual(check_examples.documented_output(text, ["hello.py"])[0], None)

    def test_heading_with_emoji_or_colon(self):
        for heading in ("## 📤 Expected Output", "### Expected output:", "## Expected Output 🎉"):
            text = README.replace("## Expected Output", heading)
            self.assertEqual(
                check_examples.documented_output(text, ["hello.py"]),
                ("hello.py", "Hello, World!\n"),
                heading,
            )

    def test_no_section(self):
        text = README.replace("## Expected Output", "## Result")
        self.assertIsNone(check_examples.documented_output(text, ["hello.py"]))

    def test_section_without_a_code_block_does_not_borrow_a_later_one(self):
        text = README.replace("```\nHello, World!\n```\n", "It prints a greeting.\n")
        self.assertIsNone(check_examples.documented_output(text, ["hello.py"]))

    def test_empty_block(self):
        text = README.replace("Hello, World!\n", "")
        self.assertEqual(check_examples.documented_output(text, ["hello.py"]), ("hello.py", ""))


class Normalise(unittest.TestCase):
    def test_ignores_line_endings_and_trailing_whitespace(self):
        self.assertEqual(
            check_examples.normalise("Hello  \r\nWorld\r\n\r\n\n"), check_examples.normalise("Hello\nWorld")
        )

    def test_keeps_leading_whitespace_and_inner_blank_lines(self):
        self.assertNotEqual(check_examples.normalise(" Hello"), check_examples.normalise("Hello"))
        self.assertNotEqual(check_examples.normalise("a\n\nb"), check_examples.normalise("a\nb"))


class FolderCheck(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.examples = self.root / "examples"
        self.folder = self.examples / "python"
        self.folder.mkdir(parents=True)
        patcher = mock.patch.object(check_examples, "EXAMPLES_DIR", self.examples)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def check(self, strict=False):
        report = check_examples.Report()
        output = io.StringIO()
        with redirect_stdout(output):
            check_examples.check_folder(self.folder, strict, report)
        return report, output.getvalue()

    def test_matching_example_passes(self):
        self.write("hello.py", 'print("Hello, World!")\n')
        self.write("README.md", README)
        report, output = self.check()
        self.assertEqual((report.errors, report.warnings), (0, 0), output)
        self.assertIn("Expected Output matches what hello.py prints", output)

    def test_different_output_fails(self):
        self.write("hello.py", 'print("Hello, planet!")\n')
        self.write("README.md", README)
        report, output = self.check()
        self.assertEqual(report.errors, 1, output)
        self.assertIn("Expected Output does not match what hello.py prints", output)

    def test_example_that_exits_with_an_error_fails(self):
        self.write("broken.py", "import sys\nprint('boom')\nsys.exit(3)\n")
        report, output = self.check()
        self.assertEqual(report.errors, 1, output)
        self.assertIn("failed with exit code 3", output)

    def test_example_waiting_for_input_fails_instead_of_hanging(self):
        self.write("ask.py", 'name = input("Name: ")\n')
        report, output = self.check()
        self.assertEqual(report.errors, 1, output)
        self.assertIn('add a comment with the text "check-examples: skip"', output)

    def test_ordinary_failure_does_not_suggest_opting_out(self):
        self.write("broken.py", "raise ValueError('boom')\n")
        report, output = self.check()
        self.assertEqual(report.errors, 1, output)
        self.assertNotIn("check-examples: skip", output)

    def test_example_can_opt_out(self):
        self.write("ask.py", '# Guessing game\n# check-examples: skip (needs keyboard input)\nname = input("Name: ")\n')
        report, output = self.check()
        self.assertEqual((report.errors, report.warnings), (0, 0), output)
        self.assertIn("the file asks to be skipped", output)

    def test_unknown_language_is_skipped_with_a_warning(self):
        self.write("hello.zzz", "hi\n")
        report, output = self.check(strict=True)
        self.assertEqual((report.errors, report.warnings), (0, 1), output)
        self.assertIn("no runner for '.zzz' files", output)

    def test_missing_tool_is_skipped_unless_strict(self):
        self.write("hello.js", "console.log('hi')\n")
        with mock.patch.object(check_examples, "tool_available", return_value=False):
            report, _ = self.check()
            self.assertEqual((report.errors, report.warnings), (0, 1))
            report, _ = self.check(strict=True)
            self.assertEqual((report.errors, report.warnings), (1, 0))

    def test_data_files_and_subfolders_are_not_run(self):
        self.write("notes.txt", "not a program\n")
        self.write("data.csv", "a,b\n")
        self.write("project/main.py", "raise SystemExit(1)\n")
        report, output = self.check()
        self.assertEqual((report.errors, report.warnings), (0, 0), output)
        self.assertIn("examples/python/project/: not checked", output)

    def test_files_ignored_by_git_are_left_alone(self):
        try:
            subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        (self.root / ".gitignore").write_text("*.out\nhello-world\n", encoding="utf-8")
        self.write("hello.py", 'print("hi")\n')
        self.write("program.out", "binary")
        self.write("hello-world", "binary")
        report, output = self.check(strict=True)
        self.assertEqual((report.errors, report.warnings), (0, 0), output)
        self.assertNotIn("program.out", output)
        self.assertNotIn("hello-world:", output)

    def test_folders_ignored_by_git_are_not_mentioned(self):
        try:
            subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        (self.root / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
        self.write("node_modules/pkg/index.js", "throw new Error()\n")
        self.write("project/main.py", "raise SystemExit(1)\n")
        report, output = self.check()
        self.assertEqual((report.errors, report.warnings), (0, 0), output)
        self.assertNotIn("node_modules", output)
        self.assertIn("examples/python/project/: not checked", output)

    def test_folder_can_be_given_by_name_or_by_path(self):
        self.assertEqual(check_examples.find_folder("python"), self.folder)
        self.assertEqual(check_examples.find_folder(str(self.folder) + "/"), self.folder)
        self.assertIsNone(check_examples.find_folder("cobol"))
        self.assertIsNone(check_examples.find_folder(str(self.root)))


if __name__ == "__main__":
    unittest.main()
