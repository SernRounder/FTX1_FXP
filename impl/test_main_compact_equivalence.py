#!/usr/bin/env python3
"""RX byte-state equivalence checks for MAIN bridge control operations."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from rx_main_sim import RXMainSim

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_main_rx_bridge as bridge_rx

ROOT = Path(__file__).resolve().parents[1]
BASELINE_ROOT = Path(os.environ.get("FSX_MAIN_BASELINE_DIR", ROOT / "release_baseline"))
COMPACT_ROOT = Path(os.environ.get("FSX_MAIN_COMPACT_DIR", ROOT / "release_final"))
MAIN_NAME = "FTX-1_MAIN_V0113.SFL"
TX_STATE = 0x0003F870
BRIDGE_RAM = 0x0085F000
BRIDGE_STATE_OFF = 0x10
BRIDGE_STATE_BYTES = 0x454


def run_control_case(image: Path, *, action: int, value: int,
                     gate: int, credit: int, ticks: int = 0) -> bytes:
    sim = RXMainSim(image, stubs=bridge_rx.STUBS, trace=False,
                    tmpdir=ROOT.parent / "tmp" / "rx-compact")
    bridge_rx.initialize_raw_ring(
        sim, bridge_rx.make_e8_ctl(action=action, value=value), busy=0
    )
    sim.write_memory(BRIDGE_RAM, bridge_rx.make_bridge_ram(gate=gate, credit=credit))
    if ticks:
        session = bytearray(224)
        session[0:4] = ticks.to_bytes(4, "little")
        session[15] = 0x82
        sim.write_memory(TX_STATE, session)
    sim.call(bridge_rx.RX_ENTRY, {})
    sim.capture_memory("bridge", BRIDGE_RAM, 0x474)
    result = sim.run()
    return sim.read_memory("bridge")


class MainCompactEquivalenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # One-off before/after comparison: needs both MAIN release trees.
        if not (os.environ.get("FSX_MAIN_BASELINE_DIR") and os.environ.get("FSX_MAIN_COMPACT_DIR")):
            raise unittest.SkipTest(
                "comparison test: set FSX_MAIN_BASELINE_DIR and FSX_MAIN_COMPACT_DIR to two release trees")

    def test_bridge_ctl_gate_heartbeat_and_credit_match(self) -> None:
        scenarios = (
            ("on-one-credit", 1, 1, 0, 0, 0, 1, 1),
            ("on-default-credit", 1, 9, 0, 0, 0, 1, 2),
            ("credit-increment", 3, 1, 1, 1, 0, 1, 2),
            ("credit-byte-wrap", 3, 255, 1, 2, 0, 1, 1),
            ("heartbeat", 2, 0, 1, 1, 2222, 1, 1),
            ("off", 0, 0, 1, 2, 0, 0, 0),
        )
        for language in ("zh", "en"):
            baseline = BASELINE_ROOT / language / "FTX-1" / MAIN_NAME
            compact = COMPACT_ROOT / language / "FTX-1" / MAIN_NAME
            for name, action, value, gate, credit, ticks, expected_gate, expected_credit in scenarios:
                with self.subTest(language=language, scenario=name):
                    old_state = run_control_case(
                        baseline, action=action, value=value, gate=gate,
                        credit=credit, ticks=ticks,
                    )
                    new_state = run_control_case(
                        compact, action=action, value=value, gate=gate,
                        credit=credit, ticks=ticks,
                    )
                    self.assertEqual(new_state, old_state)
                    state = new_state[BRIDGE_STATE_OFF:BRIDGE_STATE_OFF + BRIDGE_STATE_BYTES]
                    self.assertEqual(state[4], expected_gate)
                    self.assertEqual(state[5], expected_credit)
                    if name == "heartbeat":
                        self.assertEqual(int.from_bytes(state[:4], "little"), ticks)
                    if name == "off":
                        self.assertEqual(state[5:11], b"\x00" * 6)


if __name__ == "__main__":
    unittest.main()
