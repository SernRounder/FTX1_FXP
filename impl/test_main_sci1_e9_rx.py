#!/usr/bin/env python3
"""Byte-by-byte MAIN SCI1 RXI regression for gate-aware E9 reception."""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
import rx_main_sim
from rx_main_sim import RXMainSim, Stub

ROOT = Path(__file__).resolve().parents[1]
SIMULATOR = Path(os.environ.get("FSX_RX_SIMULATOR", str(rx_main_sim.SIMULATOR)))
TMPDIR = Path(os.environ.get("FSX_SCI1_RX_TMPDIR", str(ROOT / "tmp" / "sci1-e9-rx")))
RXI_ENTRY = 0xFFEA2531
RX_FEED_ENTRY = 0xFFF87FE8
RX_DISPATCH_ENTRY = 0xFFED5BC9
RAW_FRAME = 0x00008A17
RAW_LENGTH = 0x0003D24E
RAW_WR = 0x00009A2B
RAW_RD = 0x00009A2C
QUEUE_BASE = 0x0003C8EA
QUEUE_DATA = 0x000198A8
QUEUE_LENGTHS = 0x0003DE5C
BRIDGE_RAM = 0x0085F000
BRIDGE_STATE_OFF = 0x10
FRAME_STRIDE = 0x405
RX_BUFFER_BYTES = 516
SCI1_RDR = 0x0008A025
TIMER_FLAGS = 0x00008529
RX_PTR_SLOT_SIM = 0x0003D270
RX_PTR_LOAD_SITES = (
    (0xFFEA2441, "r14"),
    (0xFFEA2548, "r1"),
    (0xFFEA255B, "r1"),
    (0xFFEA2632, "r14"),
    (0xFFEA263D, "r14"),
    (0xFFEA2650, "r14"),
    (0xFFEA2671, "r14"),
    (0xFFEA27C4, "r14"),
    (0xFFEA27E8, "r14"),
    (0xFFEA2807, "r14"),
    (0xFFEA2825, "r14"),
    (0xFFEA2859, "r14"),
    (0xFFEA2878, "r14"),
    (0xFFEA2896, "r14"),
    (0xFFEA28C9, "r14"),
    (0xFFEA28E8, "r14"),
    (0xFFEA2906, "r14"),
)

# ABI and unmapped timer-RAM shims only. Gate and E9 hooks come from the SFL.
STUBS = (
    Stub(0xFFEA25A2, "rts", "ABI return", "simulate the completed-frame RTE exit"),
    Stub(0xFFEA25D8, "rts", "ABI return", "simulate the idle-completion RTE exit"),
    Stub(0xFFEA25DE, "rts", "ABI return", "simulate the partial-frame RTE exit"),
    Stub(0xFFECE1E6, "mov.l #1, r1\nrts", "R1=1; RTS", "isolate an unrelated stock query"),
    Stub(0xFFF302D9, "rts", "direct RTS", "isolate an unrelated stock service"),
    Stub(0xFFF159F5, "rts", "direct RTS", "isolate an unrelated stock service"),
    Stub(0xFFEA5432, "rts", "direct RTS", "isolate an RTOS/hardware tail call"),
    Stub(0xFFEA517C, "rts", "direct RTS", "bypass unmapped timer counters; preserve expiry-flag polling"),
    Stub(0xFFED505C, "rtsd #4", "RTSD #4", "preserve the stock one-argument ABI"),
    Stub(0xFFED5D20, "rtsd #12", "RTSD #12", "preserve the stock three-argument ABI"),
    Stub(0xFFED5C1D, "rtsd #12", "RTSD #12", "preserve the stock three-argument ABI"),
    *(Stub(address, f"mov.l #{RX_PTR_SLOT_SIM:#010x}, {register}\nnop", "test RAM alias", "redirect stock RX cursor to mapped simulator scratch") for address, register in RX_PTR_LOAD_SITES),
)


def make_bridge_ram(*, gate: int, credit: int) -> bytes:
    ram = bytearray(0x474)
    for index in range(16):
        ram[index] = 0xA5 ^ ((index * 13) & 0xFF)
        ram[0x464 + index] = 0x5A ^ ((index * 17) & 0xFF)
    state = BRIDGE_STATE_OFF
    ram[state + 4] = gate
    ram[state + 5] = credit
    ram[state + 11] = 0xA5
    return bytes(ram)


