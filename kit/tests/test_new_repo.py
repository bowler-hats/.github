"""Tests of kit/new-repo.py on throwaway folders, against a copy of the kit tagged as published. No network.
Run: python3 -m unittest discover -s kit/tests"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
spec = importlib.util.spec_from_file_location("new_repo", os.path.join(ROOT, "kit", "new-repo.py"))
new_repo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new_repo)

PRIVATE = ("private", "--name", "thing", "--summary", "Un outil.")
PUBLIC = ("public", "--name", "thing", "--summary", "A tool.", "--speaks", "english", "--license", "MIT")
COMPANION = ("companion", "--name", "thing", "--product-version", "v0.1.0")
ANSWERS = [("<%s>" % m[1:-1], "written") for m in new_repo.LEFT]


def git(folder, *args):
    subprocess.run(["git", "-C", folder, "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                    "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args], check=True, capture_output=True)


class NewRepo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.top = tempfile.mkdtemp()
        cls.clone = os.path.join(cls.top, "clone")
        shutil.copytree(os.path.join(ROOT, "kit"), os.path.join(cls.clone, "kit"), ignore=shutil.ignore_patterns("tests", "__pycache__"))
        with open(os.path.join(cls.clone, "CHANGELOG.md"), "w") as f:
            f.write("# Changelog\n\n## v9.8.7 (2026-01-01)\nOne. Two.\n")
        git(cls.top, "init", "-q", cls.clone)
        git(cls.clone, "add", ".")
        git(cls.clone, "commit", "-qm", "kit")
        git(cls.clone, "tag", "v9.8.7")
        cls.commit = subprocess.run(["git", "-C", cls.clone, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.top)

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=self.top)

    def run_script(self, *args, clone=None):
        return subprocess.run([sys.executable, os.path.join(clone or self.clone, "kit", "new-repo.py"), *args], capture_output=True, text=True)

    def fill(self, args, *more):
        return self.run_script(args[0], self.dir, *args[1:], *more)

    def read(self, path):
        with open(os.path.join(self.dir, path), encoding="utf-8") as f:
            return f.read()

    def write(self, path, text):
        target = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(text)

    def tree(self):
        return {os.path.relpath(os.path.join(b, n), self.dir) for b, _, names in os.walk(self.dir) for n in names}

    def test_every_mark_of_the_kit_is_known(self):
        known = new_repo.FILLED | new_repo.LEFT | new_repo.KEPT
        for folder in ("template", "french", "guide", "private", "image", "companion", "licenses"):
            for base, _, names in os.walk(os.path.join(ROOT, "kit", folder)):
                for n in names:
                    path = os.path.join(base, n)
                    if os.path.relpath(path, os.path.join(ROOT, "kit", "template")) in new_repo.PROGRAMS:
                        continue
                    with open(path, encoding="utf-8") as f:
                        text = re.sub(r"(?m)^<!-- Public repository: keep .*-->$", "", f.read())
                    for mark in re.findall(r"<[^<>\n]+>", text):
                        self.assertIn(mark, known, path)
                        self.assertLessEqual(len(mark), 202, path)

    def test_each_form_leaves_nothing_unnamed(self):
        for args in (PRIVATE, PRIVATE + ("--image", "--guide"), PUBLIC, PUBLIC + ("--image", "--guide"), COMPANION):
            self.setUp()
            p = self.fill(args)
            self.assertEqual(p.returncode, 3, p.stderr)
            self.assertIn("to write: ", p.stdout)
            self.assertNotIn("to merge", p.stdout)
            for path in self.tree() - new_repo.PROGRAMS:
                text = self.read(path)
                for mark in new_repo.FILLED - {"<owner>"}:
                    self.assertNotIn(mark, text, path)
            for path in {line.split()[2].split(":")[0] for line in p.stdout.splitlines() if line.startswith("to write")}:
                text = self.read(path)
                for mark, answer in ANSWERS:
                    text = text.replace(mark, answer)
                self.write(path, text)
            p = self.run_script("--check", args[0], self.dir)
            self.assertEqual((p.returncode, p.stdout), (0, ""), args)

    def test_the_kit_is_pinned_at_its_published_version(self):
        self.fill(PRIVATE)
        pins = re.findall(r"uses: bowler-hats/\.github/\S+@(\S+) # (\S+)", self.read(".github/workflows/check.yml"))
        self.assertGreaterEqual(len(pins), 3)
        self.assertEqual(set(pins), {(self.commit, "v9.8.7")})

    def test_a_clone_ahead_of_its_version_gives_the_published_files(self):
        ahead = os.path.join(self.dir, "ahead")
        git(self.dir, "clone", "-q", self.clone, ahead)
        with open(os.path.join(ahead, "kit", "template", "renovate.json"), "w") as f:
            f.write("changed since\n")
        git(ahead, "commit", "-qam", "later")
        target = os.path.join(self.dir, "target")
        os.mkdir(target)
        p = self.run_script("private", target, *PRIVATE[1:], clone=ahead)
        self.assertEqual(p.returncode, 3, p.stderr)
        with open(os.path.join(target, "renovate.json")) as f:
            self.assertNotIn("changed since", f.read())
        git(ahead, "tag", "-d", "v9.8.7")
        p = self.run_script("private", target, *PRIVATE[1:], clone=ahead)
        self.assertEqual(p.returncode, 1)
        self.assertIn("git fetch", p.stderr)

    def test_private(self):
        self.fill(PRIVATE)
        text = self.read("CLAUDE.md")
        self.assertIn("Private repository: everything in French", text)
        for absent in ("Language case:", "This repository is public", "private notes repository", "<!-- Public"):
            self.assertNotIn(absent, text)
        self.assertIn("runner-choice.yml", self.read(".github/workflows/check.yml"))
        self.assertIn('PROJET="thing"', self.read("passation.conf"))
        self.assertRegex(self.read("dev/AVANCEMENT.md"), r"(?m)^À jour du \d\d/\d\d/\d{4}\.$")
        self.assertNotIn("LICENSE", self.tree())
        self.assertTrue(os.access(os.path.join(self.dir, "tools", "pret.sh"), os.X_OK))

    def test_public(self):
        self.fill(PUBLIC)
        text = self.read("CLAUDE.md")
        self.assertIn("\nLanguage case: international\n", text)
        self.assertIn("This repository is public", text)
        self.assertNotIn("dev/CONTEXTE.md", text)
        self.assertFalse([p for p in self.tree() if p.startswith("dev/") or p == "passation.conf"])
        self.assertNotIn("thing-dev", "".join(self.read(p) for p in self.tree()))
        self.assertNotIn("<", self.read("LICENSE"))
        self.assertRegex(self.read("LICENSE"), r"Copyright \(c\) \d{4} Bowler Hats")
        self.assertNotIn("runner-choice.yml", self.read(".github/workflows/check.yml"))

    def test_public_for_people_who_speak_french(self):
        self.fill(PUBLIC[:-3] + ("french", "--license", "none"))
        text = self.read("CLAUDE.md")
        self.assertIn("\nLanguage case: francophone\n", text)
        self.assertNotIn("`What:`", text)
        self.assertNotIn("LICENSE", self.tree())

    def test_the_readme_and_the_guide_speak_the_language_of_the_users(self):
        for args, readme, guide in ((PRIVATE, "## Pourquoi", "# Mode d'emploi"), (PUBLIC, "## Why it exists", "# User guide"),
                                    (PUBLIC[:-3] + ("french", "--license", "none"), "## Pourquoi", "# Mode d'emploi")):
            self.setUp()
            self.fill(args)
            self.assertIn("\n%s\n" % readme, self.read("README.md"))
            self.assertIn("\n**%s**\n" % args[4], self.read("README.md"))  # the summary is filled in both languages
            self.assertFalse([p for p in self.tree() if p.startswith("guide")], "a guide nobody asked for")
            p = self.fill(args, "--guide")
            self.assertEqual([p for p in self.tree() if p.startswith("guide")], ["guide/README.md"])
            public = args[0] == "public"  # only a public repository publishes the site of its guide, and links it
            self.assertEqual(".github/workflows/guide.yml" in self.tree(), public)
            if public:
                os.remove(os.path.join(self.dir, ".github/workflows/guide.yml"))
                missing = "to add: .github/workflows/guide.yml "
                self.assertIn(missing, self.run_script("--check", "public", self.dir).stdout)
                self.write(".github/workflows/site.yml", "      - uses: actions/deploy-pages@x\n")  # a site of its own
                self.assertNotIn(missing, self.run_script("--check", "public", self.dir).stdout)
            self.assertTrue(self.read("guide/README.md").startswith(guide + "\n"))
            self.setUp()  # a README already there is never rewritten: the link comes with a new one
            self.fill(args, "--guide")
            self.assertEqual("](https://bowler-hats.github.io/thing/)" in self.read("README.md"), public)
            self.assertIn("to write: guide/README.md:", p.stdout)
            self.write("guide/print.md", "# <A goal>\n")
            self.write("plugin/guide/print.md", "# <A goal>\n")  # a guide that lives in what is installed
            self.write("LICENSE", "Copyright (c) <year> <holder>\n")  # copied by hand
            p = self.run_script("--check", args[0], self.dir)
            for line in ("guide/print.md:1 <A goal>", "plugin/guide/print.md:1 <A goal>", "LICENSE:1 <holder>"):
                self.assertIn("to write: %s\n" % line, p.stdout)

    def test_another_license_is_asked_for(self):
        p = self.fill(PUBLIC[:-1] + ("other",))
        self.assertIn("to add: LICENSE", p.stdout)
        self.assertEqual(p.returncode, 3)

    def test_the_block_of_the_guard_is_untouched(self):
        with open(os.path.join(ROOT, "kit", "template", "CLAUDE.md"), encoding="utf-8") as f:
            block = f.read().partition("<!-- garde -->")[2]
        for args in (PRIVATE, PUBLIC):
            self.setUp()
            self.fill(args)
            self.assertEqual(self.read("CLAUDE.md").partition("<!-- garde -->")[2], block)

    def test_companion(self):
        self.fill(COMPANION)
        conf = self.read("passation.conf")
        self.assertIn('PROJET="thing-dev"', conf)
        self.assertIn('COMPAGNON_DE="bowler-hats/thing"', conf)
        for path in ("dev/CONTEXTE.md", "dev/AVANCEMENT.md"):
            self.assertRegex(self.read(path), r"(?m)^À jour de l'étiquette \*\*v0\.1\.0\*\* \(\d\d/\d\d/\d{4}\)\.$")
            self.assertIn("thing-dev", self.read(path))
        self.assertIn("repos/<owner>/<repo>/", self.read("CLAUDE.md"))
        self.assertFalse([p for p in self.tree() if p.startswith(".github/")])

    def test_an_existing_project_loses_nothing(self):
        self.write("README.md", "# thing\n\nMine.\n\nAll of it.\n")
        self.write("src/main.py", "print(1)\n")
        self.write(".gitignore", "secret\n")
        p = self.fill(PRIVATE)
        self.assertEqual(p.returncode, 3)
        self.assertIn("to merge: README.md\n", p.stdout)
        self.assertIn("to merge: .gitignore\n", p.stdout)
        self.assertEqual(self.read("README.md"), "# thing\n\nMine.\n\nAll of it.\n")
        self.assertEqual(self.read(".gitignore"), "secret\n")
        self.assertIn("dev/CONTEXTE.md", self.tree())

    def test_the_readme_of_a_new_repository_gives_way(self):
        for args, text in ((PRIVATE, "# thing\nUn outil.\n"), (PRIVATE, "# thing\n"),
                           (COMPANION + ("--summary", "Notes."), "# thing-dev\nNotes.\n")):
            self.setUp()
            self.write("README.md", text)
            p = self.fill(args)
            self.assertNotIn("to merge", p.stdout, text)
            self.assertNotEqual(self.read("README.md"), text)

    def test_a_readme_someone_wrote_stays(self):
        for text in ("# thing\nMine.\n", "# other\nUn outil.\n", "# thing\nUn outil.\nMore.\n", ""):
            self.setUp()
            self.write("README.md", text)
            p = self.fill(PRIVATE)
            self.assertIn("to merge: README.md\n", p.stdout, text)
            self.assertEqual(self.read("README.md"), text)

    def finish(self):
        """Writes what is left, everywhere."""
        for path in self.tree() - new_repo.PROGRAMS:
            text = self.read(path)
            for mark, answer in ANSWERS:
                text = text.replace(mark, answer)
            self.write(path, text)

    def test_check_sees_what_a_merge_forgot(self):
        self.fill(PRIVATE)
        self.finish()
        self.assertEqual(self.run_script("--check", "private", self.dir).returncode, 0)
        block = self.read("CLAUDE.md").partition("<!-- garde -->")
        for path, text, said in (
                ("CLAUDE.md", "# Notes\n", "to merge: CLAUDE.md lacks the block of the guard"),
                ("CLAUDE.md", block[0] + block[1] + block[2].replace("never", "rarely"), "to merge: CLAUDE.md lacks"),
                ("CLAUDE.md", block[0] + "<year>\n" + block[1] + block[2], "to write: CLAUDE.md:"),
                (".gitignore", "secret\n", "to merge: .gitignore lacks "),
                (".npmrc", "", "to merge: .npmrc lacks "),
                (".github/workflows/check.yml", "name: Check\n", "does not call the common check"),
                (".github/workflows/check.yml", self.read(".github/workflows/check.yml").replace("version-check.yml", "x.yml"), "does not call the version check"),
                (".claude/settings.json", "{}\n", "to merge: .claude/settings.json lacks a setting"),
                ("renovate.json", "not json", "to merge: renovate.json lacks a setting"),
                ("tools/pret.sh", "exit 0\n", "to merge: tools/pret.sh"),
                ("renovate.json", None, "to add: renovate.json"),
                ("passation.conf", None, "to add: passation.conf")):
            before = self.read(path)
            if text is None:
                os.remove(os.path.join(self.dir, path))
            else:
                self.write(path, text)
            p = self.run_script("--check", "private", self.dir)
            self.assertEqual(p.returncode, 3, path)
            self.assertIn(said, p.stdout)
            self.write(path, before)
        self.assertEqual(self.run_script("--check", "private", self.dir).returncode, 0)

    def test_check_keeps_what_is_private_out_of_a_public_repository(self):
        self.fill(PUBLIC + ("--image",))
        self.finish()
        self.write("dev/tests/README.md", "How to run\n")
        self.write("dev/registre.js", "code\n")  # a folder named dev may hold code
        self.write("LICENSE", "Copyright (C) <year>  <name of author>\n")  # how the text of the AGPL ends
        self.assertEqual(self.run_script("--check", "public", self.dir).stdout, "")
        for path, text, said in (("dev/CONTEXTE.md", "secret\n", "to remove: dev/CONTEXTE.md "), ("dev/studies/x/Plan.md", "secret\n", "to remove: dev/studies/x/Plan.md "),
                                 ("passation.conf", "x\n", "to remove: passation.conf "),
                                 (".github/workflows/scan.yml", "x/runner-choice.yml@y\n", "scan.yml is a private repository's")):
            self.write(path, text)
            p = self.run_script("--check", "public", self.dir)
            self.assertEqual(p.returncode, 3, path)
            self.assertIn(said, p.stdout)
        os.remove(os.path.join(self.dir, ".github/workflows/scan.yml"))
        self.assertIn("to add: .github/workflows/scan.yml", self.run_script("--check", "public", self.dir).stdout)

    def test_a_repository_without_versions_lacks_nothing(self):
        for args in (PRIVATE, PUBLIC):
            self.setUp()
            self.fill(args)
            self.finish()
            subprocess.run([sys.executable, os.path.join(self.clone, "kit", "without-versions.py"), self.dir], check=True, capture_output=True)
            p = self.run_script("--check", args[0], self.dir)
            self.assertEqual((p.returncode, p.stdout), (0, ""), args)
            self.assertFalse(os.path.exists(os.path.join(self.dir, "CHANGELOG.md")))

    def test_a_repository_that_says_it_has_no_versions_and_keeps_them(self):
        self.fill(PUBLIC + ("--image",))
        self.finish()
        self.write("tools/pret.conf", "NOT_DELIVERED='.'\n")
        said = self.run_script("--check", "public", self.dir).stdout
        for x in ("to remove: CHANGELOG.md ", "to remove: .changes ", "to remove: tools/changie.sh ", "to remove: .github/workflows/release.yml ",
                  "version-check.yml is called", "image.yml is called"):
            self.assertIn(x, said)

    def test_check_raises_nothing_false_on_an_older_repository(self):
        self.fill(PUBLIC)
        self.finish()
        self.write("dev/tests/node_modules/x/CHANGELOG.md", "x\n")
        self.write(".github/workflows/ci.yml", "# Never a self-hosted runner here\n" + self.read(".github/workflows/check.yml"))
        os.remove(os.path.join(self.dir, ".github/workflows/check.yml"))
        self.assertEqual(self.run_script("--check", "public", self.dir).stdout, "")

    def test_the_instructions_of_a_private_repository_are_seen_in_a_public_one(self):
        self.fill(PRIVATE)
        self.finish()
        p = self.run_script("--check", "public", self.dir)
        for said in ("CLAUDE.md is not a public repository's", "to remove: dev/CONTEXTE.md ", "to remove: passation.conf ", "check.yml is a private repository's"):
            self.assertIn(said, p.stdout)

    def test_a_folder_in_the_place_of_a_file_stops_everything(self):
        os.makedirs(os.path.join(self.dir, "renovate.json"))
        p = self.fill(PRIVATE)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(self.tree(), set())

    def test_a_merge_alone_is_still_something_left(self):
        self.fill(PRIVATE)
        self.finish()
        self.write("renovate.json", "{}\n")
        p = self.fill(PRIVATE)
        self.assertEqual(p.returncode, 3)
        self.assertNotIn("to write", p.stdout)
        self.assertIn("to merge: renovate.json", p.stdout)

    def test_a_link_in_the_place_of_a_file_is_not_followed(self):
        for target in ("nowhere", "real.md"):
            self.setUp()
            self.write("real.md", "mine\n")
            os.symlink(target, os.path.join(self.dir, "CLAUDE.md"))
            p = self.fill(PRIVATE)
            self.assertEqual((p.returncode, p.stderr), (3, ""))
            self.assertIn("to merge: CLAUDE.md\n", p.stdout)
            self.assertEqual(self.read("real.md"), "mine\n")
            self.assertFalse(os.path.exists(os.path.join(self.dir, "nowhere")))

    def test_an_image_takes_its_own_files_and_name(self):
        for args in (PRIVATE, PUBLIC):
            self.setUp()
            self.fill((args[0], "--name", "Thing") + args[3:] + ("--image",))
            folder = os.path.join(ROOT, "kit", "image", args[0])
            for base, _, names in os.walk(folder):
                for n in names:
                    path = os.path.relpath(os.path.join(base, n), folder)
                    with open(os.path.join(base, n), encoding="utf-8") as f:
                        ours = f.read()
                    want = ours.replace("<image name>", "thing").replace("<owner>", "bowler-hats")
                    want = want.replace("<commit of bowler-hats/.github>", self.commit).replace("<its version tag>", "v9.8.7")
                    self.assertEqual(self.read(path), want.replace("<repository name>", "Thing"), path)

    def test_twice_changes_nothing(self):
        self.fill(PRIVATE)
        before = {p: self.read(p) for p in self.tree()}
        self.assertNotIn("to merge", self.fill(PRIVATE).stdout)
        self.assertEqual({p: self.read(p) for p in self.tree()}, before)

    def test_a_link_on_the_way_stops_everything(self):
        elsewhere = tempfile.mkdtemp(dir=self.top)
        os.symlink(elsewhere, os.path.join(self.dir, "tools"))
        p = self.fill(PRIVATE)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(os.listdir(elsewhere), [])
        self.assertNotIn("CLAUDE.md", self.tree())

    def test_usage(self):
        for args in ((), ("--check", self.dir), ("--check", "private", self.dir, "--name", "x"), ("private",), ("private", self.dir), ("private", self.dir, "--name", "x"),
                     ("private", self.dir, "--name", "a/b", "--summary", "s"),
                     ("private", self.dir, "--name", "x", "--summary", "a <hole>"),
                     ("private", self.dir, *PRIVATE[1:], "--license", "MIT"),
                     ("public", self.dir, "--name", "x", "--summary", "s"),
                     ("public", self.dir, "--name", "x", "--summary", "s", "--speaks", "french"),
                     ("companion", self.dir, "--name", "x"),
                     ("companion", self.dir, "--name", "x-dev", "--product-version", "v1.0.0"),
                     ("companion", self.dir, *COMPANION[1:], "--image"),
                     ("companion", self.dir, *COMPANION[1:], "--guide"), ("--check", "private", self.dir, "--guide")):
            self.assertEqual(self.run_script(*args).returncode, 2, args)
        self.assertEqual(self.tree(), set())
        self.assertEqual(self.run_script("private", self.dir + "/none", *PRIVATE[1:]).returncode, 1)
        self.assertEqual(self.run_script("--check", "private", self.dir).returncode, 1)


if __name__ == "__main__":
    unittest.main()
