"""Build the FXP-enabled MAIN V01-13 SFL (stock JP/USA, or the wideband USA/MARS base image).

    python -B build_fxp_main.py                          # -> build/main/FTX-1_MAIN_V0113.SFL
    python -B build_fxp_main.py --baseline mars.SFL -o FTX-1_MAIN_V0113-uv-wide-usa-mars.SFL

Input is a stock FTX-1_MAIN_V0113.SFL from Yaesu's official firmware package (stock/).  The
RX651 payload goes into the free flash right below the application limit, a second section
into the C2 dead-code hole, the CAT RPC gateway into the C4 dead-code hole (starting at
0xFFF7C880 to stay strictly disjoint from mic-func-cjk at 0xFFF7C600..0xFFF7C869), and every
hook replaces byte-verified original code.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from fxp_common import BUILD_DIR, STOCK_MAIN_SFL, find_rx_toolchain, rel, run, rx_tool  # noqa: E402
import sfl_image  # noqa: E402
from sfl_image import read_main  # noqa: E402,F401  (re-exported for the test-suite)
from sq9pd_apply import apply_sq9pd_main_records, load_sq9pd_data  # noqa: E402

FW_DIR = ROOT / "firmware"
FXP_RAM_LIMIT = 0x3F950  # 0x3F870 + the existing 224-byte FXP session

# Accepted MAIN V01-13 baseline SFLs (whole-file SHA-256): JP/CHN, USA, wideband USA/MARS base.
BASES = {
    "de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c",
    "d42f7d8614fb346906972ce95d9fc882102867f3ea5a551ea0c37d687d322410",
    "b4b5ac4b1dca2e7ab5d78de1f3dc2d793e329730bc5635a8b6d2c298fe769417",
}
MAIN_CODE = 0xFFF87DC2        # free flash below the stock application end
MAIN_APP_LIMIT = 0xFFF88000
C2_CODE = 0xFFF68BA0          # dead-code hole used for the second payload section
C2_LIMIT = 0xFFF69165
C4_CODE = 0xFFF7C880          # C4 dead-code hole above mic-func-cjk (0xFFF7C600..0xFFF7C869)
C4_LIMIT = 0xFFF7D4E4
STOCK_ZERO_END = 0xFFE9B7E0   # startup's BSS-zeroing end pointer; extended for the FXP session

HOOKS = (
    (0xFFF0CC47, "05e983f9", True, "_fxp_main_timer"),
    (0xFFEA12FB, "05c2630b", True, "_fxp_main_service_v316g"),
    (0xFFED60CB, "399b082e22", False, "fxp_main_command_v316i_hook"),
    (0xFFED7AF1, "fecef16c41", True, "fxp_main_voice_status_hook"),
    (0xFFED7F3F, "b981fbe27cb40100660ffe0e1f", True, "fxp_main_status_hook"),
    (0xFFED7904, "05d2c600", True, "fxp_main_20_periodic_hook"),
    (0xFFF0D076, "05a223ff", True, "_fxp_main_swr_open_hook"),
    (0xFFF0ED42, "0414efff", False, "fxp_custom_key_by_id_hook"),
    (0xFFF0EDC5, "0451daff", False, "fxp_custom_key_by_code_hook"),
    (0xFFF004F3, "04c5db00", False, "fxp_custom_softkey_enable_hook"),
    (0xFFF0F1CE, "04dff0ff", False, "fxp_custom_softkey_fmt_hook"),
    (0xFFF48E6B, "b88161012b11", False, "fxp_bridge_hri_hook"),
    (0xFFEA26EF, "755ef03bd200", False, "fxp_sci1_rx_e9_hook"),
    (0xFFEB7AE6, "04310000", False, "fxp_sci1_rx_e9_gate_hook"),
    (0xFFED566F, "7551203b0301", False, "fxp_m2d_len_e9_hook"),
    (0xFFED57F2, "7551f0215e", False, "fxp_d2m_rxlen_e9_hook"),
    (0xFFED5FDF, "7551f02159", False, "fxp_d2m_opset_e9_hook"),
    (0xFFED6089, "755ef02164", False, "fxp_d2m_disp_e9_hook"),
    (0xFFF0E4D5, "755ee92120044e96fa", False, "fxp_d2m_e9_special_hook"),
    (0xFFED524C, "fbe2efc80300", False, "fxp_m2d_handoff_success_hook"),
)

BRIDGE_BYTE_EDITS = (
    (0xFFF48EBD, "6111", "6211"),  # HRI RX whitelist: add 'Z' right after 'Y' (cmp #1 -> cmp #2)
    (0xFFED5528, "619e", "61ae"),  # SCI1 valid-command range: 0xE0..0xE8 -> 0xE0..0xE9
)

# Single custom PLUGINS button (0xEE): sq9pd's 70 IDs + 0xEE = 71 entries (max index 70)
BTN_COUNT_EDITS = (
    (0xFFF0C7F6, "755346", "755347"),  # cmp #70, r3 -> cmp #71, r3
    (0xFFF0CFEE, "755146", "755147"),  # cmp #70, r1 -> cmp #71, r1
    (0xFFF0D03E, "755446", "755447"),  # cmp #70, r4 -> cmp #71, r4
    (0xFFF0D0B7, "754245", "754246"),  # mov.l #69, r2 -> mov.l #70, r2
)


def read_rx_elf(path: Path) -> tuple[dict[str, dict[str, int | bytes]], dict[str, int]]:
    """Read the ELF32 RX sections and symbols needed by this fixed-layout builder."""
    image = path.read_bytes()
    if len(image) < 52 or image[:4] != b"\x7fELF" or image[4:6] != b"\x01\x01":
        raise ValueError(f"Unsupported RX ELF format: {path}")
    shoff = struct.unpack_from("<I", image, 32)[0]
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", image, 46)
    if shentsize < 40 or shnum == 0 or shstrndx >= shnum or shoff + shentsize * shnum > len(image):
        raise ValueError(f"Invalid RX ELF section table: {path}")
    headers = [struct.unpack_from("<IIIIIIIIII", image, shoff + i * shentsize) for i in range(shnum)]
    str_header = headers[shstrndx]
    shstr = image[str_header[4]:str_header[4] + str_header[5]]

    def get_string(table: bytes, offset: int) -> str:
        if offset >= len(table):
            return ""
        end = table.find(b"\0", offset)
        return table[offset:end if end >= 0 else len(table)].decode("ascii", "replace")

    sections: dict[str, dict[str, int | bytes]] = {}
    for header in headers:
        name = get_string(shstr, header[0])
        if not name:
            continue
        offset, size = header[4], header[5]
        if offset + size > len(image):
            raise ValueError(f"RX ELF section {name} is out of bounds")
        sections[name] = {
            "sh_type": header[1], "sh_flags": header[2], "sh_addr": header[3],
            "sh_offset": offset, "sh_size": size, "sh_link": header[6],
            "sh_entsize": header[9], "data": image[offset:offset + size],
        }

    symbols: dict[str, int] = {}
    for header in headers:
        if header[1] != 2 or header[9] < 16 or header[6] >= shnum:
            continue
        symbol_bytes = image[header[4]:header[4] + header[5]]
        string_header = headers[header[6]]
        strings = image[string_header[4]:string_header[4] + string_header[5]]
        for offset in range(0, len(symbol_bytes) - 15, header[9]):
            name_off, value, _size, _info, _other, _shndx = struct.unpack_from("<IIIBBH", symbol_bytes, offset)
            name = get_string(strings, name_off)
            if name:
                symbols[name] = value
    return sections, symbols


def branch(src: int, dst: int, link: bool, span: int) -> bytes:
    displacement = dst - src
    if not -(1 << 23) <= displacement < (1 << 23) or span < 4:
        raise ValueError(f"Invalid RX branch {src:#x} -> {dst:#x}")
    return bytes((0x05 if link else 0x04,)) + displacement.to_bytes(3, "little", signed=True) + b"\x03" * (span - 4)


def compile_fxp_main(
    toolchain: Path, work: Path, ram_precheck: bool = False
) -> tuple[bytes, bytes, bytes, dict[int, tuple[bytes, bytes]]]:
    """Assemble the RX651 adapter; returns (payload, c2 payload, c4 payload, {address: (original, replacement)})."""
    work.mkdir(parents=True, exist_ok=True)
    asm = work / "fxp_main.s"
    obj = work / "fxp_main.o"
    hooks = work / "fxp_main_hooks.o"
    elf = work / "fxp_main.elf"

    cflags = [
        "-S", "-Os", "-fno-tree-tail-merge", "-fno-tree-dominator-opts", "-fno-tree-reassoc",
        "-fno-jump-tables", "-fno-reorder-blocks", "-Wall", "-Wextra", "-Werror", "-ffreestanding", "-fno-unwind-tables",
    ]
    if ram_precheck:
        cflags.append("-DFXP_RAM_PRECHECK=1")
    run(rx_tool(toolchain, "gcc"), *cflags,
        "-I", "firmware", rel(FW_DIR / "fxp_main.c"), "-o", rel(asm))
    run(rx_tool(toolchain, "as"), rel(asm), "-o", rel(obj))
    run(rx_tool(toolchain, "as"), rel(FW_DIR / "fxp_main_hooks.S"), "-o", rel(hooks))
    run(rx_tool(toolchain, "ld"), "--relax", "-T", rel(FW_DIR / "fxp_main.ld"), rel(hooks), rel(obj), "-o", rel(elf))

    sections, symbols = read_rx_elf(elf)
    payload_sec = sections.get(".payload")
    c2_sec = sections.get(".c2")
    c4_sec = sections.get(".c4")
    if not payload_sec or payload_sec["sh_addr"] != MAIN_CODE:
        raise ValueError("Unexpected MAIN payload address")
    if not payload_sec["sh_size"] or MAIN_CODE + payload_sec["sh_size"] > MAIN_APP_LIMIT:
        raise ValueError(f"FXP MAIN payload ({payload_sec['sh_size']} B) exceeds limit ({MAIN_APP_LIMIT - MAIN_CODE} B)")
    if not c2_sec or c2_sec["sh_addr"] != C2_CODE:
        raise ValueError("Unexpected C2 payload address")
    if not c2_sec["sh_size"] or C2_CODE + c2_sec["sh_size"] > C2_LIMIT:
        raise ValueError(f"FXP C2 payload ({c2_sec['sh_size']} B) exceeds limit ({C2_LIMIT - C2_CODE} B)")
    if not c4_sec or c4_sec["sh_addr"] != C4_CODE:
        raise ValueError("Unexpected C4 payload address")
    if not c4_sec["sh_size"] or C4_CODE + c4_sec["sh_size"] > C4_LIMIT:
        raise ValueError(f"FXP C4 payload ({c4_sec['sh_size']} B) exceeds limit ({C4_LIMIT - C4_CODE} B)")
    for name, sec in sections.items():
        if name not in (".payload", ".c2", ".c4") and (sec["sh_flags"] & 2) and sec["sh_size"]:
            raise ValueError(f"Unexpected loadable section {name}")

    payload_data = payload_sec["data"]
    c2_data = c2_sec["data"]
    c4_data = c4_sec["data"]
    if not isinstance(payload_data, bytes) or not isinstance(c2_data, bytes) or not isinstance(c4_data, bytes):
        raise ValueError("RX ELF section data is unavailable")

    def symbol_value(name: str) -> int:
        if name not in symbols:
            raise ValueError(f"Missing RX ELF symbol {name}")
        return symbols[name]

    edits = {STOCK_ZERO_END: (struct.pack("<I", 0x3F440), struct.pack("<I", FXP_RAM_LIMIT))}
    for address, expected, link, symbol in HOOKS:
        original = bytes.fromhex(expected)
        target = symbol_value(symbol)
        in_main = MAIN_CODE <= target < MAIN_CODE + len(payload_data)
        in_c2 = C2_CODE <= target < C2_CODE + len(c2_data)
        in_c4 = C4_CODE <= target < C4_CODE + len(c4_data)
        if not (in_main or in_c2 or in_c4):
            raise ValueError(f"{symbol} ({target:#x}) outside MAIN/C2/C4 payloads")
        edits[address] = (original, branch(address, target, link, len(original)))

    # C symbols carry the RX ABI's leading underscore.
    btn_table = symbol_value("_fxp_custom_btn_table")
    count = 71
    if not C2_CODE <= btn_table <= C2_CODE + len(c2_data) - count:
        raise ValueError(f"fxp_custom_btn_table ({btn_table:#x}) outside C2 payload")
    expected_table = bytes.fromhex(load_sq9pd_data()["main"]["button_table_70_hex"]) + b"\xee"
    actual_table = c2_data[btn_table - C2_CODE: btn_table - C2_CODE + count]
    if actual_table != expected_table:
        raise ValueError("Unexpected 71-entry custom button table contents")
    if btn_table < 0xFF800000:
        raise ValueError(f"C2 table address {btn_table:#x} cannot be sign-extended from 24 bits")
    edits[0xFFF0CFF5] = (
        bytes.fromhex("fbe22ae6f0ff"),
        b"\xfb\xe2" + struct.pack("<I", btn_table),
    )
    edits[0xFFF0D297] = (
        bytes.fromhex("fbee2ae6f0"),
        b"\xfb\xee" + btn_table.to_bytes(4, "little")[:3],
    )
    for address, old_hex, new_hex in BTN_COUNT_EDITS:
        edits[address] = (bytes.fromhex(old_hex), bytes.fromhex(new_hex))
    for address, old_hex, new_hex in BRIDGE_BYTE_EDITS:
        edits[address] = (bytes.fromhex(old_hex), bytes.fromhex(new_hex))
    return payload_data, c2_data, c4_data, edits


def pack_image(
    baseline: bytes,
    output: Path,
    payload: bytes,
    c2_payload: bytes,
    edits: dict[int, tuple[bytes, bytes]],
    c4_payload: bytes = b"",
) -> str:
    """Apply sq9pd + FXP edits to the baseline S-records, insert payloads, re-encrypt and write."""
    if not payload or MAIN_CODE + len(payload) > MAIN_APP_LIMIT:
        raise ValueError("FXP MAIN payload exceeds the stock application erase block")
    if not c2_payload or C2_CODE + len(c2_payload) > C2_LIMIT:
        raise ValueError("FXP C2 payload exceeds the C2 dead-code hole")
    if c4_payload and C4_CODE + len(c4_payload) > C4_LIMIT:
        raise ValueError("FXP C4 payload exceeds the C4 dead-code hole")
    header, records = sfl_image.read_main(baseline)
    records = apply_sq9pd_main_records(records)

    changed = {address + i: pair for address, (old, new) in edits.items()
               for i, pair in enumerate(zip(old, new, strict=True))}
    c2_end = C2_CODE + len(c2_payload)
    c4_end = C4_CODE + len(c4_payload)
    seen = set()
    c2_seen = set()
    c4_seen = set()
    rebuilt = []
    for kind, address, data, _ in records:
        updated = bytearray(data)
        if kind == "3":
            for location in changed.keys() & range(address, address + len(data)):
                old, new = changed[location]
                if location in seen or data[location - address] != old:
                    raise ValueError(f"Unexpected byte at {location:#x}: got {data[location - address]:#04x}, want {old:#04x}")
                updated[location - address] = new
                seen.add(location)
            for location in range(max(address, C2_CODE), min(address + len(data), c2_end)):
                if location in changed:
                    raise ValueError(f"Hook overlaps C2 at {location:#x}")
                updated[location - address] = c2_payload[location - C2_CODE]
                c2_seen.add(location)
            for location in range(max(address, C4_CODE), min(address + len(data), c4_end)):
                if location in changed or location in c2_seen:
                    raise ValueError(f"Hook or C2 overlaps C4 at {location:#x}")
                updated[location - address] = c4_payload[location - C4_CODE]
                c4_seen.add(location)
            if address < MAIN_CODE + len(payload) and address + len(data) > MAIN_CODE:
                raise ValueError("MAIN payload overlaps a stock flash record")
        rebuilt.append((kind, address, bytes(updated), True))
    if seen != changed.keys():
        missing = sorted(hex(a) for a in changed.keys() - seen)
        raise ValueError(f"MAIN hook address missing from baseline: {missing[0]}")
    if len(c2_seen) != len(c2_payload):
        raise ValueError(f"C2 bytes missed S3 coverage: {len(c2_seen)} != {len(c2_payload)}")
    if len(c4_seen) != len(c4_payload):
        raise ValueError(f"C4 bytes missed S3 coverage: {len(c4_seen)} != {len(c4_payload)}")

    insert_at = next(i for i, record in enumerate(rebuilt) if record[1] == 0xFFFFFF00)
    _, last_address, last_data, _ = rebuilt[insert_at - 1]
    if last_address + len(last_data) != MAIN_CODE:
        raise ValueError("Unexpected end of the stock MAIN application")
    new_records = [("3", MAIN_CODE + offset, payload[offset:offset + 16], True)
                   for offset in range(0, len(payload), 16)]
    rebuilt[insert_at:insert_at] = new_records

    final = sfl_image.write_main(header, rebuilt)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(final)
    digest = hashlib.sha256(final).hexdigest()
    print(
        f"[+] {output.name}: {len(payload)}/{MAIN_APP_LIMIT - MAIN_CODE} B in MAIN flash, "
        f"{len(c2_payload)}/{C2_LIMIT - C2_CODE} B in C2, "
        f"{len(c4_payload)}/{C4_LIMIT - C4_CODE} B in C4, SHA-256={digest}"
    )
    return digest


def build_main_sfl(
    baseline_path: Path, out_path: Path, toolchain: Path, build_dir: Path, ram_precheck: bool = False
) -> str:
    baseline = baseline_path.read_bytes()
    if hashlib.sha256(baseline).hexdigest() not in BASES:
        raise ValueError(f"Unsupported MAIN V01-13 baseline: {baseline_path}")
    payload_data, c2_data, c4_data, edits = compile_fxp_main(toolchain, build_dir, ram_precheck)
    return pack_image(baseline, out_path, payload_data, c2_data, edits, c4_payload=c4_data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baseline", type=Path, default=STOCK_MAIN_SFL, help="Stock MAIN V01-13 SFL")
    ap.add_argument("--toolchain", type=Path, help="GNU-RX bin directory (default: $FXP_RX_TOOLCHAIN, tools/rx-toolchain/bin, or PATH)")
    ap.add_argument("--build-dir", type=Path, default=BUILD_DIR / "main")
    ap.add_argument("--ram-precheck", action="store_true", help="build a no-bridge RAM fill/verify diagnostic MAIN")
    ap.add_argument("-o", "--out", type=Path)
    args = ap.parse_args()
    default_out = BUILD_DIR / "main" / (
        "FTX-1_MAIN_V0113_RAM_PRECHECK.SFL" if args.ram_precheck else "FTX-1_MAIN_V0113.SFL"
    )
    build_main_sfl(
        args.baseline, args.out or default_out, args.toolchain or find_rx_toolchain(),
        args.build_dir, args.ram_precheck,
    )


if __name__ == "__main__":
    main()
