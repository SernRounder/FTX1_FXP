#!/usr/bin/env python3
"""Build a native FSX v3 C application and package it as .ftx1app."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

SDK = Path(__file__).resolve().parents[1]
TOOLS = SDK / "tools"
sys.path.insert(0, str(TOOLS))
import fsx_v3_pack  # noqa: E402


def resolve_tool(value: str | None, default: str) -> str:
    path = value or shutil.which(default)
    if not path:
        raise FileNotFoundError(f"找不到 {default}，请通过命令行参数指定")
    return str(Path(path).expanduser().absolute())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="应用 C 源文件")
    parser.add_argument("--out", required=True, type=Path, help="输出 .ftx1app 路径")
    parser.add_argument("--name-zh", required=True)
    parser.add_argument("--name-en", required=True)
    parser.add_argument("--summary-zh", required=True)
    parser.add_argument("--summary-en", required=True)
    parser.add_argument("--capabilities", type=lambda s: int(s, 0), default=0x1FF)
    parser.add_argument("--min-platform", type=lambda s: int(s, 0), default=0x00030000)
    parser.add_argument("--icon", type=Path)
    parser.add_argument("--clang")
    parser.add_argument("--ld-lld")
    parser.add_argument("--tmp-dir", type=Path,
                        default=Path(os.environ.get("TMPDIR", SDK / "tmp")))
    args = parser.parse_args()

    source = args.source.resolve()
    output = args.out.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if output.exists():
        raise FileExistsError(f"拒绝覆盖现有输出：{output}")
    if args.icon and not args.icon.is_file():
        raise FileNotFoundError(args.icon)
    clang = resolve_tool(args.clang, "clang")
    linker = resolve_tool(args.ld_lld, "ld.lld")
    temp_root = args.tmp_dir.resolve()
    temp_root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMPDIR"] = str(temp_root)

    build = temp_root / f"fsx-v3-app-{os.getpid()}-{secrets.token_hex(4)}"
    build.mkdir(parents=True, exist_ok=False)
    obj = build / "app.o"
    elf = build / "app.elf"
    compile_cmd = [
        clang, "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-std=c11", "-Os",
        "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-ffunction-sections", "-fdata-sections", "-Wall", "-Wextra",
        "-Werror", "-I", str(SDK / "include"), "-c", str(source), "-o", str(obj),
    ]
    subprocess.run(compile_cmd, check=True, env=env)
    link_cmd = [linker, "--build-id=none", "-T", str(SDK / "ld" / "app_v3.ld"),
                "--gc-sections", "--no-undefined", "-o", str(elf), str(obj)]
    subprocess.run(link_cmd, check=True, env=env)
    info = fsx_v3_pack.pack_app(
        elf, output, name_zh=args.name_zh, name_en=args.name_en,
        summary_zh=args.summary_zh, summary_en=args.summary_en,
        capabilities=args.capabilities, min_platform=args.min_platform,
        icon_path=args.icon,
    )

    raw = output.read_bytes()
    print(json.dumps({"output": str(output), "sha256": hashlib.sha256(raw).hexdigest(),
                      "size": len(raw), "app": info,
                      "compiler": clang, "linker": linker,
                      "build_files": str(build)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
