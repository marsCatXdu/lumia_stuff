"""Factory instructions only. These tests do not need the FFU reader."""

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("provisioning", ROOT / "provisioning.py")
nvi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nvi)


def entry(path, method="WriteEFSData"):
    return (
        json.dumps({"method": method, "params": {"FilePath": path, "Data": [0]}}) + "\n"
    )


class FactoryTemplates(unittest.TestCase):
    def test_named_writes(self):
        text = (
            entry("/modem/imsi")
            + entry("/modem/IMS/setting")
            + entry("/modem/volte", "DeleteEFSData")
        )
        summary = nvi.summarize(text)
        self.assertEqual(summary["matched_ims_writes"], 1)
        self.assertEqual(summary["voice_domain_pref"], "absent")
        text += entry(nvi.VOICE)
        self.assertEqual(nvi.summarize(text)["voice_domain_pref"], "0")
        text += entry(nvi.VOICE, "DeleteEFSData")
        self.assertEqual(nvi.summarize(text)["voice_domain_pref"], "delete")

    def test_coverage(self):
        rows = nvi.records("provisioning.csv")
        self.assertCountEqual(
            [(r["sample"], r["template"]) for r in rows],
            [
                (r["sample"], Path(r["path"]).name)
                for r in nvi.records("sha256.csv")
                if r["path"].endswith(".nvi")
            ],
        )
        self.assertEqual(len(rows), 28)
        self.assertEqual(len({r["sample"] for r in rows}), 12)
        self.assertTrue(all(r["matched_ims_writes"] == "0" for r in rows))
        for kind, zeros in [("full", 14), ("update", 5)]:
            prefs = [r["voice_domain_pref"] for r in rows if kind in r["template"]]
            self.assertCountEqual(prefs, ["0"] * zeros + ["absent"] * (14 - zeros))
