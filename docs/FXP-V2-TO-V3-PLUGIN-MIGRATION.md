# FXP v2 插件迁移到 FSX v3

> **供 BD8DIN（SernRounder）或其 agent 使用。FSX 维护方不修改 FXP 插件；迁移由插件作者自行完成。**

本文按上游 `src/fxp/plugins/` 和 `src/fxp/docs/FEATURES.md` 列出插件清单，并给出 FXP2 到 FXV3 的接口对应关系。当前 `v3.1.3`（ABI `0x0301`，兼容自 `v3.0.1` 起构建的包）已完成 **CW Skimmer**（`apps/cw_skimmer/`）与 **FT8 / FT4 / JS8**（`apps/ft8/`）迁移；FXP v2 的 `FXP2` 插件不会由 FSX v3 桌面加载。

## 插件清单

| 上游项目 | 文件 / 位置 | 功能 | 迁移重点 |
|---|---|---|---|
| CW Skimmer | `plugins/cw/`，`CW.FXP` | 多通道 CW 接收译码、瀑布图、文本记录、硬件 CW 与音频发射 | 接收音频与显示循环；`radio.cw_*` 迁至 `tx.cw_*`；音频发射迁至 v3 音频 TX 环和租约状态机；拆分长任务的退出清理。 |
| FT8 / FT4 / JS8 | `plugins/ft8/`，`FT8.FXP` | FT8、FT4、JS8 Normal 收发、时隙调度、瀑布图、预设和日志 | 单声道 RX 环、UTC 同步、时隙发射状态和停止路径；文件句柄配额；频率/模式设置与发射能力检测。 |
| SWR Scanner | `plugins/swr_scan/`，`SWR.FXP` | 101 点扫频、光标、最低点调谐、CSV 导出 | `tx.swr_*` 生命周期、radio 状态/调谐、输入旋钮 ID、文件 API 和返回时停止扫描。 |
| Spectrum Modem（参考示例，不是 `plugins/` 下的发布插件） | `examples/spectrum_modem/`，`SPECTRUM.FXP` | 线程、双缓冲、接收 DSP、文件与发射环的 API 示例 | 可作为逐组 API 移植样例；不是独立发布插件迁移的替代品。 |

以上清单按上游 `src/fxp/plugins/` 的三个目录及 `FEATURES.md` 的插件和示例章节整理。FT8 项目包括 FT8、FT4、JS8 Normal 三种模式，不需要按模式拆成三个包。

## v2 与 v3 接口对照

