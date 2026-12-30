from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_resources as resources
import verify_pipeline as pipeline


def _scheduler_fixture(rows):
    steps = {
        name: {"deps": list(deps), "slots": slots, "rss_kib": rss}
        for name, deps, slots, rss, _duration in rows
    }
    status = {
        name: {"status": "pending", "estimated_duration_seconds": duration}
        for name, _deps, _slots, _rss, duration in rows
    }
    return steps, status


class PipelineDefinitionTests(unittest.TestCase):
    def test_quick_needs_an_explicit_changed_since_baseline(self):
        import run_tests
        with tempfile.TemporaryDirectory() as scratch:
            baseline = Path(scratch)
            with patch.dict(os.environ, {
                    "FSX_TEST_BASELINE_DIR": str(baseline),
                    "FSX_QUICK_BASELINE": str(baseline),
            }):
                self.assertIsNone(run_tests._quick_baseline(None))
                self.assertEqual(run_tests._quick_baseline(str(baseline)), baseline.resolve())
            cases = ["case.one", "case.two"]
            plan = run_tests._plan_impact(
                Path(scratch) / "impl", None, {}, cases)
            self.assertTrue(plan["fallback_full"])
            self.assertEqual(plan["selected_cases"], cases)

    def test_build_and_test_work_items_form_the_unified_dag(self):
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        self.assertEqual(steps["build-zh"]["deps"], [])
        self.assertEqual(steps["build-en"]["deps"], ["build-zh"])
        self.assertEqual(steps["prepare-en-copy"]["deps"], [])
        self.assertEqual(steps["english-copy-build"]["deps"], ["prepare-en-copy", "build-en"])
        self.assertEqual(steps["stage-english"]["deps"], ["english-copy-build"])
        self.assertEqual(steps["release-sums-check"]["deps"], ["build-zh", "build-en"])
        self.assertEqual(steps["release-sums-check"]["kind"], "internal")
        snapshot_enabled = os.environ.get("FSX_NO_SNAPSHOT") != "1"
        w10_full_cases = (
            "test_fsx_r9.FSXR9FullTests.test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame",
            "test_fsx_r9.FSXR9FullTests.test_101_w10_cold_page_flip_presents_complete_frame_after_swap",
            "test_fsx_r9.FSXR9FullTests.test_102_w10_full_swap_pending_back_and_forth_pages_are_atomic",
            "test_fsx_r9.FSXR9FullTests.test_103_w10_fb1_not_borrowed_when_swap_is_not_ready",
            "test_fsx_r9.FSXR9FullTests.test_104_w10_fb1_not_borrowed_during_async_restore",
        )
        self.assertEqual(steps["build-w10-full-zh"]["deps"], ["prepare-w10-full-copy"])
        self.assertEqual(steps["build-w10-full-zh"]["env"], {"FSX_SWAP_LEAN": "0"})
        for case in w10_full_cases:
            w10_task = steps[f"test-platform::{case}"]
            self.assertEqual(w10_task["deps"], ["build-w10-full-zh"])
            self.assertEqual(w10_task["workspace"], "w10-full")
            self.assertEqual(w10_task["env"], {"FSX_SWAP_LEAN": "0"})
        self.assertNotIn("platform", steps)
        self.assertNotIn("apps", steps)
        self.assertNotIn("english-smoke", steps)

        import run_tests
        platform_task = next(name for name in steps if name.startswith("test-platform::"))
        platform_case = steps[platform_task]["case"]
        self.assertEqual(steps[platform_task]["kind"], "test-case")
        self.assertEqual(steps[platform_task]["slots"], 1)
        self.assertEqual(steps[platform_task]["deps"][:2], ["build-zh", "build-en"])
        self.assertEqual("snapshot-warmup" in steps[platform_task]["deps"],
                         snapshot_enabled and platform_case in run_tests.SNAPSHOT_SAFE_CASES)
        app_task = next(name for name in steps if name.startswith("test-apps::"))
        app_case = steps[app_task]["case"]
        self.assertEqual(steps[app_task]["deps"][:2], ["build-zh", "build-en"])
        self.assertEqual("snapshot-warmup" in steps[app_task]["deps"],
                         snapshot_enabled and app_case in run_tests.SNAPSHOT_SAFE_CASES)
        self.assertEqual(steps["english-copy-build"]["deps"], ["prepare-en-copy", "build-en"])
        smoke_task = next(name for name in steps if name.startswith("test-smoke::"))
        smoke_case = steps[smoke_task]["case"]
        self.assertEqual(steps[smoke_task]["deps"][0], "stage-english")
        self.assertEqual("snapshot-warmup-english" in steps[smoke_task]["deps"],
                         snapshot_enabled and smoke_case in run_tests.SNAPSHOT_SAFE_CASES)
        self.assertEqual(steps[smoke_task]["slots"], 1)

        full_cases = run_tests._collect_full_cases(Path(pipeline.__file__).parent)
        harness_cases = run_tests._quick_harness_cases(full_cases)
        self.assertTrue(harness_cases)
        self.assertEqual(harness_cases, [case for case in full_cases
                                         if case.startswith("test_verify_pipeline.")])
        self.assertTrue(all(run_tests._tier_for_case(case)[0] == "platform"
                            for case in harness_cases))
        self.assertTrue(all(not run_tests._cache_eligible(case, "quick")
                            and run_tests._cache_eligible(case, "full")
                            for case in harness_cases))

    def test_every_mutation_target_is_scheduled(self):
        import ast
        tree = ast.parse((Path(pipeline.__file__).parent / "mutation_checks.py").read_text())
        table = next(n for n in tree.body if isinstance(n, ast.Assign)
                     and getattr(n.targets[0], "id", "") == "TARGETS")
        names = set(ast.literal_eval(table.value))
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        self.assertEqual({k[len("mutation-"):] for k in steps if k.startswith("mutation-")}, names)
        mutation_steps = [step for name, step in steps.items() if name.startswith("mutation-")]
        result_paths = [Path(step["mutation_result_file"]) for step in mutation_steps]
        self.assertEqual(len(result_paths), len(set(result_paths)))
        self.assertTrue(all(path.parent == Path("tmp/pipeline") for path in result_paths))
        self.assertGreaterEqual(len(names), 9)

    def test_full_suite_duplicates_are_not_scheduled_as_extra_steps(self):
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        names = " ".join(steps)
        self.assertNotIn("test-v3", names)
        self.assertNotIn("test-font", names)
        self.assertNotIn("test-probe-offline", names)
        # PROBE Unicorn checks run inside full (test_probe_unicorn_suite).
        self.assertNotIn("probe-unicorn", steps)
        self.assertEqual(sum(name.startswith("mutation-") for name in steps), len(pipeline.MUTATIONS))
        for name, step in steps.items():
            if name.startswith("mutation-"):
                self.assertEqual(step["deps"], ["build-zh", "build-en"])
                self.assertEqual(step["env"], {"FSX_BUILD_CCACHE": "1"})

    def test_default_memory_reserve_and_job_limit(self):
        self.assertEqual(pipeline.DEFAULT_MEM_RESERVE_GB, 4.0)
        state = Path(__file__).resolve().parent.parent / "tmp" / "never-written-state.json"
        # Argument validation must fail before any step starts.
        with self.assertRaises(ValueError):
            pipeline.run_pipeline(state, 0)
        with self.assertRaises(ValueError):
            pipeline.run_pipeline(state, 1, mem_reserve_gb=-1)
        self.assertFalse(state.exists())

    def test_sfl_transform_matches_legacy_and_rebuilds_corrupt_cache(self):
        tools_dir = Path(pipeline.__file__).resolve().parent.parent / "tools"
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import sfl_tool

        data = bytes(range(256)) * 64
        expected = {}
        for encode in (False, True):
            sign = 1 if encode else -1
            expected[encode] = bytes(
                (value + sign * sfl_tool.KEY[index % len(sfl_tool.KEY)]) & 0xFF
                for index, value in enumerate(data)
            )
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
            with patch.dict(os.environ, {"FSX_SFL_CACHE_DIR": scratch}):
                self.assertEqual(sfl_tool.transform(data), expected[False])
                self.assertEqual(sfl_tool.transform(data, encode=True), expected[True])
                cache_path = sfl_tool._cache_path(
                    "transform-decode", hashlib.sha256(data).hexdigest())
                with mock.patch.object(sfl_tool, "_transform_uncached",
                                       side_effect=AssertionError("cache miss")):
                    self.assertEqual(sfl_tool.transform(data), expected[False])
                damaged = bytearray(cache_path.read_bytes())
                damaged[-1] ^= 0x80
                cache_path.write_bytes(damaged)
                self.assertEqual(sfl_tool.transform(data), expected[False])
                cached = sfl_tool._read_cache("transform-decode", hashlib.sha256(data).hexdigest())
                self.assertIsNotNone(cached)
                self.assertEqual(cached[0], expected[False])

    def test_sfl_payload_cache_preserves_unpack_metadata_and_recovers(self):
        tools_dir = Path(pipeline.__file__).resolve().parent.parent / "tools"
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import sfl_tool

        first_line = b"YAESU TEST\r\n"
        middle = b" " * (512 - len(first_line) - 2) + b"\r\n"
        header = first_line + middle + b" " * 62 + b"\r\n"
        payload = bytes(range(256)) * 19
        self.assertEqual(len(header), sfl_tool.HEADER_SIZE)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
            with patch.dict(os.environ, {"FSX_SFL_CACHE_DIR": scratch}):
                packed = sfl_tool.pack_sfl(header, payload, "PC")
                decoded = sfl_tool.unpack_sfl(packed)
                self.assertEqual(decoded[0], payload)
                self.assertTrue(decoded[1]["crc_matches"])
                cache_path = sfl_tool._cache_path(
                    "payload", hashlib.sha256(packed).hexdigest())
                with mock.patch.object(sfl_tool, "transform",
                                       side_effect=AssertionError("payload cache miss")):
                    self.assertEqual(sfl_tool.unpack_sfl(packed), decoded)
                damaged = bytearray(cache_path.read_bytes())
                damaged[-1] ^= 0x01
                cache_path.write_bytes(damaged)
                self.assertEqual(sfl_tool.unpack_sfl(packed), decoded)

    def test_snapshot_cache_checks_hash_and_no_snapshot_override(self):
        import run_tests
        from v3_test_support import load_desktop_snapshot, store_desktop_snapshot
        import test_fsx_r9

        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
            key = hashlib.sha256(b"fixture and firmware key").digest()
            snapshot = (b"cpu-context", (bytes(range(32)),),
                        {"vfs": {"SWAP.BIN": b"fixture"}, "sd_dirs": {"FTX-1"}})
            with patch.dict(os.environ, {"FSX_DESKTOP_SNAPSHOT_CACHE_DIR": scratch}):
                path = store_desktop_snapshot(key, snapshot)
                self.assertEqual(load_desktop_snapshot(key), snapshot)
                damaged = bytearray(path.read_bytes())
                damaged[-1] ^= 0x01
                path.write_bytes(damaged)
                self.assertIsNone(load_desktop_snapshot(key))

        old_mode = test_fsx_r9.R9Machine._ALLOW_DESKTOP_SNAPSHOT
        try:
            with patch.dict(os.environ, {"FSX_NO_SNAPSHOT": "1"}):
                run_tests._set_snapshot_test(
                    "test_fsx_r9.FSXR9FullTests.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2")
                self.assertFalse(test_fsx_r9.R9Machine._ALLOW_DESKTOP_SNAPSHOT)
        finally:
            test_fsx_r9.R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_mode

    def test_impact_map_rejects_case_lists_in_tag_definitions(self):
        import run_tests
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            impl_dir = Path(temp) / "impl"
            impl_dir.mkdir()
            impact_path = impl_dir / "test_impact.json"
            impact_path.write_text(json.dumps({
                "tags": {"desktop": {"paths": ["apps/**"]}},
                "tests": {"case.one": ["desktop"]},
            }), encoding="utf-8")
            self.assertEqual(run_tests._load_impact(impl_dir)["tests"],
                             {"case.one": ["desktop"]})
            impact_path.write_text(json.dumps({
                "tags": {"desktop": {"paths": ["apps/**"]}, "case.one": ["desktop"]},
                "tests": {"case.one": ["desktop"]},
            }), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, r"tags\.case\.one must be an object"):
                run_tests._load_impact(impl_dir)

    def test_changed_since_ignores_nested_reference_snapshot(self):
        import run_tests
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            root = Path(temp)
            baseline = root / "release-root"
            baseline.mkdir()
            (baseline / "README.md").write_text("baseline", encoding="utf-8")
            (root / "README.md").write_text("changed", encoding="utf-8")
            self.assertEqual(run_tests._compare_dirs(root, baseline), ["README.md"])

    def test_path_mapping_covers_c_changes_without_parsed_functions(self):
        import run_tests
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            root = Path(temp)
            current = root / "current"
            baseline = root / "baseline"
            (current / "impl").mkdir(parents=True)
            (baseline / "impl").mkdir(parents=True)
            contents = b"void registered(void) {}\n"
            (current / "impl" / "fsx_shell.c").write_bytes(contents)
            (baseline / "impl" / "fsx_shell.c").write_bytes(contents.replace(b"\n", b"\r\n"))
            (current / "impl" / "fsx_tx.c").write_text(
                "static int mode = 2;\nvoid registered(void) {}\n", encoding="utf-8")
            (baseline / "impl" / "fsx_tx.c").write_text(
                "static int mode = 1;\nvoid registered(void) {}\n", encoding="utf-8")
            impact = {
                "tags": {"fs-handles": {
                    "paths": ["impl/fsx_shell.c", "impl/fsx_tx.c"]}},
                "tests": {"case.one": ["fs-handles"]},
            }
            plan = run_tests._plan_impact(
                current / "impl", baseline, impact, ["case.one"])
            self.assertFalse(plan["fallback_full"])
            self.assertEqual(plan["changed_functions"]["impl/fsx_shell.c"], [])
            self.assertEqual(plan["changed_functions"]["impl/fsx_tx.c"], [])
            self.assertEqual(plan["selected_cases"], ["case.one"])

    def test_affected_mapping_covers_cases_and_filters_pipeline_work(self):
        import run_tests
        impl_dir = Path(pipeline.__file__).resolve().parent
        full_cases = run_tests._collect_full_cases(impl_dir)
        impact = run_tests._load_impact(impl_dir)
        mapped_cases = set(impact["tests"]) | set(impact["always_run_cases"])
        self.assertEqual(set(full_cases), mapped_cases)

        plan = run_tests._plan_affected_files(impl_dir, ["tools/sfl_tool.py"],
                                              impact, full_cases)
        self.assertFalse(plan["fallback_full"])
        self.assertIn(
            "test_fsx_r9.FSXR9FullTests.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2",
            plan["affected_cases"],
        )
        self.assertLess(len(plan["selected_cases"]), len(full_cases))
        for changed in (
                "impl/contract_checks/verify_06_version_v20.py",
                "impl/fsx_tx.c",
                "impl/fsx_shell.c",
                "tools/build_release.py",
                "release/en/FTX-1/APP/UI/BUILD.ID",
                "tools/selftest/fsx_selftest.py",
                "tools/check_release_file_list.py"):
            mapped = run_tests._plan_affected_files(impl_dir, [changed], impact, full_cases)
            self.assertFalse(mapped["fallback_full"], changed)
            self.assertTrue(mapped["selected_cases"], changed)
        unknown = run_tests._plan_affected_files(impl_dir, ["unmapped/new_file.c"],
                                                 impact, full_cases)
        self.assertTrue(unknown["fallback_full"])
        self.assertEqual(unknown["selected_cases"], full_cases)

        selected = set(plan["selected_cases"])
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"),
                                    selected, include_audits=False)
        scheduled_cases = {step["case"] for step in steps.values()
                           if step.get("kind") == "test-case"}
        self.assertTrue(scheduled_cases)
        self.assertTrue(scheduled_cases <= selected)
        from mutation_checks import TARGETS
        scheduled_mutations = {name[len("mutation-"):]
                               for name in steps if name.startswith("mutation-")}
        expected_mutations = {name for name, target in TARGETS.items()
                              if target[0] in selected}
        self.assertEqual(scheduled_mutations, expected_mutations)

    def test_test_fingerprints_include_sfl_and_snapshot_support(self):
        import run_tests

        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as scratch:
            root = Path(scratch)
            impl_dir = root / "impl"
            tools_dir = root / "tools"
            impl_dir.mkdir()
            tools_dir.mkdir()
            (impl_dir / "test_verify_pipeline.py").write_text("test source", encoding="utf-8")
            sfl_tool = tools_dir / "sfl_tool.py"
            support = impl_dir / "v3_test_support.py"
            sfl_tool.write_text("sfl one", encoding="utf-8")
            case = "test_verify_pipeline.PipelineDefinitionTests.test_fingerprint_probe"
            first = run_tests._fingerprints(impl_dir, [case])[case]
            sfl_tool.write_text("sfl two", encoding="utf-8")
            second = run_tests._fingerprints(impl_dir, [case])[case]
            support.write_text("support", encoding="utf-8")
            third = run_tests._fingerprints(impl_dir, [case])[case]
        self.assertNotEqual(first, second)
        self.assertNotEqual(second, third)


