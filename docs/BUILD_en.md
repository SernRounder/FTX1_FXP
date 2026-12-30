[简体中文](BUILD.md) | **English**

# Building from source

You do not need to build anything to install the firmware; use [Releases](https://github.com/SernRounder/FTX1_FXP/releases/latest). Writing an app does not require building the firmware either; see the [SDK](../sdk/README_en.md).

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

Use `--fxp-python` for an interpreter with `pyelftools`, `capstone`, and `Pillow`, and `--recipe-python` for one with `keystone-engine`, `fontTools`, and `Pillow` when separate environments are needed. The builder refuses to overwrite an existing output directory; use a new directory for each build. The release-input and external-font inventory is `release-inputs/SHA256SUMS.json`. 

## Optional plugins (CW / FT8 / FT4 / JS8)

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

See [`docs/TESTING_en.md`](TESTING_en.md) for running the offline test suite and verification pipeline.