def make_e8(op: int, action: int, value: int = 0, b8: int = 0) -> bytes:
    frame = bytearray(10)
    frame[0:4] = bytes((0xE8, op, 0xF8, action))
    frame[4:8] = (value & 0xFFFFFFFF).to_bytes(4, "little")
    frame[8] = b8 & 0xFF
    frame[9] = sum(frame[:9]) & 0xFF
    return bytes(frame)


def make_e9(blen: int) -> bytes:
    if not 0 <= blen <= 266:
        raise ValueError(f"invalid E9 payload length: {blen}")
    frame = bytearray(270)
    frame[0] = 0xE9
    frame[1:3] = blen.to_bytes(2, "little")
    for index in range(blen):
        frame[3 + index] = (index * 7 + 3) & 0xFF
    frame[269] = sum(frame[:269]) & 0xFF
    return bytes(frame)


def make_e9_legacy7() -> bytes:
    frame = bytearray((0xE9, 1, 0, 0x31, 0x32, 0x33, 0))
    frame[6] = sum(frame[:6]) & 0xFF
    return bytes(frame)


def make_c4_263() -> bytes:
    frame = bytearray(263)
    frame[0] = 0xC4
    for index in range(1, 262):
        frame[index] = (index * 11 + 5) & 0xFF
    frame[262] = sum(frame[:262]) & 0xFF
    return bytes(frame)


def seed(sim: RXMainSim, *, gate: int) -> None:
    sim.write_memory(RAW_WR, b"\x00")
    sim.write_memory(RAW_RD, b"\x00")
    sim.write_memory(RAW_LENGTH, b"\x00" * 8)
    sim.write_memory(0x0003D220, b"\x00\x00")
    sim.write_memory(0x0003D222, RX_BUFFER_BYTES.to_bytes(2, "little"))
    sim.write_memory(RX_PTR_SLOT_SIM, RAW_FRAME.to_bytes(4, "little"))
    sim.write_memory(RAW_FRAME, b"\x00" * (FRAME_STRIDE * 4))
    sim.write_memory(SCI1_RDR - 3, b"\x00" * 4)
    sim.write_memory(TIMER_FLAGS, b"\x00" * 7)
    sim.write_memory(QUEUE_BASE, b"\x00" * 12)
    sim.write_memory(QUEUE_DATA, b"\x00" * 0x400)
    sim.write_memory(QUEUE_LENGTHS, b"\x00" * 6)
    sim.write_memory(BRIDGE_RAM, make_bridge_ram(gate=gate, credit=1))


def render_sci1_runner(ops: list[tuple[str, object]], frames: list[tuple[str, bytes]]) -> str:
    lines = ["#include <stdint.h>"]
    for argc in range(9):
        args = ", ".join("uint32_t" for _ in range(argc)) if argc else "void"
        lines.append(f"typedef uint32_t (*rx_fn_{argc})({args});")
    lines += [
        "static volatile uint8_t *const tdr = (volatile uint8_t *)(uintptr_t)0x00088263u;",
        "static void emit(uint8_t value) { *tdr = value; }",
        "static void emit_text(const char *text) { while (*text) emit((uint8_t)*text++); }",
        "static void emit_hex8(uint8_t value) {",
        '  static const char digits[] = "0123456789ABCDEF";',
        "  emit((uint8_t)digits[value >> 4]); emit((uint8_t)digits[value & 15u]);",
        "}",
        "static void emit_hex32(uint32_t value) {",
        "  emit_hex8((uint8_t)(value >> 24)); emit_hex8((uint8_t)(value >> 16));",
        "  emit_hex8((uint8_t)(value >> 8)); emit_hex8((uint8_t)value);",
        "}",
        "static void emit_call(uint32_t id, uint32_t value) {",
        '  emit_text("RXCALL "); emit_hex8((uint8_t)id); emit((uint8_t)\' \');',
        "  emit_hex32(value); emit((uint8_t)'\\n');",
        "}",
        "static void emit_memory(const char *name, uint32_t address, uint32_t length) {",
        '  emit_text("RXMEM "); emit_text(name); emit((uint8_t)\' \');',
        "  volatile const uint8_t *bytes = (volatile const uint8_t *)(uintptr_t)address;",
        "  for (uint32_t i = 0u; i < length; ++i) emit_hex8(bytes[i]);",
        "  emit((uint8_t)'\\n');",
        "}",
    ]
    for index, (_label, frame) in enumerate(frames):
        values = ", ".join(f"0x{value:02x}u" for value in frame)
        lines.append(f"static const uint8_t rx_frame_{index}[] = {{{values}}};")
    lines += ["uint32_t run_ops(void) {", "  uint32_t call_result = 0u;"]
    call_index = 0
    for kind, payload in ops:
        if kind == "write":
            continue
        if kind == "call":
            request = payload
            if request.address == RX_FEED_ENTRY:
                index = request.args[0]
                lines += [
                    f"  for (uint32_t i = 0u; i < sizeof(rx_frame_{index}); ++i) {{",
                    f"    *((volatile uint8_t *)(uintptr_t)0x{SCI1_RDR:08x}u) = rx_frame_{index}[i];",
                    f"    call_result = ((rx_fn_0)(uintptr_t)0x{RXI_ENTRY:08x}u)();",
                    "  }",
                ]
            else:
                argc = len(request.args)
                args = ", ".join(f"0x{value:08x}u" for value in request.args)
                lines.append(
                    f"  call_result = ((rx_fn_{argc})(uintptr_t)0x{request.address:08x}u)({args});"
                )
            lines.append(f"  emit_call({call_index}u, call_result);")
            call_index += 1
        elif kind == "read":
            request = payload
            lines.append(
                f'  emit_memory("{request.name}", 0x{request.address:08x}u, {request.size}u);'
            )
    lines += ['  emit_text("RX_SCRIPT_DONE\\n");', "  return 0u;", "}", ""]
    return "\n".join(lines)


