# FSX v3 固件组合说明

本文按 `tools/build_release.py` 的实际构建流程记录中、英文 MAIN 与 DISPLAY 的输入、输出哈希和层间顺序。地址、字节数和阶段结果依据 `release-manifest.json`、`tools/compose_main.py`、配方 `patch.json` / `writes.json` 及 DISPLAY 构建清单。下表中的 SHA-256 均为完整 SFL 文件哈希；“改动字节”表示该层相对输入实际改变的字节数。SQ9PD 的 FTX-1 MAIN V40 与 DISPLAY V35 为上游来源，分发授权已确认。

## 中文 MAIN

`build_release.py` 的 `main-zh` 步骤调用 `tools/compose_main.py`。合成从官方 JP/CHN MAIN 开始；FXP MAIN 不会再次应用 SQ9PD。MIC 汉化在 FXP 后迁到 C4，以避开 C2 冲突。

| 层 / 工具步骤 | 输入 SHA-256 | 输出 SHA-256 | 改动字节 |
|---|---|---|---:|
| 官方 MAIN V01-13 → SQ9PD V40（322 段） | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | 10,573 |
| `lo-98-99-fix` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | 1 |
| `atas-cat-down-fix` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | 1 |
| `aprs-path-select-1-4` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | 3 |
| `menu-cjk-text --skip-aprs-code`（MAIN 文本侧） | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | `5ff8d9091bfcb2aa063522ae46dcc044bf7a68e56afa51dbf6fdab5e29126262` | 5,140 |
| BD8DIN FXP MAIN（不重复 SQ9PD） | `5ff8d9091bfcb2aa063522ae46dcc044bf7a68e56afa51dbf6fdab5e29126262` | `1c00187952d890b72e79c8f7979e504f0acf3a84ba5bce464295e9b7bdeb1cc3` | 3,055 |
| `mic-func-cjk`（文本/钩子迁到 C4） | `1c00187952d890b72e79c8f7979e504f0acf3a84ba5bce464295e9b7bdeb1cc3` | `8217ef65adb3f887ee0cc00b93ed653ceba411dfa45dad8a0335ae2546c9002a` | 628 |
| `mic-func-no-longpress` | `8217ef65adb3f887ee0cc00b93ed653ceba411dfa45dad8a0335ae2546c9002a` | `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f` | 9 |

最终中文 MAIN：SHA-256 `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f`，SFL CRC `2ADC84C0`（3,245,284 B）。对应执行步骤为 `main-zh` → `compose_main.py`。

### 中文 MAIN 配方作用和写入范围

区间是闭区间。长度表示配方登记的写入字节；“实际改动”取自合成层差异统计，因此当覆盖范围内有原值不变时，两者可能不同。

