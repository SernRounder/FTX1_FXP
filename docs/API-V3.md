# FSX 插件 API v3

状态：v3 ABI 与装载器契约。接口是在 DISPLAY 进程中运行的受信任原生代码，不是沙箱。CRC 字段用于检测损坏并将一个模块构建绑定到一份 SFL，不用于验证发布者身份。[I]

## 入口与分派

v3 入口为 `int app_main(const fsx_v3_ctx *k)`。上下文包含 `gfx`、`fs`、`input`、`time`、`mem`、`rtos`、`dsp`、`audio`、`radio`、`sys`、`tx`、`utc` 和 `scope` 等带版本操作组。每组均以 `struct_size` 和 `version` 开始，并在末尾预留 `reserved[]` 槽位以便后续小版本扩展；插件使用可选操作前必须检查两者。FSX v3.1.0（ABI `0x0301`）采用原地修订布局，`offsetof(fsx_v3_ctx, sys) == 556`、`offsetof(fsx_v3_ctx, scope) == 784`；`tx` 表版本为 `FSX_V3_TX_API_VERSION == 4`。上下文自身还包含 `abi_version`、`struct_size`、能力位图、有效语言和平台版本（`0x00030100`）。[I]

应用仍使用 `.ftx1app` 扩展名。分派器先读取前四字节，再根据完整 magic 和 ABI 处理：

| Magic | 含义 | 处理方式 |
|---|---|---|
| `FXA1` | 已移除的 FSX v1 容器 | 显示本地化的不支持提示并拒绝 |
| `FXV3` | 本 v3 应用格式，ABI `0x0301` | 解析后交给从 SD 加载的 v3 运行时 |
| `FXP2` | 已停用的 BD8DIN FXP V2 容器 | 显示升级到 v3 的本地化提示并拒绝 |
| 其他 | 未知容器 | 执行前拒绝 |

同一时刻只运行一个应用。v3 路径复用现有 SWAP、单层显示、BACK 处理和返回电台流程。[A/I]

## 应用容器（`FXV3`，格式 2）

所有整数均为小端序，固定头部为 272 字节。CRC-32 使用 IEEE 算法（`zlib.crc32`）：计算 `header_crc32` 时将该字段清零后覆盖全部 272 字节；`payload_crc32` 只覆盖从 `code_offset` 开始、长度为 `code_size` 的代码数据。可选图标采用现有 `ICO1` 64×64 RGB565+A8 数据及其 CRC。代码与图标范围必须在 `file_size` 内、互不重叠，所有加法均检查溢出。[A]

| 偏移 | 类型 | 字段 | 第一阶段规则 |
|---:|---|---|---|
| 0 | 4 B | `magic` | ASCII `FXV3` |
| 4 | u16 | `format_version` | `2` |
| 6 | u16 | `header_size` | `272` |
| 8 | u32 | `abi_version` | `0x0301` |
| 12 | u32 | `flags` | bit 0 Thumb 入口、bit 1 固定加载、bit 2 受信任诊断；其他位拒绝 |
| 16 | u64 | `required_capabilities` | 必须是实际提供能力的子集 |
| 24 | u32 | `min_platform_version` | 必须 ≤ `0x00030100`（`0x00030001`/`0x00030000` 兼容） |
| 28 | u32 | `load_addr` | 固定为 B0 `0x607E8B40`；不支持重定位记录 |
| 32 | u32 | `entry_offset` | 必须指向代码映像内部 |
| 36 | u32 | `code_offset` | 不小于 272；指向平坦代码/数据映像 |
| 40 | u32 | `code_size` | 非零；读取前检查文件范围和 B0 槽位 |
| 44 | u32 | `bss_size` | 复制代码映像后清零 |
| 48 | u32 | `icon_offset` | 无图标时为零，否则指向 `ICO1` 区块 |
| 52 | u32 | `icon_size` | 零或 12,304 字节 |
| 56 | u32 | `file_size` | 必须等于 FAT 文件长度 |
| 60 | u32 | `payload_crc32` | 平坦代码/数据映像的 CRC-32 |
| 64 | u32 | `header_crc32` | 将本字段清零后的头部 CRC-32 |
| 68 | u32 | `language_bitmap` | bit 0 中文、bit 1 英文；第一阶段要求两位都置位 |
| 72 | 32 B | `name_zh` | NUL 结尾 UTF-8；第一阶段必需 |
| 104 | 32 B | `name_en` | NUL 结尾 UTF-8；必需 |
| 136 | 48 B | `summary_zh` | NUL 结尾 UTF-8；第一阶段必需 |
| 184 | 48 B | `summary_en` | NUL 结尾 UTF-8；必需 |
| 232 | 16 B | 可选字库描述符 | 缺省时偏移和长度均为零；补充字库（≤ 12,288 B）在启动时、关闭 `.ftx1app` 前载入模块 BSS |
| 248 | 24 B | `reserved` | 必须为零 |

