"""Tests of kit/template/tools/changie.sh with a fake changie in its cache (nothing is downloaded)."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WRAPPER = os.path.join(HERE, "..", "template", "tools", "changie.sh")


class Changie(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.makedirs(os.path.join(self.tmp, "work", ".changes", "unreleased"))
        subprocess.run(["git", "init", "-q", os.path.join(self.tmp, "work")], check=True)
        with open(WRAPPER) as f:
            text = f.read()
        version = re.search(r"(?m)^VERSION=(.+)$", text).group(1)
        for platform in re.findall(r"platform=(\w+)", text):
            d = os.path.join(self.tmp, "cache", "changie", "%s-%s" % (version, platform))
            os.makedirs(d)
            with open(os.path.join(d, "changie"), "w") as f:  # as changie does: its name stops at the second
                f.write('#!/bin/sh\n[ "$1" = new ] || { echo "$@"; exit 0; }\necho "$3" > "$(git rev-parse --show-toplevel)/.changes/unreleased/Fix-$(date +%Y%m%d-%H%M%S).yaml"\n')
            os.chmod(os.path.join(d, "changie"), 0o755)

    def run_wrapper(self, *args, cwd="work"):
        return subprocess.run(["bash", WRAPPER, *args], cwd=os.path.join(self.tmp, cwd), capture_output=True, text=True,
                              env=dict(os.environ, XDG_CACHE_HOME=os.path.join(self.tmp, "cache")), timeout=30)

    def test_two_fragments_of_the_same_second_keep_their_own_file(self):
        """GH-162: the second one silently replaced the first."""
        os.makedirs(os.path.join(self.tmp, "work", "sub"))
        for i, cwd in enumerate(("work", "work", "work/sub")):
            r = self.run_wrapper("new", "--body", str(i), cwd=cwd)
            self.assertEqual(r.returncode, 0, r.stderr)
        d = os.path.join(self.tmp, "work", ".changes", "unreleased")
        texts = sorted(open(os.path.join(d, name)).read().strip() for name in os.listdir(d))
        self.assertEqual(texts, ["0", "1", "2"])

    def test_every_other_command_goes_through_as_it_is(self):
        r = self.run_wrapper("next", "auto")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "next auto"))


if __name__ == "__main__":
    unittest.main()
