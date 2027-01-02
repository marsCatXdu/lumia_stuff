# SPDX-License-Identifier: GPL-2.0-or-later
"""Check that the recorded observations agree with the exported guest evidence."""

import csv
import json
import unittest
from pathlib import Path

import timers

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / "proof"


class ComparisonTests(unittest.TestCase):
    def test_inventory(self):
        with (PROOF / "system32.csv").open(newline="") as file:
            reader = csv.reader(file)
            self.assertEqual(next(reader), ["system32_dll", "820", "925", "1020"])
            rows = list(reader)
        table = {r[0]: r[1:] for r in rows}
        self.assertEqual(len(rows), len(table))
        self.assertEqual(len(rows), 1667)
        for name, digest in timers.KNOWN["stock"].items():
            self.assertEqual(table[name.casefold()], [digest] * 3)
        self.assertEqual(len(set(table["wehbuttonrouter.dll"])), 1)
        for i in range(3):
            self.assertEqual(sum(bool(r[i]) for r in table.values()), 1614)
        for i, j in ((0, 1), (0, 2), (1, 2)):
            common = [r for r in table.values() if r[i] and r[j]]
            self.assertEqual(len(common), 1614 if i == 1 else 1561)
            self.assertEqual(sum(r[i] != r[j] for r in common), 9)

    def test_trial_records(self):
        for name in ("820-trial", "820-trial-fresh"):
            evidence = json.loads((PROOF / f"{name}.json").read_text())
            self.assertTrue(evidence["trial"])
            verification = evidence["verification"]
            self.assertEqual(verification["before"], timers.KNOWN["stock"])
            self.assertEqual(verification["after"], timers.KNOWN["trial"])
            self.assertEqual(verification["changed_bytes"], 19)
            self.assertEqual(verification["sectors"], 4)
        after = json.loads((PROOF / "820-trial-after-calculator.json").read_text())
        self.assertEqual(after["disk_dll_sha256"], timers.KNOWN["trial"])

    def test_imports(self):
        models = json.loads((ROOT / "models.json").read_text())
        for name, model in models.items():
            audit = json.loads((PROOF / f"{name}-audit.json").read_text())
            self.assertEqual(audit["platform"], model["platform"])
            self.assertEqual(audit["ffu_sha256"], model["sha256"])
            self.assertEqual(audit["timers"], timers.KNOWN["stock"])


if __name__ == "__main__":
    unittest.main()
