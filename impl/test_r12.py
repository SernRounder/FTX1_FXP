#!/usr/bin/env python3
"""Comprehensive R12 feature verification suite (2.1 Dial Tuning, 2.2 Global BACK, 2.3 S-DX Capture)."""
from __future__ import annotations

import gc
import struct
import unittest
from test_tier import test_repeat_count

from PIL import Image
from unicorn import UcError, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (
    UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_SP,
)

from test_fsx_r9 import (  # noqa: E402
    A_TAIL_START, AUDIOCAP_AFTER, AUDIOCAP_SITE, AUDIO_DMA_FLAG,
    B0_SIZE, B0_START, B1_SIZE, B1_START,
    ENC_E1_BUILD, ENC_SEND_SITE, FAT_MOUNT_FLAGS,
    FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR, FB_BYTES,
    FSX_ELF, FSX_STACK_TOP, GR1_SHADOW_PTR, GR2_SHADOW_PTR, Elf32,
    PNG_DIR, ROOT_SITE, SD_APP, SENTINEL_RET, SNAPSHOT, STOCK_RTC_GET, cached_file_bytes,
    R9Machine, SWAP_HEADER_FLAGS_VALID, SWAP_HEADER_MASK_SHIFT, SWAP_HEADER_MODE_LEAN,
    save_rgb565_png,
)
from v3_test_support import install_norti_stubs

FSX_OFF_IN_ANIM = 0x120
FSX_OFF_IN_PLUGIN = 0x124
V3_PLUGIN_APP = SD_APP.parents[1] / "SD" / "FTX-1" / "APP"
R13_PLUGIN_APP = SD_APP  # .FXA desktop aliases in SD_APP contain FXV3 packages.

ALL_PLUGINS = (
    "AUDIOCAP.ftx1app", "CUBE3D.ftx1app", "DEMO.ftx1app", "DMRDIAG.ftx1app",
    "FREQHUD.ftx1app", "SYSINFO.ftx1app", "TOUCHCAL.ftx1app",
    "VFPBENCH.ftx1app",
)


def defer_app_tap_until_desktop(machine: R9Machine, x: int = 250, y: int = 148,
                                settle_ticks: int = 4) -> None:
    """Avoid consuming a synthetic tap during boot animation before the desktop is ready."""
    previous = machine.on_delay_cb
    state = {"idle": 0, "queued": False}
    machine.touch_queue = []

    def on_delay(mk: R9Machine, tick: int) -> None:
        if previous is not None:
            previous(mk, tick)
        if state["queued"]:
            return
        in_plugin = mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_PLUGIN)
        in_anim = mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_ANIM)
        if in_plugin == 0 and in_anim == 0 and not mk.touch_queue:
            state["idle"] += 1
            if state["idle"] >= settle_ticks:
                mk.touch_queue.extend([(2, x, y), (1, 0, 0), (0, 0, 0)])
                state["queued"] = True
        else:
            state["idle"] = 0

    machine.on_delay_cb = on_delay


def _rgb565_to_bgr888_bytes(px: int) -> bytes:
    r5 = (px >> 11) & 0x1F
    g6 = (px >> 5) & 0x3F
    b5 = px & 0x1F
    r8 = (r5 << 3) | (r5 >> 2)
    g8 = (g6 << 2) | (g6 >> 4)
    b8 = (b5 << 3) | (b5 >> 2)
    return bytes((b8, g8, r8))


