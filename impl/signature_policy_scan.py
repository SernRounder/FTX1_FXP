#!/usr/bin/env python3
from __future__ import annotations
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_OP_IMM, CS_OP_MEM, CS_OP_REG
from capstone.arm_const import ARM_REG_PC

sys.path.insert(0, str(Path(__file__).resolve().parent))
from elf32 import Elf32
from plugin_provenance import analyze_plugin_provenance

ROOT = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser()
parser.add_argument("--candidate", type=Path, required=True)
parser.add_argument("--manifest", type=Path, required=True)
parser.add_argument("--elf", type=Path, required=True)
parser.add_argument("--baseline", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--manual-range", action="append", default=[])
parser.add_argument("--plugin-source", type=Path)
args = parser.parse_args()
SFL = args.candidate
MANIFEST_PATH = args.manifest
ELF_PATH = args.elf
BASELINE_SFL = args.baseline
OUT = args.out
BASE = 0x60400000
MPL_LIMIT_ADDR = 0x604D13C4
FORBIDDEN = {
    0x6047C004: "loc_cpu",
    0x60479700: "unl_cpu",
    0x6047DA48: "kernel_malloc",
    0x6047DA6C: "kernel_free",
}
KNOWN_STOCK = {
    0x60400A54: "crc_init", 0x60400A9C: "crc_update",
    0x60402FA8: "cache_clean", 0x60403000: "cache_invalidate",
    0x6041669C: "time_us", 0x60423D64: "text_utf16",
    0x6046995C: "fopen", 0x60469E90: "fclose",
    0x6046A8F8: "fread", 0x60476694: "errno",
    0x6047AFB0: "get_mpl", 0x604625A0: "fill_rect",
    0x604448B8: "framebuffer", 0x604410D0: "restore_page",
    0x60476F80: "free",
}

sys.path.insert(0, str(ROOT / "tools"))
import sfl_tool

manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
packed = SFL.read_bytes()
payload, info = sfl_tool.unpack_sfl(packed)
baseline_packed = BASELINE_SFL.read_bytes()
baseline, baseline_info = sfl_tool.unpack_sfl(baseline_packed)
if not info["crc_matches"] or not baseline_info["crc_matches"]:
    raise ValueError("candidate or baseline CRC failed")
if hashlib.sha256(packed).hexdigest() != manifest["output"].get("sha256", manifest["output"].get("sfl_sha256")):
    raise ValueError("candidate identity differs from manifest")

writes = []
for item in manifest["writes"]:
    start = int(item["addr"], 16)
    end = start + int(item["size"])
    if start < BASE or end > BASE + len(payload):
        raise ValueError(f"stub write range is outside payload: {start:#x}-{end:#x}")
    writes.append((start, end, item))

elf = Elf32(ELF_PATH)
functions = []
for section in elf.sections:
    if section["type"] != 2:
        continue
    strings = elf._section_bytes(elf.sections[section["link"]])
    entry_size = section["entsize"] or 16
    raw = elf._section_bytes(section)
    for offset in range(0, len(raw), entry_size):
        name_off, value, size, info, _other, _shndx = struct.unpack_from(
            "<IIIBBH", raw, offset)
        if (info & 0x0F) != 2 or size == 0:
            continue
        start = value & ~1
        end = start + size
        mode = "Thumb" if value & 1 else "ARM"
        name = elf._string(strings, name_off) if name_off else "<anonymous>"
        if any(write_start <= start < end <= write_end
               for write_start, write_end, _ in writes):
            functions.append((start, end, mode, name))

code_ranges = [(start, end, mode, name) for start, end, mode, name in functions]
# Keep the executable .text boundary and exact function entries separate from
# manifest ranges.  A literal target is only trusted when both checks hold.
if args.plugin_source is not None:
    text_start, text_bytes = elf.section(".text")
    text_end = text_start + len(text_bytes)
else:
    text_start = text_end = 0
    text_bytes = b""
plugin_function_entries = {start: name for start, _end, _mode, name in functions
                           if text_start <= start < text_end}
manual_ranges = []
for item in args.manual_range:
    start_text, end_text, mode, label = item.split(":", 3)
    if mode not in ("ARM", "Thumb"):
        raise ValueError(f"invalid manual instruction state: {mode}")
    manual_ranges.append((int(start_text, 0), int(end_text, 0), mode, label))
for start, end, mode, name in manual_ranges:
    if not any(write_start <= start < end <= write_end
               for write_start, write_end, _ in writes):
        raise ValueError(f"manual executable range is not fully in a manifest write: {name}")
    code_ranges.append((start, end, mode, name))
code_ranges.sort()


def pc_value(address: int, mode: str) -> int:
    return address + 8 if mode == "ARM" else ((address + 4) & ~3)


def normalize_reg_name(name: str) -> str:
    return {"sb": "r9", "sl": "r10", "fp": "r11", "ip": "r12",
            "lr": "r14", "pc": "r15"}.get(name, name)


def reg_name(insn, operand):
    return normalize_reg_name(insn.reg_name(operand.reg).lower())


def in_forbidden(value: int | None):
    if value is None:
        return None
    return FORBIDDEN.get(value & ~1)


def reachable_instruction_addresses(instructions) -> set[int]:
    by_address = {insn.address: insn for insn in instructions}
    conditional = {"beq", "bne", "bcs", "bhs", "bcc", "blo", "bmi", "bpl", "bvs", "bvc",
                   "bhi", "bls", "bge", "blt", "bgt", "ble", "bal", "cbz", "cbnz"}
    pending = [instructions[0].address] if instructions else []
    reachable = set()
    while pending:
        address = pending.pop()
        if address in reachable or address not in by_address:
            continue
        reachable.add(address)
        insn = by_address[address]
        mnemonic = insn.mnemonic.lower().split(".")[0]
        next_address = insn.address + insn.size
        if mnemonic in ("b", *conditional) and insn.operands and insn.operands[0].type == CS_OP_IMM:
            target = int(insn.operands[0].imm) & ~1
            if target in by_address:
                pending.append(target)
            if mnemonic in conditional and next_address in by_address:
                pending.append(next_address)
        elif mnemonic in ("bx", "ldr") and insn.operands and (
                mnemonic == "bx" or (insn.operands[0].type == CS_OP_REG and
                                     insn.reg_name(insn.operands[0].reg).lower() in ("pc", "r15"))):
            continue
        elif mnemonic == "pop" and any(op.type == CS_OP_REG and reg_name(insn, op) in ("pc", "r15")
                                       for op in insn.operands):
            continue
        elif next_address in by_address:
            pending.append(next_address)
    return reachable


def read_word(address: int) -> int | None:
    offset = address - BASE
    if 0 <= offset <= len(payload) - 4:
        return struct.unpack_from("<I", payload, offset)[0]
    return None

raw_matches = []
for start, end, item in writes:
    data = payload[start-BASE:end-BASE]
    for target, name in FORBIDDEN.items():
        needle = struct.pack("<I", target)
        cursor = 0
        while True:
            offset = data.find(needle, cursor)
            if offset < 0:
                break
            raw_matches.append({"api": name, "target": f"0x{target:08X}",
                                "address": f"0x{start + offset:08X}",
                                "write_start": item["addr"], "bytes": needle.hex()})
            cursor = offset + 1

hits = {"direct_branches": [], "indirect_branches": [],
        "pc_relative_literals": [], "movw_movt": []}
unresolved_indirect = []
stock_calls = []
mpl_address_constructions = []
mpl_reads = []
scanned_code_bytes = 0
API_MEMBERS = {
    12: "get_back_fb", 16: "flip", 20: "fill_rect", 24: "draw_utf8",
    28: "poll_touch", 32: "poll_keys", 36: "pmccntr_read", 40: "delay_ticks",
    44: "pool_alloc", 48: "pool_avail", 52: "get_radio_state", 56: "exit_reboot",
    60: "get_offscreen_fb", 64: "blit_rect", 68: "fill_grad_v", 72: "fill_rrect_aa",
    76: "fill_circle_aa", 80: "draw_utf8_scale", 84: "frosted_rrect",
    88: "draw_text_aa", 92: "measure_text_aa", 96: "poll_encoder", 100: "pop_key_event",
    104: "get_touch_diag", 108: "get_uptime_ticks", 112: "get_main_msg_count",
    116: "check_canary", 120: "get_rtc_bcd", 124: "get_tz_index", 128: "sd_is_mounted",
    132: "sd_fopen", 136: "sd_fread", 140: "sd_fwrite", 144: "sd_fseek",
    148: "sd_fclose", 152: "sd_opendir", 156: "sd_readdir", 160: "sd_closedir",
    164: "get_gr2_back_fb", 168: "audiocap_arm", 172: "audiocap_disarm",
    176: "audiocap_status", 180: "get_fsx_mem_info",
    184: "enc_claim", 188: "back_pending", 192: "lang", 196: "mem_regions",
}
plugin_api_functions: set[str] = set()
api_parameter_positions: dict[str, set[int]] = {}
data_parameter_positions: dict[str, set[int]] = {}
if args.plugin_source is not None:
    source_text = args.plugin_source.read_text(encoding="utf-8")
    source_text = re.sub(r"__attribute__\s*\(\(.*?\)\)", "", source_text, flags=re.S)
    definition_re = re.compile(
        r"(?m)^\s*(?:static\s+)?[\w\s\*]+?\b([A-Za-z_]\w*)\s*"
        r"\(([^;{}]*)\)\s*\{"
    )
    for match in definition_re.finditer(source_text):
        params = [part.strip() for part in match.group(2).split(",")]
        pointer_positions = {i for i, param in enumerate(params) if "*" in param}
        positions = {i for i, param in enumerate(params)
                     if re.search(r"\bconst\s+fsx_api_t\s*\*", param)}
        if positions:
            api_parameter_positions[match.group(1)] = positions
        # Framebuffer handles are integer ABI values but behave as pointers in
        # plugin rendering helpers, so keep their non-API data provenance.
        framebuffer_positions = {i for i, param in enumerate(params)
                                 if re.search(r"\b(?:fb|off_fb)\b", param)}
        other_pointer_positions = (pointer_positions - positions) | framebuffer_positions
        if other_pointer_positions:
            data_parameter_positions[match.group(1)] = other_pointer_positions
    plugin_api_functions = set(api_parameter_positions)
plugin_api_calls = []
unapproved_plugin_indirect = []
plugin_resolved_const_targets = []
plugin_api_parameter_signature_seeds = []
for start, end, mode, label in code_ranges:
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM if mode == "ARM" else CS_MODE_THUMB)
    decoder.detail = True
    instructions = list(decoder.disasm(payload[start-BASE:end-BASE], start))
    if not instructions:
        raise ValueError(f"no instructions decoded in {label} {start:#x}-{end:#x}")
    reachable_instructions = reachable_instruction_addresses(instructions)
    instruction_by_address = {insn.address: insn for insn in instructions}
    scanned_code_bytes += sum(insn.size for insn in instructions)
    values: dict[str, int | None] = {}
    low_parts: dict[str, tuple[int, int]] = {}
    api_values: dict[str, tuple[str, int]] = {}
    if args.plugin_source is not None and label in plugin_api_functions:
        api_values["r0"] = ("api_ptr", 0)
    for insn in instructions:
        mnemonic = insn.mnemonic.lower().split(".")[0]
        operands = insn.operands
        branch_reg = None
        branch_imm = None
        if mnemonic in ("b", "bl", "blx", "bx", "beq", "bne", "bcs", "bhs", "bcc", "blo",
                        "bmi", "bpl", "bvs", "bvc", "bhi", "bls", "bge", "blt", "bgt", "ble",
                        "bal", "cbz", "cbnz") and operands:
            if operands[0].type == CS_OP_IMM:
                branch_imm = int(operands[0].imm) & 0xFFFFFFFF
                api = in_forbidden(branch_imm)
                if api:
                    hits["direct_branches"].append({"api": api, "source": f"0x{insn.address:08X}",
                                                     "state": mode, "mnemonic": insn.mnemonic,
                                                     "target": f"0x{branch_imm:08X}", "range": label})
            elif operands[0].type == CS_OP_REG and mnemonic in ("blx", "bx"):
                branch_reg = reg_name(insn, operands[0])
                value = values.get(branch_reg)
                api = in_forbidden(value)
                if api:
                    hits["indirect_branches"].append({"api": api, "source": f"0x{insn.address:08X}",
                                                       "state": mode, "mnemonic": insn.mnemonic,
                                                       "register": branch_reg, "target": f"0x{value:08X}",
                                                       "range": label})
                api_value = api_values.get(branch_reg)
                if args.plugin_source is not None and insn.address in reachable_instructions:
                    if api_value and api_value[0] == "api_fn":
                        plugin_api_calls.append({"source": f"0x{insn.address:08X}", "state": mode,
                                                 "mnemonic": insn.mnemonic, "register": branch_reg,
                                                 "api_member": API_MEMBERS[api_value[1]],
                                                 "api_offset": f"0x{api_value[1]:02X}", "range": label})
                    elif not (mnemonic == "bx" and branch_reg in ("lr", "r14")):
                        unapproved_plugin_indirect.append({"source": f"0x{insn.address:08X}",
                                                            "state": mode, "mnemonic": insn.mnemonic,
                                                            "register": branch_reg, "resolved_target": value,
                                                            "api_provenance": api_value, "range": label})
                elif mnemonic in ("bx", "blx") and not api and value is None and not (
                        mnemonic == "bx" and branch_reg in ("lr", "r14")):
                    unresolved_indirect.append({"source": f"0x{insn.address:08X}",
                                                "state": mode, "mnemonic": insn.mnemonic,
                                                "register": branch_reg, "range": label})

        # Record exact calls to stock entry points, including indirect targets resolved above.
        call_target = branch_imm
        if branch_reg is not None:
            call_target = values.get(branch_reg)
        if mnemonic in ("b", "bl", "blx", "bx", "beq", "bne", "bcs", "bhs", "bcc", "blo",
                        "bmi", "bpl", "bvs", "bvc", "bhi", "bls", "bge", "blt", "bgt", "ble", "bal") and \
                call_target is not None and (call_target & ~1) in KNOWN_STOCK:
            stock_calls.append({"site": f"0x{insn.address:08X}",
                                "transfer": "tail" if not mnemonic.startswith("bl") else "call",
                                "mnemonic": insn.mnemonic,
                                "target": f"0x{call_target & ~1:08X}",
                                "name": KNOWN_STOCK[call_target & ~1],
                                "state": mode,
                                "r0_r3_before_call": {f"r{i}": values.get(f"r{i}") for i in range(4)},
                                "range": label})

        if mnemonic == "movw" and len(operands) >= 2 and operands[0].type == CS_OP_REG and operands[1].type == CS_OP_IMM:
            destination = reg_name(insn, operands[0])
            low = int(operands[1].imm) & 0xFFFF
            values[destination] = low
            api_values.pop(destination, None)
            low_parts[destination] = (low, insn.address)
            continue
        if mnemonic == "movt" and len(operands) >= 2 and operands[0].type == CS_OP_REG and operands[1].type == CS_OP_IMM:
            destination = reg_name(insn, operands[0])
            high = int(operands[1].imm) & 0xFFFF
            api_values.pop(destination, None)
            old = values.get(destination)
            if old is not None:
                value = (old & 0xFFFF) | (high << 16)
                values[destination] = value
                api = in_forbidden(value)
                if api:
                    low_info = low_parts.get(destination)
                    hits["movw_movt"].append({"api": api,
                                              "source": f"0x{low_info[1] if low_info else insn.address:08X}",
                                              "movt": f"0x{insn.address:08X}",
                                              "target": f"0x{value:08X}", "range": label})
                if value == MPL_LIMIT_ADDR:
                    mpl_address_constructions.append({"kind": "movw_movt", "source": f"0x{low_parts.get(destination, (0, insn.address))[1]:08X}",
                                                      "target": f"0x{value:08X}", "range": label})
            else:
                values[destination] = None
            continue

        # Resolve PC-relative literal loads and reads through constructed absolute pointers.
        if mnemonic.startswith("ldr") and operands and operands[0].type == CS_OP_REG:
            destination = reg_name(insn, operands[0])
            memory = next((op.mem for op in operands if op.type == CS_OP_MEM), None)
            if memory is not None and memory.base == ARM_REG_PC:
                cell = pc_value(insn.address, mode) + int(memory.disp)
                literal = read_word(cell)
                values[destination] = literal
                api_values.pop(destination, None)
                if literal is not None and in_forbidden(literal):
                    hits["pc_relative_literals"].append({"api": in_forbidden(literal),
                                                          "source": f"0x{insn.address:08X}",
                                                          "literal_cell": f"0x{cell:08X}",
                                                          "target": f"0x{literal:08X}",
                                                          "range": label})
                if literal == MPL_LIMIT_ADDR:
                    mpl_address_constructions.append({"kind": "pc_relative_literal", "source": f"0x{insn.address:08X}",
                                                      "literal_cell": f"0x{cell:08X}", "target": f"0x{literal:08X}",
                                                      "range": label})
            elif memory is not None:
                base_reg = normalize_reg_name(insn.reg_name(memory.base).lower()) if memory.base else None
                base_value = values.get(base_reg) if base_reg else None
                api_base = api_values.get(base_reg) if base_reg else None
                if base_value == MPL_LIMIT_ADDR:
                    mpl_reads.append({"site": f"0x{insn.address:08X}", "state": mode,
                                      "base": f"0x{base_value:08X}", "range": label})
                values[destination] = None
                if api_base and api_base[0] == "api_ptr" and memory.index == 0:
                    member_offset = api_base[1] + int(memory.disp)
                    if member_offset in API_MEMBERS:
                        api_values[destination] = ("api_fn", member_offset)
                    else:
                        api_values.pop(destination, None)
                else:
                    api_values.pop(destination, None)
            else:
                values[destination] = None
                api_values.pop(destination, None)
            continue

        # Track register copies, ADR, and simple immediate arithmetic for indirect calls.
        handled = False
        if mnemonic in ("mov", "movs") and len(operands) >= 2 and operands[0].type == CS_OP_REG:
            destination = reg_name(insn, operands[0])
            source = operands[1]
            if source.type == CS_OP_REG:
                source_reg = reg_name(insn, source)
                values[destination] = values.get(source_reg)
                if source_reg in api_values:
                    api_values[destination] = api_values[source_reg]
                else:
                    api_values.pop(destination, None)
            elif source.type == CS_OP_IMM:
                values[destination] = int(source.imm) & 0xFFFFFFFF
                api_values.pop(destination, None)
            else:
                values[destination] = None
                api_values.pop(destination, None)
            handled = True
        elif mnemonic == "adr" and len(operands) >= 2 and operands[0].type == CS_OP_REG and operands[1].type == CS_OP_IMM:
            destination = reg_name(insn, operands[0])
            values[destination] = int(operands[1].imm) & 0xFFFFFFFF
            api_values.pop(destination, None)
            handled = True
        elif mnemonic in ("add", "addw", "sub", "subw") and len(operands) >= 3 and operands[0].type == CS_OP_REG:
            destination = reg_name(insn, operands[0])
            source = operands[1]
            amount = operands[2]
            if source.type == CS_OP_REG and amount.type == CS_OP_IMM and values.get(reg_name(insn, source)) is not None:
                old = int(values[reg_name(insn, source)])
                delta = int(amount.imm)
                values[destination] = (old - delta if mnemonic.startswith("sub") else old + delta) & 0xFFFFFFFF
            else:
                values[destination] = None
            if source.type == CS_OP_REG and amount.type == CS_OP_IMM:
                source_reg = reg_name(insn, source)
                source_api = api_values.get(source_reg)
                if source_api and source_api[0] == "api_ptr":
                    delta = int(amount.imm)
                    offset = source_api[1] - delta if mnemonic.startswith("sub") else source_api[1] + delta
                    if 0 <= offset < 192:
                        api_values[destination] = ("api_ptr", offset)
                    else:
                        api_values.pop(destination, None)
                else:
                    api_values.pop(destination, None)
            else:
                api_values.pop(destination, None)
            handled = True
        if handled:
            continue

        # Drop values for all other destination registers conservatively.
        try:
            _, writes_regs = insn.regs_access()
        except Exception:
            writes_regs = []
        following = instruction_by_address.get(insn.address + insn.size)
        pop_returns = following is not None and following.mnemonic.lower().split(".")[0] == "bx" and \
            following.operands and following.operands[0].type == CS_OP_REG and \
            reg_name(following, following.operands[0]) in ("lr", "r14")
        return_pop = mnemonic == "pop" and (pop_returns or any(
            op.type == CS_OP_REG and reg_name(insn, op) in ("pc", "r15") for op in operands))
        for register in writes_regs:
            name = insn.reg_name(register).lower()
            values.pop(name, None)
            if not return_pop:
                api_values.pop(name, None)
            low_parts.pop(name, None)
        if mnemonic in ("bl", "blx"):
            for name in ("r0", "r1", "r2", "r3", "r12"):
                values.pop(name, None)
                api_values.pop(name, None)
                low_parts.pop(name, None)