| 项目 / 操作组 | FXP v2 | FSX v3 | 迁移工作 |
|---|---|---|---|
| 包头 | `.FXP`，`FXP2`，format 3，ABI `0x0200`，512 B `fxp_manifest` | `.ftx1app`，`FXV3`，format 2，ABI `0x0301`，272 B `fsx_v3_app_header_t` | 提供中英文名称和摘要、`required_capabilities`、平台版本、可选 64×64 `ICO1` 图标；由 `sdk/tools/build_app.py` 打包。 |
| 入口与上下文 | `FXP_DECLARE_PLUGIN(main)`、`plugin_main(const struct fxp_v2_ctx *k)`；函数表由 `pump()` 驱动 | `app_main(const fsx_v3_ctx *k)`；各表带 `struct_size` 与 `version`，使用前检查 | 移除 v2 入口表和直接读写上下文的假设；循环中检查 `sys.exit_requested()`、`input.back_pending()`，并用 `time.delay_ticks()` 让出执行。 |
| `gfx` | `acquire_back`、`present`、`fxp_surface` 绘图、点阵文本及 NEON 辅助函数 | `canvas_acquire` / `backbuffer`、`present`、`fill_rect`、`blit_rect`、抗锯齿图元和分页字库文本 | 选择缓存画布或直写 backbuffer；把表面对象改为 framebuffer 地址；重写没有直接对应的滤镜、色彩转换和缩放操作。 |
| `fs` | 完整路径的 `fopen/fread/fwrite/fclose`、目录操作、remove/rename/mkdir/stat | 句柄式 `open/read/write/seek/close` 与目录 API | 迁移路径、错误码、长度返回值和目录缓冲区；一个 v3 应用同时最多打开一个文件，先关闭当前文件再打开下一个；v3 不提供 remove/rename/mkdir/stat。 |
| `input` | 合并事件 `poll()`、按键转发、旋钮透传切换、蜂鸣 | `poll_touch`、key event ring、`poll_encoder`、`encoder_claim`、`back_pending` | 分开处理触摸/按键/旋钮；按 v3 编码器 ID 重新映射；v3 不提供按键注入、按键透传和蜂鸣 API。 |
| `audio` | RX DMA 采样、8/12/16 kHz、v2 发射环 | `arm_rx/disarm_rx/rx_status` 与连续 RX 环；TX 由 `tx.start/space/write/end/abort` 提供 | 把采集写入应用拥有的合法缓冲；音频 TX 以 16 kHz PCM 写入受控环，并按实际接受样本数处理部分写入。 |
| `radio` | 状态快照、频率/模式/滤波器/功率/split、CW 操作与 SWR | `radio.snapshot/get_state_ex`、频率/模式/滤波器/功率/split 控制；CW、TX 音频和 SWR 在 `tx` 组 | 按能力位、表版本和函数指针调用；不得假定 MAIN 链路已就绪或硬编码状态字段。 |
| `tx` | `tx_available/start/renew/stop/state`、CW 键控/文本、SWR 操作混在 v2 API | `FSX_V3_CAP_TX`（bit 13）、`FSX_V3_TX_API_VERSION == 4`；音频 `start/space/write/end/abort/state/fault_reason/clear_fault`、`cw_*`、`swr_*` | 迁移使用下节顺序；E8/F8 链路未握手时能力位清除且表版本为 0。调用和租约行为见 [`TX-API.md`](TX-API.md)。 |
| `dsp` | v2 提供 FFT、FIR、NCO、Goertzel、向量和快速数学函数 | v3 `dsp` 表为保留版本 0，不提供这些操作 | 保留并审阅插件自有 DSP 实现，或在插件内新增经过验证的实现；不要依赖旧 v2 运行库符号。 |
| `mem` / `rtos` / `time` / `sys` | v2 `k->mem[]`、TLSF、事件组、信号量、`pump`、UTC 与时钟操作 | `mem.regions/pool_alloc/lease`；最多 4 个协作停止任务；`time`、`utc`、`sys` 分表 | 依据实际 region/权限租借内存；每个工作任务实现停止检查并在入口返回前 join；迁移 UTC 读取到 `utc.get_utc_sync`，退出请求转至 `sys`。 |

## CW 和数字模式发射迁移

CW Skimmer 的 `CW-U/CW-L` 文本键控对应 `tx.cw_send_text()`，手动键控对应 `tx.cw_key()`，取消操作对应 `tx.cw_abort()`。USB、LSB、DATA-U、DATA-L 等音频发射路径对应 `tx.start()`、`tx.space()`、`tx.write()`、`tx.end()` 与 `tx.abort()`。FT8/FT4/JS8 的时隙调度器继续由插件管理目标时刻和报文队列，平台调用负责发射许可、音频 PCM、租约、状态与故障查询。

发射调用前先检查 `FSX_V3_CAP_TX` 和 TX 表版本；若涉及 radio controls 或 CW，再检查相关能力位。应用应显示并核对当前频率、模式和功率；按应用交互完成确认后启动发射；定期查询状态、处理部分写入，并在取消、BACK 或退出时结束音频或中止当前 TX。平台自行发送 400 ms MAIN 心跳并自动续租。TXTEST 示例显示了双语状态页、1 W 功率请求、3 秒确认、16 kHz 单音、5 秒租约和停止流程。发射接口：实机链路尚待验证；需要发射功能的开发者请按 [`TX-API.md`](TX-API.md) 自行适配。

