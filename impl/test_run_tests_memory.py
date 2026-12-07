"""Unit tests for the test runner's live memory admission gate."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from run_tests import (
    DEFAULT_MEM_RESERVE_GB,
    DEFAULT_MEM_RESERVE_KB,
    GIB_KB,
    _mem_available_kb,
    _memory_admission,
    _status_payload,
    _eta_seconds,
    _worker_utilization_pct,
    _worker_command,
    _order_cases,
    _select_latency_critical_cases,
    LATENCY_CRITICAL_COUNT,
)
import run_tests as runner


class MemoryAdmissionTests(unittest.TestCase):
    def test_worker_priority_reserves_normal_nice_for_longest_cases(self) -> None:
        critical = (
            "test_r12.FsxR12Tests.test_06_r12_2_2_20_forced_back_roundtrips_constant_pool_and_stack"
        )
        ordinary = "test_example.Example.test_fast_case"
        old_critical = runner.LATENCY_CRITICAL_CASES
        runner.LATENCY_CRITICAL_CASES = frozenset({critical})
        try:
            critical_command = _worker_command(critical, ["--worker-case", critical])
            ordinary_command = _worker_command(ordinary, ["--worker-case", ordinary])
            self.assertEqual(_order_cases([ordinary, critical], {ordinary: 900.0, critical: 200.0},
                                          [ordinary, critical]), [critical, ordinary])
            self.assertIn("ulimit -v 16000000", critical_command[2])
            self.assertNotIn("nice -n 10", critical_command[2])
            self.assertIn("nice -n 10", ordinary_command[2])
            self.assertEqual(critical_command[3], "testopt-ulimit")
            self.assertEqual(ordinary_command[3], "testopt-ulimit")
        finally:
            runner.LATENCY_CRITICAL_CASES = old_critical

    def test_latency_priority_selects_top_historical_durations(self) -> None:
        cases = ["slow", "medium", "fast"]
        selected = _select_latency_critical_cases(
            cases, {"slow": 99.0, "medium": 40.0, "fast": 2.0}, count=2)
        self.assertEqual(selected, frozenset({"slow", "medium"}))
        self.assertEqual(LATENCY_CRITICAL_COUNT, 11)

    def test_worker_utilization_is_relative_to_slot_wall_time(self) -> None:
        self.assertAlmostEqual(_worker_utilization_pct(95.0, 100.0), 95.0)
        self.assertAlmostEqual(_worker_utilization_pct(1946.16, 1949.33), 99.8, places=1)

    def test_default_reserve_is_four_gib_and_gate_adds_two_gib(self) -> None:
        self.assertEqual(DEFAULT_MEM_RESERVE_GB, 4.0)
        self.assertEqual(DEFAULT_MEM_RESERVE_KB, 4 * GIB_KB)
        cases = (
            (3, False, 0, "4 GiB"),
            (4, False, 0, "6 GiB"),
            (5, False, 1 * GIB_KB, "6 GiB"),
            (6, True, 2 * GIB_KB, None),
        )
        for available_gib, expected_allowed, expected_budget_kb, reason_fragment in cases:
            with self.subTest(mem_available_gib=available_gib):
                allowed, live_budget_kb, reason = _memory_admission(
                    available_gib * GIB_KB, 8 * GIB_KB)
                self.assertEqual(allowed, expected_allowed)
                self.assertEqual(live_budget_kb, expected_budget_kb)
                if reason_fragment is None:
                    self.assertIsNone(reason)
                else:
                    self.assertIn(reason_fragment, reason or "")

    def test_status_payload_reports_counts_running_case_and_eta(self) -> None:
        now = __import__("time").monotonic()
        active = {123: {"case": "demo.case", "started_mono": now - 5,
                        "started_at": "2026-12-03T10:00:00+0800"}}
        payload = _status_payload(
            "smoke", "2026-12-03T10:00:00+0800", now - 10,
            ["done.case", "demo.case", "queued.case"],
            {"done.case": {"status": "pass"}}, active,
            ["queued.case"], {"demo.case": 10.0, "queued.case": 60.0}, 2, None)
        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["completed"], 1)
        self.assertEqual(payload["passed"], 1)
        self.assertEqual(payload["running"][0]["case"], "demo.case")
        self.assertGreaterEqual(payload["remaining_s"], 0)

    def test_eta_uses_history_for_queued_work_and_active_remaining(self) -> None:
        now = __import__("time").monotonic()
        active = {1: {"case": "active", "started_mono": now - 2}}
        eta = _eta_seconds(["q1", "q2"], active,
                           {"active": 10, "q1": 20, "q2": 40}, 2)
        self.assertAlmostEqual(eta, 38.0, delta=1.0)

    def test_eta_scales_history_by_observed_pace(self) -> None:
        # Finished cases ran 2x slower than history: remaining work is scaled too.
        results = {"done1": {"status": "pass", "test_s": 80.0},
                   "done2": {"status": "pass", "test_s": 40.0},
                   "cached": {"status": "cached-pass", "test_s": 0.0}}
        durations = {"done1": 40, "done2": 20, "cached": 500, "q1": 20, "q2": 40}
        eta = _eta_seconds(["q1", "q2"], {}, durations, 2, results)
        self.assertAlmostEqual(eta, 60.0, delta=0.5)
        # Too little finished history keeps the raw estimate; extreme pace is clamped.
        self.assertAlmostEqual(_eta_seconds(["q1"], {}, {"q1": 20, "d": 10}, 1,
                                            {"d": {"status": "pass", "test_s": 100}}), 20.0)
        self.assertAlmostEqual(_eta_seconds(["q1"], {}, {"q1": 20, "d": 40}, 1,
                                            {"d": {"status": "pass", "test_s": 400}}), 80.0)

    def test_memavailable_gate_reserves_system_headroom_before_each_launch(self) -> None:
        configured_budget_kb = 8 * GIB_KB
        cases = (
            # MemAvailable, may start, live budget, reason fragment.
            (19, False, 0, "20 GiB"),
            (20, False, 0, "22 GiB"),
            (21, False, 1 * GIB_KB, "22 GiB"),
            (22, True, 2 * GIB_KB, None),
            (23, True, 3 * GIB_KB, None),
        )
        with tempfile.TemporaryDirectory() as directory:
            meminfo = Path(directory) / "meminfo"
            for available_gib, expected_allowed, expected_budget_kb, reason_fragment in cases:
                with self.subTest(mem_available_gib=available_gib):
                    meminfo.write_text(
                        f"MemTotal: 64000000 kB\nMemAvailable: {available_gib * GIB_KB} kB\n",
                        encoding="ascii",
                    )
                    available_kb = _mem_available_kb(meminfo)
                    allowed, live_budget_kb, reason = _memory_admission(
                        available_kb, configured_budget_kb, reserve_kb=20 * GIB_KB)
                    self.assertEqual(allowed, expected_allowed)
                    self.assertEqual(live_budget_kb, expected_budget_kb)
                    if reason_fragment is None:
                        self.assertIsNone(reason)
                    else:
                        self.assertIn(reason_fragment, reason or "")

            meminfo.write_text(
                f"MemAvailable: {23 * GIB_KB} kB\n",
                encoding="ascii",
            )
            allowed, live_budget_kb, reason = _memory_admission(
                _mem_available_kb(meminfo), 1 * GIB_KB)
            self.assertTrue(allowed)
            self.assertEqual(live_budget_kb, GIB_KB)
            self.assertIsNone(reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
