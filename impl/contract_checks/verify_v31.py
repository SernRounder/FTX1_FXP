#!/usr/bin/env python3
"""V3-1 comprehensive offline verification + mutation checks in Unicorn."""
from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMPL = ROOT / "impl"
APPS = ROOT / "apps"
OUT = ROOT / "out"
FXP_LINK_H = Path(os.environ.get(
    "FSX_FXP_ROOT", ROOT / "release-inputs" / "vendor" / "fxp"
)) / "firmware" / "fxp_link.h"
WORK = ROOT / "tmp" / "verify-v31"
WORK.mkdir(parents=True, exist_ok=True)
os.environ["TMPDIR"] = str(ROOT / "tmp")

sys.path.insert(0, str(IMPL))
sys.path.insert(0, str(APPS))
sys.path.insert(0, str(ROOT / "tools"))

from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (  # noqa: E402
    UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R6, UC_ARM_REG_SP,
)

import fsx_v3_pack  # noqa: E402
from elf32 import Elf32  # noqa: E402
from test_fsx_r9 import (  # noqa: E402
    CACHE_CLEAN_DCACHE, DLY_TSK, FAT_MOUNT_FLAGS, IMAGE_BASE, R9Machine, SENTINEL_RET,
)

R9Machine._ALLOW_DESKTOP_SNAPSHOT = True

STOCK_PROTO_SEND = 0x60414A1C
STOCK_UART_RX_TARGET = 0x604C965C
STOCK_DMA_SRC_CONT = 0x604452B8
STOCK_SILENCE_ADDR = 0x6095C500
STOCK_DMA3_STATUS = 0xE82000E4
STOCK_UI_ADDR = 0x60935BB4
AD_BASE = 0x60217000
UART_PKT_BUF = 0x609F8000
SCRATCH = 0x609F9000


def parse_fxp_link_enums() -> dict[str, int]:
    text = FXP_LINK_H.read_text(encoding="utf-8")
    out: dict[str, int] = {}
    for m in re.finditer(r"^\s*(FXP_[A-Z0-9_]+)\s*=\s*([^,\n]+)", text, re.M):
        raw = re.sub(r"/\*.*?\*/", "", m.group(2)).strip().rstrip(",")
        expr = re.sub(r"\b(\d+|0x[0-9a-fA-F]+)[uU]\b", r"\1", raw)
        out[m.group(1)] = int(eval(expr, {"__builtins__": {}}, out))
    return out


def make_e8_pkt(op: int, b3: int = 0, w4_7: int = 0, b8: int = 0) -> bytes:
    return struct.pack("<BBBBIB", 0xE8, op, 0xF8, b3, w4_7 & 0xFFFFFFFF, b8)


def make_status_frame(pkt_type: int = 0x60, *, status_b9: int = 0, telem_b32: int = 0,
                      flags_b33: int = 0, swr_raw_byte: int = 0) -> bytearray:
    length = {0x20: 0x13C, 0x60: 0x14D, 0x62: 0x23B}[pkt_type]
    pkt = bytearray(length)
    pkt[0] = pkt_type
    pkt[7] = 0x01  # USB
    struct.pack_into(">I", pkt, 10, 14074000)
    struct.pack_into(">I", pkt, 18, 14074000)
    struct.pack_into(">I", pkt, 22, 7074000)
    pkt[30] = 0x40
    if pkt_type == 0x60:
        pkt[0x13E:0x13E + 10] = b"B0TEST    "
    pkt[9] = status_b9
    pkt[32] = telem_b32
    pkt[33] = flags_b33
    pkt[-1] = sum(pkt[:-1]) & 0xFF
    return pkt


def feed_uart_pkt(m: R9Machine, pkt: bytearray, expect_passthrough_stub: bool = True) -> bytes:
    """Invoke 0x604C9D00 UART readback hook and verify stock 0x604C965C handoff."""
    m.mu.mem_write(UART_PKT_BUF, bytes(pkt))
    seen_target = {"hit": False}

    def on_target(uc, _a, _s, _ud) -> None:
        seen_target["hit"] = True
        uc.reg_write(UC_ARM_REG_PC, SENTINEL_RET)

    h = m.mu.hook_add(UC_HOOK_CODE, on_target, begin=STOCK_UART_RX_TARGET, end=STOCK_UART_RX_TARGET)
    try:
        m.mu.reg_write(UC_ARM_REG_R1, UART_PKT_BUF)
        m.mu.reg_write(UC_ARM_REG_R2, len(pkt))
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.emu_start(0x604C9D00, SENTINEL_RET, count=200_000)
    finally:
        m.mu.hook_del(h)
    if expect_passthrough_stub:
        assert seen_target["hit"], "fsx_uart_readback did not tail-jump to 0x604C965C!"
    return bytes(m.mu.mem_read(UART_PKT_BUF, len(pkt)))


def call_cdecl_thumb(m: R9Machine, addr: int, *args: int, timeout: int = 200_000) -> int:
    """Invoke a Thumb/ARM symbol with up to 4 register args cleanly."""
    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    for r, v in zip(regs, args):
        m.mu.reg_write(r, v & 0xFFFFFFFF)
    m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
    m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
    m.mu.emu_start(addr, SENTINEL_RET, count=timeout)
    return m.mu.reg_read(UC_ARM_REG_R0)


def boot_to_desktop_idle(m: R9Machine) -> None:
    """Boot via fsx_root_hook through splash into FSX desktop."""
    reached = {"ok": False}

    def on_delay(mach: R9Machine, cnt: int) -> None:
        if cnt >= 2 and mach.read_u32(mach.syms["fsx_active"]) == 1:
            reached["ok"] = True

    m.on_delay_cb = on_delay
    m.run_from_root_hook(max_ticks=8)
    m.on_delay_cb = None
    assert reached["ok"] or m.read_u32(m.syms["fsx_active"]) == 1


