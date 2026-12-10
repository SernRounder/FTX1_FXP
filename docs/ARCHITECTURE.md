# FSX v3.1.5 架构说明

## 版本与证据级别

本文按 FSX v3.1.5（`FSX_V3_PLATFORM_VERSION = 0x00030105`）源码说明 DISPLAY 侧平台架构与第三方应用接口。应用 ABI 与模块 ABI 均为 `0x0301`，所有子表采用就地修订布局并在末尾预留 `reserved[]` 槽位（`offsetof(fsx_v3_ctx, sys) == 556`、`offsetof(fsx_v3_ctx, scope) == 784`）。[证据：`apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_API_VERSION/FSX_V3_PLATFORM_VERSION`、`fsx_v3_ctx`、静态 ABI 断言；A]

`[A]` 表示直接由源码、头文件或构建清单确认；`[B]` 表示离线仿真验证结果；`[I]` 表示按源码推算或仍需实机验证的解释。本文不把模拟结果当作实机测量。[证据：`impl/TEST_TIERS.md`；B]

## 固件组成与本文范围

MAIN 与 DISPLAY 的固件层组合、输入基线与发布步骤见 [`COMPOSITION.md`](../COMPOSITION.md)（英文版 [`COMPOSITION_en.md`](../COMPOSITION_en.md)）。MAIN（Renesas RX651）在 `0xFFF7C880..0xFFF7D4E4`（C4 区）集成统一 ASCII CAT RPC 网关，与迁址至 `0xFFF7C600..0xFFF7C869` 的手咪中文菜单严格不重叠；本文重点聚焦 DISPLAY（Renesas RZ/A1H，ARM Cortex-A9）侧 FSX 运行时与第三方应用接口。[证据：`COMPOSITION.md`；`release-inputs/vendor/fxp/build_fxp_main.py`；`impl/fsx_tx.h:enum fsx_tx_link_proto`；`apps/fsx_v3_api.h:fsx_v3_dsp_api_t`；A]

## 子系统与数据路径

```text
                         ┌─────────────────────────────────────────┐
 MAIN 电台控制器  ◄─────►│ DISPLAY 控制器 / 原厂 UI                │
  E8/F8 + 0x43 串行链路  │  UART、RSPI2 频谱、触摸、编码器、按键   │
                         └───────┬───────────────┬─────────────────┘
                                 │               │
                  FSX hooks/cache│               │显示缓冲区与输入事件
                                 ▼               ▼
                       ┌──────────────────────────────┐
                       │ FSX shell + FXV3 runtime mod │
                       │ 桌面(40项)、生命周期、能力表  │
                       └──────────────┬───────────────┘
                                      │ ctx API (ABI 0x0301)
                                      ▼
                       ┌──────────────────────────────┐
                       │ 第三方 app_main / RTOS tasks │
                       └──────────────────────────────┘

 MAIN / RX 音频数据 → DISPLAY 音频 DMA 缓冲区 → FSX RX ring → audio.rx_read()
 DISPLAY RSPI2 频谱 → 0x6044500C 挂钩 → AD 保留区 4 槽 800-bin 环 → scope.rx_read()
 第三方 PCM TX ring → FSX TX DMA 源选择 → DISPLAY DMA → E8/F8 / MAIN
 统一 CAT RPC → FSX_OP_CAT_REQ (0x0C) 分块 → MAIN C4 网关 → 0x43 响应帧 → radio.cat_rpc()
 DSP API 表：保留槽（version = 0），当前未实现直接 DSP 操作接口。
```

MAIN 与 DISPLAY 通过 9 字节 E8/F8 命令帧与 35 字节 `0x43` CAT 响应帧交互；FSX 维护 MAIN 状态缓存并提供 `radio` API（含 `get_live_state` 与 `cat_rpc`）。RX 音频和 RSPI2 频谱分别从 DISPLAY 音频 DMA 帧与频谱回调采样；TX PCM 在 DMA 回调满足全部安全条件时替换静音帧。DSP API 表版本为 0，不能通过该表直接调用 DSP。[证据：`impl/fsx_tx.h:enum fsx_tx_link_proto`；`impl/fsx_tx.c:fsx_on_uart_packet`、`fsx_rx_ring_tap`、`fsx_scope_capture`、`fsx_radio_dma_source`、`cat_rpc`；`apps/fsx_v3_api.h:fsx_v3_dsp_api_t`；A]

