#!/usr/bin/env python3
"""Byte-level CAT and CW E8/D2M equivalence checks for MAIN V01-13."""
from __future__ import annotations

import hashlib
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import rx_main_sim
import test_main_sci1_e9_rx as sci1
from rx_main_sim import RXMainSim, Stub

ROOT = Path(__file__).resolve().parents[1]
BASELINE_ROOT = Path(os.environ.get("FSX_MAIN_BASELINE_DIR", ROOT / "release_baseline"))
COMPACT_ROOT = Path(os.environ.get("FSX_MAIN_COMPACT_DIR", ROOT / "release_final"))
MAIN_NAME = "FTX-1_MAIN_V0113.SFL"
TX_STATE = 0x0003F870
SWR_SCAN_OPEN = 0x000084C6
CAT_ERR_FLAG = 0x00014B44
CAT_RESP_BUF = 0x00014730
CAT_RESP_LEN = 0x0003D268
CAT_SRC_PORT_ALIAS = 0x00008000
CAT_LOG_COUNT = 0x00008100
CAT_LOG0 = 0x00008110
CAT_LOG1 = 0x00008150
DISPLAY_RAM_PAGE = 0x0001B000
SCRATCH_BYTES = 0x220
CAT_DISPATCH = 0xFFEA9C5A
CAT_PUMP_BASELINE = 0xFFF7CAB8
CAT_PUMP_COMPACT = 0xFFF7CA4A
DISP_ENQUEUE = 0xFFED52B9
DISP_ENQUEUE_HELPER = 0xFFF87D00
DISP_ENQUEUE_BUF = 0x0001A4AB
DISP_ENQUEUE_LEN = 0x0003DE62
DISP_LOG_COUNT = 0x000081A0
DISP_LOG0 = 0x000081B0
DISP_LOG1 = 0x000081E0
BASELINE_HASHES = {
    "2a5aaa2717f66c50c7bc95fe4e9d7788b7761c14e245147a54dea63f8feb3c51",
    "a5dd5f4d02e557a07fe4f069c2ebe7740e2fe7da96652db52c4619591eec58ab",
}
COMPACT_HASHES = {
    "66ad159da22ad3309f177732b99393bfd2e36ecf61e6adc4a8946e4fce05da97",
    "a2c1a83221cd70adf350227329c0a3aacbf6912ba61a88379d599393fe27290e",
}


def wire_frame(payload: bytes) -> bytes:
    if len(payload) != 9:
        raise ValueError("F8 link payload must contain 9 bytes")
    return payload + bytes((sum(payload) & 0xFF,))


def make_link_pkt(op: int, arg3: int, w4_7: int = 0, b8: int = 0) -> bytes:
    payload = bytes((0xE8, op, 0xF8, arg3)) + (w4_7 & 0xFFFFFFFF).to_bytes(4, "little") + bytes((b8 & 0xFF,))
    return wire_frame(payload)


def make_cat6_pkt(op: int, p6: bytes) -> bytes:
    if len(p6) != 6:
        raise ValueError("send_link_cat6 payload must contain 6 bytes")
    return wire_frame(bytes((0xE8, op, 0xF8)) + p6)


def make_cat_req_chunks(command: bytes, *, want_resp: bool, seq: int = 1) -> list[tuple[str, bytes]]:
    frames = []
    for offset in range(0, len(command), 5):
        chunk = command[offset:offset + 5]
        flags = seq & 0x1F
        if offset == 0:
            flags |= 0x80
        if offset + 5 >= len(command):
            flags |= 0x40
            if want_resp:
                flags |= 0x20
        payload = bytes((0xE8, 0x0C, 0xF8, flags)) + chunk.ljust(5, b"\x00")
        frames.append((f"cat-{offset}", wire_frame(payload)))
    return frames


def source_port_alias_site(image: Path) -> int:
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if digest in BASELINE_HASHES:
        return 0xFFF7CC1B
    if digest in COMPACT_HASHES:
        return 0xFFF7CBB6
    raise ValueError(f"unsupported MAIN image for CAT port alias: {digest}")


def cat_pump_site(image: Path) -> int:
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if digest in BASELINE_HASHES:
        return CAT_PUMP_BASELINE
    if digest in COMPACT_HASHES:
        return CAT_PUMP_COMPACT
    raise ValueError(f"unsupported MAIN image for CAT pump: {digest}")


