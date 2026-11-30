# SPDX-License-Identifier: MIT

"""Build the FXP FT8/FT4/JS8 Normal plugin and its SD-card dictionary."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from build_fxp_plugin import build_plugin  # noqa: E402
from build_fxp_sdk import build_static_sdk_libs  # noqa: E402
from fxp_common import BUILD_DIR, find_zig  # noqa: E402
from plugins.ft8.build_js8_dictionary import build_js8_dictionary  # noqa: E402
from plugins.ft8.build_js8_tables import build_js8_tables  # noqa: E402


def build_ft8_sd_plugin(
    destination: Path,
    sdk_libs: tuple[Path, Path],
    build_dir: Path,
    zig: Path,
    js8_source: Path | None = None,
) -> list[Path]:
    generated = build_dir / "generated"
    build_js8_tables(generated, js8_source)
    plugin = destination / "FT8.FXP"
    build_plugin(Path(__file__).resolve().parent, plugin, sdk_libs, build_dir, zig, extra_includes=(generated,))
    return [plugin, *build_js8_dictionary(destination / "DATA/ft8/JSC", js8_source)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sd-root", type=Path, default=BUILD_DIR / "digital", help="Output SD-card root")
    parser.add_argument("--js8-source", type=Path, help="Local JS8Call v3.0.3 source checkout")
    parser.add_argument("--zig", type=Path, help="Zig executable")
    args = parser.parse_args()
    zig = args.zig or find_zig()
    sdk_libs = build_static_sdk_libs(BUILD_DIR / "sdk", zig)
    build_ft8_sd_plugin(args.sd_root / "FTX-1/PLUGINS", sdk_libs, BUILD_DIR / "plugins/ft8", zig, args.js8_source)


if __name__ == "__main__":
    main()