class UnifiedSchedulerTests(unittest.TestCase):
    def test_missing_worker_result_is_recorded_as_crash(self):
        self.assertEqual(
            pipeline._worker_result_or_crash(None, "test_example.TestCase.test_case"),
            {"case": "test_example.TestCase.test_case", "status": "crash",
             "test_s": None, "peak_rss_kb": None},
        )

    def test_dependencies_wait_for_success_and_block_descendants(self):
        rows = [
            ("prepare", (), 1, 1, 30),
            ("run", ("prepare",), 1, 1, 20),
            ("publish", ("run",), 1, 1, 10),
        ]
        steps, status = _scheduler_fixture(rows)
        self.assertEqual(
            pipeline._ready_tasks(steps, status), ["prepare"],
            "a task must wait until every dependency succeeds",
        )

        status["prepare"]["status"] = "failed"
        self.assertTrue(pipeline._block_failed_dependencies(steps, status))
        self.assertEqual(status["run"]["status"], "blocked")
        self.assertEqual(status["publish"]["status"], "blocked")
        self.assertEqual(pipeline._ready_tasks(steps, status), [])

    def test_ready_tasks_start_by_historical_duration_descending(self):
        rows = [
            ("short", (), 1, 1, 5),
            ("long", (), 1, 1, 120),
            ("middle", (), 1, 1, 40),
        ]
        steps, status = _scheduler_fixture(rows)
        self.assertEqual(
            pipeline._ready_tasks(steps, status), ["long", "middle", "short"],
            "ready tasks must use historical longest-processing-time order",
        )

    def test_priority_warmup_runs_before_long_unrelated_tasks(self):
        rows = [
            ("long-test", (), 1, 1, 120),
            ("snapshot-warmup", (), 1, 1, 15),
        ]
        steps, status = _scheduler_fixture(rows)
        steps["snapshot-warmup"]["priority"] = 100
        self.assertEqual(pipeline._ready_tasks(steps, status),
                         ["snapshot-warmup", "long-test"])

    def test_multi_slot_task_is_not_bypassed_by_single_slot_tasks(self):
        rows = [
            ("wide", (), 2, 1, 100),
            ("small-a", (), 1, 1, 50),
            ("small-b", (), 1, 1, 40),
            ("occupied", (), 1, 1, 1),
        ]
        steps, status = _scheduler_fixture(rows)
        status["occupied"]["status"] = "running"
        active = {"occupied": {"slot": 0}}
        choice = pipeline._next_ready_task(
            steps, status, active, [1], 1, 2, 0, lambda: 100, lambda spec: spec["rss_kib"], 0,
        )
        self.assertIsNone(choice)

        status["occupied"]["status"] = "success"
        choice = pipeline._next_ready_task(
            steps, status, {}, [0, 1], 0, 2, 0, lambda: 100, lambda spec: spec["rss_kib"], 0,
        )
        self.assertEqual(choice[0], "wide")

    def test_heavy_tasks_are_limited_to_two(self):
        # The production cap is 20 (2026-12-17); exercise the gate with a cap of 2.
        self.assertGreaterEqual(pipeline.MAX_CONCURRENT_HEAVY_TASKS, 16)
        patcher = mock.patch.object(pipeline, "MAX_CONCURRENT_HEAVY_TASKS", 2)
        patcher.start()
        self.addCleanup(patcher.stop)
        rows = [
            ("heavy-a", (), 1, 1, 120),
            ("heavy-b", (), 1, 1, 110),
            ("heavy-c", (), 1, 1, 100),
            ("light", (), 1, 1, 5),
        ]
        steps, status = _scheduler_fixture(rows)
        for name in ("heavy-a", "heavy-b", "heavy-c"):
            steps[name]["kind"] = "test-case"
        steps["light"]["kind"] = "internal"
        status["heavy-a"]["status"] = "running"
        status["heavy-b"]["status"] = "running"
        active = {"heavy-a": {}, "heavy-b": {}}

        choice = pipeline._next_ready_task(
            steps, status, active, [2, 3], 2, 4, 0,
            lambda: 100, lambda spec: spec["rss_kib"], 0,
        )
        self.assertEqual(choice[0], "light")
        status["light"]["status"] = "running"
        active["light"] = {}

        self.assertIsNone(pipeline._next_ready_task(
            steps, status, active, [3], 3, 4, 0,
            lambda: 100, lambda spec: spec["rss_kib"], 0,
        ))

        status["heavy-a"]["status"] = "success"
        active.pop("heavy-a")
        choice = pipeline._next_ready_task(
            steps, status, active, [0, 3], 2, 4, 0,
            lambda: 100, lambda spec: spec["rss_kib"], 0,
        )
        self.assertEqual(choice[0], "heavy-c")

    def test_fake_executor_never_exceeds_the_planned_concurrency(self):
        rows = [
            ("task-a", (), 1, 1, 90),
            ("task-b", (), 1, 1, 80),
            ("task-c", (), 1, 1, 70),
        ]
        steps, status = _scheduler_fixture(rows)
        jobs = 2
        free_slots = [0, 1]
        active = {}
        active_slots = 0
        started = []
        while True:
            choice = pipeline._next_ready_task(
                steps, status, active, free_slots, active_slots, jobs, 0,
                lambda: 100, lambda spec: spec["rss_kib"], 0,
            )
            if choice is None:
                break
            name, _available, _rss = choice
            started.append(name)  # fake executor records launches without running simulations
            status[name]["status"] = "running"
            active[name] = {"slot": free_slots.pop(0)}
            active_slots += int(steps[name]["slots"])
            self.assertLessEqual(active_slots, jobs)
        self.assertEqual(started, ["task-a", "task-b"])

    def test_memory_gate_pauses_start_until_reserve_and_rss_fit(self):
        rows = [("large", (), 1, 40, 30)]
        steps, status = _scheduler_fixture(rows)
        available = {"kib": 119}
        samples = []
        get_memory = lambda: available["kib"]
        self.assertIsNone(pipeline._next_ready_task(
            steps, status, {}, [0], 0, 1, 100, get_memory,
            lambda spec: spec["rss_kib"], 20, samples.append,
        ))
        self.assertEqual(samples, [119])
        self.assertEqual(status["large"]["status"], "pending")

        available["kib"] = 140
        choice = pipeline._next_ready_task(
            steps, status, {}, [0], 0, 1, 100, get_memory,
            lambda spec: spec["rss_kib"], 20, samples.append,
        )
        self.assertEqual(choice, ("large", 140, 40))
        self.assertEqual(samples, [119, 140])


