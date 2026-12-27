"""The guard's zizmor configuration turns off no audit (GH-80).

zizmor applies `rules:` of its configuration file even with --no-ignores, so one line there
(`rules: {github-app: {disable: true}}`) would silence an audit for every repository of the
organization. The file must keep an empty rule map; a change to it fails here, on top of being
a sensitive change of the guard."""
import os
import unittest

import yaml

CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "zizmor.yml")


class ZizmorConfigTest(unittest.TestCase):
    def test_no_audit_is_turned_off(self):
        with open(CONFIG, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        self.assertEqual(data, {"rules": {}}, "garde/config/zizmor.yml must hold `rules: {}` and nothing else")


if __name__ == "__main__":
    unittest.main()
