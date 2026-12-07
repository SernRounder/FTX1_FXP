"""FXV3 app lifecycle, pixel-exact present, geometry, and FXP2 rejection tests."""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import unittest
import zlib
from pathlib import Path

from elf32 import Elf32
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import fsx_v3_pack  # noqa: E402
import make_ftx1font  # noqa: E402
from test_fsx_r9 import (FB_BYTES, FB0_ADDR, FB3_ADDR, R9Machine, SNAPSHOT,
                         VdcDisplayTimeline)  # noqa: E402
from v3_test_support import (SemaphoreDeadlockError, build_inline_v3_pkg as _build_inline_v3_pkg,
                             run_r9_desktop_lifecycle)  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
FIXTURES = OUT / "test-fixtures" / "APP"
V30_FIXTURES = ROOT / "impl" / "fixtures" / "v30-apps"
DMR_INPUT = OUT / "SD" / "FTX-1"
CANVAS_ADDR = 0x607ED340
B0_BASE_ADDR = 0x607E8B40
CANVAS_APPS = frozenset({"DEMO", "CUBE3D", "TOUCHCAL", "VFPBENCH", "FREQHUD", "DEMO3"})


def _update_radio_snapshot(machine: R9Machine, step: int) -> None:
    freq_hz = 14_074_000 + step * 1000
    s_raw = (step * 23) % 240
    buf = bytearray(machine.mu.mem_read(SNAPSHOT, 0x130))
    buf[0x00] = 0x20
    struct.pack_into(">I", buf, 0x0A, freq_hz)
    buf[0xA3] = 0x01
    buf[0xCF] = s_raw
    buf[0xEF] = 0x06
    buf[0x11B] = (s_raw + 30) % 240
    machine.mu.mem_write(SNAPSHOT, bytes(buf))


def _seed_dmr_fixtures(machine: R9Machine) -> None:
    machine.vfs["DMRREQ.BIN"] = (DMR_INPUT / "DMRREQ.BIN").read_bytes()
    for path in (DMR_INPUT / "DMRPK").rglob("*"):
        if path.is_file():
            key = path.relative_to(DMR_INPUT).as_posix().upper()
            machine.vfs[key] = path.read_bytes()


def _install_multiframe_monitors(machine: R9Machine, app_name: str, *,
                                 track_fb_budget: bool = False) -> dict[str, object]:
    timeline = VdcDisplayTimeline(machine)
    state: dict[str, object] = {
        "timeline": timeline,
        "pending_snap": None,
        "frames": [],
        "mismatch_msg": None,
        "vis_writes": 0,
        "fb_writes": 0,
        "in_present": False,
        "app_fb_writes": 0,
        "present_fb_writes": 0,
    }
    fb_ranges = ((FB0_ADDR, FB0_ADDR + FB_BYTES), (FB3_ADDR, FB3_ADDR + FB_BYTES))

    def on_fb_write(_uc, _access, address, size, _value, _ud) -> None:
        if not machine.read_u32(machine.syms["fsx"] + 0x124):
            return
        vis_ptr = timeline.read_ptrs[5]
        if vis_ptr <= address < vis_ptr + FB_BYTES:
            state["vis_writes"] = int(state["vis_writes"]) + size
        if track_fb_budget:
            end = address + size
            cnt = sum(max(0, min(end, hi) - max(address, lo)) for lo, hi in fb_ranges)
            if state["in_present"]:
                state["present_fb_writes"] = int(state["present_fb_writes"]) + cnt
            else:
                state["app_fb_writes"] = int(state["app_fb_writes"]) + cnt

    machine.mu.hook_add(UC_HOOK_MEM_WRITE, on_fb_write,
                        begin=FB0_ADDR, end=FB3_ADDR + FB_BYTES - 1)

    v3_present_addr = machine.syms["v3_present_canvas"] & ~1

    def on_v3_present(uc, _addr, _size, _ud) -> None:
        if not uc.mem_read(machine.syms["fsx"] + 0x124, 4) != b"\0\0\0\0":
            return
        state["in_present"] = True
        state["present_fb_writes"] = 0
        canvas_acq = bool(machine.read_u32(machine.syms["fsx_v3_canvas_acquired"])) if "fsx_v3_canvas_acquired" in machine.syms else (app_name in CANVAS_APPS)
        state["pending_snap"] = {
            "canvas": bytes(uc.mem_read(CANVAS_ADDR, FB_BYTES)),
            "fb0": bytes(uc.mem_read(FB0_ADDR, FB_BYTES)),
            "fb3": bytes(uc.mem_read(FB3_ADDR, FB_BYTES)),
            "vis_writes": int(state["vis_writes"]),
            "canvas_acq": canvas_acq,
        }
        state["vis_writes"] = 0

    machine.mu.hook_add(UC_HOOK_CODE, on_v3_present,
                        begin=v3_present_addr, end=v3_present_addr)

    orig_vdc_cb = timeline.on_vdc_event

    def on_vdc(mach, kind, layer, value) -> None:
        orig_vdc_cb(mach, kind, layer, value)
        if kind != "read" or layer != 5 or not mach.read_u32(mach.syms["fsx"] + 0x124):
            return
        snap = state["pending_snap"]
        if snap is None:
            return
        state["pending_snap"] = None
        state["in_present"] = False
        visible = bytes(mach.mu.mem_read(value, FB_BYTES))
        frames = state["frames"]
        assert isinstance(frames, list)
        idx = len(frames)
        fb_written = int(state["app_fb_writes"]) + int(state["present_fb_writes"])
        state["app_fb_writes"] = 0
        state["present_fb_writes"] = 0
        if snap["vis_writes"] != 0 and state["mismatch_msg"] is None:
            state["mismatch_msg"] = (
                f"{app_name} frame #{idx}: wrote {snap['vis_writes']} B directly to visible FB "
                f"before flip"
            )
        if snap["canvas_acq"]:
            expected = snap["canvas"]
            if visible != expected and state["mismatch_msg"] is None:
                state["mismatch_msg"] = (
                    f"{app_name} frame #{idx}: visible FB 0x{value:08X} != B0 canvas 0x{CANVAS_ADDR:08X}"
                )
        else:
            expected = snap["fb0"] if value == FB0_ADDR else snap["fb3"]
            if visible != expected and state["mismatch_msg"] is None:
                state["mismatch_msg"] = (
                    f"{app_name} frame #{idx}: visible FB 0x{value:08X} != pre-present backbuffer"
                )
            elif visible == snap["canvas"] and state["mismatch_msg"] is None:
                state["mismatch_msg"] = (
                    f"{app_name} frame #{idx}: visible FB 0x{value:08X} was overwritten by B0 canvas"
                )
        frames.append({
            "idx": idx,
            "ptr": value,
            "digest": timeline.samples[-1]["digest"],
            "vis_writes": snap["vis_writes"],
            "fb_writes": fb_written,
            "canvas_acq": snap["canvas_acq"],
        })

    machine.on_vdc_event_cb = on_vdc
    return state


