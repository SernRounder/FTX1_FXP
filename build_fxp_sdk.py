"""Build the plugin-side static libraries libfxp_sdk_rt.a (freestanding libc/math) and libfxp_tlsf.a.

    python -B build_fxp_sdk.py                 # -> build/sdk/*.a and release/sdk/*.a

Plugins link them with -nostdlib; release/sdk/ additionally carries the headers and the
linker script so third-party plugin authors need nothing else from this tree.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fxp_common import BUILD_DIR, RELEASE_DIR, find_zig, rel, run  # noqa: E402

# Target: Thumb-2 Cortex-A9, NEON, soft-float AAPCS ABI (VFP/NEON only inside fxp_vfp_call()).
ARM_TARGET_FLAGS = (
    "-target", "thumb-freestanding-eabihf",
    "-mcpu=cortex_a9",
    "-mfpu=neon",
    "-mfloat-abi=softfp",
    "-ffp-contract=off",
    "-mstrict-align",
    "-ffreestanding",
    "-fno-builtin",
    "-fno-stack-protector",
    "-fno-unwind-tables",
    "-ffunction-sections",
    "-fdata-sections",
)
SDK_INCLUDES = ("-I", "include", "-I", "sdk_rt", "-I", "sdk_lib")
ARM_CFLAGS = (*ARM_TARGET_FLAGS, *SDK_INCLUDES)

SDK_HEADERS = (
    ROOT / "include/fxp_sdk.h",
    ROOT / "include/fxp_types.h",
    ROOT / "include/fxp_input.h",
    ROOT / "include/fxp_manifest.h",
    ROOT / "sdk_rt/fxp_sdk_rt.h",
    ROOT / "sdk_rt/compat_libc.h",
    ROOT / "sdk_lib/fxp_tlsf.h",
)


def build_static_sdk_libs(bdir: Path, zig: Path) -> tuple[Path, Path]:
    """Compile (libfxp_sdk_rt.a, libfxp_tlsf.a) from the runtime and allocator sources."""
    bdir.mkdir(parents=True, exist_ok=True)
    libs = []
    for src, name in ((ROOT / "sdk_rt/fxp_sdk_rt.c", "fxp_sdk_rt"), (ROOT / "sdk_lib/fxp_tlsf.c", "fxp_tlsf")):
        obj = bdir / f"{name}.o"
        lib = bdir / f"lib{name}.a"
        run(zig, "cc", *ARM_CFLAGS, "-Oz", "-Wall", "-Wextra", "-Werror", "-c", rel(src), "-o", rel(obj))
        if lib.exists():
            lib.unlink()
        run(zig, "ar", "rcs", rel(lib), rel(obj))
        libs.append(lib)
    return libs[0], libs[1]


def stage_sdk_headers(sdk_dir: Path) -> None:
    """Copy the headers + linker script a plugin author needs next to the prebuilt libraries."""
    for src in SDK_HEADERS:
        dst = sdk_dir / "include" / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    shim_dir = sdk_dir / "include/libc_shim"
    shim_dir.mkdir(parents=True, exist_ok=True)
    for shim in sorted((ROOT / "sdk_rt/libc_shim").glob("*.h")):
        shutil.copy2(shim, shim_dir / shim.name)
    (sdk_dir / "ld").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "ld/fxp_plugin.ld", sdk_dir / "ld/fxp_plugin.ld")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zig", type=Path, help="zig executable (default: $FXP_ZIG, tools/zig/, or PATH)")
    ap.add_argument("--build-dir", type=Path, default=BUILD_DIR / "sdk")
    ap.add_argument("--out-dir", default=str(RELEASE_DIR / "sdk"),
                    help="also copy the libraries + headers here (default: release/sdk; pass '' to skip)")
    args = ap.parse_args()
    rt_lib, tlsf_lib = build_static_sdk_libs(args.build_dir, args.zig or find_zig())
    if args.out_dir:
        out_dir = Path(args.out_dir)
        (out_dir / "lib").mkdir(parents=True, exist_ok=True)
        shutil.copy2(rt_lib, out_dir / "lib" / rt_lib.name)
        shutil.copy2(tlsf_lib, out_dir / "lib" / tlsf_lib.name)
        stage_sdk_headers(out_dir)
        print(f"[+] SDK staged -> {out_dir} (lib/, include/, ld/)")
    print(f"[+] {rt_lib.name}, {tlsf_lib.name} built in {args.build_dir}")


if __name__ == "__main__":
    main()
