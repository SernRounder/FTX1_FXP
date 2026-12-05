#!/usr/bin/env python3
"""mic-func-no-longpress 的静态自检。"""
import json, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parents[1]
SPEC = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))

class TestRecipe(unittest.TestCase):
    def test_identity(self):
        self.assertEqual((SPEC["id"], SPEC["module"], SPEC["version"]),
                         (HERE.name, "MAIN", "V0113"))
        self.assertEqual(SPEC["status"], "device-verified")
        self.assertIn("mic-func-cjk", SPEC["requires"])
        self.assertEqual(SPEC["writes"], [])
        self.assertIn("{SFL}", SPEC["build"])
        self.assertIn("{OUT}", SPEC["build"])

if __name__ == "__main__":
    unittest.main()
