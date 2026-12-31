"""Tests of the readability of pages (release/readable.py), against small repositories made here."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, os.pardir, "readable.py")
spec = importlib.util.spec_from_file_location("readable", SCRIPT)
readable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readable)
LONG, SHORT = "word " * 81, "word " * 80
DENSE = "word " * 91   # past what a correction may add
CELL = "| a | " + "word " * 41 + "|"


class Blocks(unittest.TestCase):
    def dense(self, text):
        return [(line, kind, n) for line, kind, n in readable.dense(readable.blocks(text)[0])]

    def test_paragraph_and_cell_limits(self):
        self.assertEqual(self.dense(f"# T\n\n{SHORT}\n\n{LONG}\n"), [(5, "paragraph", 81)])
        self.assertEqual(self.dense(f"| a | b |\n|---|---|\n{CELL}\n"), [(3, "cell", 41)])

    def test_a_paragraph_on_several_lines_is_one_block(self):
        self.assertEqual(self.dense("\n".join(["word " * 30] * 3)), [(1, "paragraph", 90)])

    def test_what_separates_blocks(self):
        half = "word " * 50
        for between in ("\n\n", "\n- ", "\n  1. ", "\n## Title\n", "\n>\n> ", "\n***\n", "\n___\n", "<br>", "</p><p>", "\n```\ncode\n```\n"):
            self.assertEqual(self.dense(f"> {half}{between}{half}"), [], between)

    def test_what_is_not_prose(self):
        for text in (f"```\n{LONG}\n```", f"- x\n  ~~~sh\n  {LONG}\n  ~~~", f"<!-- {LONG} -->", f"---\ntitle: {LONG}\n---\n",
                     "[a](https://example.com/" + "a-b/" * 90 + ")", ": ; - | " * 90, "https://example.com/" + "a-b/" * 90,
                     f"[a]: https://example.com/ '{LONG}'", f"    {LONG}", f"- a\n\n      {LONG}", f"<pre>\n{LONG}\n</pre>", f"<pre>{LONG}</pre>",
                     f"<svg>\n{LONG}\n</svg>", f"$$\n{LONG}\n$$", f"[![{SHORT}](a.svg)]({'a/' * 90})"):
            self.assertEqual(self.dense(text), [], text[:20])
        self.assertEqual(len(self.dense(f"```\ncode\n```\n{LONG}")), 1)   # a closed fence does not hide what follows
        self.assertEqual(len(self.dense(f"````\n```\n````\n{LONG}")), 1)

    def test_nothing_hides_the_prose_that_follows(self):
        for before in ("`<!--` and `-->`", "`<!--`\n\n-->", "<!-- a --> b <!-- c\nd -->", "> ```\n> code\n", "    ```\n", "<pre>a</pre>",
                       "<svg>\n</svg>", "$$a$$", "Write `<svg>` here.", "`<script>`, `<style>`, `<pre>`", "`$$`", "It costs $$ here", "<svg> never closed", "$$",
                       "`<svg>`\n\n`</svg>`", "- a\n  - b\n    - c\n", "---", "| a |\n|---|\n", "a | b\n---|---\nc | d\n"):
            for eol in ("\n", "\r\n"):
                self.assertEqual(len(self.dense(f"{before}\n\n{LONG}\n".replace("\n", eol))), 1, before)
        for text in (f"Takes < 10 min {LONG} a -> b", f"[^1]: {LONG}", f"# {LONG}", f"- a\n  - b\n    - {LONG}", f"- a\n\n  {LONG}", f"1. a\n\n   {LONG}"):
            self.assertEqual(len(self.dense(text)), 1, text[:20])

    def test_tables(self):
        rows = "word word | word word word word word word\n" * 12
        self.assertEqual(self.dense(f"Name | Role\n--- | ---\n{rows}"), [])
        self.assertEqual(self.dense(f"Name | Role\n--- | ---\na | {'word ' * 41}\n"), [(3, "cell", 41)])
        self.assertEqual(self.dense("| a | " + "word " * 30 + "\\| " + "word " * 11 + "|"), [(1, "cell", 41)])   # an escaped bar is text
        self.assertEqual(self.dense(f"<table><tr>\n<td>a</td>\n<td>{'word ' * 41}</td>\n</tr></table>\n\n{SHORT}"), [(3, "cell", 41)])

    def test_a_hostile_page_takes_no_time(self):
        start = time.monotonic()
        for piece in ("<!--", "![", "`", "[", "<", "<td", "$$", "|", "> ", "- ", "](", "((", "<pre "):
            readable.blocks(piece * 50000)
        self.assertLess(time.monotonic() - start, 20)

    def test_pictures(self):
        for text, shown in (("![a](b.svg)", True), ('<img src="a">', True), ("```mermaid\ngraph\n```", True), ("```\n![a](b)\n```", False)):
            self.assertEqual(readable.blocks(text)[1], shown, text)


class Scope(unittest.TestCase):
    def test_pages_and_the_rest(self):
        for path in ("README.md", "GUIDE.md", "guide/dev/a.md", "docs/tests/a.mdx", "docs/commands/index.md", "deploy/VPN.md", "Fiches/x.MD", "README.markdown"):
            self.assertTrue(readable.is_page(path), path)
        for path in ("CLAUDE.md", "deploy/CHANGELOG-ancien.md", "LICENSE.md", "dev/a.md", "tests/README.md", "kit/template/README.md",
                     ".claude/rules/a.md", "garde/claude-block.md", "regles/depots.md", "docs/a.html", "a.txt",
                     "kit/french/README.md", "skills/x/README.md", "skills-hors-plugin/a.md"):
            self.assertFalse(readable.is_page(path), path)


class PullRequest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        self.git("init", "-q", "-b", "main")
        self.commit({"README.md": "Hello.\n", "docs/old.md": f"{LONG}\n\n{LONG}\n\nend\n", "code.py": "1\n"})

    def git(self, *args):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        subprocess.run(["git", "-C", self.dir, "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null", *args],
                       check=True, env=env, stdout=subprocess.DEVNULL)

    def commit(self, files):
        for path, text in files.items():
            full = os.path.join(self.dir, path)
            if text is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def run_it(self, base="HEAD^1"):
        summary = os.path.join(self.dir, ".git", "summary")
        r = subprocess.run([sys.executable, "-I", SCRIPT, "--target", self.dir, "--base", base, "--summary", summary],
                           text=True, capture_output=True)
        self.assertEqual(r.stderr, "")
        with open(summary, encoding="utf-8") as f:
            return r.returncode, r.stdout, f.read()

    def test_a_new_dense_page_is_refused_with_its_place(self):
        self.commit({"docs/new.md": f"# T\n\n{DENSE}\n"})
        code, log, summary = self.run_it()
        self.assertEqual(code, 1)
        self.assertIn("::error::Page too dense: docs/new.md, line 3, paragraph of 91 words (80 at most). Cut it", log)
        self.assertIn("docs/new.md, line 3", summary)
        self.assertNotIn("docs/old.md, line", log)

    def test_a_dense_block_cannot_swell(self):
        """What the number of dense blocks alone let through: one that grows, several made one beside a new one."""
        self.commit({"docs/old.md": f"{LONG}\n\n{'word ' * 3000}\n\nend\n"})
        code, log, _ = self.run_it()
        self.assertEqual((code, log.count("::error::")), (1, 1))
        self.assertIn("paragraph of 3000 words", log)
        self.commit({"docs/old.md": "\n\n".join(["word " * 300] * 3)})
        self.commit({"docs/old.md": "word " * 900, "docs/new.md": "word " * 200})
        self.assertEqual(self.run_it()[0], 1)

    def test_the_margin_of_a_correction(self):
        for more, code in ((40, 0), (41, 1)):
            self.commit({"docs/old.md": f"{LONG}{'word ' * more}\n\n{LONG}\n"})
            self.assertEqual(self.run_it("HEAD^1")[0], code, more)
            self.commit({"docs/old.md": f"{LONG}\n\n{LONG}\n"})

    def test_a_dense_page_cannot_grow(self):
        self.commit({"docs/old.md": f"{LONG}\n\n{LONG}\n\n{DENSE}\n\nend\n"})
        code, log, _ = self.run_it()
        self.assertEqual(code, 1)
        self.assertEqual(log.count("::error::"), 1)

    def test_a_page_cannot_swell_while_another_gets_lighter(self):
        self.commit({"docs/old.md": "word " * 400, "README.md": "word " * 100})
        self.commit({"docs/old.md": "word " * 80, "README.md": "word " * 141})
        code, log, _ = self.run_it()
        self.assertEqual((code, log.count("::error::")), (1, 1))
        self.assertIn("README.md, line 1, paragraph of 141 words", log)
        self.commit({"docs/old.md": "word " * 400, "README.md": "Hello.\n"})
        self.commit({"docs/old.md": "short\n", "README.md": "word " * 400})   # moved as it was
        self.assertEqual(self.run_it()[0], 0)

    def test_a_page_put_into_another_passes_when_the_whole_is_lighter(self):
        self.commit({"docs/old.md": "\n\n".join(["word " * 200] * 4)})
        self.commit({"docs/old.md": None, "README.md": "\n\n".join(["word " * 150] * 4)})
        self.assertEqual(self.run_it()[0], 0)

    def test_a_page_renamed_names_only_what_changed(self):
        self.commit({"docs/old.md": "\n\n".join("word " * n for n in range(100, 120))})
        self.commit({"docs/old.md": None, "docs/new.md": "\n\n".join("word " * n for n in [*range(100, 119), 200])})
        code, log, _ = self.run_it()
        self.assertEqual((code, log.count("::error::")), (1, 1))

    def test_cutting_a_block_passes_even_into_two_dense_ones(self):
        self.commit({"docs/old.md": "word " * 300})
        self.commit({"docs/old.md": f"{'word ' * 150}\n\n{'word ' * 150}"})
        self.assertEqual(self.run_it()[0], 0)

    def test_what_passes(self):
        for name, files in {
            "code alone": {"code.py": "2\n"},
            "a correction in a dense page": {"docs/old.md": f"{LONG} fixed\n\n{LONG}\n\nend\n"},
            "a word more in a block at the limit": {"docs/edge.md": SHORT},
            "that word": {"docs/edge.md": SHORT + "more"},
            "a dense page cut in two": {"docs/old.md": f"{LONG}\n", "docs/second.md": f"{LONG}\n"},
            "a dense page renamed": {"docs/old.md": None, "docs/second.md": None, "docs/moved.md": f"{LONG}\n\n{LONG}\n"},
            "a page deleted": {"docs/moved.md": None},
            "maintainers' notes": {"dev/notes.md": LONG},
        }.items():
            self.commit(files)
            self.assertEqual(self.run_it()[0], 0, name)

    def test_the_base_is_where_the_branch_left(self):
        self.git("checkout", "-q", "-b", "work")
        self.commit({"code.py": "2\n"})
        self.git("checkout", "-q", "main")
        self.commit({"docs/old.md": "short\n"})
        self.git("checkout", "-q", "work")
        self.assertEqual(self.run_it("main")[0], 0)

    def test_notes_that_become_a_page_are_read(self):
        self.commit({"dev/notes.md": LONG})
        self.commit({"dev/notes.md": None, "docs/notes.md": DENSE})
        self.assertEqual(self.run_it()[0], 1)

    def test_a_merge_answers_for_its_own_change(self):
        self.git("checkout", "-q", "-b", "work")
        self.commit({"code.py": "2\n"})
        self.git("checkout", "-q", "main")
        self.commit({"docs/dense.md": LONG})
        self.git("merge", "-q", "--no-ff", "-m", "m", "work")
        self.assertEqual(self.run_it()[0], 0)

    def test_without_a_base_it_tells_and_passes(self):
        self.commit({"docs/new.md": LONG, "docs/shown.html": "x"})
        code, log, summary = self.run_it("")
        self.assertEqual(code, 0)
        self.assertIn("| docs/old.md | 2 |", summary)
        self.assertIn("shown.html", summary)
        self.assertNotIn("::error::", log)

    def test_a_file_name_gives_no_command_and_a_link_is_not_read(self):
        self.commit({"docs/a\n::set-output name=x::y ##[error].md": DENSE})
        os.symlink("/etc/passwd", os.path.join(self.dir, "docs", "link.md"))
        self.git("add", "-A")
        self.git("commit", "-q", "--amend", "-m", "x")
        code, log, _ = self.run_it()
        self.assertEqual(code, 1)
        self.assertNotIn("::x", log.replace("::error::", ""))
        self.assertEqual(readable.plain("a::b##[c]\n`<|>"), "a?b??c??????")
        self.assertIsNone(readable.Repo(self.dir).files("HEAD").get("docs/link.md"))
        self.assertFalse([l for l in log.split("\n") if l.lstrip().startswith("::") and not l.startswith("::error::Page")])
        self.assertNotIn("##[", log)
        self.assertNotIn("link.md", log)


if __name__ == "__main__":
    unittest.main()