def run_sequence(
    image: Path,
    name: str,
    frames: list[tuple[str, bytes]],
    *,
    gate: int,
    dispatch_after: bool = True,
) -> dict[str, Any]:
    sim = RXMainSim(image, stubs=STUBS, tmpdir=TMPDIR, simulator=SIMULATOR, trace=True)
    seed(sim, gate=gate)
    rx_slot = 0
    for number, (_label, frame) in enumerate(frames):
        sim.call(RX_FEED_ENTRY, {"r1": number})
        sim.capture_memory(f"frame-{number}-bytes", RAW_FRAME + rx_slot * FRAME_STRIDE, len(frame))
        sim.capture_memory(f"frame-{number}-length", RAW_LENGTH + rx_slot * 2, 2)
        sim.capture_memory(f"frame-{number}-indices", RAW_WR, 2)
        sim.capture_memory(f"frame-{number}-rx-state", 0x0003D220, 4)
        if dispatch_after:
            sim.call(RX_DISPATCH_ENTRY, {})
            sim.capture_memory(f"frame-{number}-queue", QUEUE_BASE, 12)
            sim.capture_memory(f"frame-{number}-bridge", BRIDGE_RAM, 0x474)
        rx_slot = (rx_slot + 1) & 3

    original_render_runner = rx_main_sim._render_runner
    rx_main_sim._render_runner = lambda ops: render_sci1_runner(ops, frames)
    try:
        result = sim.run()
    finally:
        rx_main_sim._render_runner = original_render_runner

    frame_results: list[dict[str, Any]] = []
    for number, (label, frame) in enumerate(frames):
        received = sim.read_memory(f"frame-{number}-bytes")
        length = int.from_bytes(sim.read_memory(f"frame-{number}-length"), "little")
        indices = sim.read_memory(f"frame-{number}-indices")
        frame_result: dict[str, Any] = {
            "label": label,
            "wire_len": len(frame),
            "raw_len": length,
            "raw_bytes_match": received == frame,
            "raw_wr_after_isr": indices[0],
            "raw_rd_before_dispatch": indices[1],
        }
        if dispatch_after:
            bridge = sim.read_memory(f"frame-{number}-bridge")
            state = bridge[BRIDGE_STATE_OFF:BRIDGE_STATE_OFF + 0x454]
            frame_result.update({
                "bridge_gate": state[4],
                "bridge_credit": state[5],
                "hri_tx_wr": state[8],
            })
            if frame[0] == 0xE9 and len(frame) == 270:
                blen = int.from_bytes(frame[1:3], "little")
                slot_index = (state[8] - 1) & 1
                slot_offset = 0x238 + slot_index * 0x116
                hri_len = int.from_bytes(bridge[slot_offset:slot_offset + 2], "little")
                expected_hri = bytearray((0x01, 0x5A))
                expected_hri.extend(f"{blen:04X}".encode("ascii"))
                expected_hri.extend(frame[3:3 + blen])
                expected_hri.append(0x04)
                expected_hri.extend(f"{sum(expected_hri) & 0xFF:02X}".encode("ascii"))
                hri_data = bridge[slot_offset + 2:slot_offset + 2 + hri_len]
                frame_result.update({
                    "hri_slot_len": hri_len,
                    "hri_bytes_match": hri_data == bytes(expected_hri),
                })
        frame_results.append(frame_result)
    return {
        "name": name,
        "image_sha256": result.image_sha256,
        "isr_entry_hits": result.pc_hit_count(RXI_ENTRY),
        "gate_hook_hits": result.pc_hit_count(0xFFF87FE8),
        "legacy_branch_hits": result.pc_hit_count(0xFFEB7B28),
        "dispatch_hits": result.pc_hit_count(RX_DISPATCH_ENTRY),
        "frames": frame_results,
    }


