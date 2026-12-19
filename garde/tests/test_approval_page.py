"""The approval page and the lock's check agree: a passkey created and used on the page, in a real browser (Chromium's
virtual authenticator), gives a line that garde/approval.py accepts for that pull request and refuses for another.
Skipped when Node's Playwright is not installed (it is not in the guard's pinned tools)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "garde"))
import approval  # noqa: E402


def playwright():
    node = shutil.which("node")
    if not node:
        return False
    return subprocess.run([node, "-e", "require('playwright')"], capture_output=True, cwd=HERE).returncode == 0


@unittest.skipUnless(playwright(), "Node's Playwright is not installed")
class ApprovalPage(unittest.TestCase):
    def test_page_and_lock_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "result.json")
            r = subprocess.run(["node", os.path.join(HERE, "approve_e2e.js"), os.path.join(ROOT, "garde", "approve"),
                                out], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(out, encoding="utf-8") as f:
                result = json.load(f)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["shown"], "12")
        self.assertEqual(result["commit"], "https://github.com/Example/Example/commit/" + "a" * 40)
        self.assertIn("not a valid approval link", result["leading"])
        self.assertEqual(result["fingerprint"], approval.fingerprint(result["entry"]))
        line = result["line"]
        m = approval.LINE.match(line)
        self.assertTrue(m, line)
        keys = [result["entry"]]
        self.assertIsNone(approval.verify(m.group(2), keys, 42, "Example/Example", 12, "a" * 40))
        self.assertIn("another repository", approval.verify(m.group(2), keys, 42, "Example/Example", 13, "a" * 40))

    def test_list_of_waiting_pull_requests(self):
        """Opened without a fragment, the page lists the pull requests whose lock failed on their head, titles as
        text, says when GitHub's anonymous limit is reached, and its Sign link opens the signing step at that head;
        the line signed there is the one the lock accepts, and Copy copies it whole."""
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "result.json")
            r = subprocess.run(["node", os.path.join(HERE, "approve_list_e2e.js"),
                                os.path.join(ROOT, "garde", "approve"), out], capture_output=True, text=True,
                               timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("FAIL", r.stdout)
            with open(out, encoding="utf-8") as f:
                result = json.load(f)
        m = approval.LINE.match(result["line"])
        self.assertTrue(m, result["line"])
        self.assertIsNone(approval.verify(m.group(2), [result["entry"]], 1483780929, "bowler-hats/.github", 33,
                                          "1" * 40))


if __name__ == "__main__":
    unittest.main()
