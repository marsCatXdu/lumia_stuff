#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Install and test the WP8.1 lab without opening or downloading phone images.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
parts=("$here"/archive/WP81-Linux-Lab.tar.gz.part-{00..07})
archive_sha=3fcb31f769f9fde6ade9cc8f9fd59da0a49d852be57575a718576a750e2b97dd
usage() {
    printf '%s\n' 'Usage: bash rebuild.sh [--prebuilt] NEW_DIRECTORY' \
        '       bash rebuild.sh --check' \
        '       bash rebuild.sh --archive NEW_FILE.tar.gz' \
        'By default, build QEMU from source. Set JOBS to control parallelism.'
}
fail() { printf '%s\n' "$*" >&2; exit 1; }
mode=source
case "${1:-}" in
    --help|-h) usage; exit 0 ;;
    --check) mode=check; shift ;;
    --archive) mode=archive; shift ;;
    --prebuilt) mode=prebuilt; shift ;;
esac
if [[ $mode == check ]]; then
    [[ $# == 0 ]] || { usage >&2; exit 2; }
else
    [[ $# == 1 && -n $1 && $1 != -* ]] || { usage >&2; exit 2; }
fi
(cd "$here" && sha256sum --check SHA256SUMS)
digest=$(cat "${parts[@]}" | sha256sum)
[[ ${digest%% *} == "$archive_sha" ]] || fail 'Wrong SHA-256 for the assembled archive.'
printf 'Verified WP81-Linux-Lab.tar.gz (%s)\n' "$archive_sha"
[[ $mode != check ]] || exit 0
[[ ! -e $1 && ! -L $1 ]] || fail 'Choose a new path. Existing files and labs are left untouched.'
if [[ $mode == archive ]]; then
    (set -C; cat "${parts[@]}" > "$1")
    digest=$(sha256sum < "$1")
    [[ ${digest%% *} == "$archive_sha" ]] || fail 'Archive copy failed verification.'
    exit 0
fi

[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || fail 'Use an x86-64 Linux host.'
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail 'Python 3.11 or newer is required.'
dest=$(realpath -m -- "$1")
if [[ $mode == source ]]; then
    [[ $dest != *[[:space:],:]* ]] || fail 'Use a build path without whitespace, commas or colons.'
    [[ ${JOBS:-6} =~ ^[1-9][0-9]*$ ]] || fail 'JOBS must be a positive integer.'
    for tool in cc git ninja pkg-config; do
        command -v "$tool" >/dev/null || fail "Missing build tool $tool. See README.md."
    done
    pkg-config --print-errors --exists glib-2.0 pixman-1 libpng zlib
fi
mkdir -p -- "$(dirname -- "$dest")"
mkdir -- "$dest"
cd "$dest"
cat "${parts[@]}" | tar -xzf - --strip-components=1 --no-same-owner
sha256sum --check --quiet SHA256SUMS
python3 -m venv .venv
export PATH="$dest/.venv/bin:$PATH"
python3 -m pip install --disable-pip-version-check -r requirements.txt
if [[ $mode == source ]]; then
    python3 -m pip install --disable-pip-version-check setuptools==84.2.1 wheel==0.48.0 packaging==26.4
    # Prevent any unbuilt target from falling back to a packaged binary.
    mv bin shipped-bin
    export GIT_CEILING_DIRECTORIES="$dest"
    python3 build.py --work "$dest/build" -j "${JOBS:-6}"
    # Re-check all delivered files at their current locations after the build.
    mv SHA256SUMS SHA256SUMS.original
    sed 's|  bin/|  shipped-bin/|' SHA256SUMS.original > SHA256SUMS
    sha256sum bin/qemu-system-arm bin/qemu-img bin/qemu-io bin/pc-bios/vgabios-stdvga.bin >> SHA256SUMS
    sha256sum --check --quiet SHA256SUMS
else
    python3 build.py --test-only
fi
python3 -m unittest -v test_lab test_evidence
(cd src && python3 -m unittest discover -s tests)
printf '\nLab ready in %s\n' "$dest"
printf 'cd %q\n. .venv/bin/activate\n' "$dest"
printf 'See README.md for guest preparation and RESULTS.md for the test record.\n'
