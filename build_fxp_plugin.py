"""Compile one FXP v2.0 plugin directory into a .FXP file (container "FXP2" v3, ABI 0x0200).

    python -B build_fxp_plugin.py plugins/cw                       # -> build/plugins/cw/CW.FXP
    python -B build_fxp_plugin.py examples/spectrum_modem -o SPECTRUM.FXP

The directory needs manifest.json (launcher metadata) and may add build.json:

    {
      "sources": [                               // compiled and linked in this order
        {"file": "cw_skimmer_app.c", "frame_limit": 1024},   // default: -Oz, -Wall -Wextra -Werror
        {"file": "cw_skimmer.c", "opt": "-O2", "warnings": false}
      ],
      "defines": ["CW_SKIMMER_HOST=1"],
      "includes": ["."],                         // extra -I directories, relative to the plugin
      "max_image_bytes": 393216                  // optional code + BSS budget (default: 384 KiB)
    }

Without build.json every *.c in the directory is built with the default flags.  `frame_limit`
adds -Wframe-larger-than=<bytes> for that source (recommended: 1024 for the UI task on the
stock root stack). `warnings: false` compiles without -Werror. `libc_shim: true` adds the
freestanding SDK libc headers and compatibility macros for that source.
The static SDK libraries are rebuilt into build/sdk/ first, so plugins always match the sources.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from fxp_common import BUILD_DIR, find_zig, rel, run  # noqa: E402
from build_fxp_sdk import ARM_TARGET_FLAGS, build_static_sdk_libs  # noqa: E402
import fxp_pack  # noqa: E402

FXP_PLUGIN_MAX_IMAGE = 384 * 1024
WARNINGS = ("-Wall", "-Wextra", "-Werror")
LINKER_SCRIPT = ROOT / "ld/fxp_plugin.ld"


class Recipe:
    def __init__(self, plugin_dir: Path):
        self.dir = plugin_dir
        recipe_path = plugin_dir / "build.json"
        recipe = json.loads(recipe_path.read_text(encoding="utf-8")) if recipe_path.exists() else {}
        unknown = set(recipe) - {"sources", "defines", "includes", "max_image_bytes"}
        if unknown:
            raise ValueError(f"{recipe_path}: unknown keys {sorted(unknown)}")
        self.sources = recipe.get("sources") or [{"file": p.name} for p in sorted(plugin_dir.glob("*.c"))]
        if not self.sources:
            raise ValueError(f"{plugin_dir}: no C sources")
        for entry in self.sources:
            unknown = set(entry) - {"file", "opt", "warnings", "frame_limit", "libc_shim"}
            if unknown:
                raise ValueError(f"{recipe_path}: unknown source keys {sorted(unknown)}")
            if not (plugin_dir / entry["file"]).is_file():
                raise ValueError(f"{plugin_dir}: missing source {entry['file']}")
        self.defines = [str(d) for d in recipe.get("defines", [])]
        self.includes = [plugin_dir / inc for inc in recipe.get("includes", [])]
        self.max_image_bytes = int(recipe.get("max_image_bytes", FXP_PLUGIN_MAX_IMAGE))
        self.manifest = json.loads((plugin_dir / "manifest.json").read_text(encoding="utf-8"))


def build_plugin(
    plugin_dir: Path,
    out_fxp: Path,
    sdk_libs: tuple[Path, Path],
    build_dir: Path,
    zig: Path,
    *,
    extra_includes: tuple[Path, ...] = (),
) -> dict:
    """Compile, link and pack `plugin_dir`; returns the packer's manifest stats."""
    recipe = Recipe(plugin_dir)
    build_dir = build_dir.resolve()
    build_dir.mkdir(parents=True, exist_ok=True)
    elf = build_dir / f"{plugin_dir.name}.elf"
    includes = [ROOT / "include", ROOT / "sdk_rt", ROOT / "sdk_lib", *recipe.includes, *extra_includes]
    include_flags = [flag for inc in includes for flag in ("-I", rel(inc))]

    objs = []
    for entry in recipe.sources:
        src = plugin_dir / entry["file"]
        obj = build_dir / f"{src.stem}.o"
        opt = entry.get("opt", "-Oz")
        if not opt.startswith("-O"):
            raise ValueError(f"{plugin_dir}: bad opt {opt!r} for {entry['file']}")
        warnings = WARNINGS if entry.get("warnings", True) else ()
        if "frame_limit" in entry:
            warnings = (*warnings, f"-Wframe-larger-than={int(entry['frame_limit'])}")
        libc_flags = ()
        if entry.get("libc_shim", False):
            libc_flags = ("-I", "sdk_rt/libc_shim", "-include", "sdk_rt/compat_libc.h")
        run(zig, "cc", *ARM_TARGET_FLAGS,
            *("-D" + d for d in recipe.defines), *include_flags,
            opt, *warnings, *libc_flags, "-c", rel(src), "-o", rel(obj))
        objs.append(obj)

    run(zig, "cc", *ARM_TARGET_FLAGS,
        "-nostdlib", "-Wl,-e,fxp_plugin_entry", "-Wl,--gc-sections", "-Wl,--no-undefined",
        f"-Wl,-T,{rel(LINKER_SCRIPT)}", *(rel(o) for o in objs), *(rel(lib) for lib in sdk_libs), "-o", rel(elf))

    out_fxp.parent.mkdir(parents=True, exist_ok=True)
    info = fxp_pack.build_fxp(elf, plugin_dir / "manifest.json", out_fxp)
    code_offset, code_size, bss_size = struct.unpack_from("<III", out_fxp.read_bytes()[:512], 0x94)
    if code_size + bss_size > recipe.max_image_bytes:
        raise ValueError(
            f"{out_fxp.name}: code + BSS {code_size + bss_size} B exceeds budget {recipe.max_image_bytes} B"
        )
    print(f"[+] Packed {out_fxp.name} ({recipe.manifest['id']}): code={code_size} B, bss={bss_size} B -> {out_fxp}")
    return info


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plugin_dir", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--build-dir", type=Path)
    ap.add_argument("--zig", type=Path, help="zig executable (default: $FXP_ZIG, tools/zig/, or PATH)")
    args = ap.parse_args()
    plugin_dir = args.plugin_dir.resolve()
    zig = args.zig or find_zig()
    sdk_libs = build_static_sdk_libs(BUILD_DIR / "sdk", zig)
    build_dir = args.build_dir or BUILD_DIR / "plugins" / plugin_dir.name
    out = args.out or build_dir / f"{plugin_dir.name.upper()}.FXP"
    build_plugin(plugin_dir, out, sdk_libs, build_dir, zig)


if __name__ == "__main__":
    main()
