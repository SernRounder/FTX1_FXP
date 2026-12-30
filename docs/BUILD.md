**简体中文** | [English](BUILD_en.md)

# 从源码构建

只想安装固件的用户不需要构建，请直接使用 [Releases](https://github.com/SernRounder/FTX1_FXP/releases/latest)。只写 App 也不需要构建固件，见 [SDK](../sdk/README_zh.md)。

构建需要用户自行取得匹配的官方 MAIN V01-13 与 DISPLAY V01-10 SFL。构建器校验类型、容器 CRC 和 SHA-256；不要将官方原始 SFL 加入公开发布目录。工具链建议使用 GNU-RX 13.2.0 与 Zig 0.14.1。Python 构建环境需要 `pyelftools`、`capstone`、`Pillow`、`keystone-engine` 和 `fontTools`。

字体源文件不随仓库分发。按下表下载，放到仓库根目录的 `fonts/`（或传给 `--fonts-dir` 的目录），文件名和 SHA-256 必须匹配：

| 文件 | 上游 / 版本 | 官方下载地址 | SHA-256 |
|---|---|---|---|
| `NotoSans-Regular.ttf` | Ubuntu 软件包 fonts-noto-core 20201225-2build1 | [fonts-noto-core_20201225-2build1_all.deb](http://archive.ubuntu.com/ubuntu/pool/main/f/fonts-noto/fonts-noto-core_20201225-2build1_all.deb)，取包内 `usr/share/fonts/truetype/noto/NotoSans-Regular.ttf` | `89c3c497f618fdaa0b2d1e98fef93582f28c71debd2c4a8cdf41f190ced2909d` |
| `NotoSansCJK-Regular.ttc` | Noto Sans CJK 2.004 | [03_NotoSansCJK-OTC.zip](https://github.com/notofonts/noto-cjk/releases/download/Sans2.004/03_NotoSansCJK-OTC.zip)，取包内 `NotoSansCJK-Regular.ttc` | `b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a` |
| `DejaVuSans.ttf` | Ubuntu 软件包 fonts-dejavu-core 2.37-8build1 | [fonts-dejavu-core_2.37-8build1_all.deb](http://archive.ubuntu.com/ubuntu/pool/main/f/fonts-dejavu/fonts-dejavu-core_2.37-8build1_all.deb)，取包内 `usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` | `b4c632e3cdf9acc7f28758fb5a323c8524d7fc6660d46904d9b6cbe2809c419c` |

注意：Noto Sans 和 DejaVu Sans 在上游发布包中的文件与此处锁定的不是同一份（字节不同），请使用上表中的 Ubuntu 软件包。`.deb` 可以用 `dpkg-deb -x` 或 `ar x` 加 `tar` 解开。

```sh
mkdir -p inputs tmp fonts
# 将用户自备的官方 SFL 放入 inputs/
export TMPDIR="$PWD/tmp"
export FXP_RX_TOOLCHAIN="toolchains/gcc-rx-elf/bin"
export FXP_ZIG="toolchains/zig"
python3 tools/build_release.py \
  --official-main inputs/FTX-1_MAIN_V0113.SFL \
  --official-display inputs/FTX-1_DISPLAY_V0110.SFL \
  --fonts-dir fonts \
  --out-dir out/release
```

如需分离 Python 依赖环境，可通过 `--fxp-python` 指定包含 `pyelftools`、`capstone`、`Pillow` 的解释器，通过 `--recipe-python` 指定包含 `keystone-engine`、`fontTools`、`Pillow` 的解释器。工具会拒绝覆盖已有输出目录；请每次使用新的输出目录。发布输入和外置字体清单位于 `release-inputs/SHA256SUMS.json`。

## 可选插件（CW / FT8 / FT4 / JS8）

`release/{zh,en}/FTX-1/APP/` 默认只含平台核心应用；CW 译码与数字模式插件可按需从源码构建后放入 SD 卡 `FTX-1/APP/`：

```sh
# 1. 构建 CW 译码器 (apps/cw_skimmer/ -> CW.ftx1app)
FXP_ZIG="$FXP_ZIG" python3 apps/cw_skimmer/build_cw_v3.py --out-dir out/plugins

# 2. 构建 FT8 / FT4 / JS8（FT8/FT4 需外置 --ft8-lib 源码目录；JS8 词典由 GPL-3.0+ 上游源码生成）
FXP_ZIG="$FXP_ZIG" python3 apps/ft8/build_ft8_v3.py \
  --ft8-lib /path/to/ft8_lib \
  --out-dir out/plugins --install-sd
# 或单独生成 JS8 JSC 分页词典至 SD 目录 FTX-1/APP/DATA/js8/JSC/ (00.BIN..FF.BIN)
python3 apps/ft8/build_js8_dictionary.py out/plugins/zh/FTX-1/APP/DATA/js8/JSC
```

离线测试与契约验证流水线使用方式见 [`docs/TESTING.md`](TESTING.md)。
