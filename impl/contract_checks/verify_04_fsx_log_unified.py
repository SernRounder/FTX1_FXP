#!/usr/bin/env python3
"""Verify Batch 1 #4: Unified I:\\FTX-1\\APP\\FSX.LOG path, format, and 64 KiB rotation."""
from __future__ import annotations

import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import FB0_ADDR, FB1_ADDR, FB2_ADDR, FB_BYTES, GR1_SHADOW_PTR, GR2_SHADOW_PTR, R9Machine  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402


def _register_desktop_slot0(machine: R9Machine, filename: str, pkg: bytes) -> None:
    for k in list(machine.vfs):
        if k.upper().endswith(".FXA") or k.upper().endswith(".FTX1APP"):
            del machine.vfs[k]
    machine.vfs[filename] = pkg
    machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
    assert machine.read_u32(machine.syms["fsx"] + 0x5C) >= 1, f"scan_sd_plugins failed for {filename}"

LINE_RE = re.compile(
    r"^\[\d{8,}ms\|NO-RTC\]\[(INFO|WARN|ERR|FATAL)\]\[[A-Z0-9_]+\]\[(CORE|SHELL|V3RT|CAP|SWAP|EXC)\] .+ \| .+$"
)


def main() -> None:
    # 1. PNG capture config ignored + rotation (>64 KiB)
    m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m.vfs_ui["CAPTURE.CFG"] = b"PNG\n"
    m.vfs["FSX.LOG"] = b"A" * 65540
    m.run_from_root_hook(max_ticks=8)
    m.mu.mem_write(FB2_ADDR, struct.pack("<H", 0x001F) * (800 * 480))
    m.mu.mem_write(GR1_SHADOW_PTR, struct.pack("<I", FB1_ADDR))
    m.mu.mem_write(GR2_SHADOW_PTR, struct.pack("<I", FB0_ADDR))
    m.mu.mem_write(FB1_ADDR, struct.pack("<H", 0x07E0) * (800 * 480))
    m.mu.mem_write(FB0_ADDR, b"\x00" * FB_BYTES)
    m.invoke_sender(0x0301, 2)
    m.call_thumb(m.mod_syms["handle_pending_capture"], count=150_000_000)

    assert "FSX.LOG" not in m.vfs_ui, "Legacy UI\\FSX.LOG must not be written!"
    assert "FSX.LOG" in m.vfs, "Unified I:\\FTX-1\\APP\\FSX.LOG missing!"
    lines = m.vfs["FSX.LOG"].decode("utf-8").splitlines()
    assert len(lines) == 3, f"Expected rotate + entry timing + PNG log (3 lines), got {len(lines)}: {lines}"
    assert "[INFO][I_LOG_ROTATE][CORE] - | prev_size=65540" in lines[0], lines[0]
    assert "[INFO][I_SWAP_TIMING][SWAP] enter | " in lines[1], lines[1]
    assert "swap_mode=full" in lines[1] or "swap_mode=lean" in lines[1], lines[1]
    assert "[INFO][I_PNG_CFG][CAP] CAPTURE.CFG | CAPTURE.CFG PNG option ignored; BMP capture only" in lines[2], lines[2]
    for ln in lines:
        assert LINE_RE.match(ln), f"Format regex failed: {ln!r}"

    # 2. Launch failure logs to unified FSX.LOG
    pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "log_app",
        "badcrc",
        '#include "fsx_v3_api.h"\nint app_main(const fsx_v3_ctx *k) { (void)k; return 0; }\n',
        name_zh="坏包", name_en="Bad", summary_zh="CRC 测试", summary_en="CRC test",
    )
    bad = bytearray(pkg)
    code_off = struct.unpack_from("<I", bad, 36)[0]
    bad[code_off] ^= 0xFF
    _register_desktop_slot0(m, "BADCRC.FXA", bytes(bad))
    m.max_delays = 100_000
    m.call_thumb(m.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
    lines2 = m.vfs["FSX.LOG"].decode("utf-8").splitlines()
    assert len(lines2) == 4, f"Expected 4 lines including platform timing, got {lines2}"
    assert "[WARN][E_APP_HDR][SHELL] BADCRC.FXA | BADCRC.FXA: v3 CRC mismatch" in lines2[3], lines2[3]
    assert LINE_RE.match(lines2[3]), f"Format regex failed: {lines2[3]!r}"

    print("PASS verify_04_fsx_log_unified: 4 lines verified in I:\\FTX-1\\APP\\FSX.LOG with timing, rotation & regex")


if __name__ == "__main__":
    main()
