#!/usr/bin/env python3
"""Real-instruction MAIN RX bridge regression tests."""
from __future__ import annotations

import argparse
import sys
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rx_main_sim import ABI_BSR_ADDR, ABI_PROBE_ADDR, SIMULATOR, RXMainSim, RunResult, Stub  # noqa: E402

RX_ENTRY = 0xFFED5BC9
DISPATCH_ENTRY = 0xFFED6046
E9_LEGACY_BRANCH = 0xFFF0E4D5
RAW_FRAME = 0x00008A17
RAW_LENGTH = 0x0003D24E
RAW_WR = 0x00009A2B
RAW_RD = 0x00009A2C
QUEUE_BASE = 0x0003C8EA
QUEUE_DATA = 0x000198A8
QUEUE_LENGTHS = 0x0003DE5C
BRIDGE_RAM = 0x0085F000
BRIDGE_STATE = 0x0085F010
BRIDGE_STATE_SIZE = 0x454
BRIDGE_TX_SLOT0 = BRIDGE_STATE + 0x228
BRIDGE_HRI_OFFSET = 2

ROUTES = (
    "discarded",
    "dispatch-ring",
    "dispatcher",
    "fxp_bridge_disp_e9",
    "fxp_bridge_ctl",
)
ACK_ROUTE = "ack-consumed"

# These replacements isolate unrelated stock services and retain their ABI return/cleanup.
STUBS = (
    Stub(0xFFECE1E6, "mov.l #1, r1\nrts", "R1=1; RTS", "固定成功返回值，避免无关 stock 查询改变解析分支。"),
    Stub(0xFFF302D9, "rts", "直接 RTS", "旁路非目标服务副作用，保留 caller 返回路径。"),
    Stub(0xFFF159F5, "rts", "直接 RTS", "旁路非目标服务副作用，保留 caller 返回路径。"),
    Stub(0xFFEA5432, "rts", "直接 RTS", "隔离 RTOS/硬件服务尾调用，不改变 RX ring 目标逻辑。"),
    Stub(0xFFED505C, "rtsd #4", "RTSD #4", "按 1 个 4 B 栈参数恢复 R0，保持原 callee-clean ABI。"),
    Stub(0xFFED5D20, "rtsd #12", "RTSD #12", "按 3 个 4 B 栈参数恢复 R0，保持原 callee-clean ABI。"),
    Stub(0xFFED5C1D, "rtsd #12", "RTSD #12", "按 3 个 4 B 栈参数恢复 R0，保持原 callee-clean ABI。"),
)


