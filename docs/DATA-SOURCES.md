# 数据源、字段格式与测量边界

本文描述 FSX v3.1.5 中第三方应用可读的数据路径，并区分源码契约、推算值与待实机测量值。`[A]` 为接口/实现静态证据，`[B]` 为离线仿真验证结果，`[I]` 为推算或尚待实测。设备硬件、MAIN 固件版本和使用状态均会影响运行数据；应用应结合 `get_live_state().valid_mask`、返回码与时间戳使用。[证据：`apps/fsx_v3_api.h:fsx_v31_radio_state_t`；`impl/TEST_TIERS.md`；A/B]

## 电台状态与 MAIN 链路

| 项目 | API / 原始来源 | 格式、单位、有效性 | 速率、延迟与带宽 |
|---|---|---|---|
| 主频、活动 VFO、TX 状态、模式、S 表 | `radio.snapshot()` / `radio.get_state_ex()` / `radio.get_live_state()`；DISPLAY 的 MAIN 状态缓存。缓存字段偏移：活动 VFO `0x01`、TX `0x7B`、主频 `0x0A–0x0D`、副频 `0xF4–0xF8`、主/副模式 `0xA3/0xEF`、主/副 S raw `0xCF/0x11B`、副 meter `0xD0`。[证据：`impl/fsx.c:api_get_radio_state`；A] | 主频为 4-byte big-endian Hz；副频为 5-byte packed BCD 解码为 Hz；模式按 `active_vfo` 映射为 `enum fsx_v3_radio_mode`；S 表同时提供 raw 与校准值。`get_live_state()` 返回 `valid_mask`（`enum fsx_v31_radio_valid`）与 `last_update_ms`。[证据：`impl/fsx.c:api_get_radio_state`；`impl/fsx_v3_module.c:api_radio_get_state_ex/api_radio_get_live_state`；A] | 源码不规定 MAIN 状态轮询周期、UART 物理波特率或端到端延迟：待实测。[证据：`impl/fsx_tx.h:enum fsx_tx_link_proto`；I] |
| 扩展电台字段与 PO 表 | `radio.get_state_ex()` / `radio.get_live_state()`；`0x60`/`0x62` 状态帧中的呼号、TX 频、PO 表，以及偏移 32/33 FXP telemetry。[证据：`impl/fsx_tx.c:fsx_on_uart_packet`；`impl/fsx_v3_module.c:api_radio_get_state_ex`；A] | `vfo_a_hz/vfo_b_hz/tx_vfo_hz` 为 Hz；`tx_power_deciwatts` 为 0.1 W；`swr_x100` 为 SWR×100（6 点校准曲线）；`po_meter_raw`（0..255）配合 `po_meter_valid` 反映实时发射功率（来自原厂发射表或 FXP telemetry `101..126` 映射）；`s_dbm` 由 `s_meter_raw` 换算。仅当 `valid_mask` 对应位有效时使用功率/SWR/ALC/VDD/WPM/呼号/TX 频。未知字段（`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_*`、`my_grid`）无可靠来源时保持 0 / 空串。[证据：`apps/fsx_v3_api.h:fsx_v3_radio_state_ex_t/enum fsx_v31_radio_valid`；`impl/fsx_v3_module.c:api_radio_get_state_ex`；A] | 刷新率与实读延迟：待实测。[证据：`impl/fsx.c:api_get_radio_state`；I] |
| 统一 ASCII CAT RPC | `radio.cat_rpc(cmd, resp, resp_cap, timeout_ms)`（需 `FSX_V3_CAP_CAT_RPC`）；经 `FSX_OP_CAT_REQ (0x0C)` 5 字节分块发往 MAIN C4 网关，经 35 字节 `0x43` 帧分块回传响应。[证据：`impl/fsx_tx.h:FSX_OP_CAT_REQ/FSX_CAT_RESP_CMD`；`impl/fsx_tx.c:cat_rpc`；A] | 请求最长 `FSX_CAT_MAX_REQ`（55 字节含 `;`），响应最长 `FSX_CAT_MAX_RESP`（60 字节）。透传原厂 CAT 解析（无平台级指令拦截，MAIN 侧仅拦截 `PB` 语音存储），可读取或修改电台设置与 EEPROM，后果由应用负责。[证据：`impl/fsx_tx.h`；`impl/fsx_v3_module.c:api_radio_cat_rpc`；A] | 响应超时由 `timeout_ms` 控制；实际物理串口往返耗时：待实测。[证据：`impl/fsx_tx.c:cat_rpc`；I] |
| MAIN 变化计数 | `sys.main_msg_count()` 读取 `main_msg_count`，对 `SNAPSHOT` 与 `RADIO_INIT_BUF` 计算签名，变化时加一。[证据：`impl/fsx.c:main_frame_sig`、`update_main_msg_count`、`api_main_msg_count`；A] | 为“缓存签名变化次数”，不是串口原始帧计数；相同内容的连续帧不递增。[证据：同上；A] | 用于统计状态变化频次，不能等价为 UART frame/s。[证据：同上；A] |
| MAIN↔DISPLAY 链路 | E8/F8 命令帧（9 字节）与 `0x20`/`0x60`/`0x62`/`0x43` 状态响应帧。[证据：`impl/fsx_tx.h:FSX_LINK_COMMAND/FSX_LINK_BYTES`；`impl/fsx_tx.c:fsx_on_uart_packet`；A] | FXP 状态/功率/模式标志位于状态帧偏移 9、32、33，回读挂钩在 `0x604C9D00` 消费后清零并恢复校验和。[证据：`impl/fsx_tx.h:FSX_LINK_STATUS_OFFSET/FSX_LINK_POWER_OFFSET/FSX_LINK_MODE_FLAGS_OFFSET`；A] | 物理波特率、线速利用率、丢帧率、往返延迟：待实测。[证据：`impl/fsx_tx.h:enum fsx_tx_link_proto`；I] |

