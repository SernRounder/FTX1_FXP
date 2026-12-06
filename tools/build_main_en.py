#!/usr/bin/env python3
"""从官方 MAIN V01-13 SFL 构建英文 FSX v3 MAIN。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import compose_main as cm


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-main", required=True, type=Path)
    ap.add_argument("--rx-toolchain", required=True, type=Path)
    ap.add_argument("--zig", required=True, type=Path)
    ap.add_argument("--recipe-python", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    root = cm.ROOT
    tmp = Path(os.environ.get("FSX_RELEASE_TMP", root / "tmp" / "main-en")).resolve()
    build_dir = tmp / "build"
    log_dir = tmp / "logs"
    audit_dir = tmp / "objdump"
    if args.out.exists():
        raise SystemExit(f"输出文件已存在，拒绝覆盖：{args.out}")
    for tool_name in ("gcc", "as", "ld", "objdump"):
        tool = cm.build_fxp_main.rx_tool(args.rx_toolchain, tool_name)
        if not tool.is_file():
            raise SystemExit(f"缺少 GNU-RX 工具：{tool}")
    if not args.zig.is_file() or not args.recipe_python.is_file():
        raise SystemExit("Zig 或配方 Python 不存在")

    raw = cm.read_main(args.base_main)
    if cm.sha256(raw) != cm.BASE_SHA256:
        raise SystemExit(f"官方 MAIN 输入 SHA-256 不符：{cm.sha256(raw)}")
    vendor = cm.verify_vendor_sources()
    env = os.environ.copy()
    env["TMPDIR"] = os.environ.get("FSX_TASK_TMPDIR", str(root / "tmp"))
    env["FXP_RX_TOOLCHAIN"] = str(args.rx_toolchain.resolve())
    env["FXP_ZIG"] = str(args.zig.resolve())
    env["ZIG_LOCAL_CACHE_DIR"] = str(root / "tmp" / "zig-cache")
    if subprocess.run([str(args.recipe_python), "-c", "import keystone, fontTools"],
                      env=env, capture_output=True).returncode:
        raise SystemExit("配方 Python 缺少 keystone-engine 或 fontTools")

    layers: list[dict] = []
    all_spans: list[tuple[int, int]] = []

    def add_layer(name: str, before: bytes, after: bytes,
                  spans: list[tuple[int, int]]) -> None:
        changed = cm.diff_addresses(before, after)
        declared = {address for start, length in spans for address in range(start, start + length)}
        if not changed <= declared:
            raise ValueError(f"{name} 有未登记 MAIN 改动：{sorted(changed - declared)[:4]}")
        all_spans.extend(spans)
        layers.append({"name": name, "input": cm.main_info(before),
                       "output": cm.main_info(after), "changed_bytes": len(changed),
                       "write_ranges": cm.merge_spans(spans)})

    stock = raw
    current = cm.apply_sq9pd_layer(stock)
    data = cm.sq9pd_apply.load_sq9pd_data()
    sq_spans = [(int(addr, 16), len(bytes.fromhex(old)))
                for addr, old, _new in data["main"]["runs"]]
    add_layer("SQ9PD V40", stock, current, sq_spans)
    current_path = cm.save_sfl(tmp / "01-sq9pd" / "FTX-1_MAIN_V0113.SFL", current)

    for index, name in enumerate(("lo-98-99-fix", "atas-cat-down-fix",
                                  "aprs-path-select-1-4"), 2):
        before = current
        out_dir = tmp / f"{index:02d}-{name}"
        script = cm.RECIPE_ROOT / f"patches/MAIN/V0113/{name}/src/main_bytes.py"
        cm.run_logged(name, [str(args.recipe_python), str(script), "--sfl", str(current_path),
                             "--out", str(out_dir)], env, log_dir)
        current_path = out_dir / "FTX-1_MAIN_V0113.SFL"
        current = cm.read_main(current_path)
        add_layer(name, before, current, cm.recipe_spans(name))

    fxp_work = build_dir / "fxp-main"
    payload, c2_payload, c4_payload, edits = cm.build_fxp_main.compile_fxp_main(args.rx_toolchain, fxp_work)
    before_fxp = current
    current, fxp_spans = cm.apply_fxp_layer(current, payload, c2_payload, edits, c4_payload=c4_payload)
    add_layer("FXP MAIN", before_fxp, current, fxp_spans)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cm.save_sfl(args.out, current)
    final_info = cm.main_info(current)
    header, records = cm.sfl_image.read_main(current)
    if cm.sfl_image.write_main(header, records) != current:
        raise ValueError("英文 MAIN SFL 解码后重打包不一致")
    if len(payload) > 574 or len(c2_payload) > 1477 or len(c4_payload) > (cm.build_fxp_main.C4_LIMIT - cm.build_fxp_main.C4_CODE):
        raise ValueError("FXP MAIN/C2/C4 段超出锁定容量")

    windows = cm.audit_write_windows(current, all_spans, args.rx_toolchain, env,
                                     audit_dir / "english-final", "english")
    manifest = {
        "schema": "ftx1-fxp-main-en-v1",
        "language": "en",
        "inputs": {"official_main_sha256": cm.sha256(stock),
                   "fxp_commit": vendor["fxp"]["commit"],
                   "recipes_commit": vendor["recipes"]["commit"]},
        "layers": layers,
        "fxp": {"main_bytes": len(payload), "c2_bytes": len(c2_payload),
                "c4_bytes": len(c4_payload),
                "c4_start": f"{cm.build_fxp_main.C4_CODE:#010x}",
                "c4_limit": f"{cm.build_fxp_main.C4_LIMIT:#010x}",
                "elf_sha256": cm.sha256((fxp_work / "fxp_main.elf").read_bytes())},
        "rx_objdump_merged_write_windows": windows,
        "output": final_info,
    }
    manifest_path = args.out.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    print(json.dumps({"output": final_info, "manifest": str(manifest_path)},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