def _run_app_multiframe(self: unittest.TestCase, app_name: str, *,
                        min_presents: int = 10, max_active_ticks: int = 80,
                        track_fb_budget: bool = False,
                        package_override: bytes | None = None,
                        back_after_present_count: int | None = None,
                        max_insns: int = 3_000_000_000) -> tuple[R9Machine, dict[str, object]]:
    package_path = FIXTURES / f"{app_name}.FXA"
    package = package_override if package_override is not None else package_path.read_bytes()
    self.assertEqual(package[:4], b"FXV3", f"{app_name} test alias must remain v3")
    machine = R9Machine(skip_splash=True)
    if app_name == "SYSINFO":
        nor_fixture = 0x183E0000
        machine.mu.mem_map(nor_fixture, 0x20000)
        machine.mu.mem_write(nor_fixture, b"\xff" * 0x20000)
    if app_name == "DMRDIAG":
        _seed_dmr_fixtures(machine)
    if app_name == "DEMO3":
        module_elf = ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf"
        if not module_elf.is_file():
            module_elf = ROOT / "tmp" / "build-en" / "fsx_v3_module.elf"
        task_slot = Elf32(module_elf).symbols()["g_tasks"] + 8
        registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
        delay_addr = next(int(row["address"], 0) for row in registry["signatures"]
                          if row["name"] == "dly_tsk")
        def finish_cooperative_worker(uc, _address, _size, _ud):
            if (machine.read_u32(machine.syms["fsx"] + 0x124)
                    and machine.read_u32(machine.syms["fsx_back_pending"])):
                uc.mem_write(task_slot, b"\0\0\0\0")
        machine.mu.hook_add(UC_HOOK_CODE, finish_cooperative_worker,
                            begin=delay_addr, end=delay_addr)

    mon = _install_multiframe_monitors(machine, app_name, track_fb_budget=track_fb_budget)
    frames = mon["frames"]
    assert isinstance(frames, list)
    if back_after_present_count is not None:
        def back_on_present(mach: R9Machine, _count: int, _value: int) -> None:
            if (mach.read_u32(mach.syms["fsx"] + 0x124) and
                    len(frames) >= back_after_present_count):
                ctrl["back_sent"] = True
                mach.write_u32(mach.syms["fsx_back_pending"], 1)
        machine.on_flip_cb = back_on_present

    if app_name == "DEMO":
        # DEMO renders one frame per launch; relaunch 10 times from desktop in one session.
        machine.vfs["DEMO.FXA"] = package
        machine.touch_queue.clear()
        machine.max_delays = 400
        demo = {"launches": 0, "in_app": False, "launching": False, "stopped": False}

        def on_demo_delay(mach: R9Machine, count: int) -> None:
            active = bool(mach.read_u32(mach.syms["fsx"] + 0x124))
            in_anim = bool(mach.read_u32(mach.syms["fsx"] + 0x120))
            if not active:
                if demo["in_app"]:
                    demo["in_app"] = False
                    demo["launching"] = False
                if len(frames) >= min_presents and not in_anim and not demo["stopped"]:
                    demo["stopped"] = True
                    mach.max_delays = count
                    return
                if not in_anim and not demo["launching"] and not mach.touch_queue:
                    mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                    demo["launching"] = True
                return
            if not demo["in_app"]:
                demo["in_app"] = True
                demo["launching"] = False
                demo["launches"] += 1
            mach.write_u32(mach.syms["fsx_back_pending"], 1)

        machine.on_delay_cb = on_demo_delay
        before = len(machine.flip_calls)
        machine.run_from_root_hook(max_ticks=400, max_insns=max_insns)
        self.assertGreaterEqual(demo["launches"], min_presents,
                                f"DEMO launched only {demo['launches']} < {min_presents} times")
        self.assertGreaterEqual(len(frames), min_presents,
                                f"DEMO produced only {len(frames)} < {min_presents} presents")
        self.assertIsNone(mon["mismatch_msg"], mon["mismatch_msg"])
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "DEMO did not return to desktop on BACK")
        self.assertEqual(machine.open_files_without_system_font(), {})
        self.assertGreater(len(machine.flip_calls), before)
        return machine, mon

    machine.vfs[f"{app_name}.FXA"] = package
    machine.touch_queue.clear()
    machine.max_delays = max_active_ticks + 60
    ctrl = {"started": False, "ticks": 0, "back_sent": False}

    def on_delay(mach: R9Machine, count: int) -> None:
        if count == 1:
            mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
        if not mach.read_u32(mach.syms["fsx"] + 0x124):
            return
        ctrl["started"] = True
        ctrl["ticks"] += 1
        t = ctrl["ticks"]
        if app_name == "CUBE3D":
            if t == 2:
                mach.touch_queue.extend([(2, 420, 24), (1, 0, 0), (0, 0, 0)])
            elif t == 4:
                mach.touch_queue.extend([(2, 520, 24), (1, 0, 0), (0, 0, 0)])
        elif app_name == "FREQHUD":
            _update_radio_snapshot(mach, t)
        elif app_name == "TOUCHCAL":
            if t == 2:
                mach.touch_queue.extend([(2, 580, 30), (1, 0, 0), (0, 0, 0)])
            elif t >= 3 and not mach.touch_queue and len(frames) < min_presents:
                mach.touch_queue.extend([(2, 100 + t * 10, 180), (1, 0, 0), (0, 0, 0)])
        elif app_name == "SYSINFO":
            if 2 <= t <= 40 and not mach.touch_queue and len(frames) < min_presents:
                tab = (t // 3) % 7
                mach.touch_queue.extend([(2, 60 + tab * 111, 60), (1, 0, 0), (0, 0, 0)])
        elif app_name == "AUDIOCAP":
            if t >= 2 and not mach.touch_queue:
                x_btn = 120 if ((t // 3) % 2 == 0) else 45
                mach.touch_queue.extend([(2, x_btn, 100), (1, 0, 0), (0, 0, 0)])
        elif app_name == "DMRDIAG":
            if t == 2:
                mach.touch_queue.extend([(2, 75, 78), (1, 0, 0), (0, 0, 0)])  # Run All
            elif t in (10, 11, 12, 13):
                mach.write_u32(mach.syms["fsx_enc_accum"], 0xFFFFFFFF)
            elif t == 15:
                mach.touch_queue.extend([(2, 480, 28), (1, 0, 0), (0, 0, 0)])  # Refresh
            elif t in (17, 18, 19, 20):
                mach.write_u32(mach.syms["fsx_enc_accum"], 1)
        elif app_name == "PROBE":
            if 2 <= t <= 8:
                mach.write_u32(mach.syms["fsx_enc_accum"], 1)
            elif 9 <= t <= 16:
                mach.write_u32(mach.syms["fsx_enc_accum"], 0xFFFFFFFF)

        if len(frames) >= min_presents and not ctrl["back_sent"]:
            ctrl["back_sent"] = True
            if app_name == "CUBE3D":
                mach.touch_queue.extend([(2, 730, 24), (1, 0, 0), (0, 0, 0)])
            elif app_name == "DEMO3":
                mach.touch_queue.extend([(2, 60, 400), (1, 0, 0), (0, 0, 0)])
                mach.write_u32(mach.syms["fsx_back_pending"], 1)
            else:
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

    machine.on_delay_cb = on_delay
    before = len(machine.flip_calls)
    machine.run_from_root_hook(max_ticks=max_active_ticks + 30, max_insns=max_insns)
    tracker = getattr(machine, "_norti_sem_tracker", None)
    if tracker is not None and tracker.deadlock_error is not None:
        raise tracker.deadlock_error
    self.assertTrue(ctrl["started"], f"{app_name} did not start from the desktop")
    self.assertIsNone(mon["mismatch_msg"], mon["mismatch_msg"])
    self.assertGreaterEqual(len(frames), min_presents,
                            f"{app_name} produced only {len(frames)} < {min_presents} presents")
    want_canvas = app_name in CANVAS_APPS
    self.assertTrue(all(bool(f["canvas_acq"]) == want_canvas for f in frames),
                    f"{app_name} canvas_acquired mismatch (expected {want_canvas}): {frames}")
    self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                     f"{app_name} did not return to desktop on BACK")
    self.assertEqual(machine.open_files_without_system_font(), {},
                     f"{app_name} left an app file handle open")
    self.assertGreater(len(machine.flip_calls), before)
    return machine, mon


def _lifecycle_case(app_name: str):
    def test(self: unittest.TestCase) -> None:
        _run_app_multiframe(self, app_name, min_presents=10)
    test.__name__ = f"test_{app_name.lower()}_desktop_launch_draw_and_back_return"
    test.__qualname__ = f"V3DesktopAppLifecycleTests.{test.__name__}"
    return test


class V3DesktopAppLifecycleTests(unittest.TestCase):
    def _assert_app(self, name: str) -> None:
        _lifecycle_case(name)(self)

    def test_demo_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("DEMO")
    def test_cube3d_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("CUBE3D")
    def test_touchcal_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("TOUCHCAL")
    def test_vfpbench_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("VFPBENCH")
    def test_freqhud_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("FREQHUD")
    def test_sysinfo_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("SYSINFO")
    def test_audiocap_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("AUDIOCAP")
    def test_dmrdiag_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("DMRDIAG")
    def test_probe_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("PROBE")
    def test_demo3_desktop_launch_draw_and_back_return(self) -> None: self._assert_app("DEMO3")

    def test_v30_precompiled_apps_run_without_rebuild_and_reclaim_resources(self) -> None:
        # 2026-12-06 decision: adopt 0x0301 directly without a 0x0300 runtime compat layer.
        # Verify frozen 0x0300 fixtures are cleanly rejected without crash/leaks, AND recompiled
        # 0x0301 builds launch, present 4+ frames, exit on BACK, and reclaim all 4-slot sync/task state.
        manifest_path = V30_FIXTURES / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["platform"], "v3.0.0")
        expected_sha256 = {
            "DEMO3": "671048aff60e599a310d58a9b2f6f0da3677450f33ec55e64044b9ea53f67333",
            "CUBE3D": "374584b2a3c467e945e4cb555413f34d2405216376eff6a9f362f65635f1e441",
            "PROBE": "fd73a1d41f592aab4044d7ea13237d6458679d15919316b1ec2da00627aed3b4",
            "DMRDIAG": "99be2f3863844e6c4de261565755a3ecb8748626f20b35ef440b12595fa85a57",
            "SYSINFO": "4f4b9a8d3a19d81efad719ddde0c3cdee61a110171848d5299a467cf0bdb4b70",
        }
        self.assertEqual({row["app"] for row in manifest["applications"]}, set(expected_sha256))
        for row in manifest["applications"]:
            app_name = row["app"]
            with self.subTest(app=app_name):
                v30_pkg = (V30_FIXTURES / row["file"]).read_bytes()
                digest = hashlib.sha256(v30_pkg).hexdigest()
                self.assertEqual(digest, expected_sha256[app_name])
                self.assertEqual(row["sha256"], digest)
                self.assertEqual(row["size"], len(v30_pkg))
                self.assertEqual(struct.unpack_from("<I", v30_pkg, 8)[0], 0x0300)

                rej_m = R9Machine(skip_splash=True)
                rej_m.vfs[f"{app_name}.FXA"] = v30_pkg
                rej_m.on_delay_cb = (
                    lambda mach, cnt: mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                    if cnt == 2 else None
                )
                rej_m.run_from_root_hook(max_ticks=15)
                self.assertFalse(rej_m.read_u32(rej_m.syms["fsx"] + 0x124),
                                 f"{app_name} legacy 0x0300 must not enter plugin execution")
                self.assertFalse(rej_m.shutdown_called,
                                 f"{app_name} legacy 0x0300 rejection must not trigger reboot")
                self.assertEqual(rej_m.open_files_without_system_font(), {})

                machine, mon = _run_app_multiframe(
                    self, app_name, min_presents=4, max_active_ticks=100,
                    back_after_present_count=4, max_insns=750_000_000,
                )
                frames = mon["frames"]
                self.assertIsInstance(frames, list)
                self.assertGreaterEqual(len(frames), 4,
                                        f"{app_name} 0x0301 binary did not draw four frames")
                self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                                 f"{app_name} 0x0301 binary did not return to desktop on BACK")
                self.assertEqual(machine.open_files_without_system_font(), {},
                                 f"{app_name} 0x0301 binary leaked a file handle")
                self.assertEqual(machine.read_u32(machine.syms["fsx_key_passthrough_mask"]), 0,
                                 f"{app_name} left key pass-through enabled")
                self.assertEqual(machine.read_u32(machine.syms["fsx_back_mode"]), 0,
                                 f"{app_name} BACK mode was not cleared")
                self.assertEqual(machine.read_u32(machine.syms["fsx_rx_ring_enabled"]), 0,
                                 f"{app_name} left the receive ring enabled")

                flags = machine.mod_syms["g_flgs"]
                sems = machine.mod_syms["g_sems"]
                for slot in range(4):
                    self.assertEqual(machine.read_u32(flags + slot * 16 + 8), 0,
                                     f"{app_name} left flag slot {slot} owned")
                    self.assertEqual(machine.read_u32(flags + slot * 16 + 12), 0,
                                     f"{app_name} left flag slot {slot} with waiters")
                    self.assertEqual(machine.read_u32(sems + slot * 16 + 8), 0,
                                     f"{app_name} left semaphore slot {slot} owned")
                    self.assertEqual(machine.read_u32(sems + slot * 16 + 12), 0,
                                     f"{app_name} left semaphore slot {slot} with waiters")
                tasks = machine.mod_syms["g_tasks"]
                for slot in range(4):
                    self.assertEqual(machine.read_u32(tasks + slot * 568 + 8), 0,
                                     f"{app_name} left task slot {slot} running")
                print(f"PASS_V30_REJECT_AND_V31_APP {app_name} frames={len(frames)}", flush=True)

    def test_freqhud_multiframe_no_alternation_and_within_fb_budget(self) -> None:
        _machine, mon = _run_app_multiframe(
            self, "FREQHUD", min_presents=12, max_active_ticks=60, track_fb_budget=True,
        )
        frames = mon["frames"]
        assert isinstance(frames, list)
        self.assertGreaterEqual(len(frames), 12)
        digests = [str(row["digest"]) for row in frames]
        # Monotonically changing radio state must produce distinct forward frames, never A-B-A-B oscillation.
        for idx in range(2, len(digests)):
            self.assertFalse(
                digests[idx] == digests[idx - 2] and digests[idx] != digests[idx - 1],
                f"FREQHUD visible frame oscillated A-B-A at frame #{idx}: {digests[idx - 2:idx + 1]}",
            )
        self.assertGreater(len(set(digests)), 6, f"FREQHUD did not advance across radio updates: {digests}")
        for row in frames:
            self.assertEqual(row["vis_writes"], 0, f"FREQHUD wrote visible FB mid-draw: {row}")
            self.assertLessEqual(
                int(row["fb_writes"]), int(1.1 * FB_BYTES),
                f"FREQHUD frame #{row['idx']} FB writes {row['fb_writes']} exceeded 1.1 frames ({FB_BYTES})",
            )

    def test_dmrdiag_multiframe_no_alternation_and_no_visible_draw(self) -> None:
        _machine, mon = _run_app_multiframe(self, "DMRDIAG", min_presents=12, max_active_ticks=80)
        frames = mon["frames"]
        assert isinstance(frames, list)
        self.assertGreaterEqual(len(frames), 12)
        digests = [str(row["digest"]) for row in frames]
        for idx in range(2, len(digests)):
            self.assertFalse(
                digests[idx] == digests[idx - 2] and digests[idx] != digests[idx - 1],
                f"DMRDIAG visible frame oscillated A-B-A at frame #{idx}: {digests[idx - 2:idx + 1]}",
            )
        self.assertGreater(len(set(digests)), 4, f"DMRDIAG did not advance across batch/scroll updates: {digests}")
        for row in frames:
            self.assertEqual(row["vis_writes"], 0, f"DMRDIAG wrote visible FB mid-draw: {row}")

    def test_v3_canvas_geometry_corners_center_and_top_clean(self) -> None:
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-geom",
            "geom_v3",
            '#include <stdint.h>\n'
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || k->abi_version != FSX_V3_ABI_VERSION ||\n'
            '      k->struct_size < sizeof(fsx_v3_ctx) ||\n'
            '      !k->gfx.canvas_acquire || !k->gfx.present || !k->gfx.fill_rect)\n'
            '    return FSX_V3_E_INVALID;\n'
            '  uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();\n'
            '  if (!fb) return FSX_V3_E_UNSUPPORTED;\n'
            '  k->gfx.fill_rect(fb, 0u, 0u, 800u, 480u, 0x0841u);\n'
            '  k->gfx.fill_rect(fb, 0u, 0u, 16u, 16u, 0xF800u);\n'
            '  k->gfx.fill_rect(fb, 784u, 0u, 16u, 16u, 0x07E0u);\n'
            '  k->gfx.fill_rect(fb, 0u, 464u, 16u, 16u, 0x001Fu);\n'
            '  k->gfx.fill_rect(fb, 784u, 464u, 16u, 16u, 0xFFE0u);\n'
            '  k->gfx.fill_rect(fb, 392u, 232u, 16u, 16u, 0x07FFu);\n'
            '  (void)k->gfx.present(0u, 480u);\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
            '  return FSX_V3_OK;\n'
            '}\n',
            name_zh="几何测试", name_en="Geom Test",
            summary_zh="四角中心几何标记验证", summary_en="Corners and center marker test",
        )
        machine = R9Machine(skip_splash=True)
        captured: dict[str, bytes] = {}

        def on_flip_geom(mach, _count, visible_ptr) -> None:
            if mach.read_u32(mach.syms["fsx"] + 0x124) and "frame" not in captured:
                captured["frame"] = bytes(mach.mu.mem_read(visible_ptr, FB_BYTES))
                captured["b0_head"] = bytes(mach.mu.mem_read(B0_BASE_ADDR, 18432))

        state = run_r9_desktop_lifecycle(
            machine, package, "GEOMV3.FXA", back_after_ticks=6,
            on_flip_extra=on_flip_geom,
        )
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertIn("frame", captured)
        frame = captured["frame"]
        self.assertNotEqual(frame[:18432], captured["b0_head"],
                            "Top rows must not contain app code bytes from B0 base")

        def px(x: int, y: int) -> int:
            return struct.unpack_from("<H", frame, (y * 800 + x) * 2)[0]

        markers = (
            (0, 0, 0xF800),
            (784, 0, 0x07E0),
            (0, 464, 0x001F),
            (784, 464, 0xFFE0),
            (392, 232, 0x07FF),
        )
        for mx, my, color in markers:
            for dy in range(16):
                for dx in range(16):
                    self.assertEqual(px(mx + dx, my + dy), color,
                                     f"Marker mismatch at ({mx + dx},{my + dy})")
        for x in range(16, 784):
            for y in range(0, 12):
                self.assertEqual(px(x, y), 0x0841,
                                 f"Unexpected top-strip pixel at ({x},{y}): 0x{px(x, y):04X}")
        self.assertEqual(px(400, 479), 0x0841)
        self.assertEqual(px(0, 240), 0x0841)
        self.assertEqual(px(799, 240), 0x0841)

    def test_desktop_rejects_fxp2_with_bilingual_message(self) -> None:
        fxp2_pkg = b"FXP2" + b"\x00" * 508
        build_variants = [(OUT, None)]
        en_out = OUT / "en"
        if (en_out / "FTX-1_DISPLAY_V0110.SFL").is_file():
            build_variants.append((en_out, None))

        for build_dir, _unused in build_variants:
            manifest = json.loads((build_dir / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
            lang = manifest["language"]
            expected_msg = (
                "FXP V2 应用已不支持，请升级到 v3" if lang == "zh"
                else "FXP V2 is no longer supported; upgrade to v3"
            )
            with self.subTest(lang=lang):
                machine = R9Machine(
                    sfl_path=build_dir / "FTX-1_DISPLAY_V0110.SFL",
                    elf_path=build_dir / "fsx-r9.elf",
                    skip_splash=True,
                )
                sd_app = build_dir / "SD" / "FTX-1" / "APP"
                machine.vfs["SWAP.BIN"] = (sd_app / "SWAP.BIN").read_bytes()
                machine.vfs_ui["FSX.ftx1sys"] = (sd_app / "UI" / "FSX.ftx1sys").read_bytes()
                machine.vfs_ui["FONT.FXF"] = (sd_app / "UI" / "FONT.FXF").read_bytes()
                machine.vfs["OLDV2.FXA"] = fxp2_pkg
                machine.touch_queue.clear()
                machine.run_from_root_hook(max_ticks=6)

                fsx_base = machine.syms["fsx"]
                self.assertEqual(machine.read_u32(machine.syms["fsx_active"]), 1)
                self.assertEqual(machine.read_u32(fsx_base + 0x5C), 0,
                                 "FXP2 package must not be added as a launchable plugin")
                self.assertEqual(machine.read_u32(fsx_base + 0x60), 1,
                                 "FXP2 package must increment rejected_count")
                reject_bytes = bytes(machine.mu.mem_read(fsx_base + 0x160, 64))
                reject_text = reject_bytes.split(b"\0", 1)[0].decode("utf-8")
                self.assertIn("OLDV2.FXA", reject_text)
                self.assertIn("FXP V2", reject_text)

                # Also verify launch_plugin_with_anim fallback sets the full localized status string.
                machine.vfs["SWAPV2.FXA"] = fxp2_pkg
                plugins_base = machine.mod_syms["plugins"]
                machine.mu.mem_write(plugins_base, b"SWAPV2.FXA\0")
                machine.mu.mem_write(plugins_base + 0x7D, b"\x01")  # valid = 1 (128 B U2 record)
                machine.write_u32(fsx_base + 0x5C, 1)  # plugin_count = 1
                machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0)
                status_bytes = bytes(machine.mu.mem_read(fsx_base + 0x130, 48))
                status_text = status_bytes.split(b"\0", 1)[0].decode("utf-8")
                self.assertEqual(status_text, expected_msg)
                self.assertEqual(machine.open_files_without_system_font(), {})

    def test_v3_app_screenshot_request_writes_bmp_in_r9_vfs(self) -> None:
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-shot",
            "shot_v3",
            '#include <stdint.h>\n'
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (!k || k->abi_version != FSX_V3_ABI_VERSION ||\n'
            '      k->struct_size < sizeof(fsx_v3_ctx) ||\n'
            '      !k->gfx.canvas_acquire || !k->gfx.present ||\n'
            '      !k->gfx.fill_rect || !k->gfx.screenshot_request)\n'
            '    return FSX_V3_E_INVALID;\n'
            '  uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();\n'
            '  if (!fb) return FSX_V3_E_UNSUPPORTED;\n'
            '  k->gfx.fill_rect(fb, 0u, 0u, 800u, 480u, 0x07E0u);\n'
            '  (void)k->gfx.present(0u, 480u);\n'
            '  (void)k->gfx.screenshot_request();\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
            '  return FSX_V3_OK;\n'
            '}\n',
            name_zh="截图测试", name_en="Shot Test",
            summary_zh="v3 应用截图写入验证", summary_en="v3 screenshot write check",
        )
        machine = R9Machine(skip_splash=True)
        machine.cap_dir_exists = True
        state = run_r9_desktop_lifecycle(machine, package, "SHOTV3.FXA", back_after_ticks=6)
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertIn("FSX00001.BMP", machine.vfs_cap)
        bmp = machine.vfs_cap["FSX00001.BMP"]
        self.assertTrue(bmp.startswith(b"BM"))
        self.assertGreater(len(bmp), 54)
        self.assertEqual(machine.open_files_without_system_font(), {},
                         "v3 app return leaked a filesystem handle")

    def test_v31_filesystem_multiopen_mutations_and_font_suspend_resume(self) -> None:
        """v3.1 permits two app handles and suspends the font file on a glyph miss."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-fs-quota",
            "quota_v3",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static int finish(const fsx_v3_ctx *k, uint8_t result) {
  fsx_v3_file_t f = k->fs.open("I:\\FTX-1\\APP\\V31FS.RESULT", "wb");
  if (!f) return -90;
  uint32_t n = 0u;
  (void)k->fs.write(f, &result, 1u, &n);
  (void)k->fs.close(f);
  return result == 0xA5u ? 0 : -91;
}
static int fail(const fsx_v3_ctx *k, uint8_t result) { (void)finish(k, result); return -(int)result; }
int app_main(const fsx_v3_ctx *k) {
  if (!k || k->struct_size < sizeof(fsx_v3_ctx) ||
      !k->fs.mkdir || !k->fs.remove || !k->fs.rename ||
      !k->fs.stat || !k->fs.tell) return -1;
  (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
  k->time.delay_ticks(1u);
  if (k->fs.mkdir("I:\\FTX-1\\APP\\V31TMP") != FSX_V3_OK) return fail(k, 1u);
  fsx_v3_file_t a = k->fs.open("I:\\FTX-1\\APP\\ONE.TXT", "wb");
  fsx_v3_file_t b = k->fs.open("I:\\FTX-1\\APP\\TWO.TXT", "wb");
  if (!a || !b) return fail(k, 2u);
  uint32_t n = 0u;
  if (k->fs.write(a, "A", 1u, &n) != FSX_V3_OK || n != 1u) return fail(k, 3u);
  if (k->fs.write(b, "B", 1u, &n) != FSX_V3_OK || n != 1u) return fail(k, 4u);
  uint32_t third = (uint32_t)k->fs.open("I:\\FTX-1\\APP\\THREE.TXT", "wb");
  if (third || k->sys.fs_last_error() != FSX_V3_E_TOO_MANY_OPEN) return fail(k, 5u);
  uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
  if (!fb) return fail(k, 6u);
  k->gfx.draw_text_aa(fb, 20, 20, "\xe7\x95\x8c", 0xFFFFu, 0u);
  if (k->fs.tell(a) != 1) return fail(k, 7u);
  fsx_v3_file_stat_t st;
  if (k->fs.tell(b) != 1) return fail(k, 8u);
  if (k->fs.stat("I:\\FTX-1\\APP\\ONE.TXT", &st) != FSX_V3_OK ||
      st.size != 1u || st.is_dir != 0u) return fail(k, 9u);
  if (k->fs.stat("I:\\FTX-1\\APP\\V31TMP", &st) != FSX_V3_OK ||
      st.is_dir == 0u) return fail(k, 10u);
  if (k->fs.close(a) != FSX_V3_OK || k->fs.close(b) != FSX_V3_OK) return fail(k, 11u);
  if (k->fs.rename("I:\\FTX-1\\APP\\ONE.TXT", "I:\\FTX-1\\APP\\RENAMED.TXT") != FSX_V3_OK)
    return fail(k, 12u);
  if (k->fs.stat("I:\\FTX-1\\APP\\RENAMED.TXT", &st) != FSX_V3_OK || st.size != 1u)
    return fail(k, 13u);
  if (k->fs.remove("I:\\FTX-1\\APP\\RENAMED.TXT") != FSX_V3_OK ||
      k->fs.remove("I:\\FTX-1\\APP\\TWO.TXT") != FSX_V3_OK) return fail(k, 14u);
  if (k->fs.remove("I:\\FTX-1\\APP\\UI\\BUILD.ID") != FSX_V3_E_INVALID ||
      k->fs.remove("I:\\FTX-1\\APP\\SWAP.BIN") != FSX_V3_E_INVALID ||
      k->fs.remove("I:\\FTX-1\\APP\\UI\\FSX.ftx1sys") != FSX_V3_E_INVALID ||
      k->fs.remove("I:\\FTX-1\\APP") != FSX_V3_E_INVALID ||
      k->fs.rename("I:\\FTX-1\\APP\\UI\\BUILD.ID", "I:\\FTX-1\\APP\\COPY.ID") != FSX_V3_E_INVALID)
    return fail(k, 15u);
  if (finish(k, 0xA5u) != 0) return -16;
  (void)k->gfx.present(0u, 480u);
  while (!k->sys.exit_requested()) {
    uint16_t key = 0u; uint8_t action = 0u;
    if (k->input.pop_key_event(&key, &action) && key == 0x030Au && action == FSX_V3_KEY_PRESS)
      k->sys.request_exit();
    k->time.delay_ticks(1);
  }
  return FSX_V3_OK;
}
''',
            name_zh="配额测试", name_en="Quota Test",
            summary_zh="文件扩展与双句柄测试", summary_en="Filesystem extensions and two handles",
            handles_back=True,
        )
        machine = R9Machine(skip_splash=True)
        state = run_r9_desktop_lifecycle(
            machine, package, "QUOTAV3.FXA", back_after_ticks=6,
        )
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertEqual(machine.vfs.get("V31FS.RESULT"), b"\xA5",
                         "v3.1 filesystem operations or font handle restoration failed")
        self.assertNotIn("ONE.TXT", machine.vfs)
        self.assertNotIn("RENAMED.TXT", machine.vfs)
        self.assertNotIn("TWO.TXT", machine.vfs)
        self.assertEqual(machine.fopen_limit_rejects, 0,
                         "the two app handles and temporary font reads must fit the stock two-handle FAT limit")
        self.assertTrue(any(path.endswith("\\FONT.FXF") for path, _mode in machine.open_modes),
                        "font glyph misses must open the system font on demand")
        self.assertIn("V31TMP", machine.vfs_dirs)
        self.assertEqual(machine.read_u32(machine.syms["fsx_back_pending"]), 0,
                         "handled short BACK must reach the app without starting fallback grace")
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_v31_v31test_files_page_sequence_and_normalization(self) -> None:
        """Exact V31TEST Files page sequence plus mixed-case and slash normalization."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-files-seq",
            "v31_files_seq",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
static int finish(const fsx_v3_ctx *k, uint8_t result) {
  fsx_v3_file_t f = k->fs.open("I:\\FTX-1\\APP\\V31FSEQ.RES", "wb");
  if (!f) return -90;
  uint32_t n = 0u;
  (void)k->fs.write(f, &result, 1u, &n);
  (void)k->fs.close(f);
  return result == 0xA6u ? 0 : -91;
}
static int fail(const fsx_v3_ctx *k, uint8_t step) { (void)finish(k, step); return -(int)step; }
int app_main(const fsx_v3_ctx *k) {
  fsx_v3_file_stat_t st;
  uint32_t wa = 0u, wb = 0u, wc = 0u;
  if (!k || k->struct_size < sizeof(fsx_v3_ctx)) return -1;
  (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
  k->time.delay_ticks(1u);

  if (k->fs.mkdir("I:\\FTX-1\\APP\\V31T") != FSX_V3_OK) return fail(k, 1u);
  fsx_v3_file_t a = k->fs.open("I:\\FTX-1\\APP\\V31T\\A.TXT", "wb");
  fsx_v3_file_t b = k->fs.open("I:\\FTX-1\\APP\\V31T\\B.TXT", "wb");
  if (!a || !b) return fail(k, 2u);
  if (k->fs.write(a, "A", 1u, &wa) != FSX_V3_OK || wa != 1u ||
      k->fs.write(b, "B", 1u, &wb) != FSX_V3_OK || wb != 1u) return fail(k, 3u);
  fsx_v3_file_t third = k->fs.open("I:\\FTX-1\\APP\\V31T\\C.TXT", "wb");
  if (third || k->sys.fs_last_error() != FSX_V3_E_TOO_MANY_OPEN) return fail(k, 4u);
  if (k->fs.tell(a) != 1 || k->fs.tell(b) != 1) return fail(k, 5u);
  st.size = 0u; st.is_dir = 0u; st.attr = 0u;
  if (k->fs.stat("I:\\FTX-1\\APP\\V31T\\A.TXT", &st) != FSX_V3_OK ||
      st.size != 1u || st.is_dir != 0u) return fail(k, 6u);
  st.size = 0u; st.is_dir = 0u; st.attr = 0u;
  if (k->fs.stat("I:\\FTX-1\\APP\\V31T", &st) != FSX_V3_OK || st.is_dir == 0u)
    return fail(k, 7u);
  if (k->fs.close(a) != FSX_V3_OK || k->fs.close(b) != FSX_V3_OK) return fail(k, 8u);
  if (k->fs.rename("I:\\FTX-1\\APP\\V31T\\B.TXT", "I:\\FTX-1\\APP\\V31T\\RENAMED.TXT") != FSX_V3_OK)
    return fail(k, 9u);
  if (k->fs.stat("I:\\FTX-1\\APP\\V31T\\RENAMED.TXT", &st) != FSX_V3_OK || st.size != 1u)
    return fail(k, 10u);
  if (k->fs.remove("I:\\FTX-1\\APP\\V31T\\A.TXT") != FSX_V3_OK ||
      k->fs.remove("I:\\FTX-1\\APP\\V31T\\RENAMED.TXT") != FSX_V3_OK) return fail(k, 11u);
  if (k->fs.remove("I:\\FTX-1\\APP\\UI\\FONT.FXF") != FSX_V3_E_INVALID) return fail(k, 12u);
  if (k->fs.remove("I:\\FTX-1\\APP\\V31T") != FSX_V3_OK) return fail(k, 13u);

  if (k->fs.mkdir("I:/ftx-1/app/v31t_src") != FSX_V3_OK) return fail(k, 14u);
  if (k->fs.mkdir("i:\\FTX-1/App\\v31t_dst") != FSX_V3_OK) return fail(k, 15u);
  fsx_v3_file_t s = k->fs.open("I:/ftx-1/app/v31t_src/SubFile.TXT", "wb");
  if (!s || k->fs.write(s, "XYZ", 3u, &wc) != FSX_V3_OK || wc != 3u) return fail(k, 16u);
  if (k->fs.stat("i:\\FTX-1\\APP\\v31t_src\\subfile.txt", &st) != FSX_V3_OK || st.size != 3u)
    return fail(k, 17u);
  if (k->fs.close(s) != FSX_V3_OK) return fail(k, 18u);
  if (k->fs.rename("i:/ftx-1/APP/v31t_src/SUBFILE.TXT", "I:/ftx-1/app/v31t_dst/Moved.TXT") != FSX_V3_OK)
    return fail(k, 19u);
  if (k->fs.stat("I:\\FTX-1\\APP\\V31T_SRC\\SUBFILE.TXT", &st) == FSX_V3_OK) return fail(k, 20u);
  if (k->fs.stat("I:\\FTX-1\\APP\\V31T_DST\\MOVED.TXT", &st) != FSX_V3_OK || st.size != 3u)
    return fail(k, 21u);
  if (k->fs.remove("I:\\FTX-1\\APP\\V31T_DST") == FSX_V3_OK) return fail(k, 22u);
  if (k->fs.remove("i:/FTX-1/app/v31t_dst/moved.txt") != FSX_V3_OK) return fail(k, 23u);
  if (k->fs.remove("I:/FTX-1/app/v31t_dst") != FSX_V3_OK) return fail(k, 24u);
  if (k->fs.remove("I:\\ftx-1\\app\\v31t_src") != FSX_V3_OK) return fail(k, 25u);
  if (finish(k, 0xA6u) != 0) return -92;

  while (!k->sys.exit_requested()) {
    uint16_t key = 0u; uint8_t action = 0u;
    if (k->input.pop_key_event(&key, &action) && key == 0x030Au && action == FSX_V3_KEY_PRESS)
      k->sys.request_exit();
    k->time.delay_ticks(1);
  }
  return FSX_V3_OK;
}
''',
            name_zh="文件顺序", name_en="Files Seq",
            summary_zh="V31TEST文件页顺序与路径规范化", summary_en="V31TEST Files seq and norm",
            handles_back=True,
        )
        machine = R9Machine(skip_splash=True)
        state = run_r9_desktop_lifecycle(
            machine, package, "V31FSEQ.FXA", back_after_ticks=6,
        )
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertEqual(machine.vfs.get("V31FSEQ.RES"), b"\xA6",
                         "V31TEST Files page sequence or path normalization failed")
        for leftover_dir in ("V31T", "V31T_SRC", "V31T_DST"):
            self.assertNotIn(leftover_dir, machine.vfs_dirs)
        self.assertFalse(any(k.endswith(".TXT") for k in machine.vfs))
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_v31_exit_without_close_recovers_font_and_icons(self) -> None:
        """Exiting after leaked handles, failed rename/remove, and glyph miss recovers font & icons."""
        package = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-exit-recover",
            "v31_exit_rec",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
int app_main(const fsx_v3_ctx *k) {
  if (!k || k->struct_size < sizeof(fsx_v3_ctx)) return -1;
  uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
  if (!fb) return -2;
  k->gfx.fill_rect(fb, 0u, 0u, 800u, 480u, 0x0841u);
  fsx_v3_file_t tag = k->fs.open("I:\\FTX-1\\APP\\PASS1.TAG", "rb");
  if (!tag) {
    (void)k->fs.rename("I:\\FTX-1\\APP\\NO_SUCH.TXT", "I:\\FTX-1\\APP\\ALT.TXT");
    (void)k->fs.remove("I:\\FTX-1\\APP\\NO_SUCH.TXT");
    fsx_v3_file_t t = k->fs.open("I:\\FTX-1\\APP\\PASS1.TAG", "wb");
    uint32_t n = 0u;
    if (!t) return -3;
    (void)k->fs.write(t, "1", 1u, &n);
    (void)k->fs.close(t);
    fsx_v3_file_t a = k->fs.open("I:\\FTX-1\\APP\\LEAK_A.TXT", "wb");
    fsx_v3_file_t b = k->fs.open("I:\\FTX-1\\APP\\LEAK_B.TXT", "wb");
    if (!a || !b) return -4;
    (void)k->fs.write(a, "AA", 2u, &n);
    (void)k->fs.write(b, "BB", 2u, &n);
    (void)k->gfx.present(0u, 480u);
    while (!k->sys.exit_requested()) k->time.delay_ticks(1);
    return FSX_V3_OK;
  }
  (void)k->fs.close(tag);
  fsx_v3_file_t c = k->fs.open("I:\\FTX-1\\APP\\LEAK_C.TXT", "wb");
  uint32_t n = 0u;
  if (!c) return -5;
  (void)k->fs.write(c, "CC", 2u, &n);
  /* Open system FONT.FXF via uncached glyph miss while C remains open on exit. */
  k->gfx.draw_text_aa(fb, 20, 20, "\xe7\x95\x8c", 0xFFFFu, 0u);
  (void)k->gfx.present(0u, 480u);
  return FSX_V3_OK;
}
''',
            name_zh="退出恢复", name_en="Exit Recover",
            summary_zh="未关文件退出与字体图标恢复", summary_en="Leak exit font icon recovery",
        )
        machine = R9Machine(skip_splash=True)
        machine.vfs["0REPRO.FXA"] = package
        machine.vfs["CUBE3D.FXA"] = (FIXTURES / "CUBE3D.FXA").read_bytes()
        state = run_r9_desktop_lifecycle(
            machine, package, "0REPRO.FXA", back_after_ticks=5,
        )
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertEqual(machine.open_files_without_system_font(), {})
        self.assertEqual(machine.vfs.get("LEAK_A.TXT"), b"AA")
        self.assertEqual(machine.vfs.get("LEAK_B.TXT"), b"BB")

        plugins_base = machine.mod_syms["plugins"]
        owner_base = machine.mod_syms["icon_cache_owner"]
        self.assertEqual(machine.mu.mem_read(plugins_base + 128 + 124, 1)[0], 1,
                         "CUBE3D.FXA icon must be valid after launch 1")

        # Evict CUBE3D.FXA's primary slot before Launch 2 so exit recovery must refill it.
        machine.on_delay_cb = None
        machine.max_delays = 100_000
        machine.write_u32(owner_base + 4, 0xFFFFFFFF)
        machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)

        self.assertEqual(machine.open_files_without_system_font(), {})
        self.assertEqual(machine.vfs.get("LEAK_C.TXT"), b"CC")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124))
        self.assertEqual(machine.mu.mem_read(plugins_base + 128 + 124, 1)[0], 1,
                         "CUBE3D.FXA has_icon must stay valid after plugin exit recovery")
        self.assertEqual(machine.read_u32(owner_base + 4), 1,
                         "desktop exit recovery must reload current page icons synchronously")

        # Confirm desktop font service can still demand-load brand-new uncached glyphs.
        fs_ptr = machine.call_thumb(machine.mod_syms["fsx_v3_get_font_service"])
        prewarm_fn = machine.read_u32(fs_ptr + 40)
        self.assertNotEqual(prewarm_fn, 0)
        text_scratch = 0x607E3000
        machine.mu.mem_write(text_scratch, "鹤麓".encode("utf-8") + b"\0")
        ready = machine.call_thumb(prewarm_fn, text_scratch, 0, count=50_000_000)
        self.assertEqual(ready, 2,
                         "desktop font service must recover cleanly after exiting with open FONT.FXF")

    def test_w2e_mkdir_existing_protected_dir_succeeds_without_log(self) -> None:
        """mkdir on an already-existing protected dir (e.g. APP root) succeeds with no deny log."""
        pkg_ok = _build_inline_v3_pkg(
            ROOT / "tmp" / "w2e-mkdir-ok",
            "w2e_mkdir_ok",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
int app_main(const fsx_v3_ctx *k) {
  if (!k || k->struct_size < sizeof(fsx_v3_ctx) || !k->fs.mkdir) return -1;
  uint32_t ok = 1u;
  if (k->fs.mkdir("I:\\FTX-1\\APP") != FSX_V3_OK) ok = 0u;
  if (k->fs.mkdir("i:/ftx-1/app/") != FSX_V3_OK) ok = 0u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\UI") != FSX_V3_OK) ok = 0u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\DATA") != FSX_V3_OK) ok = 0u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\DATA") != FSX_V3_OK) ok = 0u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\DATA\\ft8") != FSX_V3_OK) ok = 0u;
  fsx_v3_file_t f = k->fs.open("I:\\FTX-1\\APP\\DATA\\ft8\\OK.RES", "wb");
  if (!f) return -2;
  uint32_t n = 0u;
  uint8_t val = ok ? 0xB1u : 0xEEu;
  (void)k->fs.write(f, &val, 1u, &n);
  (void)k->fs.close(f);
  while (!k->sys.exit_requested()) k->time.delay_ticks(1);
  return ok ? FSX_V3_OK : FSX_V3_E_INVALID;
}
''',
            name_zh="目录兼容", name_en="Mkdir Existing",
            summary_zh="已存在受保护目录mkdir", summary_en="Existing protected mkdir",
        )
        m_ok = R9Machine(skip_splash=True)
        state_ok = run_r9_desktop_lifecycle(m_ok, pkg_ok, "MKDIROK.FXA", back_after_ticks=4)
        self.assertTrue(state_ok["started"])
        self.assertTrue(state_ok["returned"])
        self.assertEqual(m_ok.vfs.get("DATA/ft8/OK.RES"), b"\xB1",
                         "mkdir on already-existing protected dir must return FSX_V3_OK without deny log")
        self.assertNotIn("FSX.LOG", m_ok.vfs,
                         "mkdir on already-existing protected dir must return FSX_V3_OK without deny log")

        pkg_deny = _build_inline_v3_pkg(
            ROOT / "tmp" / "w2e-mkdir-deny",
            "w2e_mkdir_deny",
            r'''#include <stdint.h>
