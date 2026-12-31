#!/usr/bin/env python3
"""Verify isolated LONG_PRESS is ignored and a pressed hard hang recovers."""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "impl"))
sys.path.insert(0, str(ROOT / "apps"))

from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP  # noqa: E402
from test_fsx_r9 import KEY_SLOTS, R9Machine, SENTINEL_RET  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import install_v3_rom_stubs  # noqa: E402

APP_LOAD_ADDR = 0x607E8B40


def _assert_timing_only_log(machine: R9Machine, label: str) -> None:
    lines = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace").splitlines()
    assert lines and all("I_SWAP_TIMING" in line for line in lines), (
        f"{label} must write only required platform timing records before hang recovery: {lines}"
    )


def _register_desktop_slot0(machine: R9Machine, filename: str, pkg: bytes) -> None:
    for k in list(machine.vfs):
        if k.upper().endswith(".FXA") or k.upper().endswith(".FTX1APP"):
            del machine.vfs[k]
    machine.vfs[filename] = pkg
    machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
    assert machine.read_u32(machine.syms["fsx"] + 0x5C) >= 1, f"scan_sd_plugins failed for {filename}"


def _run_until_stop(m: R9Machine, entry: int, arg0: int) -> None:
    from test_fsx_r9 import FSX_STACK_TOP
    m.mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
    m.mu.reg_write(UC_ARM_REG_SP, FSX_STACK_TOP)
    m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
    m.mu.reg_write(UC_ARM_REG_R0, arg0)
    m._pending_actions = []
    first = True
    while True:
        pc = entry if first else (m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0))
        first = False
        m.mu.emu_start(pc, SENTINEL_RET, count=1_000_000_000)
        if not m._pending_actions:
            break
        actions = list(m._pending_actions)
        m._pending_actions.clear()
        ctx = m.mu.context_save()
        for fn in actions:
            fn(m)
        if m.shutdown_called:
            break
        m.mu.context_restore(ctx)


