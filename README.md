# FSX v3 for Yaesu FTX-1

FSX v3.1.5 是运行在 FTX-1 DISPLAY 侧的全屏应用平台，平台版本 `0x00030105`，应用与模块 ABI 仍为 `0x0301`。桌面、运行时模块和应用包从 SD 卡加载；兼容最低平台版本为 `0x00030001` / `0x00030000` 的已编译 `0x0301` 应用与插件。本目录包含构建源码、SDK、可复现测试体系、汉化与平台配方，以及中文和英文发布包。

`main` 即 FSX v3.1.5c（平台版本 `0x00030105`，同时保留 `v3.1.5` 分支，2026-12-10 通过实机测试后快进）；`v3.1.4`、`v3.1.3` 等此前分支保留。源码、SDK、可复现验证及双语 HIL 包位于本目录。此前 FSX v3.1.2 的合并背景与用户决定见 [`RELEASE-NOTES.md`](RELEASE-NOTES.md)。原 FXP v2 `main` 保存在 `v2` 分支（另有 `v2.0` 标签）；`v3.0.1`、`v3.1.0`、`feat/v3.0.2` 等旧分支保留。CW 译码与 FT8/FT4/JS8 已由源码迁移至 `apps/cw_skimmer/` 与 `apps/ft8/`；其余 FXP v2 插件（如 SWR Scanner）迁移由插件作者负责，见 [`docs/FXP-V2-TO-V3-PLUGIN-MIGRATION.md`](docs/FXP-V2-TO-V3-PLUGIN-MIGRATION.md) 和 [`docs/BD8DIN-TODO.md`](docs/BD8DIN-TODO.md)。

## 发布内容

- `release/zh/FTX-1/` 与 `release/en/FTX-1/`：配套的 MAIN、DISPLAY 固件和基础 SD 卡目录（含运行时模块、字库与 10 个平台内置应用；CW / FT8 / FT4 / JS8 插件需按下方说明另行从源码构建）。
- `sdk/`：API 头文件（ABI `0x0301`）、链接脚本、打包器、应用构建器、DEMO3/CUBE3D 示例和模板。
- `release-inputs/`：可公开的构建输入、补丁、字体许可证和哈希清单。不含 Yaesu 官方 MAIN/DISPLAY 原始 SFL，也不含字体源文件。
- `docs/`：API 与参考手册（[`API-V3.md`](docs/API-V3.md)、[`API-REFERENCE.md`](docs/API-REFERENCE.md)）、[`APP-DEVELOPMENT.md`](docs/APP-DEVELOPMENT.md) App 开发指南、[`DEVELOPER-GUIDE.md`](docs/DEVELOPER-GUIDE.md)、[`TESTING.md`](docs/TESTING.md)、[`MEMORY-MAP.md`](docs/MEMORY-MAP.md)、[`PITFALLS.md`](docs/PITFALLS.md)、[`DEPENDENCIES.md`](docs/DEPENDENCIES.md)、架构（[`ARCHITECTURE.md`](docs/ARCHITECTURE.md)）、数据来源（[`DATA-SOURCES.md`](docs/DATA-SOURCES.md)）、契约（[`CONTRACT-V3.md`](docs/CONTRACT-V3.md)）及 FXP v2 迁移说明。
- `apps/cw_skimmer/`、`apps/ft8/`：已迁移至 FSX ABI `0x0301`（兼容 v3.0.1 与 v3.1.5）的 CW 译码器与 FT8/FT4/JS8 应用源码及构建脚本。

## 安装

1. 备份电台设置，并保留与设备对应的官方 MAIN、DISPLAY SFL，以便恢复。
2. 将 `release/zh/FTX-1/` 或 `release/en/FTX-1/` 中的整个 `FTX-1` 目录复制到 SD 卡根目录。目录内包括 MAIN/DISPLAY SFL 和 `APP/` 内容；不要只复制应用目录。
3. 按电台的固件更新流程依次更新 MAIN 和 DISPLAY，并使用同一语言目录中的配套文件。不要混用不同语言包或不同版本的 SFL。
4. 更新完成后重新启动电台，SD 卡保持插入。

发射接口：实机链路尚待验证；需要发射功能的开发者请按[发射 API 文档](docs/TX-API.md)自行适配。

## 恢复官方固件

关机后按住 `QMB`、`V/M` 与 `M►V` 进入 `FIRMWARE UPDATE`。从 SD 卡选择用户自备的官方 MAIN 和 DISPLAY SFL，按 Yaesu 固件更新流程恢复两部分。恢复前确认官方 SFL 与设备区域和硬件版本相符。

## 从官方 SFL 构建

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

如需分离 Python 依赖环境，可通过 `--fxp-python` 指定包含 `pyelftools`、`capstone`、`Pillow` 的解释器，通过 `--recipe-python` 指定包含 `keystone-engine`、`fontTools`、`Pillow` 的解释器。工具会拒绝覆盖已有输出目录；请每次使用新的输出目录。发布输入和外置字体清单位于 `release-inputs/SHA256SUMS.json`。发射接口：实机链路尚待验证；需要发射功能的开发者请按[发射 API 文档](docs/TX-API.md)自行适配。

### 构建可选插件（CW / FT8 / FT4 / JS8）与测试体系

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

离线测试与契约验证流水线使用方式见 [`docs/TESTING.md`](docs/TESTING.md)。

## SDK 入口

从 `sdk/README_zh.md` 开始。最小应用模板在 `sdk/template/main.c`；独立示例在 `sdk/examples/`。`sdk/tools/build_app.py` 会编译并生成 `.ftx1app`。应用应只声明实际需要的能力，并检查 ABI、结构大小和可选函数指针。

## 参与开发

新接口、应用开发与贡献流程见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 贡献署名

- 简中支持、菜单汉化及中文写频、手咪/APRS 自定义、ATAS CAT 修复 — By BI7KGD
- CW、FT8 解码及 FXP 插件平台 — By BD8DIN
- 98–99 MHz 修复 — By BD7PPA
- 驻波扫描、底栏 4 页自定义 — By SQ9PD

本项目与 Yaesu 无隶属关系。平台代码、SDK 和构建工具的许可范围见 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`。