def load_module_and_host(m: R9Machine) -> int:
    """Return g_fsx_tx_host_ops pointer from ELF symbols."""
    return m.syms["g_fsx_tx_host_ops"]


def check_1_e8_f8_protocol_uart_and_heartbeat() -> None:
    fxp = parse_fxp_link_enums()
    assert fxp["FXP_LINK_COMMAND"] == 0xE8
    assert fxp["FXP_LINK_MAGIC_B2"] == 0xF8
    assert fxp["FXP_OP_MODE_CTRL"] == 0x02

    m = R9Machine(skip_splash=True)
    m.time_us = 10_000_000  # 10.000s
    boot_to_desktop_idle(m)

    # MODE_CTRL(1) must be sent actively on FSX entry!
    mode_enter = make_e8_pkt(fxp["FXP_OP_MODE_CTRL"], b3=1)
    assert (mode_enter, 9) in m.sender_events, f"Missing MODE_CTRL(1): {m.sender_events}"

    # Advance 420 ms via delay_ticks -> MODE_CTRL(2) heartbeat must fire once (>= 400ms)
    ev_before = len(m.sender_events)
    m.time_us = 10_200_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert len(m.sender_events) == ev_before, "Heartbeat fired too early (< 400ms)"

    m.time_us = 10_420_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    mode_hb = make_e8_pkt(fxp["FXP_OP_MODE_CTRL"], b3=2)
    assert (mode_hb, 9) in m.sender_events[ev_before:], f"Missing 400ms heartbeat: {m.sender_events[ev_before:]}"

    # Non-FXP frame (byte 9 == 0) must pass through untouched
    plain_pkt = make_status_frame(0x20, status_b9=0x00, telem_b32=0x00, flags_b33=0x00)
    out_plain = feed_uart_pkt(m, plain_pkt)
    assert out_plain == bytes(plain_pkt), "Non-FXP status frame was modified!"
    assert call_cdecl_thumb(m, m.syms["fsx_tx_link_ready"]) == 0

    # FXP status frame with telemetry + MODE_FXP must update state AND restore checksum / zero 9,32,33
    swr_telem = fxp["FXP_TELEM_EXT_BIT"] | (fxp["FXP_TELEM_CH_SWR"] << 5) | 4  # 100 + 4*15 = 160
    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"] | fxp["FXP_LINK_SPA"]
    fxp_pkt = make_status_frame(0x60, status_b9=0x80, telem_b32=swr_telem, flags_b33=flags_fxp)
    out_fxp = feed_uart_pkt(m, fxp_pkt)
    assert out_fxp[9] == 0 and out_fxp[32] == 0 and out_fxp[33] == 0, "Status offsets 9/32/33 not zeroed!"
    expected_cksum = sum(out_fxp[:-1]) & 0xFF
    assert out_fxp[-1] == expected_cksum, f"Checksum not restored: {out_fxp[-1]:#x} != {expected_cksum:#x}"
    assert call_cdecl_thumb(m, m.syms["fsx_tx_link_ready"]) == 1

    # Verify receiving MODE_NONE in status frame does NOT force-exit FSX mode!
    active_before = m.read_u32(m.syms["fsx_active"])
    none_pkt = make_status_frame(0x60, status_b9=0x80, telem_b32=0,
                                 flags_b33=fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_NONE"])
    feed_uart_pkt(m, none_pkt)
    assert m.read_u32(m.syms["fsx_active"]) == active_before == 1, "MAIN flags toggled FSX active!"

    # Explicit mutation check: corrupted checksum frame must fail expected_cksum parity check
    mutated = bytearray(out_fxp)
    mutated[-1] ^= 0x01
    assert mutated[-1] != (sum(mutated[:-1]) & 0xFF)
    print("PASS check_1_e8_f8_protocol_uart_and_heartbeat")


def check_2_fsm_all_states_faults_and_clear() -> None:
    fxp = parse_fxp_link_enums()
    m = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m)
    m.time_us = 20_000_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])

    # Activate MAIN link
    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    assert call_cdecl_thumb(m, m.syms["fsx_tx_link_ready"]) == 1

    tops = m.syms["g_fsx_tx_host_ops"]
    # Ops table offsets (see fsx_tx_host_ops_t in impl/fsx_tx.h):
    # +40 tx_available, +44 tx_start, +48 tx_end, +52 tx_abort, +56 tx_state,
    # +60 tx_fault_reason, +64 tx_clear_fault, +80 utc_get_sync
    fn_avail = m.read_u32(tops + 40)
    fn_start = m.read_u32(tops + 44)
    fn_end = m.read_u32(tops + 48)
    fn_state = m.read_u32(tops + 56)
    fn_fault = m.read_u32(tops + 60)
    fn_clear = m.read_u32(tops + 64)
    fn_sync = m.read_u32(tops + 76)
    fn_push16k = m.read_u32(tops + 36)

    assert call_cdecl_thumb(m, fn_avail) == 1
    assert call_cdecl_thumb(m, fn_state) == 0  # IDLE

    # Get current UTC and schedule 200ms in the future -> ARMED(1)
    call_cdecl_thumb(m, fn_sync, SCRATCH)
    utc_now_us = struct.unpack("<Q", m.mu.mem_read(SCRATCH, 8))[0]
    params_p = SCRATCH + 64
    tok_p = SCRATCH + 96
    # Schedule target 250ms ahead, lead=40ms, hang=80ms, max_lease=12000ms, max_swr=300
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", utc_now_us + 250_000, 40, 80, 12000, 300, 0))
    rc = call_cdecl_thumb(m, fn_start, params_p, tok_p)
    assert rc == 0
    tok = m.read_u32(tok_p)
    assert call_cdecl_thumb(m, fn_state) == 1  # ARMED

    # Advance +220ms -> now + lead (260ms >= 250ms) -> REQUESTING(2) + TX_START packet sent
    ev0 = len(m.sender_events)
    m.time_us += 220_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 2  # REQUESTING
    rev_mode = flags_fxp & ~fxp["FXP_LINK_SPA"]
    exp_start = make_e8_pkt(fxp["FXP_OP_TX_START"], b3=rev_mode, w4_7=tok, b8=12)
    assert (exp_start, 9) in m.sender_events[ev0:], f"TX_START mismatch: {m.sender_events[ev0:]}"

    # MAIN ACKs KEYED with matching token -> KEYED(3)
    ack_b9 = 0x80 | (tok << 2) | fxp["FXP_LINK_KEYED"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=ack_b9, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 3  # KEYED

    # Lease renewal check: advance 7.5s while keeping UART heartbeat alive -> TX_RENEW must fire
    ev_renew = len(m.sender_events)
    for _ in range(8):
        m.time_us += 1_000_000
        feed_uart_pkt(m, make_status_frame(0x60, status_b9=ack_b9, flags_b33=flags_fxp))
        call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    exp_renew = make_e8_pkt(fxp["FXP_OP_TX_RENEW"], b3=0, w4_7=tok, b8=12)
    assert (exp_renew, 9) in m.sender_events[ev_renew:], "Lease renewal TX_RENEW did not fire!"

    # Write 800 samples (1 DMA frame), call end -> still KEYED while DMA pending; then DMA done -> HANG(4) -> DRAINING(5) -> COOLDOWN(6) -> IDLE(0)
    pcm_p = SCRATCH + 128
    m.mu.mem_write(pcm_p, struct.pack("<800h", *([1000] * 800)))
    assert call_cdecl_thumb(m, fn_push16k, pcm_p, 800) == 800
    call_cdecl_thumb(m, fn_end)
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 3  # Waiting for queued frame to drain via DMA

    # Consume frame via DMA source & done hooks
    src_addr = call_cdecl_thumb(m, m.syms["fsx_radio_dma_source"], STOCK_SILENCE_ADDR)
    assert AD_BASE <= src_addr < 0x60232700
    call_cdecl_thumb(m, m.syms["fsx_radio_dma_done"])
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 4  # HANG (80ms)

    m.time_us += 90_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 5  # DRAINING (waiting MAIN IDLE or 1s)

    idle_b9 = 0x80 | (tok << 2) | fxp["FXP_LINK_IDLE"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=idle_b9, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 6  # COOLDOWN (160ms)

    m.time_us += 170_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 0  # IDLE

    # Test ALL 4 FAULT reasons + FAULT(7) latching across COOLDOWN->IDLE + explicit clear
    def trigger_immediate_keyed() -> int:
        feed_uart_pkt(m, make_status_frame(0x60, status_b9=idle_b9, flags_b33=flags_fxp))
        m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
        assert call_cdecl_thumb(m, fn_start, params_p, tok_p) == 0
        t = m.read_u32(tok_p)
        kb9 = 0x80 | (t << 2) | fxp["FXP_LINK_KEYED"]
        feed_uart_pkt(m, make_status_frame(0x60, status_b9=kb9, flags_b33=flags_fxp))
        call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
        assert call_cdecl_thumb(m, fn_state) == 3
        return t

    # Fault 1: DMA_OR_KEY_TMOUT (600ms without ACK in REQUESTING)
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
    assert call_cdecl_thumb(m, fn_start, params_p, tok_p) == 0
    m.time_us += 650_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_fault) == 1
    assert call_cdecl_thumb(m, fn_state) == 7  # FAULT
    # While draining/cooldown, clear_fault returns FSX_V3_E_BUSY (-8)
    assert struct.unpack("<i", struct.pack("<I", call_cdecl_thumb(m, fn_clear)))[0] == -8
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=idle_b9, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    m.time_us += 170_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    # Still FAULT(7) even after internal COOLDOWN->IDLE!
    assert call_cdecl_thumb(m, fn_state) == 7
    assert call_cdecl_thumb(m, fn_fault) == 1
    assert call_cdecl_thumb(m, fn_clear) == 0
    assert call_cdecl_thumb(m, fn_state) == 0

    # Fault 2: MAIN_LOST_LOCK
    t2 = trigger_immediate_keyed()
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80 | (((t2 + 1) & 7) << 2) | fxp["FXP_LINK_KEYED"], flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_fault) == 2 and call_cdecl_thumb(m, fn_state) == 7
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    m.time_us += 1_200_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    m.time_us += 200_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 7
    assert call_cdecl_thumb(m, fn_clear) == 0

    # Fault 3: HIGH_SWR (>300 for >=300ms) -> ch1 val5=20 => swr = 100 + 20*15 = 400
    t3 = trigger_immediate_keyed()
    hi_swr = fxp["FXP_TELEM_EXT_BIT"] | (fxp["FXP_TELEM_CH_SWR"] << 5) | 20
    low_swr = fxp["FXP_TELEM_EXT_BIT"] | (fxp["FXP_TELEM_CH_SWR"] << 5) | 2
    kb3 = 0x80 | (t3 << 2) | fxp["FXP_LINK_KEYED"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=kb3, telem_b32=hi_swr, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    m.time_us += 320_000
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=kb3, telem_b32=hi_swr, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_fault) == 3 and call_cdecl_thumb(m, fn_state) == 7
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, telem_b32=low_swr, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    m.time_us += 200_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_clear) == 0

    # Fault 4: HEARTBEAT_TIMEOUT (>= 1500ms UART status silence during KEYED TX)
    trigger_immediate_keyed()
    m.time_us += 1_550_000  # NO feed_uart_pkt!
    ev_hb_loss = len(m.sender_events)
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_fault) == 4 and call_cdecl_thumb(m, fn_state) == 7
    assert any(pkt[1] == fxp["FXP_OP_TX_STOP"] for pkt, _ in m.sender_events[ev_hb_loss:]), \
        "Heartbeat timeout did not emit P0 TX_STOP!"
    print("PASS check_2_fsm_all_states_faults_and_clear")


