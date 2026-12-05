#!/usr/bin/env python3
"""Apply FTX-1 menu/key CJK text (2-byte code) and APRS PATH1..4 patches.

Inputs are a DISPLAY SFL, a MAIN SFL and MENU-CJK-TABLE.csv.  Every write is
checked against the declared original bytes before it is applied.  The tool
refuses to run if a field, a hook or a dead-code slot does not match.

Three DISPLAY entries share one decode core (tools/cave_decode.S):
  0x60423D64 -> cave0  (main text entry; replays the original prologue)
  0x6042C8F8 -> caveA  (measurement path; decode, then tail-jump 0x604243D4)
  0x604758E4 -> caveB  (byte-string/SJIS loop; decode 0x80/0x9F pairs)
All three expand lead 0x80/0x9F + index into Unicode code points.  Text is
written at the original visible start (leading padding bytes stay intact), so
right-aligned MAIN value slots keep their first-non-space offset.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# SFL container (same transform as the verified sfl_tool.py)
# ---------------------------------------------------------------------------
KEY = bytes.fromhex(
    "1e271b12111619172425291c0d0b060403010205070c0e0f181d20222a2b08090a101314151a1f21282326"
)
SALT_DEFAULT = bytes.fromhex("8f93c635")
SALT_SPA1 = bytes.fromhex("c86d6186")
HEADER_SIZE = 576
TAG_SALTS = {"MC": SALT_DEFAULT, "PC": SALT_DEFAULT, "ID": SALT_DEFAULT,
             "SR": SALT_DEFAULT, "CR": SALT_SPA1}


def _transform(data: bytes, encode: bool = False) -> bytes:
    sign = 1 if encode else -1
    return bytes((b + sign * KEY[i % len(KEY)]) & 0xFF for i, b in enumerate(data))


def sfl_unpack(sfl: bytes) -> tuple[bytes, dict]:
    if len(sfl) < HEADER_SIZE:
        raise ValueError("SFL 短于 576 字节头")
    header = sfl[:HEADER_SIZE]
    parts = header.splitlines()[-1].decode("latin1").split()
    if len(parts) < 3:
        raise ValueError("SFL 头尾行无法解析")
    tag, declared_size, declared_crc = parts[0], int(parts[1]), parts[2].upper()
    if len(sfl) != declared_size:
        raise ValueError(f"文件长度 {len(sfl)} != 头声明 {declared_size}")
    body = sfl[HEADER_SIZE:]
    salt = TAG_SALTS.get(tag, SALT_DEFAULT)
    crc = f"{zlib.crc32(body + salt):08X}"
    if crc != declared_crc:
        raise ValueError(f"SFL CRC {crc} != 头声明 {declared_crc}")
    return _transform(body), {"tag": tag, "crc": crc, "size": len(sfl)}


def sfl_pack(template: bytes, payload: bytes, tag: str) -> bytes:
    if len(template) != HEADER_SIZE:
        raise ValueError("SFL 头模板必须 576 字节")
    body = _transform(payload, encode=True)
    total = HEADER_SIZE + len(body)
    salt = TAG_SALTS.get(tag, SALT_DEFAULT)
    crc = f"{zlib.crc32(body + salt):08X}"
    lines = template.splitlines(keepends=True)
    footer = f"{tag:<16}{total:<16}{crc:<30}\r\n".encode("ascii")
    return b"".join(lines[:-1]) + footer + body


# ---------------------------------------------------------------------------
# MAIN payload is an ASCII S-Record text image.  Patch data bytes in place.
# ---------------------------------------------------------------------------
ADDR_LEN = {"1": 2, "2": 3, "3": 4}


class SRecImage:
    def __init__(self, text: bytes):
        self.text = text
        self.lines = text.splitlines(keepends=True)
        self.records: list[dict] = []
        self.addr_map: dict[int, tuple[int, int]] = {}
        for li, line in enumerate(self.lines):
            s = line.rstrip(b"\r\n")
            if len(s) < 10 or s[:1] != b"S" or chr(s[1]) not in ADDR_LEN:
                continue
            typ = chr(s[1])
            al = ADDR_LEN[typ]
            count = int(s[2:4], 16)
            addr = int(s[4:4 + 2 * al], 16)
            dlen = count - al - 1
            if dlen < 0:
                raise ValueError(f"S-record 行 {li} 长度非法")
            ds = 4 + 2 * al
            de = ds + 2 * dlen
            data = bytearray.fromhex(s[ds:de].decode("ascii"))
            self.records.append({"line": li, "type": typ, "addr": addr,
                                 "data_start": ds, "data": data, "dirty": False})
            for i in range(dlen):
                self.addr_map[addr + i] = (len(self.records) - 1, i)

    def read(self, addr: int, length: int) -> bytes:
        out = bytearray()
        for a in range(addr, addr + length):
            if a not in self.addr_map:
                raise KeyError(f"MAIN 地址 {a:#x} 不在 S-record 数据中")
            ri, di = self.addr_map[a]
            out.append(self.records[ri]["data"][di])
        return bytes(out)

    def write(self, addr: int, data: bytes) -> None:
        for a, b in zip(range(addr, addr + len(data)), data):
            if a not in self.addr_map:
                raise KeyError(f"MAIN 地址 {a:#x} 不在 S-record 数据中")
            ri, di = self.addr_map[a]
            rec = self.records[ri]
            if rec["data"][di] != b:
                rec["data"][di] = b
                rec["dirty"] = True

    def serialize(self) -> bytes:
        lines = list(self.lines)
        for rec in self.records:
            if not rec["dirty"]:
                continue
            li = rec["line"]
            old = lines[li]
            s = old.rstrip(b"\r\n")
            ending = old[len(s):]
            al = ADDR_LEN[rec["type"]]
            data = bytes(rec["data"])
            count = al + len(data) + 1
            head = bytes([count]) + rec["addr"].to_bytes(al, "big") + data
            cksum = (~sum(head)) & 0xFF
            line = (b"S" + rec["type"].encode() + f"{count:02X}".encode()
                    + f"{rec['addr']:0{2 * al}X}".encode()
                    + data.hex().upper().encode() + f"{cksum:02X}".encode() + ending)
            if len(line) != len(old):
                raise ValueError(f"S-record 行 {li} 改写后长度变化")
            lines[li] = line
        out = b"".join(lines)
        if len(out) != len(self.text):
            raise ValueError("MAIN 载荷长度变化")
        return out


# ---------------------------------------------------------------------------
# Patch plan
# ---------------------------------------------------------------------------
FIXED_FIELDS = {"菜单标题": 21, "组名": 20, "子组名": 13, "值文本": 21,
                "隐藏菜单": 21, "页面标题": 13, "页码标签": 20}
DISPLAY_STRING_CATS = {"本地标签", "类别页", "底栏按键", "软键弹窗"}

HOOK_ADDR = 0x60423D64
CAVE_ADDR = 0x60481D88
TABLE80_ADDR = 0x60481E40
TABLE9F_ADDR = 0x604104F8
RETURN_ADDR = 0x60423D68
DISPLAY_BASE = 0x60400000

# A path: 0x6042C898 measures text through 0x604243D4, which normalises 0x80 to
# U+FFE1 before the main entry ever sees it.  Redirect that one call to a stub.
HOOK_A_ADDR = 0x6042C8F8
HOOK_A_ORIG = bytes.fromhex("b5deffeb")       # bl 0x604243D4
A_TAIL_ADDR = 0x604243D4

# B path: byte-string -> 16-bit decoder.  Hook the loop's ldrb so 0x80/0x9F
# pairs stored as 2-byte codes expand before the SJIS table rejects them.
HOOK_B_ADDR = 0x604758E4
HOOK_B_ORIG = bytes.fromhex("0000d4e5")       # ldrb r0, [r4]
B_REPLAY_ADDR = 0x604758E8
B_STORE_ADDR = 0x60475930

HOOK_ORIG = bytes.fromhex("ff5f2de9")
CAVE_ORIG_SHA256 = "f9b258042d9a3b6e69b6f0d26de560f53bf1c5b13e0ccf513c914a662a9852ea"
TABLE80_ORIG_SHA256 = "62c493a503e8cf994983b8ec34d848292b338fc97c64e2cc3453bac2ad3fc409"
TABLE9F_ORIG_SHA256 = "9156789f81f1254a360e3f88a5196f654f1d249621f7f4f601973279348dbadf"

APRS_PATCHES = [
    # (addr, orig, new, description)
    (0xFFF241F8, bytes.fromhex("3d8502"), bytes.fromhex("3d8506"), "APRS 描述符上限 2->6"),
    (0xFFF135CD, bytes.fromhex("6622"), bytes.fromhex("6662"), "APRS 步进上限 2->6"),
    (0xFFF60E6E, bytes.fromhex("614e"), bytes.fromhex("617e"), "APRS 预览长度上限 7->15"),
]
# v1.4: APRS STN LIST / MSG LIST two-line buttons.  The runtime descriptors
# (0x607C2390 / 0x607C2358 / 0x607C2398) are produced by the LZ stream at
# 0x606C030C, so the label strings live in the string pool and the stream
# literals that point at them carry only the low byte of the pointer.
#   0x607C2390: first line -> 0x606BFC75 ("台站"), second -> 0x606BFE44 ("列表")
#   0x607C2358: first line -> 0x606BFA91 ("消息"), second -> 0x606BFE44 ("列表")
# The slots at 0x606BFC75 and 0x606BFA91 are the zero padding that follows the
# now-shortened "操作\0" / "显示类型\0" strings (their NULs sit at 0x606BFC74 and
# 0x606BFA90).  Writing there keeps those two strings intact, unlike the earlier
# proposal that overwrote their NUL bytes.
APRS_OPER_ADDR = 0x606BFC70        # "操作\0" after the CJK layer
APRS_DISP_TYPE_ADDR = 0x606BFA88   # "显示类型\0" after the CJK layer
APRS_STN_SLOT = 0x606BFC75         # 5 B zero padding: 台站\0
APRS_STN_END = 0x606BFC7C          # b"STN\0" must stay
APRS_MSG_SLOT = 0x606BFA91         # 5 B zero padding: 消息\0
APRS_MSG_END = 0x606BFA98          # b"DELETE" must stay
APRS_LIST_ADDR = 0x606BFE44        # b"LIST\0" -> 列表\0
APRS_STN_STREAM_LIT = (0x606C136D, 0x7C, 0x75)
APRS_MSG_STREAM_LIT = (0x606C1365, 0xEC, 0x91)
APRS_LIST_ROWS = {"oper": "操作", "disp": "显示类型"}

APRS_TEXT_ADDR = 0xFFE8B06E
PATH_TEXT_ADDRS = {APRS_TEXT_ADDR + i * 21 for i in range(4)}

# v1.2: rows reverted to English still contribute their characters to the
# codebook so the index assignment (and therefore every existing 2-byte code)
# stays identical to v1.1.  Only the written rows change.
RETAINED_CHARS = "数据截屏信标发台站消息列表"

# v1.2 item 9: write the whole "APRS BCN-TX" slot explicitly instead of relying
# on its suffix alias.  The string actually starts at 0x606BFEE0; 0x606BFEEC is
# a separate adjacent "BCN-TX" string, not an alias.  10 B + NUL fills 11 B.
BCN_FULL_ADDR = 0x606BFEE0
BCN_FULL_TEXT = "APRS 信标发"
BCN_FULL_ORIG = b"APRS BCN-TX\0"
BCN_FULL_NEW = bytes.fromhex("4150525320803080d3805600")
BCN_SHORT_ADDR = 0x606BFEEC
BCN_SHORT_TEXT = "信标发"
BCN_SHORT_ORIG = b"BCN-TX\0"
BCN_SHORT_NEW = bytes.fromhex("803080d38056")

# A base package may already carry the public SQ9PD spelling fix.
ORIG_ALTERNATIVES = {6: [b"AGC SLOW DELAY"]}

# Allowed two-byte indexes: printable/high bytes, no 0x00, 0x20, 0x5C, 0x80, 0x9F.
# This keeps control bytes 0x01-0x1F out of the string pools and gives 220 slots
# per lead (440 total), matching the approved scheme (b).
INDEX_POOL = [b for b in range(0x21, 0x100) if b not in (0x5C, 0x80, 0x9F)]
assert len(INDEX_POOL) == 220


@dataclass
class Patch:
    module: str
    addr: int
    length: int
    orig: bytes
    new: bytes
    kind: str
    desc: str
    rows: list[str] = field(default_factory=list)
    source: str = ""


class Codebook:
    def __init__(self, chars: set[str]):
        self.chars = sorted(chars)
        max9f = 93                   # index pool 0x21..0x7E minus 0x5C
        if len(self.chars) > len(INDEX_POOL) + max9f:
            raise ValueError(
                f"汉字 {len(self.chars)} 个超过容量 {len(INDEX_POOL) + max9f}"
                f"（0x9F 码表只保留 254 B）")
        self.entries: dict[str, tuple[int, int]] = {}
        self.tables = {0x80: bytearray(512), 0x9F: bytearray(512)}
        for i, ch in enumerate(self.chars):
            lead = 0x80 if i < len(INDEX_POOL) else 0x9F
            idx = INDEX_POOL[i % len(INDEX_POOL)]
            self.entries[ch] = (lead, idx)
            off = idx * 2
            self.tables[lead][off:off + 2] = struct.pack("<H", ord(ch))
        for lead, table in self.tables.items():
            for idx in (0x00, 0x20, 0x5C, 0x80, 0x9F):
                if table[idx * 2:idx * 2 + 2] != b"\0\0":
                    raise ValueError(f"码表 {lead:#x}/{idx:#x} 非法占用")

    def encode(self, text: str) -> bytes:
        out = bytearray()
        for ch in text:
            cp = ord(ch)
            if cp < 0x80:
                if cp == 0:
                    raise ValueError("译文中出现 NUL")
                if cp == 0x5C:
                    raise ValueError("译文中出现 0x5C（会被文本引擎改写）")
                out.append(cp)
            else:
                if ch not in self.entries:
                    raise ValueError(f"字符 {ch!r} 不在码表")
                lead, idx = self.entries[ch]
                out += bytes((lead, idx))
        return bytes(out)


def _field_ok(field_bytes: bytes, english: bytes, length: int, alts: list[bytes]) -> bool:
    candidates = [english] + alts
    for cand in candidates:
        if len(cand) > length:
            continue
        padded = cand + b" " * (length - len(cand))
        if field_bytes == padded:
            return True
        if field_bytes[:len(cand)] == cand and field_bytes[len(cand):].rstrip(b" \0") == b"":
            return True
    return False


def _pad_field(new: bytes, orig_field: bytes, length: int) -> bytes:
    pad = b" "
    for b in orig_field:
        if b == 0:
            pad = b"\0"
            break
    out = new + pad * (length - len(new))
    if len(out) > length:
        raise ValueError(f"字段 {len(new)} B 超过 {length} B")
    return out


def build_plan(csv_path: Path, main_img: SRecImage, display: bytes,
               include_sq9pd: bool = True) -> tuple[list[Patch], list[str], list[str], set[str]]:
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig")))
    patches: dict[tuple[str, int, int], Patch] = {}
    skipped: list[str] = []
    notes: list[str] = []
    chars: set[str] = set(RETAINED_CHARS)

    for r in rows:
        if r["建议"] != "汉化":
            continue
        cat = r["类别"]
        src = r["来源模块"]
        if src == "FT8CW" or "源码常量" in r["地址"]:
            skipped.append(f"{r['序号']}: {src}/{cat} 无固件地址，需在 FT8 构建源码内改")
            continue
        if src == "SQ9PD" and not include_sq9pd:
            skipped.append(f"{r['序号']}: SQ9PD 写入点（{r['地址']}）由 SQ9PD 补丁持有，默认不改")
            continue
        first_addr = r["地址"].split("+")[0]
        if first_addr.startswith("0x") and int(first_addr, 16) in PATH_TEXT_ADDRS:
            notes.append(f"{r['序号']}: PATH1..4 值槽保持原厂文本，不应用译文")
            continue
        text = r["建议译文"]
        chars.update(ch for ch in text if ord(ch) >= 0x80)

        if cat in FIXED_FIELDS:
            length = FIXED_FIELDS[cat]
            addr = int(r["地址"], 16)
            try:
                orig = main_img.read(addr, length)
            except KeyError as e:
                if src == "SQ9PD":
                    skipped.append(f"{r['序号']}: {e}")
                    continue
                raise
            english = r["英文原文"].encode("ascii")
            alts = ORIG_ALTERNATIVES.get(int(r["序号"]), [])
            if not _field_ok(orig, english, length, alts):
                if src in ("SQ9PD", "FT8CW"):
                    skipped.append(f"{r['序号']}: 原文不符，跳过（{orig[:length]!r}）")
                    continue
                raise ValueError(
                    f"MAIN {r['地址']} 原文不符：底包 {orig!r} / CSV {english!r}")
            # encode later, we only need text here
            new_plain = text
            key = ("MAIN", addr, length)
            p = Patch("MAIN", addr, length, orig, b"", f"text:{cat}", r["英文原文"],
                      [r["序号"]], src)
            p.new_plain = new_plain  # type: ignore[attr-defined]
            if key in patches:
                if patches[key].new_plain != new_plain:  # type: ignore[attr-defined]
                    raise ValueError(f"MAIN {r['地址']} 两条译文冲突")
                patches[key].rows.append(r["序号"])
            else:
                patches[key] = p
            continue

        if cat in DISPLAY_STRING_CATS and src in ("DISPLAY", "SQ9PD"):
            first = r["地址"].split("+")[0]
            addr = int(first, 16)
            off = addr - DISPLAY_BASE
            if off < 0 or off >= len(display):
                skipped.append(f"{r['序号']}: DISPLAY 地址 {r['地址']} 越界")
                continue
            end = display.find(b"\0", off)
            if end < 0:
                raise ValueError(f"DISPLAY {r['地址']} 没有 NUL 终止")
            orig = display[off:end]
            english = r["英文原文"].encode("ascii")
            if orig != english:
                if src == "SQ9PD":
                    skipped.append(f"{r['序号']}: SQ9PD 原文不符，跳过（{orig!r}）")
                    continue
                raise ValueError(
                    f"DISPLAY {r['地址']} 原文不符：底包 {orig!r} / CSV {english!r}")
            p = Patch("DISPLAY", addr, len(orig), orig, b"", f"text:{cat}", r["英文原文"],
                      [r["序号"]], src)
            p.new_plain = text  # type: ignore[attr-defined]
            key = ("DISPLAY", addr, len(orig))
            if key in patches:
                if patches[key].new_plain != text:  # type: ignore[attr-defined]
                    raise ValueError(f"DISPLAY {r['地址']} 两条译文冲突")
                patches[key].rows.append(r["序号"])
            else:
                patches[key] = p
            if "+" in r["地址"]:
                notes.append(
                    f"{r['序号']}: {r['地址']} 为同一 NUL 串内的后缀别名，仅改写首地址，避免破坏整串")
            continue

        skipped.append(f"{r['序号']}: 未处理的类别/来源 {src}/{cat}")

    return list(patches.values()), skipped, notes, chars


CAVE_SRC = Path(__file__).resolve().parent / "cave_decode.S"
# The 0x9F table only ever gets the first 92 index-pool entries (0x21..0x7C),
# so 250 B are live.  The rest of P4 (declared free, grade A) carries the
# shared core and the B-path stub.  P4 ends at the live pool word 0x60410734.
TABLE9F_SIZE = 0x7F * 2                   # 0xFE = 254 B (index 0x7E live)
CORE_ADDR = (TABLE9F_ADDR + TABLE9F_SIZE + 3) & ~3


def _sections() -> dict[str, str]:
    text = CAVE_SRC.read_text(encoding="utf-8")
    out: dict[str, list[str]] = {}
    cur = None
    for line in text.splitlines():
        if line.startswith("@@SECTION "):
            cur = line.split(maxsplit=1)[1].strip()
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def _asm(src: str, addr: int) -> bytes:
    try:
        import keystone
    except ModuleNotFoundError as e:
        raise SystemExit("需要 keystone：请用安装了 keystone-engine 的 Python 运行") from e
    subs = {
        "CORE": f"{CORE_ADDR:#x}",
        "RETURN": f"{RETURN_ADDR:#x}",
        "A_TAIL": f"{A_TAIL_ADDR:#x}",
        "B_REPLAY": f"{B_REPLAY_ADDR:#x}",
        "B_STORE": f"{B_STORE_ADDR:#x}",
        "TABLE80_L": f"{TABLE80_ADDR & 0xffff:#x}",
        "TABLE80_H": f"{TABLE80_ADDR >> 16:#x}",
        "TABLE9F_L": f"{TABLE9F_ADDR & 0xffff:#x}",
        "TABLE9F_H": f"{TABLE9F_ADDR >> 16:#x}",
        "TABLE9F_MAX": "0x7f",
    }
    for k, v in subs.items():
        src = src.replace(f"#{{{k}}}", v)
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    try:
        enc, _ = ks.asm(src, addr)
    except keystone.KsError as e:
        raise ValueError(f"汇编失败 @ {addr:#x}: {e}") from e
    return bytes(enc)


def assemble_caves() -> dict:
    sec = _sections()
    cave0 = _asm(sec["cave0"], CAVE_ADDR)
    cavea_addr = CAVE_ADDR + len(cave0)
    cavea = _asm(sec["cavea"], cavea_addr)
    core = _asm(sec["core"], CORE_ADDR)
    caveb_addr = (CORE_ADDR + len(core) + 3) & ~3
    caveb = _asm(sec["caveb"], caveb_addr)
    return {
        "blob": cave0 + cavea,
        "cavea_addr": cavea_addr,
        "core": core,
        "caveb": caveb,
        "caveb_addr": caveb_addr,
    }


def check_free_zone(addr: int, length: int, reserve: int = 0,
                    path: Path | None = None) -> dict:
    """Require [addr, addr+length) to sit inside one declared free zone."""
    if path is None:
        repo = next(q for q in Path(__file__).resolve().parents if (q / "baselines").is_dir())
        path = repo / "baselines/DISPLAY/V0110/free-regions.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    hi = addr + length
    for z in data["zones"]:
        a, b = int(z["start"], 16), int(z["end"], 16)
        if a <= addr and hi <= b - reserve:
            return {"zone": z["id"], "start": z["start"], "end": z["end"],
                    "used": f"{addr:#x}+{length}", "reserve": reserve}
    raise ValueError(f"{addr:#x}+{length} 不在经核实的空闲区内（reserve={reserve}）")


def validate_branches(code: bytes, base: int, allowed: set[int],
                      name: str) -> dict:
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    branches = []
    for ins in md.disasm(code, base):
        if ins.mnemonic in ("b", "bl") and ins.op_str.startswith("#"):
            branches.append({"at": ins.address, "insn": ins.mnemonic,
                             "target": int(ins.op_str[1:], 16)})
        elif ins.mnemonic in ("bx", "blx"):
            if ins.op_str != "lr":
                bad_reg = {"at": ins.address, "insn": ins.mnemonic,
                           "target": ins.op_str}
                branches.append(bad_reg)
            else:
                branches.append({"at": ins.address, "insn": ins.mnemonic,
                                 "target": None})
    bad = []
    for b in branches:
        if b["target"] is None:
            continue
        if not isinstance(b["target"], int):
            bad.append(b)
            continue
        if b["target"] in allowed:
            continue
        if base <= b["target"] < base + len(code):
            continue
        bad.append(b)
    if bad:
        raise ValueError(f"{name} 分支越界：{bad}")
    return {"addr": f"{base:#x}", "size": len(code), "branches": branches}


def validate_cave(code: bytes) -> dict:
    return validate_branches(code, CAVE_ADDR,
                             {RETURN_ADDR, A_TAIL_ADDR, CORE_ADDR}, "cave")


def validate_core(code: bytes) -> dict:
    return validate_branches(code, CORE_ADDR, set(), "core")


def validate_caveb(code: bytes, base: int) -> dict:
    return validate_branches(code, base,
                             {B_REPLAY_ADDR, B_STORE_ADDR}, "caveB")



def _visible_anchor(orig: bytes) -> int:
    """Offset of the first non-space byte: the anchor the renderer reads from."""
    return len(orig) - len(orig.lstrip(b" "))


def _align_field(new: bytes, orig: bytes, length: int) -> bytes:
    """Write at the original visible offset; keep the leading pad bytes intact.

    Right-aligned value slots (12 leading spaces) are read from the first
    non-space byte, so the translation must land there too.  The tail keeps the
    original padding byte (space, or NUL for padded fixed buffers).
    """
    anchor = _visible_anchor(orig)
    if anchor == length:
        anchor = 0  # all-space field: nothing visible to anchor to
    if len(new) > length - anchor:
        raise ValueError(
            f"字段在偏移 {anchor} 后需 {len(new)} B，超过 {length} B 槽")
    pad = b"\0" if b"\0" in orig[anchor:] else b" "
    return orig[:anchor] + new + pad * (length - anchor - len(new))


def _check_pair_boundary(enc: bytes, limit: int, where: str) -> None:
    """Reject a translation that ends exactly on a lead byte.

    The decoder reads a 0x80/0x9F lead plus the following byte as one code
    point.  If the encoded text exactly fills its original slot and the last
    byte is a lead, the index would come from the padding byte or the next
    slot.  v1.2 check: encoded length <= N and no pair split at N.
    """
    if len(enc) > limit:
        raise ValueError(f"{where} 译文 {len(enc)} B 超过原串 {limit} B")
    if len(enc) == limit and enc and enc[-1] in (0x80, 0x9F):
        raise ValueError(f"{where} 译文在第 {limit} B 处拆开 2 字节对")


def apply_plan(main_img: SRecImage, display: bytearray, patches: list[Patch],
               codebook: Codebook) -> tuple[list[Patch], list[Patch]]:
    core: list[Patch] = []
    optional: list[Patch] = []
    for p in patches:
        text = p.new_plain  # type: ignore[attr-defined]
        enc = codebook.encode(text)
        if p.kind == "text:值文本":
            # v1.4 rule: a value bar is clipped to the English visible length
            # (e.g. NOR/REV/INT = 3 B).  A longer translation loses bytes and can
            # leave a lone 0x80 lead, which the renderer shows as ￡.
            limit = len(p.desc.strip().encode("ascii"))
            if len(enc) > limit:
                raise ValueError(
                    f"{p.module} {p.addr:#x} 值文本译文 {len(enc)} B 超过英文可见长度"
                    f" {limit} B（{p.desc!r} -> {text!r}，行 {','.join(p.rows)}）")
        if p.module == "MAIN":
            anchor = _visible_anchor(p.orig)
            _check_pair_boundary(enc, p.length - anchor, f"MAIN {p.addr:#x}")
            new = _align_field(enc, p.orig, p.length)
        else:
            anchor = _visible_anchor(p.orig)
            _check_pair_boundary(enc, p.length - anchor, f"DISPLAY {p.addr:#x}")
            new = p.orig[:anchor] + enc + b"\0" * (p.length - anchor - len(enc))
        p.new = new
        if p.addr > 0 and p.addr < 0x100000000 and p.module == "MAIN":
            main_img.write(p.addr, new)
        else:
            off = p.addr - DISPLAY_BASE
            if off < 0 or off + p.length > 0x2D0000:
                raise ValueError(f"DISPLAY {p.addr:#x} 越界")
            display[off:off + p.length] = new
        core.append(p)
    return core, optional


def check_protected(writes: list[Patch], protected_path: Path | None, module: str) -> None:
    if not protected_path or not protected_path.exists():
        return
    data = json.loads(protected_path.read_text(encoding="utf-8"))
    for p in writes:
        if p.module != module:
            continue
        lo, hi = p.addr, p.addr + p.length
        for r in data.get("regions", []):
            a, b = int(r["start"], 16), int(r["end"], 16)
            if lo < b and a < hi:
                raise ValueError(f"{p.module} {p.addr:#x}+{p.length} 与保护区 {r['what']} 重叠")


def check_avoid(writes: list[Patch], avoid_paths: list[Path]) -> tuple[list[dict], list[dict]]:
    out = []
    conflicts = []
    for path in avoid_paths:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        intervals = data
        if isinstance(data, dict):
            intervals = data.get("intervals", [])
        for item in intervals:
            if isinstance(item, dict):
                a = int(item.get("start", item.get("addr")), 16)
                n = int(item.get("length", item.get("size", 0)))
            else:
                a, n = int(item[0], 16), int(item[1])
            b = a + n
            for p in writes:
                lo, hi = p.addr, p.addr + p.length
                if lo < b and a < hi:
                    conflicts.append({"module": p.module, "addr": f"{p.addr:#x}",
                                      "length": p.length, "kind": p.kind,
                                      "source": p.source, "desc": p.desc, "file": path.name,
                                      "avoid_start": f"{a:#x}", "avoid_length": n,
                                      "contained": lo <= a and b <= hi})
            out.append({"file": path.name, "start": f"{a:#x}", "length": n})
    return out, conflicts


def check_layout(writes: list[Patch]) -> None:
    s = sorted(writes, key=lambda p: (p.module, p.addr))
    for a, b in zip(s, s[1:]):
        if a.module != b.module:
            continue
        if a.addr + a.length > b.addr:
            # v1.4: a label may be placed in the zero tail padding of a
            # shortened string (DISPLAY TYPE -> 显示类型 leaves 3 B of pad).
            # The earlier write must be all zero where it is covered.
            lo, hi = b.addr, min(a.addr + a.length, b.addr + b.length)
            tail = a.new[lo - a.addr:hi - a.addr]
            if b.kind == "text:aprs-list" and set(tail) <= {0}:
                continue
            raise ValueError(f"{a.module} 写入重叠：{a.addr:#x}+{a.length} 与 {b.addr:#x}")


def glyph_check(font_payload: bytes, chars: set[str]) -> dict:
    try:
        from fontTools.ttLib import TTFont
    except ModuleNotFoundError:
        return {"checked": False, "reason": "fontTools 不可用"}
    font = TTFont(io.BytesIO(font_payload))
    cmap = font.getBestCmap()
    missing = sorted(ch for ch in chars if ord(ch) not in cmap)
    return {"checked": True, "count": len(chars), "missing": missing,
            "glyphs": len(cmap), "upem": font["head"].unitsPerEm}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--display-base", required=True, type=Path)
    ap.add_argument("--main-base", required=True, type=Path)
    ap.add_argument("--csv", type=Path,
                    default=Path(__file__).resolve().parents[1] / "inputs" / "MENU-CJK-TABLE.csv")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--font-sfl", type=Path, default=None,
                    help="含 CJKT 字体的 DISPLAY SFL；默认用 --display-base")
    repo = next(q for q in Path(__file__).resolve().parents if (q / "baselines").is_dir())
    ap.add_argument("--protected", type=Path,
                    default=repo / "baselines/DISPLAY/V0110/protected.json")
    ap.add_argument("--protected-main", type=Path,
                    default=repo / "baselines/MAIN/V0113/protected.json")
    ap.add_argument("--avoid", type=Path, action="append", default=[],
                    help="额外禁写区间 JSON")
    ap.add_argument("--no-aprs", action="store_true")
    ap.add_argument("--skip-aprs-code", action="store_true",
                    help="APRS 三个字节上限由 aprs-path-select-1-4 写入，本层跳过")
    ap.add_argument("--exclude-sq9pd", action="store_true",
                    help="不改写 SQ9PD 持有的 9 条底栏标签（默认改写；仅用于诊断）")
    ap.add_argument("--overlap-warn", action="store_true",
                    help="禁写区间冲突只记录不中止（用于汇总审阅）")
    args = ap.parse_args(argv)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    display_sfl = args.display_base.read_bytes()
    main_sfl = args.main_base.read_bytes()
    display_payload, display_info = sfl_unpack(display_sfl)
    main_payload, main_info = sfl_unpack(main_sfl)
    if display_info["tag"] != "PC":
        raise ValueError(f"DISPLAY SFL tag {display_info['tag']} != PC")
    if main_info["tag"] != "MC":
        raise ValueError(f"MAIN SFL tag {main_info['tag']} != MC")
    display = bytearray(display_payload)
    main_img = SRecImage(main_payload)

    patches, skipped, notes, chars = build_plan(args.csv, main_img, bytes(display),
                                                not args.exclude_sq9pd)

    # Core text writes first; then code/APRS writes.
    codebook = Codebook(chars)
    core_patches, _ = apply_plan(main_img, display, patches, codebook)

    writes: list[Patch] = list(core_patches)

    # v1.2 item 9: explicit whole-string write for APRS BCN-TX.  The CSV rows for
    # 0x606BFEEC are "保留英文", so these are the only writes for this label.
    bcn_full = codebook.encode(BCN_FULL_TEXT) + b"\0"
    bcn_short = codebook.encode(BCN_SHORT_TEXT)
    # v1.4: the code indexes are assigned from the CSV char set, so they move
    # whenever the translation set changes.  Check the slot fit, not the bytes.
    if len(bcn_full) != 12 or len(bcn_short) != 6:
        raise ValueError(f"BCN 编码长度不符：{bcn_full.hex()} / {bcn_short.hex()}")
    for addr, orig, new, text in (
            (BCN_FULL_ADDR, BCN_FULL_ORIG, bcn_full, BCN_FULL_TEXT),
            (BCN_SHORT_ADDR, BCN_SHORT_ORIG, bcn_short + b"\0", BCN_SHORT_TEXT)):
        off = addr - DISPLAY_BASE
        cur = bytes(display[off:off + len(orig)])
        if cur != orig:
            raise ValueError(f"BCN {addr:#x} 原文不符：{cur!r}")
        display[off:off + len(new)] = new
        writes.append(Patch("DISPLAY", addr, len(new), orig, new,
                            "text:aprs-bcn", text, ["1540"]))

    # v1.4: APRS STN LIST / MSG LIST labels.  Only valid once the OPERATION and
    # DISPLAY TYPE labels are CJK; every byte the patch relies on is checked.
    if not args.no_aprs:
        oper = codebook.encode(APRS_LIST_ROWS["oper"]) + b"\0"
        disp = codebook.encode(APRS_LIST_ROWS["disp"]) + b"\0"
        rows_by_addr = {int(r["地址"], 16): r for r in
                        csv.DictReader(args.csv.open(encoding="utf-8-sig"))
                        if re.fullmatch(r"0x[0-9A-Fa-f]+", r["地址"])}
        for addr, want in ((APRS_OPER_ADDR, APRS_LIST_ROWS["oper"]),
                           (APRS_DISP_TYPE_ADDR, APRS_LIST_ROWS["disp"])):
            r = rows_by_addr.get(addr)
            if r is None or r["建议"] != "汉化" or r["建议译文"] != want:
                raise ValueError(f"APRS 列表的前提行 {addr:#x} 不是汉化“{want}”，拒绝写入")
        pre = [
            (APRS_OPER_ADDR, oper, "操作\\0"),
            (APRS_STN_SLOT, b"\0" * 5, "台站空槽"),
            (APRS_STN_SLOT + 5, b"\0\0", "STN 前空填充"),
            (APRS_STN_END, b"STN\0", "STN 串（本层保留英文）"),
            (APRS_DISP_TYPE_ADDR, disp, "显示类型\\0"),
            (APRS_MSG_SLOT, b"\0" * 5, "消息空槽"),
            (APRS_MSG_SLOT + 5, b"\0\0", "DELETE 前空填充"),
            (APRS_LIST_ADDR, b"LIST\0", "LIST 串"),
        ]
        for addr, want_bytes, what in pre:
            off = addr - DISPLAY_BASE
            cur = bytes(display[off:off + len(want_bytes)])
            if cur != want_bytes:
                raise ValueError(f"APRS 列表前提不成立：{addr:#x} {what} 为 {cur!r}，"
                                 f"应为 {want_bytes!r}")
        # The neighbours must still be the原厂 strings at the same addresses; the
        # DELETE string is translated by this layer, so it is checked on the input.
        for addr, want_bytes, what in ((APRS_STN_END, b"STN\0", "STN"),
                                       (APRS_MSG_END, b"DELETE", "DELETE"),
                                       (APRS_OPER_ADDR, b"OPERATION", "OPERATION"),
                                       (APRS_DISP_TYPE_ADDR, b"DISPLAY TYPE", "DISPLAY TYPE"),
                                       (APRS_LIST_ADDR, b"LIST\0", "LIST")):
            off = addr - DISPLAY_BASE
            cur = bytes(display_payload[off:off + len(want_bytes)])
            if cur != want_bytes:
                raise ValueError(f"APRS 列表邻居 {addr:#x} {what} 输入镜像字节不符：{cur!r}")
        if (display[APRS_MSG_END - DISPLAY_BASE] == 0
                or display[APRS_STN_END - DISPLAY_BASE] != ord("S")):
            raise ValueError("APRS 列表邻居串被本层写空")
        list_new = codebook.encode("列表")
        stn_new = codebook.encode("台站") + b"\0"
        msg_new = codebook.encode("消息") + b"\0"
        if len(list_new) != 4 or len(stn_new) != 5 or len(msg_new) != 5:
            raise ValueError("APRS 列表编码长度不为 4/5/5")
        for addr, orig, new, desc in (
                (APRS_LIST_ADDR, b"LIST", list_new, "APRS LIST->列表（NUL 保留）"),
                (APRS_STN_SLOT, b"\0" * 5, stn_new, "APRS STN 首行->台站"),
                (APRS_MSG_SLOT, b"\0" * 5, msg_new, "APRS MSG 首行->消息")):
            off = addr - DISPLAY_BASE
            display[off:off + len(new)] = new
            writes.append(Patch("DISPLAY", addr, len(new), orig, new,
                                "text:aprs-list", desc, []))
        for addr, old, new in (APRS_STN_STREAM_LIT, APRS_MSG_STREAM_LIT):
            off = addr - DISPLAY_BASE
            if display[off] != old:
                raise ValueError(f"APRS 流字面量 {addr:#x} 为 {display[off]:#04x}，应为 {old:#04x}")
            display[off] = new
            writes.append(Patch("DISPLAY", addr, 1, bytes([old]), bytes([new]),
                                "aprs-list-lit",
                                f"解压流字面量指向新槽 {new:#x}", []))

    # Hook + shared decode core + tables.
    if display[HOOK_ADDR - DISPLAY_BASE:HOOK_ADDR - DISPLAY_BASE + 4] != HOOK_ORIG:
        raise ValueError("0x60423D64 不是原厂 push 指令")
    if display[HOOK_A_ADDR - DISPLAY_BASE:HOOK_A_ADDR - DISPLAY_BASE + 4] != HOOK_A_ORIG:
        raise ValueError("0x6042C8F8 不是原厂 bl 0x604243D4")
    if display[HOOK_B_ADDR - DISPLAY_BASE:HOOK_B_ADDR - DISPLAY_BASE + 4] != HOOK_B_ORIG:
        raise ValueError("0x604758E4 不是原厂 ldrb r0,[r4]")
    caves = assemble_caves()
    cave = caves["blob"]
    cave_info = validate_cave(cave)
    core_info = validate_core(caves["core"])
    caveb_info = validate_caveb(caves["caveb"], caves["caveb_addr"])
    if CAVE_ADDR + len(cave) > TABLE80_ADDR:
        raise ValueError(f"cave {len(cave)} B 超出 {TABLE80_ADDR - CAVE_ADDR} B 空间")
    zone_core = check_free_zone(CORE_ADDR, len(caves["core"]))
    zone_b = check_free_zone(caves["caveb_addr"], len(caves["caveb"]), reserve=24)
    hook = _asm(f"b #{CAVE_ADDR:#x}", HOOK_ADDR)
    hook_a = _asm(f"bl #{caves['cavea_addr']:#x}", HOOK_A_ADDR)
    hook_b = _asm(f"b #{caves['caveb_addr']:#x}", HOOK_B_ADDR)
    cave_orig = bytes(display[CAVE_ADDR - DISPLAY_BASE:CAVE_ADDR - DISPLAY_BASE + 180])
    core_orig = bytes(display[CORE_ADDR - DISPLAY_BASE:CORE_ADDR - DISPLAY_BASE + len(caves["core"])])
    caveb_orig = bytes(display[caves["caveb_addr"] - DISPLAY_BASE:
                              caves["caveb_addr"] - DISPLAY_BASE + len(caves["caveb"])])
    tbl80_orig = bytes(display[TABLE80_ADDR - DISPLAY_BASE:TABLE80_ADDR - DISPLAY_BASE + 512])
    tbl9f_orig = bytes(display[TABLE9F_ADDR - DISPLAY_BASE:TABLE9F_ADDR - DISPLAY_BASE + 512])
    if hashlib.sha256(cave_orig).hexdigest() != CAVE_ORIG_SHA256:
        raise ValueError(f"cave 区原字节与官方 V0110 不符：{hashlib.sha256(cave_orig).hexdigest()}")
    if hashlib.sha256(tbl80_orig).hexdigest() != TABLE80_ORIG_SHA256:
        raise ValueError("表 0x80 区原字节与官方 V0110 不符")
    if hashlib.sha256(tbl9f_orig).hexdigest() != TABLE9F_ORIG_SHA256:
        raise ValueError("表 0x9F 区原字节与官方 V0110 不符")
    # Table bytes are data; keep them out of the text engine's reach.
    t80 = bytes(codebook.tables[0x80])
    t9f = bytes(codebook.tables[0x9F])

    hook_p = Patch("DISPLAY", HOOK_ADDR, 4, HOOK_ORIG, hook, "hook",
                   f"文本入口 b {CAVE_ADDR:#x}")
    hooka_p = Patch("DISPLAY", HOOK_A_ADDR, 4, HOOK_A_ORIG, hook_a, "hook-a",
                    f"A 路 bl {caves['cavea_addr']:#x}（0x604243D4 前解码）")
    hookb_p = Patch("DISPLAY", HOOK_B_ADDR, 4, HOOK_B_ORIG, hook_b, "hook-b",
                    f"B 路 b {caves['caveb_addr']:#x}（SJIS 字节解码前）")
    cave_p = Patch("DISPLAY", CAVE_ADDR, len(cave), cave_orig[:len(cave)], cave, "cave",
                   "入口跳板 + A 路跳板")
    core_p = Patch("DISPLAY", CORE_ADDR, len(caves["core"]), core_orig,
                   caves["core"], "core", "共享解码核心")
    caveb_p = Patch("DISPLAY", caves["caveb_addr"], len(caves["caveb"]), caveb_orig,
                    caves["caveb"], "cave-b", "B 路字节解码跳板")
    t80_p = Patch("DISPLAY", TABLE80_ADDR, 512, tbl80_orig, t80, "table",
                  "0x80 码表")
    t9f_p = Patch("DISPLAY", TABLE9F_ADDR, TABLE9F_SIZE, tbl9f_orig[:TABLE9F_SIZE],
                  t9f[:TABLE9F_SIZE], "table", "0x9F 码表（现用 254 B）")
    display[HOOK_ADDR - DISPLAY_BASE:HOOK_ADDR - DISPLAY_BASE + 4] = hook
    display[HOOK_A_ADDR - DISPLAY_BASE:HOOK_A_ADDR - DISPLAY_BASE + 4] = hook_a
    display[HOOK_B_ADDR - DISPLAY_BASE:HOOK_B_ADDR - DISPLAY_BASE + 4] = hook_b
    display[CAVE_ADDR - DISPLAY_BASE:CAVE_ADDR - DISPLAY_BASE + len(cave)] = cave
    display[CORE_ADDR - DISPLAY_BASE:CORE_ADDR - DISPLAY_BASE + len(caves["core"])] = caves["core"]
    display[caves["caveb_addr"] - DISPLAY_BASE:
            caves["caveb_addr"] - DISPLAY_BASE + len(caves["caveb"])] = caves["caveb"]
    display[TABLE80_ADDR - DISPLAY_BASE:TABLE80_ADDR - DISPLAY_BASE + 512] = t80
    display[TABLE9F_ADDR - DISPLAY_BASE:TABLE9F_ADDR - DISPLAY_BASE + TABLE9F_SIZE] = t9f[:TABLE9F_SIZE]
    writes += [hook_p, hooka_p, hookb_p, cave_p, core_p, caveb_p, t80_p, t9f_p]

    # APRS limits only (MAIN).  PATH1..PATH4 stay factory text: their content is
    # the user's callsign+SSID in EEPROM, not a firmware routing label.
    if not args.no_aprs and not args.skip_aprs_code:
        aprs_slot_orig = main_img.read(APRS_TEXT_ADDR, 84)
        for i in range(4):
            slot = aprs_slot_orig[i * 21:(i + 1) * 21]
            if slot.rstrip(b" ") != f"PATH{i + 1}".encode():
                raise ValueError(f"APRS 值槽 {i + 1} 原文不符：{slot!r}")
        for addr, orig, new, desc in APRS_PATCHES:
            cur = main_img.read(addr, len(orig))
            if cur != orig:
                raise ValueError(f"APRS {addr:#x} 原字节不符：{cur.hex()} != {orig.hex()}")
            main_img.write(addr, new)
            writes.append(Patch("MAIN", addr, len(orig), orig, new, "aprs-code", desc))

    check_layout(writes)
    check_protected(writes, args.protected, "DISPLAY")
    check_protected(writes, args.protected_main, "MAIN")
    avoid_checked, conflicts = check_avoid(writes, args.avoid)
    hard = [c for c in conflicts
            if not ((c["contained"] and c["kind"].startswith("text:"))
                    or (c.get("source") == "SQ9PD"))]
    if hard and not args.overlap_warn:
        details = "; ".join(f"{c['module']} {c['addr']}+{c['length']} vs "
                            f"{c['file']} {c['avoid_start']}+{c['avoid_length']}"
                            for c in hard[:8])
        raise ValueError(f"禁写区间冲突 {len(hard)} 处：{details}")

    new_display_payload = bytes(display)
    new_main_payload = main_img.serialize()
    new_display_sfl = sfl_pack(display_sfl[:HEADER_SIZE], new_display_payload, "PC")
    new_main_sfl = sfl_pack(main_sfl[:HEADER_SIZE], new_main_payload, "MC")

    # Round-trip and manifest hashes.
    chk_display, chk_di = sfl_unpack(new_display_sfl)
    chk_main, chk_mi = sfl_unpack(new_main_sfl)
    if chk_display != new_display_payload:
        raise ValueError("DISPLAY SFL 往返不一致")
    if chk_main != new_main_payload:
        raise ValueError("MAIN SFL 往返不一致")
    chk_main_img = SRecImage(chk_main)

    # Final expected DISPLAY bytes: apply the writes in the order they were
    # made, so a label placed in another string's tail padding is accounted for.
    expected_display = bytearray(display_payload)
    for p in writes:
        if p.module == "DISPLAY":
            off = p.addr - DISPLAY_BASE
            expected_display[off:off + p.length] = p.new

    manifest_writes = []
    for p in sorted(writes, key=lambda q: (q.module, q.addr)):
        if p.module == "DISPLAY":
            off = p.addr - DISPLAY_BASE
            got = chk_display[off:off + p.length]
            want = bytes(expected_display[off:off + p.length])
        else:
            got = chk_main_img.read(p.addr, p.length)
            want = p.new
        if got != want:
            raise ValueError(f"{p.module} {p.addr:#x} 写入后字节不符")
        manifest_writes.append({
            "module": p.module, "addr": f"{p.addr:#x}", "length": p.length,
            "kind": p.kind, "desc": p.desc, "rows": p.rows, "source": p.source,
            "superseded": got != p.new,
            "orig_sha256": hashlib.sha256(p.orig).hexdigest(),
            "new_sha256": hashlib.sha256(p.new).hexdigest(),
            "orig_head": p.orig[:16].hex(), "new_head": p.new[:16].hex(),
        })

    # SQ9PD-owned text: record the exact bytes replaced.  DISPLAY entries are
    # NUL-terminated string tails; MAIN entries are fixed 21/13/20 B fields.
    sq9pd_writes = []
    sq9pd_main_writes = []
    for p in sorted(writes, key=lambda q: q.addr):
        if p.source != "SQ9PD":
            continue
        if p.module == "MAIN":
            sq9pd_main_writes.append({
                "module": "MAIN", "addr": f"{p.addr:#x}", "length": p.length,
                "rows": p.rows, "orig_hex": p.orig.hex(), "new_hex": p.new.hex(),
                "orig_sha256": hashlib.sha256(p.orig).hexdigest(),
                "new_sha256": hashlib.sha256(p.new).hexdigest(),
            })
            continue
        off = p.addr - DISPLAY_BASE
        if p.module != "DISPLAY" or off < 0 or off + p.length >= len(display_payload):
            raise ValueError(f"SQ9PD 写入 {p.addr:#x} 不在 DISPLAY 字符串区")
        if display_payload[off + p.length] != 0:
            raise ValueError(f"SQ9PD 写入 {p.addr:#x} 未在 NUL 终止前结束")
        sq9pd_writes.append({
            "addr": f"{p.addr:#x}", "length": p.length, "rows": p.rows,
            "orig_hex": p.orig.hex(), "new_hex": p.new.hex(),
            "orig_sha256": hashlib.sha256(p.orig).hexdigest(),
            "new_sha256": hashlib.sha256(p.new).hexdigest(),
            "nul_at": f"{p.addr + p.length:#x}",
            "within_string_only": True,
        })

    font_sfl = args.font_sfl or args.display_base
    font_payload, _ = sfl_unpack(font_sfl.read_bytes())
    if font_payload[0x2D0000:0x2D0004] != b"CJKT":
        raise ValueError("字体 SFL 的 0x2D0000 不是 CJKT 包")
    glyphs = glyph_check(font_payload[0x2D0010:], chars)
    if glyphs.get("checked") and glyphs["missing"]:
        raise ValueError(f"字体缺字：{''.join(glyphs['missing'])}")

    manifest = {
        "tool": "apply_cjk_text.py",
        "inputs": {
            "display": {"path": str(args.display_base),
                        "sha256": hashlib.sha256(display_sfl).hexdigest()},
            "main": {"path": str(args.main_base),
                     "sha256": hashlib.sha256(main_sfl).hexdigest()},
            "csv": {"path": str(args.csv),
                    "sha256": hashlib.sha256(args.csv.read_bytes()).hexdigest()},
        },
        "outputs": {
            "display": {"path": "FTX-1_DISPLAY_V0110.SFL",
                        "sha256": hashlib.sha256(new_display_sfl).hexdigest(),
                        "size": len(new_display_sfl), "crc": chk_di["crc"]},
            "main": {"path": "FTX-1_MAIN_V0113.SFL",
                     "sha256": hashlib.sha256(new_main_sfl).hexdigest(),
                     "size": len(new_main_sfl), "crc": chk_mi["crc"]},
        },
        "codebook": {
            "char_count": len(chars),
            "index_pool": [f"{x:02x}" for x in INDEX_POOL],
            "entries": [{"char": ch, "codepoint": f"U+{ord(ch):04X}",
                         "bytes": bytes(codebook.entries[ch]).hex()}
                        for ch in sorted(chars)],
        },
        "cave": {"addr": f"{CAVE_ADDR:#x}", "size": len(cave),
                 "cavea": f"{caves['cavea_addr']:#x}",
                 "core": {"addr": f"{CORE_ADDR:#x}", **core_info},
                 "caveb": {"addr": f"{caves['caveb_addr']:#x}", **caveb_info},
                 "table80": f"{TABLE80_ADDR:#x}", "table9f": f"{TABLE9F_ADDR:#x}",
                 "return": f"{RETURN_ADDR:#x}", **cave_info},
        "hooks": {
            "entry": {"addr": f"{HOOK_ADDR:#x}", "bytes": hook.hex(),
                      "target": f"{CAVE_ADDR:#x}"},
            "a_path": {"addr": f"{HOOK_A_ADDR:#x}", "bytes": hook_a.hex(),
                       "target": f"{caves['cavea_addr']:#x}",
                       "tail": f"{A_TAIL_ADDR:#x}"},
            "b_path": {"addr": f"{HOOK_B_ADDR:#x}", "bytes": hook_b.hex(),
                       "target": f"{caves['caveb_addr']:#x}"},
        },
        "free_zones": {"core": zone_core, "caveb": zone_b},
        "alignment": [
            {"addr": f"{p.addr:#x}", "module": p.module, "kind": p.kind,
             "rows": p.rows, "anchor": _visible_anchor(p.orig),
             "orig_visible": p.orig[_visible_anchor(p.orig):].hex(),
             "new_visible_start": _visible_anchor(p.new),
             "new_visible": p.new[_visible_anchor(p.new):].hex()}
            for p in writes
            if p.kind.startswith("text:") and _visible_anchor(p.orig) > 0
        ],
        "font": glyphs,
        "aprs": {"enabled": not args.no_aprs,
                 "code_patches": [{"addr": f"{a:#x}", "orig": o.hex(), "new": n.hex(),
                                   "desc": d} for a, o, n, d in APRS_PATCHES],
                 "text_slots": "factory PATH1..PATH4 unchanged (user EEPROM callsign+SSID)"},
        "writes": manifest_writes,
        "sq9pd_writes": sq9pd_writes,
        "sq9pd_main_writes": sq9pd_main_writes,
        "skipped": skipped,
        "notes": notes,
        "avoid_checked": avoid_checked,
        "avoid_conflicts": conflicts,
        "counts": {"applied_rows": sum(len(p.rows) for p in core_patches),
                   "writes": len(manifest_writes)},
    }

    (args.out_dir / "FTX-1_DISPLAY_V0110.SFL").write_bytes(new_display_sfl)
    (args.out_dir / "FTX-1_MAIN_V0113.SFL").write_bytes(new_main_sfl)
    (args.out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"display": manifest["outputs"]["display"],
                      "main": manifest["outputs"]["main"],
                      "counts": manifest["counts"],
                      "glyphs": glyphs,
                      "skipped": len(skipped)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
