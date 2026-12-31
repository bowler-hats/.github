"""Tests of kit/without-versions.py on copies of the kit, public and private: what is left is a repository whose check
still fails when a job fails, and where nothing speaks of a version. Run: python3 -m unittest discover -s kit/tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
SCRIPT = os.path.join(KIT, "without-versions.py")


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def run_of(text):
    """The script of the last step of check.yml, one line in both forms of the kit."""
    return text.rsplit("        run: ", 1)[1].strip()


def tree(root):
    return {os.path.relpath(os.path.join(d, f), root): read(d, f) for d, _, files in os.walk(root) for f in files}


class WithoutVersions(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def copy(self, *over):
        for folder in ("template",) + over:
            shutil.copytree(os.path.join(KIT, folder), self.root, dirs_exist_ok=True)

    def go(self):
        return subprocess.run([sys.executable, SCRIPT, self.root], capture_output=True, text=True, timeout=30)

    def passes(self, **env):
        return subprocess.run(["bash", "-c", run_of(read(self.root, ".github/workflows/check.yml"))],
                              env=dict(os.environ, **env), capture_output=True, timeout=30).returncode == 0

    def nothing_left(self):
        out = self.go()
        self.assertEqual(out.returncode, 0, out.stderr)
        for path in (".changie.yaml", ".changes", "CHANGELOG.md", "tools/changie.sh", ".github/workflows/release.yml"):
            self.assertFalse(os.path.lexists(os.path.join(self.root, path)), path)
        check = read(self.root, ".github/workflows/check.yml")
        self.assertNotIn("version", check.replace("<its version tag>", ""))
        self.assertIn("workflows/common-check.yml@", check)
        self.assertIn("\n  tests:\n", check)
        self.assertNotIn("releases", read(self.root, "README.md"))
        self.assertRegex(read(self.root, "README.md"), "\n\n## (Before you start|À savoir)\n(.*\n)+## (Go further|Aller plus loin)\n")
        self.assertNotRegex(read(self.root, "README.md"), "Updates|Mises à jour")
        self.assertIn("\n- Versions: none.", read(self.root, "CLAUDE.md"))
        self.assertNotIn("changie.sh", read(self.root, "CLAUDE.md"))
        conf = subprocess.run(["bash", "-c", '. "$1"; echo "$NOT_DELIVERED|$PRET_REQUIRED"', "_",
                               os.path.join(self.root, "tools/pret.conf")], capture_output=True, text=True, timeout=30)
        self.assertEqual(conf.stdout.strip(), ".|check garde juge")
        self.assertNotIn("fragment", read(self.root, "tools/pret.conf"))
        if os.path.exists(os.path.join(self.root, "dev")):
            self.assertNotRegex(read(self.root, "dev/AVANCEMENT.md"), "changie|CHANGELOG|publication")
            self.assertIn("`tools/pret.sh`", read(self.root, "dev/AVANCEMENT.md"))
        with open(os.path.join(self.root, "README.md"), "a", encoding="utf-8") as f:
            f.write("\n**Updates**: the page reads itself again every hour.\n")  # written by hand: it stays
        before = tree(self.root)
        again = self.go()
        self.assertEqual((again.returncode, tree(self.root)), (0, before), again.stderr)

    def test_public_names_no_notes(self):
        """No companion without versions: CLAUDE.md, once its public form is chosen, sends no session to private notes."""
        for title in ("- Handover:", "- Handover (public repository):"):
            with self.subTest(title=title):
                self.copy()
                path = os.path.join(self.root, "CLAUDE.md")
                text = read(self.root, "CLAUDE.md").replace("- Handover (public repository):", title)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self.nothing_left()
                text = read(self.root, "CLAUDE.md")
                self.assertIn("\n- Handover: this repository has no notes of its own.", text)
                self.assertNotIn("outside this repository", text)
                self.assertIn("This repository is public: no personal data", text)

    def test_public(self):
        self.copy()
        self.nothing_left()
        self.assertIn("\n    needs: [common, tests]\n", read(self.root, ".github/workflows/check.yml"))
        self.assertTrue(self.passes(RESULTS=json.dumps(["success", "success"])))
        self.assertFalse(self.passes(RESULTS=json.dumps(["success", "skipped"])))

    def test_private(self):
        self.copy("private", "french")
        self.nothing_left()
        check = read(self.root, ".github/workflows/check.yml")
        self.assertIn("\n    needs: [runner, common, tests]\n", check)
        self.assertIn("\n          RESULTS: ${{ needs.common.result }} ${{ needs.tests.result }}\n", check)
        self.assertTrue(self.passes(RESULTS="success success"))
        self.assertFalse(self.passes(RESULTS="success skipped"))

    def refused(self, reason):
        before = tree(self.root)
        out = self.go()
        self.assertEqual(out.returncode, 1)
        self.assertIn(reason, out.stderr)
        self.assertEqual(tree(self.root), before)

    def test_refused_with_an_image(self):
        for kind in ("public", "private"):
            with self.subTest(kind=kind):
                self.copy(os.path.join("image", kind))
                self.refused("has versions")

    def test_refused_once_a_version_is_out(self):
        self.copy()
        with open(os.path.join(self.root, ".changes", "v1.0.0.md"), "w", encoding="utf-8") as f:
            f.write("## v1.0.0 (2026-01-01)\n")
        self.refused("already published")

    def test_refused_when_the_changelog_holds_a_version(self):
        self.copy()
        for title in ("## v2.0.0 (2026-01-01)", "## [1.2.3] - 2025-01-01", "## 0.1"):
            with open(os.path.join(self.root, "CHANGELOG.md"), "w", encoding="utf-8") as f:
                f.write("# Changelog\n\n%s\n\nText.\n" % title)
            self.refused("already published")

    def test_refused_when_the_readme_still_leads_to_the_releases(self):
        self.copy()
        with open(os.path.join(self.root, "README.md"), "a", encoding="utf-8") as f:
            f.write("Ce qui change : [versions](../../releases).\n")
        self.refused("README.md")

    def test_a_public_repository_has_no_backlog(self):
        self.copy()
        shutil.rmtree(os.path.join(self.root, "dev"))
        self.assertEqual(self.go().returncode, 0)

    def test_refused_when_a_file_is_not_the_kit_s(self):
        self.copy()
        path = os.path.join(self.root, "tools", "pret.conf")
        with open(path, "w", encoding="utf-8") as f:
            f.write("PRET_REQUIRED='check'\n")
        self.refused("NOT_DELIVERED")

    def test_usage(self):
        self.assertEqual(subprocess.run([sys.executable, SCRIPT], capture_output=True, timeout=30).returncode, 2)


if __name__ == "__main__":
    unittest.main()