def _assert_raw(frame: dict[str, Any], *, label: str, length: int) -> None:
    assert frame["label"] == label
    assert frame["wire_len"] == length
    assert frame["raw_len"] == length
    assert frame["raw_bytes_match"], f"{label} raw ring contents differ"


def run_regression(release_dir: Path) -> None:
    missing = []
    if rx_main_sim.SIMULATOR is None:
        missing.append("RX simulator")
    if rx_main_sim.TOOLCHAIN is None:
        missing.append("RX assembler/linker/compiler tools")
    if missing:
        print(
            "SKIP MAIN SCI1 RX regression: missing " + ", ".join(missing)
            + ". Set FSX_RX_SIMULATOR and FSX_RX_TOOLCHAIN, install tools on PATH, "
            + "or use tools/rx-sim/bin and tools/rx-toolchain/bin."
        )
        return
    for language in ("zh", "en"):
        image = release_dir / language / "FTX-1" / "FTX-1_MAIN_V0113.SFL"
        if not image.is_file():
            raise FileNotFoundError(f"missing {language} MAIN SFL: {image}")
        e9_266 = make_e9(266)
        e9_40 = make_e9(40)

        legacy = run_sequence(
            image, f"{language}-gate-closed", [("legacy-e9-7", make_e9_legacy7())], gate=0
        )
        _assert_raw(legacy["frames"][0], label="legacy-e9-7", length=7)
        assert legacy["legacy_branch_hits"] > 0, f"{language} gate=0 missed SQ9PD E9 path"
        assert legacy["frames"][0]["hri_tx_wr"] == 0, f"{language} gate=0 queued HRI E9"

        opened = run_sequence(image, f"{language}-gate-open", [("e9-266", e9_266)], gate=1)
        _assert_raw(opened["frames"][0], label="e9-266", length=270)
        assert opened["gate_hook_hits"] > 0
        assert opened["frames"][0]["hri_tx_wr"] == 1
        assert opened["frames"][0]["hri_slot_len"] == 275
        assert opened["frames"][0]["hri_bytes_match"]

        mixed = run_sequence(
            image,
            f"{language}-mixed",
            [
                ("bridge-on", make_e8(0x16, 1, 2)),
                ("e9-40", e9_40),
                ("mode-heartbeat", make_e8(0x02, 2)),
                ("bridge-heartbeat", make_e8(0x16, 2)),
                ("e9-266", e9_266),
                ("mode-idle", make_e8(0x02, 3, 1)),
            ],
            gate=0,
        )
        assert all(frame["raw_len"] == frame["wire_len"] and frame["raw_bytes_match"]
                   for frame in mixed["frames"]), f"{language} mixed RX mismatch"
        assert mixed["frames"][0]["bridge_gate"] == 1
        assert mixed["frames"][0]["bridge_credit"] == 2
        assert mixed["frames"][1]["hri_slot_len"] == 49
        assert mixed["frames"][1]["hri_bytes_match"]
        assert mixed["frames"][4]["hri_slot_len"] == 275
        assert mixed["frames"][4]["hri_bytes_match"]

        c4 = run_sequence(
            image, f"{language}-c4-263", [("c4-263", make_c4_263())],
            gate=0, dispatch_after=False,
        )
        _assert_raw(c4["frames"][0], label="c4-263", length=263)
        print(
            f"PASS {language} image={c4['image_sha256']} "
            f"legacy7={legacy['frames'][0]['raw_len']} "
            f"open270={opened['frames'][0]['raw_len']} "
            f"mixed_rxi={mixed['isr_entry_hits']} c4={c4['frames'][0]['raw_len']}"
        )
