# Yaesu FTX-1 DISPLAY 第三方应用开发指南

## 目标与版本

本指南面向 FSX **v3.1.2**（`FSX_V3_PLATFORM_VERSION = 0x00030102`，应用 ABI `0x0301`）。v3.1.2 在原位修订的 `fsx_v3_ctx` 中直接提供文件系统扩展、按键透传与 `set_back_mode`、4 槽 RTOS 同步（信号量/事件标志）、VFPv3-D32/NEON 多任务切换、`radio.get_live_state` / `radio.cat_rpc` 以及 `scope` 频谱采集环。[证据：`apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_PLATFORM_VERSION/fsx_v3_ctx`；A]

---

## 工具与目录

开发与打包需要使用 `clang` + `ld.lld`（或 Zig `0.14.1`）、Python 3 与 `Pillow`（用于转换 64×64 PNG 图标）。SDK 位于仓库根目录 `sdk/`，内置应用与测试示例位于 `apps/`：

```text
sdk/
├── include/fsx_v3_api.h    # ABI 0x0301 应用公共头文件
├── impl/fsx_v3_format.h    # FXV3 容器、状态码与能力位定义
├── ld/app_v3.ld            # B0 0x607E8B40 固定加载链接脚本
├── tools/build_app.py      # 一键编译与打包脚本
├── tools/fsx_v3_pack.py    # FXV3 打包与校验工具
├── template/main.c         # 最小应用模板
├── examples/               # DEMO3.c、CUBE3D.c 示例
└── README_zh.md            # SDK 快速入门
```

如需从 `apps/fsx_v3_api.h` 重新生成中英文 API 参考文档：

```sh
python3 tools/gen_api_reference.py --lang zh
python3 tools/gen_api_reference.py --lang en
```

---

## 从空白应用开始

1. **包含头文件并校验版本**：在 `.c` 源码中包含 `"fsx_v3_api.h"`，实现 `int app_main(const fsx_v3_ctx *k)`。入口先检查 `k->abi_version == FSX_V3_ABI_VERSION`、`k->struct_size >= sizeof(*k)`、`k->platform_version` 以及所用子表的 `struct_size` 与 `version`。[证据：`apps/fsx_v3_api.h:fsx_v3_ctx`；A]
2. **只声明所需能力**：通过 `sdk/tools/build_app.py --capabilities ... --min-platform 0x00030102` 打包（若仅使用 v3.0.1 或 v3.0 基础能力也可指定 `0x00030001` 或 `0x00030000`）。需要读取 `tx`、`radio` 控制或 `cat_rpc` 等可选链路能力的接收类应用（如 CW/FT8），建议不在包头强制声明 `FSX_V3_CAPS_TX_GROUP`，而在运行时通过 `k->capabilities` 动态探测，以便在未连接配套 MAIN 固件时以纯接收模式启动。[证据：`apps/cw_skimmer/build_cw_v3.py`；`apps/ft8/build_ft8_v3.py`；A]
3. **画布与内存边界**：调用 `gfx.canvas_acquire()` 获取 `0x607ED340` 离屏画布，再用 `gfx.present(y, height)` 局部或整屏刷新。若需完整画布，应用代码+BSS 总长不能超过 18 KiB（否则 `canvas_acquire()` 返回 `NULL`，可改用 `gfx.backbuffer()` 或 `mem.lease()` 租借未激活帧缓冲）。[证据：`impl/fsx_api.h:FXA_OFFSCREEN_B0_ADDR/FXA_OFFSCREEN_B0_MAX`；`impl/fsx_v3_module.c:api_gfx_canvas`；A]
4. **文件与 2 句柄配额**：应用路径以 `I:\FTX-1\APP` 为基准；平台继续检查路径归一、盘符、根目录边界、格式和长度，但不拦截对系统路径的写入。应用必须自行保护 `UI/`、`SWAP.BIN`、`BUILD.ID`、`FSX.LOG`、`*.SFL` 等系统资源。v3.1.2（自 v3.0.1 起）支持同时打开 **2 个**文件（打开第 2 个时平台自动临时让出 `FONT.FXF` 句柄，退出时双重挂起并在回桌面时恢复）；`mkdir` 对已存在目录返回 `FSX_V3_OK`；`stat` 对打开中的文件直接读取 RAM 长度且不消耗文件句柄；`rename` 支持同目录和跨目录移动；`remove` 拒绝删除打开中文件并支持删除空目录。[证据：`impl/fsx_v3_module.c:api_fs_open/api_fs_stat/api_fs_remove/v3_normalize_path_pair`；`impl/fsx.c:api_sd_rename/api_sd_rmdir`；A]
5. **读取电台状态、频谱与音频**：
   - 使用 `radio.get_live_state(&live)` 并检查 `live.valid_mask`（见 `enum fsx_v31_radio_valid`）；不要把有效位为 0 或当前恒为 0 的字段（如 `filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_*`）当作实读值。
   - 若应用使用 `radio.cat_rpc()`，请注意平台直接转发 ASCII CAT 命令给 MAIN，不拦截修改菜单或 EEPROM 的命令，由应用自行保证操作安全性。
   - 使用 `scope.rx_enable(1)` / `scope.rx_read()` 获取 800-bin RSPI2 频谱帧，或使用 `audio.set_sample_rate()` + `audio.rx_ring_enable(1)` + `audio.rx_read()` 获取 8k/12k/16k 单声道 RX PCM。

