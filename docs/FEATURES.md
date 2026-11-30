# 功能列表（FXP v2.0）

本文列出 FXP v2.0 平台、SDK、容器格式、随附插件、参考示例和构建工具。每项都对应仓库里的实现，括号内是所在文件。

## 1. DISPLAY 固件（RZ/A1H，V01-10 基线）

`firmware/fxp_display.c` + `firmware/fxp_display_hooks.S`，以补丁形式并入原厂镜像（`.stage1` 8252/10970 B 放进 0xFF 空洞，`.payload` 24860/53312 B 追加在镜像尾部）。

### 1.1 模式切换与内存

| 功能 | 说明 |
|---|---|
| 无缝进入 / 退出 | 进入插件时改写 L1/L2 页表（3 × 1 KiB L2 页表 @ `0x607B8000`）并接管 L5 帧缓冲；退出时恢复原厂页表、显存布局与 UI，不重启 |
| 弹性代码槽 | 按 `code_size + bss_size` 以 4 KiB 粒度映射 `0x60100000` 处的可执行页，最小 64 KiB、最大 384 KiB |
| 空闲内存裸区移交 | `k->mem[]` 最多交出 3 块 Write-Back Cached 空闲内存：主 VRAM（代码槽之后到 `0x60217000`）、`0x600BC000–0x600FFFFF` 共 272 KiB、从原厂 `app_pool` 切出的 208 KiB 内部高速 SRAM |
| 内核堆保护 | 把 NORTi 内核堆上限钳制在 `0x607B8000` 以下，保留 32 KiB SRAM 给 FXP 状态区 |
| 启动器 | 扫描 `I:\FTX-1\PLUGINS\*.FXP`（最多 16 个），校验魔数、格式版本、ABI、头 CRC 与镜像大小后列出 |

### 1.2 显示

| 功能 | 说明 |
|---|---|
| L5 真双缓冲 | `gfx.acquire_back(&fb, wait_vsync)` 取得后台缓冲（`0x60000000` / `0x60232800`），`gfx.present()` 带 VSync 守卫与 `DSB` 切换，并关闭 L5 色键使纯黑可显示 |
| 绘图原语（NEON 加速） | `fill_rect`、`blend_rect`、`rect`、`round_card`、`pill`、`line`、`aa_line`、`aa_dot`、`text`（8×14 点阵字库，14 / 24 px）、`blit_rgb565`、`blit_indexed8`、`scale_bilinear_rgb565`、`blit_bilinear_rgb565`、`ycbcr_to_rgb565`、`rgb565_to_ycbcr`、`rgb565_to_bgr888`、`rgb888_to_rgb565` |
| 统一色板与几何 | `FXP_COL_*`（背景 / 面板 / 焦点 / 强调 / 发射红 等），TopBar 36 px、SoftBar 48 px（6 槽）、正文区 396 px |

### 1.3 DSP 原语（NEON）

`fft_r2c_init` / `fft_r2c_exec`、`vec_mul_f32`、`fir_f32`、`biquad_f32`、`nco_mix_f32`、`atan2_vec_f32`、`goertzel_bank_f32`、`cpx_mag2_db_u8`、`lut_blit_i8_to_565`、`fast_sinf` / `fast_cosf` / `fast_log10f` / `fast_atan2f`（`dsp/fxp_dsp.c`）。

### 1.4 RTOS 与时间

| 功能 | 说明 |
|---|---|
| 自建任务 | `rtos.task_create(entry, arg, stack, stack_bytes, prio, name)`：最多 4 个并发任务，栈由插件提供，任务入口 / 出口自动包裹 NEON 上下文（`fxp_vfp_call`）；失败返回 `-1` |
| 同步原语 | `task_join`、`delay_ms`、`yield`，事件标志（最多 8 组）与信号量 |
| 优先级模型 | 原厂 NORTi `TPRI_MAX = 8`。进入 FXP 时把原厂 `root`（UI）提到 6；约定音频 4、高优先级辅助 5、UI 6、I/O 7、后台计算 8 |
| 无锁 UTC 时间 | `pump()` 每 ≥ 50 ms 锚定 RTC，经 Seqlock 发布；`time.get_utc_sync()` 任意线程无锁可重入，另有 `now_ms` / `now_us` / `adjust_utc_ms` |

### 1.5 音频与发射

