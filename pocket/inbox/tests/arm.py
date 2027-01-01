"""Run the actual ARM PE code in Unicorn. WinRT and the filesystem are test doubles.
Inputs are disposable fixtures produced by fixtures.py, never user data.
"""

import base64
import json
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pefile
from ink_test import InkSupport, exercise
from banner_test import exercise_banners
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_D0,
    UC_ARM_REG_D1,
    UC_ARM_REG_D2,
    UC_ARM_REG_D3,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "updater" / "PocketInbox-0.3.17.appx"
START = 0x50000000
STOP = START + 0xF000
BLOB = 0x71000000
DATA = json.loads(Path(sys.argv[1]).read_text())


def word(n):
    return struct.pack("<I", n & 0xFFFFFFFF)


def loads(data):
    return json.loads(data.decode())


def encode(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


def verify_heading(header, xn):
    assert float(header.get("MinHeight")) >= 24
    assert [col.get("Width") for col in header.find("{*}Grid.ColumnDefinitions")] == [
        "Auto",
        "*",
    ]
    title, stamp = header.findall("{*}TextBlock")
    assert title.get("Text") == "POCKET INBOX" and title.get("Foreground") == "White"
    assert title.get("Grid.Column", "0") == "0" and stamp.get("Grid.Column") == "1"
    assert stamp.get(xn) == "LastSync"
    assert stamp.get("HorizontalAlignment") == stamp.get("TextAlignment") == "Right"
    assert stamp.get("TextTrimming") == "CharacterEllipsis"
    assert all(
        v.get("TextWrapping") == "NoWrap" and v.get("VerticalAlignment") == "Center"
        for v in (stamp, title)
    )


class Machine(InkSupport):
    def __init__(self, ui=False):
        self.ui = ui
        self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        with zipfile.ZipFile(PACKAGE) as z:
            self.pe = pefile.PE(data=z.read("PocketInbox.exe" if ui else "Sync.dll"))
        p = self.pe
        self.base = p.OPTIONAL_HEADER.ImageBase
        self.start = self.base + p.OPTIONAL_HEADER.AddressOfEntryPoint
        self.u.mem_map(self.base, p.OPTIONAL_HEADER.SizeOfImage)
        self.u.mem_write(self.base, p.get_memory_mapped_image())
        self.u.mem_map(START, 0x10000)
        self.u.mem_map(0x60000000, 0x20000)
        self.u.mem_map(BLOB, 0x1000000)
        self.u.reg_write(UC_ARM_REG_C1_C0_2, 0xF00000)
        self.u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.hooks = {}
        self.heap = BLOB
        self.table = self.alloc(b"".join(word(self.hook(i)) for i in range(64)))
        self.objects = {}
        self.payload = {}
        self.strings = {}
        self.settings = {"read": "[31,32]"}
        self.files = {
            "endpoint.txt": b"8.8.8.8:8443\n",
            "mailbox-v1.json": encode(DATA["saved"]),
        }
        self.msg = DATA["pages"][1]
        self.calls = []
        self.footer_visible = False
        self.contentWidth = 400.0
        self.headerWidth = None
        self.headerHeight = 24.0
        self.headerMode = None
        self.titleProblem = None
        self.handlers = {}
        self.titles = []
        self.toasts = []
        self.tiles, self.badges, self.tileOrders = [], [], []
        self.failTile = self.failPrivacy = False
        self.switchDuringPublish = None
        self.minute = 22
        self.clockSuffix = ""
        self.pendingInk = None
        self.deferInk = False
        self.inkObject = None
        self.inkFiles = {}
        self.fontReads = []
        self.inkActivations = 0
        self.marker = "tile-ink-v1.guard"
        self.markerHandle = None
        self.guardFault = None
        self.guardOps = []
        self.guardSettingCalls = 0
        self.rejectV3 = False
        self.imageFail = False
        self.imageSharing = 0
        self.brokenFont = False
        self.glyphLog = []
        self.replacement = None
        self.orders = []
        self.tasks = ["PocketBridgeMinute"]
        self.selected = -1
        self.vectors = {}
        self.failRegistration = False
        self.password = DATA["saved"]["pair"]
        self.search = ""
        self.pivot = 0
        self.toggles = {}
        self.fontIndex = -1
        self.fontWrites = 0
        self.failFontWrite = False
        self.busy = False
        self.err = 2
        self.time = 10000
        self.badmove = False
        self.bootKey = "PocketInbox.0317.Launch"
        self.failPage = False
        self.failStart = False
        self.dialog = None
        self.startedXaml = False
        self.steps = []
        self.activated = False
        self.occlusion = (0, 0, 400, 24)
        self.padding = None
        self.actions = []
        self.animations = True
        self.navigation = []
        self.stories = []
        self.playing = None
        self.focuses = 0
        self.rowLoads = self.listClears = self.removals = self.colorChanges = 0
        self.noRemove = False
        self.readWrites = 0
        self.visibleViews = set()
        self.blocked = set()
        self.planes = {}
        self.failMotion = None
        for dll in p.DIRECTORY_ENTRY_IMPORT:
            for imp in dll.imports:
                self.put(imp.address, self.hook(imp.name.decode()))
        self.u.hook_add(UC_HOOK_CODE, self.intercept, begin=START, end=STOP - 1)

    def alloc(self, b):
        a = self.heap
        self.heap += max(8, (len(b) + 7) & ~7)
        if b:
            self.u.mem_write(a, b)
        return a

    def obj(self, name, data=None):
        a = self.alloc(word(self.table))
        self.objects[a] = name
        self.payload[a] = data
        return a

    def hs(self, s):
        p = self.alloc(s.encode("utf-16le") + b"\0\0")
        self.strings[p] = s
        return p

    def read(self, a, n):
        return bytes(self.u.mem_read(a, n))

    def get(self, a):
        return int.from_bytes(self.read(a, 4), "little")

    def put(self, a, v):
        self.u.mem_write(a, word(v))

    def string(self, p):
        if not p:
            return ""
        if p in self.strings:
            return self.strings[p]
        b = self.read(p, 540)
        i = 0
        while b[i : i + 2] != b"\0\0":
            i += 2
        return b[:i].decode("utf-16le")

    def hook(self, k):
        p = START + 4 * len(self.hooks)
        self.hooks[p] = k
        self.u.mem_write(p, b"\x70\x47")
        return p | 1

    def intercept(self, u, pc, size, _):
        name = self.hooks[pc]
        regs = [u.reg_read(r) for r in REGS]
        sp = u.reg_read(UC_ARM_REG_SP)
        stack = [self.get(sp + 4 * i) for i in range(4)]
        rc = self.dispatch(name, *regs, stack)
        u.reg_write(UC_ARM_REG_R0, (rc or 0) & 0xFFFFFFFF)

    def run(self, addr, *args):
        u = self.u
        u.reg_write(UC_ARM_REG_SP, 0x6001E000)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        for r, v in zip(REGS, args):
            u.reg_write(r, v)
        u.emu_start(addr | 1, STOP, timeout=7000000)
        assert u.reg_read(UC_ARM_REG_PC) == STOP, hex(u.reg_read(UC_ARM_REG_PC))
        return u.reg_read(UC_ARM_REG_R0)

    def invoke(self, ptr, slot, *args):
        return self.run(self.get(self.get(ptr) + 4 * slot), ptr, *args)

    def event(self, name):
        rc = self.invoke(self.handlers[name], 3, 0, self.obj("Args"))
        if not self.deferInk:
            self.flushInk()
        return rc

    def flushInk(self):
        if self.pendingInk:
            h, w = self.pendingInk
            self.pendingInk = None
            assert self.invoke(h, 3, w) == 0

    def completeMotion(self, token=None):
        item = self.playing if token is None else token
        assert item
        h = self.payload[item]["handler"]
        assert self.invoke(h, 3, item, 0) == 0
        if token is None:
            assert self.playing is None
            assert len(self.visibleViews) == 1 and not self.blocked and not self.planes

    def background(self):
        exports = {
            e.name: self.base + e.address
            for e in self.pe.DIRECTORY_ENTRY_EXPORT.symbols
        }
        out = self.alloc(b"")
        assert (
            self.run(exports[b"DllGetActivationFactory"], self.hs("unrelated"), out)
            == 0x80040111
        )
        assert (
            self.run(
                exports[b"DllGetActivationFactory"], self.hs("PocketInbox.Sync"), out
            )
            == 0
        )
        assert self.invoke(self.get(out), 6, out) == 0
        return self.invoke(self.get(out), 6, self.obj("taskInstance"))

    def boot(self):
        self.run(self.start)
        assert self.invoke(self.initializer, 3, 0) == 0
        assert self.invoke(self.app, 14, 0) == 0
        assert self.invoke(self.app, 7, 0) == 0
        assert self.activated and self.visible == "Border" and self.child == "TextBlock"

    def launch(self):
        self.boot()
        before = self.files.copy()
        self.event("Tick")
        assert self.settings[self.bootKey].startswith("48 ") and not hasattr(
            self, "thread"
        )
        assert self.files == before and self.child == "TextBlock" and not self.orders
        self.event("Tick")
        assert self.child == "Grid" and not self.orders and not self.titles
        self.event("Loaded")
        for _ in range(5):
            self.event("Tick")
        assert not self.settings[self.bootKey]

        def mailbox(files):
            return {
                key: v
                for key, v in files.items()
                if key != self.marker
                and not (key.startswith("pocket-") and key.endswith(".png"))
            }

        assert mailbox(before) == mailbox(self.files)

    def doWork(self):
        return self.invoke(self.thread, 3, self.workAction)

    def checkRecovery(self, expect, retry=True):
        old = dict(self.files)
        prev = self.settings.copy()
        r = Machine(ui=True)
        r.files = dict(old)
        r.settings = prev
        r.run(r.start)
        assert not r.startedXaml
        slot = r.alloc(b"")
        assert r.invoke(r.source, 6, slot) == 0
        view = r.get(slot)
        assert r.invoke(view, 6, 0) == 0
        assert r.invoke(view, 7, r.obj("coreWindow")) == 0
        assert r.invoke(view, 8, 0) == 0
        assert r.invoke(view, 9) == 0
        assert r.invoke(view, 10) == 0
        assert expect in r.dialog, r.dialog
        assert not r.settings[self.bootKey]
        assert r.files == old and not r.orders
        assert not "hello" in r.dialog.lower() and "w/" not in r.dialog
        if not retry:
            assert not r.settings.get("PocketInbox.0317.Basic")
            return
        again = Machine(ui=True)
        again.files = r.files.copy()
        again.settings = r.settings.copy()
        again.launch()
        assert again.startedXaml
        return again

    def dispatch(self, k, a, b, c, d, sp):
        obj = self.obj
        put = self.put
        s = self.string
        data = self.payload
        if k == "CloseHandle":
            if a == self.markerHandle:
                self.markerHandle = None
                self.guardOps.append("close")
            return 1
        if k == "Sleep":
            self.time += a
            return
        if k in (
            "RoInitialize",
            "RoUninitialize",
            "WindowsDeleteString",
            "ExitProcess",
        ):
            return
        if k == "GetTickCount":
            return self.time
        if k == "GetLastError":
            return self.err
        if k == "GetSystemTime":
            self.u.mem_write(
                a, struct.pack("<8H", 2027, 1, 5, 1, 11, self.minute, 1, 123)
            )
            return
        if k == "WindowsCreateString":
            put(c, self.hs(self.read(a, b * 2).decode("utf-16le")))
            return
        if k == "WindowsGetStringRawBuffer":
            put(b, len(s(a).encode("utf-16le")) // 2)
            return a
        if k == "RoGetActivationFactory":
            put(c, obj(s(a).split(".")[-1] + "Factory"))
            return
        if k == "RoActivateInstance":
            if s(a) == "PocketInbox.TileInk":
                assert self.markerHandle and self.files[self.marker] == b"\1"
                self.inkActivations += 1
                if not self.inkObject:
                    return 0x80040154
                return put(b, self.inkObject)
            put(b, obj(s(a).split(".")[-1]))
            return
        if k == "CreateFileW":
            name = s(a).split("\\")[-1]
            if name == self.marker:
                assert s(a) == "local\\" + self.marker and c == 0 and sp[0] in (4, 5)
                action = "open" if sp[0] == 4 else "clear"
                assert b == (0xC0000000 if action == "open" else 0x40000000)
                self.guardOps.append(action)
                if self.markerHandle is not None:
                    self.err = 32
                    return -1
                if self.guardFault == action:
                    self.err = 5
                    return -1
                if action == "clear" and name not in self.files:
                    self.err = 2
                    return -1
                if action == "clear" or name not in self.files:
                    self.files[name] = b""
                self.markerHandle = obj("file", name)
                return self.markerHandle
            if name == "sync.lock" and self.busy:
                self.err = 32
                return -1
            if name.startswith("pocket-") and name.endswith(".png"):
                assert sp[0] in (2, 5)
                if sp[0] == 5 and name in self.files:
                    self.files[name] = b""
                if self.imageSharing and sp[0] == 2:
                    self.imageSharing -= 1
                    self.err = 32
                    return -1
                if self.imageFail and sp[0] == 2 and name.startswith("pocket-m"):
                    self.err = 5
                    return -1
            if name not in self.files and sp[0] in (3, 5):
                self.err = 2
                return -1
            if name.startswith("pf") and name.endswith(".bin"):
                assert (
                    s(a) == "installed\\Assets\\" + name
                    and sp[0] == 3
                    and b == 0x80000000
                )
                self.fontReads.append(name)
            else:
                assert s(a).startswith(
                    "installed\\" if name == "endpoint.txt" else "local\\"
                )
            return obj("file", name)
        if k == "GetFileSize":
            if a == self.markerHandle:
                op = "verify" if self.guardOps[-1] == "mark" else "size"
                self.guardOps.append(op)
                if self.guardFault == op:
                    self.err = 5
                    return -1
            return len(self.files[data[a]])
        if k == "ReadFile":
            buf = self.files[data[a]]
            assert len(buf) <= c
            self.u.mem_write(b, buf)
            put(d, len(buf))
            return 1
        if k == "WriteFile":
            if a == self.markerHandle:
                assert self.files[self.marker] == b"" and self.read(b, c) == b"\1"
                self.guardOps.append("mark")
                if self.guardFault == "mark":
                    self.err = 5
                    return 0
                if self.guardFault == "short":
                    put(d, 0)
                    return 1
            self.files[data[a]] = self.read(b, c)
            put(d, c)
            return 1
        if k in ("DWriteCreateFactory", "inkReturn"):
            return self.inkCall(None, k, a, b, c, d, sp)
        name = self.objects[a]
        if k == 0:
            put(c, a)
            return
        if k in (1, 2):
            return 2

        def give(dest, kind, value=None):
            put(dest, obj(kind, value))

        if name == "folder" and k == 10:
            assert data[a] == "local" and s(b) == "mailbox-native.tmp"
            return give(c, "fileOp", s(b))
        if name in ("fileOp", "renameOp", "workAction", "dialogOp") and k == 7:
            if name == "workAction" and self.pendingInk and self.pendingInk[1] == a:
                return put(b, 0)  # IAsyncInfo.Status remains Started until flushInk.
            return put(b, 1)
        if name == "fileOp" and k == 8:
            return give(b, "temporary", data[a])
        if name == "temporary" and k == 7:
            assert c == 1 and s(b) == "mailbox-v1.json"
            return give(d, "renameOp", (data[a], s(b)))
        if name == "renameOp" and k == 8:
            if self.badmove:
                return 0x80070005
            src, dest = data[a]
            self.files[dest] = self.files.pop(src)
            self.orders.append("commit")
            return
        if name.startswith("dw"):
            return self.inkCall(name, k, a, b, c, d, sp)
        if name == "ThreadPoolFactory" and k == 7:
            assert c == 0xFFFFFFFF and not self.pendingInk
            w = obj("workAction")
            self.pendingInk = (b, w)
            return put(d, w)
        if name == "ThreadPoolFactory" and k == 6:
            self.thread = b
            self.workAction = obj("workAction")
            return put(c, self.workAction)
        if name == "workAction" and k == 8:
            return
        if name == "DateTimeFormatterFactory" and k == 6:
            assert s(b) in ("hour minute", "shortdate", "shortdate shorttime")
            return give(c, "formatter", s(b))
        if name == "formatter" and k == 14:
            assert (d << 32 | c) > 116444736000000000
            minutes = ((d << 32 | c) - 116444736000000000) // 600000000
            return put(
                sp[0],
                self.hs(
                    getattr(self, "formattedTime", None)
                    or (f"{minutes // 60 % 24:02}:{minutes % 60:02}" + self.clockSuffix)
                ),
            )
        # Storage, WinRT settings and the installed package.
        if name == "PackageFactory" and k == 6:
            return give(b, "package")
        if name == "package" and k == 7:
            return give(b, "folder", "installed")
        if name == "ApplicationDataFactory" and k == 6:
            return give(b, "data")
        if name == "data" and k == 12:
            return give(b, "folder", "local")
        if name == "folder" and k == 12:
            return put(b, self.hs(data[a]))
        if name == "data" and k == 10:
            return give(b, "settings")
        if name == "settings" and k == 8:
            return give(b, "map")
        if name == "map" and k in (6, 10) and s(b).startswith("tileInk."):
            self.guardSettingCalls += 1
            return 0x80004003
        if name == "map" and k == 8:
            assert s(b) == "quiet"
            self.u.mem_write(c, bytes([int(s(b) in self.settings)]))
            return
        if name == "map" and k == 6:
            if s(b) == "countOnly" and self.failPrivacy:
                return 0x80004005
            if s(b) not in self.settings:
                return 0x8000000B
            return give(c, "value", self.settings[s(b)])
        if name == "value" and k == 19:
            return put(b, self.hs(data[a]))
        if name == "PropertyValueFactory" and k == 18:
            return give(c, "value", s(b))
        if name == "map" and k == 10:
            if s(b) == "tileLocalFont":
                self.fontWrites += 1
                if self.failFontWrite:
                    return 0x80004005
            if s(b) == "read":
                self.readWrites += 1
            if s(b) == self.bootKey:
                self.steps.append(data[c])
            self.settings[s(b)] = data[c]
            return
        # HTTPS transport is simulated. Pages are from the real local relay.
        if name == "HttpBaseProtocolFilter" and k in (7, 9):
            assert b == 0
            return
        if name == "HttpClientFactory" and k == 6:
            return give(c, "client")
        if name == "client" and k == 16:
            return give(b, "headers")
        if name == "headers" and k == 34:
            if s(b) == "Authorization":
                assert s(c) == "Bearer " + DATA["saved"]["pair"].split("/")[2]
            self.u.mem_write(d, b"\1")
            return
        if name == "UriFactory" and k == 6:
            cursor = loads(self.files["mailbox-v1.json"])["cursor"]
            assert s(b) == "https://8.8.8.8:8443/v1/events?after=" + str(cursor)
            return give(c, "uri")
        if name == "client" and k == 7:
            return give(c, "op", "response")
        if name == "op" and k == 7:
            return put(b, 1)
        if name == "op" and k == 10:
            if data[a] == "response":
                return give(b, "response")
            return put(b, self.hs(json.dumps(self.msg)))
        if name == "response" and k == 16:
            return put(b, 200)
        if name == "response" and k == 6 and data[a] is None:
            data[a] = "closing"
            return give(b, "content")
        if name == "content" and k == 10:
            return give(b, "op", "string")
        if name in ("response", "client") and k == 6:
            return
        if name == "CryptographicBufferFactory":
            if k == 11:
                return give(c, "buf", bytes.fromhex(s(b)))
            if k == 13:
                return give(c, "buf", base64.b64decode(s(b)))
            if k == 9:
                return give(d, "buf", self.read(c, b))
        if name == "buf" and k == 7:
            return put(b, len(data[a]))
        if name == "buf" and k == 3:
            return put(b, self.alloc(data[a]))
        if name == "SymmetricKeyAlgorithmProviderFactory" and k == 6:
            assert s(b) == "AES_GCM"
            return give(c, "aes")
        if name == "aes" and k == 8:
            return give(c, "key", data[b])
        if name == "CryptographicEngineFactory" and k == 9:
            try:
                plain = AESGCM(data[b]).decrypt(
                    data[d], data[c] + data[sp[0]], data[sp[1]]
                )
            except Exception:
                return 0x80090006
            if self.replacement:
                msg = json.loads(plain)
                plain = encode(self.replacement(msg))
            return give(sp[2], "buf", plain)
        if name == "XmlDocument" and k == 6:
            data[a] = ET.fromstring(s(b))
            return
        if name in ("TileUpdateManagerFactory", "BadgeUpdateManagerFactory") and k == 6:
            return give(b, "tileUpdater" if name.startswith("Tile") else "badgeUpdater")
        if name in ("TileNotificationFactory", "BadgeNotificationFactory") and k == 6:
            return give(
                c, "tileNotice" if name.startswith("Tile") else "badgeNotice", data[b]
            )
        if name in ("tileUpdater", "badgeUpdater") and k in (6, 7):
            tile = name == "tileUpdater"
            log = self.tiles if tile else self.badges
            if k == 7:
                log.append(None)
                return
            assert self.objects[b] == ("tileNotice" if tile else "badgeNotice")
            root = data[b]
            assert tile, "OS badge would add the black circle"
            assert root.tag == "tile" and len(root) == 1
            visual = root.find("visual")
            if visual.find("binding/image") is not None:
                if self.rejectV3 and visual.get("version") == "3":
                    return 0x80070057
                lines = self.collectImages(visual)
            else:
                assert (
                    visual.attrib == {"version": "2", "branding": "none"}
                    and len(visual) == 2
                )
                lines = {}
                for bind, key, template, n in zip(
                    visual,
                    ("medium", "wide"),
                    ("TileSquare150x150Text03", "TileWide310x150Text05"),
                    (4, 5),
                ):
                    assert (
                        bind.tag == "binding"
                        and bind.attrib == {"template": template}
                        and len(bind) == n
                    )
                    for idx, line in enumerate(bind, 1):
                        assert (
                            line.tag == "text"
                            and line.attrib == {"id": str(idx)}
                            and len(line) == 0
                        )
                        assert line.text and len(line.text.splitlines()) == 1
                    lines[key] = [line.text.strip() for line in bind]
                assert lines["medium"][-1] == lines["wide"][-1]
            self.tileOrders.append(self.orders.copy())
            if self.failTile:
                return 0x80004005
            self.tiles.append(lines)
            if self.switchDuringPublish:
                self.settings[self.switchDuringPublish] = "yes"
                self.switchDuringPublish = None
            return
        if name == "ToastNotificationFactory" and k == 6:
            return give(c, "toast", data[b])
        if name == "ToastNotificationManagerFactory" and k == 6:
            return give(b, "notifier")
        if name == "notifier" and k == 8:
            return put(b,0)
        if name == "notifier" and k == 6:
            self.orders.append("toast")
            self.toasts.append(" ".join(data[b].itertext()))
            return
        return self.uiCalls(name, k, a, b, c, d, sp)

    def uiCalls(self, name, k, a, b, c, d, sp):
        put = self.put
        obj = self.obj
        data = self.payload
        s = self.string

        def give(dest, kind, value=None):
            put(dest, obj(kind, value))

        if name == "CoreApplicationFactory" and k == 13:
            self.source = b
            return
        if name == "coreWindow" and k == 9:
            return give(b, "dispatch")
        if name == "coreWindow" and k == 18:
            return
        if name == "dispatch" and k == 7:
            assert b == 3
            return
        if name == "MessageDialogFactory" and k == 7:
            self.dialog = s(b)
            return give(d, "dialog")
        if name == "dialog" and k == 15:
            return give(b, "dialogOp")
        if name == "ApplicationFactory":
            self.startedXaml = True
            if self.failStart:
                return 0x80040154
            if k == 7:
                self.initializer = b
                return
            if k == 6:
                self.app = b
                give(c, "inner")
                give(d, "application")
                return
        if name == "application" and k == 11:
            self.handlers["Exception"] = b
            return
        if name == "Args" and k == 6:
            return put(b, getattr(self, "exceptionCode", 0x8000FFFF))
        if name == "application" and k == 10:
            assert b == 1
            return
        if name == "WindowFactory" and k == 6:
            return give(b, "window")
        if name == "StatusBarFactory" and k == 6:
            assert self.activated
            if self.occlusion is None:
                return 0x80040154
            return give(b, "statusBar")
        if name == "statusBar" and k == 15:
            self.u.mem_write(b, struct.pack("<ffff", *self.occlusion))
            return
        if name == "Border" and k == 15:
            # Windows ARM passes the four doubles in XAML Thickness in D0-D3.
            self.padding = struct.unpack(
                "<dddd",
                struct.pack(
                    "<QQQQ",
                    *(
                        self.u.reg_read(i)
                        for i in (
                            UC_ARM_REG_D0,
                            UC_ARM_REG_D1,
                            UC_ARM_REG_D2,
                            UC_ARM_REG_D3,
                        )
                    ),
                ),
            )
            return
        if name == "Border" and k == 17:
            self.child = self.objects[b]
            assert self.child in ("TextBlock", "Grid")
            return
        if name == "window":
            if k == 7:
                self.u.mem_write(b, b"\1")
                return
            if k == 16:
                self.handlers["Resized"] = b
                return
            if k == 9:
                assert not hasattr(self, "visible")
                self.visible = self.objects[b]
                return
            if k == 18:
                self.handlers["Visible"] = b
                return
            if k == 20:
                self.activated = True
                return
        if name == "XamlReaderFactory" and k == 6:
            assert self.activated
            if self.failPage:
                return 0x802B000A
            x = ET.fromstring(s(b))
            kind = x.tag.split("}")[1]
            if kind == "Storyboard":
                assert self.child == "Grid" and not self.basic
                self.stories.append(x)
                if self.failMotion == "parse":
                    return 0x802B000A
                assert len(x) in (2, 4)
                return give(c, "motion", dict(xml=x, targets={}, listening=False))
            names = {
                u.attrib[
                    "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
                ]: u.tag.split("}")[1]
                for u in x.iter()
                if "{http://schemas.microsoft.com/winfx/2006/xaml}Name" in u.attrib
            }
            xn = "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
            if kind == "Grid" and x.get(xn) == "InboxTitle":
                assert not self.basic
                if self.titleProblem == "parse":
                    return 0x802B000A
                verify_heading(x, xn)
                return give(c, "customHeader", names)
            if kind == "Grid":
                assert x.get("Background") == "#FF000000"
                self.basic = "TabAll" in names
                settings = next(el for el in x if el.get(xn) == "Settings")
                panel = settings.find("{*}StackPanel")
                pick = next(el for el in panel if el.get(xn) == "TileFont")
                assert panel[list(panel).index(pick) - 1].get(xn) == "LiveTile"
                if self.basic:
                    assert (
                        names["TileFont"] == "ToggleSwitch"
                        and pick.get("Header") == "use local tile font"
                    )
                else:
                    assert (
                        names["TileFont"] == "ComboBox"
                        and pick.get("Header") == "tile font"
                    )
                    assert [
                        el.get("Content") for el in pick.findall("{*}ComboBoxItem")
                    ] == ["Segoe WP", "Local font"]
                scene = next(el for el in x if el.get(xn) == "InboxView")
                assert (
                    scene.get("Grid.RowSpan") == "2"
                    and scene.get("Visibility") == "Collapsed"
                )
                assert [
                    r.get("Height") for r in scene.find("{*}Grid.RowDefinitions")
                ] == ["*", "Auto", "Auto"]
                hub = next(el for el in scene if el.get(xn) == "Hub")
                actions = next(el for el in scene if el.get(xn) == "Actions")
                assert (
                    hub.get("Visibility", "Visible")
                    == actions.get("Visibility", "Visible")
                    == "Visible"
                )
                assert actions.get("Grid.Row") == "2"
                assert (
                    next(el for el in scene if el.get(xn) == "Status").get("Grid.Row")
                    == "1"
                )
                if self.basic:
                    assert hub.tag.endswith("}Grid")
                    verify_heading(hub.find("{*}Grid"), xn)
                    self.headerMode = "tabs"
                else:
                    assert hub.tag.endswith("}Pivot")
                    assert hub.get("Title") == "POCKET INBOX"
                    assert "LastSync" not in names
                    assert [i.get("Header") for i in hub.findall("{*}PivotItem")] == [
                        "all",
                        "unread",
                        "apps",
                    ]
                    self.headerMode = "plain"
                if self.basic:
                    assert not x.findall(".//{*}AppBarButton")
                    assert "StaticResource InboxRow" not in s(b)
                else:
                    key = "{http://schemas.microsoft.com/winfx/2006/xaml}"
                    style = x.find("./{*}Grid.Resources/{*}Style")
                    assert (
                        style.get(key + "Key") == "InboxRow"
                        and style.get("TargetType") == "ListViewItem"
                    )
                    assert {v.get("Property"): v.get("Value") for v in style} == {
                        "HorizontalAlignment": "Stretch",
                        "HorizontalContentAlignment": "Stretch",
                    }
                    lists = x.findall(".//{*}ListView")
                    assert {v.get(key + "Name") for v in lists} == {
                        "All",
                        "Unread",
                        "Apps",
                        "Matches",
                    }
                    assert all(
                        v.get("ItemContainerStyle") == "{StaticResource InboxRow}"
                        for v in lists
                    )
                    panel = actions
                    assert (
                        panel.get("Orientation") == "Horizontal"
                        and panel.get("HorizontalAlignment") == "Center"
                    )
                    assert panel.get("Grid.Row") == "2" and len(panel) == 3
                    assert all(
                        el.tag.endswith("}AppBarButton")
                        and el.get("IsCompact") == "True"
                        and el.get("Label") == el.get("AutomationProperties.Name")
                        and int(el.get("MinHeight")) >= 48
                        for el in panel
                    )
                    self.actions = [
                        (el.get(key + "Name"), el.get("Icon"), el.get("Label"))
                        for el in panel
                    ]
                    assert self.actions == [
                        ("Refresh", "Sync", "sync"),
                        ("Search", "Find", "search"),
                        ("Options", "Setting", "settings"),
                    ]
                    assert sum(int(el.get("Width")) for el in panel) <= 320
            if kind == "DataTemplate":
                row = x.find("{*}Grid")
                assert row.get("HorizontalAlignment") == "Stretch" and not row.get(
                    "Width"
                )
                assert [
                    e.get("Width") for e in row.find("{*}Grid.ColumnDefinitions")
                ] == ["*", "Auto"]
                labels = {
                    e.get("{http://schemas.microsoft.com/winfx/2006/xaml}Name"): e
                    for e in row.findall("{*}TextBlock")
                }
                assert (
                    labels["Time"].get("HorizontalAlignment") == "Right"
                    and labels["Time"].get("Grid.Column") == "1"
                )
                assert all(
                    labels[n].get("TextTrimming") == "CharacterEllipsis"
                    for n in ("App", "Title", "Preview")
                )
            return give(c, kind, names)
        if name == "Grid" and k == 43:
            self.handlers["Loaded"] = b
            return
        if name == "UISettings" and k == 12:
            self.u.mem_write(b, bytes([self.animations]))
            return
        if name == "PlaneProjection" and k == 19:
            assert (
                struct.unpack("<d", struct.pack("<Q", self.u.reg_read(UC_ARM_REG_D0)))[
                    0
                ]
                == 0.02
            )
            return
        if isinstance(data[a], str) and data[a] in (
            "InboxView",
            "Welcome",
            "Results",
            "Reading",
            "Settings",
            "Confirm",
        ):
            key = data[a]
            if k == 22:
                (self.visibleViews.add if b == 0 else self.visibleViews.discard)(key)
                return
            if k == 15:
                return put(b, self.planes.get(key, 0))
            if k == 16:
                if b:
                    assert self.objects[b] == "PlaneProjection"
                    if self.failMotion == "secondPlane" and self.planes:
                        return 0x80070057
                    self.planes[key] = b
                else:
                    self.planes.pop(key)
                return
            if k == 20:
                (self.blocked.discard if b else self.blocked.add)(key)
                return
        if name == "StoryboardFactory" and k == 12:
            assert self.objects[b] == "track"
            ref, i = data[b]
            if self.failMotion == "target":
                return 0x80070057
            data[ref]["targets"][i] = c
            return
        if name == "tracks" and k == 6:
            return give(c, "track", (data[a], b))
        if name == "motion":
            rec = data[a]
            if k == 6:
                return give(b, "tracks", a)
            if k == 18:
                rec["handler"] = b
                rec["listening"] = True
                self.u.mem_write(c, struct.pack("<Q", 0x1234567800001357))
                return
            if k == 19:
                assert c == 0x1357 and d == 0x12345678
                rec["listening"] = False
                return
            if k == 8:
                assert not rec["listening"]
                if self.playing == a:
                    self.playing = None
                return
            if k == 9:
                assert not self.playing and rec["listening"]
                tracks = rec["xml"]
                targets = rec["targets"]
                assert len(tracks) == len(targets)
                src, dst = (data[targets[i]] for i in (0, 1))
                assert self.blocked == {src} and self.visibleViews == {src, dst}
                props = [e.attrib["Storyboard.TargetProperty"] for e in tracks]
                assert props[:2] == ["Opacity", "Opacity"]
                assert tracks[0].get("From") == "1" and tracks[0].get("To") == "0"
                assert (
                    tracks[1][0].get("Value") == "0"
                    and tracks[1][-1].get("Value") == "1"
                )

                def ms(t):
                    assert t.startswith("0:0:0")
                    return round(1000 * float(t.split(":")[-1]))

                fade_times = (
                    ms(tracks[0].get("Duration")),
                    *(ms(k.get("KeyTime")) for k in tracks[1]),
                )
                assert [float(k.get("Value")) for k in tracks[1]] == [
                    0,
                    0,
                    0.57,
                    0.86,
                    1,
                ]
                assert (
                    tracks[0].find(".//{*}QuadraticEase").get("EasingMode") == "EaseIn"
                )
                direction = "fade"
                if len(tracks) == 4:
                    assert props[2:] == ["RotationY", "RotationY"]
                    assert self.planes == {src: targets[2], dst: targets[3]}
                    away = int(tracks[2].get("To"))
                    coming = int(tracks[3].get("From"))
                    assert away * coming < 0 and tracks[3].get("To") == "0"
                    assert tracks[3].get("BeginTime") == tracks[1][1].get("KeyTime")
                    # Validate the signed angles and every clock on the compiled storyboard.
                    direction = {(58, -64): "forward", (-54, 58): "back"}[
                        (away, coming)
                    ]
                    expected = {
                        "forward": ((130, 0, 75, 115, 155, 195), 170, 225, 300),
                        "back": ((115, 0, 65, 98, 132, 165), 155, 205, 270),
                    }
                    times, leaving, rotation, total = expected[direction]
                    assert fade_times == times
                    assert ms(tracks[2].get("Duration")) == leaving
                    assert (
                        tracks[3].find(".//{*}QuadraticEase").get("EasingMode")
                        == "EaseOut"
                    )
                    assert ms(tracks[3].get("Duration")) == rotation
                    assert ms(tracks[3].get("BeginTime")) + rotation == total
                    if self.failMotion == "beginTurn":
                        return 0x80004005
                else:
                    assert fade_times == (130, 0, 65, 110, 155, 200)
                if self.failMotion == "begin":
                    return 0x80004005
                self.navigation.append((src, dst, direction))
                self.playing = a
                return
        if name == "UISettings" and k == 18:
            return put(c, 0xAAFFCCFF)
        if name == "SolidColorBrush" and k == 7:
            return
        if name == "DataTemplate" and k == 6:
            assert not self.playing, "creating rows during a transition"
            self.rowLoads += 1
            return give(b, "row", data[a])
        if name == "Pivot" and k == 6:
            assert self.headerMode == "plain"
            return give(b, "value", "POCKET INBOX")
        if name == "Pivot" and k == 7:
            if self.objects[b] == "customHeader":
                if self.titleProblem == "attach":
                    return 0x80004005
                self.headerMode = "grid"
            else:
                assert self.objects[b] == "value" and data[b] == "POCKET INBOX"
                self.headerMode = "plain"
            return
        if name == "Grid" and k == 13:
            self.u.mem_write(b, struct.pack("<d", self.contentWidth))
            return
        if name == "customHeader" and k == 16:
            assert self.headerMode == "grid" and "InboxView" in self.visibleViews
            self.headerWidth = struct.unpack(
                "<d", struct.pack("<Q", self.u.reg_read(UC_ARM_REG_D0))
            )[0]
            return
        if name == "customHeader" and k == 13:
            width = 0 if self.titleProblem == "zeroWidth" else self.headerWidth
            self.u.mem_write(b, struct.pack("<d", width))
            return
        if name == "customHeader" and k == 14:
            self.u.mem_write(b, struct.pack("<d", self.headerHeight))
            return
        if name in ("Grid", "row", "customHeader") and k == 51:
            key = s(b)
            return give(c, data[a][key], key)
        if name == "HardwareButtonsFactory" and k == 6:
            self.handlers["Back"] = b
            return
        if name == "DispatcherTimer":
            if k == 12:
                return
            if k == 7:
                assert c == 1500000
                return
            if k == 9:
                self.handlers["Tick"] = b
                return
            if k == 11:
                return
        if (name, k) in [
            ("AppBarButton", 14),
            ("Button", 14),
            ("ToggleSwitch", 21),
            ("ListView", 16),
            ("ComboBox", 16),
            ("TextBox", 30),
            ("Pivot", 18),
        ]:
            self.handlers[data[a]] = b
            return
        if name == "TextBlock" and k == 27:
            self.calls.append((data[a], s(b)))
            if data[a] == "Title":
                self.titles.append(s(b))
            return
        if name == "TextBlock" and k == 18:
            return give(b, "normalBrush")
        if name == "TextBlock" and k == 19:
            if data[a] == "Title":
                assert not self.playing
                self.colorChanges += 1
                self.lastColor = self.objects[b]
            return
        if k == 22 and data[a] == "Actions":
            raise AssertionError("toolbar detached from the turning inbox")
        if k == 22 and data[a] == "Status":
            self.footer_visible = b == 0
            return
        if k in (22, 23):
            return
        if name == "ScrollViewer" and k == 59:
            return
        if name in ("PasswordBox", "TextBox") and k == 7:
            return
        if name == "TextBox" and k == 46:
            assert not self.playing
            self.focuses += 1
            return
        if name == "Pivot" and k == 12:
            return put(b, self.pivot)
        if name == "PasswordBox" and k == 6:
            return put(b, self.hs(self.password))
        if name == "TextBox" and k == 6:
            return put(b, self.hs(self.search))
        if name == "ToggleSwitch" and k == 7:
            self.toggles[data[a]] = bool(b)
            return
        if name == "ToggleSwitch" and k == 6:
            self.u.mem_write(b, bytes([self.toggles[data[a]]]))
            return
        if name == "ComboBox":
            assert data[a] == "TileFont"
            if k == 6:
                return put(b, self.fontIndex)
            if k == 7:
                assert b in (0, 1)
                self.fontIndex = b
                return
        if name == "ListView":
            if k == 6:
                return put(b, self.selected)
            if k == 7:
                self.selected = b
                return
            if k == 8:
                return give(b, "items", self.vectors.setdefault(data[a], []))
            if k == 27:
                self.scrolled = self.vectors[data[a]].index(b)
                return
        if name == "items":
            if k == 12:
                assert not self.playing
                if self.noRemove:
                    return 0x80004005
                self.removals += 1
                del data[a][b]
                return
            if k == 6:
                return put(c, data[a][b])
            if k == 13:
                data[a].append(b)
                return
            if k == 15:
                assert not self.playing
                self.listClears += 1
                data[a].clear()
                return
        if name == "Args" and k == 7:
            assert b == 1
            self.back = True
            return
        if name == "BackgroundTaskRegistrationFactory" and k == 6:
            return give(b, "registry")
        if name == "registry" and k == 6:
            return give(b, "iterator", 0)
        if name == "iterator":
            if k == 8:
                data[a] += 1
            if k in (7, 8):
                self.u.mem_write(b, bytes([int(data[a] < len(self.tasks))]))
                return
            if k == 6:
                return give(b, "pair", self.tasks[data[a]])
        if name == "pair" and k == 7:
            return give(b, "registration", data[a])
        if name == "registration":
            if k == 7:
                return put(b, self.hs(data[a]))
            if k == 12:
                self.orders.append("remove " + data[a])
                self.tasks.remove(data[a])
                return
        if name == "BackgroundExecutionManagerFactory" and k == 6:
            return give(b, "access")
        if name == "access" and k in (7, 8):
            return put(b, 1)
        if name == "BackgroundTaskBuilder":
            if k == 10:
                assert s(b) == "PocketInboxNativeMinute"
                data[a] = s(b)
                return
            if k == 6:
                assert s(b) == "PocketInbox.Sync"
                return
            if k == 8:
                assert self.objects[b] == "trigger"
                return
            if k == 12:
                if self.failRegistration:
                    return 0x80070005
                self.tasks.append(data[a])
                self.orders.append("register " + data[a])
                return give(b, "registration", data[a])
        if name == "TimeTriggerFactory" and k == 6:
            assert (b, c) == (1, 0)
            return give(d, "trigger")
        raise AssertionError((name, k, a, b, c, d, sp))


if "--banner-only" in sys.argv:
    exercise_banners(Machine, DATA)
    raise SystemExit(0)
exercise(Machine, PACKAGE, DATA)
if "--ink-only" in sys.argv:
    raise SystemExit(0)
exercise_banners(Machine, DATA)

m = Machine()
rc = m.background()
assert rc == 0, hex(rc)
assert (
    m.orders == ["commit", "toast"]
    and "你好 34" in m.toasts[0]
    and "<text> &" in m.toasts[0]
)
state = loads(m.files["mailbox-v1.json"])
assert (
    state["cursor"] == 35
    and len(state["items"]) == 35
    and state["pair"] == DATA["saved"]["pair"]
)
assert b"Chat" not in m.files["mailbox-v1.json"]
assert m.tileOrders == [["commit", "toast"]] and m.badges == [None]
# The first pass intentionally has no rendering component. The shorter
# fallback must preserve privacy and remain useful on such a device.
first = "First line <text> &…"
assert m.tiles == [
    {
        "medium": [first] * 3 + ["33 unread · Synced 11:22"],
        "wide": [first] * 4 + ["33 unread · Synced 11:22"],
    }
], m.tiles
m.msg = DATA["pages"][2]
m.minute = 23
assert m.background() == 0 and len(m.toasts) == 1 and len(m.orders) == 2
assert m.tiles[1]["wide"] == [first] * 4 + ["33 unread · Synced 11:23"]
m.minute = 24
m.msg = {**m.msg, "stream": "0" * 24}
assert m.background() != 0 and len(m.tiles) == 2
print("PASS ARM fallback text, escaped previews and clock on empty and failed polls")
for mode in (
    "quiet",
    "countOnly",
    "badtag",
    "badseq",
    "fileerror",
    "busy",
    "invalid",
    "duplicate",
    "stream",
):
    m = Machine()
    before = m.files["mailbox-v1.json"]
    m.msg = json.loads(json.dumps(m.msg))
    if mode in ("quiet", "countOnly"):
        m.settings[mode] = "yes"
    if mode == "badtag":
        row = m.msg["items"][2]
        row["box"] = ("B" if row["box"][0] == "A" else "A") + row["box"][1:]
    if mode == "badseq":
        m.msg["items"][1]["seq"] = 91
    if mode == "duplicate":
        m.msg["items"][0] = {**DATA["saved"]["items"][0], "seq": 33}
    if mode == "stream":
        m.msg["stream"] = "0" * 24
    if mode == "fileerror":
        m.badmove = True
    if mode == "busy":
        m.busy = True
    if mode == "invalid":
        before = m.files["mailbox-v1.json"] = b"{}"
    r = m.background()
    if mode == "quiet":
        assert not r and not m.toasts and len(m.orders) == 1
        assert first in m.tiles[-1]["medium"]
    elif mode == "countOnly":
        assert (
            not r and "3 new notifications" in m.toasts[0] and "Chat" not in m.toasts[0]
        )
        assert m.tiles[-1]["wide"] == [
            "Pocket Inbox",
            "33 unread",
            "",
            "",
            "Synced 11:22",
        ]
        assert "Chat" not in str(m.tiles)
    elif mode == "duplicate":
        assert not r and len(loads(m.files["mailbox-v1.json"])["items"]) == 34
    else:
        assert (
            (r or mode == "busy")
            and not m.tiles
            and not m.badges
            and not m.toasts
            and before == m.files["mailbox-v1.json"]
        ), mode
print(
    "PASS ARM task, 0.2.1 migration, 35 Android messages, toast privacy, deduplication, failure cases"
)
for mode in (
    "tileOff",
    "failPrivacy",
    "failTile",
    "concurrentOff",
    "concurrentPrivate",
):
    m = Machine()
    if mode == "tileOff":
        m.settings["tileOff"] = "yes"
    elif mode == "failTile":
        m.failTile = True
    elif mode == "failPrivacy":
        m.failPrivacy = True
    else:
        m.switchDuringPublish = "tileOff" if mode == "concurrentOff" else "countOnly"
    assert (
        m.background() == 0
        and m.orders == ["commit", "toast"]
        and loads(m.files["mailbox-v1.json"])["cursor"] == 35
    )
    if mode in ("tileOff", "concurrentOff"):
        assert m.tiles[-1] is None and m.badges[-1] is None
    elif mode == "failTile":
        assert not m.tiles and m.tileOrders and m.badges == [None]
        m.failTile = False
        m.msg = DATA["pages"][2]
        assert m.background() == 0 and m.tiles[-1]["medium"][0] == first
    else:
        assert (
            "Chat" not in str(m.tiles[-1]) and m.tiles[-1]["medium"][1] == "33 unread"
        )
        if mode == "failPrivacy":
            assert "Chat" not in str(m.toasts)
print(
    "PASS ARM shell failure and retry, unavailable settings, tile off and preview changes during sync"
)
m = Machine(ui=True)
m.launch()
assert m.padding == (0, 24, 0, 0), m.padding
assert len(m.actions) == 3
for rect, inset in [
    ((0, 0, 480, 26.5), (0, 26.5, 0, 0)),
    ((0, 0, 24, 400), (24, 0, 0, 0)),
    ((640, 0, 24, 400), (0, 0, 24, 0)),
    ((0, 0, 0, 0), (0, 24, 0, 0)),
    ((0, 0, 400, 666), (0, 24, 0, 0)),
    (None, (0, 24, 0, 0)),
    ((0, 0, 400, 24), (0, 24, 0, 0)),
]:
    m.occlusion = rect
    m.event("Resized")
    assert m.padding == inset, m.padding
    m.event("Visible")
    assert m.padding == inset
print(
    "PASS ARM status bar padding, resize, resume, fallback, four row styles and compact AppBarButtons"
)
assert (
    m.visible == "Border"
    and m.child == "Grid"
    and len(m.titles) == 32
    and "你好 31" in m.titles[0]
)
assert m.tasks == ["PocketInboxNativeMinute"] and m.orders == [
    "register PocketInboxNativeMinute",
    "remove PocketBridgeMinute",
]
m.selected = 2
m.event("All")
assert ("Body", DATA["expected"][29]["body"]) in m.calls
assert json.loads(m.settings["read"]) == [32, 31, 30]
m.event("Back")
assert m.back
m.event("Options")
m.event("ReadAll")
assert len(json.loads(m.settings["read"])) == 32
m.event("Refresh")
assert m.doWork() == 0
m.event("Tick")
assert loads(m.files["mailbox-v1.json"])["cursor"] == 35 and not m.toasts
assert "你好 34" in m.titles[-33]
assert (
    m.tiles[-1]["medium"][0] == first
    and m.tiles[-1]["wide"][-1] == "3 unread · Synced 11:22"
)
assert m.badges[-1] is None
print(
    "PASS ARM foreground launch, one window, native controls, read flags, Back, sync, one-minute timer handoff"
)
m = Machine(ui=True)
m.failRegistration = True
m.launch()
assert m.tasks == ["PocketBridgeMinute"] and not m.orders
print("PASS ARM registration failure leaves the old registration alone")

m = Machine(ui=True)
m.launch()
m.pivot = 1
m.titles.clear()
m.event("Hub")
assert len(m.titles) == 12
m.event("Tick")
m.event("Tick")
assert len(m.titles) == 30
m.titles.clear()
m.pivot = 2
m.event("Hub")
assert m.titles == ["Chat"]
m.selected = 0
m.event("Apps")
assert ("ResultTitle", "Chat") in m.calls
m.event("Back")
m.event("Search")
m.completeMotion()
m.titles.clear()
m.search = "你好 19"
m.event("Query")
m.time += 300
m.event("Tick")
assert len(m.titles) == 1 and "你好 19" in m.titles[0]
m.event("Back")
m.event("Options")
assert all(m.toggles.values())
m.toggles["Previews"] = False
m.event("Previews")
assert m.settings["countOnly"] == "yes"
assert m.tiles[-1]["medium"] == ["Pocket Inbox", "30 unread", "", "Not synced"]
m.toggles["Automatic"] = False
m.event("Automatic")
assert not m.tasks
m.event("Clear")
m.event("Cancel")
assert len(loads(m.files["mailbox-v1.json"])["items"]) == 32
m.event("Clear")
m.event("Accept")
m.doWork()
m.event("Tick")
state = loads(m.files["mailbox-v1.json"])
assert (
    state["cursor"] == 32
    and m.tiles[-1] is None
    and m.badges[-1] is None
    and state["items"] == []
    and state["pair"] == DATA["saved"]["pair"]
)
m.event("Options")
m.event("Forget")
m.event("Accept")
m.doWork()
m.event("Tick")
state = loads(m.files["mailbox-v1.json"])
assert state["cursor"] == 0 and state["items"] == [] and not state["pair"]
assert m.tiles[-1] is None and m.badges[-1] is None
print(
    "PASS ARM unread and app pivots, search, previews, timer stop, clear, cancel, unpair"
)
m = Machine(ui=True)
del m.files["mailbox-v1.json"]
m.settings = {}
m.tasks = []
m.msg = DATA["pages"][0]
m.launch()
assert not m.tasks
m.password = "broken"
m.event("Connect")
m.doWork()
m.event("Tick")
assert "mailbox-v1.json" not in m.files
m.password = DATA["saved"]["pair"]
m.event("Connect")
m.doWork()
m.event("Tick")
assert loads(m.files["mailbox-v1.json"])["cursor"] == 32 and m.tasks == [
    "PocketInboxNativeMinute"
]
assert m.tiles[-1]["medium"][0] == first and m.tiles[-1]["wide"][-1].startswith(
    "32 unread"
)
print("PASS ARM first pairing, invalid code, full relay page")

m = Machine(ui=True)
m.failStart = True
m.run(m.start)
assert "0x80040154" in m.settings[m.bootKey]
m.checkRecovery("start XAML")
m = Machine(ui=True)
m.run(m.start)
assert m.invoke(m.initializer, 3, 0) == 0
m.checkRecovery("launch callback")
m.event("Exception")
m.checkRecovery("0x8000FFFF")
m = Machine(ui=True)
m.boot()
assert not m.checkRecovery("first dispatcher tick").basic
m.failPage = True
m.event("Tick")
assert not m.checkRecovery("local snapshot ready").basic
m.event("Tick")
assert "0x802B000A" in m.settings[m.bootKey]
simple = m.checkRecovery("inbox XAML")
assert simple.basic and "Hub" not in simple.handlers and simple.headerMode == "tabs"
assert any("你好 31" in v for name, v in simple.calls if name is None)
simple.calls.clear()
simple.event("TabUnread")
assert len([v for name, v in simple.calls if name is None and "你好" in v]) == 30
simple.event("TabAll")
simple.selected = 2
simple.event("All")
assert ("Body", DATA["expected"][29]["body"]) in simple.calls
assert not simple.stories
print("PASS interrupted starts, next-launch system report, fallback tabs and details")

m = Machine(ui=True)
old = m.files.copy()
m.boot()
for _ in range(6):
    m.event("Tick")
assert not m.titles and not m.orders and m.files == old
m.exceptionCode = 0x80004003
m.event("Exception")
assert all(
    x in m.settings[m.bootKey]
    for x in ("wait for grid layout", "XAML exception", "0x80004003")
)
simple = m.checkRecovery("0x80004003")
assert (
    simple.basic
    and simple.files == {**old, simple.marker: b""}
    and simple.markerHandle is None
    and simple.tasks == ["PocketInboxNativeMinute"]
)
simple.event("TabApps")
simple.selected = 0
simple.event("Apps")
assert ("ResultTitle", "Chat") in simple.calls
print(
    "PASS delayed Loaded, injected XAML E_POINTER, unchanged mailbox and simpler list"
)

m = Machine(ui=True)
m.boot()
for _ in range(42):
    m.event("Tick")
assert "0x800705B4" in m.settings[m.bootKey] and not m.orders
assert m.checkRecovery("wait for grid layout").basic
m = Machine(ui=True)
m.busy = True
m.boot()
t = m.time
for _ in range(4):
    m.event("Tick")
assert m.settings[m.bootKey].startswith("40 ") and m.time == t and not m.orders
m.busy = False
m.event("Tick")
assert m.settings[m.bootKey].startswith("48 ")
m = Machine(ui=True)
m.files["mailbox-v1.json"] = b"{"
old = m.files.copy()
m.boot()
m.event("Tick")
assert "0x8004F013" in m.settings[m.bootKey] and m.files == old and not m.orders
assert "43  parse mailbox" in m.settings[m.bootKey]
m.checkRecovery("0x8004F013", retry=False)
print("PASS layout timeout, lock retry with no sleep, damaged mailbox left untouched")

m = Machine(ui=True)
m.settings["PocketInbox.0316.Launch"] = "50  wait for grid layout"
m.settings["native.stopped"] = "yes"
m.tasks = []
saved = loads(m.files["mailbox-v1.json"])
original = saved["items"]
saved["items"] = [dict(original[i % len(original)], seq=200 - i) for i in range(200)]
saved["cursor"] = 200
m.files["mailbox-v1.json"] = encode(saved)
m.launch()
assert not m.basic and not m.tasks and len(m.titles) == 33 and m.titles[-1] == "more…"
m.titles.clear()
m.selected = 32
m.event("All")
assert len(m.titles) == 33 and len(m.vectors["All"]) == 65 and m.scrolled == 32
print("PASS prior launch marker ignored, 200 cached messages, paging and disabled sync")

m = Machine(ui=True)
m.launch()
assert not m.stories and m.visibleViews == {"InboxView"}
m.event("Hub")
assert not m.stories
m.selected = 0
m.event("All")
assert m.navigation[-1] == ("InboxView", "Reading", "forward")
firstTurn = m.playing
m.event("Back")
assert m.navigation[-1] == ("Reading", "InboxView", "back")
second = m.playing
m.completeMotion(firstTurn)
assert m.playing == second and m.blocked == {"Reading"}
m.completeMotion()
assert m.visibleViews == {"InboxView"}
m.event("Search")
assert m.navigation[-1] == ("InboxView", "Results", "forward")
m.completeMotion()
m.selected = 0
m.event("Matches")
assert m.navigation[-1] == ("Results", "Reading", "forward")
m.completeMotion()
m.event("MarkUnread")
assert m.navigation[-1] == ("Reading", "Results", "back")
m.completeMotion()
m.event("Back")
m.completeMotion()
assert m.visibleViews == {"InboxView"}
m.event("Options")
assert m.navigation[-1] == ("InboxView", "Settings", "forward")
m.completeMotion()
m.event("Clear")
assert m.navigation[-1] == ("Settings", "Confirm", "forward")
m.completeMotion()
m.event("Cancel")
assert m.navigation[-1] == ("Confirm", "Settings", "back")
m.event("Resized")
assert (
    m.visibleViews == {"Settings"} and not m.blocked and not m.planes and not m.playing
)
m.event("Back")
m.event("Visible")
assert (
    m.visibleViews == {"InboxView"} and not m.blocked and not m.planes and not m.playing
)
m.event("Options")
story = m.playing
assert story
m.time += 480
m.event("Tick")
assert m.playing == story
m.time += 500
m.event("Tick")
assert (
    m.visibleViews == {"Settings"} and not m.blocked and not m.planes and not m.playing
)
m.animations = False
n = len(m.stories)
m.event("Back")
assert len(m.stories) == n and m.visibleViews == {"InboxView"}
print(
    "PASS entry and menu rotation, forward 300 ms, back 270 ms, fade 200 ms, rapid Back, stale callbacks, nested search, cancellation, timeout and reduced motion"
)
for failure in ["parse", "secondPlane", "beginTurn", "target", "begin"]:
    m = Machine(ui=True)
    m.launch()
    m.failMotion = failure
    m.event("Options")
    if failure in ("secondPlane", "beginTurn"):
        assert m.navigation == [("InboxView", "Settings", "fade")]
        m.completeMotion()
    assert (
        not m.planes
        and not m.blocked
        and not m.playing
        and m.visibleViews == {"Settings"}
    )
    m.event("Back")
    if m.playing:
        m.completeMotion()
    assert (
        not m.planes
        and not m.blocked
        and not m.playing
        and m.visibleViews == {"InboxView"}
    )
print(
    "PASS injected storyboard failures, fade and immediate fallback with input restored"
)


def check_sync(m, expected, footer):
    fields = dict(m.calls)
    assert m.headerMode == "grid"
    assert fields["LastSync"] == expected, fields["LastSync"]
    assert fields["Status"].startswith(footer) if footer else not fields.get("Status")
    assert m.footer_visible == bool(footer)
    assert all("Synced " not in txt for name, txt in m.calls if name == "Status")


# Synthetic wall clock is 11:22 UTC. Refresh settings without any change in message count.
def instant(minute):
    return int(datetime(2027, 1, 1, 11, minute, tzinfo=timezone.utc).timestamp() * 1000)


m = Machine(ui=True)
saved = loads(m.files["mailbox-v1.json"])
saved.update(more=False, lastOK=instant(17), lastAttempt=instant(17))
m.files["mailbox-v1.json"] = encode(saved)
m.launch()
check_sync(m, "Synced 11:17", "")
for minute, success, error in [(19, 19, 0), (20, 19, 0x80072EE2)]:
    m.settings["native.status"] = "/".join(
        map(
            str,
            [
                saved["stream"],
                saved["cursor"],
                instant(success),
                instant(minute),
                instant(minute),
                error,
            ],
        )
    )
    m.time += 10001
    m.event("Tick")
    assert m.doWork() == 0
    m.event("Tick")
    check_sync(m, "Synced 11:19", "Sync timed out." if error else "")
m.event("Refresh")
check_sync(m, "Synced 11:19", "Syncing…")
assert m.doWork() == 0
m.event("Tick")
check_sync(m, "Synced 11:22", "")
for i in (1, 2, 0):
    m.pivot = i
    m.event("Hub")
    check_sync(m, "Synced 11:22", "")
m.event("Options")
m.toggles["Automatic"] = False
m.event("Automatic")
m.event("Back")
check_sync(m, "Synced 11:22", "Automatic sync off")
m = Machine(ui=True)
m.launch()
check_sync(m, "Not synced", "More on relay")
m = Machine(ui=True)
del m.files["mailbox-v1.json"]
m.tasks = []
m.launch()
check_sync(m, "", "")
print(
    "PASS right-aligned Pivot title, background and manual timestamps, errors, initial pairing and idle footer"
)

# Exercise the native title's actual dimensions, including a delayed layout.
m = Machine(ui=True)
m.contentWidth = 0
m.launch()
assert m.headerMode == "grid" and m.headerWidth is None
for w in (320, 400, 640, 375.5):
    m.contentWidth = w
    m.event("Resized")
    m.event("Tick")
    assert m.headerMode == "grid" and m.headerWidth == w - 38
    m.event("Tick")
m.event("Options")
m.completeMotion()
m.headerHeight = 0
m.event("Resized")
for _ in range(4):
    m.event("Tick")
assert m.headerMode == "grid"
m.event("Back")
m.completeMotion()
m.event("Tick")
m.event("Tick")
m.headerHeight = 24
m.event("Tick")
assert m.headerMode == "grid"

for mode in ("parse", "attach", "zeroWidth", "zeroHeight"):
    m = Machine(ui=True)
    m.titleProblem = mode
    if mode == "zeroHeight":
        m.headerHeight = 0
    saved = loads(m.files["mailbox-v1.json"])
    saved.update(more=False, lastOK=instant(17), lastAttempt=instant(17))
    m.files["mailbox-v1.json"] = encode(saved)
    m.launch()
    assert (
        m.headerMode == "plain"
        and m.footer_visible
        and dict(m.calls)["Status"] == "Synced 11:17"
    )
    m.event("Refresh")
    assert dict(m.calls)["Status"] == "Syncing…"
    assert m.doWork() == 0
    m.event("Tick")
    assert m.headerMode == "plain" and dict(m.calls)["Status"] == "Synced 11:22"
print(
    "PASS title width after resize, hidden and delayed layout, original Pivot title restored after markup, attachment and zero-size failures"
)


# Warm the idle slots. The controller never reuses a subscribed storyboard.
def idle(m, n=4):
    for _ in range(n):
        m.time += 150
        m.event("Tick")


m = Machine(ui=True)
m.launch()
idle(m)
assert len(m.stories) == 2
base = m.vectors["All"].copy()
c = m.listClears
loadsBefore = m.rowLoads
m.selected = 2
m.event("All")
assert m.readWrites == 1 and len(m.stories) == 2
m.completeMotion()
changes = m.colorChanges
m.event("Back")
assert len(m.stories) == 2 and m.lastColor == "normalBrush"
assert m.colorChanges == changes + 1 and m.rowLoads == loadsBefore
assert m.vectors["All"] == base and m.listClears == c
# A redundant selection event when the pivot becomes visible must not stop the turn.
story = m.playing
m.event("Hub")
assert m.playing == story
m.completeMotion()
idle(m)
m.selected = 2
m.event("All")
assert m.readWrites == 1
m.completeMotion()
m.event("MarkUnread")
assert (
    m.lastColor == "SolidColorBrush" and m.readWrites == 2 and m.vectors["All"] == base
)
m.completeMotion()
m.event("Options")
m.completeMotion()
m.event("Back")
assert m.rowLoads == loadsBefore and m.listClears == c
m.completeMotion()
print(
    "PASS warm turns avoid parsing, preserve row identity and update only changed read colors"
)

# A long first search draws the viewport first. Filling it, focusing the
# text field and applying relay changes must all wait until the turn ends.
m.event("Search")
assert m.focuses == 0 and len(m.vectors["Matches"]) == 12
idle(m, 1)
assert m.focuses == 0 and len(m.vectors["Matches"]) == 12 and m.playing
m.completeMotion()
assert m.focuses == 1
idle(m)
old = m.vectors["Matches"].copy()
assert len(old) == 32
m.selected = 2
m.event("Matches")
m.completeMotion()
m.event("Back")
m.completeMotion()
assert m.vectors["Matches"] == old and m.focuses == 1
m.event("Back")
m.completeMotion()
m.event("Search")
assert m.vectors["Matches"] == old
stale = m.playing
m.event("Back")
m.completeMotion(stale)
assert m.focuses == 1 and m.playing
m.completeMotion()
m.event("Refresh")
m.selected = 3
m.event("All")
m.completeMotion()
m.event("Back")
assert m.doWork() == 0
idle(m, 1)
assert m.playing and m.vectors["All"] == base
m.completeMotion()
idle(m)
assert m.vectors["All"] != base and "你好 34" in m.titles[-33]
print(
    "PASS staged search, keyboard after completion, stale callback isolation and deferred sync while returning"
)

# Removing a newly read entry in Unread must preserve every surviving row.
for rejected in (False, True):
    m = Machine(ui=True)
    m.launch()
    m.pivot = 1
    m.event("Hub")
    idle(m)
    rows = m.vectors["Unread"].copy()
    assert len(rows) == 30
    m.noRemove = rejected
    m.selected = 2
    m.event("Unread")
    m.completeMotion()
    m.event("Back")
    m.completeMotion()
    idle(m)
    if not rejected:
        assert m.removals == 1 and m.vectors["Unread"] == rows[:2] + rows[3:]
    assert len(m.vectors["Unread"]) == 29
    m.selected = 2
    m.event("Unread")
    assert dict(m.calls)["Body"] == DATA["expected"][26]["body"]
print("PASS Unread removal, selection indices and fallback if RemoveAt fails")

m = Machine(ui=True)
m.animations = False
m.launch()
idle(m)
assert not m.stories
m.event("Search")
assert m.focuses == 1 and not m.stories and len(m.vectors["Matches"]) == 32
m.event("Back")
m.animations = True
m.event("Options")
assert m.playing
m.completeMotion()

m = Machine(ui=True)
m.launch()
m.failMotion = "parse"
idle(m)
assert len(m.stories) == 1 and not m.playing
m.failMotion = None
m.event("Options")
assert m.playing
m.completeMotion()
print("PASS motion off, instant focus and recovery from failed idle preparation")

# First open is offline. A saved sync time must never turn into the launch time.
m = Machine(ui=True)
m.files["mailbox-v1.json"] = encode(
    {
        **DATA["saved"],
        "lastOK": int(
            datetime(2027, 1, 1, 8, 9, tzinfo=timezone.utc).timestamp() * 1000
        ),
    }
)
m.launch()
idle(m)
assert m.tiles[-1]["medium"][0] == first
assert m.tiles[-1]["wide"][-1] == "30 unread · Synced 08:09" and m.badges[-1] is None
m.selected = 2
m.event("All")
m.completeMotion()
idle(m)
assert m.tiles[-1]["wide"][-1].startswith("29 unread")
m.event("MarkUnread")
m.completeMotion()
idle(m)
assert m.tiles[-1]["wide"][-1].startswith("30 unread")
m.event("Options")
m.completeMotion()
assert m.toggles["LiveTile"]
m.toggles["Previews"] = False
m.event("Previews")
assert m.tiles[-1]["medium"] == ["Pocket Inbox", "30 unread", "", "Synced 08:09"]
m.toggles["LiveTile"] = False
m.event("LiveTile")
assert m.settings["tileOff"] == "yes" and m.tiles[-1] is None and m.badges[-1] is None
m.toggles["LiveTile"] = True
m.event("LiveTile")
assert m.settings["tileOff"] == "no" and "Chat" not in str(m.tiles[-1])
m.event("ReadAll")
m.completeMotion()
idle(m)
assert m.badges[-1] is None and m.tiles[-1]["medium"][1] == "All read"
print(
    "PASS ARM offline tile seed, stored clock, unread badge, mark all, live tile settings"
)

# A cleared inbox and a single message must not leave an old second preview.
for count in (0, 1):
    m = Machine()
    m.files["mailbox-v1.json"] = encode(
        {**DATA["saved"], "items": DATA["saved"]["items"][:count], "more": False}
    )
    m.msg = DATA["pages"][2]
    assert m.background() == 0 and not m.toasts
    assert m.tiles[-1]["wide"][2:4] == ["", ""]
    assert m.tiles[-1]["medium"][-1] == "Synced 11:22" and m.badges[-1] is None
    if count:
        assert m.tiles[-1]["wide"][0] == first
    else:
        assert m.tiles[-1]["medium"][1] == "Inbox empty"
print("PASS ARM fallback timestamp and empty or single-message tile layouts")
