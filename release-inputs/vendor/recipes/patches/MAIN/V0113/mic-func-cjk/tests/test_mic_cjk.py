"""mic-func-cjk 的构建、字节与分派核对；需要官方 MAIN V0113 SFL（LFS）。"""
import hashlib
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[5]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(HERE.parents[1] / "src"))
import flatten  # noqa: E402
import mic_cjk  # noqa: E402
import sfl_tool  # noqa: E402

SFL = ROOT / "origin/firmware/FTX-1_ENG_Firmware_Update_202609/FTX-1_MAIN_V0113.SFL"
OBJDUMP = ROOT / "tools/bin/rx-elf-objdump"
RXAS = ROOT / "tools/bin/rx-elf-as"
HOOK_SRC = HERE.parents[1] / "src/pkey_hook.S"
BASE = mic_cjk.IMAGE_BASE


def disasm_addrs(data: bytes, addr: int) -> list[tuple[int, str]]:
    with tempfile.NamedTemporaryFile(dir=ROOT / "tmp", suffix=".bin", delete=False) as f:
        f.write(data)
        name = f.name
    try:
        out = subprocess.run([str(OBJDUMP), "-D", "-b", "binary", "-m", "rx", f"--adjust-vma={addr:#x}", name],
                             capture_output=True, text=True, check=True).stdout
    finally:
        os.unlink(name)
    rows = []
    for line in out.splitlines():
        m = re.match(r"^([0-9a-f]{8}):\t([0-9a-f ]+?)\t+(.*)$", line)
        if m:
            rows.append((int(m.group(1), 16), m.group(3).strip()))
    return rows


def disasm(data: bytes, addr: int) -> list[str]:
    return [t for _, t in disasm_addrs(data, addr)]


def assemble(src: Path) -> bytes:
    """汇编补丁源并抽出 .text 字节（复用 tx-patch 的 ELF 抽取脚本）。"""
    obj = ROOT / "tmp" / "mic-cjk-hook.o"
    bin_ = ROOT / "tmp" / "mic-cjk-hook.bin"
    subprocess.run([str(RXAS), "-mrx", str(src), "-o", str(obj)], check=True,
                   capture_output=True)
    subprocess.run([sys.executable, "-I", str(ROOT / "modules/MAIN/V0113/topics/tx-patch/scripts/extract_text.py"),
                    str(obj), str(bin_)], check=True, capture_output=True)
    return bin_.read_bytes()