复制前，冷启动阶段会检查文件、代码+BSS 区间和入口边界；复制后、进入与 SFL 绑定的模块前检查映像 payload CRC。若存在可选补充字库，装载器先验证其大小（≤ 12,288 B），读入模块内存并挂载，再于调用 `fsx_v3_module_entry` 前关闭 `.ftx1app`。过大或无效的补充字库会被拒绝并显示状态提示。模块随后再次验证完整应用头 CRC、ABI、代码与图标范围、能力、语言元数据、保留字节和入口地址，然后才调用 `app_main`；无效应用不会执行。[A]

应用装载于 `0x607E8B40`，最多使用至 `0x608A8B40` 的完整 768 KiB B0 区域。屏外画布为 `[0x607ED340, 0x608A8B40)`。只有代码+BSS 终点位于 `0x607ED340` 之前时，v3 应用才能取得该画布；否则 `gfx.canvas_acquire()` 返回空值，应用可改画到 FSX backbuffer。[A]

系统字库使用 B1 中 64 KiB 工作区 `[0x608E278C, 0x608F278C)`。运行时模块占用 B1 顶部 96 KiB 预留槽位 `[0x60904780, 0x6091C780)`（紧邻 FSX 32 KiB 主栈之下）。B1 插件池与 v3 `mem.regions()` 严格排除该模块槽，应用分配不会与模块重叠。模块位于 B0 与屏外画布之外。[A/B]

## 运行时模块（`FSX.ftx1sys`，格式 1）

`FTX-1/APP/UI/FSX.ftx1sys` 在入场动画结束后加载到预留的 B1 模块槽位。文件由 40 字节 `F3SY` 头部（模块 ABI `0x0301`）和平坦映像组成。头部包含格式、ABI、加载地址、入口偏移、映像大小、BSS 大小、映像 CRC 和头部 CRC。固件构建会将完整模块文件的 IEEE CRC-32 写入 SFL 代码。装载器在调用模块前拒绝错误模块、无效头部/CRC、超大映像、错误加载地址或无效入口；随后复制映像、清零 BSS、清理 D-cache、失效 I-cache，并在入口前执行 DSB/ISB。[A]

模块独立从 SD 卡加载，但其预期校验和绑定在固件映像中。它不放进 5 KiB 固件尾部或 10,970 字节冷代码加载窗口。构建报告列出模块文件/映像/BSS 实际大小及 96 KiB 预留槽位。[A]

## 操作组