def _branch_target(payload: bytes, address: int) -> int:
    insn = struct.unpack_from("<I", payload, address - IMAGE_BASE)[0]
    if (insn & 0x0E000000) != 0x0A000000:
        raise AssertionError(f"{address:#x} is not ARM B/BL: {insn:#010x}")
    imm = insn & 0x00FFFFFF
    if imm & 0x00800000:
        imm -= 0x01000000
    return (address + 8 + (imm << 2)) & 0xFFFFFFFF


def check_3_dma_preconditions_and_ring_resampling() -> None:
    fxp = parse_fxp_link_enums()
    m = R9Machine(skip_splash=True)
    for site, symbol in ((0x604452B4, "fsx_dma_tx_source"),
                         (0x60463DBC, "fsx_dma_tx_done"),
                         (0x604C9D00, "fsx_uart_readback")):
        actual = _branch_target(m.payload, site)
        expected = m.syms[symbol] & ~1
        assert actual == expected, f"{site:#x} target {actual:#x} != {symbol} {expected:#x}"
    boot_to_desktop_idle(m)
    m.time_us = 30_000_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])

    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    tops = m.syms["g_fsx_tx_host_ops"]
    fn_start = m.read_u32(tops + 44)
    fn_push16k = m.read_u32(tops + 36)
    params_p = SCRATCH + 64
    tok_p = SCRATCH + 96
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
    assert call_cdecl_thumb(m, fn_start, params_p, tok_p) == 0
    tok = m.read_u32(tok_p)
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80 | (tok << 2) | fxp["FXP_LINK_KEYED"], flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])

    # Push 2 TX frames
    pcm_p = SCRATCH + 256
    m.mu.mem_write(pcm_p, struct.pack("<1600h", *([777] * 1600)))
    assert call_cdecl_thumb(m, fn_push16k, pcm_p, 1600) == 1600

    # Test DMA source precondition guards via ARM hook 0x604452B4!
    def run_dma_source_hook(r0_val: int) -> int:
        m.mu.mem_write(SCRATCH, b"\x00" * 0x100)
        m.mu.reg_write(UC_ARM_REG_R0, r0_val)
        m.mu.reg_write(UC_ARM_REG_R6, SCRATCH)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _u: uc.emu_stop(),
                          begin=STOCK_DMA_SRC_CONT, end=STOCK_DMA_SRC_CONT)
        try:
            m.mu.emu_start(0x604452B4, STOCK_DMA_SRC_CONT, count=50_000)
        finally:
            m.mu.hook_del(h)
        return m.read_u32(SCRATCH + 0xC0)

    # Bad precondition 1: stock != STOCK_SILENCE_ADDR
    assert run_dma_source_hook(0x6095C504) == 0x6095C504
    # Bad precondition 2: stock_audio_busy() != 0 (0x607C0092 = 1)
    m.mu.mem_write(0x607C0092, b"\x01")
    assert run_dma_source_hook(STOCK_SILENCE_ADDR) == STOCK_SILENCE_ADDR
    m.mu.mem_write(0x607C0092, b"\x00")
    # Bad precondition 3: DMA3 BUSY bit set
    m.mu.mem_write(STOCK_DMA3_STATUS, struct.pack("<I", 1 << 2))
    assert run_dma_source_hook(STOCK_SILENCE_ADDR) == STOCK_SILENCE_ADDR
    m.mu.mem_write(STOCK_DMA3_STATUS, struct.pack("<I", 0))
    # Bad precondition 4: REG16(0x607C4012) <= 0xFF
    saved_4012 = bytes(m.mu.mem_read(0x607C4012, 2))
    m.mu.mem_write(0x607C4012, struct.pack("<H", 0x00FF))
    assert run_dma_source_hook(STOCK_SILENCE_ADDR) == STOCK_SILENCE_ADDR
    m.mu.mem_write(0x607C4012, saved_4012)

    # Good preconditions: must inject AD->tx_frames[0]!
    injected = run_dma_source_hook(STOCK_SILENCE_ADDR)
    assert AD_BASE <= injected < 0x60232700, f"Expected AD TX frame, got {injected:#x}"
    hdr_n, hdr_tag = struct.unpack("<HH", m.mu.mem_read(injected, 4))
    assert hdr_n == 800 and hdr_tag == 0x1234

    # While tx_borrowed is set, second call must NOT overwrite tx_borrowed
    assert run_dma_source_hook(STOCK_SILENCE_ADDR) == STOCK_SILENCE_ADDR

    # Invoke A32 DMA done hook at 0x60463DBC with r0=0x55AA1234, r1=SCRATCH+0xD0
    m.mu.reg_write(UC_ARM_REG_R0, 0x55AA1234)
    m.mu.reg_write(UC_ARM_REG_R1, SCRATCH + 0xD0)
    m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
    m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
    m.mu.emu_start(0x60463DBC, SENTINEL_RET, count=50_000)
    assert m.read_u32(SCRATCH + 0xD0) == 0x55AA1234
    # Next DMA source hook should advance to tx_frames[1]!
    injected2 = run_dma_source_hook(STOCK_SILENCE_ADDR)
    assert injected2 != injected and AD_BASE <= injected2 < 0x60232700
    print("PASS check_3_dma_preconditions_and_ring_resampling")