## 使用 SDK 构建

SDK 位于仓库根目录 `sdk/`。用 Clang/LLD 生成 ARMv7-A/Cortex-A9 应用，再由构建器链接 SDK 的 FXV3 格式定义并打包：

```sh
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py path/to/plugin_entry.c \
  --out out/PLUGIN.ftx1app \
  --name-zh "插件名称" --name-en "Plugin name" \
  --summary-zh "插件说明" --summary-en "Plugin summary" \
  --capabilities 0x0000
```

按插件实际需求设定能力位，不要直接沿用 v2 manifest 或默认能力掩码。工具编译时会使用 `sdk/include/fsx_v3_api.h`、`sdk/ld/app_v3.ld` 和 `sdk/tools/fsx_v3_pack.py`。示例与完整参数见 `sdk/README_zh.md`、`sdk/README_en.md`。

## 验收清单

**仿真 / 离线：**构建并检查 FXV3 包头、CRC、能力位和代码边界；在 FSX v3 平台仿真中从 SD 扫描、启动、运行各主要功能、软退出和 BACK 返回；验证任务退出、文件关闭、音频排空、故障显示/清除、SWR 停止和部分写入处理。数字模式需覆盖 FT8/FT4/JS8 时隙边界和取消。

**实机：**使用配套 MAIN/DISPLAY 组合检查 UI、触控/旋钮、音频采集、存储、频率/模式/功率控制；如适配发射，先确认 MAIN E8/F8 握手、功率设置、状态回读、停止/心跳故障行为，再按插件作者的射频测试流程验证 CW、音频 TX 与 SWR 功能。记录固件版本、插件包哈希、测试条件和结果。

## 接手 agent 的工作边界与入口

迁移由插件作者在 FXP 插件仓库完成；FSX 维护方只维护 v3 API、SDK 和平台。接手 agent 从仓库的 `src/fxp/docs/FEATURES.md`、`src/fxp/docs/DEVELOPMENT.md` 与对应插件 README 开始，随后阅读本仓库 `docs/API-V3.md`、`docs/TX-API.md`、`docs/MIGRATE-FXP-V2-TO-V3.md` 和 `sdk/README_en.md`。迁移提交应保留 v2 历史和原作者署名；如发现接口文档与实现不一致，先记录可复现情况并与 FSX 维护方协调，不在 FSX 发布树中替插件改代码。

---

## English

> **For BD8DIN (SernRounder) or his agent. FSX maintainers do not modify FXP plugins; the plugin author performs the migration.**

This checklist follows the upstream `src/fxp/plugins/` tree and `src/fxp/docs/FEATURES.md`. FSX v3.1.3 (ABI `0x0301`, compatible with packages targeting `v3.0.1`+) includes migrated source ports for **CW Skimmer** (`apps/cw_skimmer/`) and **FT8 / FT4 / JS8** (`apps/ft8/`). FSX v3 does not load legacy FXP2 containers.

### Plugin inventory

| Upstream project | File / location | Features | Migration focus |
|---|---|---|---|
| CW Skimmer | `plugins/cw/`, `CW.FXP` | Multi-channel CW decoding, waterfall, text log, hardware CW and audio transmit | RX audio and rendering loop; move `radio.cw_*` to `tx.cw_*`; move audio TX to the v3 audio ring and lease state machine; provide task shutdown. |
| FT8 / FT4 / JS8 | `plugins/ft8/`, `FT8.FXP` | FT8, FT4, JS8 Normal, slot scheduling, waterfall, presets and logs | RX ring, UTC sync, slot TX state and cancellation; file-handle quota; frequency/mode control and capability checks. |
| SWR Scanner | `plugins/swr_scan/`, `SWR.FXP` | 101-point sweep, cursor, tune-to-minimum, CSV export | `tx.swr_*` lifecycle, radio status/tuning, encoder IDs, file API and stop-on-return. |
| Spectrum Modem (reference example, not a release plugin under `plugins/`) | `examples/spectrum_modem/`, `SPECTRUM.FXP` | Reference for tasks, double buffering, RX DSP, file access and TX ring | Useful as an API porting example; it is not a substitute for migrating the released plugins. |