| 配方 | 作用 | 登记写入地址范围与字节数 |
|---|---|---|
| `lo-98-99-fix` | 修正 MAIN 98–99 MHz 本振表 A 第 26 项 profile N：21→20。 | `0xFFE952F2–0xFFE952F2`（1 B；实际改动 1 B） |
| `atas-cat-down-fix` | 将 CAT `AC` 的 ATAS 下调方向判断改为与上调对称。 | `0xFFF377A9–0xFFF377A9`（1 B；实际改动 1 B） |
| `aprs-path-select-1-4` | 放开 PATH SELECT、CAT `EX060401` 的 0..6 范围，并扩大 MY PACKET 预览长度。 | `0xFFF135CD–0xFFF135CE`（2 B）；`0xFFF241F8–0xFFF241FA`（3 B）；`0xFFF60E6E–0xFFF60E6F`（2 B）。登记共 7 B，实际改动 3 B。 |
| `menu-cjk-text`（MAIN 文本侧） | 按 CSV 原位替换 MAIN 菜单文字；APRS PATH 上限字节由前一配方处理，本步使用 `--skip-aprs-code`。 | 共 39 个区间，登记 12,520 B，实际改动 5,140 B：`0xFFE86468–0xFFE86591`（298 B）、`0xFFE8659F–0xFFE867B3`（533 B）、`0xFFE868EF–0xFFE8692D`（63 B）、`0xFFE86CF4–0xFFE86D08`（21 B）、`0xFFE86D1E–0xFFE86D32`（21 B）、`0xFFE8725E–0xFFE872DB`（126 B）、`0xFFE87330–0xFFE8736E`（63 B）、`0xFFE873D8–0xFFE87401`（42 B）、`0xFFE87495–0xFFE874BE`（42 B）、`0xFFE874E9–0xFFE87527`（63 B）、`0xFFE87552–0xFFE87566`（21 B）、`0xFFE8768D–0xFFE876A1`（21 B）、`0xFFE876B7–0xFFE876CB`（21 B）、`0xFFE876E1–0xFFE876F5`（21 B）、`0xFFE8770B–0xFFE87749`（63 B）、`0xFFE87774–0xFFE877C7`（84 B）、`0xFFE8781C–0xFFE87956`（315 B）、`0xFFE87981–0xFFE879BF`（63 B）、`0xFFE87A7D–0xFFE87A91`（21 B）、`0xFFE87C21–0xFFE87E18`（504 B）、`0xFFE87E58–0xFFE87F53`（252 B）、`0xFFE87FFC–0xFFE8808E`（147 B）、`0xFFE8821E–0xFFE88232`（21 B）、`0xFFE88830–0xFFE88859`（42 B）、`0xFFE88899–0xFFE888C2`（42 B）、`0xFFE8914B–0xFFE891B3`（105 B）、`0xFFE89493–0xFFE894FB`（105 B）、`0xFFE8997F–0xFFE89A26`（168 B）、`0xFFE89A3C–0xFFE89B8B`（336 B）、`0xFFE89C73–0xFFE89CC6`（84 B）、`0xFFE8BB81–0xFFE8C486`（2,310 B）、`0xFFE8C49C–0xFFE8CC90`（2,037 B）、`0xFFE8CCE5–0xFFE8CE0A`（294 B）、`0xFFE8CE20–0xFFE8CF99`（378 B）、`0xFFE8CFAF–0xFFE8D056`（168 B）、`0xFFE8D096–0xFFE8D63E`（1,449 B）、`0xFFE8D654–0xFFE8D6D1`（126 B）、`0xFFE8D6E7–0xFFE8DEDB`（2,037 B）、`0xFFF102BB–0xFFF102C7`（13 B）。 |
| BD8DIN FXP MAIN | 编译 FXP MAIN v3.0.1 代码并应用其钩子、按钮表及 C2/C4 段；MAIN 代码 525 B、C2 段 1,248 B、C4 段 1,264 B（位于 `0xFFF7C880..0xFFF7D4E4` 内，严格排在 `mic-func-cjk` 之前互不重叠）。 | 共 20 个登记区间，3,115 B；实际改动 3,055 B：`0xFFE9B7E0–0xFFE9B7E3`（4 B）、`0xFFEA12FB–0xFFEA12FE`（4 B）、`0xFFED60CB–0xFFED60CF`（5 B）、`0xFFED7AF1–0xFFED7AF5`（5 B）、`0xFFED7F3F–0xFFED7F4B`（13 B）、`0xFFF004F3–0xFFF004F6`（4 B）、`0xFFF0C7F6–0xFFF0C7F8`（3 B）、`0xFFF0CC47–0xFFF0CC4A`（4 B）、`0xFFF0CFEE–0xFFF0CFF0`（3 B）、`0xFFF0CFF5–0xFFF0CFFA`（6 B）、`0xFFF0D03E–0xFFF0D040`（3 B）、`0xFFF0D076–0xFFF0D079`（4 B）、`0xFFF0D0B7–0xFFF0D0B9`（3 B）、`0xFFF0D297–0xFFF0D29B`（5 B）、`0xFFF0ED42–0xFFF0ED45`（4 B）、`0xFFF0EDC5–0xFFF0EDC8`（4 B）、`0xFFF0F1CE–0xFFF0F1D1`（4 B）、`0xFFF68BA0–0xFFF6907F`（1,248 B）、`0xFFF7C880–0xFFF7CD6F`（1,264 B）、`0xFFF87DC2–0xFFF87FCE`（525 B）。 |
| `mic-func-cjk`（迁址版） | MIC P1..P4 增加“短按上一次/短按菜单”等值；值文本 525 B 与分派钩子 90 B 放到 C4，中间留 3 B。 | 13 个区间，登记 652 B，实际改动 628 B：`0xFFEED0DA–0xFFEED0DD`（4 B）、`0xFFF07ADB–0xFFF07ADD`（3 B）、`0xFFF07AE8–0xFFF07AED`（6 B）、`0xFFF12E92–0xFFF12E94`（3 B）、`0xFFF12EA6–0xFFF12EA8`（3 B）、`0xFFF12EBA–0xFFF12EBC`（3 B）、`0xFFF12ECE–0xFFF12ED0`（3 B）、`0xFFF21B37–0xFFF21B39`（3 B）、`0xFFF21BA7–0xFFF21BA9`（3 B）、`0xFFF21C17–0xFFF21C19`（3 B）、`0xFFF21C87–0xFFF21C89`（3 B）、C4 文本 `0xFFF7C600–0xFFF7C80C`（525 B）、C4 钩子 `0xFFF7C810–0xFFF7C869`（90 B）。 |
| `mic-func-no-longpress` | 在上一层基础上将 9 个计数值从 24 降至 23，隐藏“长按菜单”选项。 | 9 处各登记 3 B 指令范围，实际改动各 1 B（共 9 B）：`0xFFF07ADB–0xFFF07ADD`、`0xFFF12E92–0xFFF12E94`、`0xFFF12EA6–0xFFF12EA8`、`0xFFF12EBA–0xFFF12EBC`、`0xFFF12ECE–0xFFF12ED0`、`0xFFF21B37–0xFFF21B39`、`0xFFF21BA7–0xFFF21BA9`、`0xFFF21C17–0xFFF21C19`、`0xFFF21C87–0xFFF21C89`。这些写入都位于 `mic-func-cjk` 已登记区域内。 |

