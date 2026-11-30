"""Shared paths and toolchain discovery for the standalone FXP v2.0 build.

Everything is resolved relative to this file, so the tree can live anywhere.
Compilers are looked up in this order:

  zig (0.14.1)   $FXP_ZIG  ->  tools/zig/zig[.exe]  ->  `zig` on PATH
  GNU-RX (13.2)  $FXP_RX_TOOLCHAIN (bin dir)  ->  tools/rx-toolchain/bin  ->  `rx-elf-gcc` on PATH

tools/zig/ and tools/rx-toolchain/ are gitignored drop-in locations: unpack the
official archives there and nothing else needs configuring.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD_DIR = ROOT / "build"
RELEASE_DIR = ROOT / "release"
STOCK_DIR = ROOT / "stock"
TOOLS_DIR = ROOT / "tools"

ZIG_VERSION = "0.14.1"
STOCK_DISPLAY_SFL = STOCK_DIR / "FTX-1_DISPLAY_V0110.SFL"
STOCK_MAIN_SFL = STOCK_DIR / "FTX-1_MAIN_V0113.SFL"
# Already-wideband USA/MARS base image; only needed for the optional MARS MAIN build.
MARS_MAIN_BASE_SFL = STOCK_DIR / "FTX-1_MAIN_V0113-uv-wide-usa-mars-base.SFL"

# Zig's local cache defaults to ./.zig-cache; keep the tree tidy instead.
os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", str(BUILD_DIR / "zig-cache"))


def _exe(stem: str) -> str:
    return f"{stem}.exe" if os.name == "nt" else stem


def find_zig() -> Path:
    """Zig driver used as `zig cc` (clang) for the Cortex-A9 side and host sims."""
    for candidate in (os.environ.get("FXP_ZIG"), TOOLS_DIR / "zig" / _exe("zig")):
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    found = shutil.which("zig")
    if found:
        return Path(found)
    sys.exit(
        "zig not found. Install Zig %s (https://ziglang.org/download/), add it to PATH, "
        "unpack it into %s, or point FXP_ZIG at the executable." % (ZIG_VERSION, TOOLS_DIR / "zig")
    )


def check_zig_version(zig: Path) -> None:
    """Warn when the compiler differs from the version the release was built with."""
    try:
        version = subprocess.run([str(zig), "version"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return
    if version != ZIG_VERSION:
        print(f"WARNING: zig {version} != pinned {ZIG_VERSION}; binaries will not match the published release")


def find_rx_toolchain() -> Path:
    """Directory holding rx-elf-gcc / rx-elf-as / rx-elf-ld (bin dir of GCC for RX)."""
    for candidate in (os.environ.get("FXP_RX_TOOLCHAIN"), TOOLS_DIR / "rx-toolchain" / "bin"):
        if candidate and (Path(candidate) / _exe("rx-elf-gcc")).is_file():
            return Path(candidate).resolve()
    found = shutil.which("rx-elf-gcc")
    if found:
        return Path(found).resolve().parent
    sys.exit(
        "GNU-RX toolchain not found. Install GCC for RX 13.2.0 (rx-elf-gcc), add it to PATH, "
        f"unpack it into {TOOLS_DIR / 'rx-toolchain'}, or point FXP_RX_TOOLCHAIN at its bin directory."
    )


def rx_tool(toolchain: Path, name: str) -> Path:
    return toolchain / _exe(f"rx-elf-{name}")


def rel(path: Path | str) -> str:
    """Path relative to the tree root when inside it (keeps build output location-independent)."""
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(Path(path).resolve())


def run(*args, cwd: Path | None = ROOT) -> None:
    subprocess.run([str(a) for a in args], check=True, cwd=cwd)