This inventory follows the three directories under upstream `src/fxp/plugins/` plus the plugin and example sections in `FEATURES.md`. FT8, FT4, and JS8 Normal are modes within one project, not three separate packages.

### v2 to v3 interface mapping

| Item / group | FXP v2 | FSX v3 | Migration work |
|---|---|---|---|
| Package header | `.FXP`, `FXP2`, format 3, ABI `0x0200`, 512-byte `fxp_manifest` | `.ftx1app`, `FXV3`, format 2, ABI `0x0301`, 272-byte `fsx_v3_app_header_t` | Add bilingual names/summaries, `required_capabilities`, platform version, and optional 64×64 `ICO1` icon; package with `sdk/tools/build_app.py`. |
| Entry and context | `FXP_DECLARE_PLUGIN(main)`, `plugin_main(const struct fxp_v2_ctx *k)`; `pump()` drives the function table | `app_main(const fsx_v3_ctx *k)`; versioned tables with `struct_size` and `version` | Remove v2 entry/context assumptions; check `sys.exit_requested()` and `input.back_pending()` and yield with `time.delay_ticks()`. |
| `gfx` | `acquire_back`, `present`, `fxp_surface` drawing, bitmap text, NEON helpers | `canvas_acquire` / `backbuffer`, `present`, `fill_rect`, `blit_rect`, antialiased primitives and paged-font text | Choose cached canvas or direct backbuffer; use framebuffer addresses instead of surface objects; replace operations without direct v3 equivalents. |
| `fs` | Full-path `fopen/fread/fwrite/fclose`, directory operations, remove/rename/mkdir/stat | Handle-based `open/read/write/seek/close` and directory API | Port paths, error codes, lengths and directory buffers. A v3 app may keep one file open at a time; close before opening another. v3 has no remove/rename/mkdir/stat. |
| `input` | Combined `poll()`, key forwarding, encoder passthrough, beep | `poll_touch`, key-event ring, `poll_encoder`, `encoder_claim`, `back_pending` | Handle touch/key/encoder separately; remap encoder IDs to v3 order. v3 has no key injection, key passthrough, or beep API. |
| `audio` | RX DMA capture, 8/12/16 kHz, v2 TX ring | `arm_rx/disarm_rx/rx_status` and continuous RX ring; TX through `tx.start/space/write/end/abort` | Capture into app-owned valid buffers; write 16 kHz PCM to the controlled ring and handle partial writes using the returned count. |
| `radio` | State snapshot, frequency/mode/filter/power/split, CW and SWR operations | `radio.snapshot/get_state_ex`, frequency/mode/filter/power/split controls; CW, audio TX and SWR are in `tx` | Check capability bits, table versions and function pointers; do not assume the MAIN link is ready or hard-code state fields. |
| `tx` | `tx_available/start/renew/stop/state`; CW and SWR mixed into the v2 API | `FSX_V3_CAP_TX` (bit 13), `FSX_V3_TX_API_VERSION == 4`; audio `start/space/write/end/abort/state/fault_reason/clear_fault`, `cw_*`, `swr_*` | Follow the sequence below. If E8/F8 has not completed its handshake, capability bits are clear and table version is 0. See [`TX-API_en.md`](TX-API_en.md) for calls and lease behavior. |
| `dsp` | FFT, FIR, NCO, Goertzel, vector, and fast math operations | v3 `dsp` is reserved at version 0; these operations are not provided | Retain and review plugin-owned DSP code or add a tested implementation in the plugin; do not rely on old v2 runtime symbols. |
| `mem` / `rtos` / `time` / `sys` | `k->mem[]`, TLSF, event groups, semaphores, `pump`, UTC and clock operations | `mem.regions/pool_alloc/lease`; up to four cooperative-stop tasks; separate `time`, `utc`, and `sys` tables | Lease memory based on region/permission data; each worker must check stop requests and join before return; use `utc.get_utc_sync` for UTC and `sys` for exit requests. |

