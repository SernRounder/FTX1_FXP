# FSX v3 构建与验证依赖

本文件集中记录复现构建和回归所需的工具链、输入资产、测试转储与 ROM 绑定点。选择新增 `DEPENDENCIES.md`，而不扩写 `ARCHITECTURE.md`：这些版本、哈希、环境变量和补丁绑定属于构建 / 测试输入契约，不是运行时内存架构。

本文件面向 v3.1.5c 所对应的 DISPLAY V0110 与 MAIN V0113。工具链路径使用环境变量或目录占位符，不记录本机绝对路径。当前平台版本、构建和测试入口分别见 `README.md:3-5,28-55`、`docs/TESTING.md:21-38,70-75`。

## 工具链

| 依赖 | 版本 / 参数 | 用途与约束 | 证据 |
|---|---|---|---|
| Zig | `0.14.1` | DISPLAY / MAIN 构建入口接受 `FXP_ZIG` 等环境变量；版本必须与本轮 release lock 一致 | `README.md:28-30`、`impl/build_r9.py:122-135` |
| GNU RX | `gcc-rx-elf 13.2.0` | MAIN 审计与 RX 目标工具；通过 `FXP_RX_TOOLCHAIN` 指定工具链 `bin` 目录 | `README.md:30`、`docs/TESTING.md:72-75` |
| Clang / LLD | 版本由调用环境提供；快照不锁定 | 按目标单元选择 `-mthumb` 或 `-marm`；浮点配置包括 `-mfloat-abi=soft`、`softfp` 和 `-mfpu=vfpv3-d16` | 不将维护者本机编译器版本作为项目锁 | 参数证据：`impl/build_r9.py:425-446,545-569`；SDK 要求见 `sdk/README_zh.md:18-29` |
| Python 测试环境 | Python 3；测试依赖见测试指南 | 使用独立 Python venv；包版本由调用环境管理，不是此快照的锁。转储分析前设置 `ulimit -v 16000000`，worker 也受该默认限制 | `docs/TESTING.md:49,70-75` |
| FXP 构建环境 | Python 3 与仓库列出的构建依赖 | 使用 `FXP_ZIG` / `FXP_RX_TOOLCHAIN` 环境指定工具位置；不要固化本机绝对路径 | 精确解释器与包版本属于维护者本机环境记录，不作为公开版本锁；依赖入口见 `README.md:30`、`docs/TESTING.md:70-75` |
| 通用分析 venv | `unicorn`、`capstone`、`keystone-engine`、`fontTools` 等 | 与 FXP 专用环境分开记录；快照不锁定这些本机包版本 | 依赖名见 `docs/TESTING.md:70-75`；具体版本由调用环境管理 |

可移植路径示例只使用占位符，不是新增项目选项：

```sh
export TMPDIR="${TASK_TMPDIR}"
export FXP_ZIG="${TOOLCHAIN_ROOT}/zig"
export FXP_RX_TOOLCHAIN="${TOOLCHAIN_ROOT}/gcc-rx-elf/bin"
export FSX_FONTS_DIR="${FONTS_DIR}"
```

需要分离 Python 依赖时，`build_release.py` 可分别通过 `--fxp-python` 和 `--recipe-python` 指定解释器；实际 venv 位置应由调用环境提供。不要把本机绝对路径复制到发布文档中。

## 官方输入、基线与字体

