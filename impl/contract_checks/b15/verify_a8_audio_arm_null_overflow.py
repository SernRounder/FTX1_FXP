#!/usr/bin/env python3
"""Verify Batch 1.5 A8: audio.arm_rx(NULL) returns error (no GR2 fallback) and checks max_samples*2 overflow."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "impl"))

from test_fsx_r9 import AUDIOCAP_AFTER, AUDIOCAP_SITE, FB3_ADDR, R9Machine  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import run_r9_desktop_lifecycle  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_R0, UC_ARM_REG_SP  # noqa: E402


def main() -> None:
    package = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b15" / "a8_app",
        "a8_probe",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  if (!k || !k->audio.arm_rx || !k->audio.disarm_rx || !k->audio.rx_status ||\n'
        '      !k->mem.regions || !k->mem.lease || !k->mem.release ||\n'
        '      !k->fs.open || !k->fs.write || !k->fs.close ||\n'
        '      !k->sys.exit_requested || !k->time.delay_ticks) return -1;\n'
        '  fsx_v3_mem_region_t regs[8];\n'
        '  uint32_t n = k->mem.regions(regs, 8);\n'
        '  fsx_v3_mem_lease_t lease;\n'
        '  int32_t lrc = FSX_V3_E_UNSUPPORTED;\n'
        '  for (uint32_t i = 0; i < n && i < 8; ++i) {\n'
        '    if ((regs[i].flags & FSX_V3_MEM_WRITE) && !(regs[i].flags & FSX_V3_MEM_FRAMEBUFFER)) {\n'
        '      lrc = k->mem.lease(i, 4096, 8, &lease);\n'
        '      if (lrc == FSX_V3_OK) break;\n'
        '    }\n'
        '  }\n'
        '  if (lrc != FSX_V3_OK) return -2;\n'
        '  int16_t *buf = (int16_t *)lease.base;\n'
        '  uint32_t r_null = k->audio.arm_rx(0, 1600);\n'
        '  uint32_t r_zero = k->audio.arm_rx(buf, 0);\n'
        '  uint32_t r_ovf1 = k->audio.arm_rx(buf, 0x80000000u);\n'
        '  uint32_t r_ovf2 = k->audio.arm_rx(buf, 0x80000001u);\n'
        '  uint32_t r_ovf3 = k->audio.arm_rx(buf, 0xFFFFFFFFu);\n'
        '  uint32_t r_wrap = k->audio.arm_rx((int16_t *)0xFFFFFFFCu, 4u);\n'
        '  uint32_t armed_bad = 99u;\n'
        '  k->audio.rx_status(0, 0, 0, &armed_bad, 0, 0);\n'
        '  uint32_t r_ok = k->audio.arm_rx(buf, 1600u);\n'
        '  uint32_t armed_ok = 0u;\n'
        '  k->audio.rx_status(0, 0, 0, &armed_ok, 0, 0);\n'
        '  k->audio.disarm_rx();\n'
        '  uint32_t armed_off = 99u;\n'
        '  k->audio.rx_status(0, 0, 0, &armed_off, 0, 0);\n'
        '  k->mem.release(lease.token);\n'
        '  uint32_t out[9] = {r_null, r_zero, r_ovf1, r_ovf2, r_ovf3, r_wrap, armed_bad, r_ok, (armed_ok << 8) | armed_off};\n'
        '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\A8RES.BIN", "wb");\n'
        '  if (!f) return -3;\n'
        '  uint32_t w = 0;\n'
        '  k->fs.write(f, out, sizeof(out), &w);\n'
        '  k->fs.close(f);\n'
        '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
        '  return 0;\n'
        '}\n',
        name_zh="A8探针", name_en="A8 probe",
        summary_zh="A8空指针与溢出校验", summary_en="A8 NULL and overflow check",
    )

    # 1. Confirm direct arm with NULL returns 0 and does not touch FB3_ADDR on audio IRQ
    m0 = R9Machine(use_shadow=True, skip_splash=True)
    m0.run_from_root_hook(max_ticks=8)
    m0.mu.mem_write(FB3_ADDR, b"\xAA" * 4096)
    assert m0.call_thumb(m0.syms["api_audiocap_arm"], 0, 1600) == 0, "api_audiocap_arm(NULL) must return 0"
    assert m0.read_u32(m0.syms["fsx_audiocap_armed"]) == 0, "fsx_audiocap_armed must stay 0 after NULL arm"
    frame = 0x603ABB20
    m0.mu.mem_write(frame, struct.pack("<HH", 800, 0x01F4) + b"\x55\x55" * 800)
    m0.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
    m0.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
    m0.mu.reg_write(UC_ARM_REG_R0, frame)
    m0.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=10_000)
    assert bytes(m0.mu.mem_read(FB3_ADDR, 4096)) == b"\xAA" * 4096, "GR2 back buffer FB3 was modified after NULL arm!"

    # 2. Run v3 probe through desktop lifecycle
    m = R9Machine(use_shadow=True, skip_splash=True)
    state = run_r9_desktop_lifecycle(m, package, "A8PROBE.FXA", back_after_ticks=4)
    assert state["started"] and state["returned"]
    res_raw = m.vfs.get("A8RES.BIN")
    assert res_raw and len(res_raw) == 36, f"Missing/short A8RES.BIN: {res_raw!r}"
    r_null, r_zero, r_ovf1, r_ovf2, r_ovf3, r_wrap, armed_bad, r_ok, armed_pair = struct.unpack("<9I", res_raw)
    assert (r_null, r_zero, r_ovf1, r_ovf2, r_ovf3, r_wrap, armed_bad) == (0, 0, 0, 0, 0, 0, 0), (
        f"Unexpected failure check tuple: {(r_null, r_zero, r_ovf1, r_ovf2, r_ovf3, r_wrap, armed_bad)}"
    )
    assert r_ok == 1 and armed_pair == 0x0100, f"Positive arm/disarm failed: r_ok={r_ok}, armed_pair={armed_pair:#x}"
    print("PASS verify_a8_audio_arm_null_overflow")


if __name__ == "__main__":
    main()