def render_d2m_runner(
    ops: list[tuple[str, object]],
    frames: list[tuple[str, bytes]],
    pump_address: int | None,
) -> str:
    source = sci1.render_sci1_runner(ops, frames)
    raw_dispatch = (
        f"  call_result = ((rx_fn_0)(uintptr_t)0x{sci1.RX_DISPATCH_ENTRY:08x}u)();"
    )
    if raw_dispatch not in source:
        raise ValueError("D2M RX runner has no raw dispatcher call")
    if pump_address is None:
        return source
    pump = "\n".join((
        "  *((volatile uint8_t *)(uintptr_t)0x0003c8efu) = 0u;",
        f"  call_result = ((rx_fn_0)(uintptr_t)0x{pump_address:08x}u)();",
        "  *((volatile uint8_t *)(uintptr_t)0x0003c8efu) = 0u;",
        f"  call_result = ((rx_fn_0)(uintptr_t)0x{pump_address:08x}u)();",
    ))
    source = source.replace(raw_dispatch, raw_dispatch + "\n" + pump)
    return source


def cat_dispatch_stub(response: bytes) -> str:
    lines = [
        f"mov.l #{CAT_LOG_COUNT:#010x},r14",
        "mov.l [r14],r15",
        "cmp #0,r15",
        "beq.b 1f",
        f"mov.l #{CAT_LOG1:#010x},r14",
        "bra.b 2f",
        "1:",
        f"mov.l #{CAT_LOG0:#010x},r14",
        "2:",
        "mov.l r1,[r14]",
        "mov.l r2,4[r14]",
        "mov.l r3,8[r14]",
        "add #12,r14",
        "mov.l r1,r15",
        "mov.l r3,r2",
        "add #8,r2",
    ]
    lines += [
        "1:",
        "cmp #0,r2",
        "beq.b 2f",
        "mov.b [r15+],r1",
        "mov.b r1,[r14+]",
        "sub #1,r2",
        "bra.b 1b",
        "2:",
    ]
    lines += [
        f"mov.l #{CAT_LOG_COUNT:#010x},r14",
        "mov.l [r14],r15",
        "add #1,r15",
        "mov.l r15,[r14]",
        f"mov.l #{CAT_ERR_FLAG:#010x},r14",
        "mov.b #0,[r14]",
        f"mov.l #{CAT_RESP_LEN:#010x},r14",
        f"mov.w #{len(response)},[r14]",
        f"mov.l #{CAT_RESP_BUF:#010x},r14",
    ]
    lines.extend(f"mov.b #{value:#04x},{offset}[r14]" for offset, value in enumerate(response))
    lines += ["mov.l #1,r1", "rts"]
    return "\n".join(lines)


def display_enqueue_entry_stub() -> str:
    return ".global _fsx_test_disp_enqueue\nbra.a _fsx_test_disp_enqueue"


def display_enqueue_body_stub() -> str:
    return ".global _fsx_stock_disp_enqueue_body\n_fsx_stock_disp_enqueue_body:\nmov.l 8[r0],r1"