| 功能 | 说明 |
|---|---|
| 接收音频环 | Plane 0 DMA 捕获进 8 槽环形缓冲；`audio.rx_enable(1, flgid, bit)` 唤醒插件任务，`audio.rx_read()` 读取；`set_sample_rate` 支持 8 / 12 / 16 kHz |
| 发射音频环 | 8 槽 × 800 采样帧；`tx_available` → `tx_start(params, flgid, bit)` → 循环 `tx_space` / `tx_write` → `tx_end`，随时可 `tx_abort`；`tx_state` 与 `get_stream_info` 查询状态与统计 |
| 发射租约状态机 | `IDLE → ARMED → REQUESTING → KEYED → HANG → DRAINING → COOLDOWN`，异常进入 `FAULT`；租约 15–180 s，过半自动续租，`hang_ms` 为 PA 拖尾；160 ms 冷却后才能再次发射 |
| PA 保护 | `max_swr_x100` 驻波阈值（默认 3.00）自动停发；DMA 错误立即锁定 `FAULT` 并排入 `TX_STOP`；MAIN 心跳在发射态超限由 MAIN 侧保险丝停发 |
| 硬件 CW 通道 | `radio.cw_key(down, wpm)`、`radio.cw_send_text(text, wpm)`、`radio.cw_abort()` |

### 1.6 电台控制、存储与输入

| 功能 | 说明 |
|---|---|
| 电台状态 | `radio.get_state()`：VFO-A/B、发射 VFO、GPS 经纬度、滤波器带宽、CW 音调、功率、SWR、S 表、ALC、供电电压、本机呼号 / 网格、`tx_inhibited` 等 |
| 控制接口 | `set_freq_hz`、`set_mode`、`set_filter_hz`、`set_tx_power_dw`、`set_split_hz` |
| SWR 扫频 | `swr_open` / `swr_start` / `swr_stop` / `swr_close` / `swr_poll`（101 点，4 档跨度） |
| 文件系统 | 薄封装原厂 FatFs，单互斥锁保证线程安全：`fopen` / `fread` / `fwrite` / `fclose` / `remove` / `rename` / `mkdir` / `stat` / `opendir` / `readdir` / `closedir`，使用完整路径 `I:\FTX-1\...` |
| 输入 | `input.poll()` 取触摸 / 按键 / 旋钮事件（32 槽队列）；`set_key_passthrough`、`set_dial_passthrough` 决定转发给原厂还是截获；`forward_key` 主动注入按键；`beep`（点击 / 确认 / 错误） |
| MAIN 链路 | 3 个优先级共 32 槽的 UART 命令队列；每 400 ms 向 MAIN 发心跳 |

### 1.7 安全约束（构建期强制）

- Plane 0 / ISR 代码以纯软浮点编译，构建脚本反汇编对象文件，出现任何 VFP/NEON 指令即构建失败。
- 所有钩子在写入前校验补丁位置的原始字节。合并后的镜像重新解包并校验受保护区。
- 原厂 DISPLAY 镜像 SHA-256 固定，不匹配拒绝构建。

## 2. MAIN 固件（RX651，V01-13 基线）

`firmware/fxp_main.c` + `firmware/fxp_main_hooks.S`（MAIN flash 556/574 B + C2 死代码洞 1428/1477 B）。

| 功能 | 说明 |
|---|---|
| `PLUGINS` 入口 | 在 sq9pd 自定义按钮框架里增加按钮 `0xEE`（按钮表扩到 71 项），点击进入 / 退出 FXP 模式 |
| FXP 链路命令 | `0xE8` + 魔数 `0xF8`：`MODE_CTRL`（进入 / 退出 / 心跳）、`TX_START` / `TX_RENEW` / `TX_STOP`、`SET_FREQ`、`SWR_CTRL`、`BEEP`、`CW_CTRL`（文本分块 / 冲刷 / 中止） |
| 统一 CAT 设置 | 表驱动的 `SET_MODE` / `SET_FILTER` / `SET_TX_POWER` / `SET_SPLIT` / `CW_WPM` / `CW_KEY`（每组最多 6 个 ASCII 字符） |
| 发射保险丝 | 仅在 TX 或 CW 发射态监控 1.5 s 心跳超时；另有键控等待上限 280 ms、租约到期、发射频率 / 模式变化、语音 PTT 丢失、`stock_tx_allowed` 拒绝——任一触发即自动停发 |
| 状态回传 | 借用 `0x20` / `0x60` / `0x62` 状态帧的保留字节：偏移 9 状态、偏移 32 遥测（功率 / ALC / SWR / CW 键速 / 供电电压分时复用）、偏移 33 模式标志 |
| 退出清理 | 退出 FXP 模式时停止发射、停止硬件 CW、恢复 split 设置、关闭 SWR 扫频 |
| sq9pd 基础补丁 | 以 sq9pd 的 DISPLAY 47 处 + MAIN 322 处补丁为底座（自定义按钮框架、SWR 扫频），逐字节校验后叠加 FXP 钩子 |

