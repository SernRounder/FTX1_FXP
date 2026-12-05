#!/usr/bin/env python3
"""menu-cjk-text 的静态自检：写入表形状与依赖。"""
import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = next(p for p in HERE.parents if (p / "patches").is_dir())
SPEC = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))


class TestPatchJson(unittest.TestCase):
    def test_identity(self):
        self.assertEqual((SPEC["id"], SPEC["module"], SPEC["version"]),
                         (HERE.name, HERE.parent.parent.name, HERE.parent.name))
        self.assertEqual(SPEC["kind"], "code")
        self.assertIn(SPEC["status"], {"offline-verified", "device-verified"})

    def test_writes_sorted_and_hashed(self):
        last = -1
        for w in SPEC["writes"]:
            addr = int(w["addr"], 16)
            self.assertGreater(addr, last)
            last = addr + w["size"] - 1
            self.assertIn(w["zone"], {"entry", "P1", "P2", "P3", "P4", "P5"})
            for key in ("orig_sha256", "new_sha256"):
                self.assertRegex(w[key], r"^[0-9a-f]{64}$")

    def test_requires_exist(self):
        for rid in SPEC["requires"] + SPEC["conflicts"]:
            self.assertTrue((ROOT / "patches" / SPEC["module"] / SPEC["version"] / rid).is_dir(), rid)

    def test_evidence_exists(self):
        for rel in SPEC["evidence"]:
            self.assertTrue((ROOT / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