| 操作组 | v3.1.0（ABI `0x0301`）契约 |
|---|---|
| `gfx` | 提供缓存画布获取/呈递、无缓存 backbuffer 地址、blit、填充/渐变/抗锯齿图元、文本和同步截图请求。应用取得画布后，`gfx.present()` 从 `0x607ED340`（`FXA_OFFSCREEN_B0_ADDR`）复制到 backbuffer 并翻页；若应用直接画到 `gfx.backbuffer()` 或先 blit 到该缓冲，则直接翻页，不从 B0 覆盖。截图在前台应用线程调用，与 v3 文件操作串行，并在回调返回前完成。 |
| `fs` | 文件使用 `fsx_v3_file_t`，支持 `open`/`read`/`write`/`seek`/`close`/`tell`；目录使用 `fsx_v3_dir_t`，支持 `opendir`/`readdir`/`closedir`；另提供 `mkdir`（已存在目录直接返回 `FSX_V3_OK` 且不写拒绝日志）、`remove`（拒绝删除打开中的文件并支持删除空目录，非空目录拒绝）、`rename`（支持同目录 `FAT_RENAME` 与跨目录 `FAT_MOVE`）和 `stat`（对打开中的文件读取 RAM `FILE* + 0x2C` 长度，其余经 `opendir`/`readdir` 读取且不消耗文件句柄）。所有路径统一规范化为 `I:\...` 且受受保护路径检查约束。**v3.1.0（含 v3.0.1 起）应用同时最多打开 2 个文件**：原厂 MiSPO NORTi FAT 最多同时打开 2 个句柄；当应用请求第 2 个并发文件句柄时，运行时自动临时让出 `UI/FONT.FXF` 句柄（保留 RAM 索引与字形 LRU 缓存），并发数回落至 `< 2` 且发生字形缓存未命中时再按需重开（2 个文件均打开期间按 F2 优雅降级返回 `FTX_GLYPH_UNAVAILABLE`）；退出应用时平台双重挂起 `FONT.FXF` 并在回桌面时校验恢复。并发超过 2 个文件时 `fs.open()` 返回 `0`，`sys.fs_last_error()` 为 `FSX_V3_E_TOO_MANY_OPEN`（`-9`）。运行时跟踪所有文件与目录句柄，并在应用返回时关闭。 |
| `input` | 触摸、按键状态/事件、触摸校准诊断、旋钮增量、旋钮独占申请、平台 BACK 待处理状态，以及 V3.0.1 新增的 `set_back_mode(mode)`（`0`=短按 BACK 请求退出、`1`=短按 `KEY_BACK` 送入按键环，长按 BACK 始终保留为平台强退）、`set_key_passthrough(mask)`（透传指定按键给原厂；`KEY_POWER`、长按 `KEY_BACK`、长按 `KEY_SDX` 始终由平台保留）与 `beep(type)`（`1`=按键音、`2`=确认音、`3`=错误音）。应用进出时自动复位 `back_mode = 0` 和 `key_passthrough = 0`。 |
| `time` | PMCCNTR、FSX 运行时钟节拍（10 ms）、延时、RTC BCD 和时区索引。不会推断或伪造 GPS 锁定质量。 |
| `mem` | 列出带权限与缓存属性标志的 FSX 内存区域，支持池分配，并可租借可读/可写非代码内存。可租借未激活帧缓冲作临时静态画布；当前 GR2 backbuffer 会被拒绝。仍供任务栈使用的租约，在任务 join 或结束前不得释放或重叠。应用退出时令租约 token 失效。 |
| `rtos` | 最多登记 4 个任务（使用租赁栈，优先级 4–8，支持协作停止和定时等待），并通过 NORTi 三点上下文切换挂钩保存/恢复完整 32 寄存器 VFPv3-D32/NEON（`d0-d31` + `fpscr`）上下文。V3.0.1 新增 4 槽代数句柄信号量（`sem_create`/`delete`/`wait`/`signal`）和 4 槽事件标志（`flg_create`/`delete`/`set`/`clear`/`wait`，`FSX_V3_TWF_ANDW=0`、`FSX_V3_TWF_ORW=2`），需 `FSX_V3_CAP_RTOS_SYNC`（bit 19）并校验全部 4 个 `*_flg` 及 4 个 `*_sem` ROM 序言；事件标志惰性创建并跨重载复用（原厂 ROM 无 `del_flg`）。所有应用持有的同步对象在后台任务 join 屏障完成后统一清理。 |
| `dsp` | 版本 0 的保留表；未实现 DSP 操作。 |
| `audio` | 只读接收音频采集（`arm_rx`/`disarm_rx`/`rx_status`），以及连续 DMA 环形流（`set_sample_rate(8000/12000/16000)`、`rx_ring_enable`、`rx_read`、`stream_info`）；内部使用 16 kHz 环形区和降采样。[A] |
| `radio` | 只读快照（`snapshot`）、扩展状态（`get_state_ex`，按 `active_vfo` 正确选择 VFO-A/B 模式，无 GPS 时 `my_grid` 置空，并包含实时发射功率表 `po_meter_raw`/`po_meter_valid`）、电台控制（`set_freq_hz`/`set_mode`/`set_filter_hz`/`set_tx_power_dw`/`set_split_hz`，需 `FSX_V3_CAP_RADIO_CONTROL`）以及 V3.0.1 新增的统一 ASCII CAT RPC `cat_rpc(cmd, resp, resp_cap, timeout_ms)`（需 `FSX_V3_CAP_CAT_RPC`，bit 18）。[A] |
| `sys` | 语言/平台信息、退出请求与重启、VFP/FPSID、MAIN 消息计数、内存诊断、canary 状态、能力位、双语元数据，以及 `fs_last_error()`/`fs_error_string()`。`trusted_diagnostic` 报告容器中的显式标志。 |
| `tx` | 受控发射核心（需对应能力位 bit 13–15 且 MAIN E8/F8 链路激活）：8 状态机租约式音频发射（`start`/`space`/`write`/`end`/`abort`/`state`/`fault_reason`/`clear_fault`）、硬件 CW 键控/发报（`cw_key`/`cw_send_text`/`cw_abort`）与 SWR 扫描（`swr_open`/`swr_start`/`swr_stop`/`swr_close`/`swr_poll`）。[A] |
| `utc` | 微秒/毫秒单调时钟及 Seqlock UTC 时间同步（`now_ms`/`now_us`/`get_utc_sync`/`adjust_utc_ms`）；V3.0.1 自动扣除原厂时区偏移（`0x607C01C4`）并将 I2C RTC 轮询节流至 ~1 Hz，确保 `get_utc_sync()` 无锁安全。[A] |
| `scope` | V3.0.1 新增 RSPI2 800-bin 频谱采集环（`rx_enable`/`rx_read`/`stream_info`，需 `FSX_V3_CAP_SCOPE`，bit 17）；4 槽环形缓冲位于 `AD` 保留区，应用退出或急停时自动关闭。[A] |