class StubVM:
    """执行 C2 钩子的最小 RX 解释器。

    只实现 src/pkey_hook.S 用到的指令；遇到未实现的助记符直接抛异常，
    避免“跳过不认识的指令”让测试静默通过。条件分支方向按固件自身的既有用法
    标定（REPORT §20.2）：0x23（objdump 显示 bnc）在寄存器小于立即数时跳转。
    """

    def __init__(self, code: bytes, base: int, r0: int, r1: int, r2: int, mem: dict[int, int]):
        self.rows = disasm_addrs(code, base)
        self.index = {a: i for i, (a, _) in enumerate(self.rows)}
        self.reg = {f"r{i}": 0 for i in range(16)}
        self.reg["r0"], self.reg["r1"], self.reg["r2"] = r0, r1, r2
        self.mem = dict(mem)
        self.pc = 0
        self.cmp = None
        self.call = None
        self.returned = False

    def byte(self, a):
        return self.mem.get(a, 0)

    def word(self, a):
        return self.byte(a) | (self.byte(a + 1) << 8)

    def set_byte(self, a, v):
        self.mem[a] = v & 0xFF

    def set_word(self, a, v):
        self.set_byte(a, v)
        self.set_byte(a + 1, v >> 8)

    def run(self):
        for _ in range(500):
            addr, text = self.rows[self.pc]
            mnem, _, ops = text.partition("\t")
            ops = ops.split(",") if ops else []
            ops = [o.strip() for o in ops]
            if mnem == "sub":
                self.reg["r0"] -= int(ops[0][1:], 0)
            elif mnem == "add":
                if ops[0].startswith("#"):
                    self.reg[ops[1]] += int(ops[0][1:], 0)
                else:
                    self.reg[ops[1]] += self.reg[ops[0]]
            elif mnem in ("mov.w", "mov.b"):
                self._store(ops[0], ops[1], 2 if mnem == "mov.w" else 1)
            elif mnem in ("movu.w", "movu.b"):
                self._load(ops[0], ops[1], 2 if mnem == "movu.w" else 1)
            elif mnem == "mov.l":
                self.reg[ops[1]] = int(ops[0][1:], 0)
            elif mnem == "cmp":
                self.cmp = (self.reg[ops[1]], int(ops[0][1:], 0))
            elif mnem in ("beq.b", "bne.b", "bnc.b", "bc.b"):
                a, b = self.cmp
                take = {"beq.b": a == b, "bne.b": a != b,
                        "bnc.b": a < b, "bc.b": a >= b}[mnem]
                if take:
                    self.pc = self.index[int(ops[0], 16)]
                    continue
            elif mnem in ("bra.b", "bra.s"):
                self.pc = self.index[int(ops[0], 16)]
                continue
            elif mnem == "bsr.a":
                self.call = (int(ops[0], 16), self.reg["r1"], self.reg["r2"], self.reg["r0"])
                return self.call
            elif mnem == "rts":
                self.returned = True
                return None
            else:
                raise AssertionError(f"{addr:#x}: 解释器未实现 {text!r}")
            self.pc += 1
        raise AssertionError("钩子执行超过 500 条指令")

    def _store(self, src, dst, size):
        m = re.fullmatch(r"(\d+)\[r(\d+)\]", dst)
        a = self.reg[f"r{m.group(2)}"] + int(m.group(1))
        (self.set_word if size == 2 else self.set_byte)(a, self.reg[src])

    def _load(self, src, dst, size):
        m = re.fullmatch(r"(\d+)\[r(\d+)\]", src)
        if m:
            a = self.reg[f"r{m.group(2)}"] + int(m.group(1))
        else:
            m = re.fullmatch(r"\[r(\d+)\]", src)
            a = self.reg[f"r{m.group(1)}"]
        self.reg[dst] = (self.word(a) if size == 2 else self.byte(a))


def run_hook(code: bytes, keycode: int, flag: int, value: int):
    """P1..P4 存储字节按出厂默认 0/1/15/3 预置，只把被按下的那一项改成 value。"""
    mem = {0x4B1B: 0x00, 0x4B1C: 0x01, 0x4B1D: 0x0F, 0x4B1E: 0x03}
    if 859 <= keycode <= 862:
        mem[0x4B1B + keycode - 859] = value
    vm = StubVM(code, mic_cjk.P_HOOK, 0x2000, keycode, flag, mem)
    return vm.run(), vm


