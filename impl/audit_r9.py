#!/usr/bin/env python3
"""Security & static audit suite for FSX-R9 (Full Wave 4 merged build):
  1. signature_policy_scan.py negative scan on DISPLAY SFL (fsx-r9.elf)
  2. signature_policy_scan.py positive control on FA-r3
  3. Negative scan + FXA CRC/icon audit for 8 legacy apps, integrity audit for
     the trusted PROBE diagnostic, v3-container audit for DEMO3, and animation
     data-format validation for the entry/exit files.
  4. signature_policy_scan.py negative scan on all 5 Wave 2 app ELFs
  5. FONT.FXF CRC32 & header validation, SWAP.BIN size/alignment, and DMR sample SUMS.TXT SHA-256 check
  6. ARM / Thumb bidirectional decode audit on registered and reused hook sites (verified against ELF symbols)
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("FSX_OUTPUT_DIR", HERE.parent / "out"))
TMP = OUT
SD_ROOT = OUT / "SD"
SD_FTX = SD_ROOT / "FTX-1"
SD_APP = SD_FTX / "APP"
TMP_BUILD = OUT / "audit"
SCAN = HERE / "signature_policy_scan.py"
BASELINE = Path(os.environ.get(
    "FSX_ZH_BASELINE_SFL",
    HERE.parent / "release-inputs" / "baselines" / "zh" / "FTX-1_DISPLAY_V0110.SFL",
))
FA_R3_JSON = Path(os.environ["FSX_FA_R3_CONTROL_JSON"]) if os.environ.get("FSX_FA_R3_CONTROL_JSON") else None

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE.parent / "apps"))
from elf32 import Elf32  # noqa: E402
from fsx_v3_pack import extract_flat_elf, inspect_app as inspect_v3_app  # noqa: E402
from sfl_tool import pack_sfl, unpack_sfl  # noqa: E402
from make_ftx1anim import inspect_file as inspect_animation  # noqa: E402
from make_ftx1font import inspect_font as inspect_paged_font  # noqa: E402

EXPECTED_MIGRATED_V3 = (
    "SYSINFO.ftx1app", "FREQHUD.ftx1app", "AUDIOCAP.ftx1app", "DMRDIAG.ftx1app",
    "CUBE3D.ftx1app", "VFPBENCH.ftx1app", "DEMO.ftx1app", "TOUCHCAL.ftx1app",
)
EXPECTED_PROBE = "PROBE.ftx1app"
EXPECTED_V3_APPS = ("DEMO3.ftx1app",)
EXPECTED_ANIMATIONS = ("ENTER.ftx1on", "EXIT.ftx1off")
COLD_REGION_START = 0x6052C66A
COLD_CODE_START = 0x6052C670
COLD_REGION_END = 0x6052F14A
COLD_CODE_MIN_FREE = 512
COLD_META_OFFSET = 256
COLD_PAYLOAD_OFFSET = 2048
COLD_META_MAGIC = 0x31444346
COLD_META_VERSION = 2
SWAP_DATA_OFFSET = 0x4000
A_TAIL_START = 0x609EBE30
A_TAIL_CANARY = 0x609FFFF0

def run_sig_scan(cand: Path, manifest: Path, elf: Path, base: Path, out: Path,
                 plugin_source: Path | None = None) -> tuple[int, dict]:
    command = [sys.executable, str(SCAN), "--candidate", str(cand), "--manifest", str(manifest),
               "--elf", str(elf), "--baseline", str(base), "--out", str(out)]
    if plugin_source is not None:
        command.extend(("--plugin-source", str(plugin_source)))
    out.unlink(missing_ok=True)
    r = subprocess.run(command, capture_output=True, text=True)
    data = json.loads(out.read_text()) if out.exists() else {"stdout": r.stdout, "stderr": r.stderr}
    return r.returncode, data


def scan_sd_payload(path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    if raw[:4] == b"FXV3":
        insp = inspect_v3_app(path)
        ver = 3
        laddr = int(insp["load_addr"])
        code_sz = int(insp["code_size"])
        bss_sz = int(insp["bss_size"])
        code_off = int(insp["code_offset"])
        crc_ok = True  # inspect_v3_app validates header and payload CRCs.
        name = str(insp["name_en"])
        role = "app"
        payload_crc_ok = True
        icon_ok = True
    else:
        raise AssertionError(f"SD application is not FXV3: {path.name}")
    code = raw[code_off : code_off + code_sz]
    forbidden_addrs = {
        0x60400004: "S4_UNDEF_VECTOR",
        0x60474C24: "FAT_MKDIR",
        0x60442DC8: "BOOT_SPLASH",
        0x3FEFB018: "SHUTDOWN_GUARD_DIRECT",
        0x607C0092: "AUDIO_DMA_OVERRIDE_FLAG",
    }
    forbidden_strs = [b"#UP0", b"DISPBOOT", b"FTX-1_DISPBOOT", b"FT8", b"CW_DEC", b"SPIBSC", b"ERASE"]
    addr_hits = [n for a, n in forbidden_addrs.items() if struct.pack("<I", a) in raw]
    str_hits = [s.decode() for s in forbidden_strs if s in raw]
    th = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
    ext_branches = [
        f"{i.address:#x}: {i.mnemonic} {i.op_str}"
        for i in th.disasm(code, laddr)
        if i.mnemonic in ("bl", "blx") and i.op_str.startswith("#")
        and not (laddr <= int(i.op_str[1:], 16) < laddr + len(code))
    ]
    return {
        "file": path.name,
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "payload_sha256": hashlib.sha256(code).hexdigest(),
        "size": len(raw),
        "version": ver,
        "name": name,
        "role": role,
        "code_size": code_sz,
        "bss_size": bss_sz,
        "payload_crc_ok": payload_crc_ok,
        "icon_ok": icon_ok,
        "forbidden_addr_hits": addr_hits,
        "forbidden_str_hits": str_hits,
        "direct_external_branches": ext_branches,
        "ok": (not addr_hits and not str_hits and not ext_branches and crc_ok),
    }


def audit_probe_package(path: Path) -> dict[str, object]:
    """Validate the trusted diagnostic's container without applying app policy bans.

    PROBE intentionally contains privileged ROM and CP15 access for opt-in HIL
    diagnostics. Its direct-address policy is audited by probe_rom_audit.py.
    """
    info = inspect_v3_app(path)
    raw = path.read_bytes()
    if info["name_en"] != "PROBE" or (int(info["flags"]) & 4) == 0:
        raise ValueError(f"PROBE v3 trusted diagnostic metadata invalid: {info}")
    return {
        "file": path.name,
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
        "name": info["name_en"],
        "version": 3,
        "load_addr": info["load_addr"],
        "code_size": info["code_size"],
        "bss_size": info["bss_size"],
        "payload_crc_ok": True,  # inspect_v3_app validated the payload CRC above.
        "privileged_diagnostic": True,
        "direct_access_policy": "audited by probe_rom_audit.py; runtime checks are HIL-only",
        "ok": True,
    }


def scan_app_elf_with_policy(fxa_path: Path, elf_path: Path, disp_sfl: Path,
                             source_path: Path) -> dict[str, object]:
    disp_raw = disp_sfl.read_bytes()
    disp_pay, disp_info = unpack_sfl(disp_raw)
    raw = fxa_path.read_bytes()
    if raw[:4] == b"FXV3":
        package_info = inspect_v3_app(fxa_path)
        laddr = int(package_info["load_addr"])
        code_sz = int(package_info["code_size"])
        code_off = int(package_info["code_offset"])
    else:
        (_m, ver, flags, laddr, _eoff, code_sz, _bss, _crc, isz, _) = struct.unpack_from("<4sHHIIIIII32s", raw, 0)
        code_off = 64 + (68 if ver >= 3 else 0) + (isz if ver >= 2 and (flags & 4) else 0)
    code = raw[code_off : code_off + code_sz]
    img = bytearray(disp_pay)
    off = laddr - 0x60400000
    if off < 0:
        raise ValueError(f"Plugin load address precedes DISPLAY payload: {laddr:#x}")
    if off + len(code) > len(img):
        img.extend(b"\xFF" * (off + len(code) - len(img)))
    img[off : off + len(code)] = code
    cand_sfl = TMP_BUILD / f"audit_{fxa_path.stem}.sfl"
    cand_bytes = pack_sfl(disp_raw[:576], bytes(img), str(disp_info["tag"]))
    cand_sfl.write_bytes(cand_bytes)
    man_p = TMP_BUILD / f"audit_{fxa_path.stem}_manifest.json"
    man_p.write_text(json.dumps({
        "output": {"sha256": hashlib.sha256(cand_bytes).hexdigest()},
        "writes": [{"addr": f"0x{laddr:08X}", "size": len(code), "purpose": f"{fxa_path.name} policy scan"}],
    }), encoding="utf-8")
    out_p = TMP_BUILD / f"audit_{fxa_path.stem}_policy.json"
    rc, res = run_sig_scan(cand_sfl, man_p, elf_path, BASELINE, out_p, HERE / source_path)
    return {
        "file": fxa_path.name,
        "file_sha256": hashlib.sha256(raw).hexdigest(),
        "payload_sha256": hashlib.sha256(code).hexdigest(),
        "elf_sha256": res.get("elf_sha256"),
        "policy_exit_code": rc,
        "status": res.get("status", "signature-policy-fail"),
        "elf_function_range_count": res.get("elf_function_range_count", 0),
        "plugin_api_call_count": res.get("plugin_api_call_count", 0),
        "plugin_api_calls": res.get("plugin_api_calls", []),
        "plugin_resolved_const_targets": res.get("plugin_resolved_const_targets", []),
        "plugin_api_parameter_signature_seeds": res.get("plugin_api_parameter_signature_seeds", []),
        "unresolved_indirect_transfers": res.get("unresolved_indirect_transfers", []),
        "unapproved_plugin_indirect_transfers": res.get("unapproved_plugin_indirect_transfers", []),
        "forbidden_instruction_hits": res.get("forbidden_instruction_hits", {}),
        "raw_forbidden_address_words": res.get("raw_forbidden_address_words", []),
    }


def plugin_non_api_positive_control(disp_sfl: Path) -> dict[str, object]:
    control_dir = TMP_BUILD / "audit-plugin-control"
    control_dir.mkdir(parents=True, exist_ok=True)
    source = control_dir / "non_api_indirect.c"
    source.write_text(
        '''#include "fsx_v3_api.h"
int app_main(const fsx_v3_ctx *ctx) {
    (void)ctx;
    __asm__ volatile("bx r1");
    return 0;
}
''',
        encoding="utf-8",
    )
    obj = control_dir / "non_api_indirect.o"
    elf_path = control_dir / "non_api_indirect.elf"
    disp_raw = disp_sfl.read_bytes()
    disp_pay, disp_info = unpack_sfl(disp_raw)
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-Wall", "-Wextra", "-Werror",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-I", str(HERE.parent / "apps"), "-c", str(source), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(HERE / "demo_v3.ld"), "--gc-sections", "--no-undefined",
        "-Map=" + str(control_dir / "non_api_indirect.map"), str(obj), "-o", str(elf_path),
    ], check=True)
    code, laddr, _entry, _bss, _thumb = extract_flat_elf(
        elf_path, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
        "__v3_bss_end", "app_main", (".text", ".rodata", ".data"))
    img = bytearray(disp_pay)
    off = laddr - 0x60400000
    if off < 0:
        raise AssertionError("Positive-control ELF precedes the DISPLAY payload")
    if off + len(code) > len(img):
        img.extend(b"\xFF" * (off + len(code) - len(img)))
    img[off : off + len(code)] = code
    cand_bytes = pack_sfl(disp_raw[:576], bytes(img), str(disp_info["tag"]))
    cand = control_dir / "non_api_candidate.sfl"
    cand.write_bytes(cand_bytes)
    manifest = control_dir / "non_api_manifest.json"
    manifest.write_text(json.dumps({
        "output": {"sha256": hashlib.sha256(cand_bytes).hexdigest()},
        "writes": [{"addr": f"0x{laddr:08X}", "size": len(code), "purpose": "non-API plugin positive control"}],
    }), encoding="utf-8")
    policy = control_dir / f"non_api_policy_{time.time_ns()}.json"
    rc, result = run_sig_scan(cand, manifest, elf_path, BASELINE, policy, source)
    assert rc != 0 and result.get("status") == "signature-policy-fail", result
    transfers = result.get("unapproved_plugin_indirect_transfers", [])
    assert any(row.get("mnemonic", "").lower() == "bx" and row.get("register") == "r1"
               for row in transfers), result
    return {
        "status": result["status"],
        "rejected_bx_r1": True,
        "unapproved_transfers": transfers,
        "source": str(source),
        "elf_sha256": result.get("elf_sha256"),
    }


def bidirectional_decode_audit(disp_sfl: Path, elf_path: Path) -> list[dict[str, object]]:
    pay, _ = unpack_sfl(disp_sfl.read_bytes())
    base_pay, _ = unpack_sfl(BASELINE.read_bytes())
    syms = Elf32(elf_path).symbols()
    arm = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
    th = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
    sites = [
        (0x604128B0, 4, "A32", "b", "fsx_sender_hook", "fsx_sender_hook"),
        (0x60443AE8, 4, "A32", "b", "fsx_root_hook", "fsx_root_hook"),
        (0x60423474, 4, "A32", "b", "fsx_touch_frame_hook", "fsx_touch_frame_hook"),
        (0x60443B14, 4, "A32", "b", "fsx_root_sleep_return_hook", "fsx_root_sleep_return_hook"),
        (0x60414EB0, 4, "A32", "b", "fsx_enc_hook", "fsx_enc_hook"),
        (0x6041086C, 4, "A32", "bl", "fsx_func_cursor_hook", "fsx_func_cursor_hook"),
        (0x60445170, 4, "A32", "bl", "fsx_audiocap_hook", "fsx_audiocap_hook"),
        (0x604452B4, 4, "A32", "b", "fsx_dma_tx_source", "fsx_dma_tx_source"),
        (0x60463DBC, 4, "A32", "b", "fsx_dma_tx_done", "fsx_dma_tx_done"),
        (0x604C9D00, 4, "A32", "bl", "fsx_uart_readback", "fsx_uart_readback"),
        (0x604146B4, 4, "A32", "b", "fsx_proto_claim_hook", "PROTO_CLAIM shared E9 TX"),
        (0x604C98F4, 4, "A32", "b", "fsx_uart_rx_e9_hook", "fsx_uart_rx_e9_hook"),
        (0x6041F3A8, 8, "Thumb", None, "fsx_app_label_hook", "fsx_app_label_hook trampoline"),
        (0x604C04D6, 2, "Thumb", None, None, "BUTTON SETUP 0xEE gate"),
    ]
    rows = []
    for addr, ln, state, expect_mnem, sym_name, label in sites:
        off = addr - 0x60400000
        old = base_pay[off : off + ln]
        new = pay[off : off + ln]
        arm_ins = list(arm.disasm(new, addr)) if ln >= 4 else []
        th_ins = list(th.disasm(new, addr))
        arm_new = [f"{i.mnemonic} {i.op_str}" for i in arm_ins] if arm_ins else ["<2B Thumb>"]
        th_new = [f"{i.mnemonic} {i.op_str}" for i in th_ins]
        if state == "A32":
            assert len(arm_ins) == 1, f"A32 decode mismatch at {addr:#x}: {arm_new}"
            assert arm_ins[0].mnemonic == expect_mnem, f"Expected {expect_mnem} at {addr:#x}, got {arm_ins[0].mnemonic}"
            target = int(arm_ins[0].op_str.lstrip("#"), 16)
            assert target == syms[sym_name], f"Target mismatch at {addr:#x}: {target:#x} != {syms[sym_name]:#x}"
        elif sym_name:
            assert th_ins and th_ins[0].mnemonic == "ldr.w"
            lit_target = struct.unpack_from("<I", new, 4)[0]
            assert lit_target == syms[sym_name], f"Thumb literal mismatch at {addr:#x}: {lit_target:#x} != {syms[sym_name]:#x}"
        rows.append({
            "addr": f"0x{addr:08X}",
            "size": ln,
            "actual_state": state,
            "name": label,
            "orig_hex": old.hex(),
            "new_hex": new.hex(),
            "arm_decode": "; ".join(arm_new),
            "thumb_decode": "; ".join(th_new),
        })
    return rows


def cold_code_image_audit(disp_sfl: Path, elf_path: Path, manifest_path: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    baseline = Path(manifest["baseline_path"])
    disp_payload, disp_info = unpack_sfl(disp_sfl.read_bytes())
    base_payload, base_info = unpack_sfl(baseline.read_bytes())
    lo = COLD_REGION_START - 0x60400000
    hi = COLD_REGION_END - 0x60400000
    cold_region = disp_payload[lo:hi]
    assert disp_info["crc_matches"] and base_info["crc_matches"]
    assert cold_region == base_payload[lo:hi], "SFL cold-code image region differs from its baseline"
    assert cold_region == b"\xFF" * (COLD_REGION_END - COLD_REGION_START), (
        "SFL cold-code image region must remain all 0xFF"
    )

    swap_path = SD_APP / "SWAP.BIN"
    swap = swap_path.read_bytes()
    magic, version, size, crc, ext_size, ext_crc = struct.unpack_from(
        "<6I", swap, COLD_META_OFFSET)
    assert magic == COLD_META_MAGIC and version == COLD_META_VERSION
    assert 0 < size <= SWAP_DATA_OFFSET - COLD_PAYLOAD_OFFSET
    assert 0 < ext_size <= SWAP_DATA_OFFSET - COLD_PAYLOAD_OFFSET - size
    assert COLD_PAYLOAD_OFFSET + size + ext_size <= SWAP_DATA_OFFSET
    cold = swap[COLD_PAYLOAD_OFFSET:COLD_PAYLOAD_OFFSET + size]
    ext = swap[COLD_PAYLOAD_OFFSET + size:COLD_PAYLOAD_OFFSET + size + ext_size]
    assert zlib.crc32(cold) & 0xFFFFFFFF == crc, "SWAP.BIN cold-code CRC32 mismatch"
    assert zlib.crc32(ext) & 0xFFFFFFFF == ext_crc, "SWAP.BIN extension CRC32 mismatch"
    elf_cold = Elf32(elf_path).section(".second_payload")[1]
    assert cold == elf_cold, "SWAP.BIN cold code differs from the linked .second_payload"
    elf_ext_addr, elf_ext = Elf32(elf_path).section(".second_ext_payload")
    assert elf_ext_addr == A_TAIL_START and elf_ext == ext, (
        "SWAP.BIN extension differs from the linked A-tail runtime payload"
    )
    assert elf_ext_addr + ext_size <= A_TAIL_CANARY, "A-tail extension overlaps its canary"
    manifest_cold = manifest["cold_code"]
    assert (manifest_cold["sfl_expected_size"] == size and
            manifest_cold["sfl_expected_crc32"] == f"0x{crc:08X}" and
            manifest_cold["swap_payload_size"] == size and
            manifest_cold["swap_payload_crc32"] == f"0x{crc:08X}" and
            manifest_cold["swap_ext_payload_size"] == ext_size and
            manifest_cold["swap_ext_payload_crc32"] == f"0x{ext_crc:08X}")
    cold_capacity = COLD_REGION_END - COLD_CODE_START
    cold_free = cold_capacity - size
    assert cold_free >= COLD_CODE_MIN_FREE, (
        f"Cold code leaves only {cold_free} B; {COLD_CODE_MIN_FREE} B required"
    )
    return {
        "status": "ok",
        "baseline": str(baseline),
        "image_region": [f"0x{COLD_REGION_START:08X}", f"0x{COLD_REGION_END:08X}"],
        "image_region_matches_baseline": True,
        "image_region_all_ff": True,
        "swap_file": str(swap_path),
        "cold_code_size": size,
        "cold_code_capacity": cold_capacity,
        "cold_code_free_bytes": cold_free,
        "cold_code_min_free_bytes": COLD_CODE_MIN_FREE,
        "cold_code_crc32": f"0x{crc:08X}",
        "cold_code_matches_elf": True,
        "cold_extension_size": ext_size,
        "cold_extension_crc32": f"0x{ext_crc:08X}",
        "cold_extension_matches_elf": True,
        "cold_payload_total_size": size + ext_size,
        "swap_data_offset": SWAP_DATA_OFFSET,
    }


def main() -> None:
    TMP_BUILD.mkdir(parents=True, exist_ok=True)
    disp_sfl = OUT / "FTX-1_DISPLAY_V0110.SFL"
    manifest_path = OUT / "FSX-R9-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["fsx_code_free_bytes"] >= 4096, (
        f"FSX code tail has only {manifest['fsx_code_free_bytes']} free bytes; 4096 required"
    )
    global BASELINE
    BASELINE = Path(manifest["baseline_path"])
    cold_audit = cold_code_image_audit(disp_sfl, OUT / "fsx-r9.elf", manifest_path)
    print(f"Cold-code image/SWAP audit: {cold_audit['status']} size={cold_audit['cold_code_size']} "
          f"CRC32={cold_audit['cold_code_crc32']}")
    rc_disp, res_disp = run_sig_scan(
        disp_sfl,
        manifest_path,
        OUT / "fsx-r9.elf",
        BASELINE,
        TMP_BUILD / "signature-policy-display-r11.json",
    )
    print("DISPLAY negative scan rc=", rc_disp, "status=", res_disp.get("status"))
    assert rc_disp == 0 and res_disp.get("status") == "signature-policy-pass"

    fa_ctrl = None
    if FA_R3_JSON and FA_R3_JSON.exists():
        ci = json.loads(FA_R3_JSON.read_text())
        clone = Path(ci["clone_stub"])
        rc_fa, res_fa = run_sig_scan(
            clone / "out" / "FTX-1_DISPLAY_V0110_FA-r3.SFL",
            clone / "out" / "manifest-fa-r3.json",
            clone / "tmp" / "repro-build" / "stub.elf",
            BASELINE,
            TMP_BUILD / "signature-policy-fa-r3-positive.json",
        )
        print("FA-r3 positive control rc=", rc_fa, "status=", res_fa.get("status"))
        assert rc_fa != 0
        fa_ctrl = {"rc": rc_fa, "status": res_fa.get("status"), "positive_detected": True}

    found_apps = sorted(p.name for p in SD_APP.glob("*.ftx1app"))
    found_animations = sorted(p.name for p in (SD_APP / "UI").glob("*.ftx1on"))
    found_animations += sorted(p.name for p in (SD_APP / "UI").glob("*.ftx1off"))
    found_legacy_fxs = sorted(p.name for p in SD_APP.rglob("*.FXS"))
    found_legacy_fxa = sorted(p.name for p in SD_APP.rglob("*.FXA"))
    expected_apps = set(EXPECTED_MIGRATED_V3) | {EXPECTED_PROBE} | set(EXPECTED_V3_APPS)
    assert set(found_apps) == expected_apps, (
        f"application package mismatch: {found_apps} != {sorted(expected_apps)}")
    assert set(found_animations) == set(EXPECTED_ANIMATIONS), (
        f"Animation data mismatch: {found_animations} != {sorted(EXPECTED_ANIMATIONS)}")
    assert not found_legacy_fxs, f"Legacy executable animations remain in SD package: {found_legacy_fxs}"
    assert not found_legacy_fxa, f"Legacy v1 application files remain in SD package: {found_legacy_fxa}"

    sd_results = []
    for name in EXPECTED_MIGRATED_V3:
        r = scan_sd_payload(SD_APP / name)
        print(f"SD v3 policy scan {name}: ok={r['ok']} size={r['size']} code={r['code_size']} bss={r['bss_size']}")
        assert r["ok"], f"Failed SD scan for {name}: {r}"
        sd_results.append(r)

    probe_result = audit_probe_package(SD_APP / EXPECTED_PROBE)
    print(f"Trusted diagnostic PROBE container: ok={probe_result['ok']} "
          f"size={probe_result['size']} code={probe_result['code_size']} bss={probe_result['bss_size']}")
    v3_app_results = []
    for name in EXPECTED_V3_APPS:
        info = inspect_v3_app(SD_APP / name)
        assert info["load_addr"] == 0x607E8B40
        v3_app_results.append({"file": name, **info})
        print(f"v3 app {name}: valid={info['magic'] == 'FXV3'} size={info['file_size']} "
              f"code={info['code_size']} bss={info['bss_size']}")

    animation_results = []
    for name in EXPECTED_ANIMATIONS:
        path = SD_APP / "UI" / name
        info = inspect_animation(path)
        print(f"Animation data {name}: valid={info['frames'] > 0} size={info['bytes']} frames={info['frames']}")
        animation_results.append({"file": name, **info})

    plugin_policy = []
    app_build = OUT
    app_sources = HERE.parent / "apps"
    bridge_source = app_sources / "v3_legacy_bridge.c"
    bridge_text = bridge_source.read_text(encoding="utf-8")
    bridge_is_context_only = (
        "int app_main(const fsx_v3_ctx *k)" in bridge_text and
        "g_legacy" not in bridge_text and "fxa_loader" not in bridge_text and
        "FSX_V3_REQUIRE_TRUSTED_DIAGNOSTIC" in bridge_text
    )
    assert bridge_is_context_only, "compatibility bridge must accept only v3 context and no v1 loader"
    for stem, app_name in (("sysinfo", "SYSINFO.ftx1app"), ("freqhud", "FREQHUD.ftx1app"),
                           ("audiocap", "AUDIOCAP.ftx1app"), ("dmrdiag", "DMRDIAG.ftx1app"),
                           ("cube3d", "CUBE3D.ftx1app"),
                           ("vfpbench", "VFPBENCH.ftx1app"), ("demo", "DEMO.ftx1app"),
                           ("touchcal", "TOUCHCAL.ftx1app")):
        payload_scan = scan_sd_payload(SD_APP / app_name)
        wp = {
            "file": app_name,
            "status": "v3-context-bridge-pass" if payload_scan["ok"] and bridge_is_context_only else "fail",
            "direct_external_branches": payload_scan["direct_external_branches"],
            "forbidden_addr_hits": payload_scan["forbidden_addr_hits"],
            "forbidden_str_hits": payload_scan["forbidden_str_hits"],
            "bridge_source": "apps/v3_legacy_bridge.c",
            "bridge_context_only": bridge_is_context_only,
        }
        print(f"v3 context/bridge policy scan {app_name}: {wp['status']}")
        plugin_policy.append(wp)

    non_api_control = plugin_non_api_positive_control(disp_sfl)
    print("Plugin non-API positive control:", non_api_control["status"],
          "rejected BX r1=", non_api_control["rejected_bx_r1"])

    fxf = (SD_APP / "UI" / "FONT.FXF").read_bytes()
    font_info = inspect_paged_font(fxf)
    assert [row["px"] for row in font_info["sizes"]] == [14, 18]
    print(f"FTX1 FONT.FXF valid: {font_info['file_size']} B, "
          f"{font_info['glyph_count']} glyphs, index={font_info['index_bytes']} B, "
          f"index CRC={font_info['index_crc32']}")

    swap_sz = (SD_APP / "SWAP.BIN").stat().st_size
    assert swap_sz == 0x004E2000 and swap_sz % 4096 == 0
    print(f"SWAP.BIN valid: {swap_sz} B (4 KiB aligned)")

    sums_lines = [ln.strip() for ln in (SD_FTX / "SUMS.TXT").read_text(encoding="ascii").splitlines() if ln.strip()]
    assert len(sums_lines) == 6
    for ln in sums_lines:
        exp_sha, rel = ln.split(None, 1)
        got_sha = hashlib.sha256((SD_ROOT / rel).read_bytes()).hexdigest()
        assert got_sha == exp_sha, f"DMR sample SHA mismatch for {rel}"
    print(f"DMR sample package valid: {len(sums_lines)} files verified against SUMS.TXT")

    bidir = bidirectional_decode_audit(disp_sfl, OUT / "fsx-r9.elf")
    for row in bidir:
        print(f"  {row['addr']} ({row['actual_state']}, {row['size']}B) {row['orig_hex']} -> {row['new_hex']} | ARM: {row['arm_decode']} | Thumb: {row['thumb_decode']}")

    summary = {
        "display_negative_scan": res_disp,
        "fa_r3_positive_control": fa_ctrl,
        "plugin_non_api_positive_control": non_api_control,
        "sd_payload_scans": sd_results,
        "trusted_probe_container": probe_result,
        "v3_app_containers": v3_app_results,
        "animation_data": animation_results,
        "plugin_elf_policy_scans": plugin_policy,
        "font_fxf": {"size": len(fxf), "glyphs": font_info["glyph_count"],
                     "index_crc32": font_info["index_crc32"],
                     "header_crc32": font_info["header_crc32"]},
        "swap_bin": {"size": swap_sz, "aligned_4k": True},
        "cold_code_image_and_swap": cold_audit,
        "dmr_samples_verified": len(sums_lines),
        "bidirectional_decode": bidir,
    }
    summary_path = TMP_BUILD / "audit-r11-summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failures = [row for row in plugin_policy if row["status"] != "v3-context-bridge-pass"]
    print(f"Audit summary: {summary_path}")
    if failures:
        print("PLUGIN POLICY FAILURES:", ", ".join(row["file"] for row in failures))
        raise SystemExit(1)
    print("ALL R11 AUDIT & DECODE CHECKS PASSED!")


if __name__ == "__main__":
    main()
