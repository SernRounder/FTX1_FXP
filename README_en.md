# FSX v3 for Yaesu FTX-1

FSX v3.1.5 is a full-screen application platform for the FTX-1 DISPLAY, with platform version `0x00030105` and application and module ABI `0x0301`. The desktop, runtime module, and applications load from the SD card. Existing `0x0301` apps/plugins targeting `min_platform_version` `0x00030001` or `0x00030000` remain compatible. This directory contains the build sources, SDK, reproducible test suite, public patch inputs, and Chinese and English release packages.

`main` is FSX v3.1.5c (platform version `0x00030105`, also kept as branch `v3.1.5`; fast-forwarded on 2026-12-10 after passing real-device testing); earlier branches such as `v3.1.4` and `v3.1.3` are kept. The source, SDK, reproducible verification suite, and bilingual HIL packages are in this directory. The prior v3.1.2 merge history and user decisions are in [`RELEASE-NOTES_en.md`](RELEASE-NOTES_en.md). The former FXP v2 `main` is preserved on branch `v2` (plus the `v2.0` tag); older branches such as `v3.0.1`, `v3.1.0`, and `feat/v3.0.2` are kept. CW Skimmer and FT8/FT4/JS8 have been migrated from source in `apps/cw_skimmer/` and `apps/ft8/`; remaining FXP v2 plugin migrations (such as SWR Scanner) are tracked by the plugin author in [`docs/FXP-V2-TO-V3-PLUGIN-MIGRATION.md`](docs/FXP-V2-TO-V3-PLUGIN-MIGRATION.md) and [`docs/BD8DIN-TODO.md`](docs/BD8DIN-TODO.md).

## Contents

- `release/zh/FTX-1/` and `release/en/FTX-1/`: matching MAIN and DISPLAY firmware plus the base SD-card directory (containing the runtime module, system font, and 10 built-in platform apps; CW/FT8/FT4/JS8 plugins can be built from source as shown below).
- `sdk/`: API headers (ABI `0x0301`), linker script, packer, app builder, DEMO3/CUBE3D examples, and a template.
- `release-inputs/`: public build inputs, patches, font licenses, and a hash inventory. Official Yaesu MAIN and DISPLAY SFL files and font source files are not included.
- `docs/`: API and reference guides ([`API-V3_en.md`](docs/API-V3_en.md), [`API-REFERENCE_en.md`](docs/API-REFERENCE_en.md)), the [`APP-DEVELOPMENT_en.md`](docs/APP-DEVELOPMENT_en.md) app guide, [`DEVELOPER-GUIDE_en.md`](docs/DEVELOPER-GUIDE_en.md), [`TESTING_en.md`](docs/TESTING_en.md), [`MEMORY-MAP_en.md`](docs/MEMORY-MAP_en.md), [`PITFALLS_en.md`](docs/PITFALLS_en.md), [`DEPENDENCIES_en.md`](docs/DEPENDENCIES_en.md), architecture ([`ARCHITECTURE_en.md`](docs/ARCHITECTURE_en.md)), data sources ([`DATA-SOURCES_en.md`](docs/DATA-SOURCES_en.md)), contracts ([`CONTRACT-V3_en.md`](docs/CONTRACT-V3_en.md)), and the FXP v2 migration guide.
- `apps/cw_skimmer/` and `apps/ft8/`: CW Skimmer and FT8/FT4/JS8 application sources and build scripts migrated to FSX ABI `0x0301` (compatible with v3.0.1 and v3.1.5).

## Install

1. Back up radio settings and keep the official MAIN and DISPLAY SFL files for recovery.
2. Copy the complete `FTX-1` directory from either `release/zh/FTX-1/` or `release/en/FTX-1/` to the SD-card root. The directory contains both firmware files and `APP/`; do not copy only the app directory.
3. Use the radio's firmware update procedure to update MAIN and DISPLAY with the matching files from the same language directory. Do not mix files from different packages or versions.
4. Restart the radio with the SD card inserted.

Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using the [TX API documentation](docs/TX-API_en.md).

## Restore official firmware

With the radio off, hold `QMB`, `V/M`, and `M►V` to enter `FIRMWARE UPDATE`. Select user-provided official MAIN and DISPLAY SFL files from the SD card and follow Yaesu's update procedure to restore both modules. Confirm that the official files match the radio's region and hardware version.

## Build from official SFL files

Obtain matching official MAIN V01-13 and DISPLAY V01-10 SFL files. The builder checks their type, container CRC, and SHA-256. Do not add the original official SFL files to a public release directory. The recommended toolchain is GNU-RX 13.2.0 and Zig 0.14.1. The Python build environment needs `pyelftools`, `capstone`, `Pillow`, `keystone-engine`, and `fontTools`.