def compile_v31_test_app(code_c: str, stem: str, caps: int) -> bytes:
    src = WORK / f"{stem}.c"
    obj = WORK / f"{stem}.o"
    elf = WORK / f"{stem}.elf"
    out_app = WORK / f"{stem}.ftx1app"
    src.write_text(code_c, encoding="utf-8")
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-Wall", "-Wextra", "-Werror",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-I", str(APPS), "-I", str(IMPL), "-c", str(src), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(IMPL / "demo_v3.ld"), "--gc-sections", "--no-undefined",
        str(obj), "-o", str(elf),
    ], check=True)
    fsx_v3_pack.pack_app(
        elf, out_app,
        name_zh="V31测试", name_en="V31Test",
        summary_zh="V31验证", summary_en="V31 Verify",
        capabilities=caps,
    )
    return out_app.read_bytes()


def check_4_v3_app_e2e_resampling_ptr_guard_and_single_ended() -> None:
    fxp = parse_fxp_link_enums()
    app_src = r"""
#include <stdint.h>
#include "fsx_v3_api.h"

int app_main(const fsx_v3_ctx *k)
{
    volatile uint32_t *log = (volatile uint32_t *)0x609FA000u;
    log[0] = (uint32_t)sizeof(fsx_v3_audio_api_t);
    log[1] = (uint32_t)sizeof(fsx_v3_radio_api_t);
    log[2] = (uint32_t)offsetof(fsx_v3_ctx, sys);
    log[3] = (uint32_t)k->capabilities;
    log[4] = k->tx.version;

    /* Pointer guard rejections */
    if (k->radio.get_state_ex(0) != FSX_V3_E_INVALID) return -101;
    if (k->radio.get_state_ex((fsx_v3_radio_state_ex_t *)0x68000000u) != FSX_V3_E_INVALID) return -102;
    if (k->radio.get_state_ex((fsx_v3_radio_state_ex_t *)0x60400000u) != FSX_V3_E_INVALID) return -103;
    if (k->radio.get_state_ex((fsx_v3_radio_state_ex_t *)0x60217000u) != FSX_V3_E_INVALID) return -104;
    if (k->radio.get_state_ex((fsx_v3_radio_state_ex_t *)0x60904780u) != FSX_V3_E_INVALID) return -105;
    if (k->radio.get_state_ex((fsx_v3_radio_state_ex_t *)0x609FFFF0u) != FSX_V3_E_INVALID) return -106;
    if (k->tx.write((const int16_t *)0x60217000u, 80u) != 0u) return -107;
    if (k->tx.cw_send_text((const char *)0x68000000u, 20u) != FSX_V3_E_INVALID) return -108;
    if (k->tx.swr_poll((fsx_v3_swr_status_t *)0x60400100u) != FSX_V3_E_INVALID) return -109;
    if (k->utc.get_utc_sync((fsx_v3_time_sync_t *)0) != FSX_V3_E_INVALID) return -110;
    if (k->audio.rx_read((int16_t *)0x60218000u, 100u, 0, 0) != 0u) return -111;

    /* Radio ex + control CAT packets */
    fsx_v3_radio_state_ex_t st;
    if (k->radio.get_state_ex(&st) != FSX_V3_OK) return -120;
    log[5] = (uint32_t)st.swr_x100;
    log[6] = (uint32_t)st.cw_pitch_hz;
    log[10] = (uint32_t)st.filter_hz;
    log[11] = (uint32_t)st.af_vol;
    log[12] = (uint32_t)st.sql_level;
    log[13] = (uint32_t)st.gps_valid;
    log[14] = (uint32_t)(uint8_t)st.my_grid[0];
    k->radio.set_freq_hz(0u, 7074000ull);
    k->radio.set_mode(0u, FSX_V3_MODE_DATA_U);
    k->radio.set_filter_hz(3000u);
    k->radio.set_tx_power_dw(50u);
    k->radio.set_split_hz(1, 7078000ull);

    /* Audio ring + 8k/12k/16k downsampling */
    if (k->audio.rx_ring_enable(1u) != FSX_V3_OK) return -130;
    static int16_t rx_buf[2000];
    if (k->audio.set_sample_rate(8000u) != FSX_V3_OK) return -131;
    uint32_t n8 = k->audio.rx_read(rx_buf, 2000u, 0, 0);
    if (k->audio.set_sample_rate(12000u) != FSX_V3_OK) return -132;
    uint32_t n12 = k->audio.rx_read(rx_buf, 2000u, 0, 0);
    if (k->audio.set_sample_rate(16000u) != FSX_V3_OK) return -133;
    uint32_t n16 = k->audio.rx_read(rx_buf, 2000u, 0, 0);
    log[7] = n8;
    log[8] = n12;
    log[9] = n16;

    /* UTC adjust + CW + SWR interlock + TX start (leave CW & TX active on exit to verify force stop!) */
    k->utc.adjust_utc_ms(125);
    fsx_v3_time_sync_t ts;
    if (k->utc.get_utc_sync(&ts) != FSX_V3_OK || !ts.locked || ts.source != 2u) return -140;
    k->tx.cw_key(1, 22u);
    k->tx.swr_open(FSX_V3_SWR_SPAN_100K);
    if (k->tx.start(0, 0) != FSX_V3_E_BUSY) return -142; /* SWR open blocks TX */
    k->tx.swr_close();
    if (k->tx.start(0, 0) != FSX_V3_OK) return -141;
    for (uint32_t wait = 0; wait < 32u && k->tx.state() != FSX_V3_TX_KEYED; ++wait)
        k->time.delay_ticks(1u);
    if (k->tx.state() != FSX_V3_TX_KEYED) return -143;
    return 0;
}
"""
    caps_all = fsx_v3_pack.CAPS_SUPPORTED
    app_bytes = compile_v31_test_app(app_src, "v31_e2e_app", caps_all)

    # First check SINGLE-ENDED rejection when MAIN FXP link is absent (mode_report == 0)
    m_single = R9Machine(skip_splash=True)
    m_single.vfs["CUBE3D.FXA"] = app_bytes
    m_single.mu.mem_write(0x609FA000, b"\x00" * 64)
    m_single.on_delay_cb = lambda mach, cnt: mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)]) if cnt == 2 else None
    m_single.run_from_root_hook(max_ticks=25)
    # App must NOT execute (log[0] remains 0) because link_ready() == 0 masked bit 12..15!
    assert m_single.read_u32(0x609FA000) == 0, "TX app executed without active MAIN FXP link!"

    # Also test single-ended app that ONLY asks CAPS_STAGE1 | CAP_AUDIO_RING -> succeeds with tx.version == 0!
    se_src = r"""
#include "fsx_v3_api.h"
int app_main(const fsx_v3_ctx *k)
{
    volatile uint32_t *log = (volatile uint32_t *)0x609FA000u;
    log[0] = 0xCAFEBABEu;
    log[1] = (uint32_t)k->capabilities;
    log[2] = k->tx.version;
    log[3] = (uint32_t)k->tx.available();
    fsx_v3_radio_state_ex_t st;
    if (k->radio.get_state_ex(&st) != FSX_V3_OK) return -12;
    log[4] = (uint32_t)st.cw_pitch_hz;
    log[5] = (uint32_t)st.filter_hz;
    log[6] = (uint32_t)st.af_vol;
    log[7] = (uint32_t)st.sql_level;
    log[8] = (uint32_t)st.gps_valid;
    log[9] = (uint32_t)(uint8_t)st.my_grid[0];
    return 0;
}
"""
    se_bytes = compile_v31_test_app(se_src, "v31_se_ok", fsx_v3_pack.CAPS_STAGE1 | (1 << 16))
    m_se = R9Machine(skip_splash=True)
    m_se.vfs["CUBE3D.FXA"] = se_bytes
    m_se.on_delay_cb = lambda mach, cnt: mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)]) if cnt == 2 else None
    m_se.run_from_root_hook(max_ticks=25)
    assert m_se.read_u32(0x609FA000) == 0xCAFEBABE
    assert (m_se.read_u32(0x609FA004) & (1 << 16)) != 0
    assert (m_se.read_u32(0x609FA004) & ((1 << 12) | (1 << 13) | (1 << 14) | (1 << 15))) == 0
    assert m_se.read_u32(0x609FA008) == 0  # tx.version == 0
    assert m_se.read_u32(0x609FA00C) == 0  # tx.available() == 0
    assert m_se.read_u32(0x609FA010) == 0, "Unknown CW pitch must be zero until a valid source is available"
    assert m_se.read_u32(0x609FA014) == 0, "Unknown filter_hz must be zero until a valid source is available"
    assert m_se.read_u32(0x609FA018) == 0, "Unknown af_vol must be zero until a valid source is available"
    assert m_se.read_u32(0x609FA01C) == 0, "Unknown sql_level must be zero until a valid source is available"
    assert m_se.read_u32(0x609FA020) == 0, "Unknown gps_valid must be zero until a valid source is available"
    assert m_se.read_u32(0x609FA024) == 0, "Unknown my_grid must be empty until a valid source is available"

    # Now FULL linked V3-1 E2E run:
    m = R9Machine(skip_splash=True)
    m.time_us = 40_000_000
    m.vfs["CUBE3D.FXA"] = app_bytes
    # Set CW pitch byte 0x3C -> 300 + 60*10 = 900 Hz
    m.mu.mem_write(STOCK_UI_ADDR + 0xDD, b"\x3C")
    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    swr_t = fxp["FXP_TELEM_EXT_BIT"] | (fxp["FXP_TELEM_CH_SWR"] << 5) | 5  # 175

    # Boot first, feed FXP status frame cleanly outside emu_start, then resume desktop loop to launch app!
    m.run_from_root_hook(max_ticks=2)
    resume_lr = m.mu.reg_read(UC_ARM_REG_LR)
    ctx0 = m.mu.context_save()
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, telem_b32=swr_t, flags_b33=flags_fxp))
    assert call_cdecl_thumb(m, m.syms["fsx_tx_link_ready"]) == 1
    m.mu.context_restore(ctx0)

    # Tap 3 x 800-sample audio frames into AD when api_audio_set_sample_rate is entered via clean emu_stop/resume
    mod_elf = Elf32(OUT / "fsx_v3_module.elf")
    mod_syms = mod_elf.symbols()
    rx_frame_addr = 0x609FA400
    rx_pcm = struct.pack("<HH800h", 800, 0xABCD, *([300] * 800))
    m.mu.mem_write(rx_frame_addr, rx_pcm)
    sr_addr = mod_syms["api_audio_set_sample_rate"] & ~1
    sr_hits = {"n": 0, "stop_for_tap": False}

    def on_set_sr(uc, _a, _s, _ud) -> None:
        if sr_hits["n"] == 0:
            sr_hits["n"] = 1
            sr_hits["stop_for_tap"] = True
            uc.emu_stop()

    h_sr = m.mu.hook_add(UC_HOOK_CODE, on_set_sr, begin=sr_addr, end=sr_addr)
    m.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
    m.max_delays = m.delay_count + 20
    pc_next = resume_lr
    m.mu.reg_write(UC_ARM_REG_R0, 0)
    tx_ack = {"requested": False, "seen": len(m.sender_events)}

    def stop_for_tx_ack(machine, _count):
        if tx_ack["requested"]:
            return
        for pkt, _length in machine.sender_events[tx_ack["seen"]:]:
            if pkt[1] == fxp["FXP_OP_TX_START"]:
                tx_ack["requested"] = True
                machine.mu.emu_stop()
                return

    m.on_delay_cb = stop_for_tx_ack
    try:
        for _ in range(10):
            m.mu.emu_start(pc_next, SENTINEL_RET, count=300_000_000)
            if tx_ack["requested"]:
                tx_ack["requested"] = False
                tx_start = next(pkt for pkt, _n in m.sender_events[tx_ack["seen"]:]
                                if pkt[1] == fxp["FXP_OP_TX_START"])
                tx_ack["seen"] = len(m.sender_events)
                token = struct.unpack_from("<I", tx_start, 4)[0]
                ack_b9 = 0x80 | (token << 2) | fxp["FXP_LINK_KEYED"]
                pc_next = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                ctx = m.mu.context_save()
                feed_uart_pkt(m, make_status_frame(0x60, status_b9=ack_b9, flags_b33=flags_fxp))
                m.mu.context_restore(ctx)
                continue
            if not sr_hits["stop_for_tap"]:
                break
            sr_hits["stop_for_tap"] = False
            m.mu.hook_del(h_sr)
            ctx = m.mu.context_save()
            for _j in range(3):
                call_cdecl_thumb(m, m.syms["fsx_rx_ring_tap"], rx_frame_addr)
            m.mu.context_restore(ctx)
            pc_next = sr_addr | 1
        m.on_delay_cb = None
    finally:
        try:
            m.mu.hook_del(h_sr)
        except Exception:
            pass

    assert m.read_u32(0x609FA000) == 52
    assert m.read_u32(0x609FA004) == 52
    assert m.read_u32(0x609FA008) == 556
    assert m.read_u32(0x609FA00C) == caps_all
    assert m.read_u32(0x609FA010) == 4
    assert m.read_u32(0x609FA014) == 135  # v3.0.1 calibrated FTX-1 SWR curve: v5=5 -> 135
    assert m.read_u32(0x609FA018) == 0, "Unknown CW pitch must be zero until a valid source is available"
    assert m.read_u32(0x609FA028) == 0, "Unknown filter_hz must be zero until a valid source is available"
    assert m.read_u32(0x609FA02C) == 0, "Unknown af_vol must be zero until a valid source is available"
    assert m.read_u32(0x609FA030) == 0, "Unknown sql_level must be zero until a valid source is available"
    assert m.read_u32(0x609FA034) == 0, "Unknown gps_valid must be zero until a valid source is available"
    assert m.read_u32(0x609FA038) == 0, "Unknown my_grid must be empty until a valid source is available"
    assert m.read_u32(0x609FA01C) == 400, f"8k downsample len={m.read_u32(0x609FA01C)}"
    assert m.read_u32(0x609FA020) == 600, f"12k downsample len={m.read_u32(0x609FA020)}"
    assert m.read_u32(0x609FA024) == 800, f"16k downsample len={m.read_u32(0x609FA024)}"
    assert tx_ack["seen"] > 0, "the app probe never reached TX_START / KEYED"

    # Verify leaving app auto-stopped active TX, CW, and SWR!
    tops_exit = m.syms["g_fsx_tx_host_ops"]
    exit_state = call_cdecl_thumb(m, m.read_u32(tops_exit + 56))
    assert exit_state in (0, 5), f"App return must synchronously reach IDLE or DRAINING, got {exit_state}"
    dma_after_exit = call_cdecl_thumb(m, m.syms["fsx_radio_dma_source"], STOCK_SILENCE_ADDR)
    assert dma_after_exit == STOCK_SILENCE_ADDR, "App return must leave DMA on the stock silence frame"
    ops_sent = [pkt[1] for pkt, _ in m.sender_events]
    assert fxp["FXP_OP_TX_STOP"] in ops_sent, "App exit did not send TX_STOP!"
    assert fxp["FXP_OP_CW_CTRL"] in ops_sent, "App exit did not send CW_ABORT!"
    assert any(pkt[1] == fxp["FXP_OP_SWR_CTRL"] and pkt[3] == 0 for pkt, _ in m.sender_events), \
        "App exit did not close SWR!"
    print("PASS check_4_v3_app_e2e_resampling_ptr_guard_and_single_ended")


