import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_links  # noqa: E402


class LinkCheckerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        patcher = mock.patch.object(check_links, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def problems(self, text, name="README.md"):
        path = self.write(name, text)
        return [message for _, message in check_links.check_file(path, {})]


class FileLinks(LinkCheckerTest):
    def test_existing_targets_pass(self):
        self.write("CONTRIBUTING.md", "# Guide\n")
        self.write("docs/pic.png")
        self.write("examples/my lang/README.md", "# x\n")
        text = (
            "[file](CONTRIBUTING.md) [folder](examples/) ![image](docs/pic.png)\n"
            "[encoded](examples/my%20lang/README.md) [angle](<examples/my lang/README.md>)\n"
            '[from root](/docs/pic.png) [title](CONTRIBUTING.md "a title") [query](CONTRIBUTING.md?plain=1)\n'
        )
        self.assertEqual(self.problems(text), [])

    def test_external_links_are_not_opened(self):
        text = "[site](https://example.com/missing.md) [mail](mailto:a@b.c) [proto](//example.com/x)\n"
        self.assertEqual(self.problems(text), [])

    def test_missing_file(self):
        self.assertEqual(
            self.problems("[gone](MISSING.md)\n"),
            ["link to 'MISSING.md': no such file or folder"],
        )

    def test_link_relative_to_the_file_it_is_in(self):
        self.write("README.md", "# Top\n")
        self.assertEqual(self.problems("[up](../../README.md)\n", name="examples/go/README.md"), [])
        self.assertEqual(len(self.problems("[up](README.md#nope)\n", name="examples/go/GUIDE.md")), 1)

    def test_wrong_case_is_reported_even_on_case_insensitive_disks(self):
        self.write("CONTRIBUTING.md", "# Guide\n")
        self.write("Docs/pic.png")
        self.assertEqual(
            self.problems("[guide](contributing.md)\n"),
            [
                "link to 'contributing.md': the name is spelled 'CONTRIBUTING.md' "
                "(upper and lower case must match)"
            ]
            if (self.root / "contributing.md").exists()
            else ["link to 'contributing.md': no such file or folder"],
        )
        self.assertEqual(len(self.problems("![pic](docs/pic.png)\n")), 1)

    def test_image_inside_a_link_is_checked(self):
        self.write("CONTRIBUTING.md", "# Guide\n")
        self.assertEqual(
            self.problems("[![badge](docs/badge.png)](CONTRIBUTING.md)\n"),
            ["link to 'docs/badge.png': no such file or folder"],
        )

    def test_reference_definitions_are_checked(self):
        self.write("CONTRIBUTING.md", "# Guide\n")
        text = "See the [guide][g] and [more][m].\n\n[g]: CONTRIBUTING.md\n[m]: MORE.md\n[web]: https://example.com\n"
        self.assertEqual(self.problems(text), ["link to 'MORE.md': no such file or folder"])

    def test_links_in_code_are_ignored(self):
        text = "`[inline](gone.md)`\n\n```markdown\n[fenced](gone.md)\n```\n\n~~~\n[tilde](gone.md)\n~~~\n"
        self.assertEqual(self.problems(text), [])

    def test_link_after_a_code_block_is_checked(self):
        text = "```\ncode\n```\n[after](gone.md)\n"
        self.assertEqual(self.problems(text), ["link to 'gone.md': no such file or folder"])


class HeadingAnchors(LinkCheckerTest):
    def test_github_anchor_names(self):
        text = (
            "# Title\n\n## 🚀 Getting Started\n## Setup\n## Setup\n## Code `style` & **more**\n"
            "## [Linked](https://example.com) heading\n## snake_case and dash-ed\n\n"
            "[a](#title) [b](#-getting-started) [c](#setup) [d](#setup-1) [e](#code-style--more)\n"
            "[f](#linked-heading) [g](#snake_case-and-dash-ed) [h](#Title)\n"
        )
        self.assertEqual(self.problems(text), [])

    def test_anchor_names_match_what_github_generates(self):
        # Taken from pages rendered by GitHub.
        for heading, anchor in [
            ("🚀 Getting Started", "-getting-started"),
            ("⚙️ How to Use", "\ufe0f-how-to-use"),
            ("1️⃣ The Infinite Loop of Hope", "1\ufe0f\u20e3-the-infinite-loop-of-hope"),
            ("3️⃣ The Magic Fix — (aka Restart)", "3\ufe0f\u20e3-the-magic-fix--aka-restart"),
            ('8️⃣ The "It Works on My Machine" Defense', "8\ufe0f\u20e3-the-it-works-on-my-machine-defense"),
            ("🔟 The Interview Loop", "-the-interview-loop"),
            ("Hilarious Computer Science & Engineering Memes", "hilarious-computer-science--engineering-memes"),
        ]:
            self.assertEqual(check_links.anchor_name(heading), anchor, heading)

    def test_emoji_heading_needs_the_leading_hyphen(self):
        self.assertEqual(
            self.problems("## 🚀 Getting Started\n\n[start](#getting-started)\n"),
            [
                "link to '#getting-started': no heading with that anchor "
                "(did you mean '#-getting-started'?)"
            ],
        )

    def test_anchor_in_another_file(self):
        self.write("CONTRIBUTING.md", "# Guide\n\n## Help\n")
        self.assertEqual(
            self.problems("[ok](CONTRIBUTING.md#help) [bad](CONTRIBUTING.md#nope)\n"),
            ["link to 'CONTRIBUTING.md#nope': no heading with that anchor"],
        )

    def test_headings_in_code_blocks_do_not_count(self):
        text = "```bash\n# Install\n```\n\n[x](#install)\n"
        self.assertEqual(len(self.problems(text)), 1)

    def test_html_anchors_count(self):
        text = '<a name="top"></a>\n<h2 id="Custom">Custom</h2>\n\n[top](#top) [custom](#custom)\n'
        self.assertEqual(self.problems(text), [])


if __name__ == "__main__":
    unittest.main()
