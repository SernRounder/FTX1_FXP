#!/usr/bin/env python3
"""Verify Batch 1.5 A2: fs.open blocks write modes on 6 protected system files (case/slash insensitive) and logs WARN."""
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
        ROOT / "tmp" / "verify-b15" / "a2_app",
        "a2_probe",
        '#include "fsx_v3_api.h"\n'
        'static int check_deny(const fsx_v3_ctx *k, const char *p, const char *m) {\n'
        '  fsx_v3_file_t f = k->fs.open(p, m);\n'
        '  if (f != 0u) {\n'
        '    uint32_t w = 0;\n'
        '    k->fs.write(f, "BAD!", 4, &w);\n'
        '    k->fs.close(f);\n'
        '    return 0;\n'
        '  }\n'
        '  return (k->sys.fs_last_error() == FSX_V3_E_INVALID) ? 1 : 0;\n'
        '}\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (!k || !k->fs.open || !k->fs.read || !k->fs.write || !k->fs.close ||\n'
        '      !k->sys.fs_last_error || !k->sys.exit_requested || !k->time.delay_ticks)\n'
        '    return -1;\n'
        '  uint32_t mask = 0u;\n'
        '  if (check_deny(k, "I:\\\\FTX-1\\\\APP\\\\SWAP.BIN", "wb")) mask |= (1u << 0);\n'
        '  if (check_deny(k, "i:/ftx-1/app/swap.bin", "r+b")) mask |= (1u << 1);\n'
        '  if (check_deny(k, "I:/FTX-1/APP/UI/fsx.ftx1sys", "ab")) mask |= (1u << 2);\n'
        '  if (check_deny(k, "i:\\\\ftx-1\\\\app\\\\ui\\\\FONT.fxf", "w+")) mask |= (1u << 3);\n'
        '  if (check_deny(k, "I:/FTX-1/APP/UI/./enter.ftx1on", "a")) mask |= (1u << 4);\n'
        '  if (check_deny(k, "I:\\\\FTX-1\\\\APP\\\\UI\\\\..\\\\UI\\\\EXIT.FTX1OFF", "r+")) mask |= (1u << 5);\n'
        '  if (check_deny(k, "i:/ftx-1/app/ui/build.id", "w")) mask |= (1u << 6);\n'
        '  if (check_deny(k, "swap.bin", "wb")) mask |= (1u << 7);\n'
        '  if (check_deny(k, "UI\\\\BUILD.ID", "ab")) mask |= (1u << 8);\n'
        '  fsx_v3_file_t rf = k->fs.open("I:\\\\FTX-1\\\\APP\\\\SWAP.BIN", "rb");\n'
        '  if (rf != 0u) {\n'
        '    uint8_t b[4]; uint32_t got = 0;\n'
        '    if (k->fs.read(rf, b, 4, &got) == FSX_V3_OK && got == 4u) mask |= (1u << 9);\n'
        '    k->fs.close(rf);\n'
        '  }\n'
        '  char long_seg[280];\n'
        '  {\n'
        '    const char *pfx = "I:\\\\FTX-1\\\\APP\\\\";\n'
        '    uint32_t i = 0u;\n'
        '    while (pfx[i] != \'\\0\') { long_seg[i] = pfx[i]; ++i; }\n'
        '    for (uint32_t j = 0u; j < 260u; ++j) long_seg[i++] = \'x\';\n'
        '    long_seg[i] = \'\\0\';\n'
        '  }\n'
        '  if (check_deny(k, long_seg, "wb")) mask |= (1u << 10);\n'
        '  char long_sep[280];\n'
        '  {\n'
        '    const char *pfx = "I:\\\\FTX-1\\\\APP\\\\";\n'
        '    uint32_t i = 0u;\n'
        '    while (pfx[i] != \'\\0\') { long_sep[i] = pfx[i]; ++i; }\n'
        '    for (uint32_t j = 0u; j < 123u; ++j) { long_sep[i++] = \'a\'; long_sep[i++] = \'/\'; }\n'
        '    long_sep[i++] = \'x\';\n'
        '    long_sep[i] = \'\\0\';\n'
        '  }\n'
        '  if (check_deny(k, long_sep, "wb")) mask |= (1u << 11);\n'
        '  fsx_v3_file_t uf = k->fs.open("I:\\\\FTX-1\\\\APP\\\\A2RES.BIN", "wb");\n'
        '  if (uf != 0u) {\n'
        '    uint32_t wr = 0;\n'
        '    k->fs.write(uf, &mask, sizeof(mask), &wr);\n'
        '    k->fs.close(uf);\n'
        '  }\n'
        '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
        '  return 0;\n'
        '}\n',
        name_zh="A2探针", name_en="A2 probe",
        summary_zh="A2系统文件写保护", summary_en="A2 protected open check",
    )
    m = R9Machine(skip_splash=True)
    m.vfs_ui["BUILD.ID"] = b"TESTBUILD\n"
    m.vfs_ui["ENTER.ftx1on"] = b"ENTERTEST"
    m.vfs_ui["EXIT.ftx1off"] = b"EXITTEST"
    orig_sys = m.vfs_ui["FSX.ftx1sys"]
    orig_font = m.vfs_ui["FONT.FXF"][:64]

    state = run_r9_desktop_lifecycle(m, package, "A2PROBE.FXA", back_after_ticks=4)
    assert state["started"] and state["returned"]
    res_raw = m.vfs.get("A2RES.BIN")
    assert res_raw and len(res_raw) == 4, f"Missing A2RES.BIN: {res_raw!r}"
    mask = struct.unpack("<I", res_raw)[0]
    assert mask == 0xFFF, f"Expected all 12 checks (0xFFF) to pass, got {mask:#x}"
    assert ("x" * 260) not in m.vfs and ("a/" * 123 + "x") not in m.vfs
    assert m.vfs["SWAP.BIN"][:4] == b"FSWP" and b"BAD!" not in m.vfs["SWAP.BIN"][:64]
    assert m.vfs_ui["FSX.ftx1sys"] == orig_sys
    assert m.vfs_ui["FONT.FXF"][:64] == orig_font
    assert m.vfs_ui["BUILD.ID"] == b"TESTBUILD\n"
    assert m.vfs_ui["ENTER.ftx1on"] == b"ENTERTEST"
    assert m.vfs_ui["EXIT.ftx1off"] == b"EXITTEST"

    log = m.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
    warn_lines = [ln for ln in log.splitlines() if "[WARN][E_API_ARG][V3RT]" in ln]
    assert len(warn_lines) >= 11, f"Expected >= 11 WARN log lines for denied opens, got {len(warn_lines)}:\n{log}"
    print(f"PASS verify_a2_fs_open_protect: mask={mask:#x}, warn_lines={len(warn_lines)}")


if __name__ == "__main__":
    main()