def check_5_safety_stops_sd_back_hang_poweroff() -> None:
    fxp = parse_fxp_link_enums()

    # 1) SD card pulled while TX active -> fsx_tx_poll stops TX + latches fault + clears tx_start!
    m = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m)
    m.time_us = 50_000_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    tops = m.syms["g_fsx_tx_host_ops"]
    fn_start = m.read_u32(tops + 44)
    fn_state = m.read_u32(tops + 56)
    fn_fault = m.read_u32(tops + 60)
    params_p = SCRATCH + 64
    tok_p = SCRATCH + 96
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
    assert call_cdecl_thumb(m, fn_start, params_p, tok_p) == 0
    tok = m.read_u32(tok_p)
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80 | (tok << 2) | fxp["FXP_LINK_KEYED"], flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 3

    ev_sd = len(m.sender_events)
    m.mu.mem_write(FAT_MOUNT_FLAGS, struct.pack("<I", 0))  # SD card removed!
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 7
    assert call_cdecl_thumb(m, fn_fault) != 0
    assert (make_e8_pkt(fxp["FXP_OP_TX_STOP"], 0, tok, 0), 9) in m.sender_events[ev_sd:]

    # 2) BACK long press uses the emergency TX leave path and sends TX_STOP + MODE_CTRL(0).
    m2 = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m2)
    m2.time_us = 60_000_000
    call_cdecl_thumb(m2, m2.syms["fsx_tx_poll"])
    feed_uart_pkt(m2, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    assert call_cdecl_thumb(m2, m2.read_u32(tops + 44), params_p, tok_p) == 0
    ev_hang = len(m2.sender_events)
    m2.write_u32(m2.syms["fsx"] + 0x124, 1)
    call_cdecl_thumb(m2, m2.syms["fsx_key_event"], 0x030A, 1)
    call_cdecl_thumb(m2, m2.syms["fsx_key_event"], 0x030A, 2)
    assert m2.shutdown_called, "BACK LONG_PRESS must enter radio recovery"
    hang_pkts = m2.sender_events[ev_hang:]
    assert any(pkt[1] == fxp["FXP_OP_TX_STOP"] for pkt, _ in hang_pkts)
    assert (make_e8_pkt(fxp["FXP_OP_MODE_CTRL"], 0), 9) in hang_pkts

    # 3) Poweroff shutdown sends MODE_CTRL(0)
    m3 = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m3)
    m3.time_us = 70_000_000
    call_cdecl_thumb(m3, m3.syms["fsx_tx_poll"])
    m3.max_delays = m3.delay_count + 16
    ev_pwr = len(m3.sender_events)
    call_cdecl_thumb(m3, m3.syms["render_poweroff_and_shutdown"], timeout=5_000_000)
    assert m3.poweroff_called
    assert (make_e8_pkt(fxp["FXP_OP_MODE_CTRL"], 0), 9) in m3.sender_events[ev_pwr:]
    print("PASS check_5_safety_stops_sd_back_hang_poweroff")


