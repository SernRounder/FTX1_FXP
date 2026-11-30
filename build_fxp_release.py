"""Build the ready-to-flash release directory from stock/ firmware + this tree's sources.

    python -B build_fxp_release.py                   # everything below (fails if an input is missing)
    python -B build_fxp_release.py --plugins-only    # no stock firmware needed
    python -B build_fxp_release.py --no-mars

Writes into release/:
    FTX-1_DISPLAY_V0110.SFL                    Exokernel DISPLAY firmware
    FTX-1_MAIN_V0113.SFL                       MAIN firmware on the stock JP/USA base
    FTX-1_MAIN_V0113-uv-wide-usa-mars.SFL      MAIN firmware on the wideband USA/MARS base (if provided)
    sdk/lib, sdk/include, sdk/ld/              plugin SDK: static libraries + headers + linker script
    sd/FTX-1/PLUGINS/*.FXP                     copy the sd/FTX-1 tree onto the card
    sd/FTX-1/PLUGINS/DATA/ft8/JSC/             JS8 Normal receive dictionary
    samples/cw/                               CW plugin source sample
    SHA256SUMS.txt                             SHA-256 of every file above

The MARS MAIN variant needs the already-wideband base image, which this repository does not
produce; drop it into stock/ under the expected name to build that variant.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from fxp_common import (  # noqa: E402
    BUILD_DIR, MARS_MAIN_BASE_SFL, RELEASE_DIR, STOCK_DISPLAY_SFL, STOCK_MAIN_SFL,
    check_zig_version, find_rx_toolchain, find_zig,
)
from build_fxp_display import build_display_sfl  # noqa: E402
from build_fxp_main import build_main_sfl  # noqa: E402
from build_fxp_plugin import build_plugin  # noqa: E402
from build_fxp_sdk import build_static_sdk_libs, stage_sdk_headers  # noqa: E402
from plugins.ft8.build_ft8_v2 import build_ft8_sd_plugin  # noqa: E402

DISPLAY_NAME = "FTX-1_DISPLAY_V0110.SFL"
MAIN_NAME = "FTX-1_MAIN_V0113.SFL"
MARS_NAME = "FTX-1_MAIN_V0113-uv-wide-usa-mars.SFL"
PLUGIN_DIR = Path("sd/FTX-1/PLUGINS")
CW_PLUGIN_DIR = ROOT / "plugins/cw"

# (source directory, file name on the SD card)
PLUGINS = (
    (CW_PLUGIN_DIR, "CW.FXP"),
    (ROOT / "plugins/swr_scan", "SWR.FXP"),
    (ROOT / "examples/spectrum_modem", "SPECTRUM.FXP"),
)


def write_checksums(release_dir: Path) -> Path:
    lines = []
    out = release_dir / "SHA256SUMS.txt"
    readme = release_dir / "README.md"
    for path in sorted(p for p in release_dir.rglob("*") if p.is_file() and p not in (out, readme)):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(release_dir).as_posix()}\n")
    out.write_bytes("".join(lines).encode("ascii"))  # LF endings on every platform
    return out


def build_release(
    release_dir: Path = RELEASE_DIR,
    build_dir: Path = BUILD_DIR,
    *,
    display_stock: Path = STOCK_DISPLAY_SFL,
    main_base: Path = STOCK_MAIN_SFL,
    mars_base: Path | None = MARS_MAIN_BASE_SFL,
    firmware: bool = True,
    plugins: bool = True,
    zig: Path | None = None,
    toolchain: Path | None = None,
    js8_source: Path | None = None,
) -> list[Path]:
    """Build the selected parts into `release_dir`; returns the produced artifacts."""
    zig = zig or find_zig()
    check_zig_version(zig)
    release_dir.mkdir(parents=True, exist_ok=True)
    produced: list[Path] = []

    sdk_libs = build_static_sdk_libs(build_dir / "sdk", zig)
    sdk_dir = release_dir / "sdk"
    (sdk_dir / "lib").mkdir(parents=True, exist_ok=True)
    for lib in sdk_libs:
        shutil.copy2(lib, sdk_dir / "lib" / lib.name)
        produced.append(sdk_dir / "lib" / lib.name)
    stage_sdk_headers(sdk_dir)
    produced += sorted(p for p in (sdk_dir / "include").rglob("*") if p.is_file())
    produced.append(sdk_dir / "ld/fxp_plugin.ld")
    print(f"[+] SDK -> {sdk_dir}")

    if firmware:
        produced.append(release_dir / DISPLAY_NAME)
        build_display_sfl(release_dir / DISPLAY_NAME, display_stock, zig, build_dir / "display")
        toolchain = toolchain or find_rx_toolchain()
        produced.append(release_dir / MAIN_NAME)
        build_main_sfl(main_base, release_dir / MAIN_NAME, toolchain, build_dir / "main")
        if mars_base is not None:
            if mars_base.exists():
                produced.append(release_dir / MARS_NAME)
                build_main_sfl(mars_base, release_dir / MARS_NAME, toolchain, build_dir / "main_mars")
            else:
                print(f"[i] {MARS_NAME} skipped: wideband base {mars_base} not present")

    if plugins:
        for plugin_dir, name in PLUGINS:
            out = release_dir / PLUGIN_DIR / name
            build_plugin(plugin_dir, out, sdk_libs, build_dir / "plugins" / plugin_dir.name, zig)
            produced.append(out)

        produced.extend(build_ft8_sd_plugin(
            release_dir / PLUGIN_DIR, sdk_libs, build_dir / "plugins/ft8", zig, js8_source,
        ))

        sample_dir = release_dir / "samples/cw"
        sample_dir.mkdir(parents=True, exist_ok=True)
        sample_sources = [
            path for path in sorted(CW_PLUGIN_DIR.iterdir())
            if path.is_file() and (
                path.suffix in {".c", ".h", ".py"} or path.name in {"build.json", "manifest.json"}
            )
        ]
        for source in sample_sources:
            destination = sample_dir / source.name
            shutil.copy2(source, destination)
            produced.append(destination)
        sample_readme = sample_dir / "README.md"
        shutil.copy2(CW_PLUGIN_DIR / "SAMPLE.md", sample_readme)
        produced.append(sample_readme)
        print(f"[+] CW source sample -> {sample_dir}")

    checksums = write_checksums(release_dir)
    print(f"[+] SHA-256 manifest -> {checksums}")
    return produced


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release-dir", type=Path, default=RELEASE_DIR)
    ap.add_argument("--build-dir", type=Path, default=BUILD_DIR)
    ap.add_argument("--zig", type=Path, help="zig executable (default: $FXP_ZIG, tools/zig/, or PATH)")
    ap.add_argument("--toolchain", type=Path, help="GNU-RX bin directory (default: $FXP_RX_TOOLCHAIN, tools/rx-toolchain/bin, or PATH)")
    ap.add_argument("--display-stock", type=Path, default=STOCK_DISPLAY_SFL)
    ap.add_argument("--main-base", type=Path, default=STOCK_MAIN_SFL)
    ap.add_argument("--mars-base", type=Path, default=MARS_MAIN_BASE_SFL,
                    help="Wideband USA/MARS base SFL (skipped when absent)")
    ap.add_argument("--no-mars", action="store_true", help="Do not build the MARS MAIN variant")
    ap.add_argument("--plugins-only", action="store_true", help="Skip both firmware images")
    ap.add_argument("--no-plugins", action="store_true", help="Skip the plugins, JS8 dictionary and CW source sample")
    ap.add_argument("--checksums-only", action="store_true",
                    help="Recompute SHA256SUMS.txt over the existing release/ without building")
    ap.add_argument("--js8-source", type=Path, help="Local JS8Call v3.0.3 source checkout")
    args = ap.parse_args()
    if args.checksums_only:
        out = write_checksums(args.release_dir)
        print(f"[+] rewrote {out}")
        return
    build_release(
        args.release_dir, args.build_dir,
        display_stock=args.display_stock, main_base=args.main_base,
        mars_base=None if args.no_mars else args.mars_base,
        firmware=not args.plugins_only, plugins=not args.no_plugins,
        zig=args.zig, toolchain=args.toolchain, js8_source=args.js8_source,
    )
    print(f"[+] release ready in {args.release_dir}")


if __name__ == "__main__":
    main()