def display_enqueue_capture_stub() -> str:
    lines = [
        ".global _fsx_test_disp_enqueue",
        "_fsx_test_disp_enqueue:",
        "add #-12,r0,r0",
        "mov.l r1,8[r0]",
        "mov.w r2,6[r0]",
        "mov.l 8[r0],r1",
        "cmp #0,r1",
        "beq.b 1f",
        "mov.b [r1],r14",
        "cmp #0x43,r14",
        "beq.b 2f",
        "1:",
        "bra.a _fsx_stock_disp_enqueue_body",
        "2:",
        "mov.l #0x0003c8ef,r14",
        "movu.b [r14],r14",
        "cmp #1,r14",
        "bne.b 3f",
        "bra.a _fsx_stock_disp_enqueue_body",
        "3:",
        f"mov.l #{DISP_LOG_COUNT:#010x},r14",
        "mov.l [r14],r15",
        "cmp #0,r15",
        "beq.b 4f",
        f"mov.l #{DISP_LOG1:#010x},r14",
        "bra.b 5f",
        "4:",
        f"mov.l #{DISP_LOG0:#010x},r14",
        "5:",
        "mov.l r1,[r14]",
        "mov.w r2,4[r14]",
        "add #8,r14",
        "mov.l 8[r0],r15",
        f"mov.l #{DISP_ENQUEUE_BUF:#010x},r3",
        "movu.w 6[r0],r2",
        "6:",
        "cmp #0,r2",
        "beq.b 7f",
        "mov.b [r15+],r1",
        "mov.b r1,[r14+]",
        "mov.b r1,[r3+]",
        "sub #1,r2",
        "bra.b 6b",
        "7:",
        f"mov.l #{DISP_LOG_COUNT:#010x},r14",
        "mov.l [r14],r15",
        "add #1,r15",
        "mov.l r15,[r14]",
        f"mov.l #{DISP_ENQUEUE_LEN:#010x},r14",
        "mov.w 6[r0],[r14]",
        "mov.l #0x0003c8f0,r14",
        "mov.b #1,[r14]",
        "mov.l #0x0003c8ef,r14",
        "mov.b #1,[r14]",
        "mov.b #1,3[r0]",
        "movu.b 3[r0],r1",
        "rtsd #12",
    ]
    return "\n".join(lines)


def make_case_frames(name: str) -> tuple[list[tuple[str, bytes]], bytes, bytes | None]:
    if name == "cat-short-response":
        return make_cat_req_chunks(b"FA12345678;", want_resp=True), b"OK;", None
    if name == "cat-long-response":
        response = bytes((0x30 + index) & 0x7F for index in range(35))
        return make_cat_req_chunks(b"FA;", want_resp=True), response, None
    if name == "set-freq":
        return [(name, make_link_pkt(0x03, 0, 14_074_000, 5))], b"", None
    if name == "legacy-mode":
        return [(name, make_cat6_pkt(0x10, b"MD01;\x00"))], b"", None
    if name == "legacy-filter":
        return [(name, make_cat6_pkt(0x11, b"SH0020"))], b"", None
    if name == "legacy-power":
        return [(name, make_cat6_pkt(0x12, b"PC1005"))], b"", None
    if name == "legacy-split":
        return [(name, make_cat6_pkt(0x13, b"FT1;\x00\x00"))], b"", None
    if name == "legacy-cw-wpm":
        return [(name, make_cat6_pkt(0x14, b"KS020;"))], b"", None
    if name == "legacy-cw-key":
        return [(name, make_cat6_pkt(0x15, b"TX1;\x00\x00"))], b"", None
    if name == "cw-text-chunk":
        return [(name, make_link_pkt(0x0B, 2, int.from_bytes(b"TEST", "little")))], b"", None
    if name == "cw-flush":
        return [
            ("cw-chunk", make_link_pkt(0x0B, 2, int.from_bytes(b"TEST", "little"))),
            ("cw-flush", make_link_pkt(0x0B, 3)),
        ], b"", None
    if name == "cw-abort":
        state = bytearray(224)
        state[31] = 1
        state[39] = 4
        state[175:179] = b"TEST"
        return [(name, make_link_pkt(0x0B, 4))], b"", bytes(state)
    raise ValueError(f"unknown CAT RX case: {name}")