if args.plugin_source is not None:
    (plugin_api_calls, unapproved_plugin_indirect, plugin_resolved_const_targets,
     plugin_api_parameter_signature_seeds) = analyze_plugin_provenance(
        payload, BASE, elf, code_ranges, functions, api_parameter_positions,
        data_parameter_positions,
    )
    unresolved_indirect = list(unapproved_plugin_indirect)

# MPL-specific analysis is not part of the FSX patch policy.
baseline_limit = None
candidate_limit = None
mpl_address_constructions = []
mpl_reads = []

result = {
    "status": "signature-policy-pass" if not any(hits.values()) and not raw_matches and
    (args.plugin_source is None or not unresolved_indirect) and not unapproved_plugin_indirect else "signature-policy-fail",
    "candidate_sfl_sha256": hashlib.sha256(packed).hexdigest(),
    "elf_sha256": hashlib.sha256(ELF_PATH.read_bytes()).hexdigest(),
    "forbidden_apis": {f"0x{address:08X}": name for address, name in FORBIDDEN.items()},
    "manifest_write_range_count": len(writes),
    "elf_function_range_count": len(functions),
    "manual_patch_code_range_count": len(manual_ranges),
    "disassembled_code_ranges": [{"start": f"0x{start:08X}", "end_exclusive": f"0x{end:08X}",
                                   "state": mode, "label": label}
                                  for start, end, mode, label in code_ranges],
    "scanned_code_bytes": scanned_code_bytes,
    "raw_forbidden_address_words": raw_matches,
    "forbidden_instruction_hits": hits,
    "unresolved_indirect_transfers": unresolved_indirect,
    "plugin_api_call_count": len(plugin_api_calls),
    "plugin_api_calls": plugin_api_calls,
    "plugin_resolved_const_targets": plugin_resolved_const_targets,
    "plugin_api_parameter_signature_seeds": plugin_api_parameter_signature_seeds,
    "unapproved_plugin_indirect_transfers": unapproved_plugin_indirect,
    "plugin_api_functions_from_source": sorted(plugin_api_functions),
    "stock_api_calls": stock_calls,
    "mpl_limit": {"address": f"0x{MPL_LIMIT_ADDR:08X}", "baseline_value": baseline_limit,
                   "candidate_value": candidate_limit,
                   "address_constructions": mpl_address_constructions,
                   "memory_reads": mpl_reads},
}
OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(json.dumps({key: result[key] for key in (
    "status", "manifest_write_range_count", "elf_function_range_count",
    "manual_patch_code_range_count", "scanned_code_bytes", "raw_forbidden_address_words",
    "forbidden_instruction_hits", "unresolved_indirect_transfers", "plugin_api_call_count",
    "plugin_api_calls", "unapproved_plugin_indirect_transfers", "mpl_limit")}, indent=2))
if result["status"] != "signature-policy-pass":
    raise SystemExit(1)