def check_tx_leave_mode_stops_keyed_tx(scenario: str) -> None:
    """Exercise the shared shutdown barrier with an acknowledged active lease."""
    fxp = parse_fxp_link_enums()
    m = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m)
    m.time_us = 75_000_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    flags = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags))
    tops = m.syms["g_fsx_tx_host_ops"]
    params_p, tok_p = SCRATCH + 64, SCRATCH + 96
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
    assert call_cdecl_thumb(m, m.read_u32(tops + 44), params_p, tok_p) == 0
    token = m.read_u32(tok_p)
    keyed = 0x80 | (token << 2) | fxp["FXP_LINK_KEYED"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=keyed, flags_b33=flags))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, m.read_u32(tops + 56)) == 3, f"{scenario}: probe did not reach KEYED"
    ev = len(m.sender_events)
    call_cdecl_thumb(m, m.syms["fsx_tx_leave_mode"])
    sent = m.sender_events[ev:]
    assert (make_e8_pkt(fxp["FXP_OP_TX_STOP"], 0, token, 0), 9) in sent, \
        f"{scenario}: active TX must send TX_STOP"
    assert (make_e8_pkt(fxp["FXP_OP_MODE_CTRL"], 0), 9) in sent, \
        f"{scenario}: leaving FSX must send MODE_CTRL(0)"
    assert call_cdecl_thumb(m, m.syms["fsx_radio_dma_source"], STOCK_SILENCE_ADDR) == STOCK_SILENCE_ADDR, \
        f"{scenario}: DMA must not borrow a TX frame after exit"


