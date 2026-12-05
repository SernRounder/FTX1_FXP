#!/usr/bin/env python3
"""Compare the NORTi/cache service entry prefixes used by PROBE against all three SFLs."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent
FXP_ROOT = Path(os.environ.get("FSX_FXP_ROOT", WORK / "release-inputs" / "vendor" / "fxp"))
FXP_TOOLS = FXP_ROOT / "tools"
sys.path.insert(0, str(FXP_TOOLS))
import sfl_image  # type: ignore  # noqa: E402

REFERENCE_SFL = Path(os.environ.get(
    "FSX_FXP_REFERENCE_SFL",
    os.environ.get("FSX_STOCK_BASELINE_SFL", FXP_ROOT / "stock" / "FTX-1_DISPLAY_V0110.SFL"),
))
ZH_BASELINE_SFL = Path(os.environ.get(
    "FSX_ZH_BASELINE_SFL", WORK / "release-inputs" / "baselines" / "zh" / "FTX-1_DISPLAY_V0110.SFL",
))
EN_BASELINE_SFL = Path(os.environ.get(
    "FSX_EN_BASELINE_SFL", ROOT / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL",
))

BASES = (
    ("FXP reference DISPLAY V0110", REFERENCE_SFL),
    ("Chinese baseline-v2-dev", ZH_BASELINE_SFL),
    ("English V0110 + SQ9PD V35", EN_BASELINE_SFL),
)

SERVICES = (
    ("cre_tsk", 0x78FB0), ("sta_tsk", 0x7A830), ("dly_tsk", 0x797C8),
    ("ext_tsk", 0x79894), ("cre_flg", 0x77EB8), ("clr_flg", 0x77A50),
    ("set_flg", 0x7A1E0), ("twai_flg", 0x7BC64), ("cre_sem", 0x78DE8),
    ("del_sem", 0x79558), ("twai_sem", 0x7BE8C), ("sig_sem", 0x7A4C8),
    ("chg_pri", 0x77740), ("malloc", 0x76F24), ("free", 0x76F80),
    ("app_pool_ready", 0x7703C), ("cache_clean_all", 0x2F50),
    ("icache_invalidate", 0x2EFC), ("cache_clean_range", 0x2FA8),
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-out", type=Path, default=ROOT / "tmp" / "probe" / "rom-audit.json")
    args = parser.parse_args()
    os.environ["TMPDIR"] = os.environ.get(
        "FSX_TMP_BUILD_ROOT", str(WORK.parent / "tmp"))

    images: list[tuple[str, bytes]] = []
    for label, path in BASES:
        if not path.is_file():
            print(f"MISSING | {label} | {path}")
            images.append((label, b""))
            continue
        images.append((label, sfl_image.read_display(path)))

    rows: list[dict[str, object]] = []
    for name, offset in SERVICES:
        prefixes = []
        for label, image in images:
            chunk = image[offset:offset + 16] if image else b""
            prefixes.append({"baseline": label, "bytes": chunk.hex(), "length": len(chunk)})
        reference = bytes.fromhex(prefixes[0]["bytes"]) if prefixes[0]["length"] == 16 else b""
        row_ok = bool(reference) and all(
            p["length"] == 16 and bytes.fromhex(p["bytes"]) == reference for p in prefixes[1:]
        )
        row = {"name": name, "display_offset": f"0x{offset:06X}", "match_all": row_ok,
               "prefixes": prefixes}
        rows.append(row)
        print(f"{'MATCH' if row_ok else 'SKIP'} | {name:<20} | 0x{offset:06X} | "
              + " | ".join(f"{p['bytes']}" for p in prefixes))

    result = {
        "reference": str(BASES[0][1]),
        "baselines": [{"label": label, "path": str(path)} for label, path in BASES],
        "prefix_bytes": 16,
        "services": rows,
        "ter_tsk": {"status": "unresolved", "note": "No verified entry address is present in FXP V2.0's task wrapper; PROBE never calls an unverified termination service."},
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    matched = sum(1 for row in rows if row["match_all"])
    print(f"AUDIT | {matched}/{len(rows)} service prefixes match all present baselines; ter_tsk unresolved")

    v3_sig_path = WORK / "impl" / "fsx_v3_rom_signatures.json"
    header_path = ROOT / "probe_norti_abi.h"
    if v3_sig_path.is_file() and header_path.is_file():
        v3_sigs = json.loads(v3_sig_path.read_text(encoding="utf-8"))["signatures"]
        header_txt = header_path.read_text(encoding="utf-8")
        abi_entries = {}
        for m in re.finditer(
            r'\{\s*0x([0-9A-Fa-f]+)u\s*,\s*\{([^}]+)\}\s*,\s*"([^"]+)"\s*\}',
            header_txt,
        ):
            off = int(m.group(1), 16)
            raw = bytes(int(x.strip().rstrip("uU"), 16) for x in m.group(2).split(","))
            abi_entries[m.group(3)] = (off, raw)
        for sig in v3_sigs:
            sname = sig["name"]
            soff = int(sig["address"], 16) - 0x60400000
            sprefix = bytes.fromhex(sig["bytes"])
            if sname not in abi_entries:
                raise AssertionError(f"probe_norti_abi.h missing shared v3 ROM signature: {sname}")
            hoff, hraw = abi_entries[sname]
            if hoff != soff or hraw[:len(sprefix)] != sprefix:
                raise AssertionError(
                    f"probe_norti_abi.h mismatch for {sname}: header=({hoff:#x}, {hraw[:len(sprefix)].hex()}) "
                    f"!= fsx_v3_rom_signatures.json=({soff:#x}, {sprefix.hex()})"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
