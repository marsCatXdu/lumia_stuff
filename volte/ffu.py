"""Read MainOS from the single-store Lumia FFUs in the survey.

The block map uses the final write to a disk address. Only absolute addresses
are needed for the primary GPT and MainOS. Reads never mount or write an image.
"""

import hashlib
import io
import struct
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from dissect.ntfs import NTFS
from dissect.ntfs.mft import Mft, MftRecord
from dissect.ntfs.util import apply_fixup
from replay.prepare import read_part

BLOCK = 128 * 1024
PART = 2 * 1024 * 1024


def aligned(n):
    return (n + BLOCK - 1) // BLOCK * BLOCK


def unpack(fmt, buf, offset=0):
    return struct.unpack_from("<" + fmt, buf, offset)


class MainOS(io.RawIOBase):
    """Expose an NTFS volume backed by verified 128 KiB image blocks."""

    def __init__(self, row, cache, source=None, fetch=False):
        super().__init__()
        self.cache = cache / row["sample"] / "parts"
        self.size = int(row["ffu_bytes"])
        self.url = row["url"]
        self.source = source
        self.fetch = fetch
        self.used = set()
        self.position = 0
        self.get = lru_cache(maxsize=6)(self._part)
        self._index()
        self._open_mft()

    def _part(self, n):
        start = n * PART
        length = min(PART, self.size - start)
        path = self.cache / str(n)
        if self.source is None and path.exists():
            buf = path.read_bytes()
        elif self.source is not None or self.fetch:
            item = {"url": self.url, "file": Path(urlsplit(self.url).path).name}
            buf = read_part(item, start, length, self.source)
        else:
            raise FileNotFoundError(f"Missing cached range {path}")
        if len(buf) != length:
            raise ValueError(f"Short range at {start}")
        if n == 0:
            h, magic, chunk, alg, cat, size = unpack("I12s4I", buf)
            if magic != b"SignedImage " or chunk * 1024 != BLOCK or alg != 32780:
                raise ValueError("Expected a Lumia FFU with SHA-256 and 128 KiB blocks")
            self.hashes = buf[h + cat : h + cat + size]
            self.image_start = aligned(h + cat + size)
            if (
                len(self.hashes) != size
                or size * BLOCK != (self.size - self.image_start) * 32
            ):
                raise ValueError("Unexpected FFU block count")
        for i in range(max(0, self.image_start - start), length, BLOCK):
            j = (start + i - self.image_start) // BLOCK * 32
            if hashlib.sha256(buf[i : i + BLOCK]).digest() != self.hashes[j : j + 32]:
                raise ValueError(f"Block hash mismatch at {start + i} in {self.url}")
        self.used.add(n)
        if self.fetch and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(buf)
        return buf

    @property
    def verified_blocks(self):
        size = sum(min(PART, self.size - n * PART) for n in self.used)
        return (size - self.image_start) // BLOCK

    def _index(self):
        head = self.get(0)
        h, magic, manifest_len, _ = unpack("I12sII", head, self.image_start)
        if magic != b"ImageFlash  ":
            raise ValueError("Missing FFU image header")
        store = aligned(self.image_start + h + manifest_len)
        fields = unpack("I4H192s11I", head, store)
        self.platform = fields[5].rstrip(b"\0").decode()
        block_size, nwrites, write_len, _, validation_len = fields[6:11]
        cursor = store + 248 + validation_len
        end = cursor + write_len
        if block_size != BLOCK or end > len(head):
            raise ValueError("Unsupported store layout")
        payload = aligned(end)
        self.blocks = {}
        for _ in range(nwrites):
            locations, count = unpack("II", head, cursor)
            cursor += 8
            for _ in range(locations):
                mode, index = unpack("II", head, cursor)
                cursor += 8
                if mode == 0:
                    for j in range(count):
                        self.blocks[index + j] = payload + j * BLOCK
                elif mode != 2:
                    raise ValueError("Unsupported disk address mode")
            payload += count * BLOCK
        if payload != self.size or cursor != end:
            raise ValueError("Unexpected FFU write descriptors")
        gpt = self._disk(0, BLOCK)
        if gpt[512:520] != b"EFI PART":
            raise ValueError("Missing GPT")
        lba, n, entry_size = unpack("QII", gpt, 512 + 72)
        for i in range(n):
            p = lba * 512 + i * entry_size
            if (
                gpt[p + 56 : p + 128].decode("utf-16le", errors="replace").rstrip("\0")
                == "MainOS"
            ):
                first, last = unpack("QQ", gpt, p + 32)
                self.base = first * 512
                self.length = (last - first + 1) * 512
                return
        raise ValueError("No MainOS partition")

    def _disk(self, offset, size):
        result = bytearray()
        while size:
            block, in_block = divmod(offset, BLOCK)
            length = min(size, BLOCK - in_block)
            if block in self.blocks:
                part, within = divmod(self.blocks[block] + in_block, PART)
                result.extend(self.get(part)[within : within + length])
            else:
                result.extend(bytes(length))
            size -= length
            offset += length
        return bytes(result)

    def tell(self):
        return self.position

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, offset, whence=0):
        pos = offset + (0, self.position, self.length)[whence]
        if pos < 0:
            raise ValueError("Negative position")
        self.position = pos
        return pos

    def read(self, size=-1):
        remaining = max(0, self.length - self.position)
        data = self._disk(
            self.base + self.position, remaining if size < 0 else min(size, remaining)
        )
        self.position += len(data)
        return data

    def _open_mft(self):
        boot = self._disk(self.base, 512)
        if boot[3:11] != b"NTFS    ":
            raise ValueError("Expected an NTFS MainOS")
        cluster = unpack("H", boot, 11)[0] * boot[13]
        start = self.base + unpack("Q", boot, 48)[0] * cluster
        record = MftRecord.from_bytes(self._disk(start, 1024))
        if len(record.dataruns()) != 1:
            raise ValueError("This reader expects a contiguous NTFS file table")
        table = self._disk(start, record.size())
        ntfs = NTFS(boot=io.BytesIO(boot))
        ntfs.fh = self
        self.mft = ntfs.mft = Mft(io.BytesIO(table), ntfs=ntfs)
        self.files = index_names(table)

    def file(self, path):
        rec = self.mft.get(self.files[path])
        data = rec.open().read()
        if len(data) != rec.size():
            raise ValueError(f"Truncated file {path}")
        return data

    def close(self):
        self.get.cache_clear()
        super().close()


