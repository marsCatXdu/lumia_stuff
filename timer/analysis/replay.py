"""Reproduce selected timing and queue decisions in the Lumia 925 archive.

Uses Unicorn to run bounded ARM Thumb-2 fragments, with synthetic inputs and
stand-ins for OS calls. It never installs or loads a DLL into the host OS.
Python 3.9+ and unicorn 2.1.4. See the accompanying report for limitations.
"""

import struct
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import unicorn as uc
from unicorn import arm_const as arm

BASE = 0x10000000
RAM = 0x20000000
STACK = RAM + 0xE0000
STATE = RAM + 0x1000
EVENT = RAM + 0x8000
OBJ = RAM + 0x9000
STOP = 0x30000
STATE_ID = 0x41C6072FA3BC0875
R = [getattr(arm, "UC_ARM_REG_R" + str(i)) for i in range(13)]
SP, LR, PC = arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR, arm.UC_ARM_REG_PC
FILES = {
    "PSMSRV.DLL": "f68755ea7773764a8f05027d63579a54b091a9ccc4b4eeb7bd8c1f57d37133c3",
    "TimeBrokerServer.dll": "48d76d585e980073762180bf5a720c160f7cff8ad2a0883f1e734c6e54e209ba",
    "WINDOWS.APPLICATIONMODEL.BACKGROUND.TIMEBROKER.DLL": "e5666b2041db2e15211755a9c9e65f648c2f237e076a3efbf5910192babe3a1b",
}


def require(condition, description):
    if not condition:
        raise ValueError(description)


def read_files(source):
    images = []
    for name, digest in FILES.items():
        if source.is_dir():
            data = (source / name).read_bytes()
        else:
            with ZipFile(source) as z:
                member = z.getinfo("App1/phone-system/phone-current/" + name)
                require(member.file_size < 0x30000, "Unexpected image size")
                data = z.read(member)
        require(sha256(data).hexdigest() == digest, "Unrecognized image for " + name)
        images.append(data)
    return images


