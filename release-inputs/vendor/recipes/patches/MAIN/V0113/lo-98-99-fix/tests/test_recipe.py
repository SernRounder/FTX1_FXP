#!/usr/bin/env python3
"""本配方自检：patch.json 与 writes.json 一致；在官方 SFL 上构建后只声明字节变化。"""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = next(p for p in HERE.parents if (p / "tools" / "sfl_tool.py").exists())
sys.path.insert(0, str(ROOT / "tools"))
import sfl_tool  # noqa: E402

SPEC = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))
WRITES = json.loads((HERE / "src" / "writes.json").read_text(encoding="utf-8"))
SFL = ROOT / "origin/firmware/FTX-1_ENG_Firmware_Update_202609/FTX-1_MAIN_V0113.SFL"

_spec = importlib.util.spec_from_file_location("main_bytes", HERE / "src" / "main_bytes.py")
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)


class TestRecipe(unittest.TestCase):
    def test_hashes_match_writes(self):
        declared = {w["addr"]: w for w in SPEC["writes"]}
        self.assertEqual(len(declared), len(WRITES))
        for w in WRITES:
            d = declared[w["addr"].lower()]
            self.assertEqual(d["size"], len(bytes.fromhex(w["orig"])))
            self.assertEqual(d["orig_sha256"], hashlib.sha256(bytes.fromhex(w["orig"])).hexdigest())
            self.assertEqual(d["new_sha256"], hashlib.sha256(bytes.fromhex(w["new"])).hexdigest())

    @unittest.skipUnless(SFL.exists(), "官方 MAIN SFL 不在本机")
    def test_build_only_declared_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            subprocess.run([sys.executable, "-I", str(HERE / "src" / "main_bytes.py"),
                            "--sfl", str(SFL), "--out", str(out)], check=True,
                           stdout=subprocess.DEVNULL)
            a, _ = sfl_tool.unpack_sfl(SFL.read_bytes())
            b, info = sfl_tool.unpack_sfl((out / "FTX-1_MAIN_V0113.SFL").read_bytes())
            self.assertTrue(info["crc_matches"])
            self.assertEqual(len(a), len(b))
            sys.path.insert(0, str(ROOT / "tools"))
            import flatten
            base, fa = flatten.srec_to_flat(a)
            _, fb = flatten.srec_to_flat(b)
            diffs = [i for i in range(len(fa)) if fa[i] != fb[i]]
            expected = []
            for w in WRITES:
                o, n = bytes.fromhex(w["orig"]), bytes.fromhex(w["new"])
                start = int(w["addr"], 16) - base
                expected += [start + k for k in range(len(o)) if o[k] != n[k]]
            self.assertEqual(diffs, sorted(expected))
            for w in SPEC["writes"]:
                off = int(w["addr"], 16) - base
                self.assertEqual(hashlib.sha256(fb[off:off + w["size"]]).hexdigest(), w["new_sha256"])


def _flip(payload: bytes, addr: int) -> bytes:
    """把 addr 处的一个数据字节取反，返回新的 S-Record 文本。"""
    sys.path.insert(0, str(ROOT / "tools"))
    import flatten
    base, img = flatten.srec_to_flat(payload)
    cur = img[addr - base]
    return mb.patch_payload(payload, addr, bytes([cur]), bytes([cur ^ 0xFF]))


class TestStacking(unittest.TestCase):
    """叠在其它配方输出上时只校验写入点原字节。"""

    @unittest.skipUnless(SFL.exists(), "官方 MAIN SFL 不在本机")
    def test_builds_on_non_official_input(self):
        raw = SFL.read_bytes()
        payload, _ = sfl_tool.unpack_sfl(raw)
        modified = _flip(payload, 0xFFE80010)           # 写入点之外的字节
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "input.SFL"
            src.write_bytes(sfl_tool.pack_sfl(raw[:sfl_tool.HEADER_SIZE], modified, "MC"))
            out = Path(tmp) / "out"
            r = subprocess.run([sys.executable, "-I", str(HERE / "src" / "main_bytes.py"),
                                "--sfl", str(src), "--out", str(out)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            _, info = sfl_tool.unpack_sfl((out / "FTX-1_MAIN_V0113.SFL").read_bytes())
            self.assertTrue(info["crc_matches"])

    @unittest.skipUnless(SFL.exists(), "官方 MAIN SFL 不在本机")
    def test_rejects_changed_write_point(self):
        raw = SFL.read_bytes()
        payload, _ = sfl_tool.unpack_sfl(raw)
        modified = _flip(payload, int(SPEC["writes"][0]["addr"], 16))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "input.SFL"
            src.write_bytes(sfl_tool.pack_sfl(raw[:sfl_tool.HEADER_SIZE], modified, "MC"))
            r = subprocess.run([sys.executable, "-I", str(HERE / "src" / "main_bytes.py"),
                                "--sfl", str(src), "--out", str(Path(tmp) / "out")],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
