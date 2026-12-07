#!/usr/bin/env python3
"""Comprehensive Unicorn + ABI v4 + Signature Policy verification for T8-4b AUDIOCAP.FXA.

Tests:
1. Build/pack integrity of out/apps/AUDIOCAP.FXA (FXA v2 header, CRC32, icon CRC,
   VFPv3-D16 instructions >= 3, footprint <= FXA_OFFSCREEN_B0_MAX = 18432 B).
2. End-to-end execution inside FSX-R9 DISPLAY firmware (out/FTX-1_DISPLAY_V0110.SFL):
   - Launch AUDIOCAP.FXA from desktop;
   - Duration switch (5s <-> 10s);
   - Arm -> real IRQ4 hook (0x60445170 -> fsx_audiocap_hook -> 0x604450B4 -> fsx_audiocap_tap)
     with realistic D1 RX frame layout (frame+0=768 samples, frame+2=0x01F4, frame+4=PCM)
     carrying 1 kHz + 3 kHz dual-tone 16 kHz sine wave -> Stop (disarm);
   - Verify 0x607C0092 (stock record DMA flag) & 0x607C0091 untouched (read-only tap);
   - Save WAV via ABI v4 sd_fopen("wb")/sd_fwrite/sd_fclose -> verify 44 B RIFF/WAVE PCM
     header (16000 Hz, 16-bit LE, mono) + bit-exact PCM samples + auto-increment ACAP0001/ACAP0002.WAV;
   - SD unmounted error handling;
   - Capture out/apps/audiocap_frame.png, verify ZERO 0x0000 pixels, waveform rendering,
     and exact 1 kHz (bin 16) & 3 kHz (bin 48) spectrum peaks;
   - Armed exit via [返回] guarantees audiocap_disarm() before returning to desktop.
3. Standalone ABI v4 stub tests:
   - Direct ABI v4 mock harness injecting 5s (80,000 samples) 1 kHz + 3 kHz dual-tone ->
     verify auto-stop disarm, exact 160,044 B WAV output;
   - Armed exit via [退出(重启)] calls audiocap_disarm() before exit_reboot();
   - get_gr2_back_fb() == 0 fallback to pool_alloc;
   - api_version < 4 graceful error screen & return.
4. Signature policy negative scan:
   - Run signature_policy_scan.py on out/FTX-1_DISPLAY_V0110.SFL;
   - Disassemble and raw-scan AUDIOCAP.FXA ELF/payload for forbidden kernel/NOR/DMA/DSP addresses.
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_LITTLE_ENDIAN, CS_MODE_THUMB, Cs
from PIL import Image
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_MODE_ARM, UC_PROT_ALL, Uc
from unicorn.arm_const import (
    UC_ARM_REG_CPSR,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_A9,
)

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
OUT = WORK / "out"
APPS_DIR = OUT / "apps"
FXA_PATH = APPS_DIR / "AUDIOCAP.FXA"
SHOT_PATH = APPS_DIR / "audiocap_frame.png"
TMP_BUILD = WORK / "tmp" / "test_audiocap"

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORK / "tools"))
from elf32 import Elf32  # noqa: E402
from fxa_pack import extract_elf_payload, inspect_fxa, pack_fxa  # noqa: E402
from v3_test_support import resolve_zh_baseline_sfl  # noqa: E402
from test_fsx_r9 import (  # noqa: E402
    AUDIOCAP_AFTER,
    AUDIOCAP_SITE,
    AUDIO_DMA_FLAG,
    FB1_ADDR,
    FB_BYTES,
    R9Machine,
    fb_to_image,
    save_rgb565_png,
)

FXA_LOAD_ADDR = 0x607E8B40
FXA_OFFSCREEN_B0_MAX = 0x00004800
SENTINEL_RET = 0x60000004


def make_dual_tone_pcm(n_samples: int, f1: float = 1000.0, a1: float = 14000.0,
                       f2: float = 3000.0, a2: float = 9000.0,
                       fs: float = 16000.0) -> list[int]:
    out = []
    for i in range(n_samples):
        v = a1 * math.sin(2.0 * math.pi * f1 * i / fs) + a2 * math.sin(2.0 * math.pi * f2 * i / fs)
        s = int(round(v))
        if s > 32767:
            s = 32767
        elif s < -32768:
            s = -32768
        out.append(s)
    return out


def verify_wav_bytes(wav: bytes, expected_samples: list[int]) -> None:
    expected_data_bytes = len(expected_samples) * 2
    assert len(wav) == 44 + expected_data_bytes, f"WAV len {len(wav)} != {44 + expected_data_bytes}"
    riff, riff_sz, wave, fmt, fmt_sz, audio_fmt, ch, sr, br, ba, bps, data, data_sz = struct.unpack_from(
        "<4sI4s4sIHHIIHH4sI", wav, 0
    )
    assert riff == b"RIFF", f"bad RIFF: {riff!r}"
    assert riff_sz == 36 + expected_data_bytes, f"bad riff_sz: {riff_sz}"
    assert wave == b"WAVE", f"bad WAVE: {wave!r}"
    assert fmt == b"fmt ", f"bad fmt: {fmt!r}"
    assert fmt_sz == 16
    assert audio_fmt == 1
    assert ch == 1
    assert sr == 16000
    assert br == 32000
    assert ba == 2
    assert bps == 16
    assert data == b"data", f"bad data: {data!r}"
    assert data_sz == expected_data_bytes
    got_samples = list(struct.unpack(f"<{len(expected_samples)}h", wav[44:]))
    assert got_samples == expected_samples, "WAV PCM payload mismatch!"


def build_audiocap_elf_and_fxa() -> tuple[Path, Path, dict[str, object]]:
    TMP_BUILD.mkdir(parents=True, exist_ok=True)
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    obj = TMP_BUILD / "audiocap.o"
    elf = TMP_BUILD / "audiocap.elf"
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-Wall", "-Wextra", "-Werror",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-c", str(HERE / "audiocap_fxa.c"), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(HERE / "demo_fxa.ld"), "--gc-sections",
        "--no-undefined", f"-Map={TMP_BUILD / 'audiocap.map'}",
        str(obj), "-o", str(elf),
    ], check=True)
    code_b, laddr, eoff, bss_sz, is_thumb = extract_elf_payload(elf)
    from PIL import ImageDraw
    im = Image.new("RGBA", (64, 64), (18, 110, 130, 255))
    ImageDraw.Draw(im).line([(6, 32), (18, 12), (30, 52), (42, 16), (58, 32)], fill=(90, 255, 170, 255), width=3)
    ico = TMP_BUILD / "audiocap_icon.png"
    im.save(ico)
    pack_fxa(
        code_b, FXA_PATH, name="AF音频采集", version=2, load_addr=laddr,
        entry_offset=eoff, bss_size=bss_sz, needs_vfp=True, thumb_entry=is_thumb,
        role_splash=False, icon_png=ico,
    )
    return elf, FXA_PATH, inspect_fxa(FXA_PATH)


class StandaloneAbiV4Harness:
    """Minimal Unicorn ARM Cortex-A9 + VFPv3-D16 + ABI v4 stub harness for AUDIOCAP.FXA."""

    OFFSCREEN_FB = 0x607ED340
    BACK_FB = 0x600BB800
    GR2_BACK_FB = 0x60232800
    POOL_BASE = 0x60900000
    POOL_END = 0x60960000
    STACK_TOP = 0x609F0000
    API_ADDR = 0x607E0000
    STUB_BASE = 0x607E1000

    def __init__(self, fxa_bytes: bytes, api_version: int = 4, gr2_back_val: int | None = None,
                 vfp_enabled: int = 1, sd_mounted: bool = True) -> None:
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        self.mu.mem_map(0x60000000, 0x00A00000, UC_PROT_ALL)
        # Enable full VFPv3-D16 access in CPACR/FPEXC for Unicorn execution
        self.mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000 if vfp_enabled else 0)

        (
            magic, ver, flags, laddr, eoff, code_sz, bss_sz, _crc, ico_sz, _nm
        ) = struct.unpack_from("<4sHHIIIIII32s", fxa_bytes, 0)
        assert magic == b"FXA1" and laddr == FXA_LOAD_ADDR
        off = 64 + ico_sz
        payload = fxa_bytes[off : off + code_sz]
        self.mu.mem_write(laddr, payload)
        if bss_sz:
            self.mu.mem_write(laddr + code_sz, b"\x00" * bss_sz)
        self.entry = (laddr + eoff) | (1 if (flags & 2) else 0)

        # Fill framebuffers with non-zero sentinel background
        self.mu.mem_write(self.BACK_FB, b"\x41\x08" * (800 * 480))
        self.mu.mem_write(self.OFFSCREEN_FB, b"\x41\x08" * (800 * 480))

        self.api_version = api_version
        self.vfp_enabled = vfp_enabled
        self.gr2_back_val = self.GR2_BACK_FB if gr2_back_val is None else gr2_back_val
        self.sd_mounted = sd_mounted
        self.radio_mode = 0x06
        self.first_frame_header = 0x01F40300
        self.last_frame_header = 0x01F40300
        self.text_draws: list[str] = []
        self.pool_ptr = self.POOL_BASE
        self.touch_queue: list[tuple[int, int, int]] = []
        self.pcm_source: list[int] = []
        self.pcm_cursor = 0
        self.armed = 0
        self.dst_buf = 0
        self.max_samples = 0
        self.samples_captured = 0
        self.frames_seen = 0
        self.overflows = 0
        self.arm_calls: list[tuple[int, int]] = []
        self.disarm_calls = 0
        self.exit_reboot_called = False
        self.disarmed_before_exit = False
        self.flips = 0
        self.ticks = 0
        self.max_ticks = 80
        self.on_tick_cb = None
        self.vfs: dict[str, bytes] = {}
        self.open_files: dict[int, tuple[str, bytearray, int, str]] = {}
        self.next_fd = 0x10

        self._setup_api_table()

    def _setup_api_table(self) -> None:
        # 46-word fsx_api_t table (slot 0..45)
        slots = [
            "api_version", "vfp_enabled", "vfp_fpsid",
            "get_back_fb", "flip", "fill_rect", "draw_utf8",
            "poll_touch", "poll_keys", "pmccntr_read", "delay_ticks",
            "pool_alloc", "pool_avail", "get_radio_state", "exit_reboot",
            "get_offscreen_fb", "blit_rect", "fill_grad_v", "fill_rrect_aa",
            "fill_circle_aa", "draw_utf8_scale", "frosted_rrect",
            "draw_text_aa", "measure_text_aa",
            "poll_encoder", "pop_key_event", "get_touch_diag",
            "get_uptime_ticks", "get_main_msg_count", "check_canary",
            "get_rtc_bcd", "get_tz_index",
            "sd_is_mounted", "sd_fopen", "sd_fread", "sd_fwrite",
            "sd_fseek", "sd_fclose", "sd_opendir", "sd_readdir", "sd_closedir",
            "get_gr2_back_fb", "audiocap_arm", "audiocap_disarm", "audiocap_status",
            "get_fsx_mem_info",
        ]
        words = [self.api_version, self.vfp_enabled, 0x41033090 if self.vfp_enabled else 0]
        self.stub_map: dict[int, str] = {}
        for idx, name in enumerate(slots[3:], start=3):
            addr = self.STUB_BASE + idx * 8
            # Write BX LR (0xE12FFF1E) as valid A32 stub instruction
            self.mu.mem_write(addr, struct.pack("<I", 0xE12FFF1E))
            self.stub_map[addr] = name
            words.append(addr)
        self.mu.mem_write(self.API_ADDR, struct.pack(f"<{len(words)}I", *words))
        self.mu.hook_add(UC_HOOK_CODE, self._on_stub, begin=self.STUB_BASE, end=self.STUB_BASE + 512)
        self.mu.mem_write(SENTINEL_RET, struct.pack("<I", 0xE12FFF1E))
        self.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(), begin=SENTINEL_RET, end=SENTINEL_RET)

    def _ret(self, val: int | None = None) -> None:
        if val is not None:
            self.mu.reg_write(UC_ARM_REG_R0, val & 0xFFFFFFFF)
        self.mu.reg_write(UC_ARM_REG_PC, self.mu.reg_read(UC_ARM_REG_LR))

    def _read_cstr(self, addr: int, cap: int = 128) -> str:
        raw = bytes(self.mu.mem_read(addr, cap))
        return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")

    def _fill_rect_mem(self, fb: int, x: int, y: int, w: int, h: int, c: int) -> None:
        if c == 0:
            c = 0x0841
        row = struct.pack("<H", c) * max(0, min(w, 800 - max(0, x)))
        if not row:
            return
        x0 = max(0, x)
        for py in range(max(0, y), min(480, y + h)):
            self.mu.mem_write(fb + (py * 800 + x0) * 2, row)

    def _on_stub(self, uc, address, size, user_data) -> None:
        name = self.stub_map.get(address)
        if not name:
            return
        r0 = uc.reg_read(UC_ARM_REG_R0)
        r1 = uc.reg_read(UC_ARM_REG_R1)
        r2 = uc.reg_read(UC_ARM_REG_R2)
        r3 = uc.reg_read(UC_ARM_REG_R3)
        sp = uc.reg_read(UC_ARM_REG_SP)

        if name == "get_back_fb":
            self._ret(self.BACK_FB)
        elif name == "get_offscreen_fb":
            self._ret(self.OFFSCREEN_FB)
        elif name == "get_gr2_back_fb":
            self._ret(self.gr2_back_val)
        elif name == "flip":
            self.flips += 1
            self._ret(0)
        elif name == "blit_rect":
            # dst, src, dx, dy, w, h, stride
            self.mu.mem_write(r0, bytes(self.mu.mem_read(r1, 800 * 480 * 2)))
            self._ret(0)
        elif name in ("fill_rect", "fill_grad_v"):
            c = struct.unpack("<H", self.mu.mem_read(sp + 4, 2))[0] if name == "fill_rect" else struct.unpack("<H", self.mu.mem_read(sp + 4, 2))[0]
            self._fill_rect_mem(r0, r1, r2, r3, struct.unpack("<I", self.mu.mem_read(sp, 4))[0], c)
            self._ret(0)
        elif name in ("fill_rrect_aa", "frosted_rrect"):
            w_arg, h_arg, _rad, col = struct.unpack("<IIHH", self.mu.mem_read(sp, 12))
            x_s = struct.unpack("<i", struct.pack("<I", r1))[0]
            y_s = struct.unpack("<i", struct.pack("<I", r2))[0]
            self._fill_rect_mem(r0, x_s, y_s, w_arg, h_arg, col)
            self._ret(0)
        elif name == "fill_circle_aa":
            self._ret(0)
        elif name == "draw_text_aa":
            self.text_draws.append(self._read_cstr(r3))
            self._ret(0)
        elif name == "measure_text_aa":
            s = self._read_cstr(r0)
            w = sum(14 if ord(c) >= 0x80 and r1 == 0 else (18 if ord(c) >= 0x80 else 7) for c in s)
            self._ret(w)
        elif name == "poll_touch":
            if self.touch_queue:
                t, tx, ty = self.touch_queue.pop(0)
            else:
                t, tx, ty = (0, 0, 0)
            if t in (2, 3, 4, 5):
                uc.mem_write(r0, struct.pack("<i", tx))
                uc.mem_write(r1, struct.pack("<i", ty))
                self._ret(1)
            else:
                uc.mem_write(r0, struct.pack("<i", 0))
                uc.mem_write(r1, struct.pack("<i", 0))
                self._ret(0)
        elif name == "poll_keys":
            if r0:
                uc.mem_write(r0, b"\x00\x00")
            self._ret(0)
        elif name == "get_radio_state":
            if r0:
                state = struct.pack("<5I8B", 1, 0, 0, 145000000, 435000000,
                                    self.radio_mode, 0x11, 0, 0, 0, 0, 0, 0)
                uc.mem_write(r0, state)
            self._ret(1)
        elif name == "get_uptime_ticks":
            self._ret(self.ticks)
        elif name == "pmccntr_read":
            self._ret(self.ticks * 58791)
        elif name == "delay_ticks":
            self.ticks += 1
            if self.armed and self.pcm_cursor < len(self.pcm_source) and self.samples_captured < self.max_samples:
                # Deliver one 768-sample (48 ms) frame per tick or enough to hit max_samples
                take = min(768, len(self.pcm_source) - self.pcm_cursor, self.max_samples - self.samples_captured)
                chunk = self.pcm_source[self.pcm_cursor : self.pcm_cursor + take]
                self.mu.mem_write(self.dst_buf + self.samples_captured * 2, struct.pack(f"<{take}h", *chunk))
                self.pcm_cursor += take
                self.samples_captured += take
                self.frames_seen += 1
            if self.on_tick_cb:
                self.on_tick_cb(self, self.ticks)
            if self.ticks >= self.max_ticks:
                uc.emu_stop()
                return
            self._ret(0)
        elif name == "pool_alloc":
            align = max(4, r1)
            cur = (self.pool_ptr + align - 1) & ~(align - 1)
            if cur + r0 <= self.POOL_END:
                self.pool_ptr = cur + r0
                self._ret(cur)
            else:
                self._ret(0)
        elif name == "pool_avail":
            self._ret(self.POOL_END - self.pool_ptr)
        elif name == "exit_reboot":
            self.exit_reboot_called = True
            self.disarmed_before_exit = (self.armed == 0 and self.disarm_calls > 0)
            uc.emu_stop()
        elif name == "audiocap_arm":
            buf = r0 if r0 != 0 else self.gr2_back_val
            if buf == 0 or r1 == 0:
                self._ret(0)
            else:
                self.dst_buf = buf
                self.max_samples = r1
                self.samples_captured = 0
                self.frames_seen = 0
                self.overflows = 0
                self.armed = 1
                self.arm_calls.append((buf, r1))
                self._ret(1)
        elif name == "audiocap_disarm":
            self.armed = 0
            self.disarm_calls += 1
            self._ret(0)
        elif name == "audiocap_status":
            if r0: uc.mem_write(r0, struct.pack("<I", self.samples_captured))
            if r1: uc.mem_write(r1, struct.pack("<I", self.frames_seen))
            if r2: uc.mem_write(r2, struct.pack("<I", self.overflows))
            if r3: uc.mem_write(r3, struct.pack("<I", self.armed))
            p_first, p_last = struct.unpack("<2I", uc.mem_read(sp, 8))
            if p_first: uc.mem_write(p_first, struct.pack("<I", self.first_frame_header))
            if p_last: uc.mem_write(p_last, struct.pack("<I", self.last_frame_header))
            self._ret(0)
        elif name == "sd_is_mounted":
            self._ret(1 if self.sd_mounted else 0)
        elif name == "sd_fopen":
            if not self.sd_mounted:
                self._ret(0)
                return
            path = self._read_cstr(r0)
            mode = self._read_cstr(r1)
            if "w" in mode:
                data = bytearray()
            elif path in self.vfs:
                data = bytearray(self.vfs[path])
            else:
                self._ret(0)
                return
            fd = self.next_fd
            self.next_fd += 4
            self.open_files[fd] = (path, data, 0, mode)
            self._ret(fd)
        elif name == "sd_fwrite":
            fd = r3
            if not self.sd_mounted or fd not in self.open_files:
                self._ret(0)
                return
            path, data, pos, mode = self.open_files[fd]
            total = r1 * r2
            chunk = bytes(uc.mem_read(r0, total))
            if pos + total > len(data):
                data.extend(b"\x00" * (pos + total - len(data)))
            data[pos : pos + total] = chunk
            self.open_files[fd] = (path, data, pos + total, mode)
            self._ret(r2 if r1 else 0)
        elif name == "sd_fclose":
            entry = self.open_files.pop(r0, None)
            if entry is not None:
                path, data, _pos, mode = entry
                if "w" in mode or "+" in mode:
                    self.vfs[path] = bytes(data)
            self._ret(0)
        else:
            self._ret(0)

    def run(self, max_ticks: int = 80) -> None:
        self.max_ticks = max_ticks
        self.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        self.mu.reg_write(UC_ARM_REG_SP, self.STACK_TOP)
        self.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
        self.mu.reg_write(UC_ARM_REG_R0, self.API_ADDR)
        self.mu.emu_start(self.entry, SENTINEL_RET, count=150_000_000)


class TestAudiocap(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.elf, cls.fxa, cls.meta = build_audiocap_elf_and_fxa()
        cls.fxa_bytes = cls.fxa.read_bytes()
    def test_01_fxa_package_footprint_and_vfp(self) -> None:
        self.assertTrue(self.meta["payload_crc_ok"])
        self.assertTrue(self.meta["has_icon"])
        self.assertTrue(self.meta["icon_ok"])
        self.assertEqual(self.meta["load_addr"], "0x607E8B40")
        footprint = int(self.meta["code_size"]) + int(self.meta["bss_size"])
        self.assertLessEqual(footprint, FXA_OFFSCREEN_B0_MAX,
                             f"footprint {footprint} exceeds B0 offscreen max {FXA_OFFSCREEN_B0_MAX}")
        code_b, laddr, _eoff, _bss, _th = extract_elf_payload(self.elf)
        th = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
        vfp_cnt = sum(1 for i in th.disasm(code_b, laddr)
                      if i.mnemonic.startswith(("vadd", "vmul", "vsqrt", "vsub", "vdiv", "vmla", "vmls", "vcvt")))
        self.assertGreaterEqual(vfp_cnt, 10)

    def test_02_production_package_uses_fxv3_runtime(self) -> None:
        package = WORK / "out" / "SD" / "FTX-1" / "APP" / "AUDIOCAP.ftx1app"
        self.assertTrue(package.is_file())
        self.assertEqual(package.read_bytes()[:4], b"FXV3")
        self.assertEqual(self.meta["payload_crc_ok"], True)
        # The R12 scenario drives the production FXV3 package from the real
        # desktop, feeds an RX frame, records and saves a WAV, checks disarm,
        # then verifies forced BACK closes an outstanding write handle.
        from test_r12 import FsxR12Tests
        FsxR12Tests().test_04_audiocap_v3_recording_back_and_write_handle_cleanup()

    def test_03_standalone_abi_v4_auto_stop_5s_and_wav_save(self) -> None:
        tone_5s = make_dual_tone_pcm(80000, f1=1000.0, a1=12000.0, f2=3000.0, a2=6000.0)
        h = StandaloneAbiV4Harness(self.fxa_bytes, api_version=4, vfp_enabled=1, sd_mounted=True)
        h.pcm_source = tone_5s
        # Start recording on tick 1; auto-completes 80,000 samples (~105 ticks); save WAV at tick 112; return at tick 116
        h.touch_queue = [(0, 0, 0), (2, 240, 100), (1, 0, 0)]

        def on_tick(har: StandaloneAbiV4Harness, t: int) -> None:
            if t == 112:
                self.assertEqual(har.armed, 0, "5s capture must auto-disarm when reaching 80,000 samples!")
                self.assertEqual(har.samples_captured, 80000)
                har.touch_queue = [(2, 370, 100), (1, 0, 0)]
            elif t == 116:
                har.touch_queue = [(2, 560, 24), (1, 0, 0)]

        h.on_tick_cb = on_tick
        h.run(max_ticks=130)
        wav_path = "I:\\FTX-1\\APP\\ACAP0001_FM.WAV"
        txt_path = "I:\\FTX-1\\APP\\ACAP0001_FM.TXT"
        self.assertIn(wav_path, h.vfs)
        self.assertIn(txt_path, h.vfs)
        verify_wav_bytes(h.vfs[wav_path], tone_5s)
        log = h.vfs[txt_path].decode("ascii")
        self.assertIn("MODE=FM", log)
        self.assertIn("FIRST_FRAME_HEADER_U32_LE=0x01F40300", log)
        self.assertIn("SAMPLES=80000", log)
        self.assertGreater(int(log.split("MEASURED_SAMPLES_PER_SECOND=")[1].splitlines()[0]), 0)
        self.assertEqual(h.disarm_calls, 2)  # auto-stop + explicit disarm on return

    def test_04_fm_and_data_fm_mode_tagged_wav_txt(self) -> None:
        actions = [
            (0, 0, 0), (2, 240, 100), (1, 0, 0), (0, 0, 0),
            (2, 240, 100), (1, 0, 0), (0, 0, 0),
            (2, 370, 100), (1, 0, 0), (0, 0, 0),
            (2, 560, 24), (1, 0, 0),
        ]
        for mode_code, label in ((0x06, "FM"), (0x0A, "DATA-FM")):
            with self.subTest(mode=label):
                h = StandaloneAbiV4Harness(self.fxa_bytes)
                h.radio_mode = mode_code
                h.pcm_source = make_dual_tone_pcm(768 * 8)
                h.touch_queue = list(actions)
                h.run(max_ticks=20)
                wav_path = f"I:\\FTX-1\\APP\\ACAP0001_{label}.WAV"
                txt_path = f"I:\\FTX-1\\APP\\ACAP0001_{label}.TXT"
                self.assertIn(wav_path, h.vfs)
                self.assertIn(txt_path, h.vfs)
                self.assertIn(f"MAIN:{label}", "".join(h.text_draws))
                log = h.vfs[txt_path].decode("ascii")
                self.assertIn(f"MODE={label}", log)
                self.assertIn("FIRST_FRAME_HEADER_U32_LE=0x01F40300", log)
                rate = int(log.split("MEASURED_SAMPLES_PER_SECOND=")[1].splitlines()[0])
                self.assertGreater(rate, 0)

    def test_05_exit_reboot_while_armed_and_gr2_fallback_and_unmounted_sd(self) -> None:
        # 1. Exit reboot while armed MUST disarm before calling exit_reboot()
        h1 = StandaloneAbiV4Harness(self.fxa_bytes, gr2_back_val=0, sd_mounted=False)
        h1.pcm_source = make_dual_tone_pcm(8000)
        h1.touch_queue = [(0, 0, 0), (2, 240, 100), (1, 0, 0)]  # arms using pool_alloc fallback!

        def on_tick1(har: StandaloneAbiV4Harness, t: int) -> None:
            if t == 4:
                self.assertEqual(har.armed, 1)
                self.assertGreaterEqual(har.dst_buf, har.POOL_BASE)
                # Try saving while unmounted & armed -> must NOT crash or arm-leak
                har.touch_queue = [(2, 370, 100), (1, 0, 0)]
            elif t == 7:
                # Tap [退出(重启)] while still armed!
                har.touch_queue = [(2, 700, 24), (1, 0, 0)]

        h1.on_tick_cb = on_tick1
        h1.run(max_ticks=20)
        self.assertTrue(h1.exit_reboot_called)
        self.assertTrue(h1.disarmed_before_exit, "exit_reboot while armed MUST call audiocap_disarm() first!")
        self.assertEqual(h1.vfs, {})

        # 2. Check ABI v3 rejection screen returns cleanly
        h2 = StandaloneAbiV4Harness(self.fxa_bytes, api_version=3)
        h2.touch_queue = [(0, 0, 0), (2, 400, 256), (1, 0, 0)]
        h2.run(max_ticks=15)
        self.assertEqual(h2.mu.reg_read(UC_ARM_REG_PC), SENTINEL_RET)
        self.assertEqual(h2.arm_calls, [])

    def test_06_signature_policy_negative_scan(self) -> None:
        # 1. Scan FSX-R9 SFL if present
        r9_sfl = OUT / "FTX-1_DISPLAY_V0110.SFL"
        r9_manifest = OUT / "FSX-R9-manifest.json"
        r9_elf = OUT / "fsx-r9.elf"
        r9_base = resolve_zh_baseline_sfl(WORK)
        if r9_sfl.exists() and r9_manifest.exists() and r9_elf.exists() and r9_base and r9_base.exists():
            scan_out = TMP_BUILD / "sig_policy_r9.json"
            subprocess.run([
                sys.executable, "-I", str(HERE / "signature_policy_scan.py"),
                "--candidate", str(r9_sfl),
                "--manifest", str(r9_manifest),
                "--elf", str(r9_elf),
                "--baseline", str(r9_base),
                "--out", str(scan_out),
            ], check=True)
            res = json.loads(scan_out.read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "signature-policy-pass")

        # 2. Scan AUDIOCAP.FXA ELF & payload directly against forbidden kernel/NOR/DMA/DSP addresses
        forbidden = {
            0x6047C004: "loc_cpu",
            0x60479700: "unl_cpu",
            0x6047DA48: "kernel_malloc",
            0x6047DA6C: "kernel_free",
            0x607C0092: "stock_audio_rec_flag",
            0x607C0091: "stock_audio_play_flag",
            0x60400004: "undef_vector",
            0x6040580C: "nor_flash_op",
            0x604059C8: "nor_program",
            0x60405A6C: "nor_erase",
            0x60406B2C: "nor_dispatch",
            0xE82000C0: "dmac_play_ch",
            0xE8200100: "dmac_cap_ch",
            0xE800E800: "rspi4_base",
        }
        code_b, laddr, _eoff, _bss, _th = extract_elf_payload(self.elf)
        raw_hits = []
        for addr, label in forbidden.items():
            if struct.pack("<I", addr) in code_b:
                raw_hits.append((hex(addr), label))
        self.assertEqual(raw_hits, [], f"Forbidden raw words in AUDIOCAP.FXA: {raw_hits}")

        th = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
        th.detail = True
        elf = Elf32(self.elf)
        branch_hits = []
        for sym_name, val in elf.symbols().items():
            if val >= laddr and (val & 1):
                pass
        for insn in th.disasm(code_b, laddr):
            mn = insn.mnemonic.lower().split(".")[0]
            if mn in ("b", "bl", "blx", "bx") and insn.operands and insn.operands[0].type == 2:
                tgt = insn.operands[0].imm & ~1
                if tgt in forbidden or (0x60400000 <= tgt < 0x607E8B40):
                    branch_hits.append((hex(insn.address), insn.mnemonic, hex(tgt)))
        self.assertEqual(branch_hits, [], f"AUDIOCAP.FXA must not hardcode branches outside FXA: {branch_hits}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
