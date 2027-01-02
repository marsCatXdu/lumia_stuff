# SPDX-License-Identifier: GPL-2.0-or-later
"""Linux control and isolation checks that do not need a Windows image."""

import json
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import timers
import wp


class BranchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / "820/base"
        base.mkdir(parents=True)
        wp.save(base / "audit.json", {"stock_match": False})
        (base / "disk.raw").write_bytes(b"A" * 65536)
        (base / "nvram.fd").write_bytes(b"initial")
        self.base = base
        self.active = patch.object(wp, "STATE", Path(tmp.name))
        self.active.start()
        self.addCleanup(self.active.stop)

    def test_isolated_children(self):
        wp.branch("820", "clean")
        clean = wp.folder("820", "clean")
        wp.save(clean / "run.json", {"model": "820", "panel": "1020", "trial": False})
        (clean / "nvram.fd").write_bytes(b"saved")
        with wp.offline(clean), self.assertRaises(ValueError):
            wp.branch("820", "racy", "clean")
        wp.branch("820", "first", "clean")
        wp.branch("820", "second", "clean")
        a = wp.folder("820", "first")
        b = wp.folder("820", "second")
        self.assertEqual(json.loads((a / "run.json").read_text())["panel"], "1020")
        self.assertEqual((a / "nvram.fd").read_bytes(), b"saved")
        (a / "nvram.fd").write_bytes(b"changed")
        self.assertEqual((b / "nvram.fd").read_bytes(), b"saved")
        self.assertEqual((clean / "nvram.fd").read_bytes(), b"saved")
        with self.assertRaises(ValueError):
            wp.boot("820", "clean")
        (a / "sector").write_bytes(b"B" * 512)
        sp.run(
            [wp.BIN / "qemu-io", "-f", "qcow2", "-c", "write -q -s sector 512 512", "disk.qcow2"],
            check=True,
            cwd=a,
        )
        for folder, expected in [(a, 66), (b, 65), (clean, 65)]:
            sp.run(
                [
                    wp.BIN / "qemu-io",
                    "-r",
                    "-f",
                    "qcow2",
                    "-c",
                    f"read -q -P {expected} 512 512",
                    "disk.qcow2",
                ],
                check=True,
                cwd=folder,
            )
        self.assertEqual((self.base / "disk.raw").read_bytes(), b"A" * 65536)
        with self.assertRaises(ValueError):
            wp.branch("820", "second")

    def test_invalid_inputs(self):
        for name in ("../other", ".hidden", "a/b", "a b", ""):
            with self.assertRaises(ValueError):
                wp.folder("820", name)
        with self.assertRaises(ValueError):
            wp.branch("820", "unverified", trial=True)
        for name in timers.EDITS:
            with self.assertRaises(ValueError):
                timers.variant(bytes(40960), name)

    def test_failed_publish(self):
        new = self.base.parent / "unexpected"
        with self.assertRaises(RuntimeError):
            with wp.stage(new) as p:
                (p / "unverified").touch()
                raise RuntimeError
        self.assertFalse(new.exists())


if __name__ == "__main__":
    unittest.main()