def _resume_loop(mach: R9Machine, start_root: bool = False, max_ticks: int = 120) -> None:
    """Run FSX loop, processing queued Python side-actions outside Unicorn emu_start."""
    mach._pending_actions = []

    def resume_step() -> None:
        if start_root:
            mach.run_from_root_hook(max_ticks=max_ticks)
            return
        mach.mu.emu_start(
            mach.mu.reg_read(UC_ARM_REG_PC) | (1 if (mach.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0),
            SENTINEL_RET,
            count=900_000_000,
        )

    first = True
    while True:
        if first:
            first = False
            resume_step()
        else:
            mach._ret(0)
            pc = mach.mu.reg_read(UC_ARM_REG_PC) | (1 if (mach.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            # run_from_root_hook() uses address 0 as the modeled root return;
            # keep the same stop address when resuming after a scheduled action.
            mach.mu.emu_start(pc, 0, count=900_000_000)

        if not mach._pending_actions:
            break
        actions = list(mach._pending_actions)
        mach._pending_actions.clear()
        ctx = mach.mu.context_save()
        for fn in actions:
            fn(mach)
        mach.mu.context_restore(ctx)


def _schedule_in_delay(mach: R9Machine, fn) -> None:
    mach._pending_actions.append(fn)
    mach.mu.emu_stop()


def _call_thumb_temp_sp(m: R9Machine, sym_addr: int, *args: int, count: int = 150_000_000) -> int:
    sp = (0x60FF0000 - max(0, len(args) - 4) * 4) & ~7
    m.mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
    m.mu.reg_write(UC_ARM_REG_SP, sp)
    m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args[:4]):
        m.mu.reg_write(r, v & 0xFFFFFFFF)
    for idx, v in enumerate(args[4:]):
        m.mu.mem_write(sp + idx * 4, struct.pack("<I", v & 0xFFFFFFFF))
    m.mu.emu_start(sym_addr, SENTINEL_RET, count=count)
    if m.mu.reg_read(UC_ARM_REG_PC) != SENTINEL_RET:
        raise AssertionError(f"call_thumb_temp_sp({sym_addr:#x}) stopped at {m.mu.reg_read(UC_ARM_REG_PC):#x}")
    return m.mu.reg_read(UC_ARM_REG_R0)


def _send_enc(mach: R9Machine, enc_type: int, delta: int) -> None:
    buf = 0x60FE0200
    mach.mu.mem_write(buf, struct.pack("<BbBBB", enc_type, delta, 0, 0, 0))
    mach.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
    mach.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
    mach.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
    mach.mu.reg_write(UC_ARM_REG_R0, buf)
    mach.mu.reg_write(UC_ARM_REG_R4, 0x11223344)
    mach.mu.emu_start(ENC_SEND_SITE, SENTINEL_RET, count=50_000)
    if mach.mu.reg_read(UC_ARM_REG_R4) != 0x11223344:
        raise AssertionError("fsx_enc_hook clobbered r4")


class FsxR12Tests(unittest.TestCase):
    def tearDown(self) -> None:
        gc.collect()

    def _call_div(self, m: R9Machine, sym: str, a: int, b: int) -> tuple[int, int]:
        sym_addr = m.syms.get(sym, m.mod_syms.get(sym))
        if sym_addr is None:
            raise KeyError(sym)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
        m.mu.reg_write(UC_ARM_REG_SP, FSX_STACK_TOP)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
        m.mu.reg_write(UC_ARM_REG_R0, a & 0xFFFFFFFF)
        m.mu.reg_write(UC_ARM_REG_R1, b & 0xFFFFFFFF)
        m.mu.emu_start(sym_addr, SENTINEL_RET, count=100_000)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_PC), SENTINEL_RET)
        return m.mu.reg_read(UC_ARM_REG_R0), m.mu.reg_read(UC_ARM_REG_R1)

    def test_01_r12_thumb_aeabi_div_shims_edge_cases(self) -> None:
        m = R9Machine()
        module = Elf32(FSX_ELF.with_name("fsx_v3_module.elf"))
        module_addr, module_image = module.section(".v3_image")
        m.mu.mem_write(module_addr, module_image)
        for a, b, q_exp, r_exp in (
            (0, 10, 0, 0),
            (100, 0, 0, 0),
            (7, 3, 2, 1),
            (0xFFFFFFFF, 10, 0xFFFFFFFF // 10, 0xFFFFFFFF % 10),
            (800, 10, 80, 0),
        ):
            q, r = self._call_div(m, "__aeabi_uidivmod", a, b)
            self.assertEqual((q, r), (q_exp, r_exp), f"uidivmod({a},{b})")
            q2, _ = self._call_div(m, "__aeabi_uidiv", a, b)
            self.assertEqual(q2, q_exp)

        for a, b, q_exp, r_exp in (
            (7, 3, 2, 1),
            (-7, 3, -2, -1),
            (7, -3, -2, 1),
            (-7, -3, 2, -1),
            (-2147483648, 2, -1073741824, 0),
            (-2147483648, -2, 1073741824, 0),
            (12345, 0, 0, 0),
        ):
            q_u, r_u = self._call_div(m, "__aeabi_idivmod", a, b)
            q_s = struct.unpack("<i", struct.pack("<I", q_u))[0]
            r_s = struct.unpack("<i", struct.pack("<I", r_u))[0]
            self.assertEqual((q_s, r_s), (q_exp, r_exp), f"idivmod({a},{b})")

    def test_02_r12_2_1_dial_tuning_claim_and_freq_readback(self) -> None:
        for app in ("CUBE3D.FXA",):
            mc = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
            mc.vfs[app] = (R13_PLUGIN_APP / app).read_bytes()
            mc.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")
            mc.mu.mem_write(0x607C07CB, bytes([0]))
            mc.mu.mem_write(0x607C07CA, bytes([1]))
            mc.mu.mem_write(0x60935BB4, bytes([0x20, 0x00]))
            mc.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d, mk=mc: mk._ret(1), begin=0x60415CF8, end=0x60415CF8)

            def make_e1_cb(mk: R9Machine):
                def _cb(uc, _a, _s, _d):
                    p = uc.reg_read(UC_ARM_REG_R0)
                    t, d = struct.unpack("<Bb", uc.mem_read(p, 2))
                    mk.e1_build_calls.append((t, d))
                    mk._ret(0)
                return _cb

            mc.mu.hook_add(UC_HOOK_CODE, make_e1_cb(mc), begin=ENC_E1_BUILD, end=ENC_E1_BUILD)
            st = {"inside_ticks": 0, "exited": False, "claim_inside": None}

            def on_app_delay(mk: R9Machine, _n: int, _st=st) -> None:
                if mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_PLUGIN) != 0:
                    _st["inside_ticks"] += 1
                    if _st["inside_ticks"] == 4:
                        _st["claim_inside"] = mk.read_u32(mk.syms["fsx_enc_claim_mask"])
                        def act_enc(mm: R9Machine) -> None:
                            _send_enc(mm, 0, 4)
                            _send_enc(mm, 1, -3)
                        _schedule_in_delay(mk, act_enc)
                    elif _st["inside_ticks"] == 8:
                        def act_back(mm: R9Machine) -> None:
                            mm.invoke_sender(0x030A, 1)
                            mm.invoke_sender(0x030A, 0)
                        _schedule_in_delay(mk, act_back)
                elif _st["inside_ticks"] > 0:
                    _st["exited"] = True

            mc.on_delay_cb = on_app_delay
            defer_app_tap_until_desktop(mc)
            _resume_loop(mc, start_root=True, max_ticks=90)
            self.assertTrue(st["exited"], f"{app} did not exit via BACK")
            self.assertEqual(st["claim_inside"], 3, f"{app} must claim MAIN+SUB dials (mask=3)")
            self.assertEqual(mc.e1_build_calls, [], f"{app} claimed dials must not emit E1!")
            self.assertEqual(mc.read_u32(mc.syms["fsx_enc_claim_mask"]), 0, f"{app} claim must reset on exit!")

            # Unclaimed desktop dials forward cleanly; FUNC (3) remains suppressed
            _send_enc(mc, 0, 2)
            _send_enc(mc, 1, -1)
            _send_enc(mc, 3, 5)
            self.assertEqual(mc.e1_build_calls, [(0, 2), (1, -1)])
            del mc
            gc.collect()

        # Radio state live frequency readback (opcode 0x20) & return-to-radio clearing enc_claim
        mr = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        mr.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")
        mr.vfs_ui["EXIT.ftx1off"] = cached_file_bytes(SD_APP / "UI" / "EXIT.ftx1off")
        mr.write_u32(mr.syms["fsx_key_state"], 3)
        mr.max_delays = 600
        mr.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        mr.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        mr.mu.emu_start(ROOT_SITE, 0, count=900_000_000)

        page = bytearray(mr.mu.mem_read(SNAPSHOT, 0x13A))
        struct.pack_into(">I", page, 0x0A, 14074000)
        mr.mu.mem_write(SNAPSHOT, bytes(page))
        rs_buf = 0x607E2040
        ctx_saved = mr.mu.context_save()
        self.assertEqual(mr.call_thumb(mr.syms["api_enc_claim"], 3) if False else _call_thumb_temp_sp(mr, mr.syms["api_enc_claim"], 3), 0)
        self.assertEqual(mr.read_u32(mr.syms["fsx_enc_claim_mask"]), 3)
        self.assertEqual(_call_thumb_temp_sp(mr, mr.syms["api_get_radio_state"], rs_buf), 1)
        valid_f, _vfo, _tx, main_freq_hz = struct.unpack("<4I", mr.mu.mem_read(rs_buf, 16))
        self.assertEqual(valid_f, 1)
        self.assertEqual(main_freq_hz, 14074000)
        mr.mu.context_restore(ctx_saved)

        mr.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        h_ret = mr.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                               begin=0x60443AEC, end=0x60443AEC)
        mr.delay_count = 0
        mr.max_delays = 100
        mr._ret(0)
        pc = mr.mu.reg_read(UC_ARM_REG_PC) | (1 if (mr.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        mr.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        mr.mu.hook_del(h_ret)
        self.assertEqual(mr.root_original_calls, 1)
        self.assertEqual(mr.read_u32(mr.syms["fsx_enc_claim_mask"]), 0)

    def _assert_v3_app_back_exit_and_relaunch(self, app: str) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        alias = app.split(".")[0].upper() + ".FXA"
        m.vfs[alias] = cached_file_bytes(SD_APP / alias)
        m.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")
        m.vfs_ui["EXIT.ftx1off"] = cached_file_bytes(SD_APP / "UI" / "EXIT.ftx1off")
        state = {"phase": "launch1", "in_ticks": 0, "desk_wait": 0, "relaunch_ticks": 0, "claim_after_back": None}

        def on_delay(mach: R9Machine, _n: int, st=state) -> None:
            in_p = mach.read_u32(mach.syms["fsx"] + FSX_OFF_IN_PLUGIN)
            in_a = mach.read_u32(mach.syms["fsx"] + FSX_OFF_IN_ANIM)
            if st["phase"] == "launch1":
                if in_p != 0:
                    st["in_ticks"] += 1
                    if app == "GLOBE3D.FXA" and st["in_ticks"] == 1:
                        _schedule_in_delay(mach, lambda mm: mm.touch_queue.extend([(2, 300, 290)]))
                    if st["in_ticks"] == 8:
                        def act_back(mm: R9Machine) -> None:
                            mm.invoke_sender(0x030A, 1)
                            mm.invoke_sender(0x030A, 0)
                        _schedule_in_delay(mach, act_back)
                elif st["in_ticks"] > 0:
                    st["phase"] = "wait_desk"
                    st["desk_wait"] = 0
            elif st["phase"] == "wait_desk":
                if in_p == 0 and in_a == 0:
                    st["desk_wait"] += 1
                    if st["desk_wait"] == 3:
                        st["claim_after_back"] = mach.read_u32(mach.syms["fsx_enc_claim_mask"])
                        st["phase"] = "returned1"
                        mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            elif st["phase"] == "returned1":
                if in_p != 0:
                    st["phase"] = "launch2"
                    st["relaunch_ticks"] = 1
            elif st["phase"] == "launch2":
                if in_p != 0:
                    st["relaunch_ticks"] += 1

        m.on_delay_cb = on_delay
        defer_app_tap_until_desktop(m)
        _resume_loop(m, start_root=True, max_ticks=190)
        self.assertEqual(
            state["phase"], "launch2",
            f"{app}: expected launch1 -> BACK return -> launch2, got {state}",
        )
        self.assertGreaterEqual(state["relaunch_ticks"], 3, f"{app} did not run after relaunch")
        self.assertEqual(m.open_files_without_system_font(), {},
                         f"{app} leaked open files across BACK")
        self.assertEqual(state["claim_after_back"], 0, f"{app} leaked enc_claim_mask across BACK")
        front = m.flip_calls[-1][3]
        png_path = PNG_DIR / f"r12_back_{app.split('.')[0].lower()}.png"
        zero_pixels = save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)), png_path)
        # A single-layer R13 desktop intentionally contains black background
        # pixels; verify the screenshot is nonempty and includes rendered UI.
        self.assertTrue(png_path.is_file() and png_path.stat().st_size > 0)
        self.assertLess(zero_pixels, 800 * 480, f"{app}: returned desktop was entirely black")
        self.assertEqual(m.call_thumb(m.syms["api_check_canary"]), 1)
        del m
        gc.collect()

    def test_03_audiocap_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("AUDIOCAP.ftx1app")

    def test_03_cube3d_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("CUBE3D.ftx1app")

    def test_03_demo_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("DEMO.ftx1app")

    def test_03_dmrdiag_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("DMRDIAG.ftx1app")

    def test_03_freqhud_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("FREQHUD.ftx1app")

    def test_03_sysinfo_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("SYSINFO.ftx1app")

    def test_03_touchcal_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("TOUCHCAL.ftx1app")

    def test_03_vfpbench_back_exit_and_relaunch(self) -> None:
        self._assert_v3_app_back_exit_and_relaunch("VFPBENCH.ftx1app")

    def test_04_audiocap_v3_recording_back_and_write_handle_cleanup(self) -> None:
        package = SD_APP / "AUDIOCAP.FXA"
        self.assertEqual(package.read_bytes()[:4], b"FXV3")
        machine = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        machine.vfs["AUDIOCAP.FXA"] = package.read_bytes()
        machine.mu.mem_write(AUDIO_DMA_FLAG, b"\x00")
        frame = 0x603ABB20
        samples = [i * 19 - 8000 for i in range(1600)]
        machine.mu.mem_write(frame, struct.pack("<HH", len(samples), 0xABCD) +
                             struct.pack("<1600h", *samples))
        state = {"phase": "launch", "ticks": 0}
        def feed_audio(m):
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R0, frame)
            m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=50_000)
        def on_delay(m, _tick):
            active = bool(m.read_u32(m.syms["fsx"] + FSX_OFF_IN_PLUGIN))
            if state["phase"] == "launch" and active:
                state["phase"] = "record"
                state["ticks"] = 0
            if state["phase"] == "record":
                state["ticks"] += 1
                if state["ticks"] == 3:
                    m.touch_queue.extend([(2, 240, 102), (1, 0, 0), (0, 0, 0)])
                elif state["ticks"] == 6:
                    _schedule_in_delay(m, feed_audio)
                elif state["ticks"] == 8:
                    m.touch_queue.extend([(2, 240, 102), (1, 0, 0), (0, 0, 0)])
                elif state["ticks"] == 10:
                    m.touch_queue.extend([(2, 370, 102), (1, 0, 0), (0, 0, 0)])
                elif state["ticks"] == 13:
                    m.touch_queue.extend([(2, 560, 24), (1, 0, 0), (0, 0, 0)])
                    state["phase"] = "return"
        machine.on_delay_cb = on_delay
        defer_app_tap_until_desktop(machine)
        _resume_loop(machine, start_root=True, max_ticks=160)
        wavs = [data for name, data in machine.vfs.items() if name.upper().endswith(".WAV")]
        self.assertEqual(len(wavs), 1, "AUDIOCAP must save the recorded RX samples from its v3 UI")
        wav = wavs[0]
        self.assertEqual(wav[:4], b"RIFF")
        self.assertEqual(wav[8:16], b"WAVEfmt ")
        self.assertEqual(struct.unpack_from("<I", wav, 40)[0], len(samples) * 2)
        self.assertEqual(list(struct.unpack_from("<1600h", wav, 44)), samples)
        self.assertEqual(machine.mu.mem_read(AUDIO_DMA_FLAG, 1), b"\x00")
        self.assertEqual(machine.open_files_without_system_font(), {})

        # Keep the independent forced-return cleanup guarantee with a v3 app:
        # an open write handle is closed by desktop_reenter before BACK exits.
        m2 = R9Machine(skip_splash=True)
        m2.vfs["DEMO.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        leaked = {"opened": False}
        def leak_on_delay(m, _tick):
            if m.read_u32(m.syms["fsx"] + FSX_OFF_IN_PLUGIN) and not leaked["opened"]:
                leaked["opened"] = True
                def open_leak(mm):
                    pbuf, mbuf, dbuf = 0x607E2100, 0x607E2140, 0x607E2150
                    mm.mu.mem_write(pbuf, b"I:\\FTX-1\\APP\\LEAK.BIN\x00")
                    mm.mu.mem_write(mbuf, b"wb\x00")
                    mm.mu.mem_write(dbuf, b"UNCLOSED_OK")
                    fp = mm.call_thumb(mm.syms["api_sd_fopen"], pbuf, mbuf)
                    self.assertNotEqual(fp, 0)
                    mm.call_thumb(mm.syms["api_sd_fwrite"], dbuf, 1, 11, fp)
                    mm.invoke_sender(0x030A, 1)
                    mm.invoke_sender(0x030A, 0)
                _schedule_in_delay(m, open_leak)
        m2.on_delay_cb = leak_on_delay
        m2.touch_queue = [(0, 0, 0), (2, 250, 148), (1, 0, 0), (0, 0, 0)]
        _resume_loop(m2, start_root=True, max_ticks=100)
        self.assertEqual(m2.read_u32(m2.syms["fsx"] + FSX_OFF_IN_PLUGIN), 0)
        self.assertEqual(m2.open_files_without_system_font(), {})
        self.assertEqual(m2.vfs.get("LEAK.BIN"), b"UNCLOSED_OK")

    def test_05_r12_2_2_desktop_back_swap_roundtrip_and_discard_guards(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = cached_file_bytes(SD_APP / "UI" / "EXIT.ftx1off")
        m.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")
        m.write_u32(m.syms["fsx_key_state"], 3)
        m.max_delays = 600
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        m._pending_actions = []

        splash_checked = {"done": False}
        saved_regions: list[tuple[int, int, bytes]] = []

        def guard_delay(mk: R9Machine, n: int) -> None:
            if n == 10 and not splash_checked["done"]:
                splash_checked["done"] = True
                self.assertEqual(mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_ANIM), 1)
                def act_splash_back(mm: R9Machine) -> None:
                    mm.invoke_sender(0x030A, 1)
                    mm.invoke_sender(0x030A, 0)
                    self.assertEqual(mm.read_u32(mm.syms["fsx_back_pending"]), 0)
                _schedule_in_delay(mk, act_splash_back)

        m.on_delay_cb = guard_delay
        # Run ROOT_SITE until desktop pause
        first = True
        while True:
            if first:
                first = False
                m.mu.emu_start(ROOT_SITE, 0, count=900_000_000)
            else:
                m._ret(0)
                pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
            if not m._pending_actions:
                break
            actions = list(m._pending_actions)
            m._pending_actions.clear()
            ctx = m.mu.context_save()
            for fn in actions:
                fn(m)
            m.mu.context_restore(ctx)
        m.on_delay_cb = None
        self.assertTrue(splash_checked["done"])

        swap = m.vfs["SWAP.BIN"]
        magic, version, rcnt, _tot = struct.unpack_from("<4I", swap, 0)
        self.assertEqual((magic, version, rcnt), (0x50575346, 2, 8))
        entry_id = struct.unpack_from("<I", swap, 48)[0]
        region_mask = ((entry_id >> SWAP_HEADER_MASK_SHIFT) & 0xFF
                       if entry_id & SWAP_HEADER_FLAGS_VALID else 0xFF)
        cold_ext_size = m.read_u32(m.syms["cold_expected_ext_size"])
        b2_probe_before = bytes(m.mu.mem_read(0x609682C0, 256))
        for i in range(rcnt):
            if (region_mask & (1 << i)) == 0:
                continue
            addr, size, off, _crc = struct.unpack_from("<4I", swap, 56 + i * 16)
            saved_regions.append((addr, size, swap[off : off + size]))
            if addr == A_TAIL_START:
                # Keep the staged cold extension executable until restore reaches
                # the A-tail slot; dirty and later verify the rest of that region.
                self.assertLess(cold_ext_size, size)
                m.mu.mem_write(addr + cold_ext_size, b"\x5A" * (size - cold_ext_size))
            elif addr != B1_START:
                m.mu.mem_write(addr, b"\x5A" * size)

        # Resume desktop: long-press BACK discarded, then short-press BACK restores SWAP -> radio
        desk_state = {"tick": 0, "in_exit": False, "exit_checked": False}

        def exit_anim_cb(uc, _a, _s, _ud) -> None:
            desk_state["in_exit"] = True
            if not desk_state["exit_checked"]:
                desk_state["exit_checked"] = True
                m._pending_actions.append(lambda mm: (
                    mm.invoke_sender(0x030A, 1),
                    mm.invoke_sender(0x030A, 0),
                    mm.invoke_sender(0x0301, 2),
                ))
                uc.emu_stop()

        def desktop_back_delay(mk: R9Machine, _n: int) -> None:
            desk_state["tick"] += 1
            if desk_state["tick"] == 2:
                def act_long_back(mm: R9Machine) -> None:
                    mm.invoke_sender(0x030A, 1)
                    mm.invoke_sender(0x030A, 2)
                    mm.invoke_sender(0x030A, 0)
                    self.assertEqual(mm.read_u32(mm.syms["fsx_back_pending"]), 0)
                    self.assertEqual(mm.root_original_calls, 0)
                _schedule_in_delay(mk, act_long_back)
            elif desk_state["tick"] == 5:
                def act_short_back(mm: R9Machine) -> None:
                    mm.invoke_sender(0x030A, 1)
                    mm.invoke_sender(0x030A, 0)
                _schedule_in_delay(mk, act_short_back)

        h_exit = m.mu.hook_add(UC_HOOK_CODE, exit_anim_cb,
                               begin=m.syms["run_exit_anim"] & ~1, end=m.syms["run_exit_anim"] & ~1)
        h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                              begin=0x60443AEC, end=0x60443AEC)
        m.on_delay_cb = desktop_back_delay
        m.delay_count = 0
        m.max_delays = 100
        exit_resumed_from_code_hook = False
        while True:
            if not exit_resumed_from_code_hook:
                m._ret(0)
            else:
                exit_resumed_from_code_hook = False
            pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
            if not m._pending_actions:
                break
            was_exit = desk_state["exit_checked"] and (m.mu.reg_read(UC_ARM_REG_PC) == (m.syms["run_exit_anim"] & ~1))
            actions = list(m._pending_actions)
            m._pending_actions.clear()
            ctx = m.mu.context_save()
            for fn in actions:
                fn(m)
            m.mu.context_restore(ctx)
            if was_exit:
                m.mu.hook_del(h_exit)
                exit_resumed_from_code_hook = True
        m.mu.hook_del(h_ret)

        self.assertTrue(desk_state["in_exit"])
        self.assertEqual(m.root_original_calls, 1)
        self.assertFalse(m.shutdown_called)
        self.assertEqual(m.read_u32(m.syms["fsx_back_pending"]), 0)
        self.assertEqual(m.read_u32(m.syms["fsx_capture_pending"]), 0)
        for addr, size, expected in saved_regions:
            self.assertEqual(bytes(m.mu.mem_read(addr, size)), expected, f"SWAP region {addr:#x} mismatch")
        self.assertEqual(bytes(m.mu.mem_read(0x609682C0, 256)), b2_probe_before,
                         "B2 waterfall history must remain unchanged across BACK.")
        if entry_id & SWAP_HEADER_MODE_LEAN:
            for addr in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
                self.assertEqual(bytes(m.mu.mem_read(addr, FB_BYTES)), b"\x00" * FB_BYTES,
                                 f"Lean BACK return must clear framebuffer {addr:#x}.")

    def test_06_r12_2_2_20_forced_back_roundtrips_constant_pool_and_stack(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        m.vfs["DEMO.FXA"] = (R13_PLUGIN_APP / "DEMO.FXA").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = cached_file_bytes(SD_APP / "UI" / "EXIT.ftx1off")
        m.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")

        snapshots: list[tuple[int, int]] = []
        roundtrip_target = test_repeat_count(20, 5)
        info_buf = 0x607E2200
        roundtrip = {"count": 0, "in_ticks": 0, "desktop_ready": 0, "first_tap": False}

        def record_metrics(mk: R9Machine) -> None:
            self.assertEqual(_call_thumb_temp_sp(mk, mk.syms["api_check_canary"]), 1)
            ok = _call_thumb_temp_sp(
                mk, mk.syms["api_get_fsx_mem_info"],
                info_buf, info_buf + 4, info_buf + 8, info_buf + 12, info_buf + 16, info_buf + 20,
            )
            self.assertEqual(ok, 1)
            _sb, _ss, shw, _ic, pused, ptot = struct.unpack("<6I", mk.mu.mem_read(info_buf, 24))
            snapshots.append((shw, ptot - pused))

        def on_delay(mk: R9Machine, _n: int) -> None:
            in_p = mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_PLUGIN)
            in_a = mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_ANIM)
            if in_p == 0 and in_a == 0:
                if roundtrip["in_ticks"] > 0:
                    roundtrip["in_ticks"] = 0
                    roundtrip["count"] += 1
                    _schedule_in_delay(mk, record_metrics)
                elif roundtrip["count"] == 0 and not roundtrip["first_tap"] and not mk.touch_queue:
                    roundtrip["desktop_ready"] += 1
                    if roundtrip["desktop_ready"] >= 4:
                        mk.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                        roundtrip["first_tap"] = True
                elif roundtrip["count"] < roundtrip_target and not mk.touch_queue:
                    mk.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            elif in_p != 0:
                roundtrip["in_ticks"] += 1
                if roundtrip["in_ticks"] == 5:
                    def act_back(mm: R9Machine) -> None:
                        mm.invoke_sender(0x030A, 1)
                        mm.invoke_sender(0x030A, 0)
                    _schedule_in_delay(mk, act_back)

        m.on_delay_cb = on_delay
        m.touch_queue = []
        _resume_loop(m, start_root=True, max_ticks=1600)
        self.assertEqual(roundtrip["count"], roundtrip_target,
                         f"Completed only {roundtrip['count']}/{roundtrip_target} roundtrips")
        pool_vals = {p for _shw, p in snapshots}
        shw_vals = [shw for shw, _p in snapshots]
        self.assertEqual(len(pool_vals), 1,
                         f"Pool leaked across {roundtrip_target} BACK roundtrips: {snapshots}")
        self.assertEqual(max(shw_vals), min(shw_vals),
                         f"Stack high-water drifted across {roundtrip_target} BACKs: {shw_vals}")

    def test_07_r13_sdx_gr2_single_layer_bmp_numbering_persistence_and_toast(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        m.run_from_root_hook(max_ticks=10)

        gr0_px, gr1_px, gr2_px = 0x001F, 0x07E0, 0xF800
        m.mu.mem_write(FB2_ADDR, struct.pack("<H", gr0_px) * (800 * 480))
        m.mu.mem_write(GR1_SHADOW_PTR, struct.pack("<I", FB1_ADDR))
        m.mu.mem_write(GR2_SHADOW_PTR, struct.pack("<I", FB0_ADDR))
        m.mu.mem_write(FB1_ADDR, b"\x00" * FB_BYTES)
        m.mu.mem_write(FB0_ADDR, b"\x00" * FB_BYTES)
        m.mu.mem_write(FB0_ADDR, struct.pack("<H", gr2_px) * 100)
        m.mu.mem_write(FB1_ADDR + 100 * 2, struct.pack("<H", gr1_px) * 100)
        m.mu.mem_write(FB1_ADDR + (479 * 800 + 799) * 2, struct.pack("<H", 0xFFE0))

        self.assertFalse(m.cap_dir_exists)
        loop_ctx = m.mu.context_save()
        before_rtc = m.rtc_get_calls
        m.invoke_sender(0x0301, 2)
        self.assertEqual(m.read_u32(m.syms["fsx_capture_pending"]), 1)
        _call_thumb_temp_sp(m, m.mod_syms["handle_pending_capture"], count=150_000_000)

        self.assertTrue(m.cap_dir_exists)
        self.assertIn("I:\\FTX-1\\Capture", m.mkdir_calls)
        self.assertEqual(m.rtc_get_calls, before_rtc, "Screenshot must NEVER call STOCK_RTC_GET!")
        self.assertIn("FSX00001.BMP", m.vfs_cap)
        bmp = m.vfs_cap["FSX00001.BMP"]
        self.assertEqual(len(bmp), 54 + 800 * 480 * 3)
        self.assertEqual(bmp[:2], b"BM")
        self.assertEqual(struct.unpack_from("<IIIHH", bmp, 14), (40, 800, 480, 1, 24))
        row479_off = 54 + 479 * 800 * 3
        self.assertEqual(bmp[row479_off : row479_off + 3], _rgb565_to_bgr888_bytes(gr2_px))
        self.assertEqual(bmp[row479_off + 100 * 3 : row479_off + 101 * 3], b"\x00\x00\x00")
        self.assertEqual(bmp[row479_off + 200 * 3 : row479_off + 201 * 3], b"\x00\x00\x00")
        self.assertEqual(bmp[54 + 799 * 3 : 54 + 800 * 3], b"\x00\x00\x00")
        self.assertEqual(m.open_files_without_system_font(), {})

        self.assertEqual(m.read_u32(m.syms["fsx_capture_toast_ticks"]), 100)
        m.invoke_sender(0x0301, 2)
        _call_thumb_temp_sp(m, m.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertIn("FSX00002.BMP", m.vfs_cap)

        # Resume desktop loop to count down 100-tick toast timer cleanly
        m.mu.context_restore(loop_ctx)
        m.delay_count = 0
        m.max_delays = 110
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=200_000_000)
        self.assertEqual(m.read_u32(m.syms["fsx_capture_toast_ticks"]), 0)

        saved_cap = dict(m.vfs_cap)
        del m
        gc.collect()

        m2 = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        m2.vfs_cap.update(saved_cap)
        m2.cap_dir_exists = True
        m2.run_from_root_hook(max_ticks=8)
        before_rtc2 = m2.rtc_get_calls
        m2.invoke_sender(0x0301, 2)
        _call_thumb_temp_sp(m2, m2.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertIn("FSX00003.BMP", m2.vfs_cap)
        self.assertEqual(m2.rtc_get_calls, before_rtc2)

    def test_08_r13_png_option_is_ignored_and_bmp_capture_stays_safe(self) -> None:
        # D3: PNG is removed; a stale PNG preference is logged and BMP remains the output.
        mpng = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        mpng.vfs_ui["CAPTURE.CFG"] = b"PNG\n"
        mpng.run_from_root_hook(max_ticks=10)
        mpng.mu.mem_write(FB2_ADDR, struct.pack("<H", 0x001F) * (800 * 480))
        mpng.mu.mem_write(GR1_SHADOW_PTR, struct.pack("<I", FB1_ADDR))
        mpng.mu.mem_write(GR2_SHADOW_PTR, struct.pack("<I", FB0_ADDR))
        mpng.mu.mem_write(FB1_ADDR, struct.pack("<H", 0x07E0) * (800 * 480))
        mpng.mu.mem_write(FB0_ADDR, b"\x00" * FB_BYTES)
        mpng.mu.mem_write(FB0_ADDR, struct.pack("<H", 0xF800) * 16)
        mpng.invoke_sender(0x0301, 2)
        mpng.call_thumb(mpng.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertIn("FSX00001.BMP", mpng.vfs_cap)
        self.assertTrue(mpng.vfs_cap["FSX00001.BMP"].startswith(b"BM"))
        self.assertIn(b"CAPTURE.CFG PNG option ignored", mpng.vfs.get("FSX.LOG", b""))
        del mpng
        gc.collect()

        # 2) Deferral while write fd active + SD/mkdir/fwrite/fclose errors + capture write watch
        merr = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        merr.run_from_root_hook(max_ticks=10)
        merr.write_u32(merr.syms["fsx"] + FSX_OFF_IN_PLUGIN, 1)
        pbuf = 0x607E2300
        mbuf = 0x607E2340
        merr.mu.mem_write(pbuf, b"I:\\FTX-1\\APP\\BUSY.WAV\x00")
        merr.mu.mem_write(mbuf, b"wb\x00")
        fp = merr.call_thumb(merr.syms["api_sd_fopen"], pbuf, mbuf)
        self.assertNotEqual(fp, 0)
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=50_000_000)
        self.assertEqual(merr.read_u32(merr.syms["fsx_capture_pending"]), 1)
        self.assertEqual(merr.read_u32(merr.syms["fsx_capture_deferred_shown"]), 1)
        self.assertEqual(merr.vfs_cap, {})
        self.assertEqual(merr.call_thumb(merr.syms["api_sd_fclose"], fp), 0)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertEqual(merr.read_u32(merr.syms["fsx_capture_pending"]), 0)
        self.assertIn("FSX00001.BMP", merr.vfs_cap)

        merr.vfs_cap.clear()
        merr.cap_dir_exists = False
        merr.write_u32(merr.syms["fsx_capture_next_id"], 0)
        merr.write_u32(FAT_MOUNT_FLAGS, 0)
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=50_000_000)
        self.assertEqual(merr.vfs_cap, {})

        merr.write_u32(FAT_MOUNT_FLAGS, 0xC0)
        merr.mkdir_fail_path = "I:\\FTX-1\\Capture"
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=50_000_000)
        self.assertEqual(merr.vfs_cap, {})
        merr.mkdir_fail_path = None

        # Short write failure: may leave partial file on close, MUST NOT increment capture_next_id
        merr.fail_fwrite_after = merr.fwrite_count + 2
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertLess(len(merr.vfs_cap.get("FSX00001.BMP", b"")), 54 + 800 * 480 * 3)
        self.assertEqual(merr.read_u32(merr.syms["fsx_capture_next_id"]), 1)
        merr.fail_fwrite_after = None

        merr.vfs_cap.clear()
        merr.fclose_rc = -1
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=150_000_000)
        self.assertEqual(merr.vfs_cap, {})
        self.assertEqual(merr.open_files_without_system_font(), {})
        self.assertEqual(merr.read_u32(merr.syms["fsx_capture_next_id"]), 1)
        merr.fclose_rc = 0

        # Valid capture after errors still lands full BMP at FSX00001.BMP under RAM write-watch
        covered = [
            (FB0_ADDR, FB0_ADDR + FB_BYTES), (FB1_ADDR, FB1_ADDR + FB_BYTES),
            (FB2_ADDR, FB2_ADDR + FB_BYTES), (FB3_ADDR, FB3_ADDR + FB_BYTES),
            (FB4_ADDR, FB4_ADDR + FB_BYTES),
            (B0_START, B0_START + B0_SIZE), (B1_START, B1_START + B1_SIZE),
            (A_TAIL_START, 0x60A00000), (0x606C2FBC, 0x606CD3C0),
            (0x6052C670, 0x6052F14A),
        ]
        bad_writes: list[tuple[int, int, int]] = []
        watch_ranges = [
            (0x60177000 - 64, 0x60232800 + 64 - 1),
            (0x603A9800 - 64, 0x606C2FBC + 64 - 1),
            (0x606CD3C0 - 64, 0x607E8B40 + 64 - 1),
            (0x608A8B40 - 64, 0x608C478C + 64 - 1),
            (0x6092478C - 64, 0x609EBE30 + 64 - 1),
        ]

        def on_cap_write(uc, _acc, addr, size, _val, _ud) -> None:
            if not any(lo <= addr and addr + size <= hi for lo, hi in covered):
                bad_writes.append((addr, size, uc.reg_read(UC_ARM_REG_PC)))

        hs = [merr.mu.hook_add(UC_HOOK_MEM_WRITE, on_cap_write, begin=lo, end=hi) for lo, hi in watch_ranges]
        before_rtc_err = merr.rtc_get_calls
        merr.invoke_sender(0x0301, 2)
        merr.call_thumb(merr.mod_syms["handle_pending_capture"], count=150_000_000)
        for h in hs:
            merr.mu.hook_del(h)
        self.assertEqual(bad_writes, [], f"Capture wrote outside covered RAM: {bad_writes[:10]}")
        self.assertEqual(len(merr.vfs_cap.get("FSX00001.BMP", b"")), 54 + 800 * 480 * 3)
        self.assertEqual(merr.rtc_get_calls, before_rtc_err)
        del merr
        gc.collect()




    def _assert_capture_inside_plugin(self, app: str) -> None:
        mp = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        mp.vfs[app] = (V3_PLUGIN_APP / app).read_bytes()
        mp.vfs["SWAP.BIN"] = cached_file_bytes(SD_APP / "SWAP.BIN")
        cap_state = {"in_ticks": 0, "done_capture": False, "post_ticks": 0,
                     "in_capture": 0, "capture_rtc_calls": 0, "ret_addrs": set()}
        cap_entry = mp.mod_syms["handle_pending_capture"] & ~1

        def _on_cap_ret(_uc, _addr, _size, _ud, cs=cap_state):
            if cs["in_capture"] > 0:
                cs["in_capture"] -= 1

        def _on_cap_enter(uc, _addr, _size, _ud, cs=cap_state, mach=mp):
            cs["in_capture"] += 1
            ret = uc.reg_read(UC_ARM_REG_LR) & ~1
            if ret and ret not in cs["ret_addrs"]:
                cs["ret_addrs"].add(ret)
                mach.mu.hook_add(UC_HOOK_CODE, _on_cap_ret, begin=ret, end=ret)

        def _on_rtc_in_cap(_uc, _addr, _size, _ud, cs=cap_state):
            if cs["in_capture"] > 0:
                cs["capture_rtc_calls"] += 1

        mp.mu.hook_add(UC_HOOK_CODE, _on_cap_enter, begin=cap_entry, end=cap_entry)
        mp.mu.hook_add(UC_HOOK_CODE, _on_rtc_in_cap, begin=STOCK_RTC_GET, end=STOCK_RTC_GET)

        def on_p_delay(mk: R9Machine, _n: int, cs=cap_state) -> None:
            if mk.read_u32(mk.syms["fsx"] + FSX_OFF_IN_PLUGIN) != 0:
                cs["in_ticks"] += 1
                if app == "GLOBE3D.FXA" and cs["in_ticks"] == 1:
                    _schedule_in_delay(mk, lambda mm: mm.touch_queue.extend([(2, 300, 290)]))
                if cs["in_ticks"] == 6:
                    _schedule_in_delay(mk, lambda mm: mm.invoke_sender(0x0301, 2))
                elif cs["in_ticks"] > 6 and "FSX00001.BMP" in mk.vfs_cap:
                    cs["done_capture"] = True
                    cs["post_ticks"] += 1

        mp.on_delay_cb = on_p_delay
        defer_app_tap_until_desktop(mp)
        _resume_loop(mp, start_root=True, max_ticks=60)
        self.assertTrue(cap_state["done_capture"], f"S-DX capture did not complete inside {app}")
        self.assertGreaterEqual(cap_state["post_ticks"], 1, f"{app} exited instead of continuing!")
        self.assertEqual(mp.read_u32(mp.syms["fsx"] + FSX_OFF_IN_PLUGIN), 1, f"{app} should remain active!")
        self.assertEqual(len(mp.vfs_cap["FSX00001.BMP"]), 54 + 800 * 480 * 3)
        self.assertEqual(cap_state["capture_rtc_calls"], 0)
        self.assertEqual(mp.open_files_without_system_font(), {})
        del mp
        gc.collect()

    def test_08_capture_inside_audiocap_plugin(self) -> None:
        self._assert_capture_inside_plugin("AUDIOCAP.ftx1app")

    def test_08_capture_inside_cube3d_plugin(self) -> None:
        self._assert_capture_inside_plugin("CUBE3D.ftx1app")

    def test_08_capture_inside_demo_plugin(self) -> None:
        self._assert_capture_inside_plugin("DEMO.ftx1app")

    def test_08_capture_inside_dmrdiag_plugin(self) -> None:
        self._assert_capture_inside_plugin("DMRDIAG.ftx1app")

    def test_08_capture_inside_freqhud_plugin(self) -> None:
        self._assert_capture_inside_plugin("FREQHUD.ftx1app")

    def test_08_capture_inside_sysinfo_plugin(self) -> None:
        self._assert_capture_inside_plugin("SYSINFO.ftx1app")

    def test_08_capture_inside_touchcal_plugin(self) -> None:
        self._assert_capture_inside_plugin("TOUCHCAL.ftx1app")

    def test_08_capture_inside_vfpbench_plugin(self) -> None:
        self._assert_capture_inside_plugin("VFPBENCH.ftx1app")



if __name__ == "__main__":
    unittest.main(verbosity=2)