def run_case(image: Path, name: str) -> dict[str, bytes]:
    frames, response, tx_override = make_case_frames(name)
    alias_site = source_port_alias_site(image)
    pump_address = cat_pump_site(image) if response else None
    stubs = sci1.STUBS + (
        Stub(alias_site, f"mov.l #{CAT_SRC_PORT_ALIAS:#010x},r14\nnop",
             "CAT_SRC_PORT RAM alias", "test-only alias for unmapped simulator address 0x00800ED8"),
        Stub(CAT_DISPATCH, cat_dispatch_stub(response),
             "record original CAT dispatcher arguments", "fixed CAT response fixture"),
        Stub(DISP_ENQUEUE, display_enqueue_entry_stub(),
             "branch to test-only DISPLAY capture wrapper", "preserve stock path for non-0x43 packets"),
        Stub(DISP_ENQUEUE + 6, display_enqueue_body_stub(),
             "preserve original DISPLAY enqueue body entry", "replay stock prologue before tail branch"),
        Stub(DISP_ENQUEUE_HELPER, display_enqueue_capture_stub(),
             "capture outgoing 0x43 packets", "pass through non-0x43 stock enqueue traffic"),
    )
    sim = RXMainSim(image, stubs=stubs, trace=False,
                    tmpdir=Path(os.environ.get("FSX_CAT_RX_TMPDIR", str(ROOT.parent / "tmp" / "cat-rx-equivalence"))))
    sci1.seed(sim, gate=0)
    state = bytearray(224) if tx_override is None else bytearray(tx_override)
    state[15] = 0x82
    sim.write_memory(TX_STATE, state)
    sim.write_memory(SWR_SCAN_OPEN, b"\x00")
    scratch = bytearray(SCRATCH_BYTES)
    scratch[:4] = b"\xA5" * 4
    sim.write_memory(CAT_SRC_PORT_ALIAS, scratch)
    sim.write_memory(CAT_ERR_FLAG, b"\xA5")
    sim.write_memory(CAT_RESP_LEN, b"\x34\x12")
    sim.write_memory(CAT_RESP_BUF, b"\xA5" * 60)
    sim.write_memory(DISPLAY_RAM_PAGE, b"\x00" * 0x1000)
    sim.write_memory(DISP_ENQUEUE_BUF, b"\x00" * 35)
    sim.write_memory(DISP_ENQUEUE_LEN, b"\x00\x00")

    for index, (_label, _frame) in enumerate(frames):
        sim.call(sci1.RX_FEED_ENTRY, {"r1": index})
        sim.call(sci1.RX_DISPATCH_ENTRY, {})
    sim.capture_memory("tx", TX_STATE, 224)
    sim.capture_memory("raw-index", sci1.RAW_WR, 2)
    sim.capture_memory("dispatch-queue", sci1.QUEUE_BASE, 12)
    sim.capture_memory("bridge", sci1.BRIDGE_RAM, 0x474)
    sim.capture_memory("cat-error", CAT_ERR_FLAG, 1)
    sim.capture_memory("cat-response-length", CAT_RESP_LEN, 2)
    sim.capture_memory("cat-response", CAT_RESP_BUF, 60)
    sim.capture_memory("cat-source-port", CAT_SRC_PORT_ALIAS, 4)
    sim.capture_memory("cat-fixture-log", CAT_SRC_PORT_ALIAS, SCRATCH_BYTES)
    sim.capture_memory("display-frame", DISP_ENQUEUE_BUF, 35)
    sim.capture_memory("display-length", DISP_ENQUEUE_LEN, 2)

    old_render = rx_main_sim._render_runner
    rx_main_sim._render_runner = lambda ops: render_d2m_runner(ops, frames, pump_address)
    try:
        sim.run()
    finally:
        rx_main_sim._render_runner = old_render

    return {
        key: sim.read_memory(key)
        for key in (
            "tx", "raw-index", "dispatch-queue", "bridge", "cat-error",
            "cat-response-length", "cat-response", "cat-source-port",
            "cat-fixture-log", "display-frame", "display-length",
        )
    }


def dispatcher_records(scratch: bytes) -> list[tuple[int, int, bytes]]:
    count = int.from_bytes(scratch[0x100:0x104], "little")
    if count > 2:
        raise AssertionError(f"CAT dispatcher fixture capacity exceeded: {count}")
    records = []
    for index in range(count):
        offset = 0x110 + index * 0x40
        record = scratch[offset:offset + 0x40]
        length = int.from_bytes(record[8:12], "little")
        if length > 12:
            raise AssertionError(f"CAT dispatcher length exceeds fixture bound: {length}")
        records.append((
            int.from_bytes(record[4:8], "little"),
            length,
            record[12:12 + length + 8],
        ))
    return records


def display_records(scratch: bytes) -> list[bytes]:
    count = int.from_bytes(scratch[0x1A0:0x1A4], "little")
    if count > 2:
        raise AssertionError(f"DISPLAY fixture capacity exceeded: {count}")
    frames = []
    for index in range(count):
        offset = 0x1B0 + index * 0x30
        record = scratch[offset:offset + 0x30]
        length = int.from_bytes(record[4:6], "little")
        frames.append(record[8:8 + length])
    return frames