def main() -> None:
    manifest = json.loads((ROOT / "out" / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
    # W21 added the DISPLAY E9 RX hook; v3.1.10a added the boot-screen caption data.
    assert len(manifest["writes"]) == 25, f"Unexpected ROM write count: {len(manifest['writes'])}"

    hardhang_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "hardhang_app",
        "hardhang",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  (void)k;\n'
        '  for (;;) {}\n'
        '  return 0;\n'
        '}\n',
        name_zh="硬卡死测试", name_en="HardHang",
        summary_zh="死循环无平台调用", summary_en="Infinite loop hard hang",
    )

    # 1. Negative: desktop (in_plugin == 0) PRESS + LONG_PRESS + RELEASE must NOT reboot
    m0 = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m0.run_from_root_hook(max_ticks=6)
    assert m0.read_u32(m0.syms["fsx"] + 0x124) == 0
    m0.mu.mem_write(KEY_SLOTS, struct.pack("<H", 0x030A))
    m0.invoke_sender(0x030A, 1)
    m0.invoke_sender(0x030A, 2)
    m0.mu.mem_write(KEY_SLOTS, struct.pack("<H", 0))
    m0.invoke_sender(0x030A, 0)
    assert not m0.shutdown_called, "Desktop LONG_PRESS must NOT reboot"
    assert m0.read_u32(m0.syms["fsx_back_pending"]) == 0, "Desktop LONG_PRESS must discard back_pending"
    _assert_timing_only_log(m0, "Desktop LONG_PRESS")

    # 2. An isolated LONG_PRESS without a preceding PRESS must not reboot.
    m_np = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    install_v3_rom_stubs(m_np.mu, root=ROOT, complete_task_on_delay=True)
    m_np.run_from_root_hook(max_ticks=6)
    m_np.max_delays = 200
    _register_desktop_slot0(m_np, "HARDHANG.ftx1app", hardhang_pkg)
    st_np = {"steps": 0, "injected": False}

    def hook_nopress(uc, _addr, _size, _ud) -> None:
        if m_np.read_u32(m_np.syms["fsx"] + 0x124) == 0:
            return
        st_np["steps"] += 1
        if st_np["steps"] == 200:
            st_np["injected"] = True
            m_np._pending_actions.append(lambda mm: mm.invoke_sender(0x030A, 2))
            uc.emu_stop()
        elif st_np["steps"] >= 500:
            uc.emu_stop()

    h_np = m_np.mu.hook_add(UC_HOOK_CODE, hook_nopress, begin=APP_LOAD_ADDR, end=APP_LOAD_ADDR + 0x1000)
    _run_until_stop(m_np, m_np.mod_syms["launch_plugin_with_anim"], 0)
    m_np.mu.hook_del(h_np)
    assert st_np["injected"] and not m_np.shutdown_called, (
        "LONG_PRESS without prior PRESS must not reboot: "
        f"fsx_active={m_np.read_u32(m_np.syms['fsx_active'])}, "
        f"in_plugin={m_np.read_u32(m_np.syms['fsx'] + 0x124)}, "
        f"in_anim={m_np.read_u32(m_np.syms['fsx'] + 0x120)}, "
        f"back_pending={m_np.read_u32(m_np.syms['fsx_back_pending'])}, "
        f"back_pressed={m_np.read_u32(m_np.syms['fsx_back_pressed'])}, "
        f"key_state={m_np.read_u32(m_np.syms['fsx_key_state'])}, "
        f"steps={st_np}"
    )
    assert m_np.read_u32(m_np.syms["fsx_back_pending"]) == 0
    assert m_np.read_u32(m_np.syms["fsx_back_pressed"]) == 0
    _assert_timing_only_log(m_np, "Isolated LONG_PRESS")

    # 3. Hard hang with PRESS then LONG_PRESS takes the fatal recovery path.
    m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    install_v3_rom_stubs(m.mu, root=ROOT, complete_task_on_delay=True)
    m.run_from_root_hook(max_ticks=6)
    m.max_delays = 200
    _register_desktop_slot0(m, "HARDHANG.ftx1app", hardhang_pkg)
    state = {"steps": 0, "press_hb": None, "long_hb": None, "press_sent": False, "long_sent": False}

    def hook_hard_hang(uc, _addr, _size, _ud) -> None:
        if m.read_u32(m.syms["fsx"] + 0x124) == 0:
            return
        state["steps"] += 1
        if state["steps"] == 100:
            state["press_sent"] = True
            def act_press(mm: R9Machine) -> None:
                state["press_hb"] = mm.read_u32(mm.syms["fsx_platform_heartbeat"])
                mm.mu.mem_write(KEY_SLOTS, struct.pack("<H", 0x030A))
                mm.invoke_sender(0x030A, 1)
            m._pending_actions.append(act_press)
            uc.emu_stop()
        elif state["steps"] == 50_000:
            state["long_sent"] = True
            def act_long(mm: R9Machine) -> None:
                state["long_hb"] = mm.read_u32(mm.syms["fsx_platform_heartbeat"])
                mm.invoke_sender(0x030A, 2)
            m._pending_actions.append(act_long)
            uc.emu_stop()
        elif state["steps"] >= 100_000:
            uc.emu_stop()

    h = m.mu.hook_add(UC_HOOK_CODE, hook_hard_hang, begin=APP_LOAD_ADDR, end=APP_LOAD_ADDR + 0x1000)
    _run_until_stop(m, m.mod_syms["launch_plugin_with_anim"], 0)
    m.mu.hook_del(h)

    assert state["press_sent"] and state["long_sent"], f"Hard-hang loop did not reach injection steps: {state}"
    assert state["long_hb"] == state["press_hb"], f"Heartbeat unexpectedly changed during for(;;){{}}: {state}"
    assert m.shutdown_called, "Hard-hang BACK LONG_PRESS must reboot to radio recovery!"
    assert "FSX.LOG" in m.vfs, "Hard-hang BACK recovery must write FSX.LOG"
    assert b"E_HANG_BACK" in m.vfs["FSX.LOG"], "Hard-hang BACK recovery log must identify E_HANG_BACK"
    assert "FSX-HANG.LOG" not in m.vfs, "Legacy FSX-HANG.LOG must not be written"

    print(
        f"PASS verify_07_back_hard_hang: steps={state['steps']}, hb={state['press_hb']}->{state['long_hb']}, "
        "recovery=immediate, E_HANG_BACK log=present"
    )


if __name__ == "__main__":
    main()
