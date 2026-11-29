import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from check_contributors import check  # noqa: E402

HEADER = "# Contributors\n\n## Format\n```markdown\n### [Your Name](Your GitHub Profile URL)\n```\n\n## Our Amazing Contributors\n\n"
FOOTER = "\n---\n\n*Add your name above this line! We can't wait to meet you!*\n\n## Statistics\n"


def run(body, header=HEADER, footer=FOOTER):
    entries, problems = check(header + body + footer)
    return entries, [message for _, message in problems]


class ValidEntries(unittest.TestCase):
    def test_full_entry(self):
        entries, problems = run(
            "### [Ada Lovelace](https://github.com/ada)\n"
            "- **Fun Fact**: I wrote the first program!\n"
            "- **Favorite Programming Language**: Python\n"
            "- **Location**: London\n"
            "- **First Contribution Date**: 2025-10-01\n"
        )
        self.assertEqual((entries, problems), (1, []))

    def test_name_only_entries_separated_by_rules(self):
        entries, problems = run(
            "### [Ada](https://github.com/ada)\n\n---\n\n### [Grace Hopper](https://github.com/grace-h/)\n"
        )
        self.assertEqual((entries, problems), (2, []))

    def test_other_ways_to_write_a_working_entry(self):
        entries, problems = run(
            "### [Ada](http://www.github.com/ada)\n"
            "* **Fun Fact**: asterisk bullets work too\n"
            "+ **Location**: so do plus signs\n"
            "- A plain list item without a label\n"
        )
        self.assertEqual((entries, problems), (1, []))

    def test_html_comments_are_ignored(self):
        entries, problems = run(
            "<!-- Add yourself below, newest last -->\n"
            "### [Ada](https://github.com/ada)\n"
            "<!--\nA longer note\nover several lines\n-->\n"
            "- **Fun Fact**: hi\n"
        )
        self.assertEqual((entries, problems), (1, []))

    def test_template_in_the_format_section_is_ignored(self):
        entries, problems = run("")
        self.assertEqual((entries, problems), (0, []))

    def test_line_numbers_point_at_the_problem(self):
        _, problems = check(HEADER + "### [Ada](https://github.com/ada)\nhello\n" + FOOTER)
        self.assertEqual([number for number, _ in problems], [HEADER.count("\n") + 2])


class BrokenHeadings(unittest.TestCase):
    def test_wrong_number_of_hashes(self):
        _, problems = run("## [Ada](https://github.com/ada)\n")
        self.assertEqual(problems, ["start the heading with exactly three # characters"])

    def test_indented_heading(self):
        _, problems = run("  ### [Ada](https://github.com/ada)\n")
        self.assertEqual(problems, ["remove the spaces in front of the heading"])

    def test_broken_link_syntax(self):
        _, problems = run("### [Ada][(https://github.com/ada)]\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("this heading is not written like", problems[0])

    def test_link_that_is_not_a_profile(self):
        _, problems = run("### [Ada](https://example.com/ada)\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("is not a GitHub profile link", problems[0])

    def test_link_to_a_repository_is_not_a_profile(self):
        _, problems = run("### [Ada](https://github.com/ada/project)\n")
        self.assertIn("is not a GitHub profile link", problems[0])


class LeftoverTemplateText(unittest.TestCase):
    def test_placeholder_name_and_link(self):
        _, problems = run("### [Your Name](https://github.com/yourusername)\n")
        self.assertEqual(
            problems,
            [
                'replace "Your Name" with your own name',
                "replace the example profile link with your own",
            ],
        )

    def test_placeholder_detail(self):
        _, problems = run(
            "### [Ada](https://github.com/ada)\n- **Location**: Your city/country (optional)\n"
        )
        self.assertEqual(len(problems), 1)
        self.assertIn('"Location" still has the template text', problems[0])

    def test_empty_detail(self):
        _, problems = run("### [Ada](https://github.com/ada)\n- **Fun Fact**:\n")
        self.assertEqual(problems, ['"Fun Fact" is empty; fill it in or delete the line'])


class MisplacedText(unittest.TestCase):
    def test_stray_text(self):
        entries, problems = run(
            "### [Ada](https://github.com/ada)\nadd: Ada to contributors list\n"
        )
        self.assertEqual(entries, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn("this line is not part of an entry", problems[0])

    def test_list_item_without_a_space_is_stray_text(self):
        _, problems = run("### [Ada](https://github.com/ada)\n-**Fun Fact**: no space after the dash\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("this line is not part of an entry", problems[0])

    def test_detail_without_a_heading(self):
        _, problems = run("- **Fun Fact**: I hate notifications!\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("needs a heading above it", problems[0])

    def test_detail_after_a_rule_needs_its_own_heading(self):
        _, problems = run(
            "### [Ada](https://github.com/ada)\n\n---\n\n- **Fun Fact**: I hate notifications!\n"
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("needs a heading above it", problems[0])

    def test_duplicate_profile(self):
        _, problems = check(
            HEADER + "### [Ada](https://github.com/ada)\n\n### [Ada L](https://github.com/ADA)\n" + FOOTER
        )
        first_line = HEADER.count("\n") + 1
        self.assertEqual(
            problems,
            [(first_line + 2, f"this GitHub profile is already listed on line {first_line}")],
        )

    def test_entry_below_the_marker(self):
        _, problems = run("", footer=FOOTER + "\n### [Ada](https://github.com/ada)\n")
        self.assertEqual(
            problems, ['move this entry above the "Add your name above this line!" line']
        )

    def test_code_indented_line(self):
        _, problems = run("### [Ada](https://github.com/ada)\n    - **Fun Fact**: hi\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("Markdown shows it as code", problems[0])


class MissingStructure(unittest.TestCase):
    def test_missing_marker(self):
        entries, problems = run(
            "### [Ada](https://github.com/ada)\n", footer="\n## Statistics\n\n- **Total**: 1\n"
        )
        self.assertEqual(entries, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn("line is missing", problems[0])

    def test_missing_section(self):
        entries, problems = check("# Contributors\n\n### [Ada](https://github.com/ada)\n")
        self.assertEqual(entries, 0)
        self.assertEqual(len(problems), 1)
        self.assertIn("heading is missing", problems[0][1])


if __name__ == "__main__":
    unittest.main()