def index_names(table):
    """Index allocated FILE_NAME attributes, preserving non-DOS hard links."""
    names = {}
    for offset in range(0, len(table), 1024):
        record = table[offset : offset + 1024]
        if record[:4] != b"FILE" or not unpack("H", record, 22)[0] & 1:
            continue
        record = apply_fixup(record)
        at = unpack("H", record, 20)[0]
        links = []
        while at < 1016:
            attr, length = unpack("II", record, at)
            if attr == 0xFFFFFFFF or not length:
                break
            if attr == 0x30:
                start = at + unpack("H", record, at + 20)[0]
                count, namespace = unpack("BB", record, start + 64)
                name = record[start + 66 : start + 66 + count * 2].decode(
                    "utf-16le", "replace"
                )
                parent = unpack("Q", record, start)[0] & 0xFFFFFFFFFFFF
                links.append((name, parent, namespace))
            at += length
        if links:
            names[offset // 1024] = [e for e in links if e[2] != 2] or links[:1]

    def parent_path(n, depth=0):
        if n == 5:
            return ""
        if n not in names or depth > 40:
            raise ValueError(f"Unresolved NTFS parent record {n}")
        name, parent, _ = names[n][0]
        return parent_path(parent, depth + 1) + "/" + name

    return {
        parent_path(parent) + "/" + name: n
        for n, links in names.items()
        for name, parent, _ in links
    }