def comparable_snapshots(snapshots: dict[str, bytes]) -> dict[str, bytes]:
    comparable = dict(snapshots)
    scratch = bytearray(comparable["cat-fixture-log"])
    for offset in (0x110, 0x150, 0x1B0, 0x1E0):
        scratch[offset:offset + 4] = b"\x00" * 4
    comparable["cat-fixture-log"] = bytes(scratch)
    return comparable


class MainCATRXEquivalenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # One-off before/after comparison: needs both MAIN release trees.
        if not (os.environ.get("FSX_MAIN_BASELINE_DIR") and os.environ.get("FSX_MAIN_COMPACT_DIR")):
            raise unittest.SkipTest(
                "comparison test: set FSX_MAIN_BASELINE_DIR and FSX_MAIN_COMPACT_DIR to two release trees")

    def test_cat_legacy_and_cw_link_commands_match(self) -> None:
        if rx_main_sim.SIMULATOR is None or rx_main_sim.TOOLCHAIN is None:
            self.skipTest("RX simulator or toolchain is unavailable")
        cases = (
            ("cat-short-response", [b"FA12345678;"], 1, 1, 35),
            ("cat-long-response", [b"FA;"], 1, 2, 35),
            ("set-freq", [b"FA014074000;"], 1, 0, 0),
            ("legacy-mode", [b"MD01;"], 1, 0, 0),
            ("legacy-filter", [b"SH0020;"], 1, 0, 0),
            ("legacy-power", [b"PC1005;"], 1, 0, 0),
            ("legacy-split", [b"FT1;"], 1, 0, 0),
            ("legacy-cw-wpm", [b"KS020;"], 1, 0, 0),
            ("legacy-cw-key", [b"TX1;"], 1, 0, 0),
            ("cw-text-chunk", [], 0, 0, 0),
            ("cw-flush", [b"KM1TEST;", b"KY01;"], 2, 0, 0),
            ("cw-abort", [b"KY00;", b"TX0;"], 2, 0, 0),
        )
        for language in ("zh", "en"):
            baseline_image = BASELINE_ROOT / language / "FTX-1" / MAIN_NAME
            compact_image = COMPACT_ROOT / language / "FTX-1" / MAIN_NAME
            for name, expected_commands, expected_dispatch_count, expected_display_calls, expected_display_len in cases:
                with self.subTest(language=language, case=name):
                    old = run_case(baseline_image, name)
                    new = run_case(compact_image, name)
                    self.assertEqual(
                        comparable_snapshots(new), comparable_snapshots(old),
                        "MAIN D2M RAM and packet bytes differ",
                    )
                    calls = dispatcher_records(old["cat-fixture-log"])
                    self.assertEqual(len(calls), expected_dispatch_count)
                    self.assertEqual([record[2][8:8 + record[1]] for record in calls], expected_commands)
                    frames43 = display_records(old["cat-fixture-log"])
                    self.assertEqual(len(frames43), expected_display_calls)
                    self.assertEqual(
                        int.from_bytes(old["display-length"], "little"),
                        expected_display_len,
                    )
                    if name == "cat-short-response":
                        frame = frames43[0]
                        self.assertEqual(frame[:5], bytes((0x43, 0xF8, 0xCA, 1, 3)))
                        self.assertEqual(frame[5:8], b"OK;")
                        self.assertEqual(frame[8:34], b"\x00" * 26)
                        self.assertEqual(frame[34], sum(frame[:34]) & 0xFF)
                    elif name == "cat-long-response":
                        first, second = frames43
                        self.assertEqual(first[:5], bytes((0x43, 0xF8, 0xCA, 1, 0x5D)))
                        self.assertEqual(first[5:34], bytes((0x30 + i) & 0x7F for i in range(29)))
                        self.assertEqual(first[34], sum(first[:34]) & 0xFF)
                        self.assertEqual(second[:5], bytes((0x43, 0xF8, 0xCA, 1, 6)))
                        self.assertEqual(second[5:11], bytes((0x30 + i) & 0x7F for i in range(29, 35)))
                        self.assertEqual(second[11:34], b"\x00" * 23)
                        self.assertEqual(second[34], sum(second[:34]) & 0xFF)


if __name__ == "__main__":
    unittest.main()