SQ9PD V40 是 322 个登记区间，共 10,573 B。完整区间清单和预期旧字节在 `release-inputs/vendor/fxp/tools/sq9pd_mod_data.json`；构建输出的 MAIN 层清单记录 322 个区间。FXP MAIN 的工具链输出与所锁定的 FXP MAIN 目标相符；本流程不把 SQ9PD 再套一次。

## 英文 MAIN

`build_release.py` 的 `main-en` 步骤调用 `tools/build_main_en.py`。英文 MAIN 保留与语言无关的 98–99 MHz、ATAS CAT 下调及 APRS PATH 配方；不含 `menu-cjk-text`、`mic-func-cjk`、`mic-func-no-longpress`，也不运行菜单常量同步。

| 层 / 工具步骤 | 输入 SHA-256 | 输出 SHA-256 | 改动字节 |
|---|---|---|---:|
| 官方 MAIN V01-13 → SQ9PD V40 | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | 10,573 |
| `lo-98-99-fix` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | 1 |
| `atas-cat-down-fix` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | 1 |
| `aprs-path-select-1-4` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | 3 |
| BD8DIN FXP MAIN | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4` | 3,055 |

最终英文 MAIN：SHA-256 `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4`，SFL CRC `91E8BB15`（3,245,284 B）。英文配方的地址范围与上表的三个修复配方及 FXP MAIN 对应；FXP 的 20 个区间与中文支路相同。执行步骤为 `main-en` → `build_main_en.py`。

## DISPLAY 组合

`build_release.py` 先以官方 DISPLAY 为输入生成 SQ9PD V35 菜单基底；英文和中文共享该层。

| 层 / 工具步骤 | 输入 SHA-256 | 输出 SHA-256 | 说明 |
|---|---|---|---|
| 官方 DISPLAY V01-10 → SQ9PD V35（`sq9pd_v35_display`） | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | 两种语言共用；SFL CRC `C43EE84B`。 |
| 字体夹具 SFL → 提取的 v16a 字体 | `d77fd9bdae140bee25096a5c867f8e46086c24320ce80fff6eb991314fe82bdc` | `f02dd56fc453cb2f801519920a273cf3ece28829146cf789742b86c99c88fc03` | 字体内容 SHA-256，2,020,484 B，CRC32 `B3BC2DD2`。 |
| 中文字体定位器（`zh-cjk-font-locator`） | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `7a719bb9873eb120375fe6d39fe1aece960b15a316c4f459d6ae3947742f37e2` | 入口 `0x60415BAC`、P1 代码及 NOR `0x2D0000` 的 CJKT 字体包。 |
| `menu-cjk-text` DISPLAY 侧（`zh-display-menu-cjk`） | `7a719bb9873eb120375fe6d39fe1aece960b15a316c4f459d6ae3947742f37e2` | `5f85fd0adeae73bfcfc494da3f431d31c4dde03486c15db5e07ed632dab2aefb` | 处理 DISPLAY 解码钩子、码表和菜单文本；同时从 MAIN 前置哈希 `43a44b27…` 生成文本侧结果 `5ff8d909…`。 |
| 更新页匹配常量（`zh-display-main-match`） | `5f85fd0adeae73bfcfc494da3f431d31c4dde03486c15db5e07ed632dab2aefb` | `5984ba5f732e31ab28f5ee9e8bd867a6989d51c53e590fd46066a5825d37cf00` | 根据最终中文 MAIN `2e4ea15f…` 同步 `0x606BF60E`（20 B）和 `0x606BF623`（21 B）。 |
| 配方子集重建候选（加 APP 按钮门控） | `5984ba5f732e31ab28f5ee9e8bd867a6989d51c53e590fd46066a5825d37cf00` | `701441ae9a3f91050f002eb35ea9f1aef51ac62bf03016dc4408b34b9e8d5ee9` | 在 `0x604C04D6` 写 2 B（`09 2b`→`0e 2b`）；仅作基线对照，不是 `display-zh` 的实际输入。 |
| `display-zh`：FSX v3（`impl/build_r9.py --lang zh`） | `f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac` | `aaf7efa98ea758a3d9a2a9fdfda182dbf8c52263e55ef0dde14de31b7045b8e9` | 实际使用锁定的 `baseline-v2-dev` 中文 DISPLAY；输出 SFL CRC `CBFE54A9`（4,973,984 B）。 |
| `display-en`：FSX v3（`impl/build_r9.py --lang en`） | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `55ddd3ba27fa72923e2d85f648eaaf2f0f6cd488d4cfc4e05f2c07ea1976589a` | 直接从 SQ9PD V35 英文基底构建；不应用中文字体定位器、菜单汉化或更新页中文常量。输出 SFL CRC `B6886520`（2,940,423 B）。 |

### 中文 DISPLAY 的锁定基线差异

当前构建会从 SQ9PD V35、中文字体定位器、`menu-cjk-text` 和 MAIN 匹配常量生成候选 SFL `701441ae…`，再与锁定中文基线 `f7edc069…` 比较。`release-manifest.json` 记录两者有 13,220 个重叠字节不一致，分布在 136 个区间；候选比锁定基线短 3,788 B。两者载荷不相同。因此 `display-zh` 按构建脚本读取锁定 `baseline-v2-dev`，再应用 FSX v3；说明中的候选重建哈希不是最终中文 DISPLAY 的直接前置输入。英文版以 SQ9PD V35 基底作为 `build_r9.py` 输入，不叠加上述中文层。

## 发布输出与复现步骤

从一对匹配的官方 MAIN V01-13 / DISPLAY V01-10 SFL 开始，`tools/build_release.py` 的流程为：

1. 校验官方输入与 `release-inputs/SHA256SUMS.json`，并生成 `sq9pd_v35_display`。
2. 运行 `main-zh`（`compose_main.py`）和 `main-en`（`build_main_en.py`）。
3. 运行 `display-zh` / `display-en`（`impl/build_r9.py`），再组合对应语言的 MAIN、DISPLAY 与 SD 树。
4. 写出 `release-manifest.json`，记录各输出和 SD 文件哈希。

最终四个 SFL 的 SHA-256：中文 MAIN `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f`；中文 DISPLAY `aaf7efa98ea758a3d9a2a9fdfda182dbf8c52263e55ef0dde14de31b7045b8e9`；英文 MAIN `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4`；英文 DISPLAY `55ddd3ba27fa72923e2d85f648eaaf2f0f6cd488d4cfc4e05f2c07ea1976589a`。