Font source files are not distributed with the repository. Download the listed versions from the upstream sources and place them in the repository's top-level `fonts/` directory, or pass another directory with `--fonts-dir`. File names and SHA-256 values must match:

| File | Upstream / version | Official download | SHA-256 |
|---|---|---|---|
| `NotoSans-Regular.ttf` | Ubuntu package fonts-noto-core 20201225-2build1 | [fonts-noto-core_20201225-2build1_all.deb](http://archive.ubuntu.com/ubuntu/pool/main/f/fonts-noto/fonts-noto-core_20201225-2build1_all.deb); use `usr/share/fonts/truetype/noto/NotoSans-Regular.ttf` from the package | `89c3c497f618fdaa0b2d1e98fef93582f28c71debd2c4a8cdf41f190ced2909d` |
| `NotoSansCJK-Regular.ttc` | Noto Sans CJK 2.004 | [03_NotoSansCJK-OTC.zip](https://github.com/notofonts/noto-cjk/releases/download/Sans2.004/03_NotoSansCJK-OTC.zip); use `NotoSansCJK-Regular.ttc` from the archive | `b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a` |
| `DejaVuSans.ttf` | Ubuntu package fonts-dejavu-core 2.37-8build1 | [fonts-dejavu-core_2.37-8build1_all.deb](http://archive.ubuntu.com/ubuntu/pool/main/f/fonts-dejavu/fonts-dejavu-core_2.37-8build1_all.deb); use `usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` from the package | `b4c632e3cdf9acc7f28758fb5a323c8524d7fc6660d46904d9b6cbe2809c419c` |

Note: the Noto Sans and DejaVu Sans files in the upstream release archives are not byte-identical to the locked files; use the Ubuntu packages listed above. Unpack a `.deb` with `dpkg-deb -x`, or with `ar x` followed by `tar`.

```sh
mkdir -p inputs tmp fonts
# Place user-provided official SFL files in inputs/
export TMPDIR="$PWD/tmp"
export FXP_RX_TOOLCHAIN="toolchains/gcc-rx-elf/bin"
export FXP_ZIG="toolchains/zig"
python3 tools/build_release.py \
  --official-main inputs/FTX-1_MAIN_V0113.SFL \
  --official-display inputs/FTX-1_DISPLAY_V0110.SFL \
  --fonts-dir fonts \
  --out-dir out/release
```

Use `--fxp-python` for an interpreter with `pyelftools`, `capstone`, and `Pillow`, and `--recipe-python` for one with `keystone-engine`, `fontTools`, and `Pillow` when separate environments are needed. The builder refuses to overwrite an existing output directory; use a new directory for each build. The release-input and external-font inventory is `release-inputs/SHA256SUMS.json`. Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using the [TX API documentation](docs/TX-API_en.md).

### Building optional plugins (CW / FT8 / FT4 / JS8) and running tests

`release/{zh,en}/FTX-1/APP/` ships the core platform applications. CW Skimmer and digital-mode plugins can be built from source and copied to `FTX-1/APP/` on the SD card:

```sh
# 1. Build CW Skimmer (apps/cw_skimmer/ -> CW.ftx1app)
FXP_ZIG="$FXP_ZIG" python3 apps/cw_skimmer/build_cw_v3.py --out-dir out/plugins

# 2. Build FT8 / FT4 / JS8 (FT8/FT4 require external --ft8-lib; JS8 dictionary is generated from GPL-3.0+ upstream)
FXP_ZIG="$FXP_ZIG" python3 apps/ft8/build_ft8_v3.py \
  --ft8-lib /path/to/ft8_lib \
  --out-dir out/plugins --install-sd
# Or generate the paged JS8 JSC dictionary directly to FTX-1/APP/DATA/js8/JSC/ (00.BIN..FF.BIN)
python3 apps/ft8/build_js8_dictionary.py out/plugins/en/FTX-1/APP/DATA/js8/JSC
```

See [`docs/TESTING_en.md`](docs/TESTING_en.md) for running the offline test suite and verification pipeline.

## SDK

Start with `sdk/README_en.md`. The minimal template is `sdk/template/main.c`; examples are in `sdk/examples/`. `sdk/tools/build_app.py` builds and packages `.ftx1app` applications. Applications should request only the capabilities they use and validate the ABI, structure sizes, and optional function pointers.

## Contributing

See [`CONTRIBUTING_en.md`](CONTRIBUTING_en.md) for interface requests, app contributions, and the contribution process.

## Contributor credits

- Simplified Chinese support, menu localization and Chinese frequency entry, microphone/APRS customization, and the ATAS CAT fix — By BI7KGD
- CW and FT8 decoding, and the FXP plugin platform — By BD8DIN
- 98–99 MHz fix — By BD7PPA
- SWR scan and four-page bottom-bar customization — By SQ9PD

This project is not affiliated with Yaesu. See `LICENSE` and `THIRD_PARTY_NOTICES.md` for license scope.