| 输入 | 版本 / 用途 | SHA-256 | 证据与说明 |
|---|---|---|---|
| 官方 DISPLAY SFL | V0110，维护者构建输入 | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` | 维护者本机官方输入清单记录；该原始输入不随公开仓库分发，构建器会校验类型、CRC 与哈希：`tools/build_release.py:73-83,203-206` |
| 官方 MAIN SFL | V0113，配对构建输入 | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | 维护者本机官方输入清单记录；原始输入未随公开仓库分发 |
| 中文 DISPLAY 派生基线 | V0110 | `f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac` | `impl/build_r9.py:48-58`；不是原始官方 SFL |
| SQ9PD 英文 DISPLAY 基线 | V35 派生基线 | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `impl/build_r9.py:48-58`；作为英文基线输入，不替代官方 MAIN / DISPLAY |
| `NotoSans-Regular.ttf` | Noto Sans | `89c3c497f618fdaa0b2d1e98fef93582f28c71debd2c4a8cdf41f190ced2909d` | `README.md:32-40`；需使用锁定的 Ubuntu 软件包文件 |
| `NotoSansCJK-Regular.ttc` | Noto Sans CJK `2.004` | `b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a` | `README.md:32-40` |
| `DejaVuSans.ttf` | DejaVu Sans | `b4c632e3cdf9acc7f28758fb5a323c8524d7fc6660d46904d9b6cbe2809c419c` | `README.md:32-40` |
| SQ9PD 字体夹具 `sq9pd-v35-font.SFL` | 英文基线字体输入 | `d77fd9bdae140bee25096a5c867f8e46086c24320ce80fff6eb991314fe82bdc` | `release-inputs/SHA256SUMS.json:7,22-28` |

原始官方 SFL 与字体源文件不随 release-root 快照分发。哈希锁只能证明预期输入值；若未取得对应原始文件，本轮不能独立重算哈希。`release-inputs/README.md:2-4` 说明公开输入边界。

## 测试输入与环境变量

| 输入 | 环境变量 / 参数 | 使用方式 | 证据 |
|---|---|---|---|
| 官方 DISPLAY 基线 | `FSX_STOCK_BASELINE_SFL` | 指向官方 DISPLAY V0110 SFL | `docs/TESTING.md:28-35,74` |
| 中文 DISPLAY 基线 | `FSX_ZH_BASELINE_SFL` | 指向锁定的中文 V0110 派生基线 | `docs/TESTING.md:30-31,74` |
| SQ9PD 英文 DISPLAY 基线 | `FSX_EN_BASELINE_SFL` | 指向锁定的 SQ9PD 英文派生基线 | `docs/TESTING.md:30-31,74` |
| 字体目录 | `FSX_FONTS_DIR` | 包含以上已锁定字体 | `docs/TESTING.md:32,75` |
| Zig / GNU RX | `FXP_ZIG`、`FXP_RX_TOOLCHAIN` | 由环境提供可执行文件或 `bin` 目录位置 | `docs/TESTING.md:33-35,75` |
| DUMP v17 | `FSX_W9_DUMP_V17_DIR` | 未设置时关联 DUMP 用例跳过；测试数据按 800×480 RGB565 帧缓冲解析 | `impl/test_w9_spectrum_unicorn.py:13-15,162-179`；转储统计由维护者离线分析（A/I） |
| DUMP stock | `FSX_W9_DUMP_STOCK_DIR`；未设置时取 `FSX_W9_DUMP_V17_DIR` 同级目录下的 `DUMP stock` | 与 v17 比较官方 DISPLAY V0110 原始基线；两份转储须处于可解析路径 | `impl/test_w9_spectrum_unicorn.py:12-15,162-179` |

维护者离线转储元数据核验（A）确认转储完整且分段校验通过。两份转储是状态快照，不可把逐字节差异直接当成精确分配量；动态栈、文件缓冲和页面状态会改变内容。运行 Python 转储分析前使用 `ulimit -v 16000000`。

## v3.1.5c 行带回归与常驻区余量

- GR1 保存带为 `y=146..420`，plain lean 使用 `0x103`，scope lean 使用 `0x303`；scope 另保存 FB2 `y=215..420`。旧 `0x103` / `0x303` 记录仍按 `y=215..420` 解释。依据：`RELEASE-NOTES.md:2-4,8-11`、`impl/fsx.c:83-90,3941-3963`；旧头兼容为维护者离线分析（A/I）。
- 维护者离线回归验证 plain lean 面板行带保留及旧 scope/grid 头兼容（A/I）。当前 cache-clean 变异覆盖见 `impl/mutation_checks.py:298-308`。
- 常驻 stub 正好等于 `12,288 B` 门槛，额外余量为 `0 B`。新增常驻实现应迁入运行时模块或扩展段，不得放宽余量门槛。依据：维护者离线静态构建复核（A）。

## DISPLAY ROM / 构建绑定点

### 24 个构建差异范围

v3.1.6c 的 `build_r9.py` 维护 24 个允许的构建差异范围：23 个固定 patch site，加一个 FSX 核心差异区 `TAIL`。相较 v3.1.5c，固定 site 从 22 增至 23，差异范围从 23 增至 24。新增 site 是登记在 `claims.json` 的 E9 RX `0x604C98F4`；E9 TX 复用现有 `PROTO_CLAIM` `0x604146B4`，不改写 `0x60414694`。6 个受保护区域仍逐字节不变。地址只对基线 DISPLAY V0110 有效；每个新 site 均须匹配原始字节。定义见 `impl/build_r9.py:62-120`、写入 / diff 校验见 `impl/build_r9.py:1030-1080`。

| 类型 | 标识 | 地址 | 类型 | 标识 | 地址 |
|---|---|---:|---|---|---:|
| A32 | `SENDER` | `0x604128B0` | A32 | `ROOT` | `0x60443AE8` |
| A32 | `TOUCH_SEND` | `0x60423474` | A32 | `ROOT_SLEEP_RETURN` | `0x60443B14` |
| A32 | `ENC_SEND` | `0x60414EB0` | A32 | `PROTO_CLAIM` | `0x604146B4` |
| A32 | `PROTO_COMMIT` | `0x604147E0` | A32 | `ENC_CLAIM` | `0x60414D50` |
| A32 | `ENC_COMMIT` | `0x60414E54` | A32 | `ENC_DRAIN_SEM` | `0x60415360` |
| A32 | `FUNC_CURSOR` | `0x6041086C` | A32 | `AUDIOCAP` | `0x60445170` |
| A32 | `DMA_TX_SOURCE` | `0x604452B4` | A32 | `DMA_TX_DONE` | `0x60463DBC` |
| A32 | `MAIN_STATUS` | `0x604C9D00` | A32 | `SCOPE_CAPTURE` | `0x6044500C` |
| A32 | `UART_RX_E9` | `0x604C98F4` | 复用 A32 | `PROTO_CLAIM` E9 TX | `0x604146B4` |
| A32 | `VFP_IRQ_SW` | `0x604BF700` | A32 | `VFP_SVC_SW` | `0x604BF880` |
| A32 | `VFP_EXT_SW` | `0x604BF9B4` | A32 | `FAT_REMOVE_DIR` | `0x6046BF0C` |
| Thumb | `LABEL_HOOK` | `0x6041F3A8` | Thumb | `THUMB_GATE` | `0x604C04D6` |
| Core interval | `TAIL` | `0x606C2FBC..0x606CDBC7` |  |  |  |

### ROM 签名检查与原厂入口

| 检查项 | 含义 | 证据 |
|---|---|---|
| `fsx_rom_sig_equal` | 对入口地址比较 12 字节签名 | `impl/fsx.c:466-474` |
| lean 所需 UI / VDC 签名 | 页面分发、重绘入口、页面刷新、刻度刷新、VDC 读指针切换、图层 enable / disable；缺任一签名则 lean 不启用 | `impl/fsx.c:3913-3923` |
| 签名登记 JSON | `fsx_v3_rom_signatures.json` 中登记 27 个地址项；含 NORTi、FAT、UART、scope 和计时函数入口 | `impl/fsx_v3_rom_signatures.json:2-31` |
| 主要原厂 UI / VDC 入口 | `UI_DISPATCH 0x60441FF8`、`REDRAW_ENTRY 0x6044374C`、`PAGE_REFRESH 0x604410D0`、`SCALE_REFRESH 0x60424914`、`VDC5_CHANGE_READ 0x60416C98`、`LAYER_ENABLE 0x60416CF8`、`LAYER_DISABLE 0x60416D3C` | `impl/fsx.c:94-101` |
| 原厂 FAT 入口 | `FOPEN 0x6046995C`、`FREAD 0x6046A8F8`、`FWRITE 0x6046B51C`、`FSEEK 0x6046B5F0`、`FTELL 0x6046B660`、`FFLUSH 0x6046CC1C`、`FCLOSE 0x60469E90`、目录操作见 `OPENDIR / READDIR / CLOSEDIR / MKDIR / REMOVE / RENAME / MOVE` 宏 | `impl/fsx_shell_abi.h:47-61` |
| Cache maintenance | `CACHE_CLEAN_DCACHE 0x60402FA8`、`CACHE_INV_DCACHE 0x60403000`、`CACHE_INV_ICACHE 0x60402EFC` | `impl/fsx_shell_abi.h:63-66` |
| NORTi / UART / scope 签名 | 任务、信号量、事件标志、UART 发送、scope callback 等入口另有签名记录 | `impl/fsx_v3_module.c:163-169,267-299`、`impl/fsx_tx.c:557-584,915-939` |

## MAIN / DISPLAY 版本变化时的复核清单

1. **确认输入版本及配对：** 核对 SFL 类型、固件版本、容器 CRC、SHA-256、区域和语言；MAIN / DISPLAY 配对关系发生变化时重建两端输入锁。
2. **重新核对 DISPLAY patch：** 对 23 个固定 patch site 比较原始字节，重新验证 `TAIL` 可用空间、ROM 函数入口、12 字节签名和受保护前缀。E9 TX 复用 `PROTO_CLAIM`，不新增 `0x60414694` 写入点。当前构建要求 DISPLAY 前 `0x2B40` 字节保持不变，见 `impl/build_r9.py:272,1040-1090`。
3. **重核显示映射：** 复查 5 个 FB 地址、VDC 图层、shadow pointer、GR1 / FB2 行带和 overlay opcode；用新版本 stock / v17 对照 DUMP 逐行统计。
4. **重核平台布局：** 检查 B0、B1、B2、AD、A 尾段、冷区、模块槽和栈边界；确认 SWAP 头、区域偏移、容量、旧格式兼容和 cache maintenance。
5. **重新构建与验证：** 重新生成中英包，复核 hash lock 与 SHA256SUMS，运行完整管线和每种显示页面的全层比较；D-cache clean 的硬件可见性仍要设备验证。
6. **MAIN 侧单独复核：** DISPLAY ROM 签名不能证明 MAIN 兼容。MAIN 版本变化时应依据公开 API 契约重新核对 CAT 查询 / 回读、状态与功率字段链路及输入配对；这是维护者兼容性审查建议（I），不是本轮 HIL 结果。

维护者本轮未测量音频采样率、DMA 丢样、scope 帧率或持续写卡能力；这些项目保持“待实测”（I）。