## 3. 插件 SDK

| 组成 | 内容 |
|---|---|
| 入口与上下文 | `FXP_DECLARE_PLUGIN(main)` 生成 12 字节入口表；`struct fxp_v2_ctx` 暴露上文的全部 `gfx` / `dsp` / `rtos` / `time` / `input` / `audio` / `radio` / `fs` 函数表、`k->mem[]`、`pump()`、`exit_requested()` |
| 运行时库 `libfxp_sdk_rt.a` | `fxp_rt_mem*`、`fxp_rt_str*`、`fxp_rt_snprintf`、`fxp_rt_fabsf` / `sqrtf` / `floorf` / `ceilf` / `roundf` / `sinf` / `cosf` / `log10f` / `atan2f` |
| 分配器 `libfxp_tlsf.a` | TLSF 两级隔离适配：多内存区域（最多 4 块）、对齐分配、`realloc`、`mark` / `rewind`、用量与峰值统计 |
| libc 兼容层 | `compat_libc.h` 把 `memcpy` / `strlen` / `snprintf` / `sinf` 等宏映射到运行时；`libc_shim/` 提供 `string.h` / `stdlib.h` / `stdio.h` / `math.h` 垫片，便于移植依赖 libc 的解码器 |
| 链接脚本 | `ld/fxp_plugin.ld`：单个 PT_LOAD @ `0x60100000`，`.fxp_entry` 段置于镜像开头，镜像 + BSS 不得超过 384 KiB |
| 预编译 SDK | `release/sdk/` 含两个静态库、头文件和链接脚本，生成 `.FXP` 还需要 `tools/fxp_pack.py` |

## 4. `.FXP` 容器格式

`tools/fxp_pack.py`，`include/fxp_manifest.h`。

- 512 字节定长头：魔数 `FXP2`、格式版本 3、目标 ABI `0x0200`、`id` / `title` / `author` / `version` / `summary`、类别（modem / decoder / analyzer / logger / utility）、加载基址、代码偏移与大小、BSS 大小、24×24 4bpp 图标 + 16 色 RGB565 调色板、载荷 CRC32、头 CRC32。
- 其后紧跟从 ELF 提取的平面镜像；`pack` 从 ELF + `manifest.json` 生成，`inspect` 校验 CRC 并打印清单。
- 可选 PNG / BMP 图标，自动量化为 16 色。

## 5. CW 插件（`CW.FXP`，`plugins/cw/`）

### 5.1 接收

| 功能 | 说明 |
|---|---|
| 多通道解码引擎 | 16 kHz 实音频 → 12 kHz、1024 点实数 FFT，0–3 kHz 内最多 8 路并发译码，无堆、无 libm |
| 文本切分 | WFST（加权有限状态自动机）呼号 / 单词切分与先验表，支持无间隔发报 |
| 抗干扰 | 稳定载波（birdie）抑制、首选频率跟踪、不连续时重置 |
| 显示 | 左侧 0–3 kHz 瀑布图 + 实时频谱；右侧 4 张译码卡片（超宽自动换行、再超滚动） |
| 操作 | 点瀑布选台（90 Hz 内吸附到已有通道，否则设为首选频率）；点卡片选中通道；增益四档 `AUTO` / `+6dB` / `+12dB` / `−6dB`；`HOLD` 冻结 / `RESUME` 恢复；`CLEAR` 清空；`QSY` 把 VFO 移到选中通道 |
| 记录 | `SAVE TXT` 把各通道译码追加到 `FTX-1/PLUGINS/DATA/cwskim/cw_log.txt`（带电台时间与频率） |

### 5.2 发射

