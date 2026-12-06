"""Build or copy the JS8Call Normal receive dictionary for FSX V3.0.1 SD card."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import struct
from pathlib import Path
from urllib.request import urlopen

REVISION = "4c592bd9a034f18178a3e7179db92acb14939668"
UPSTREAM = f"https://raw.githubusercontent.com/JS8Call-improved/JS8Call-improved/{REVISION}"
WORD_COUNT = 262144
PAGE_SIZE = 1024
PAGE_COUNT = WORD_COUNT // PAGE_SIZE
SOURCE_SHA256 = "ab2bd62ef594f4629a2c93b6de43f5469b1fd6fe67ebf4d24f915bd11ccef813"
ROW = re.compile(rb'^\s*\{"((?:[^"\\]|\\.)*)"(?:\s*/\*[^\n]*?\*/)?\s*,\s*\d+,\s*(\d+)\}', re.MULTILINE)
ESCAPE = re.compile(rb'\\(x[0-9a-fA-F]+|[0-7]{1,3}|.)')


def unescape(match: re.Match[bytes]) -> bytes:
    escape = match[1]
    if escape.startswith(b"x"):
        return bytes([int(escape[1:], 16)])
    if escape[:1] in b"01234567":
        return bytes([int(escape, 8)])
    return {b"n": b"\n", b"r": b"\r", b"t": b"\t"}.get(escape, escape)


def is_valid_jsc_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    for page in range(PAGE_COUNT):
        if not (path / f"{page:02X}.BIN").is_file():
            return False
    return True


def find_prebuilt_jsc(workspace_root: Path) -> Path | None:
    candidates = [
        workspace_root / "outputs/fxp-v2.1-dev/sd/FTX-1/PLUGINS/DATA/ft8/JSC",
        workspace_root / "work/fxp_build/release_v202/sd/FTX-1/PLUGINS/DATA/ft8/JSC",
        workspace_root / "work/ft8_deep_iso/outputs/fxp-v2.0/sd/FTX-1/PLUGINS/DATA/ft8/JSC",
    ]
    for cand in candidates:
        if is_valid_jsc_dir(cand):
            return cand
    return None


def copy_prebuilt_jsc(src_dir: Path, destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for page in range(PAGE_COUNT):
        name = f"{page:02X}.BIN"
        dst = destination / name
        shutil.copy2(src_dir / name, dst)
        files.append(dst)
    for extra in ("COPYING.TXT", "SOURCE.TXT"):
        s = src_dir / extra
        if s.is_file():
            dst = destination / extra
            shutil.copy2(s, dst)
            files.append(dst)
    return files


def build_js8_dictionary(
    destination: Path,
    source: Path | None = None,
    prebuilt: Path | None = None,
) -> list[Path]:
    if is_valid_jsc_dir(destination):
        return [destination / f"{p:02X}.BIN" for p in range(PAGE_COUNT)]

    if source is None:
        if prebuilt is not None and is_valid_jsc_dir(prebuilt):
            return copy_prebuilt_jsc(prebuilt, destination)
        workspace_root = Path(__file__).resolve().parents[3]
        found = find_prebuilt_jsc(workspace_root)
        if found is not None:
            return copy_prebuilt_jsc(found, destination)

    def load(rel_path: str) -> bytes:
        if source is not None:
            return (source / rel_path).read_bytes()
        with urlopen(f"{UPSTREAM}/{rel_path}", timeout=30) as response:
            return response.read()

    contents = load("JS8_JSC/JSC_map.cpp").replace(b"\r\n", b"\n")
    if hashlib.sha256(contents).hexdigest() != SOURCE_SHA256:
        raise ValueError("JS8 dictionary source does not match JS8Call v3.0.3")
    words = []
    for match in ROW.finditer(contents):
        if int(match[2]) != len(words):
            raise ValueError(f"Unexpected JS8 dictionary index {match[2]!r} at {len(words)}")
        words.append(ESCAPE.sub(unescape, match[1]))
    if len(words) != WORD_COUNT or any(not word for word in words):
        raise ValueError(f"Invalid JS8 dictionary with {len(words)} entries")

    destination.mkdir(parents=True, exist_ok=True)
    files = []
    for page, start in enumerate(range(0, WORD_COUNT, PAGE_SIZE)):
        entries = words[start : start + PAGE_SIZE]
        offsets = [(PAGE_SIZE + 1) * 2]
        for word in entries:
            offsets.append(offsets[-1] + len(word))
        page_path = destination / f"{page:02X}.BIN"
        page_path.write_bytes(
            struct.pack(f"<{PAGE_SIZE + 1}H", *offsets) + b"".join(entries)
        )
        files.append(page_path)
    license_path = destination / "COPYING.TXT"
    license_path.write_bytes(load("LICENSE"))
    source_path = destination / "SOURCE.TXT"
    source_path.write_text(
        "JS8Call JSC dictionary, copyright 2018 Jordan Sherer (KN4CRD).\n"
        "Distributed under GNU GPL v3 or later. See COPYING.TXT.\n"
        f"Dictionary source: {UPSTREAM}/JS8_JSC/JSC_map.cpp\n"
        "Page generation: ftx1-fxp-v3/apps/ft8/build_js8_dictionary.py\n",
        encoding="utf-8",
    )
    return [*files, license_path, source_path]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="SD directory FTX-1/APP/DATA/js8/JSC")
    parser.add_argument("--source", type=Path, help="Local JS8Call v3.0.3 source checkout")
    parser.add_argument("--prebuilt", type=Path, help="Local prebuilt JSC directory")
    options = parser.parse_args()
    build_js8_dictionary(options.destination, options.source, options.prebuilt)
