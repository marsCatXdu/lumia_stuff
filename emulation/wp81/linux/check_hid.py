#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read HID over QUP and check what an OS sees at both panel resolutions."""

import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src/tests"))
os.environ.setdefault("WP8_TEST_QEMU", str(ROOT / "bin/qemu-system-arm"))
import touch


def panel(width, height):
    def check(qtest, qmp, send):
        def receive(count, register=None):
            tx, rx = touch.QUP + 0x110, touch.QUP + 0x218
            if register is not None:
                qtest(f"writel {tx:#x} {((0x200 | register) << 16) | 0x196:#x}")
                qtest(f"writel {tx:#x} 0x01970200")
                qtest(f"writel {tx:#x} {0x400 | count:#x}")
            else:
                qtest(f"writel {tx:#x} {((0x400 | count) << 16) | 0x197:#x}")
            return bytes(qtest(f"readw {rx:#x}") & 255 for _ in range(count))

        info = receive(30, 1)
        assert info[:4] == b"\x1e\0\0\1", info
        descriptor = receive(int.from_bytes(info[4:6], "little"), 0x20)
        for prefix, size in [(b"\x09\x30\x16\0\0\x26", width), (b"\x09\x31\x26", height)]:
            start = descriptor.index(prefix) + len(prefix)
            assert int.from_bytes(descriptor[start : start + 2], "little") == size - 1
        qtest(f"writel {touch.GPIO + 8:#x} 9")
        checks = [(0, 0), (width - 1, height - 1), (width // 2, height // 2)]
        if width == 768:
            checks += [(288, 489), (694, 499)]
        for x, y in checks:
            for down in (True, False):
                send(
                    math.ceil(32767 * x / (width - 1)), down, y=math.ceil(32767 * y / (height - 1))
                )
                qtest(f"clock_step {20 * touch.MS}")
                data = receive(10)
                qtest(f"writel {touch.GPIO + 12:#x} 1")
                assert data[:4] == bytes((10, 0, 1, 3 if down else 0)), data
                assert int.from_bytes(data[5:7], "little") == x, (x, data)
                assert int.from_bytes(data[7:9], "little") == y, (y, data)
        print(
            f"{width} x {height}: HID descriptor and exact press/release coordinates passed for {checks}"
        )

    options = ["-M", "winrt-qcom-cypress-touch=on"]
    for arg in (
        "hid-over-i2c=on",
        "invert-y=off",
        "x-offset=0",
        "y-offset=0",
        f"max-x={width - 1}",
        f"max-y={height - 1}",
    ):
        options.extend(["-global", "qcom-msm8660-input." + arg])
    touch.run_input(check, *options)


if __name__ == "__main__":
    panel(480, 800)
    panel(768, 1280)