class MainRXBridgeTests(unittest.TestCase):
    image: Path
    expected: dict[str, str]
    simulator: Path
    outcomes: dict[str, tuple[str, RunResult, dict[str, bytes]]]
    suite_seconds: float

    @classmethod
    def configure(cls, image: Path, expectations: dict[str, str], simulator: Path) -> None:
        cls.image = image
        cls.expected = expectations
        cls.simulator = simulator

    @classmethod
    def setUpClass(cls) -> None:
        started = time.monotonic()
        cls.outcomes = {}
        abi_sim = RXMainSim(cls.image, stubs=STUBS, simulator=cls.simulator)
        abi_sim.call(
            ABI_PROBE_ADDR,
            {"r1": 1, "r2": 2, "r3": 3, "r4": 4, "stack": [5]},
        )
        abi_sim.call(ABI_BSR_ADDR, {})
        abi_sim.call(0xFFF302D9, {})
        abi_result = abi_sim.run()
        cls.abi_result = abi_result
        cls._run_case("valid-e9", make_e9(blen=8), busy=1, bridge_gate=1)
        cls._run_case("e8-bridge-ctl", make_e8_ctl(action=1, value=2), busy=0, bridge_gate=0)
        cls._run_case(
            "ack", bytes((0x06, 0, 0, 0, 0)), busy=1, bridge_gate=0,
            seed_dispatch_head=True,
        )
        cls._run_case("bad-checksum", make_e9(blen=8, bad_checksum=True), busy=1, bridge_gate=1)
        cls._run_case("blen-267", make_e9(blen=267), busy=1, bridge_gate=1)
        cls._run_case("e9-len-7", make_e9_len7(), busy=1, bridge_gate=1)
        cls.suite_seconds = time.monotonic() - started

    @classmethod
    def _run_case(
        cls,
        name: str,
        frame: bytes,
        *,
        busy: int,
        bridge_gate: int,
        seed_dispatch_head: bool = False,
    ) -> None:
        sim = RXMainSim(cls.image, stubs=STUBS, simulator=cls.simulator)
        initialize_raw_ring(sim, frame, busy=busy, seed_dispatch_head=seed_dispatch_head)
        sim.write_memory(BRIDGE_RAM, make_bridge_ram(gate=bridge_gate, credit=1))
        sim.call(RX_ENTRY, {})
        sim.capture_memory("queue", QUEUE_BASE, 12)
        sim.capture_memory("raw-index", RAW_WR, 2)
        sim.capture_memory("bridge", BRIDGE_RAM, 0x474)
        result = sim.run()
        snapshots = {
            "queue": sim.read_memory("queue"),
            "raw-index": sim.read_memory("raw-index"),
            "bridge": sim.read_memory("bridge"),
        }
        observed = classify_route(name, result, snapshots)
        cls.outcomes[name] = (observed, result, snapshots)

    def test_rx_abi_call_convention(self) -> None:
        self.assertEqual(
            self.abi_result.calls[0],
            (0x13579BDF + 1 + 2 + 3 + 4 + 5) & 0xFFFFFFFF,
            "RX ABI 自测失败：R0 栈帧或第 5 个参数的 +4 B 栈偏移错误",
        )
        self.assertEqual(self.abi_result.calls[1], 0x5A, "BSR/RTS ABI fixture 返回值错误")
        for mnemonic in ("bsr", "jsr", "rts", "rtsd"):
            self.assertGreater(
                self.abi_result.mnemonics.get(mnemonic, 0), 0,
                f"RX ABI 自测没有执行 {mnemonic.upper()} 指令",
            )
        self.assertLess(self.abi_result.elapsed_seconds, 60.0, "ABI 自测超过 60 s")

    def test_valid_270_byte_e9_route(self) -> None:
        self._assert_route("valid-e9", self.expected["valid-e9"])
        _route, result, _snapshots = self.outcomes["valid-e9"]
        self.assertGreater(
            result.pc_hit_count(E9_LEGACY_BRANCH), 0,
            "270 B E9 未命中原有 len=7 特殊分支",
        )

    def test_e8_bridge_ctl_dispatch(self) -> None:
        self._assert_route("e8-bridge-ctl", self.expected["e8-bridge-ctl"])
        _route, result, snapshots = self.outcomes["e8-bridge-ctl"]
        bridge = snapshots["bridge"]
        state = bridge[0x10:0x10 + BRIDGE_STATE_SIZE]
        self.assertGreater(result.pc_hit_count(DISPATCH_ENTRY), 0, "E8 没有到达 dispatcher")
        if self.expected["e8-bridge-ctl"] == "fxp_bridge_ctl":
            self.assertEqual(state[4:6], bytes((1, 2)), "fxp_bridge_ctl 未设置窗口 2 credit")

    def test_five_byte_06_ack(self) -> None:
        _route, _result, snapshots = self.outcomes["ack"]
        self.assertEqual(_route, self.expected["ack"], "ACK 最终路径不符合传入期望")
        self.assertEqual(snapshots["raw-index"][1], 1, "ACK 未从 raw RX ring 消费")
        self.assertEqual(snapshots["queue"][5], 0, "ACK 未清除 DISP_TX_BUSY")
        self.assertEqual(snapshots["queue"][10:12], b"\x01\x01", "ACK 不应占用 dispatch ring 槽")
        self.assertEqual(snapshots["queue"][:3], b"\x00\x00\x00", "ACK 后已有 dispatch 槽未清空")

    def test_bad_checksum_route(self) -> None:
        self._assert_route("bad-checksum", self.expected["bad-checksum"])

    def test_blen_267_route(self) -> None:
        self._assert_route("blen-267", self.expected["blen-267"])

    def test_seven_byte_e9_route(self) -> None:
        self._assert_route("e9-len-7", self.expected["e9-len-7"])

    def test_each_simulation_under_sixty_seconds(self) -> None:
        durations = [self.abi_result.elapsed_seconds]
        durations.extend(result.elapsed_seconds for _route, result, _snap in self.outcomes.values())
        self.assertTrue(all(seconds < 60.0 for seconds in durations), f"单次运行超时：{durations}")
        self.assertLess(self.suite_seconds, 60.0, "完整 RX 回归超过 60 s")
        routes = " ".join(f"{name}={route}" for name, (route, _result, _snap) in self.outcomes.items())
        print(f"RX_ROUTES {routes}")
        print(
            f"RX_SUITE_SECONDS={self.suite_seconds:.3f} "
            f"RX_SIM_MAX_SECONDS={max(durations):.3f} "
            f"RX_INSTRUCTIONS={sum((r.instructions or 0) for _, r, _ in self.outcomes.values())}"
        )

    def _assert_route(self, name: str, expected: str) -> None:
        observed, result, snapshots = self.outcomes[name]
        self.assertEqual(
            observed,
            expected,
            f"{name}: 期望最终位置 {expected}，实际 {observed}；"
            f"Q_WR={snapshots['queue'][10]}, Q_RD={snapshots['queue'][11]}, "
            f"dispatcher_hits={result.pc_hit_count(DISPATCH_ENTRY)}, "
            f"tx_wr={snapshots['bridge'][0x10 + 8]}",
        )
        if expected == "fxp_bridge_disp_e9":
            assert_e9_hri_enqueued(self, snapshots["bridge"])