## RF 频谱数据流（Scope）

| 项目 | 接口与来源 | 格式 / 范围 | 速率、容量与延迟 |
|---|---|---|---|
| RSPI2 频谱流 | `scope.rx_enable()`、`scope.rx_read()`、`scope.stream_info()`（需 `FSX_V3_CAP_SCOPE`）；挂钩 DISPLAY Plane 0 RSPI2 频谱采集点 `0x6044500C`。[证据：`impl/build_r9.py:SCOPE_CAPTURE_SITE`；`impl/fsx_tx.c:fsx_scope_capture`；A] | `fsx_v3_scope_frame_t`（828 B）：单调 `seq`、`capture_us`、16 B 原始 RSPI2 帧头 `hdr[16]` 与 800 个频谱 bin `bins[800]`（由原始帧 `+25` 起 `255 - raw` 反转幅值，中心约 bin 399/400）。[证据：`apps/fsx_v3_api.h:fsx_v3_scope_frame_t`；`impl/fsx_tx.c:fsx_scope_capture`；A] | AD 保留区内 `FSX_SCOPE_SLOTS = 4` 个槽位；满槽时递增 `dropped_frames`。物理 RSPI2 帧率与中心跨度解析：待实测。[证据：`impl/fsx_tx.h:FSX_SCOPE_SLOTS`；`impl/fsx_tx.c:fsx_scope_capture`；A/I] |

## RX 音频

| 项目 | 接口与来源 | 格式 / 范围 | 速率、容量与延迟 |
|---|---|---|---|
| 捕获 Tap | DISPLAY 音频 DMA/IRQ4 tap，地址 `0x60445170`；从帧头取得样本数并复制后续 PCM。[证据：`impl/hooks.S:fsx_audiocap_hook`；`impl/fsx_tx.c:fsx_rx_ring_tap`；A] | 16-bit signed mono PCM；底层 tap 为 16 kHz。每个 slot 记录首样本序号与 `capture_us`。[证据：`impl/fsx_api.h:audiocap_arm`；`impl/fsx_tx.c:fsx_rx_ring_tap`；A] | 物理 DMA 周期与端到端延迟：待实测。`stream_info()` 提供 `rx_total_samples`、`rx_dropped_samples`、`rx_ring_avail_slots`。[证据：`impl/fsx_v3_module.c:api_audio_stream_info`；A/I] |
| RX ring 读取 | `audio.rx_ring_enable(1)`、`audio.rx_read()`；支持 8,000 / 12,000 / 16,000 Hz。[证据：`impl/fsx_v3_module.c:api_audio_set_sample_rate/api_audio_rx_read`；A] | 输出 `int16_t` mono；16 kHz 原样复制，8 kHz 相邻点滤波降采样，12 kHz 线性插值。[证据：同上；A] | 8 个 slot，每 slot 最多 2,000 个样本（约 1 s @16 kHz 理论容量）。应用层字节率：16 / 24 / 32 kB/s。[证据：`impl/fsx_tx.h:FSX_RX_RING_SLOTS/FSX_RX_MAX_SAMPLES`；I] |

## TX 音频、CW 与 SWR