### v3.1.0 能力位与发射安全契约

1. **能力位定义**：
   - `bit 12`（`FSX_V3_CAP_RADIO_CONTROL`）：电台频率/模式/滤波器/功率/异频控制。
   - `bit 13`（`FSX_V3_CAP_TX`）：音频发射与 TX 租约状态机。
   - `bit 14`（`FSX_V3_CAP_CW`）：硬件 CW 键控与自动发报。
   - `bit 15`（`FSX_V3_CAP_SWR_SCAN`）：天馈 SWR 扫描控制。
   - `bit 16`（`FSX_V3_CAP_AUDIO_RING`）：8k/12k/16k 连续 RX 环形音频流。
   - `bit 17`（`FSX_V3_CAP_SCOPE`）：RSPI2 800-bin RF 频谱流采集。
   - `bit 18`（`FSX_V3_CAP_CAT_RPC`）：统一 DISPLAY↔MAIN ASCII CAT RPC 通道（属于 `FSX_V3_CAPS_TX_GROUP`）。
   - `bit 19`（`FSX_V3_CAP_RTOS_SYNC`）：受管 NORTi 信号量与事件标志（需通过全部 `*_sem`/`*_flg` ROM 序言校验）。
   - 只有 MAIN `E8/F8` 链路探测为活动（`tx_ops->link_ready() != 0`）时才向应用提供 `FSX_V3_CAPS_TX_GROUP`（bit 12–15 及 bit 18）并设置 `tx.version = 4`；链路未就绪时清除这些位并设 `tx.version = 0`，即单端兼容降级，不影响本地音频环（bit 16）或频谱环（bit 17）。
2. **E8/F8 UART 协议与主动握手**：
   - DISPLAY→MAIN 命令帧固定 9 字节（`[0]=0xE8, [1]=len, [2]=0xF8, [3]=op, [4..8]=payload`），按 P0（紧急停发/PTT OFF/MODE_CTRL/CW abort）、P1（普通控制）、P2（心跳）三级队列发送。状态帧通过 `0x604C9D00` 挂钩读取偏移 9/32/33 并恢复校验字节。
   - FSX 主界面进入且启动画面结束（`swap_ctx.anim_io_mode == 0`）后主动发送 `MODE_CTRL(1)`；运行期间每 400 ms 发送 `MODE_CTRL(2)` 心跳；退出 FSX、关机、重启或挂起强制重启时发送 `MODE_CTRL(0)`。MAIN 状态帧不再直接触发进入/退出 FSX。
3. **8 状态发射租约与故障锁存**：
   - 音频环内存 `AD` 固定在 FB2 保留区 `[0x60217000, 0x60232700)`。常驻内核仅在启动画面结束、SWP 完成 FB2 备份且处于 FSX 模式时写入 `AD`。
   - DMA 源挂钩 `0x604452B4` 只有在同时满足“处于 FSX 模式、链路就绪、主机租约有效（`REQUESTING`/`KEYED`/`HANG`）、原厂 DMA 帧为静音缓冲”时才注入 TX PCM。完成中断挂钩 `0x60463DBC` 推进环消耗计数；无采样可发且超过 hang/超时条件时驱动收尾。
   - 状态流转为 `IDLE(0) -> ARMED(1) -> REQUESTING(2) -> KEYED(3) -> HANG(4) -> DRAINING(5) -> COOLDOWN(6) -> IDLE(0)`。超时、MAIN 失锁、高 SWR（连续 `> max_swr_x100` 达 300 ms）或 TX 期间心跳丢失（`>= 1,500 ms`）会触发急停收尾，并锁存 `fault_reason`，令 `tx.state()` 保持返回 `FSX_V3_TX_FAULT (7)`；应用在 IDLE 后显式调用 `tx.clear_fault()` 或重新 `tx.start()` 才能清除。
   - 应用正常退出、软/硬 BACK、任务超时强制重启、拔出 SD 卡、关机或系统重启时，内核立即停止 TX/CW/SWR 并发出紧急停发命令。