### Migrating CW and digital-mode transmit

CW Skimmer's `CW-U/CW-L` text keying maps to `tx.cw_send_text()`, manual keying to `tx.cw_key()`, and cancellation to `tx.cw_abort()`. Its USB/LSB/DATA-U/DATA-L audio path maps to `tx.start()`, `tx.space()`, `tx.write()`, `tx.end()`, and `tx.abort()`. The FT8/FT4/JS8 slot scheduler remains in the plugin and manages target times and message queues; platform calls provide transmit permission, PCM audio, leases, state, and fault queries.

Before transmit, check `FSX_V3_CAP_TX` and the TX table version; also check related capability bits for radio controls or CW. The app should show and confirm the current frequency, mode, and power; complete its confirmation flow before starting; handle partial writes; and end or abort on cancellation, BACK, or exit. The platform sends the 400 ms MAIN heartbeat and renews automatically. TXTEST demonstrates a bilingual status screen, a 1 W power request, three-second confirmation, 16 kHz tone, five-second lease, and stop flow. Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using [`TX-API_en.md`](TX-API_en.md).

### Build with the SDK

The SDK is in the repository's top-level `sdk/` directory. Compile an ARMv7-A/Cortex-A9 app with Clang/LLD, then package it with the FXV3 definitions and packer:

```sh
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py path/to/plugin_entry.c \
  --out out/PLUGIN.ftx1app \
  --name-zh "插件名称" --name-en "Plugin name" \
  --summary-zh "插件说明" --summary-en "Plugin summary" \
  --capabilities 0x0000
```

Set capabilities to the features the plugin actually uses; do not reuse the v2 manifest or default capability mask. The build tool uses `sdk/include/fsx_v3_api.h`, `sdk/ld/app_v3.ld`, and `sdk/tools/fsx_v3_pack.py`. See `sdk/README_en.md` and `sdk/README_zh.md` for examples and full arguments.

### Acceptance checklist

**Simulation / offline:** Build and inspect the FXV3 header, CRC, capabilities, and code bounds. In FSX v3 simulation, scan and start from SD, exercise primary functions, return normally, and return with BACK. Check task shutdown, file closing, audio drain, fault display/clear, SWR stop, and partial-write handling. Cover FT8/FT4/JS8 slot boundaries and cancellation.

**On radio:** With a matching MAIN/DISPLAY pair, check the UI, touch/encoder input, audio capture, storage, and frequency/mode/power controls. For adapted transmit features, first check E8/F8 handshake, power setup, state readback, and stop/heartbeat-fault behavior, then follow the plugin author's RF test procedure for CW, audio TX, and SWR functions. Record firmware version, package hash, test conditions, and results.

### Handoff agent scope and entry points

The plugin author performs this migration in the FXP plugin repository; FSX maintainers maintain only the v3 API, SDK, and platform. Start with upstream `src/fxp/docs/FEATURES.md`, `src/fxp/docs/DEVELOPMENT.md`, and each plugin README, then read this repository's `docs/API-V3_en.md`, `docs/TX-API_en.md`, `docs/MIGRATE-FXP-V2-TO-V3_en.md`, and `sdk/README_en.md`. Preserve v2 history and author attribution. If documentation and implementation disagree, record a reproducible case and coordinate with FSX maintainers; do not modify plugin code in the FSX release tree.
