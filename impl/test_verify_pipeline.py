from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_pipeline as pipeline


class PipelineDefinitionTests(unittest.TestCase):
    def test_full_and_english_copy_can_overlap_with_eight_full_slots(self):
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        self.assertEqual(steps["platform"]["slots"], 8)
        self.assertEqual(steps["platform"]["argv"][steps["platform"]["argv"].index("--jobs") + 1], "8")
        self.assertEqual(steps["apps"]["slots"], 8)
        self.assertEqual(steps["apps"]["argv"][steps["apps"]["argv"].index("--jobs") + 1], "8")
        self.assertEqual(steps["english-smoke"]["slots"], 2)
        self.assertEqual(steps["english-smoke"]["argv"][steps["english-smoke"]["argv"].index("--jobs") + 1], "2")
        self.assertEqual(steps["platform"]["deps"], ["build-zh", "build-en"])
        self.assertEqual(steps["apps"]["deps"], ["build-zh", "build-en"])
        self.assertNotIn("platform", steps["english-copy-build"]["deps"])
        self.assertNotIn("apps", steps["english-copy-build"]["deps"])
        self.assertIn("prepare-en-copy", steps["english-copy-build"]["deps"])

    def test_slots_follow_jobs_without_upper_cap(self):
        for jobs, full, smoke in ((26, 24, 2), (3, 1, 2), (1, 1, 1)):
            steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"), jobs)
            self.assertEqual(steps["platform"]["slots"], full)
            self.assertEqual(steps["platform"]["argv"][steps["platform"]["argv"].index("--jobs") + 1], str(full))
            self.assertEqual(steps["apps"]["slots"], full)
            self.assertEqual(steps["apps"]["argv"][steps["apps"]["argv"].index("--jobs") + 1], str(full))
            self.assertEqual(steps["english-smoke"]["slots"], smoke)
            self.assertLessEqual(max(s["slots"] for s in steps.values()), jobs)

    def test_every_mutation_target_is_scheduled(self):
        import ast
        tree = ast.parse((Path(pipeline.__file__).parent / "mutation_checks.py").read_text())
        table = next(n for n in tree.body if isinstance(n, ast.Assign)
                     and getattr(n.targets[0], "id", "") == "TARGETS")
        names = set(ast.literal_eval(table.value))
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        self.assertEqual({k[len("mutation-"):] for k in steps if k.startswith("mutation-")}, names)
        self.assertGreaterEqual(len(names), 9)

    def test_full_suite_duplicates_are_not_scheduled_as_extra_steps(self):
        steps = pipeline._step_defs(Path("tmp/en-copy"), Path("tmp/pipeline"))
        names = " ".join(steps)
        self.assertNotIn("test-v3", names)
        self.assertNotIn("test-font", names)
        self.assertNotIn("test-probe-offline", names)
        # PROBE Unicorn checks now run inside full (test_probe_unicorn_suite).
        self.assertNotIn("probe-unicorn", steps)
        self.assertEqual(sum(name.startswith("mutation-") for name in steps), len(pipeline.MUTATIONS))
        for name, step in steps.items():
            if name.startswith("mutation-"):
                self.assertEqual(step["deps"], ["build-zh", "build-en"])

    def test_default_memory_reserve_and_job_limit(self):
        self.assertEqual(pipeline.DEFAULT_MEM_RESERVE_GB, 4.0)
        state = Path(__file__).resolve().parent.parent / "tmp" / "never-written-state.json"
        # Argument validation must fail before any step starts.
        with self.assertRaises(ValueError):
            pipeline.run_pipeline(state, 0)
        with self.assertRaises(ValueError):
            pipeline.run_pipeline(state, 1, mem_reserve_gb=-1)
        self.assertFalse(state.exists())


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


if __name__ == "__main__":
    unittest.main()