@unittest.skipUnless(SFL.exists(), "需要官方 MAIN V0113 SFL")
class TestMicCjk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / "tmp").mkdir(exist_ok=True)
        cls.raw = SFL.read_bytes()
        cls.payload, cls.info = sfl_tool.unpack_sfl(cls.raw)
        cls.base, cls.flat = flatten.srec_to_flat(cls.payload)
        cls.writes = mic_cjk.design_writes(cls.flat)
        cls.tmp = tempfile.TemporaryDirectory(dir=ROOT / "tmp")
        cls.out = mic_cjk.build(SFL, Path(cls.tmp.name))
        cls.out_raw = cls.out.read_bytes()
        cls.out_payload, cls.out_info = sfl_tool.unpack_sfl(cls.out_raw)
        cls.out_base, cls.out_flat = flatten.srec_to_flat(cls.out_payload)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def at(self, addr: int, size: int) -> bytes:
        return self.out_flat[addr - BASE:addr - BASE + size]

    def test_roundtrip_and_lengths(self):
        self.assertTrue(self.out_info["crc_matches"])
        self.assertEqual(len(self.out_payload), len(self.payload))
        self.assertEqual(mic_cjk.record_layout(self.out_payload), mic_cjk.record_layout(self.payload))
        self.assertEqual((self.out_base, len(self.out_flat)), (self.base, len(self.flat)))

    def test_diffs_only_in_declared_writes(self):
        allowed = [(w.addr - self.base, w.addr - self.base + len(w.old)) for w in self.writes]
        diffs = [i for i, (a, b) in enumerate(zip(self.flat, self.out_flat))
                 if a != b and not any(lo <= i < hi for lo, hi in allowed)]
        self.assertEqual(diffs, [])
        for w in self.writes:
            self.assertEqual(self.at(w.addr, len(w.new)), w.new)

    def test_hook_site(self):
        """唯一分派调用点 0xFFEED0DA 由 0xFFF02E41 改为 C2 钩子，仍是 4 字节 bsr.a。"""
        self.assertEqual(self.flat[mic_cjk.HOOK_SITE - BASE:mic_cjk.HOOK_SITE - BASE + 4],
                         mic_cjk.bsr_a(mic_cjk.HOOK_SITE, mic_cjk.ORIG_DISPATCH))
        self.assertEqual(self.at(mic_cjk.HOOK_SITE, 4),
                         mic_cjk.bsr_a(mic_cjk.HOOK_SITE, mic_cjk.P_HOOK))
        self.assertEqual(disasm(self.at(mic_cjk.HOOK_SITE, 4), mic_cjk.HOOK_SITE),
                         ["bsr.a\t0xfff69010"])

    def test_stub_bytes_match_source(self):
        """构建脚本里的 HOOK_BYTES 必须等于 src/pkey_hook.S 的汇编结果。"""
        self.assertEqual(assemble(HOOK_SRC), mic_cjk.HOOK_BYTES)
        self.assertEqual(len(mic_cjk.HOOK_BYTES), 90)

    def test_stub_disassembly(self):
        insns = disasm(self.at(mic_cjk.P_HOOK, len(mic_cjk.HOOK_BYTES)), mic_cjk.P_HOOK)
        self.assertEqual(insns, [
            "sub\t#8, r0", "mov.w\tr1, 4[r0]", "mov.b\tr2, 3[r0]", "movu.w\t4[r0], r1",
            "cmp\t#859, r1", "bnc.b\t0xfff6905f", "cmp\t#863, r1", "bc.b\t0xfff6905f",
            "mov.l\t#0x47c0, r14", "add\tr1, r14", "movu.b\t[r14], r1",
            "cmp\t#22, r1", "beq.b\t0xfff6903d", "cmp\t#23, r1", "beq.b\t0xfff69047",
            "cmp\t#24, r1", "beq.b\t0xfff6904e", "bra.b\t0xfff6905f",
            "movu.b\t3[r0], r2", "cmp\t#0, r2", "bne.b\t0xfff6905f", "mov.l\t#0, r1",
            "bra.b\t0xfff69058",
            "movu.b\t3[r0], r2", "cmp\t#0, r2", "bne.b\t0xfff6905f", "bra.s\t0xfff69054",
            "movu.b\t3[r0], r2", "cmp\t#1, r2", "bne.b\t0xfff6905f", "mov.l\t#1, r1",
            "bra.b\t0xfff69058",
            "add\t#8, r0", "bsr.a\t0xffefdf89", "rts",
            "movu.w\t4[r0], r1", "movu.b\t3[r0], r2", "add\t#8, r0", "bsr.a\t0xfff02e41", "rts",
        ])

    def test_stub_decision_table(self):
        """对 835..863 全部键码 × 值 0..25 × 点按/长按 执行钩子，核对分流。"""
        code = self.at(mic_cjk.P_HOOK, len(mic_cjk.HOOK_BYTES))
        for keycode in range(835, 864):
            for flag in (0, 1):
                for value in range(0, 26):
                    call, _ = run_hook(code, keycode, flag, value)
                    self.assertIsNotNone(call, f"code={keycode} flag={flag} value={value} 未返回")
                    target, r1, r2, r0 = call
                    self.assertEqual(r0, 0x2000, "钩子必须原样交还 r0")
                    want = "orig"
                    if 859 <= keycode <= 862 and value in (22, 23, 24):
                        want = {(22, 0): 0, (23, 0): 1, (24, 1): 1}.get((value, flag), "orig")
                    if want == "orig":
                        self.assertEqual((target, r1, r2), (mic_cjk.ORIG_DISPATCH, keycode, flag),
                                         f"code={keycode} flag={flag} value={value} 应原样回调")
                    else:
                        self.assertEqual((target, r1), (mic_cjk.FUNC_ENTRY, want),
                                         f"code={keycode} flag={flag} value={value} 应调 FUNC")
        # MIC UP/DOWN 与 P1..P4 共用分派函数，但码不在 859..862，永远原样回调
        for keycode in (840, 846):
            for flag in (0, 1):
                call, _ = run_hook(code, keycode, flag, 24)
                self.assertEqual(call[:3], (mic_cjk.ORIG_DISPATCH, keycode, flag))

    def test_stub_mutation_detected(self):
        """把 859 的下界判断由 bltu(0x23) 翻成 bgeu(0x22)，判定表测试必须失败。"""
        code = bytearray(self.at(mic_cjk.P_HOOK, len(mic_cjk.HOOK_BYTES)))
        self.assertEqual(code[0x0C:0x0E], bytes.fromhex("2343"))
        code[0x0C] = 0x22
        call, _ = run_hook(bytes(code), 859, 0, 22)
        self.assertEqual(call[:3], (mic_cjk.ORIG_DISPATCH, 859, 0))

    def value_to_code(self, v: int) -> int:
        """按 0xFFF040A2 的真实字节求一个存储值的返回键码（不调用、不桩原函数）。"""
        f = 0xFFF040A2 - BASE
        self.assertEqual(self.flat[f + 6:f + 9], bytes.fromhex("755115"))    # cmp #21, r1
        self.assertEqual(self.flat[f + 9:f + 11], bytes.fromhex("2505"))     # bleu → 0xFFF040B0
        if v > 21:
            self.assertEqual(self.flat[f + 11:f + 14], bytes.fromhex("38ab00"))  # bra.w 0xFFF04158
            self.assertEqual(self.flat[0xFFF04158 - BASE:0xFFF0415D - BASE],
                             bytes.fromhex("f90901ffff"))                    # mov.w #0xFFFF, 2[r0]
            return 0xFFFF
        table, jump = 0xFFE9D2BC, 0xFFF040B9
        off = struct.unpack("<h", self.flat[table - BASE + 2 * v:table - BASE + 2 * v + 2])[0]
        body = self.flat[jump + off - BASE:jump + off - BASE + 5]
        self.assertEqual(body[:3], bytes.fromhex("f90901"))                  # mov.w #code, 2[r0]
        return struct.unpack("<H", body[3:5])[0]

    def test_value_to_code_table(self):
        """值 0..24 的返回键码；22..24 返回 0xFFFF，这就是旧补丁 P 键无反应的原因。"""
        self.assertEqual([self.value_to_code(v) for v in range(25)],
                         [0x31F, 0x308, 0x311, 0x306, 0x52B, 0x547, 0x304, 0x54B, 0x305, 0x30B, 0x54D,
                          0x549, 0x54A, 0x348, 0x34E, 0x303, 0x310, 0x542, 0x543, 0x536, 0x544, 0x582,
                          0xFFFF, 0xFFFF, 0xFFFF])

    def test_text_table_first_22_identical(self):
        old = self.flat[mic_cjk.TEXT_TABLE - BASE:mic_cjk.TEXT_TABLE - BASE + 22 * 21]
        new = self.at(mic_cjk.C2_TEXT, 22 * 21)
        self.assertEqual(old, new)
        for v, body in mic_cjk.NEW_TEXT.items():
            row = self.at(mic_cjk.C2_TEXT + v * 21, 21)
            self.assertEqual(row, body + b" " * (21 - len(body)))

    def test_text_table_has_no_room_after_22(self):
        """第 23 槽 0xFFE87831 是 NARROW，被 0xFFF0CFF1 引用：不能就地加项。"""
        self.assertEqual(self.flat[0xFFE87831 - BASE:0xFFE87831 - BASE + 6], b"NARROW")
        self.assertEqual(self.find_all(struct.pack("<I", 0xFFE87831)), [0xFFF0CFF3])

    def find_all(self, pat: bytes) -> list[int]:
        hits, i = [], 0
        while True:
            j = self.flat.find(pat, i)
            if j < 0:
                return hits
            hits.append(self.base + j)
            i = j + 1

    def test_no_other_readers(self):
        # 文本表基址只有一处 32 位字面量
        self.assertEqual(self.find_all(struct.pack("<I", mic_cjk.TEXT_TABLE)), [0xFFF07AEA])
        self.assertEqual(self.find_all(struct.pack(">I", mic_cjk.TEXT_TABLE)), [])
        # 21 作为 MIC P 上限：P1..P4 的 4+4 处，另有 MIC UP/DOWN 的 2+2 处；后者不改
        self.assertEqual(self.find_all(bytes.fromhex("3d8515")),
                         [0xFFF21B37, 0xFFF21BA7, 0xFFF21C17, 0xFFF21C87, 0xFFF21CF7, 0xFFF21D67])
        self.assertEqual(self.find_all(bytes.fromhex("754215")),
                         [0xFFF12E92, 0xFFF12EA6, 0xFFF12EBA, 0xFFF12ECE, 0xFFF12EE2, 0xFFF12EF6])
        # 分派入口只有 0xFFEED0DA 一处
        self.assertEqual(self.find_all(mic_cjk.bsr_a(mic_cjk.HOOK_SITE, mic_cjk.ORIG_DISPATCH)),
                         [mic_cjk.HOOK_SITE])

    def test_instruction_boundaries_unchanged(self):
        for w in self.writes:
            if len(w.new) not in (3, 4, 6):
                continue
            a = w.addr - self.base
            before = disasm(self.flat[a:a + 12], w.addr)
            after = disasm(self.out_flat[a:a + 12], w.addr)
            self.assertEqual(len(before), len(after))
            self.assertEqual(before[1:], after[1:])
            self.assertEqual(len(disasm(self.flat[a:a + len(w.old)], w.addr)), 1)
            self.assertEqual(len(disasm(self.out_flat[a:a + len(w.new)], w.addr)), 1)

    def test_c2_has_no_other_references(self):
        """C2 死函数簇：除本补丁的入口外，全镜像没有指向 C2 的 32 位值或直接分支。"""
        lo, hi = 0xFFF68B9F, 0xFFF69165
        hits = []
        for off in range(0, len(self.flat) - 3):
            v = struct.unpack_from("<I", self.flat, off)[0]
            if lo <= v < hi:
                hits.append(self.base + off)
        self.assertEqual(hits, [])
        asm = (ROOT / "origin/unpacked/MAIN/V0113/main.asm").read_text(encoding="latin1")
        pat = re.compile(r"^([0-9a-f]{8}):\s+(?:[0-9a-f]{2} )+\s+(bsr|bra)(?:\.a|\.w|\.l)?\s+0x([0-9a-f]+)")
        external = []
        for line in asm.splitlines():
            m = pat.match(line)
            if m:
                src, dst = int(m.group(1), 16), int(m.group(3), 16)
                if lo <= dst < hi and not lo <= src < hi:
                    external.append((src, dst))
        self.assertEqual(external, [])

    def test_assembler_bytes(self):
        """rx-elf-as 核对三个立即数；6 字节 mov.l #imm32 的默认 5 字节形式不能用于补丁。"""
        src = ROOT / "tmp" / "mic-cjk-imm.S"
        obj = ROOT / "tmp" / "mic-cjk-imm.o"
        bin_ = ROOT / "tmp" / "mic-cjk-imm.bin"
        src.write_text("    .text\n    mov.w #24, 42[r0]\n    mov.l #24, r2\n    cmp #25, r1\n"
                       "    mov.l #0xFFF68E00, r2\n", encoding="ascii")
        subprocess.run([str(RXAS), "-mrx", str(src), "-o", str(obj)], check=True)
        subprocess.run([sys.executable, "-I", str(ROOT / "modules/MAIN/V0113/topics/tx-patch/scripts/extract_text.py"),
                        str(obj), str(bin_)], check=True, capture_output=True)
        data = bin_.read_bytes()
        self.assertEqual(data[:9], bytes.fromhex("3d8518754218755119"))
        # 汇编器对 <0x1000000 的值给 5 字节 FB 2E 形式；补丁必须保留 6 字节 FB 22 形式
        self.assertEqual(data[9:14], bytes.fromhex("fb2e008ef6"))

    def test_call_targets_exist(self):
        """钩子的两个调用目标在原固件里都有同型 bsr.a 调用者。"""
        asm = (ROOT / "origin/unpacked/MAIN/V0113/main.asm").read_text(encoding="latin1")
        func = [line.split(":")[0] for line in asm.splitlines()
                if re.search(r"\bbsr(?:\.a|\.w|\.l)?\s+0xffefdf89\b", line)]
        self.assertEqual(func, ["ffea9455", "fff06553", "fff0679e"])
        orig = [line.split(":")[0] for line in asm.splitlines()
                if re.search(r"\bbsr(?:\.a|\.w|\.l)?\s+0xfff02e41\b", line)]
        self.assertEqual(orig, ["ffeed0da"])

    def test_new_instruction_text(self):
        expected = {
            0xFFF21B37: "mov.w\t#24, 42[r0]", 0xFFF21BA7: "mov.w\t#24, 42[r0]",
            0xFFF21C17: "mov.w\t#24, 42[r0]", 0xFFF21C87: "mov.w\t#24, 42[r0]",
            0xFFF12E92: "mov.l\t#24, r2", 0xFFF12EA6: "mov.l\t#24, r2",
            0xFFF12EBA: "mov.l\t#24, r2", 0xFFF12ECE: "mov.l\t#24, r2",
            0xFFF07ADB: "cmp\t#25, r1",
            0xFFF07AE8: "mov.l\t#0xfff68e00, r2",
        }
        for w in self.writes:
            if w.addr not in expected:
                continue
            self.assertEqual(disasm(self.at(w.addr, len(w.new)), w.addr)[0], expected[w.addr])

    def test_verify_rejects_outside_change(self):
        old = self.payload
        rec = mic_cjk.parse_srec(old)[0]
        addr = rec["addr"]
        value = rec["data"][0] ^ 0xFF
        bad = mic_cjk.apply_writes(old, [mic_cjk.Write(addr, bytes([rec["data"][0]]), bytes([value]), "entry", "test")])
        bad_sfl = sfl_tool.pack_sfl(self.raw[:576], bad, self.info["tag"])
        with self.assertRaises(SystemExit) as e:
            mic_cjk.verify(self.out_raw, bad_sfl, self.writes)
        self.assertIn("声明区间外", str(e.exception))

    def test_verify_rejects_wrong_new_byte(self):
        w = self.writes[0]
        bad_payload = mic_cjk.apply_writes(self.out_payload,
                                           [mic_cjk.Write(w.addr, w.new, bytes([w.new[0] ^ 0xFF]) + w.new[1:],
                                                          "entry", "test")])
        bad_sfl = sfl_tool.pack_sfl(self.raw[:576], bad_payload, self.info["tag"])
        with self.assertRaises(SystemExit) as e:
            mic_cjk.verify(self.out_raw, bad_sfl, self.writes)
        self.assertIn("新字节", str(e.exception))

    def test_verify_rejects_wrong_original_byte(self):
        w = self.writes[0]
        with self.assertRaises(SystemExit) as e:
            mic_cjk.apply_writes(self.payload,
                                 [mic_cjk.Write(w.addr, bytes([w.old[0] ^ 0xFF]) + w.old[1:], w.new,
                                                "entry", "test")])
        self.assertIn("原字节", str(e.exception))


if __name__ == "__main__":
    unittest.main()