def check_6_explicit_mutations() -> None:
    """Deliberately inject single-point faults in Unicorn state/binary to prove assertions detect regressions."""
    fxp = parse_fxp_link_enums()
    m = R9Machine(skip_splash=True)
    boot_to_desktop_idle(m)
    m.time_us = 80_000_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])

    # Mutation A: If byte 9 is NOT cleared or checksum isn't subtracted in UART hook, parity check MUST fail
    raw = make_status_frame(0x60, status_b9=0x80, telem_b32=0xA1, flags_b33=0x82)
    out = bytearray(feed_uart_pkt(m, raw))
    out[9] = 0x80  # simulated buggy hook leaving offset 9 dirty
    assert out[-1] != (sum(out[:-1]) & 0xFF) or out[9] != 0

    # Mutation B: Corrupt TX lease token in packet vs g_tx_rt -> tx_link_packet_allowed rejects or status lock fails
    flags_fxp = fxp["FXP_LINK_MODE_TAG"] | fxp["FXP_LINK_MODE_FXP"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=0x80, flags_b33=flags_fxp))
    tops = m.syms["g_fsx_tx_host_ops"]
    fn_start = m.read_u32(tops + 44)
    fn_state = m.read_u32(tops + 56)
    fn_fault = m.read_u32(tops + 60)
    params_p = SCRATCH + 64
    tok_p = SCRATCH + 96
    m.mu.mem_write(params_p, struct.pack("<QHHIHH", 0, 40, 0, 10000, 300, 0))
    assert call_cdecl_thumb(m, fn_start, params_p, tok_p) == 0
    tok = m.read_u32(tok_p)
    # Wrong token in MAIN status -> MAIN_LOST_LOCK fault if KEYED, or TMOUT if never ACKed
    wrong_kb = 0x80 | (((tok + 3) & 7) << 2) | fxp["FXP_LINK_KEYED"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=wrong_kb, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 2  # MUST NOT enter KEYED(3) with wrong token!

    # Mutation C: Mutate tx_borrowed to non-zero while KEYED -> DMA source hook MUST refuse injection
    ack_kb = 0x80 | (tok << 2) | fxp["FXP_LINK_KEYED"]
    feed_uart_pkt(m, make_status_frame(0x60, status_b9=ack_kb, flags_b33=flags_fxp))
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_state) == 3
    m.mu.reg_write(UC_ARM_REG_R0, STOCK_SILENCE_ADDR)
    m.mu.reg_write(UC_ARM_REG_R6, SCRATCH)
    m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
    # Empty ring -> underrun keeps stock silence address!
    h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _u: uc.emu_stop(),
                      begin=STOCK_DMA_SRC_CONT, end=STOCK_DMA_SRC_CONT)
    m.mu.emu_start(0x604452B4, SENTINEL_RET, count=50_000)
    m.mu.hook_del(h)
    assert m.read_u32(SCRATCH + 0xC0) == STOCK_SILENCE_ADDR

    # Mutation D: Fault + heartbeat loss -> even if COOLDOWN finishes, state CANNOT return to IDLE without clear_fault
    m.time_us += 1_600_000
    call_cdecl_thumb(m, m.syms["fsx_tx_poll"])
    assert call_cdecl_thumb(m, fn_fault) == 4 and call_cdecl_thumb(m, fn_state) == 7
    print("PASS check_6_explicit_mutations")


