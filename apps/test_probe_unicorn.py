#!/usr/bin/env python3
"""Run selected compiled PROBE ARM helpers in Unicorn and compare FFT to NumPy."""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent
os.environ["TMPDIR"] = str(Path(os.environ.get("FSX_TASK_TMPDIR", WORK / "tmp")).resolve())
sys.path.insert(0, str(WORK / "impl"))

import numpy as np  # type: ignore
from elf32 import Elf32  # type: ignore
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_MODE_LITTLE_ENDIAN, UC_MODE_THUMB, Uc  # type: ignore
from unicorn.arm_const import (  # type: ignore
    UC_ARM_REG_CPSR,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)
from fxa_pack import extract_elf_payload  # type: ignore

ELF_PATH = WORK / "tmp" / "probe-build" / "PROBE-offline.elf"
CODE_MAP_BASE = 0x607E8000
RAM_BASE = 0x20000000
TEST_PAGE = 0x21000000
STACK_BASE = 0x70000000
CALLBACK_BASE = 0x71000000
FB_BASE = 0x72000000
STOP_ADDR = 0x7FFF0000


class ArmProbe:
    def __init__(self) -> None:
        self.elf = Elf32(ELF_PATH)
        self.symbols = self.elf.symbols()
        self.payload, self.load_addr, _entry_offset, self.bss_size, _thumb = extract_elf_payload(ELF_PATH)
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_LITTLE_ENDIAN)
        code_end = self.load_addr + len(self.payload) + self.bss_size
        code_size = ((code_end - CODE_MAP_BASE + 0xFFF) // 0x1000) * 0x1000
        self.uc.mem_map(CODE_MAP_BASE, max(code_size, 0x1000))
        self.uc.mem_write(self.load_addr, self.payload)
        if self.bss_size:
            self.uc.mem_write(self.load_addr + len(self.payload), bytes(self.bss_size))
        self.uc.mem_map(RAM_BASE, 0x200000)
        self.uc.mem_map(TEST_PAGE, 0x1000)
        self.uc.mem_map(STACK_BASE, 0x10000)
        self.uc.mem_map(CALLBACK_BASE, 0x1000)
        self.uc.mem_map(FB_BASE, 0xBC000)
        self.uc.mem_map(STOP_ADDR, 0x1000)
        self.uc.mem_write(STACK_BASE, bytes(0x10000))
        self.uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.callbacks: dict[int, str] = {}
        self.callback_log: list[tuple[str, tuple[int, int, int, int]]] = []
        self.drawn_text: list[str] = []
        self.fat_files: dict[str, bytearray] = {
            "P0007.TXT": bytearray(b"older summary\r\n"),
            "P0042.CSV": bytearray(b"older data\r\n"),
        }
        self.fat_open: tuple[str, bytearray] | None = None
        self.fat_open_mode = ""
        self.fat_dir_entries: list[str] = []
        self.fat_dir_index = 0
        self.fat_max_open = 0
        self.fat_long_name_rejections = 0
        self.fat_open_limit_rejections = 0
        self.fat_append_mode_rejections = 0
        self.fat_open_modes: list[str] = []
        self.pmccntr_cycles = 0
        self.tick_cycles_per_10ms = 58_791
        self.rtc_enabled = False
        self.audiocap_active = 0
        self.audiocap_max = 0
        self.audiocap_samples = 0
        self.audiocap_frames = 0
        self.audiocap_pending_ticks = 0
        self.uc.hook_add(UC_HOOK_CODE, self._hook)
        self.uc.hook_add(UC_HOOK_MEM_INVALID, self._invalid_mem)

    def _invalid_mem(self, _uc: Uc, access: int, address: int, size: int,
                     _value: int, _user: object) -> bool:
        print(f"UNMAPPED | access={access} addr=0x{address:08X} size={size}")
        return False

    def _cstring(self, address: int, maximum: int = 512) -> str:
        if not address:
            return ""
        out = bytearray()
        for i in range(maximum):
            ch = self.uc.mem_read(address + i, 1)[0]
            if ch == 0:
                break
            out.append(ch)
        return out.decode("utf-8", errors="replace")

    def _hook(self, uc: Uc, address: int, _size: int, _user: object) -> None:
        if address == STOP_ADDR:
            uc.emu_stop()
            return
        name = self.callbacks.get(address)
        if name is None:
            return
        regs = [uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
        self.callback_log.append((name, tuple(regs)))
        if name == "get_back_fb":
            uc.reg_write(UC_ARM_REG_R0, FB_BASE)
        if name == "draw_text_aa":
            self.drawn_text.append(self._cstring(regs[3]))
        if name == "pmccntr_read":
            uc.reg_write(UC_ARM_REG_R0, self.pmccntr_cycles)
            self.pmccntr_cycles = (self.pmccntr_cycles + 60 * 5_879_110) & 0xFFFFFFFF
        if name == "pmccntr_read_exact":
            uc.reg_write(UC_ARM_REG_R0, self.pmccntr_cycles)
        if name == "delay_ticks":
            ticks = max(1, regs[0])
            self.pmccntr_cycles = (self.pmccntr_cycles + ticks * self.tick_cycles_per_10ms) & 0xFFFFFFFF
            if self.audiocap_active:
                self.audiocap_pending_ticks += ticks
                # 768 samples per 48 ms DMA frame at 16 kHz; floor integer ticks (~5 ticks = 50ms -> emit 768 samples per 48ms equivalent)
                # Track exact accumulated 10ms ticks: every 48 ms = 4.8 ticks
                while self.audiocap_pending_ticks * 10 >= 48 and self.audiocap_samples < self.audiocap_max:
                    self.audiocap_pending_ticks -= 5 if (self.audiocap_frames % 5) else 4  # avg 4.8 ticks = 48.0 ms
                    self.audiocap_frames += 1
                    self.audiocap_samples = min(self.audiocap_max, self.audiocap_samples + 768)
        if name == "get_rtc_bcd":
            if not self.rtc_enabled:
                uc.reg_write(UC_ARM_REG_R0, 0)
            else:
                sec_total = int(self.pmccntr_cycles // (self.tick_cycles_per_10ms * 100))
                ss = sec_total % 60
                mm = (sec_total // 60) % 60
                hh = (sec_total // 3600) % 24
                to_bcd = lambda v: ((v // 10) << 4) | (v % 10)
                uc.mem_write(regs[0], bytes([0x26, 0x12, 0x03, 0x03, to_bcd(hh), to_bcd(mm), to_bcd(ss)]))
                uc.reg_write(UC_ARM_REG_R0, 1)
        if name == "audiocap_arm":
            self.audiocap_max = regs[1]
            self.audiocap_samples = 0
            self.audiocap_frames = 0
            self.audiocap_pending_ticks = 0
            self.audiocap_active = 1 if regs[1] > 0 else 0
            uc.reg_write(UC_ARM_REG_R0, self.audiocap_active)
        if name == "audiocap_disarm":
            self.audiocap_active = 0
        if name == "audiocap_status":
            sp, fp, op, ap = regs
            stack_sp = uc.reg_read(UC_ARM_REG_SP)
            first_p, last_p = struct.unpack("<2I", bytes(uc.mem_read(stack_sp, 8)))
            hdr = 0x01F40300 if self.audiocap_frames else 0
            if sp: uc.mem_write(sp, struct.pack("<I", self.audiocap_samples))
            if fp: uc.mem_write(fp, struct.pack("<I", self.audiocap_frames))
            if op: uc.mem_write(op, struct.pack("<I", 0))
            if ap: uc.mem_write(ap, struct.pack("<I", self.audiocap_active))
            if first_p: uc.mem_write(first_p, struct.pack("<I", hdr))
            if last_p: uc.mem_write(last_p, struct.pack("<I", hdr))
        if name.startswith("sd_"):
            uc.reg_write(UC_ARM_REG_R0, self._fat_call(name, regs))

    def _fat_call(self, name: str, regs: list[int]) -> int:
        if name == "sd_is_mounted":
            return 1
        if name == "sd_opendir":
            path = self._cstring(regs[0])
            if path != "I:\\FTX-1\\APP\\PROBE":
                return 0
            self.fat_dir_entries = sorted(self.fat_files)
            self.fat_dir_index = 0
            return CALLBACK_BASE + 0x400
        if name == "sd_readdir":
            if self.fat_dir_index >= len(self.fat_dir_entries):
                return 0
            entry_addr = CALLBACK_BASE + 0x500 + self.fat_dir_index * 0x120
            raw = bytearray(0x110)
            filename = self.fat_dir_entries[self.fat_dir_index].encode("ascii") + b"\0"
            raw[0x0A:0x0A + len(filename)] = filename
            self.uc.mem_write(entry_addr, bytes(raw))
            self.fat_dir_index += 1
            return entry_addr
        if name == "sd_closedir":
            return 0
        if name == "sd_fopen":
            path = self._cstring(regs[0])
            mode = self._cstring(regs[1])
            self.fat_open_modes.append(mode)
            basename = path.rsplit("\\", 1)[-1]
            parts = basename.split(".")
            if (len(parts) != 2 or len(parts[0]) > 8 or len(parts[1]) > 3 or
                    not parts[0] or not parts[1] or not basename.isascii()):
                self.fat_long_name_rejections += 1
                return 0
            if "a" in mode:
                self.fat_append_mode_rejections += 1
                return 0
            if self.fat_open is not None:
                self.fat_open_limit_rejections += 1
                return 0
            if mode == "rb" and basename in self.fat_files:
                data = self.fat_files[basename]
            elif mode == "wb":
                data = bytearray()
            else:
                return 0
            self.fat_open = (basename, data)
            self.fat_open_mode = mode
            self.fat_max_open = max(self.fat_max_open, 1)
            return CALLBACK_BASE + 0x800
        if name == "sd_fwrite":
            if self.fat_open is None or regs[3] != CALLBACK_BASE + 0x800:
                return 0
            _basename, data = self.fat_open
            count = regs[1] * regs[2]
            data.extend(bytes(self.uc.mem_read(regs[0], count)))
            return regs[2] if regs[1] else 0
        if name == "sd_fclose":
            if self.fat_open is None or regs[0] != CALLBACK_BASE + 0x800:
                return -1
            basename, data = self.fat_open
            if self.fat_open_mode == "wb":
                self.fat_files[basename] = data
            self.fat_open = None
            self.fat_open_mode = ""
            return 0
        raise AssertionError(f"unexpected FAT callback {name}")

    def call(self, symbol: str, args: tuple[int, ...], instruction_limit: int = 60_000_000) -> int:
        address = self.symbols[symbol]
        self.uc.reg_write(UC_ARM_REG_CPSR, 0x10 | 0x20)
        self.uc.reg_write(UC_ARM_REG_SP, STACK_BASE + 0xF000)
        self.uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
        for reg, arg in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args[:4]):
            self.uc.reg_write(reg, arg & 0xFFFFFFFF)
        self.uc.emu_start(address | 1, STOP_ADDR, timeout=90_000_000, count=instruction_limit)
        return self.uc.reg_read(UC_ARM_REG_R0)

    def bind_callback(self, index: int, name: str) -> int:
        address = CALLBACK_BASE + index * 0x20
        self.uc.mem_write(address, b"\x70\x47")  # Thumb bx lr; skipped by the code hook.
        self.callbacks[address] = name
        return address | 1

    def render_menu(self) -> None:
        api = RAM_BASE
        fields = [0] * 50
        fields[0] = 6
        fields[3] = self.bind_callback(1, "get_back_fb")
        fields[4] = self.bind_callback(2, "flip")
        fields[5] = self.bind_callback(3, "fill_rect")
        fields[17] = self.bind_callback(4, "fill_grad_v")
        fields[18] = self.bind_callback(5, "fill_rrect_aa")
        fields[21] = self.bind_callback(6, "frosted_rrect")
        fields[22] = self.bind_callback(7, "draw_text_aa")
        self.uc.mem_write(api, struct.pack("<50I", *fields))
        self.callback_log.clear()
        self.drawn_text.clear()
        self.call("probe_unicorn_menu_render", (api, 3))
        names = [name for name, _args in self.callback_log]
        assert "get_back_fb" in names, names
        assert "fill_grad_v" in names, names
        assert "frosted_rrect" not in names, names
        assert "draw_text_aa" in names and len(self.drawn_text) >= 10, self.drawn_text
        assert "flip" in names, names
        assert any("Floating point and DSP" in t for t in self.drawn_text), self.drawn_text
        print(f"MENU | callbacks={len(names)} text_calls={len(self.drawn_text)} framebuffer=0x{FB_BASE:08X}")


def test_menu(emu: ArmProbe) -> None:
    cases = [
        ((8, 82), 0), ((791, 118), 0), ((400, 415 - 1), 8),
        ((7, 82), 0xFFFFFFFF), ((792, 90), 0xFFFFFFFF),
        ((400, 81), 0xFFFFFFFF), ((400, 415), 0xFFFFFFFF),
    ]
    for (x, y), expected in cases:
        got = emu.call("probe_unicorn_menu_hit", (x, y))
        assert got == expected, ((x, y), got, expected)
    print(f"MENU_HIT | {len(cases)} boundary cases passed")
    emu.render_menu()


def test_sentinel(emu: ArmProbe) -> None:
    original = bytes((i * 17 + 3) & 0xFF for i in range(0x1000))
    for corrupt_index in range(4):
        emu.uc.mem_write(TEST_PAGE, original)
        result = emu.call("probe_unicorn_sentinel_test", (TEST_PAGE, corrupt_index))
        assert result == 1 << corrupt_index, (corrupt_index, result)
        assert bytes(emu.uc.mem_read(TEST_PAGE, len(original))) == original, f"index {corrupt_index} restore"
    emu.uc.mem_write(TEST_PAGE, original)
    result = emu.call("probe_unicorn_sentinel_test", (TEST_PAGE, 0xFFFFFFFF))
    assert result == 0
    assert bytes(emu.uc.mem_read(TEST_PAGE, len(original))) == original
    print("SENTINEL | all 4 marker positions detected; original page restored")


def test_sentinel_metadata_crc(emu: ArmProbe) -> None:
    api = RAM_BASE + 0x400
    output = RAM_BASE + 0x8000
    emu.uc.mem_write(api, bytes(200))
    emu.uc.mem_write(TEST_PAGE, bytes((i * 13 + 7) & 0xFF for i in range(0x1000)))
    length = emu.call("probe_unicorn_metadata_test", (api, output, 4096))
    data = bytes(emu.uc.mem_read(output, length))
    assert b"sentinel_metadata_corrupt" in data
    assert b"probe_metadata" in data and b",4," in data
    assert b"0x60477064" not in data, "corrupt metadata must not be treated as a sampled address"
    assert bytes(emu.uc.mem_read(TEST_PAGE, 0x1000)) == bytes((i * 13 + 7) & 0xFF for i in range(0x1000))
    print(f"SENTINEL_METADATA | CRC mismatch logged with byte range ({length} CSV bytes)")


def test_csv(emu: ArmProbe) -> None:
    destination = RAM_BASE + 0x1000
    capacity = 512
    emu.uc.mem_write(destination, bytes(capacity))
    length = emu.call("probe_unicorn_csv_test", (destination, capacity))
    data = bytes(emu.uc.mem_read(destination, length))
    assert length == len(data) and data.endswith(b"\r\n")
    assert data.startswith(b"uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n")
    assert b"42,sentinel_changed,knob,FB1_GR1_EXTRA_VRAM" in data
    print(f"CSV | {length} bytes, header and sample row verified")


def test_log_session(emu: ArmProbe) -> None:
    api = RAM_BASE + 0x400
    fields = [0] * 50
    fields[9] = emu.bind_callback(10, "pmccntr_read")
    fields[32] = emu.bind_callback(11, "sd_is_mounted")
    fields[33] = emu.bind_callback(12, "sd_fopen")
    fields[35] = emu.bind_callback(13, "sd_fwrite")
    fields[37] = emu.bind_callback(14, "sd_fclose")
    fields[38] = emu.bind_callback(15, "sd_opendir")
    fields[39] = emu.bind_callback(16, "sd_readdir")
    fields[40] = emu.bind_callback(17, "sd_closedir")
    emu.uc.mem_write(api, struct.pack("<50I", *fields))
    result = emu.call("probe_unicorn_log_session_test", (api,), instruction_limit=180_000_000)
    assert result == 1, f"log save failed: csv={emu.fat_files.get('P0043.CSV')!r}"
    csv_data = bytes(emu.fat_files["P0043.CSV"])
    txt_data = bytes(emu.fat_files["P0043.TXT"])
    assert csv_data.startswith(b"uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n")
    assert b"safe_all,complete,safe_subset" in csv_data and b"summary,complete" in csv_data
    assert b"stage_begin" in csv_data and b"viterbi_proxy" in csv_data
    assert b"all safe probes" in txt_data and b"Run summary:" in txt_data
    assert "RTC 测量失败，使用常数".encode("utf-8") in txt_data
    assert b"PMCCNTR measured Hz=" not in txt_data
    assert b"pmccntr_rate_rtc,fallback,RTC" in csv_data
    assert b"pmccntr_rate,fallback_const,PMCCNTR" in csv_data
    assert emu.fat_max_open == 1 and emu.fat_open_limit_rejections == 0
    assert emu.fat_long_name_rejections == 0 and emu.fat_append_mode_rejections == 0
    assert emu.fat_open is None and emu.fat_open_modes
    assert set(emu.fat_open_modes) == {"wb"}, emu.fat_open_modes
    assert emu.fat_files["P0042.CSV"] == bytearray(b"older data\r\n")
    print(f"FAT_LOG | actual safe-all flow: {len(csv_data)} B CSV + {len(txt_data)} B TXT; max_open=1; 8.3; wb-only; next=P0043")

    truncated = emu.call("probe_unicorn_log_truncation_test", (api,), instruction_limit=120_000_000)
    assert truncated == 1, f"truncation fixture did not save both logs: {truncated}"
    truncated_csv = bytes(emu.fat_files["P0044.CSV"])
    truncated_txt = bytes(emu.fat_files["P0044.TXT"])
    assert truncated_csv.startswith(b"uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n")
    assert len(truncated_csv) <= 192 * 1024 and len(truncated_txt) <= 4 * 1024
    assert b"TRUNCATED: CSV log buffer full; later records omitted." in truncated_txt
    assert b"TRUNCATED: TXT buffer full; later text omitted." in truncated_txt
    assert b"Run summary:" in truncated_txt
    assert emu.fat_append_mode_rejections == 0
    assert set(emu.fat_open_modes) == {"wb"}, emu.fat_open_modes
    assert emu.fat_max_open == 1 and emu.fat_open is None
    print(f"FAT_LOG | capacity/truncation: {len(truncated_csv)} B CSV + {len(truncated_txt)} B TXT; both truncation notes persisted")


def test_fft(emu: ArmProbe) -> None:
    sizes = (256, 512, 1024, 2048, 4096, 8192)
    input_addr = RAM_BASE + 0x10000
    re_addr = RAM_BASE + 0x20000
    im_addr = RAM_BASE + 0x30000
    rng = np.random.default_rng(0x52414E44)
    for n in sizes:
        # Deterministic mixed signal with explicit bins and low-level broadband content.
        x = (np.sin(2 * np.pi * 7 * np.arange(n) / n) +
             0.25 * np.cos(2 * np.pi * 13 * np.arange(n) / n) +
             0.01 * rng.standard_normal(n)).astype(np.float32)
        expected = np.fft.fft(x.astype(np.float64))
        emu.uc.mem_write(input_addr, x.tobytes())
        emu.uc.mem_write(re_addr, bytes(n * 4))
        emu.uc.mem_write(im_addr, bytes(n * 4))
        rc = emu.call("probe_unicorn_fft_test", (n, input_addr, re_addr, im_addr))
        assert rc == 0, (n, rc)
        got_re = np.frombuffer(bytes(emu.uc.mem_read(re_addr, n * 4)), dtype="<f4").copy()
        got_im = np.frombuffer(bytes(emu.uc.mem_read(im_addr, n * 4)), dtype="<f4").copy()
        got = got_re.astype(np.float64) + 1j * got_im.astype(np.float64)
        expected_max = float(np.max(np.abs(expected)))
        error = float(np.max(np.abs(got - expected)))
        relative = error / max(expected_max, 1.0)
        assert relative < 0.0001, (n, error, relative, expected_max)
        print(f"FFT | n={n:4d} max_abs_error={error:.6f} relative_to_peak={relative:.7f}")


def test_q15_fft(emu: ArmProbe) -> None:
    in_addr = RAM_BASE + 0x10000
    re_addr = RAM_BASE + 0x20000
    im_addr = RAM_BASE + 0x30000
    n = 1024
    idx = np.arange(n, dtype=np.float64)
    sig = np.sin(2.0 * np.pi * 7.0 * idx / n) + 0.25 * np.cos(2.0 * np.pi * 13.0 * idx / n)
    q15_in = np.trunc(sig * 8000.0).astype("<i2")
    emu.uc.mem_write(in_addr, q15_in.tobytes())
    emu.uc.mem_write(re_addr, bytes(n * 2))
    emu.uc.mem_write(im_addr, bytes(n * 2))
    rc = emu.call("probe_unicorn_q15_fft_test", (n, in_addr, re_addr, im_addr))
    assert rc == 0, rc
    got_re = np.frombuffer(bytes(emu.uc.mem_read(re_addr, n * 2)), dtype="<i2").astype(np.float64)
    got_im = np.frombuffer(bytes(emu.uc.mem_read(im_addr, n * 2)), dtype="<i2").astype(np.float64)
    got = got_re + 1j * got_im
    expected = np.fft.fft(q15_in.astype(np.float64)) / n
    error = float(np.max(np.abs(got - expected)))
    peak = float(np.max(np.abs(expected)))
    relative = error / max(peak, 1.0)
    assert relative < 0.005, (error, relative, peak, got[7], expected[7], got[13], expected[13])
    assert 3900.0 < abs(float(got_im[7])) < 4200.0, got_im[7]
    assert 900.0 < abs(float(got_re[13])) < 1100.0, got_re[13]
    print(f"Q15_FFT | n={n} max_abs_error={error:.3f} relative_to_peak={relative:.6f} "
          f"|im[7]|={abs(got_im[7]):.1f} |re[13]|={abs(got_re[13]):.1f}")


def test_rtc_and_audio_pmccntr_calibration() -> None:
    for rtc_enabled in (True, False):
        emu = ArmProbe()
        emu.tick_cycles_per_10ms = 62_500  # 6,250,000 Hz simulated CPU rate
        emu.rtc_enabled = rtc_enabled
        api = RAM_BASE + 0x400
        fields = [0] * 50
        fields[9] = emu.bind_callback(10, "pmccntr_read_exact")
        fields[10] = emu.bind_callback(18, "delay_ticks")
        fields[30] = emu.bind_callback(19, "get_rtc_bcd")
        fields[32] = emu.bind_callback(11, "sd_is_mounted")
        fields[33] = emu.bind_callback(12, "sd_fopen")
        fields[35] = emu.bind_callback(13, "sd_fwrite")
        fields[37] = emu.bind_callback(14, "sd_fclose")
        fields[38] = emu.bind_callback(15, "sd_opendir")
        fields[39] = emu.bind_callback(16, "sd_readdir")
        fields[40] = emu.bind_callback(17, "sd_closedir")
        fields[42] = emu.bind_callback(20, "audiocap_arm")
        fields[43] = emu.bind_callback(21, "audiocap_disarm")
        fields[44] = emu.bind_callback(22, "audiocap_status")
        emu.uc.mem_write(api, struct.pack("<50I", *fields))
        rc = emu.call("probe_unicorn_pmccntr_calibration_test", (api,), instruction_limit=180_000_000)
        assert rc == 1, rc
        csv_data = bytes(emu.fat_files["P0043.CSV"]).decode("utf-8")
        txt_data = bytes(emu.fat_files["P0043.TXT"]).decode("utf-8")
        if rtc_enabled:
            assert "PMCCNTR measured Hz=6250000" in txt_data, txt_data
            assert "RTC 测量失败，使用常数" not in txt_data
            assert "pmccntr_rate_rtc,measure,RTC" in csv_data
        else:
            assert "RTC 测量失败，使用常数 5879110 (get_rtc_bcd returned 0)" in txt_data, txt_data
            assert "PMCCNTR measured Hz=" not in txt_data
            assert "pmccntr_rate_rtc,fallback,RTC" in csv_data
        assert "PMCCNTR audio-ref Hz=" in txt_data, txt_data
        assert "pmccntr_rate_audio,measure,AUDIOCAP_16kHz" in csv_data, csv_data
        audio_row = [line for line in csv_data.splitlines() if ",pmccntr_rate_audio,measure," in line][0]
        audio_hz = int(audio_row.split(",")[8])
        assert abs(audio_hz - 6_250_000) <= 150_000, (audio_hz, audio_row)
    print("PMCCNTR_CAL | RTC pass/fail honesty + 16kHz audio reference calibration verified")


def main() -> int:
    assert ELF_PATH.is_file(), f"missing {ELF_PATH}; run apps/build_probe.py first"
    emu = ArmProbe()
    test_menu(emu)
    test_sentinel(emu)
    test_sentinel_metadata_crc(emu)
    test_csv(emu)
    test_log_session(emu)
    test_fft(emu)
    test_q15_fft(emu)
    test_rtc_and_audio_pmccntr_calibration()
    test_q15_fft(emu)
    print("RESULT | all offline Unicorn checks passed; CP15 and NORTi are outside this harness")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