#include "fsx_v3_api.h"
int app_main(const fsx_v3_ctx *k) {
  if (!k || k->struct_size < sizeof(fsx_v3_ctx) || !k->fs.mkdir) return -1;
  uint32_t mask = 0u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\UI\\NEWDIR") == FSX_V3_E_INVALID) mask |= 1u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\SWAP.BIN") == FSX_V3_E_INVALID) mask |= 2u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\UI\\FONT.FXF") == FSX_V3_E_INVALID) mask |= 4u;
  if (k->fs.mkdir("I:\\FTX-1\\APP\\BAD.SFL") == FSX_V3_E_INVALID) mask |= 8u;
  if (k->fs.open("I:\\FTX-1\\APP\\SWAP.BIN", "wb") == 0u &&
      k->sys.fs_last_error() == FSX_V3_E_INVALID) mask |= 16u;
  if (k->fs.open("I:\\FTX-1\\APP\\UI\\FSX.ftx1sys", "wb") == 0u &&
      k->sys.fs_last_error() == FSX_V3_E_INVALID) mask |= 32u;
  fsx_v3_file_t f = k->fs.open("I:\\FTX-1\\APP\\MKDIR_DENY.RES", "wb");
  if (!f) return -2;
  uint32_t n = 0u;
  (void)k->fs.write(f, &mask, 1u, &n);
  (void)k->fs.close(f);
  while (!k->sys.exit_requested()) k->time.delay_ticks(1);
  return FSX_V3_OK;
}
''',
            name_zh="目录拒绝", name_en="Mkdir Deny",
            summary_zh="受保护文件与新目录拒绝", summary_en="Protected file/new dir deny",
        )
        m_deny = R9Machine(skip_splash=True)
        orig_sys = m_deny.vfs_ui["FSX.ftx1sys"][:64]
        state_deny = run_r9_desktop_lifecycle(m_deny, pkg_deny, "MKDIRDN.FXA", back_after_ticks=4)
        self.assertTrue(state_deny["started"])
        self.assertTrue(state_deny["returned"])
        self.assertEqual(m_deny.vfs.get("MKDIR_DENY.RES"), b"\x3F")
        self.assertEqual(m_deny.vfs["SWAP.BIN"][:4], b"FSWP")
        self.assertEqual(m_deny.vfs_ui["FSX.ftx1sys"][:64], orig_sys)
        log = m_deny.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
        self.assertIn("deny write I:\\FTX-1\\APP\\UI\\NEWDIR", log)
        self.assertIn("deny write I:\\FTX-1\\APP\\SWAP.BIN", log)

    def test_rateprobe_writes_csv_and_shows_write_error(self) -> None:
        """RATEPROBE writes CSV+LOG under DATA\\RATEPROBE with real-time ref and surfaces write errors."""
        from v3_test_support import resolve_zig
        pkg_path = ROOT / "out" / "test-apps" / "RATEPROBE.ftx1app"
        zig = resolve_zig(ROOT)
        if zig is not None:
            env = {**os.environ, "TMPDIR": str(ROOT / "tmp"), "FXP_ZIG": str(zig)}
            subprocess.run([sys.executable, str(ROOT / "apps" / "rateprobe" / "build.py")],
                           check=True, env=env)
        elif not pkg_path.is_file():
            self.skipTest("Missing zig compiler for RATEPROBE; set FXP_ZIG=/path/to/zig")
        self.assertTrue(pkg_path.is_file())
        package = pkg_path.read_bytes()

        def run_rateprobe(configure_cb=None):
            m = R9Machine(skip_splash=True)
            drawn: list[str] = []
            draw_addr = m.mod_syms["sh_draw_utf8"] & ~1
            fsx_base = m.syms["fsx"]

            def on_draw(uc, _addr, _size, _ud):
                if m.read_u32(fsx_base + 0x124):
                    txt_ptr = uc.reg_read(UC_ARM_REG_R3)
                    drawn.append(m._read_cstr(txt_ptr, 128))

            m.mu.hook_add(UC_HOOK_CODE, on_draw, begin=draw_addr, end=draw_addr)
            if configure_cb is not None:
                configure_cb(m)
            state = run_r9_desktop_lifecycle(
                m, package, "RATEPROB.FXA", back_after_ticks=15,
            )
            return m, state, drawn

        # 1. Normal path: CSV & LOG written under DATA\RATEPROBE\, never FSX.LOG
        m_ok, state_ok, drawn_ok = run_rateprobe(lambda m: m.enable_pmccntr_io_model())
        self.assertTrue(state_ok["started"])
        self.assertTrue(state_ok["returned"])
        self.assertNotIn("FSX.LOG", m_ok.vfs, "RATEPROBE must not write platform FSX.LOG")
        self.assertIn("DATA/RATEPROBE/RATEPROBE.CSV", m_ok.vfs)
        self.assertIn("DATA/RATEPROBE/RATEPROBE.LOG", m_ok.vfs)
        csv_text = m_ok.vfs["DATA/RATEPROBE/RATEPROBE.CSV"].decode("utf-8")
        kv = {}
        for line in csv_text.splitlines():
            parts = line.split(",")
            if len(parts) == 2:
                kv[parts[0]] = parts[1]
        self.assertGreater(int(kv["elapsed_ticks"]), 0)
        self.assertEqual(kv["utc_now_us_available"], "1")
        self.assertGreater(int(kv["utc_elapsed_us"]), 0)
        self.assertGreater(int(kv["pmc_elapsed_cycles"]), 0)
        self.assertGreater(int(kv["tick_duration_us_utc"]), 0)
        self.assertGreater(int(kv["tick_duration_us_pmc_ref"]), 0)
        self.assertEqual(kv["rateprobe_log_append_ok"], "1")
        log_text = m_ok.vfs["DATA/RATEPROBE/RATEPROBE.LOG"].decode("utf-8")
        self.assertIn("utc_elapsed_us=", log_text)
        self.assertIn("pmc_cycles=", log_text)
        self.assertTrue(any("RATEPROBE.CSV/.LOG" in s and ("完成" in s or "Done" in s) for s in drawn_ok),
                        f"Expected success banner in drawn strings: {drawn_ok[-5:]}")

        # 2. Open/mkdir failure: must show error code and never claim saved
        def fail_mkdir(m):
            m.mkdir_fail_path = "I:\\FTX-1\\APP\\DATA\\RATEPROBE"

        m_err_open, state_open, drawn_open = run_rateprobe(fail_mkdir)
        self.assertTrue(state_open["started"])
        self.assertNotIn("DATA/RATEPROBE/RATEPROBE.CSV", m_err_open.vfs)
        self.assertNotIn("FSX.LOG", m_err_open.vfs)
        self.assertFalse(any("已保存" in s or "saved" in s for s in drawn_open),
                         f"Open failure must not show saved message: {drawn_open[-5:]}")
        self.assertTrue(any(("保存失败" in s or "Save failed" in s) and "-7" in s for s in drawn_open),
                        f"Open failure must display -7 error code: {drawn_open[-5:]}")

        # 3. Write failure after open succeeds: must show error code and never claim saved
        def fail_write(m):
            m.fail_fwrite_after = 2

        m_err_wr, state_wr, drawn_wr = run_rateprobe(fail_write)
        self.assertTrue(state_wr["started"])
        self.assertNotIn("FSX.LOG", m_err_wr.vfs)
        self.assertFalse(any("已保存" in s or "saved" in s for s in drawn_wr),
                         f"Write failure must not show saved message: {drawn_wr[-5:]}")
        self.assertTrue(any(("保存失败" in s or "Save failed" in s) and "-7" in s for s in drawn_wr),
                        f"Write failure must display -7 error code: {drawn_wr[-5:]}")

    def test_v3_supplement_font_in_memory_and_oversize_rejected(self) -> None:
        supp_path = ROOT / "tmp" / "v3-supp-font" / "supp.ftx1font"
        supp_path.parent.mkdir(parents=True, exist_ok=True)
        make_ftx1font.build_font(supp_path, {0x3400})
        pkg_ok = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-supp-font",
            "supp_ok",
            '#include <stdint.h>\n'
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();\n'
            '  if (!fb) return FSX_V3_E_UNSUPPORTED;\n'
            '  k->gfx.fill_rect(fb, 0u, 0u, 800u, 480u, 0x0841u);\n'
            '  k->gfx.draw_text_aa(fb, 40, 40, "\\xe3\\x90\\x80", 0xFFFFu, 0u);\n'
            '  (void)k->gfx.present(0u, 480u);\n'
            '  fsx_v3_file_t f = k->fs.open("I:\\\\FTX-1\\\\APP\\\\SUPP.TXT", "wb");\n'
            '  if (!f) return -20;\n'
            '  uint32_t wr = 0u;\n'
            '  (void)k->fs.write(f, "OK", 2u, &wr);\n'
            '  (void)k->fs.close(f);\n'
            '  while (!k->sys.exit_requested()) k->time.delay_ticks(1);\n'
            '  return FSX_V3_OK;\n'
            '}\n',
            name_zh="补充字库", name_en="Supp Font",
            summary_zh="内存补充字库测试", summary_en="In-memory supplement font test",
            font_package=supp_path,
        )
        machine = R9Machine(skip_splash=True)
        open_during_app = []

        def check_open(mach, _count, _ptr):
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                open_during_app.append([mach.file_key_by_fd[fd] for fd in mach.open_files])

        state = run_r9_desktop_lifecycle(
            machine, pkg_ok, "SUPPOK.FXA", back_after_ticks=6, on_flip_extra=check_open,
        )
        self.assertTrue(state["started"])
        self.assertTrue(state["returned"])
        self.assertEqual(machine.vfs.get("SUPP.TXT"), b"OK")
        for keys in open_during_app:
            non_font = [k for k in keys if k != "FONT.FXF"]
            self.assertEqual(non_font, [],
                             "App execution leaked unexpected non-font FAT handles.")

        # Oversize supplement (> 12288 B) must refuse to mount and notify without crashing.
        big_font = b"FTX1" + b"\x00" * 12285
        raw = bytearray(pkg_ok)
        code_off = struct.unpack_from("<I", raw, 36)[0]
        code_sz = struct.unpack_from("<I", raw, 40)[0]
        font_off = code_off + code_sz
        big_pkg = bytearray(raw[:font_off] + big_font)
        struct.pack_into("<I", big_pkg, 56, len(big_pkg))
        struct.pack_into("<I", big_pkg, 232, font_off)
        struct.pack_into("<I", big_pkg, 236, len(big_font))
        struct.pack_into("<I", big_pkg, 240, zlib.crc32(big_font) & 0xFFFFFFFF)
        struct.pack_into("<I", big_pkg, 64, 0)
        struct.pack_into("<I", big_pkg, 64, zlib.crc32(big_pkg[:272]) & 0xFFFFFFFF)

        m_big = R9Machine(skip_splash=True)
        m_big.vfs["SUPPBIG.FXA"] = bytes(big_pkg)
        m_big.touch_queue = [(0, 0, 0), (2, 250, 148), (1, 0, 0), (0, 0, 0)]
        m_big.run_from_root_hook(max_ticks=28)
        fsx_base = m_big.syms["fsx"]
        self.assertEqual(m_big.read_u32(m_big.syms["fsx_active"]), 1)
        self.assertEqual(m_big.read_u32(fsx_base + 0x124), 0)
        reject_text = bytes(m_big.mu.mem_read(fsx_base + 0x160, 64)).split(b"\0", 1)[0].decode("utf-8")
        self.assertIn("SUPPBIG.FXA", reject_text)
        self.assertEqual(m_big.open_files_without_system_font(), {})

    def test_v3_app_displays_too_many_open_files_reason(self) -> None:
        package = (FIXTURES / "SYSINFO.FXA").read_bytes()
        machine = R9Machine(skip_splash=True)
        machine.vfs["SYSINFO.FXA"] = package
        machine.vfs["LEAK_SLOT.BIN"] = b"x"
        # Simulate another held file slot when SYSINFO attempts to open SDBENCH.TMP,
        # forcing v3 runtime quota exhaustion (-9 -> "同时打开的文件过多").
        module_elf = ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf"
        if not module_elf.is_file():
            module_elf = ROOT / "tmp" / "build-en" / "fsx_v3_module.elf"
        g_files_addr = Elf32(module_elf).symbols()["g_files"]
        frames: list[bytes] = []
        state = {"ticks": 0, "injected": False}

        def on_flip(mach, _n, ptr):
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                frames.append(bytes(mach.mu.mem_read(ptr, FB_BYTES)))

        def on_delay(mach, tick):
            if tick == 1:
                mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            state["ticks"] += 1
            t = state["ticks"]
            if t == 3:
                mach.touch_queue.extend([(2, 732, 60), (1, 0, 0), (0, 0, 0)])  # tab 7 SD bench
            elif t == 6:
                # Occupy both v3 app file slots (v3_file_slot_t = {fp, generation} = 8 B each)
                # before clicking Start benchmark.
                mach.write_u32(g_files_addr, 0x607EF000)
                mach.write_u32(g_files_addr + 4, 1)
                mach.write_u32(g_files_addr + 8, 0x607EF100)
                mach.write_u32(g_files_addr + 12, 1)
                state["injected"] = True
                mach.touch_queue.extend([(2, 660, 160), (1, 0, 0), (0, 0, 0)])
            elif t == 12:
                b1_pool = bytes(mach.mu.mem_read(0x608FA78C, 0x20000))
                state["err_in_ui"] = ("同时打开的文件过多".encode("utf-8") in b1_pool or
                                      b"Too many open files" in b1_pool)
                # Clear both injected dummy slots before the return barrier.
                mach.write_u32(g_files_addr, 0)
                mach.write_u32(g_files_addr + 4, 0)
                mach.write_u32(g_files_addr + 8, 0)
                mach.write_u32(g_files_addr + 12, 0)
                mach.touch_queue.extend([(2, 610, 24), (1, 0, 0), (0, 0, 0)])

        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=40)
        self.assertTrue(state["injected"])
        self.assertTrue(state.get("err_in_ui"),
                        "SYSINFO must record the localized too-many-open-files message")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124))
        self.assertNotIn("SDBENCH.TMP", machine.vfs)
        # Verify st->bench_msg / st->log_msg received the localized too-many-open-files reason
        # by reading the v3 app BSS state or checking SDBENCH.LOG is absent (log_msg also set).
        self.assertNotIn("SDBENCH.LOG", machine.vfs)
        self.assertGreater(len(frames), 2)

    def _run_demo3_screenshot_scenario(self, *, inject_held_lock: bool = False) -> tuple[R9Machine, dict[str, int | bool]]:
        package = (FIXTURES / "DEMO3.FXA").read_bytes()
        self.assertEqual(package[:4], b"FXV3")
        machine = R9Machine(skip_splash=True)
        machine.cap_dir_exists = True
        machine.vfs["DEMO3.FXA"] = package
        machine.touch_queue.clear()

        module_elf = ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf"
        if not module_elf.is_file():
            module_elf = ROOT / "tmp" / "build-en" / "fsx_v3_module.elf"
        mod_syms = Elf32(module_elf).symbols()
        task_slot = mod_syms["g_tasks"] + 8
        registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
        delay_addr = next(int(row["address"], 0) for row in registry["signatures"]
                          if row["name"] == "dly_tsk")

        def finish_cooperative_worker(uc, _address, _size, _ud):
            if (machine.read_u32(machine.syms["fsx"] + 0x124)
                    and machine.read_u32(machine.syms["fsx_back_pending"])):
                uc.mem_write(task_slot, b"\0\0\0\0")

        machine.mu.hook_add(UC_HOOK_CODE, finish_cooperative_worker,
                            begin=delay_addr, end=delay_addr)

        if inject_held_lock:
            shot_addr = mod_syms["api_gfx_screenshot"] & ~1
            sem_var = mod_syms["g_resource_sem"]

            def hold_resource_lock_on_screenshot(uc, _addr, _size, _ud):
                sem_id = machine.read_u32(sem_var)
                tracker = machine._norti_sem_tracker
                if sem_id in tracker.sems and int(tracker.sems[sem_id]["count"]) > 0:
                    tracker.sems[sem_id]["count"] = int(tracker.sems[sem_id]["count"]) - 1
                    tracker.sems[sem_id]["last_acquire_lr"] = shot_addr

            machine.mu.hook_add(UC_HOOK_CODE, hold_resource_lock_on_screenshot,
                                begin=shot_addr, end=shot_addr)

        state: dict[str, int | bool] = {
            "started": False, "ticks": 0, "present_flips": 0,
            "shot_sent": False, "flips_after_shot": 0,
            "back_sent": False, "returned": False,
        }

        def on_flip(mach, _count, _ptr):
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                state["present_flips"] = int(state["present_flips"]) + 1
                if state["shot_sent"]:
                    state["flips_after_shot"] = int(state["flips_after_shot"]) + 1

        def on_delay(mach, count):
            if count == 1:
                mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                if state["started"]:
                    state["returned"] = True
                return
            state["started"] = True
            state["ticks"] = int(state["ticks"]) + 1
            t = int(state["ticks"])
            if t == 2:
                state["shot_sent"] = True
                # Touch right-side screenshot region (x >= 600, y >= 280 in demo3.c)
                mach.touch_queue.extend([(2, 700, 350), (1, 0, 0), (0, 0, 0)])
            elif t == 8:
                state["back_sent"] = True
                mach.touch_queue.extend([(2, 60, 400), (1, 0, 0), (0, 0, 0)])
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=36)
        state["returned"] = not bool(machine.read_u32(machine.syms["fsx"] + 0x124))
        return machine, state

    def test_demo3_desktop_screenshot_button_writes_bmp_and_returns_on_back(self) -> None:
        machine, state = self._run_demo3_screenshot_scenario(inject_held_lock=False)
        self.assertTrue(state["started"], "DEMO3 did not launch from desktop")
        self.assertTrue(state["shot_sent"], "Screenshot touch was not sent")
        self.assertIn("FSX00001.BMP", machine.vfs_cap, "DEMO3 screenshot did not create BMP")
        bmp = machine.vfs_cap["FSX00001.BMP"]
        self.assertTrue(bmp.startswith(b"BM"))
        self.assertEqual(len(bmp), 54 + 800 * 480 * 3)
        self.assertGreaterEqual(int(state["flips_after_shot"]), 2,
                                "DEMO3 stopped responding/presenting after screenshot")
        self.assertTrue(state["returned"], "DEMO3 did not return to desktop on BACK")
        self.assertEqual(machine.read_u32(machine.syms["fsx_active"]), 1)
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_demo3_screenshot_held_lock_mutation_reports_deadlock(self) -> None:
        with self.assertRaisesRegex(SemaphoreDeadlockError, r"Deadlock: twai_sem.*tmout=-1"):
            self._run_demo3_screenshot_scenario(inject_held_lock=True)

    def _register_desktop_slot0(self, machine: R9Machine, filename: str, pkg: bytes) -> None:
        for k in list(machine.vfs):
            if k.upper().endswith(".FXA"):
                del machine.vfs[k]
        machine.vfs[filename] = pkg
        machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
        self.assertGreaterEqual(machine.read_u32(machine.syms["fsx"] + 0x5C), 1,
                                f"scan_sd_plugins failed for {filename}")

    def test_fsx_reentry_preserves_kernel_sem_across_22_cycles(self) -> None:
        noop_pkg = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-reentry-app",
            "reentry_noop",
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) { (void)k; return 0; }\n',
            name_zh="空载", name_en="Noop",
            summary_zh="重入测试", summary_en="Reentry test",
        )
        machine = R9Machine(skip_splash=True)
        machine._norti_sem_tracker.max_sems = 2
        machine.vfs["REENTRY.FXA"] = noop_pkg
        machine.touch_queue.clear()
        machine.run_from_root_hook(max_ticks=4)
        machine.max_delays = 100_000

        fsx_base = machine.syms["fsx"]
        self._register_desktop_slot0(machine, "REENTRY.FXA", noop_pkg)
        mod_bytes = machine.vfs_ui["FSX.ftx1sys"]
        mod_hdr = fsx_v3_pack.inspect_module(
            ROOT / "out" / "SD" / "FTX-1" / "APP" / "UI" / "FSX.ftx1sys"
        )
        mod_img_end = fsx_v3_pack.MODULE_LOAD_ADDR + int(mod_hdr["image_size"])
        mod_bss_bytes = b"\x00" * int(mod_hdr["bss_size"])

        for cycle in range(1, 23):
            # Simulate FSX re-entry reloading FSX.ftx1sys and zeroing module .bss,
            # while .stub_data_ext (fsx_v3_kernel_sem_id) remains resident across exits.
            machine.write_u32(machine.syms["fsx_v3_module_loaded"], 0)
            machine.mu.mem_write(mod_img_end, mod_bss_bytes)
            ok = machine.call_thumb(machine.syms["load_v3_font_module"], count=2_000_000)
            self.assertEqual(ok, 1, f"cycle {cycle}: load_v3_font_module failed")
            machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
            self.assertEqual(machine.read_u32(fsx_base + 0x5C), 1)

            machine.write_u32(fsx_base + 0x88, 0)  # clear sd_status_code
            machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
            self.assertEqual(
                machine.read_u32(fsx_base + 0x88), 0,
                f"cycle {cycle}: launch failed, status={bytes(machine.mu.mem_read(fsx_base + 0x130, 48)).split(b'\0', 1)[0]}",
            )
            self.assertGreater(machine.read_u32(machine.syms["fsx_v3_kernel_sem_id"]), 0)
            self.assertEqual(
                machine._norti_sem_tracker.created_count, 1,
                f"platform must retain its single resource-lock semaphore across FSX re-entry "
                f"(cycle {cycle}, created={machine._norti_sem_tracker.created_count})",
            )
            self.assertEqual(len(machine._norti_sem_tracker.sems), 1)
            self.assertEqual(machine.open_files_without_system_font(), {})
        self.assertNotIn("FSX.LOG", machine.vfs)

    def _assert_launch_failure_messages_for_build(self, build_dir: Path) -> None:
        err_pkgs: list[tuple[int, str, str, str]] = [
            (-2, "RTOS 资源不足", "RTOS unavailable", "RTOS unavailable"),
            (-3, "任务槽已满", "Task slots full", "Task slots full"),
            (-1, "运行时模块错误", "Runtime module err", "Runtime module err"),
            (-8, "内存不足", "Out of memory", "Out of memory"),
            (-5, "内存不足", "Out of memory", "Out of memory"),
            (-9, "启动失败", "Launch failed", "Launch failed"),
        ]
        built: dict[int, bytes] = {}
        for rc, _, _, _ in err_pkgs:
            slug = f"err_{abs(rc)}"
            built[rc] = _build_inline_v3_pkg(
                ROOT / "tmp" / "v3-fail-apps",
                slug,
                '#include "fsx_v3_api.h"\n'
                f'int app_main(const fsx_v3_ctx *k) {{ (void)k; return {rc}; }}\n',
                name_zh="错", name_en="Err",
                summary_zh="失败测试", summary_en="Fail test",
            )

        manifest = json.loads((build_dir / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
        lang = manifest["language"]
        machine = R9Machine(
            sfl_path=build_dir / "FTX-1_DISPLAY_V0110.SFL",
            elf_path=build_dir / "fsx-r9.elf",
            skip_splash=True,
        )
        sd_app = build_dir / "SD" / "FTX-1" / "APP"
        machine.vfs["SWAP.BIN"] = (sd_app / "SWAP.BIN").read_bytes()
        machine.vfs_ui["FSX.ftx1sys"] = (sd_app / "UI" / "FSX.ftx1sys").read_bytes()
        machine.vfs_ui["FONT.FXF"] = (sd_app / "UI" / "FONT.FXF").read_bytes()
        machine.touch_queue.clear()
        machine.run_from_root_hook(max_ticks=4)
        machine.max_delays = 100_000
        fsx_base = machine.syms["fsx"]

        for rc, zh_msg, en_msg, log_detail in err_pkgs:
            fname = f"E{abs(rc)}.FXA"
            self._register_desktop_slot0(machine, fname, built[rc])
            machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
            status = bytes(machine.mu.mem_read(fsx_base + 0x130, 48)).split(b"\0", 1)[0].decode("utf-8")
            expected = zh_msg if lang == "zh" else en_msg
            self.assertEqual(status, expected)
            self.assertEqual(machine.read_u32(fsx_base + 0x88), 4)
            self.assertEqual(machine.open_files_without_system_font(), {})

        # Module missing path before zoom
        machine.write_u32(machine.syms["fsx_v3_module_loaded"], 0)
        self._register_desktop_slot0(machine, "NOMOD.FXA", built[-1])
        machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
        status = bytes(machine.mu.mem_read(fsx_base + 0x130, 48)).split(b"\0", 1)[0].decode("utf-8")
        self.assertEqual(status, "运行时模块错误" if lang == "zh" else "Runtime module err")
        machine.write_u32(machine.syms["fsx_v3_module_loaded"], 1)

        # Corrupt payload CRC path after scan_sd_plugins populates slot 0
        self._register_desktop_slot0(machine, "BADCRC.FXA", built[-9])
        bad_crc = bytearray(built[-9])
        code_off = struct.unpack_from("<I", bad_crc, 36)[0]
        bad_crc[code_off] ^= 0xFF
        machine.vfs["BADCRC.FXA"] = bytes(bad_crc)
        machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
        crc_status = bytes(machine.mu.mem_read(fsx_base + 0x130, 48)).split(b"\0", 1)[0].decode("utf-8")
        self.assertEqual(crc_status, "CRC 校验失败" if lang == "zh" else "CRC check failed")

        self.assertIn("FSX.LOG", machine.vfs)
        log_lines = machine.vfs["FSX.LOG"].decode("utf-8").splitlines()
        self.assertGreaterEqual(len(log_lines), 8)
        self.assertTrue(any("E2.FXA: RTOS unavailable" in ln for ln in log_lines))
        self.assertTrue(any("E3.FXA: Task slots full" in ln for ln in log_lines))
        self.assertTrue(any("E1.FXA: Runtime module err" in ln for ln in log_lines))
        self.assertTrue(any("NOMOD.FXA: Runtime module err" in ln for ln in log_lines))
        self.assertTrue(any("BADCRC.FXA: v3 CRC mismatch" in ln for ln in log_lines))
        self.assertEqual(machine.open_files_without_system_font(), {})

    def test_launch_failure_shows_explicit_status_and_writes_fsx_log_zh(self) -> None:
        self._assert_launch_failure_messages_for_build(OUT)

    def test_launch_failure_shows_explicit_status_and_writes_fsx_log_en(self) -> None:
        self._assert_launch_failure_messages_for_build(OUT / "en")

    def test_malformed_package_matrix_is_logged_and_desktop_remains_live(self) -> None:
        """contract_P1: reject malformed FXV3 packages while retaining a usable desktop."""
        """Exercise loader-side rejection, status, log, and desktop recovery for hostile FXV3 files."""
        valid = bytearray((FIXTURES / "DEMO.FXA").read_bytes())
        self.assertEqual(valid[:4], b"FXV3")

        def header_crc(blob: bytearray) -> None:
            struct.pack_into("<I", blob, 64, 0)
            struct.pack_into("<I", blob, 64, zlib.crc32(blob[:272]) & 0xFFFFFFFF)

        cases: list[tuple[str, bytes]] = []
        truncated = bytes(valid[:100])
        cases.append(("TRUNC.FXA", truncated))
        bad_magic = bytearray(valid)
        bad_magic[:4] = b"BAD!"
        cases.append(("MAGIC.FXA", bytes(bad_magic)))
        bad_crc = bytearray(valid)
        bad_crc[-1] ^= 0x80
        cases.append(("CRC.FXA", bytes(bad_crc)))
        for name, offset, value, fmt in (
            ("SIZE.FXA", 56, 0xFFFFFFFF, "<I"),
            ("BSS.FXA", 44, fsx_v3_pack.APP_MAX_BYTES + 1, "<I"),
            ("ABI.FXA", 8, fsx_v3_pack.ABI_VERSION + 1, "<I"),
        ):
            bad = bytearray(valid)
            struct.pack_into(fmt, bad, offset, value)
            header_crc(bad)
            cases.append((name, bytes(bad)))
        entry = bytearray(valid)
        code_size = struct.unpack_from("<I", entry, 40)[0]
        struct.pack_into("<I", entry, 32, code_size + 8)
        header_crc(entry)
        cases.append(("ENTRY.FXA", bytes(entry)))

        machine = R9Machine(skip_splash=True)
        machine.touch_queue.clear()
        machine.run_from_root_hook(max_ticks=4)
        machine.max_delays = 100_000
        fsx_base = machine.syms["fsx"]
        for filename, package in cases:
            # The desktop scanner intentionally ignores files shorter than a header.
            # Populate its slot from a valid package, then inject the malformed bytes
            # at the same path so the launch loader owns the rejection and logging.
            self._register_desktop_slot0(machine, filename, bytes(valid))
            machine.vfs[filename] = package
            machine.write_u32(fsx_base + 0x88, 0)
            machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
            status = bytes(machine.mu.mem_read(fsx_base + 0x130, 48)).split(b"\0", 1)[0]
            self.assertTrue(status, f"{filename}: loader rejection must explain the failure")
            self.assertFalse(machine.read_u32(fsx_base + 0x124),
                             f"{filename}: rejected package left the app active")
            self.assertEqual(machine.open_files_without_system_font(), {},
                             f"{filename}: rejected package leaked a file handle")
        self.assertIn("FSX.LOG", machine.vfs)
        log = machine.vfs["FSX.LOG"].decode("utf-8", errors="replace")
        missing_log_records = []
        for filename, _package in cases:
            if filename not in log:
                missing_log_records.append(filename)
        # Batch 1.5 P1: launch-time rejection of unknown magic writes FSX.LOG
        self.assertEqual(missing_log_records, [])
        # A valid no-op app can still launch after the entire rejection matrix.
        good = _build_inline_v3_pkg(
            ROOT / "tmp" / "v3-reject-matrix", "valid_after_rejects",
            '#include "fsx_v3_api.h"\nint app_main(const fsx_v3_ctx *k) { (void)k; return 0; }\n',
            name_zh="恢复测试", name_en="Recovery test",
            summary_zh="拒绝后可启动", summary_en="Launch after rejects",
        )
        self._register_desktop_slot0(machine, "VALID.FXA", good)
        machine.write_u32(fsx_base + 0x88, 0)
        machine.call_thumb(machine.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
        self.assertEqual(machine.read_u32(fsx_base + 0x88), 0,
                         "desktop must remain able to launch a valid app after rejects")
        self.assertFalse(machine.read_u32(fsx_base + 0x124))


if __name__ == "__main__":
    unittest.main(verbosity=2)
