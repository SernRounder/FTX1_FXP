# 第三方声明

除下列组件外，本目录平台源码、SDK、构建工具和文档按随附 `LICENSE`（MIT）发布。许可只适用于相应自有代码，不扩展到 Yaesu 原厂固件。

| 来源 | 许可/状态 | 用途与位置 |
|---|---|---|
| BD8DIN 的 FXP 插件平台与迁入应用 | MIT；保留上游许可文本 | FXP MAIN/DISPLAY 接口与构建组件（见 `release-inputs/vendor/fxp/`）；CW 译码器（`apps/cw_skimmer/`）及 FT8/FT4/JS8 源码（`apps/ft8/`）按上游开源条款随源码提供，未预设预编译包于 `release/{zh,en}/FTX-1/`。 |
| SQ9PD FTX-1 修改 | 上游来源；授权已确认 | MAIN V40 与 DISPLAY V35 修改，见 `release-inputs/vendor/fxp/tools/sq9pd_mod_data.json`。保留来源署名，不将补丁数据标记为 MIT。 |
| JS8Call JSC 分页词典生成器 | GNU GPL v3 or later；保留上游声明 | `apps/ft8/build_js8_dictionary.py` 从 JS8Call-improved 上游 `JS8_JSC/JSC_map.cpp`（revision `4c592bd9...`，copyright 2018 Jordan Sherer / KN4CRD）生成 256 个分页文件 `00.BIN..FF.BIN` 及 `COPYING.TXT`/`SOURCE.TXT`。词典二进制本身不随本仓库分发，由用户/构建者在本地生成后放入 SD 卡 `FTX-1/APP/DATA/js8/JSC/`。 |
| Noto Sans 与 Noto Sans CJK | SIL Open Font License 1.1（OFL） | 构建中文系统字库与界面字形。字体由构建者从上游另行下载；仓库保留许可证副本 `release-inputs/fonts/LICENSE-Noto-Core.txt` 和 `LICENSE-Noto-CJK.txt`。版本、下载地址和 SHA-256 见 `docs/BUILD.md`。 |
| DejaVu Sans | DejaVu / Bitstream Vera 字体许可 | 字体回退与覆盖率检查。字体由构建者从上游另行下载；许可证副本见 `release-inputs/fonts/LICENSE-DejaVu.txt`。版本、下载地址和 SHA-256 见 `docs/BUILD.md`。 |
| `ft8_lib` | MIT；未随本目录分发 | `release/{zh,en}/FTX-1/` 与平台固件不链接该库；仅在构建可选 `FT8.ftx1app` / `FT4.ftx1app` 时通过 `apps/ft8/build_ft8_v3.py --ft8-lib` 由构建者外部提供（`JS8.ftx1app` 不依赖 `ft8_lib`）。 |
| Yaesu Musen Co., Ltd. 官方固件 | Yaesu 固件权利不在 MIT 范围内 | 官方 SFL 由用户自行取得并作为构建输入。发布目录中的 MAIN/DISPLAY SFL 含 Yaesu 原厂代码及授权补丁，不应将其视作 MIT 代码。 |

本目录不包含呼号样本。发布包中的 DMR 诊断数据由构建器生成，不含个人呼号。
