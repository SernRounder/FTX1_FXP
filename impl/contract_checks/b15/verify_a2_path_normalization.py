#!/usr/bin/env python3
"""Verify app writes to UI files and path length validation remains active."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import R9Machine  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import run_r9_desktop_lifecycle  # noqa: E402


def main() -> None:
    package = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b15" / "a2_path_app", "a2_path_probe",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (!k || !k->fs.open || !k->fs.write || !k->fs.close ||\n'
        '      !k->sys.fs_last_error || !k->sys.exit_requested || !k->time.delay_ticks) return -1;\n'
        '  uint32_t mask = 0u;\n'
        '  fsx_v3_file_t build = k->fs.open("I:\\\\FTX-1\\\\APP\\\\UI\\\\BUILD.ID", "wb");\n'
        '  if (build) { uint32_t n = 0u; if (k->fs.write(build, "ALLOWED", 7u, &n) == FSX_V3_OK && n == 7u) mask |= 1u; k->fs.close(build); }\n'
        '  char long_seg[280]; const char *pfx = "I:\\\\FTX-1\\\\APP\\\\"; uint32_t i = 0u;\n'
        '  while (pfx[i] != \'\\0\') { long_seg[i] = pfx[i]; ++i; }\n'
        '  for (uint32_t j = 0u; j < 260u; ++j) long_seg[i++] = \'x\'; long_seg[i] = \'\\0\';\n'
        '  if (!k->fs.open(long_seg, "wb") && k->sys.fs_last_error() == FSX_V3_E_INVALID) mask |= 2u;\n'
        '  char long_sep[280]; i = 0u; while (pfx[i] != \'\\0\') { long_sep[i] = pfx[i]; ++i; }\n'
        '  for (uint32_t j = 0u; j < 123u; ++j) { long_sep[i++] = \'a\'; long_sep[i++] = \'/\'; }\n'
        '  long_sep[i++] = \'x\'; long_sep[i] = \'\\0\';\n'
        '  if (!k->fs.open(long_sep, "wb") && k->sys.fs_last_error() == FSX_V3_E_INVALID) mask |= 4u;\n'
        '  fsx_v3_file_t swap = k->fs.open("I:\\\\FTX-1\\\\APP\\\\SWAP.BIN", "rb");\n'
        '  if (swap) { uint8_t b[4]; uint32_t n = 0u; if (k->fs.read(swap, b, 4u, &n) == FSX_V3_OK && n == 4u && b[0] == \'F\') mask |= 8u; k->fs.close(swap); }\n'
        '  fsx_v3_file_t out = k->fs.open("I:\\\\FTX-1\\\\APP\\\\A2RES.BIN", "wb");\n'
        '  if (!out) return -2; uint32_t n = 0u; k->fs.write(out, &mask, sizeof(mask), &n); k->fs.close(out);\n'
        '  while (!k->sys.exit_requested()) k->time.delay_ticks(1); return 0;\n'
        '}\n',
        name_zh="A2路径探针", name_en="A2 path probe",
        summary_zh="系统文件写入与路径长度", summary_en="UI write and path length",
    )
    machine = R9Machine(skip_splash=True)
    state = run_r9_desktop_lifecycle(machine, package, "A2PATH.FXA", back_after_ticks=4)
    assert state["started"] and state["returned"]
    result = machine.vfs.get("A2RES.BIN", b"")
    assert len(result) == 4, f"Missing A2RES.BIN: {result!r}"
    mask = struct.unpack("<I", result)[0]
    assert mask == 0xF, f"UI write, path-length validation, or SWAP read check failed: {mask:#x}"
    assert machine.vfs_ui["BUILD.ID"] == b"ALLOWED"
    assert machine.vfs["SWAP.BIN"][:4] == b"FSWP", "SWAP.BIN magic changed during the read probe"
    assert ("x" * 260) not in machine.vfs and ("a/" * 123 + "x") not in machine.vfs
    print("PASS verify_a2_path_normalization: UI write allowed; path length and SWAP read verified")


if __name__ == "__main__":
    main()
