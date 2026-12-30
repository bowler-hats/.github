"""The kit's private companion of a public product (kit/companion/): its files, its keys, and the template files it
reuses. No network."""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.join(HERE, "..")


def read(*parts):
    with open(os.path.join(KIT, *parts), encoding="utf-8") as f:
        return f.read()


class Companion(unittest.TestCase):
    def test_files(self):
        for name in ("CLAUDE.md", "README.md", "passation.conf", ".gitignore", "renovate.json"):
            self.assertTrue(os.path.isfile(os.path.join(KIT, "companion", name)), name)
        for name in ("CONTEXTE.md", "AVANCEMENT.md", "AVANCEMENT-clos.md"):
            self.assertTrue(os.path.isfile(os.path.join(KIT, "template", "dev", name)), "template/dev/" + name)

    def test_keys(self):
        conf = read("companion", "passation.conf")
        for key in ("COMPAGNON_DE", "PRODUITS", "CONTEXTE", "AVANCEMENT", "ARCHIVE_AVANCEMENT"):
            self.assertRegex(conf, r"(?m)^%s=" % key)
        self.assertIn('COMPAGNON_DE="<owner>/<nom du produit>"', conf)
        self.assertIn('PRODUITS="<owner>/<nom du produit>"', conf)

    def test_no_copy_of_template_dev(self):
        self.assertFalse(os.path.exists(os.path.join(KIT, "companion", "dev")))

    def test_header_told(self):
        # under COMPAGNON_DE, passation.sh fails unless context and backlog announce the product's version
        motif = re.search(r"(?m)^CONTEXTE_MOTIF='(.*)'$", read("companion", "passation.conf")).group(1)
        header = motif.replace("%s", "vX.Y.Z")
        self.assertIn(header, read("README.md"))
        self.assertIn(header, read("companion", "CLAUDE.md"))

    def test_same_renovate_as_the_template(self):
        self.assertEqual(read("companion", "renovate.json"), read("template", "renovate.json"))

    def test_no_guard_block(self):
        self.assertNotIn("<!-- garde -->", read("companion", "CLAUDE.md"))

    def test_tools_ignored(self):
        self.assertIn("dev/outils/", read("companion", ".gitignore").splitlines())

    def test_template_public_variant(self):
        text = read("template", "CLAUDE.md")
        self.assertIn("- Handover (public repository):", text)
        self.assertIn("- Handover (private repository):", text)
        public = re.search(r"(?m)^- Handover \(public repository\):.*$", text).group(0)
        self.assertNotIn("dev/", public)

    def test_readme_section(self):
        self.assertIn("## Public product", read("README.md"))


if __name__ == "__main__":
    unittest.main()
