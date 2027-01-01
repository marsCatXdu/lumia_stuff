"""Test build-time input validation without using phone settings."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from probe import build


class BuildTests(unittest.TestCase):
    def test_local_setting(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(build, "ROOT", Path(directory)),
        ):
            cfg = build.ROOT / "setting.local.json"
            cfg.write_text(
                json.dumps({"key": "SOFTWARE\\Example", "value": "Timer"}), encoding="utf-8-sig"
            )
            header = build.setting_header()
            self.assertIn(r'L"SOFTWARE\\Example"', header)
            self.assertIn('L"Timer"', header)
            for key, name in [
                ("SYSTEM\\Example", "X"),
                ("SOFTWARE", "X"),
                ("SOFTWARE\\..", "X"),
                ("SOFTWARE\\Example", 'bad"name'),
                ("SOFTWARE\\Example", ""),
                ("SOFTWARE\\Example", 42),
            ]:
                with self.subTest(key=key, name=name):
                    cfg.write_text(json.dumps({"key": key, "value": name}), encoding="utf-8")
                    with self.assertRaises((TypeError, ValueError)):
                        build.setting_header()
