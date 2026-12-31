#!/usr/bin/env python3
"""Verify healthy BACK exit grace and hard-hang recovery behavior."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "impl"))
sys.path.insert(0, str(ROOT / "apps"))

from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP  # noqa: E402
from test_fsx_r9 import R9Machine, SENTINEL_RET  # noqa: E402
from test_r12 import _schedule_in_delay  # noqa: E402
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import install_v3_rom_stubs  # noqa: E402

APP_LOAD_ADDR = 0x607E8B40


def _assert_no_hang_log(machine: R9Machine, label: str) -> None:
    lines = machine.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace").splitlines()
    assert lines and all("I_SWAP_TIMING" in line for line in lines), (
        f"{label} must produce only the required platform timing records: {lines}"
    )
    log = "\n".join(lines)
    assert "E_HANG_BACK" not in log, f"{label} must not log E_HANG_BACK"


def _register_desktop_slot0(machine: R9Machine, filename: str, pkg: bytes) -> None:
    for k in list(machine.vfs):
        if k.upper().endswith(".FXA") or k.upper().endswith(".FTX1APP"):
            del machine.vfs[k]
    machine.vfs[filename] = pkg
    machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
    assert machine.read_u32(machine.syms["fsx"] + 0x5C) >= 1, f"scan_sd_plugins failed for {filename}"


def _run_until_stop(m: R9Machine, entry: int, arg0: int) -> None:
    """Run call_thumb-like entry while draining _pending_actions scheduled inside hooks."""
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

    # 1. Healthy app polling exit_requested + delay_ticks exits without reboot.
    healthy_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "healthy_app",
        "healthy_back",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  while (!k->sys.exit_requested()) { k->time.delay_ticks(1); }\n'
        '  return 0;\n'
        '}\n',
        name_zh="正常退出测试", name_en="HealthyExit",
        summary_zh="心跳前进不重启", summary_en="Advances heartbeat",
    )
    m1 = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m1.enable_pmccntr_io_model()
    install_v3_rom_stubs(m1.mu, root=ROOT, complete_task_on_delay=True)
    m1.run_from_root_hook(max_ticks=6)
    _register_desktop_slot0(m1, "HEALTHY.ftx1app", healthy_pkg)
    state1 = {"ticks": 0, "long_sent": False}

    def on_delay_healthy(mk: R9Machine, _n: int) -> None:
        if mk.read_u32(mk.syms["fsx"] + 0x124) == 0:
            return
        state1["ticks"] += 1
        t = state1["ticks"]
        if t == 2:
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 1))
        elif t == 12:
            state1["long_sent"] = True
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 2))

    m1.on_delay_cb = on_delay_healthy
    m1.max_delays = 300
    _run_until_stop(m1, m1.mod_syms["launch_plugin_with_anim"], 0)
    assert state1["long_sent"], "Healthy test did not inject LONG_PRESS"
    assert not m1.shutdown_called, "Healthy app BACK LONG_PRESS must not reboot when heartbeat advances!"
    assert m1.read_u32(m1.syms["fsx"] + 0x124) == 0, "Healthy app did not return to desktop on BACK"
    _assert_no_hang_log(m1, "Healthy app LONG_PRESS")

    # 1b. HANDLES_BACK apps receive PRESS/RELEASE but never receive LONG_PRESS.  Drain
    #     again after exit_requested so a queued LONG_PRESS cannot be hidden.
    handles_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "handles_back_app",
        "healthy_handles_back",
        '#include "fsx_v3_api.h"\n'
        'static volatile unsigned *logp = (volatile unsigned *)0x609FA900u;\n'
        'static void drain_events(const fsx_v3_ctx *k) {\n'
        '  uint16_t key; uint8_t action;\n'
        '  while (k->input.pop_key_event(&key, &action)) {\n'
        '    if (key != 0x030Au) continue;\n'
        '    if (action == FSX_V3_KEY_LONG_PRESS) logp[0]++;\n'
        '    else if (action == FSX_V3_KEY_PRESS) logp[1]++;\n'
        '    else if (action == FSX_V3_KEY_RELEASE) logp[2]++;\n'
        '  }\n'
        '}\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);\n'
        '  while (!k->sys.exit_requested()) {\n'
        '    drain_events(k);\n'
        '    k->time.delay_ticks(1);\n'
        '  }\n'
        '  drain_events(k);\n'
        '  return 0;\n'
        '}\n',
        name_zh="自行处理返回键", name_en="HandlesBack",
        summary_zh="验证长按由平台退出", summary_en="Platform handles long press",
        handles_back=True,
    )
    mh = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    mh.enable_pmccntr_io_model()
    install_v3_rom_stubs(mh.mu, root=ROOT, complete_task_on_delay=True)
    mh.run_from_root_hook(max_ticks=6)
    _register_desktop_slot0(mh, "HANDLES.ftx1app", handles_pkg)
    stateh = {"ticks": 0, "long_sent": False}

    def on_delay_handles(mk: R9Machine, _n: int) -> None:
        if mk.read_u32(mk.syms["fsx"] + 0x124) == 0:
            return
        stateh["ticks"] += 1
        if stateh["ticks"] == 2:
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 1))
        elif stateh["ticks"] == 4:
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 0))
        elif stateh["ticks"] == 6:
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 1))
        elif stateh["ticks"] == 12:
            stateh["long_sent"] = True
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 2))

    mh.on_delay_cb = on_delay_handles
    mh.max_delays = 300
    _run_until_stop(mh, mh.mod_syms["launch_plugin_with_anim"], 0)
    assert stateh["long_sent"], "HANDLES_BACK test did not inject LONG_PRESS"
    assert not mh.shutdown_called, "Healthy HANDLES_BACK app must not reboot"
    assert mh.read_u32(mh.syms["fsx"] + 0x124) == 0, "HANDLES_BACK app did not exit on platform request"
    assert mh.read_u32(0x609FA900) == 0, "LONG_PRESS must not be delivered to a HANDLES_BACK app"
    assert mh.read_u32(0x609FA904) == 2, "HANDLES_BACK app must receive both BACK PRESS events"
    assert mh.read_u32(0x609FA908) == 1, "HANDLES_BACK app must receive BACK RELEASE"
    _assert_no_hang_log(mh, "Healthy HANDLES_BACK app")

    # 2. Soft-hang app (delay_ticks(1) loop ignoring exit_requested): wait 2 seconds.
    soft_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "hang_app",
        "hang_sleep",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  for (;;) { k->time.delay_ticks(1); }\n'
        '  return 0;\n'
        '}\n',
        name_zh="软卡死测试", name_en="SoftHangTest",
        summary_zh="忽略退出走宽限期", summary_en="Ignores exit_requested",
    )
    m2 = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m2.enable_pmccntr_io_model()
    install_v3_rom_stubs(m2.mu, root=ROOT, complete_task_on_delay=True)
    m2.run_from_root_hook(max_ticks=6)
    _register_desktop_slot0(m2, "SOFTHANG.ftx1app", soft_pkg)
    state2 = {"ticks": 0, "long_sent": False}

    def on_delay_soft(mk: R9Machine, _n: int) -> None:
        if mk.read_u32(mk.syms["fsx"] + 0x124) == 0:
            return
        state2["ticks"] += 1
        t = state2["ticks"]
        if t == 2:
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 1))
        elif t == 12:
            state2["long_sent"] = True
            _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x030A, 2))

    m2.on_delay_cb = on_delay_soft
    # LONG_PRESS arrives at tick 12; leave enough total ticks for the full
    # 200-tick grace period and its 195–205 tick bound assertion below.
    m2.max_delays = 300
    _run_until_stop(m2, m2.mod_syms["launch_plugin_with_anim"], 0)
    assert state2["long_sent"], "Soft-hang test did not inject LONG_PRESS"
    assert m2.shutdown_called, "Soft-hang app must enter recovery after the 2 s BACK grace"
    assert 195 <= state2["ticks"] - 12 <= 205, (
        f"Expected ~200-tick BACK grace period, got {state2['ticks'] - 12}"
    )
    _assert_no_hang_log(m2, "Soft-hang grace expiry")

    # 3. Non-delay loop (present + sd_fwrite only): progress proves it is healthy.
    nodelay_pkg = _build_inline_v3_pkg(
        ROOT / "tmp" / "verify-b1" / "nodelay_app",
        "nodelay_io",
        '#include "fsx_v3_api.h"\n'
        'int app_main(const fsx_v3_ctx *k) {\n'
        '  uint8_t buf[16] = {1, 2, 3, 4};\n'
        '  while (!k->sys.exit_requested()) {\n'
        '    k->gfx.present(0u, FSX_V3_SCREEN_H);\n'
        '    fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\BENCH.TMP", "wb");\n'
        '    if (f >= 0) {\n'
        '      uint32_t wr = 0;\n'
        '      k->fs.write(f, buf, sizeof(buf), &wr);\n'
        '      k->fs.close(f);\n'
        '    }\n'
        '  }\n'
        '  return 0;\n'
        '}\n',
        name_zh="无延时循环", name_en="NoDelayIO",
        summary_zh="present与写文件推进心跳", summary_en="Present/IO advances heartbeat",
    )
    m3 = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    install_v3_rom_stubs(m3.mu, root=ROOT, complete_task_on_delay=True)
    m3.run_from_root_hook(max_ticks=6)
    _register_desktop_slot0(m3, "NODELAY.ftx1app", nodelay_pkg)
    state3 = {"flips": 0, "press_hb": None, "long_hb": None}

    def on_flip_nodelay(_mk: R9Machine, _n: int, _val: int) -> None:
        if m3.read_u32(m3.syms["fsx"] + 0x124) == 0:
            return
        state3["flips"] += 1
        if state3["flips"] == 1:
            m3._pending_actions.append(lambda mm: (
                state3.__setitem__("press_hb", mm.read_u32(mm.syms["fsx_platform_heartbeat"])),
                mm.invoke_sender(0x030A, 1),
            ))
            m3.mu.emu_stop()
        elif state3["flips"] == 3:
            m3._pending_actions.append(lambda mm: (
                state3.__setitem__("long_hb", mm.read_u32(mm.syms["fsx_platform_heartbeat"])),
                mm.invoke_sender(0x030A, 2),
            ))
            m3.mu.emu_stop()

    m3.on_flip_cb = on_flip_nodelay
    m3.max_delays = 200
    _run_until_stop(m3, m3.mod_syms["launch_plugin_with_anim"], 0)
    assert state3["long_hb"] is not None and state3["long_hb"] > state3["press_hb"], (
        f"Heartbeat did not advance in present+IO loop: {state3}"
    )
    assert not m3.shutdown_called, (
        "No-delay present/IO app must not reboot when heartbeat advances: "
        f"fsx_active={m3.read_u32(m3.syms['fsx_active'])}, "
        f"in_plugin={m3.read_u32(m3.syms['fsx'] + 0x124)}, "
        f"in_anim={m3.read_u32(m3.syms['fsx'] + 0x120)}, "
        f"back_pending={m3.read_u32(m3.syms['fsx_back_pending'])}, state={state3}"
    )
    assert m3.read_u32(m3.syms["fsx"] + 0x124) == 0, "Healthy no-delay app did not return to desktop"
    _assert_no_hang_log(m3, "Healthy no-delay exit")

    print(
        f"PASS verify_03_back_hang_3s: healthy_ticks={state1['ticks']} (clean return), "
        f"handles_back_long_events={mh.read_u32(0x609FA900)}, "
        f"soft_hang_ticks={state2['ticks']} (2 s grace), "
        f"nodelay_hb={state3['press_hb']}->{state3['long_hb']} (clean return)"
    )


if __name__ == "__main__":
    main()