class Machine:
    """Fixed addresses are valid only for the three hash-checked images."""

    def __init__(self, image):
        self.u = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        self.u.mem_map(BASE, 0x40000)
        self.u.mem_write(BASE, image)
        self.u.mem_map(RAM, 0x100000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.mocks = {}
        self.u.hook_add(uc.UC_HOOK_CODE, self.intercept)
        self.reset()

    def reset(self):
        for r in R:
            self.u.reg_write(r, 0)
        self.u.reg_write(SP, STACK)
        self.u.reg_write(LR, BASE + STOP + 1)
        self.u.mem_write(STACK - 4096, bytes(8192))

    def read(self, addr, fmt="I"):
        return struct.unpack("<" + fmt, self.u.mem_read(addr, struct.calcsize("<" + fmt)))[0]

    def write(self, addr, value, fmt="I"):
        self.u.mem_write(addr, struct.pack("<" + fmt, value))

    def reg(self, n, value=None):
        if value is not None:
            self.u.reg_write(R[n], value)
        return self.u.reg_read(R[n])

    def sp(self):
        return self.u.reg_read(SP)

    def text(self, addr):
        chars = []
        for i in range(160):
            pair = self.read(addr + 2 * i, "H")
            if not pair:
                return "".join(chars)
            chars.append(chr(pair))
        raise ValueError("Unterminated text")

    def mock_import(self, iat, function):
        target = 0x31000 + 4 * len(self.mocks)
        self.write(BASE + iat, BASE + target + 1)
        self.mocks[target] = function

    def intercept(self, u, addr, size, _):
        f = self.mocks.get(addr - BASE)
        if f is not None:
            result = f()
            if result is not None:
                self.reg(0, result)
            u.reg_write(PC, u.reg_read(LR))

    def run(self, start, stop=STOP):
        try:
            self.u.emu_start(BASE + start + 1, BASE + stop, count=30000)
        except uc.UcError as e:
            raise RuntimeError(f"At RVA {self.u.reg_read(PC) - BASE:#x} from {start:#x}") from e
        require(self.u.reg_read(PC) == BASE + stop, "Unexpected stop during replay")


def policy(image, raw):
    m = Machine(image)
    root = BASE + 0x17560
    seen, publications, due = [], [], []
    m.write(BASE + 0x17010, RAM + 0x18000)
    m.write(BASE + 0x17540, 0)
    # Policy defaults from initialization. Start after CPU-speed probing.
    m.run(0xAA94, 0xAAE6)
    require(m.read(root + 0x25C) == 900000, "Default period")

    def init_string():
        m.write(m.reg(0) + 4, m.reg(1))

    def query():
        name = m.text(m.read(m.reg(1) + 4))
        seen.append(name)
        if raw is None or name != "PolicyPeriod":
            return 0xC0000034  # absent
        require(m.reg(2) == 2, "Unexpected registry information class")
        m.u.mem_write(m.reg(3), struct.pack("<IIII", 0, 4, 4, raw))
        return 0

    def publish():
        publications.append(m.reg(0) | (m.reg(1) << 32))
        return 0

    def arm_timer():
        due.append((m.read(m.reg(1), "q"), m.reg(2), m.reg(3)))

    m.mock_import(0x19274, init_string)
    m.mock_import(0x191E8, query)
    m.mock_import(0x19154, lambda: 0)
    m.mock_import(0x19188, lambda: 0)
    m.mock_import(0x191DC, publish)
    m.mock_import(0x191D8, arm_timer)
    m.reset()
    m.reg(0, 1)
    m.run(0xACE0, 0xADFA)
    require(seen.count("PolicyPeriod") == 1, "PolicyPeriod was not queried")
    actual = m.read(root + 0x25C)
    # No simulated foreground processes. Skip two accounting subroutines.
    m.mocks[0x3F28] = lambda: 0
    m.mocks[0x3F0C] = lambda: 0
    m.reset()
    m.run(0x3A40)
    require(publications == [STATE_ID], "Unexpected publication")
    require(due == ([(-10000 * actual, 0, 1000)] if actual else []), "Unexpected timer parameters")
    return actual, due[0][0] if due else None


def callback_routes(image):
    m = Machine(image)
    m.write(BASE + 0x2800C, RAM + 0x18000)
    m.mocks[0x18A98] = lambda: OBJ
    m.mock_import(0x2B214, lambda: 0)
    m.mocks[0x11350] = lambda: 0  # mock the lock wrapper
    m.mocks[0x11248] = lambda: 0
    m.mocks[0xEDCC] = lambda: 0  # stop short of arming timers
    visits = []
    m.mocks[0xD640] = lambda: visits.append(m.reg(1) - STATE)
    m.reg(4, STATE)
    m.reg(7, RAM + 0x20000)
    m.run(0x16CFA, 0x183A8)
    subscribed = m.reg(1) | m.reg(2) << 32
    require(subscribed == STATE_ID, "State mismatch")
    callback, ctx = m.read(m.sp()), m.read(m.sp() + 4)
    require(callback == BASE + 0x101BD, "Unexpected subscription callback")
    m.reset()
    m.write(STACK, ctx)
    m.run(callback - BASE - 1)
    require(visits == [0x68, 0x28, 0x38], "Wrong queues for the policy callback")
    print(f"Policy callback {subscribed:016X} visits", [hex(x) for x in visits])
    for start, label in [(0x16D22, "0xc8"), (0x16D48, "0xd0")]:
        visits.clear()
        m.reset()
        m.reg(4, STATE)
        m.reg(7, RAM + 0x20000)
        m.run(start, 0x13008)
        arg = m.reg(1)
        function = m.read(m.read(arg) + 4)
        m.u.mem_write(RAM + 0x12000, bytes(m.u.mem_read(arg, 8)))
        m.reset()
        m.reg(0, RAM + 0x12000)
        m.run(function - BASE - 1)
        require(visits == [0x28, 0x38], "Wrong queues for timer callback")
        print("Timer", label, "visits", [hex(x) for x in visits])


def task_path(tf, ts, freshness, scenario):
    # Fixed synthetic wall clock. A pair of inverse conversion mocks stores a
    # raw FILETIME in the field normally occupied by a SYSTEMTIME.
    second = 10000000
    registered = 134000000000000000
    t = Machine(tf)
    t.mocks[0x27C8] = lambda: t.write(t.reg(0), OBJ)
    t.mock_import(0x6058, lambda: t.write(t.reg(0), registered, "Q"))

    def ft_to_calendar():
        t.write(t.reg(1), t.read(t.reg(0), "Q"), "Q")
        return 1

    t.mock_import(0x6060, ft_to_calendar)
    t.reg(1, freshness)
    t.reg(2, 0)
    t.reg(3, EVENT)
    t.run(0x1DC0)
    require(t.reg(0) == 0 and t.read(EVENT) == OBJ, "Constructor failed")
    anchor = t.read(OBJ + 0x1C, "Q")
    packet = bytes(t.u.mem_read(OBJ + 0x18, 0x2C))
    require(t.read(OBJ + 0x18) == 2 and t.read(OBJ + 0x2C) == freshness, "Type or count")
    require(anchor - registered == (freshness * 30 - 900) * second, "Anchor")
    m = Machine(ts)
    m.write(BASE + 0x2800C, RAM + 0x18000)
    m.write(BASE + 0x28A80, 0)
    m.u.mem_write(EVENT, packet)
    # Reconstruct type 2 from the in-memory fields. Empty package strings
    # and no real app or quota database. No IPC is emulated.
    m.reg(6, EVENT)
    m.reg(7, RAM + 0x20000)
    m.reg(8, RAM + 0x13000)
    m.reg(9, RAM + 0x14000)
    m.write(m.reg(7) + 0xA0, 1)
    m.mocks[0x18A98] = lambda: OBJ
    m.mocks[0xF510] = lambda: 0
    m.mocks[0x1894C] = lambda: 0
    m.run(0xD09E, 0xD2AA)
    obj = m.read(m.reg(0))
    require(m.read(obj + 0x90) == 2 and m.read(obj + 0xC0, "Q") == anchor, "Event layout")
    period = m.read(obj + 0x88, "Q")
    require(period == freshness * 30 * second, "Unexpected server period")
    if scenario == "trace":
        print(
            f"TimeTrigger({freshness},false) anchor {(anchor - registered) // second:+d} s, recurrence {period // second} s, queue +0x68"
        )
    now = registered + 100000  # 10 ms to register
    m.mock_import(0x2B0E8, lambda: m.write(m.reg(0), now, "Q"))

    def calendar_to_ft():
        m.write(m.reg(1), m.read(m.reg(0), "Q"), "Q")
        return 1

    m.mock_import(0x2B10C, calendar_to_ft)
    m.reset()
    m.reg(0, obj)
    m.run(0xE658)
    first = m.read(obj + 0x20, "Q")
    require(m.read(obj + 0xA8) == 1, "New event state")
    require(m.read(obj + 0x28, "Q") - first == second, "Window width")
    # Build a one-node TimeTrigger tree with the broker's initializer and
    # insertion code. Keep an extra reference to the event for observation.
    heap = RAM + 0x40000

    def allocate():
        nonlocal heap
        heap += 0x100
        require(m.reg(0) <= 0x100 and heap < RAM + 0xC0000, "Allocation outside replay bounds")
        m.u.mem_write(heap, bytes(0x100))
        return heap

    m.mocks[0x18A98] = allocate
    m.mocks[0x1918C] = lambda: 0
    m.reset()
    m.reg(0, STATE + 0x68)
    m.run(0x18910)
    m.reset()
    m.write(OBJ + 4, 2)
    m.write(RAM + 0x12000, obj)
    m.write(RAM + 0x12004, OBJ)
    m.reg(0, STATE)
    m.reg(1, RAM + 0x12000)
    m.run(0xE090)

    def queue_key():
        require(m.read(STATE + 0x70) == 1, "Expected one pending type-2 event")
        head = m.read(STATE + 0x6C)
        node = m.read(head)
        require(m.read(node + 0x18) == obj, "Wrong event in queue")
        return m.read(node + 0x10, "Q")

    require(queue_key() == first, "Queue did not receive the lower deadline")

    # Supply a normal eligible package. Count calls to the service boundary,
    # without attempting to launch a task or run a power manager.
    def package():
        p = m.reg(1)
        m.write(p, RAM + 0x35000)
        m.write(p + 4, 0)
        return p

    m.mocks[0xEB70] = package
    signals = []
    m.mock_import(0x2B034, lambda: signals.append(now) or 0)
    verbose = scenario == "trace"
    if verbose:
        print("  first queue key relative to registration (s):", (first - registered) / second)
        checks = [
            (10, 1, 0),
            (60.2, 2, 0),
            (60.3, 1, 1),
            (120.9, 1, 1),
            (181.6, 1, 1),
            (1982.3, 1, 1),
        ]
    elif scenario == "one_hour":
        checks = [(60 * i, 1, 1) for i in range(1, 61)]
    elif scenario == "two_min":
        checks = [(120 * i, 1, 1) for i in range(1, 31)]
    elif scenario == "half_hour":
        checks = [(1800 * i, 1, 1) for i in range(1, 3)]
    elif scenario == "drift":
        # Synthetic phase begins 0.2 s before an eligibility transition.
        checks = [(59.3 + i * 60.8, 1, None) for i in range(60)]
    else:
        raise ValueError(scenario)
    for elapsed, mode, expected in checks:
        now = registered + round(elapsed * second)
        m.reset()
        m.reg(0, STATE)
        m.reg(1, mode)
        before = len(signals)
        m.run(0x23F38)
        if expected is not None:
            require(len(signals) == before + expected, "Unexpected signal count")
        require(m.read(obj + 0xA8) == 1, "Post-signal state")
        low = (queue_key() - registered) / second
        if not verbose and len(signals) - before != 1:
            print(
                f"    {elapsed:.3f} s -> {len(signals) - before} signals, next queue key {low:.1f} s"
            )
        if verbose:
            print(
                f"  mode {mode} at {elapsed:6.1f} s -> {len(signals) - before} BI signal(s), next queue key {low:.1f} s"
            )
    if not verbose:
        print(
            f"  request {freshness}, {scenario:<10s}: {len(signals)} signals / {len(checks)} supplied policy visits"
        )


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="Original App1.zip or its phone-current directory")
    args = ap.parse_args()
    ps, ts, tf = read_files(args.source)
    print("Simulated registry DWORD (ms) / selected period (ms) / relative due time (100 ns)")
    for raw, expect in [
        (None, 900000),
        (0, 0),
        (1, 60000),
        (30000, 60000),
        (60000, 60000),
        (120000, 120000),
        (900000, 900000),
        (1800000, 1800000),
        (2400000, 1800000),
    ]:
        actual, due = policy(ps, raw)
        require(actual == expect, "Unexpected clamp")
        print(f"  {raw if raw is not None else 'absent':>8} / {actual:8d} / {due}")
    callback_routes(ts)
    for request in (1, 2):
        for scenario in ("trace", "half_hour", "two_min", "one_hour", "drift"):
            task_path(tf, ts, request, scenario)
    print("All tested decisions passed. This is offline replay, with no phone or sleep model.")


if __name__ == "__main__":
    main()