4. **指针与越界保护**：所有指向调用方缓冲或结构体的指针均须通过 `v3_ptr_valid()` 检查；拒绝 `NULL`、MMIO（`>= 0x68000000`）、ROM、内核区、`AD` 环形区 `[0x60217000, 0x60232800)`、运行模块槽和栈金丝雀区。

v3 上下文不公开 ROM 原始入口。原厂 NORTi 地址留在运行时适配器中，按只读签名检查；检查不通过时不会调用。经核对的服务覆盖全部 13 个任务、信号量与事件标志入口（`cre_tsk`/`sta_tsk`/`dly_tsk`/`chg_pri`/`ext_tsk`、`cre_sem`/`del_sem`/`twai_sem`/`sig_sem`、`cre_flg`/`clr_flg`/`set_flg`/`twai_flg`）。[A/B]

## 任务和资源返回屏障

`app_main` 返回时，运行时会向每个登记任务请求协作停止，并为每个任务最多等待 5 秒；等待任务全部退出后，依次清理所有应用持有的信号量（`del_sem`）与事件标志（`clr_flg(id, 0)`）、停止受控发射/频谱/CW/SWR、复位 `back_mode` 与 `key_passthrough`、卸载补充字库、关闭全部 v3 文件与目录句柄、释放内存租约 token 并归还旋钮独占权。本阶段没有经验证的 NORTi 强制杀任务操作。若任务仍活动或文件无法安全关闭，运行时调用现有原厂 shutdown 路径；只要任务仍可能引用代码、栈或租赁内存，就不会复用这些资源。4 个休眠内核 TCB 及 4 个事件标志对象由平台持有，并可供后续应用复用。若 v3 代码占有前台时平台强制 BACK 宽限期（200 tick / 2.0 s）耗尽，FSX 会重启，而不会绕过任务 join 屏障。[A/I]

## 应用本地迁移桥

迁移后的 FREQHUD、SYSINFO、AUDIOCAP、DMRDIAG 和 PROBE 包使用应用本地适配器保留既有接口与画面逻辑。适配器只从 v3 上下文构造兼容视图，不读取平台 v1 API 表，也不调用 FXA1 装载器。需要完整 800×480 绘制面的静态画面会租借未激活帧缓冲，在其中绘制后再 blit 到 v3 backbuffer。无法放入可缓存 B1 池的大型音频采集缓冲也租借未激活帧缓冲；不会把活动 backbuffer 当作采集暂存区。PROBE CSV 暂存区由 v3 B1 池分配，不计入其 B0 映像。[A]

## 已停用的 v1 与 v2 容器

扫描器依据 magic 分派，不会只看数字格式/版本字段：FXV3 使用 `FXV3`、格式 2、ABI `0x0301`。FSX v1（`FXA1`）和 BD8DIN FXP V2（`FXP2`、格式 3、ABI `0x0200`）均已停用，不会执行。SD 卡上遇到 `FXP2` 文件时，桌面安全跳过并显示“FXP V2 应用已不支持，请升级到 v3”/“FXP V2 is no longer supported; upgrade to v3”。FXP V2 插件迁移到 FXV3 的说明见 [`docs/MIGRATE-FXP-V2-TO-V3.md`](MIGRATE-FXP-V2-TO-V3.md)。[A]

## 证据与限制

- [A] 格式大小、CRC 检查、地址范围、BSS 清零和运行时分派由代码和离线测试直接强制执行。
- [B] 运行时位置由已检查的 B0/SWAP 布局及 FSX B1 池/字库/栈定义支持；16 KiB 模块预留仍由 SWAP 管理。
- [I] 原生代码与平台处于同一地址空间，属于受信任输入。显示时序、触摸/按键、任务调度、VFP 任务切换、任务退出和整机重启兜底仍需 HIL 实测。

本阶段未改 DISPLAY 受保护映像区、首个 `0x2B40` 字节、复位向量、更新接收器、OTP/debug-lock 数据或 MAIN/DSP 映像。常规构建仍会验证现有 hook 字节和 SFL 往返 CRC。