---

## BACK 键、RTOS 任务与同步

- **短按 BACK 与退出**：默认模式（`FSX_V3_BACK_MODE_EXIT`）下短按 BACK 会触发平台 2.0 s（200 tick）退出宽限；若应用需要用短按 BACK 关闭弹窗或先停发再退出，可在运行期间调用 `k->input.set_back_mode(FSX_V3_BACK_MODE_KEY)`，随后在 `pop_key_event()` 中处理 `0x030A`（`FSX_V3_KEY_PRESS` / `FSX_V3_KEY_RELEASE`），并在准备好退出时调用 `k->sys.request_exit()`。长按 BACK 始终由平台保留（健康应用强制回到桌面，硬卡死重启），切勿依赖长按事件。[证据：`impl/fsx.c:fsx_key_event`；`impl/fsx_v3_module.c:api_input_set_back_mode`；A]
- **按键/编码器透传与蜂鸣器**：通过 `input.set_key_passthrough(mask)` 和 `input.encoder_claim(mask)` 控制是否拦截物理按键与旋钮（`KEY_POWER` 与长按 `KEY_BACK` 永远不可透传）；`input.beep(1..3)` 在 MAIN 链路就绪时播放提示音。[证据：`impl/fsx.c:fsx_key_event/fsx_enc_hook`；`impl/fsx_v3_module.c:api_input_beep`；A]
- **后台任务与同步原语**：调用方提供至少 2,048 B、8 字节对齐、任务退出前保持有效且互不重叠的可写工作栈；不要求经 `mem.lease()` 申请，允许使用 B0 静态栈。`rtos.task_create()` 支持最多 4 个任务、优先级 4–8；调用方负责提供可执行入口。平台支持 NORTi 三点 VFPv3-D32/NEON 上下文切换，另提供 4 槽信号量（`sem_*`）与 4 槽事件标志（`flg_*`，`FSX_V3_CAP_RTOS_SYNC`）。退出时应先请求工作任务停止（`task_request_stop` / 唤醒等待中的 sync 对象）再 `task_wait()` 回收；平台退出清理也会自动唤醒阻塞同步原语并销毁同步句柄。[证据：`impl/fsx_v3_module.c:api_task_create/release_all_sync_waiters/cleanup_all_sync_objects`；A]

---

## 调试、实机测试与性能建议

- **内置测试与诊断工具**：
  - `apps/v31test/`（`V31TEST.ftx1app`）：逐项验证文件 2 句柄、路径归一、按键透传/蜂鸣器、RTOS 阻塞退出不重启、BACK `KEY` 模式与 `get_live_state()`。
  - `apps/rateprobe/`（`RATEPROBE.ftx1app`）：60 秒采样 `get_state_ex()` 变化率、RX ring 与轮询间隔（含 `utc.now_us` 与 `PMCCNTR` 实时参考），将结果写入 `I:\FTX-1\APP\DATA\RATEPROBE\RATEPROBE.CSV` 与 `RATEPROBE.LOG` 并在写入失败时显式报错。
  - `apps/txtest/`（`TXTEST.ftx1app`）：最低功率 + 3 s 两步确认 + 5 s 租约受控发射测试。
  - 若需要构建 `apps/ft8/` 中的 JS8 词库（`DATA/js8/JSC/*.BIN`），详见 [`README.md`](../README.md) 或使用 `apps/ft8/build_js8_dictionary.py`。
- **调试与截图**：声明 `FSX_V3_CAP_SCREENSHOT` 后可调用 `gfx.screenshot_request()` 将当前画面保存为 SD 卡 BMP 文件（与文件 I/O 串行执行）；运行时错误与拒绝原因见 `I:\FTX-1\APP\FSX.LOG`。[证据：`impl/fsx_v3_module.c:api_gfx_screenshot`；`impl/fsx.c:append_fsx_log`；A]
- **性能建议**：优先使用局部 `gfx.present(y, height)` 减少帧搬运；大块静态或瀑布缓冲使用 `mem.lease()` 租借非活跃帧缓冲；避免在高频渲染循环中频繁打开/关闭文件（避免触发 `FONT.FXF` 频繁重开）。

更多细节见 [`docs/API-REFERENCE.md`](API-REFERENCE.md)、[`docs/DATA-SOURCES.md`](DATA-SOURCES.md)、[`docs/ARCHITECTURE.md`](ARCHITECTURE.md)、[`docs/TX-API.md`](TX-API.md) 与 [`docs/TESTING.md`](TESTING.md)。