DISPLAY 构建清单登记 **23 处**写入/挂接位置，涵盖：
- FSX 入口、休眠返回、触摸门控、按键发送、FUNC 光标、标签与 APP 按钮门控；
- 串口发送/接收、协议与编码器 TX 抢占修复及排空信号量修复；
- 音频采集、TX DMA 源（`0x604452B4`）与完成（`0x60463DBC`）、UART 状态回读（`0x604C9D00`）、RSPI2 频谱采集（`0x6044500C`）；
- 空目录删除门控钩子（`0x6046BF0C`，仅在 `fsx_allow_rmdir != 0` 时放行空目录删除）；
- NORTi 三点 VFPv3-D32 / NEON 任务上下文切换挂钩（`0x604BF700`、`0x604BF880`、`0x604BF9B4`）。
前 `0x2B40` 字节及 6 个受保护引导/恢复区间保持字节不变；冷代码分为 `.second_payload` 与暂存至 A-tail 的 `.second_ext_payload`，从 `SWAP.BIN` 按 CRC 校验后加载，使 `.stub_payload` 常驻尾段保留 12 KiB 以上余量。[证据：`impl/build_r9.py`；`impl/contract_checks/b2a/verify_b2a.py`；A]

## 应用切换、缓存与资源恢复

1. DISPLAY 原厂根循环通过 FSX 入口挂接保存上下文并切换到 B1 栈；FSX 从 `SWAP.BIN` 校验并加载两段冷代码与 `UI/FSX.ftx1sys` 运行时模块，保护原厂 UI 运行区。冷代码元数据 v2 分别绑定两段大小和 CRC；A-tail 扩展只在 FSX 运行期暂存。[证据：`impl/hooks.S:fsx_save_ctx_and_enter`；`impl/fsx.c:load_cold_code`、`fsx_main`、`fsx_main_on_b1_stack`；A]
2. Shell 扫描 `I:\FTX-1\APP` 下的 `.ftx1app` 文件，按文件名不区分大小写排序并最多登记 40 个插件条目。当前页图标常驻 B1 10 格主缓存；桌面状态下借用空闲 FB1 作为二级图标缓存（最多 40 项），翻页一次仅 present 一帧完整画面，后台预读以每轮 512 B 分块填充并以单格局部刷新提交；无自带图标或图标读取失败的应用渲染确定的默认图标。[证据：`impl/fsx_shell.c:scan_sd_plugins`、`insert_sorted_plugin`、`render_launcher_app_icon`；`impl/fsx_shell_abi.h:MAX_PLUGINS`；A]
3. 启动应用前，运行时使 FB1 二级图标缓存全部失效，再校验容器/CRC、将代码复制到 B0、清零 BSS 并调用 `app_main()`。通过 `rtos.task_create()` 创建的 NORTi 子任务可安全使用完整 VFPv3-D32/NEON 上下文。[证据：`impl/fsx_shell.c:launch_v3_plugin_with_anim`、`icon_secondary_invalidate`；`impl/fsx_v3_task.S`；`impl/fsx_v3_module.c:fsx_v3_module_entry`；A]
4. 应用退出时，模块先主动置位唤醒所有等待信号量/事件标志的阻塞任务（`release_all_sync_waiters()`），再对未结束任务执行协同停止与最长 5 s join 屏障；随后清理同步对象、停止受控发射/频谱/CW/SWR、复位 `back_mode` 与 `key_passthrough`、双重挂起 `UI/FONT.FXF` 句柄（`fsx_v3_font_suspend_file_locked()` / `suspend_file()`）、关闭遗留文件/目录句柄、释放内存租约，并在回到桌面之前通过 `desktop_recover_resources()` 校验恢复系统字库与同步补齐当前页主缓存图标。[证据：`impl/fsx_v3_module.c:release_all_sync_waiters`、`cleanup_all_sync_objects`、`fsx_v3_module_entry`；`impl/fsx_shell.c:launch_v3_plugin_with_anim`、`finish_plugin_exit_prepare`、`desktop_recover_resources`；A]
5. BACK 处理：未切至 `FSX_V3_BACK_MODE_KEY` 时短按 BACK 触发 200 tick（2.0 s）退出宽限；`KEY` 模式下短按 `KEY_BACK` 投递给应用按键环；无论何种模式，长按 BACK 始终由平台保留，健康应用（心跳在走）经宽限强制回到桌面不重启，硬卡死（心跳停滞）经紧急停发后进入原厂重启兜底。收到 BACK 时仅停止受控 TX/CW/SWR，不关闭 RX 音频环。[证据：`impl/fsx.c:fsx_key_event`、`fsx_tx_stop_for_back`；A]
6. SWAP 文件大小、192 B 头、8 项区域表与所有文件偏移保持不变。`entry_id` 保留位记录模式和保存掩码：频谱/瀑布页使用 `lean+scope-band`（`0x303`，lean `0x03` + GR1 行带 `0x100` + FB2 网格带 `0x200`），在 B1、B0 外分别保存 GR1 与 FB2 的 y=215..420 共 206 行（每段 329,600 B）；GR1 行带使用 region 2 文件槽，FB2 静态网格行带使用 region 3 文件槽。历史 W11b `0x103` 头仍有效并只恢复 GR1 行带；普通页使用纯 lean（`0x03`），历史无标志头、签名不兼容和 full 模式仍保存全部区域。保存时按区域生成 CRC 并用 `crc32_combine` 合成总 CRC；恢复按区域校验，交还原厂前再校验 B0/B1。[证据：`impl/fsx.c:swap_setup_region_layout`、`swap_header_regions_crc`、`swap_read_region_range`、`swap_finish_restore_on_temp`；A]
7. lean 返回时先关 VDC 图层、清零五个帧缓冲并使原厂页面状态失效；原厂根循环完成首帧后，TID 64 休眠返回钩子恢复行带到两个 GR1 缓冲，再重新打开图层。GR1 前景不是 FB1/FB4、行带 seek/read 失败或 CRC 不符时，平台关闭并清零 SWAP 句柄、记录 `W_SWAP_BAND`，丢弃历史行带并继续恢复图层和退出清理，不重启电台；其他不可恢复的 SWAP 校验错误仍走原厂重启兜底。入口签名或屏幕状态不兼容时本次选 full；重绘超时也会重新开层并记录超时。进入和退出的结构化时序行都在 SWAP I/O 安全点写入 `FSX.LOG`。[证据：`impl/fsx.c:swap_lean_runtime_ok`、`swap_finish_restore_on_temp`、`swap_restore_scope_band_after_frame`、`fsx_root_redraw_progress`、`append_swap_timing`；A]