def initialize_raw_ring(
    sim: RXMainSim, frame: bytes, *, busy: int, seed_dispatch_head: bool = False
) -> None:
    sim.write_memory(RAW_FRAME, frame)
    sim.write_memory(RAW_LENGTH, len(frame).to_bytes(2, "little"))
    sim.write_memory(RAW_WR, b"\x01")
    sim.write_memory(RAW_RD, b"\x00")
    queue = bytearray(12)
    lengths = bytearray(6)
    if seed_dispatch_head:
        queue[0] = 1
        queue[5] = 1
        queue[10] = 1
        lengths[0:2] = (4).to_bytes(2, "little")
        sim.write_memory(QUEUE_DATA, b"\xe9\x10\x11\x12")
        sim.write_memory(0x0001A8A8, b"\x00" * 0x400)
    else:
        queue[5] = busy
    sim.write_memory(QUEUE_BASE, queue)
    sim.write_memory(QUEUE_LENGTHS, lengths)


def make_bridge_ram(*, gate: int, credit: int) -> bytes:
    ram = bytearray(0x474)
    for index in range(16):
        ram[index] = 0xA5 ^ ((index * 13) & 0xFF)
        ram[0x464 + index] = 0x5A ^ ((index * 17) & 0xFF)
    state = 0x10
    ram[state + 4] = gate
    ram[state + 5] = credit
    ram[state + 11] = 0xA5
    return bytes(ram)


def make_e9(*, blen: int, bad_checksum: bool = False) -> bytes:
    frame = bytearray(270)
    frame[0] = 0xE9
    frame[1] = blen & 0xFF
    frame[2] = (blen >> 8) & 0xFF
    for index in range(3, 269):
        frame[index] = (index * 7 + 3) & 0xFF
    frame[269] = sum(frame[:269]) & 0xFF
    if bad_checksum:
        frame[269] ^= 1
    return bytes(frame)


def make_e9_len7() -> bytes:
    frame = bytearray((0xE9, 1, 0, 0x31, 0x32, 0x33, 0))
    frame[6] = sum(frame[:6]) & 0xFF
    return bytes(frame)


def make_e8_ctl(*, action: int, value: int) -> bytes:
    frame = bytearray(10)
    frame[0:5] = bytes((0xE8, 0x16, 0xF8, action, value))
    frame[9] = sum(frame[:9]) & 0xFF
    return bytes(frame)


def classify_route(name: str, result: RunResult, snapshots: dict[str, bytes]) -> str:
    queue = snapshots["queue"]
    bridge = snapshots["bridge"]
    state = bridge[0x10:0x10 + BRIDGE_STATE_SIZE]
    dispatcher_hits = result.pc_hit_count(DISPATCH_ENTRY)
    if name == "ack" and snapshots["raw-index"][1] == 1 and queue[5] == 0:
        return ACK_ROUTE
    if name == "valid-e9" and state[8] != 0:
        return "fxp_bridge_disp_e9"
    if name == "e8-bridge-ctl" and dispatcher_hits and state[4] == 1:
        return "fxp_bridge_ctl"
    q_write, q_read = queue[10], queue[11]
    if q_write != q_read or any(queue[:3]):
        return "dispatch-ring"
    if dispatcher_hits:
        return "dispatcher"
    return "discarded"


def assert_e9_hri_enqueued(test: unittest.TestCase, bridge_snapshot: bytes) -> None:
    state = bridge_snapshot[0x10:0x10 + BRIDGE_STATE_SIZE]
    test.assertEqual(state[8], 1, "有效 E9 未推进 bridge tx_wr")
    slot = bridge_snapshot[BRIDGE_TX_SLOT0 - BRIDGE_RAM:]
    length = int.from_bytes(slot[:2], "little")
    test.assertEqual(length, 17, "E9 HRI 槽长度错误")
    expected = bytearray((0x01, 0x5A, ord("0"), ord("0"), ord("0"), ord("8")))
    expected.extend(bytes((index * 7 + 3) & 0xFF for index in range(3, 11)))
    expected.append(0x04)
    checksum = sum(expected) & 0xFF
    expected.extend(f"{checksum:02X}".encode("ascii"))
    test.assertEqual(slot[2:2 + length], bytes(expected), "HRI 槽封装内容不符")


def parse_cli(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, type=Path, help="MAIN SFL 或完整解码镜像")
    parser.add_argument("--simulator", type=Path, default=SIMULATOR)
    for scenario in ("valid-e9", "e8-bridge-ctl", "bad-checksum", "blen-267", "e9-len-7"):
        parser.add_argument(f"--expect-{scenario}", choices=ROUTES, required=True)
    parser.add_argument("--expect-ack", choices=(ACK_ROUTE,), required=True)
    return parser.parse_known_args(argv)


def main() -> None:
    args, unittest_args = parse_cli(sys.argv[1:])
    expectations = {
        "valid-e9": args.expect_valid_e9,
        "e8-bridge-ctl": args.expect_e8_bridge_ctl,
        "ack": args.expect_ack,
        "bad-checksum": args.expect_bad_checksum,
        "blen-267": args.expect_blen_267,
        "e9-len-7": args.expect_e9_len_7,
    }
    MainRXBridgeTests.configure(args.image, expectations, args.simulator)
    unittest.main(argv=[sys.argv[0], *unittest_args])


if __name__ == "__main__":
    main()