class ResourcePlanningTests(unittest.TestCase):
    def _plan(self, *, cpus, busy_cores, total_gb, available_gb, quota=None,
              reserve_env=None):
        env = {}
        if reserve_env is not None:
            env["FSX_TEST_MEM_RESERVE_GB"] = str(reserve_env)
        with patch.dict(os.environ, env, clear=True):
            with patch.object(resources, "_read_meminfo", return_value=(
                    int(total_gb * resources.GIB / resources.KIB),
                    int(available_gb * resources.GIB / resources.KIB))):
                with patch.object(resources, "_cgroup_memory", return_value=(None, None)):
                    with patch.object(resources, "_cgroup_cpu_quota", return_value=quota):
                        with patch.object(resources, "_other_busy_cores", return_value=busy_cores):
                            with patch.object(resources.os, "sched_getaffinity",
                                              return_value=set(range(cpus))):
                                return resources.detect_resource_plan(
                                    stats_path=Path("missing-test-stats.json"),
                                    sample_seconds=0,
                                    default_worker_rss_kib=1024 * 1024,
                                )

    def test_zero_cpu_quota_keeps_jobs_at_one(self):
        plan = self._plan(cpus=8, busy_cores=0, total_gb=16, available_gb=16, quota=0)
        self.assertEqual(plan.idle_cpus, 1)
        self.assertEqual(plan.jobs, 1)

    def test_all_cores_busy_keeps_jobs_at_one(self):
        plan = self._plan(cpus=8, busy_cores=8, total_gb=16, available_gb=16)
        self.assertEqual(plan.idle_cpus, 1)
        self.assertEqual(plan.jobs, 1)

    def test_jobs_stay_at_least_one_when_memory_is_below_reserve(self):
        plan = self._plan(cpus=8, busy_cores=0, total_gb=16, available_gb=3)
        self.assertEqual(
            plan.memory_jobs, 1,
            "jobs must stay clamped to one below the memory reserve",
        )
        self.assertEqual(plan.jobs, 1)

    def test_eight_cpus_and_sixteen_gib_default_reserve_plan_seven_jobs(self):
        plan = self._plan(cpus=8, busy_cores=1, total_gb=16, available_gb=16)
        self.assertEqual(plan.reserve_kib, 4 * 1024 * 1024)
        self.assertEqual(plan.jobs, 7)

    def test_step_rss_estimate_uses_history_then_case_then_one_gib_fallback(self):
        stats = {"case.a": {"peak_rss_kb": 200_000}}
        self.assertEqual(
            resources.step_rss_estimate_kib({"historical_rss_kb": 300_000}, stats),
            450_000,
        )
        self.assertEqual(resources.step_rss_estimate_kib({"case": "case.a"}, stats),
                         300_000)
        self.assertEqual(
            resources.step_rss_estimate_kib({"kind": "mutation", "estimate_case": "case.a"}, stats),
            1024 * 1024,
        )
        self.assertEqual(resources.step_rss_estimate_kib({}, stats), 1024 * 1024)

    def test_p95_planning_uses_fifty_percent_margin_and_twenty_gib_reserve(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "stats.json"
            rows = {f"case.{index}": {"peak_rss_kb": index * 100}
                    for index in range(1, 21)}
            path.write_text(json.dumps({"cases": rows}), encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with patch.object(resources, "_read_meminfo", return_value=(
                        64 * resources.GIB // resources.KIB,
                        28 * resources.GIB // resources.KIB)):
                    with patch.object(resources, "_cgroup_memory", return_value=(None, None)):
                        with patch.object(resources, "_cgroup_cpu_quota", return_value=None):
                            with patch.object(resources, "_other_busy_cores", return_value=0):
                                with patch.object(resources.os, "sched_getaffinity",
                                                  return_value=set(range(32))):
                                    plan = resources.detect_resource_plan(
                                        stats_path=path, workload_cases=rows,
                                        mem_reserve_gb=20, sample_seconds=0,
                                    )
        self.assertEqual(plan.rss_history_samples, 20)
        self.assertEqual(plan.rss_p95_kib, 1900)
        self.assertEqual(plan.estimated_worker_rss_kib, 2850)
        self.assertEqual(plan.reserve_kib, 20 * resources.GIB // resources.KIB)

    def test_unknown_rss_history_falls_back_to_one_gib(self):
        plan = self._plan(cpus=32, busy_cores=0, total_gb=64, available_gb=28,
                          reserve_env=20)
        self.assertEqual(plan.rss_history_samples, 0)
        self.assertEqual(plan.estimated_worker_rss_kib, 1024 * 1024)
        self.assertEqual(plan.reserve_kib, 20 * 1024 * 1024)

    def test_process_tree_rss_sampler_reads_current_process(self):
        self.assertGreater(pipeline._process_tree_rss_kib(os.getpid()), 0)

    def test_pipeline_state_rss_reader_uses_observed_step_peaks(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.json"
            path.write_text(json.dumps({
                "steps": {"mutation-a": {"observed_peak_rss_kb": 123_456}},
                "case_results": {"test-a": {"peak_rss_kb": 234_567}},
            }), encoding="utf-8")
            self.assertEqual(resources.read_state_rss_kib([path]), [123_456, 234_567])


class ManifestValidationTests(unittest.TestCase):
    def _manifest(self):
        return {
            "schema": "fsx-r13-display-v1", "language": "zh", "variant": "FSX-R13c-ZH",
            "writes": [{"addr": "0x60500000", "size": 16, "purpose": "registered"}],
            "exact_diff_vs_v2_dev": [{"start": "0x60500002", "end_exclusive": "0x60500004", "size": 2}],
            "protected_regions": [{"unchanged": True} for _ in range(6)],
            "output": {"crc_matches": True, "sfl_sha256": "abc"},
            "sd_payloads": {"APP/UI/BUILD.ID": {"contains_sfl_sha256": "abc"}},
        }

    def test_valid_manifest_reports_lowest_diff_and_hash_consistency(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "manifest.json"
            path.write_text(json.dumps(self._manifest()), encoding="utf-8")
            result = pipeline.validate_manifest(path)
        self.assertEqual(result["lowest_diff_address"], "0x60500002")
        self.assertTrue(result["build_id_matches_sfl"])
        self.assertEqual(result["protected_region_count"], 6)

    def test_manifest_rejects_unregistered_or_factory_image_diff(self):
        for diff in (
            {"start": "0x60500020", "end_exclusive": "0x60500022", "size": 2},
            {"start": "0x6052C66A", "end_exclusive": "0x6052C66C", "size": 2},
        ):
            with self.subTest(diff=diff), tempfile.TemporaryDirectory() as temp:
                data = self._manifest()
                data["exact_diff_vs_v2_dev"] = [diff]
                path = Path(temp) / "manifest.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    pipeline.validate_manifest(path)

    def test_manifest_requires_exactly_six_unchanged_protections(self):
        with tempfile.TemporaryDirectory() as temp:
            data = self._manifest()
            data["protected_regions"] = data["protected_regions"][:5]
            path = Path(temp) / "manifest.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                pipeline.validate_manifest(path)


class ReleaseSumsValidationTests(unittest.TestCase):
    def _write_release(self, root: Path) -> tuple[Path, Path]:
        release = root / "release"
        files = {
            "en/FTX-1/FTX-1_MAIN_V0113.SFL": b"english main",
            "zh/FTX-1/FTX-1_DISPLAY_V0110.SFL": b"chinese display",
        }
        rows = []
        for relative, contents in files.items():
            path = release / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
            rows.append(f"{hashlib.sha256(contents).hexdigest()}  release/{relative}")
        sums_path = release / "SHA256SUMS.txt"
        sums_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return release, sums_path

    def test_release_sums_cover_exact_file_list_and_hashes(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            release, _sums_path = self._write_release(Path(temp))
            result = pipeline.validate_release_sha256sums(release)
        self.assertEqual(result["file_count"], 2)
        self.assertTrue(result["path"].endswith("SHA256SUMS.txt"))

    def test_release_sums_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            release, sums_path = self._write_release(Path(temp))
            lines = sums_path.read_text(encoding="utf-8").splitlines()
            digest = lines[0][:64]
            bad_digest = ("0" if digest[0] != "0" else "1") + digest[1:]
            lines[0] = bad_digest + lines[0][64:]
            sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                pipeline.validate_release_sha256sums(release)

    def test_release_sums_reject_unlisted_release_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            release, _sums_path = self._write_release(Path(temp))
            (release / "unlisted.bin").write_bytes(b"not in the manifest")
            with self.assertRaisesRegex(ValueError, "file list mismatch"):
                pipeline.validate_release_sha256sums(release)

    def test_release_file_list_generation_and_validation(self):
        tools_dir = str(Path(pipeline.__file__).resolve().parents[1] / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from check_release_file_list import (
            validate_release_file_list, write_release_file_list,
        )

        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            root = Path(temp)
            release_root = root / "release-root"
            release_root.mkdir()
            (release_root / "RELEASE-FILE-LIST.txt").write_text(
                "FSX v3 release package files (paths relative to this directory):\\n",
                encoding="utf-8",
            )
            (release_root / "README.md").write_text("fixture", encoding="utf-8")
            result = write_release_file_list(root)
            self.assertEqual(result["files"], 2)
            self.assertEqual(validate_release_file_list(root)["files"], 2)

            (release_root / "unlisted.txt").write_text("extra", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "present but unlisted"):
                validate_release_file_list(root)
            (release_root / "unlisted.txt").unlink()
            (release_root / "README.md").unlink()
            with self.assertRaisesRegex(ValueError, "listed but missing"):
                validate_release_file_list(root)

    def test_build_release_hash_locks_reject_one_character_change(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as temp:
            root = Path(temp)
            release = root / "release"
            mapping = {
                "ZH_MAIN_RELEASE_SHA256": "zh/FTX-1/FTX-1_MAIN_V0113.SFL",
                "ZH_DISPLAY_RELEASE_SHA256": "zh/FTX-1/FTX-1_DISPLAY_V0110.SFL",
                "EN_MAIN_RELEASE_SHA256": "en/FTX-1/FTX-1_MAIN_V0113.SFL",
                "EN_DISPLAY_RELEASE_SHA256": "en/FTX-1/FTX-1_DISPLAY_V0110.SFL",
            }
            locks = {}
            for index, (name, relative) in enumerate(mapping.items()):
                path = release / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(f"SFL fixture {index}".encode("ascii"))
                locks[name] = hashlib.sha256(path.read_bytes()).hexdigest()

            build_release = root / "build_release.py"
            source = "\n".join(f'{name} = "{digest}"'
                                for name, digest in locks.items()) + "\n"
            build_release.write_text(source, encoding="utf-8")
            result = pipeline.validate_build_release_sha256_locks(release, build_release)
            self.assertEqual(result["checked_file_count"], 4)

            first_name = next(iter(mapping))
            first_hash = locks[first_name]
            wrong_hash = ("0" if first_hash[0] != "0" else "1") + first_hash[1:]
            build_release.write_text(source.replace(first_hash, wrong_hash, 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 lock mismatch"):
                pipeline.validate_build_release_sha256_locks(release, build_release)


if __name__ == "__main__":
    unittest.main()