## 内存布局

以下是 v3.1.5 静态布局；实际可用空间会随图层和资源占用变化，应用应在运行时调用 `mem.regions()` / `mem.lease()` 查询。[证据：`impl/fsx.c:api_mem_regions`；`impl/fsx_v3_module.c:api_mem_lease`；A]

| 区域 | 地址 / 大小 | 用途与边界 |
|---|---|---|
| B0 应用区 | `0x607E8B40`，`0xC0000` B（768 KiB） | FXV3 装载空间；离屏画布从 `0x607ED340`（基址 + 18 KiB）开始。需要完整画布时，应用代码+BSS 须位于 `0x607ED340` 之前。[证据：`impl/fsx_api.h:FXA_LOAD_ADDR/FXA_MAX_SIZE/FXA_OFFSCREEN_B0_ADDR/FXA_OFFSCREEN_B0_MAX`；A] |
| B1 | `0x608C478C` 起，384 KiB | 含 10 格图标主缓存（120 KiB）、字体工作区（64 KiB：`0x608E278C–0x608F278C`）、B1 插件暂存池（`0x608F278C–0x60904780`，73,716 B）、96 KiB 常驻模块槽（`0x60904780–0x6091C780`）与 32 KiB FSX 主栈（`0x6091C780–0x60924780`）。[证据：`impl/fsx_shell_abi.h:B1_START/B1_POOL_START/FSX_STACK_BOTTOM/FSX_STACK_TOP`；`impl/fsx_v3_format.h:FSX_V3_MODULE_LOAD_ADDR/FSX_V3_MODULE_SLOT_BYTES`；A] |
| A tail | `0x609EBE30` 起，82,368 B 池 | full 模式在冷代码暂存期间先保存原内容并于退出动画后恢复；lean 模式不做 SWAP 保存，运行期前段临时承载冷代码扩展；`0x609FFFF0` 起保留 16 B 金丝雀。[证据：`impl/fsx.c:A_TAIL_START/A_TAIL_SIZE/A_TAIL_SWAP_SIZE`、`swap_presave_a_tail`；A] |
| FB0 | `0x60000000–0x600BB800` | 800×480 RGB565 帧缓冲，768,000 B。[证据：`impl/fsx_shell_abi.h:FB0_ADDR/FB_BYTES`；A] |
| FB1 | `0x600BB800–0x60177000` | 同尺寸显示缓冲；仅桌面期间借用作 40 槽二级图标缓存，应用启动前清零失效并作为 768,000 B 池区域交还应用。[证据：`impl/fsx_shell_abi.h:FB1_ADDR`；`impl/fsx_shell.c:icon_secondary_invalidate`；`impl/fsx.c:api_mem_regions`；A] |
| FB2 | `0x60177000–0x60232800` | 开头保留 28,800 B 截图 toast 保存区；其后可租赁池区 626,560 B；音频/频谱 DMA arena `AD` 占 `0x60217000–0x60232700`（112,384 B），末尾保留 256 B 间隔。[证据：`impl/fsx_shell_abi.h:FB2_ADDR/CAPTURE_TOAST_SAVE_BYTES`；`impl/fsx.c:api_mem_regions`；`impl/fsx_tx.h:FSX_AD_BASE/FSX_AD_END/FSX_AD_BYTES`；A] |
| FB3 | `0x60232800–0x602EE000` | 800×480 RGB565 帧缓冲，768,000 B。[证据：`impl/fsx_shell_abi.h:FB3_ADDR`；A] |
| FB4 | `0x602EE000–0x603AA800` | 同尺寸显示缓冲；满足图层条件时可提供约 768,000 B 池容量。[证据：`impl/fsx_shell_abi.h:FB4_ADDR`；`impl/fsx.c:api_mem_regions`；A] |