| 项目 | 接口与来源 | 格式 / 单位 | 速率 / 限制与边界 |
|---|---|---|---|
| 音频 TX | `tx.available/start/space/write/end/abort/state`；DMA 源挂钩 `0x604452B4` 与完成挂钩 `0x60463DBC`。[证据：`apps/fsx_v3_api.h:fsx_v3_tx_api_t`；`impl/fsx_tx.c:fsx_radio_dma_source/fsx_radio_dma_done`；A] | 16 kHz mono `int16_t` PCM（8/12 kHz 由 API 层重采样至 16 kHz）。[证据：`impl/fsx_v3_module.c:api_tx_write`；A] | 每 frame 最多 800 样本、8 个 slot（理论排队 400 ms @16 kHz）。单次租约在 API 层与 `fsx_tx` 强制上限 **30,000 ms**（0 默认 30 s）。[证据：`impl/fsx_tx.h:FSX_TX_SAMPLES/FSX_TX_RING_SLOTS`；`impl/fsx_v3_module.c:api_tx_start`；A] |
| CW / SWR scan | `tx.cw_key/cw_send_text/cw_abort` 与 `tx.swr_open/start/stop/close/poll`。[证据：`apps/fsx_v3_api.h:fsx_v3_tx_api_t`；A] | `cw_send_text` 接受 ASCII 与 WPM；SWR 跨度 50 kHz / 100 kHz / 500 kHz / 1 MHz，各 101 点 `vswr_x100`。[证据：`apps/fsx_v3_api.h:fsx_v3_swr_status_t`；A] | 实际键控时序、扫描耗时与 RF 测量精度：待实测。[证据：I] |

## 按键、编码器与触摸

| API | 原始表示 | 时序 / 测量边界 |
|---|---|---|
| `input.poll_touch` / `get_touch_diag` | 返回当前触摸坐标与校准/预处理/原始事件诊断。[证据：`impl/fsx.c:api_poll_touch/api_get_touch_diag`；A] | 无硬件事件时间戳；物理触摸延迟：待实测。[证据：I] |
| `input.poll_keys` / `pop_key_event` / `set_back_mode` / `set_key_passthrough` / `beep` | 按键码 `uint16_t`（release=0、press=1、long press=2）。`set_back_mode(1)` 将短按 `KEY_BACK`（`0x030A`）送入按键环；长按 BACK 与电源键（`0x031F`）始终由平台保留。[证据：`impl/fsx.c:fsx_key_event`；`impl/fsx_v3_module.c:api_input_set_back_mode/api_input_set_key_passthrough/api_input_beep`；A] | 事件环无硬件时间戳；`beep(1..3)` 需 MAIN 链路就绪。[证据：A/I] |
| 编码器 | ID 0–4；`poll_encoder(id)` 返回增量，`encoder_claim(mask)` 请求独占抑制原厂 E1。未占用时 `MAIN_DSP`（编码器 4）直通原厂音量控制。[证据：`impl/fsx.c:fsx_enc_hook`；`impl/fsx_v3_module.c:api_encoder_claim`；A] | 采样周期与物理旋转延迟：待实测。[证据：I] |

## RTC 与 UTC

| API / 来源 | 现有行为与格式 | 需要验证 |
|---|---|---|
| `time.rtc_bcd(out[7])` | `api_get_rtc_bcd` 当前不写输出并返回 0。[证据：`impl/fsx.c:api_get_rtc_bcd`；A] | 未开放实时 BCD 读取。[证据：A] |
| `time.timezone_index()` | 读取 `0x607C01C4`；0–52（24 对应 UTC+0，步进 30 分钟）。[证据：`impl/fsx.c:api_get_tz_index`；`impl/fsx_api.h:timezone_index`；A] | 与菜单设置及夏令时同步行为：待实测。[证据：I] |
| `utc.now_ms/now_us/get_utc_sync/adjust_utc_ms` | `sync_rtc_anchor()` 自动扣除原厂时区偏移（`0x607C01C4`）并将 I2C RTC 轮询节流至 ~1 Hz，保障 `get_utc_sync()` 无锁安全。[证据：`impl/fsx_tx.c:sync_rtc_anchor/utc_get_sync`；`impl/fsx_v3_module.c:api_utc_get_sync`；A] | 实机 RTC 漂移率、GPS 锁定源与调时误差：待实测。[证据：I] |

## 当前尚未提供实读来源的数据

- **DSP 直接操作接口**：`ctx->dsp` 表版本为 0，不能直接从 DSP 读取内部寄存器或 IQ 流。[证据：`apps/fsx_v3_api.h:fsx_v3_dsp_api_t`；A]
- **`get_state_ex()` 中未有可靠实读的字段**：`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_valid`、`gps_lat_e6`、`gps_lon_e6`、`my_grid` 当前在 `get_state_ex()` / `get_live_state()` 中保持 0 或空串；应用应使用 `valid_mask`（或按需经 `cat_rpc()` 查询具体 CAT 指令）。[证据：`impl/fsx_v3_module.c:api_radio_get_state_ex/api_radio_get_live_state`；A]

## RATEPROBE 60 秒指标说明

`apps/rateprobe/` 运行 6,000 tick（60 s）并记录 `get_state_ex()` 字段变化次数、`valid_mask`、`main_msg_count` 增量、RX ring 样本与丢样以及 poll 间隔。**这些统计仅反映应用轮询窗口内的观察值，不等同于 UART 波特率或物理输入延迟**；RATEPROBE 不调用 TX、CW、SWR 或 `cat_rpc`。[证据：`apps/rateprobe/rateprobe.c`；A/I]
