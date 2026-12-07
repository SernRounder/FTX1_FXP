#!/usr/bin/env python3
"""Verify Batch 1.5 P1: scanner does NOT log FSX.LOG; launch-time unknown/old magic logs via record_launch_failure."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import R9Machine  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402


def main() -> None:
    valid_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b15" / "p1_app",
        "p1_probe",
        '#include "fsx_v3_api.h"\nint app_main(const fsx_v3_ctx *k) { (void)k; return 0; }\n',
        name_zh="P1探针", name_en="P1 probe",
        summary_zh="P1魔数日志测试", summary_en="P1 magic log test",
    )

    # 1. Scan phase: unknown magic, FXA1, FXP2 are rejected without a package
    # rejection record. Platform-entry timing is now required in FSX.LOG.
    m = R9Machine(skip_splash=True)
    m.vfs["BADMAG.ftx1app"] = b"BAD!" + b"\x00" * 300
    m.vfs["OLDV1.ftx1app"] = b"FXA1" + b"\x00" * 300
    m.vfs["OLDV2.ftx1app"] = b"FXP2" + b"\x00" * 300
    m.run_from_root_hook(max_ticks=6)
    fsx_base = m.syms["fsx"]
    assert m.read_u32(fsx_base + 0x5C) == 0, "Invalid packages must not enter plugin list"
    assert m.read_u32(fsx_base + 0x60) == 3, "Scanner must count 3 rejected packages"
    scan_log = m.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
    assert scan_log.count("I_SWAP_TIMING") == 1, "Platform entry timing must be logged once"
    assert "E_APP_HDR" not in scan_log, "Scanner rejection must not create a package warning"

    # 2. Launch phase: valid package scanned into slot 0, then replaced with BAD!, FXA1, FXP2 before tap
    for fname, bad_bytes in (
        ("SWAPBAD.FXA", b"NOPE" + b"\x00" * 300),
        ("SWAPV1.FXA", b"FXA1" + b"\x00" * 300),
        ("SWAPV2.FXA", b"FXP2" + b"\x00" * 300),
    ):
        m2 = R9Machine(skip_splash=True)
        m2.vfs[fname] = valid_pkg
        m2.run_from_root_hook(max_ticks=6)
        assert m2.read_u32(m2.syms["fsx"] + 0x5C) == 1
        m2.vfs[fname] = bad_bytes
        m2.write_u32(m2.syms["fsx"] + 0x88, 0)
        m2.call_thumb(m2.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
        assert m2.read_u32(m2.syms["fsx"] + 0x88) == 4, f"{fname}: sd_status_code must be 4"
        assert m2.read_u32(m2.syms["fsx"] + 0x124) == 0, f"{fname}: app must not be active"
        assert "FSX.LOG" in m2.vfs, f"{fname}: launch rejection must write FSX.LOG"
        log = m2.vfs["FSX.LOG"].decode("utf-8", errors="replace")
        assert "[WARN][E_APP_HDR][SHELL]" in log and fname in log, f"{fname}: missing log entry in:\n{log}"

    print("PASS verify_p1_launch_magic_log")


if __name__ == "__main__":
    main()