## 任务与时钟

`app_main()` 是同步前台入口；根任务使用 NORTi 优先级 6，API 创建的后台任务（最多 4 个槽位）使用优先级 4–8 且需提供租赁栈。FSX 系统 tick 为 100 Hz（10 ms/tick），不代表音频采样时钟或 UART 帧周期。[证据：`impl/fsx_v3_module.c:fsx_v3_module_entry`、`api_task_create`；`impl/fsx_shell_abi.h:PMCCNTR_TICK_HZ`；A]

同步原语：v3.1.5 提供 4 个信号量槽位（按需调用 `cre_sem`/`del_sem`）与 4 个事件标志槽位（懒创建跨重载复用 `kernel_flg_ids[4]`），仅在 8 个对应 ROM 服务序言校验通过后启用 `FSX_V3_CAP_RTOS_SYNC`。[证据：`impl/fsx_v3_module.c:V3_MAX_SEMS/V3_MAX_FLGS/check_sync_rom_signatures`；`impl/fsx_v3_rom_signatures.json`；A]

## SD 卡目录与 2 并发文件配额

用户应用位于 `I:\FTX-1\APP`，系统日志为 `I:\FTX-1\APP\FSX.LOG`（含容量轮转），UI 资源位于 `I:\FTX-1\APP\UI`（含 `FSX.ftx1sys`、`FONT.FXF`、`ENTER.ftx1on`、`EXIT.ftx1off`、`BUILD.ID`），交换文件为 `I:\FTX-1\APP\SWAP.BIN`。所有文件系统接口经 `v3_normalize_path_pair()` 统一规范化路径，拒绝路径越界、跨盘符、格式错误和超长路径；插件 API 不执行系统路径写保护，应用须自行保护系统资源。对已存在目录执行 `mkdir` 返回 `FSX_V3_OK`；`stat` 对打开中的文件直接读取 `FILE* + 0x2C` 长度；`rename` 同目录用 `FAT_RENAME`、跨目录用 `FAT_MOVE`（`0x60473914`）；`remove` 拒绝删除打开中文件并通过门控钩子 `0x6046BF0C` 支持删除空目录。[证据：`impl/fsx_shell.c:scan_sd_plugins`；`impl/fsx_v3_module.c:v3_normalize_path_pair/api_fs_stat/api_fs_remove`；`impl/fsx.c:api_sd_rename/api_sd_rmdir`；A]

原厂 MiSPO NORTi FAT 同时最多打开 2 个文件句柄。应用打开第 2 个并发文件时，运行时自动临时关闭 `UI/FONT.FXF`（保留 RAM 索引与字形 LRU 缓存），并发数降至 `< 2` 且发生字形缓存未命中时再按需重开；应用退出时双重挂起 `FONT.FXF` 避免关闭句柄后残留悬空槽位，并在回到桌面时通过 `recover_system()` 校验恢复。[证据：`impl/fsx_v3_module.c:api_fs_open`；`impl/fsx_v3_font.c:fsx_v3_font_suspend_file_locked/font_recover_system`；A]

## 硬件边界与未开放能力

- **DSP 直接操作接口**：`ctx->dsp` 表版本为 0，不提供直接调用 DSP 的公开 API。[证据：`apps/fsx_v3_api.h:fsx_v3_dsp_api_t`；A]
- **UART 物理波特率与实机延迟**：源码定义协议字节格式与队列容量，不规定物理线速与端到端延迟，需在实机测量。[证据：`impl/fsx_tx.h:enum fsx_tx_link_proto`；I]