| 功能 | 说明 |
|---|---|
| 文本输入 | 底部弹出软键盘（数字行 + QWERTY，快捷词 `DE` / `TU` / `BK` / `AR`，退格 / 空格 / 取消 / 确定），最多 44 字符 |
| 宏与快捷 | `CQ`（`CQ CQ DE <本机呼号> K`）、`599`、`73`、`UR 599 599 BK`、`TNX 73 TU` |
| 参数 | 键速 12 / 15 / 18 / 20 / 24 / 28 WPM（默认 20）；音调 300–2700 Hz（默认 700），可跟随选中通道 |
| 硬件键控路径 | CW-U / CW-L 模式：`radio.cw_send_text()` 交 MAIN 原生键控。实机记录见 [CW 发报说明](../plugins/cw/README.md#发报) |
| 音频发报路径 | USB / LSB / DATA-U / DATA-L 模式：升余弦成形键控音频，经平台发射环输出（PTT 提前 30 ms、拖尾 250 ms、租约 60 s、SWR 阈值 3.00） |
| 控制 | `SEND` / `STOP TX`；发射中按 `BACK` 先中止发射；`tx_inhibited` 或其它模式给出提示 |
| 配置保存 | 参数写入 `FTX-1/PLUGINS/DATA/cwskim/config.bin`，附 CRC32。先尝试临时文件改名，失败后直接写配置文件 |

### 5.3 内部结构

| 文件 | 内容 |
|---|---|
| `cw_skimmer.c` / `.h` / `cw_skimmer_tables.h` | 解码引擎与自动生成的查找表 |
| `gen_cw_skimmer_tables.py` | 表生成器（WFST、先验、3:4 重采样器、余弦表） |
| `cw_skimmer_app.c` | 插件主体：内存池、配置、两个工作线程（音频 `cw-aud` 优先级 4 / 8 KiB 栈，译码 `cw-dec` 优先级 8 / 24 KiB 栈）、发射状态机、输入处理 |
| `cw_ui.c` | 绘制与触摸：顶栏、瀑布、卡片、发射卡、软键盘、Toast |
| `build.json` | 构建配方（引擎以 `-O2` 编译并关闭告警） |

## 6. 参考示例（`SPECTRUM.FXP`，`examples/spectrum_modem/`）

展示 v2.0 插件的全部基本用法：线性 `plugin_main` 主循环与干净退出、把 `k->mem[]` 交给 TLSF 并划出 16 KiB 自备栈、`FXP_PRIO_BG` 后台 DSP 任务、两个线程里调用 `get_utc_sync()`、L5 双缓冲直绘、Goertzel 频段能量瀑布、`rx_read` / `tx_write` 音频环、SD 写文件、按键转发与旋钮截获、2 秒单音发射测试。

## 7. FT8 / FT4 / JS8 Normal（`FT8.FXP`）

同一插件支持三种模式切换、接收译码、瀑布图、时隙发射、频率预设和通联日志。JS8 Normal 使用 15 秒时隙，支持手动文本收发与连续时隙发送多帧。压缩文本接收使用 SD 卡字典。 [数字模式插件](../plugins/ft8/README.md)

## 8. SWR 扫描（`SWR.FXP`）

支持四档跨度、101 个扫频点、触摸或旋钮移动游标、调到最低点和 CSV 导出。 [SWR 扫描插件](../plugins/swr_scan/README.md)

## 9. 构建与测试工具

| 工具 | 作用 |
|---|---|
| `build_fxp_display.py` | 交叉编译 DISPLAY 载荷、反汇编断言无 VFP、派生钩子、合并进原厂 SFL 并复验 |
| `build_fxp_main.py` | 用 GNU-RX 编译 MAIN 适配层、校验段边界与按钮表、重建 S-record 并加密回 SFL |
| `build_fxp_sdk.py` | 编译两个静态库，并把头文件与链接脚本整理到 `release/sdk/` |
| `build_fxp_plugin.py` | 通用插件构建：读取 `manifest.json` + 可选 `build.json`，编译、链接、打包、预算检查 |
| `build_fxp_release.py` | 一键生成 `release/`（固件 + 插件 + SDK + `SHA256SUMS.txt`） |
| `tools/fxp_pack.py` | `.FXP` 打包与检查 |
| `tools/decode_sfl.py` | Yaesu SFL 解包 / 重打包 / 往返校验（第三方，公共领域） |
| `tools/sfl_image.py` | SFL 容器层：DISPLAY 合并流程、MAIN S-record 重建、CRC 与往返保护 |
| `tools/sq9pd_apply.py` + `sq9pd_mod_data.json` | sq9pd 补丁数据的加载与逐字节校验应用 |
| `run_tests.py` | 离线测试入口 |
| `tests/test_fxp_platform.py` + `sim_harness.c` | 主机模拟器：真实 GFX / DSP / TLSF 代码编译成 DLL，跑完整 `plugin_main` 循环、后台任务、双缓冲交替、音频环、输入路由、SD 读写、干净退出 |
| `tests/test_fxp_tx.py` | Unicorn 下执行真实 DISPLAY ELF：CW 取消、DMA 错误停发与恢复、PCM 排空拖尾、长租约续租 |
| `tests/test_fxp_main.py` | MAIN 段边界、钩子数量、已发布 SFL 与原厂差异只落在预期区域、CLI 可复现 |
| `tests/test_cw_skimmer_host.py` | 解码引擎：数学函数精度、ENBW、干净 / 两段 / 超长文本、−9 dB 弱信号、衰落、500 Hz 窄带、多台 + birdie、10 路信号封顶 8 通道 |
