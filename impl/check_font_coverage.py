#!/usr/bin/env python3
"""Fail a build when platform or plugin strings lack a system glyph."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_ftx1font  # noqa: E402


def covered_codepoints(blob: bytes) -> set[int]:
    info = make_ftx1font.inspect_font(blob)
    _magic, _version, _header_bytes, _flags, _unicode_max, _file_size, _glyphs, range_count, _sizes, _page_glyphs, range_offset, _size_offset, _index_bytes, _index_crc, _data_offset, *_rest = make_ftx1font.HEADER.unpack_from(blob)
    covered: set[int] = set()
    for i in range(range_count):
        start, count, _first = make_ftx1font.RANGE.unpack_from(
            blob, range_offset + i * make_ftx1font.RANGE.size)
        covered.update(range(start, start + count))
    if info["glyph_count"] != len(covered):
        raise ValueError("FTX1 codepoint ranges are not unique")
    return covered


def check_font(font_path: Path) -> dict[str, object]:
    blob = font_path.read_bytes()
    covered = covered_codepoints(blob)
    used = make_ftx1font.collect_source_codepoints(ROOT)
    missing = sorted(used - covered)
    required = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))
    missing_required = sorted(required - covered)
    if missing or missing_required:
        show = lambda values: ", ".join(f"U+{cp:04X} {chr(cp)!r}" for cp in values[:40])
        raise SystemExit(
            f"FONT.FXF coverage failure: missing_source={len(missing)} [{show(missing)}]; "
            f"missing_ascii_latin1={len(missing_required)} [{show(missing_required)}]")
    print(f"FONT.FXF coverage OK: {len(covered)} glyphs; all {len(used)} platform/plugin/About source characters covered")
    return make_ftx1font.inspect_font(blob)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check_font_coverage.py FONT.FXF")
    check_font(Path(sys.argv[1]))


if __name__ == "__main__":
    main()
