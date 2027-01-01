"""Check all delivered payload hashes without executing any component."""
from pathlib import Path, PurePosixPath
import hashlib
import re
import sys


def main():
    root = Path(__file__).resolve().parent
    manifest = root / "SHA256SUMS.txt"
    if not manifest.exists():
        sys.exit("No manifest. Run this from the complete main checkout or its extracted ZIP.")
    checked = set()
    for row in manifest.read_text(encoding="utf-8").splitlines():
        digest, _, file = row.partition("  ")
        p = PurePosixPath(file)
        if (not re.fullmatch("[a-f0-9]{64}", digest) or p.is_absolute()
                or ".." in p.parts or not p.parts or "\\" in file or ":" in file
                or file in checked or p.as_posix() != file):
            sys.exit("Malformed or repeated manifest entry")
        path = root.joinpath(*p.parts)
        if root not in path.resolve().parents or not path.is_file():
            sys.exit("Missing or unsafe path " + file)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            # Git checkouts can convert command script line endings.
            if p.suffix != ".cmd" or hashlib.sha256(data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest() != digest:
                sys.exit("Content mismatch for " + file)
        checked.add(file)
    if not checked:
        sys.exit("Empty manifest")
    # A checkout has Git metadata beside the payload. Only skip the root .git entry.
    extra = []
    for entry in root.iterdir():
        if entry.name == ".git" or entry == manifest:
            continue
        paths = entry.rglob("*") if entry.is_dir() and not entry.is_symlink() else (entry,)
        for path in paths:
            if path.is_file() and path.relative_to(root).as_posix() not in checked:
                extra.append(path)
    print(f"Verified {len(checked)} files. Unlisted files {len(extra)}.")
    if extra:
        sys.exit("Check unlisted files separately before sharing.")


if __name__ == "__main__":
    main()
