**简体中文** | [English](AGENT-APP-GUIDE_en.md)

# FTX-1 App 开发指南（供 AI agent 与开发者）

读完本文即可从零写出、构建并提交一个 FSX App。内容依据 FSX v3.1.10a 源码（平台版本 `0x0003010A`，ABI `0x0301`）。正本在 [FTX1_FXP](https://github.com/SernRounder/FTX1_FXP/blob/main/AGENT-APP-GUIDE.md)，App 市场仓库里是副本。

标记：**【源码】** 已从源码确认；**【仿真】** 已在仿真器运行确认；**【未实测】** 没有实机数据，不要当成事实写进代码或文档。

## 1. 先看这些硬规则

1. **不要默认发射。** 发射必须由用户在 App 里明确确认，屏幕上要显示频率、模式和功率。发射链路尚未实机验证。
2. **不要直接读写硬件寄存器或本文没有列出的内存地址。** 只用 `ctx` 里的接口。
3. **主循环每轮都要做两件事**：检查 `sys.exit_requested()`，调用 `time.delay_ticks()` 让出 CPU。
4. **用户按 BACK 后要在 2 秒内返回。** 超时平台会强制结束，电台随之关机或重启。
5. **能力位只声明必需的。** 声明了当前给不出的能力，App 会直接被拒绝启动。可选功能在运行时检查 `ctx->capabilities`，不需要声明。
6. **没有 C 标准库。** 没有 `printf`、`malloc`、`memcpy`。变量做除数、结构体清零或赋值会链接失败，解决办法见第 3 节。
7. **最多同时打开 2 个文件。**
8. **不要提交呼号、DMR ID、录音或设备日志。**
9. **没有实机测试过，就写明没有测试过。**

## 2. 五分钟上手

需要 Python 3、Clang 和 LLD。

```sh
git clone https://github.com/SernRounder/FTX1_FXP.git && cd FTX1_FXP
mkdir -p out tmp
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/examples/RADIOPAD.c \
  --out out/RADIOPAD.ftx1app \
  --name-zh "电台控制示例" --name-en "RadioPad" \
  --summary-zh "按键旋钮调频示例" --summary-en "Keys, dials and tuning" \
  --capabilities 0x85F --min-platform 0x00030106
```

把 `.ftx1app` 放进 SD 卡的 `FTX-1/APP/`，或用[网页平台](https://s.dunklive.cn/)安装，然后在电台上点图标运行。

| 参考 | 用途 |
|---|---|
| [`sdk/template/main.c`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/template/main.c) | 最小 App |
| [`sdk/examples/RADIOPAD.c`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/examples/RADIOPAD.c) | **按键、旋钮、调频、接收音频、安全退出的完整示例，建议从这里改** |
| [`sdk/include/fsx_v3_api.h`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/include/fsx_v3_api.h) | 全部接口定义，以它为准 |
| [`apps/cw_skimmer/`](https://github.com/SernRounder/FTX1_FXP/tree/main/apps/cw_skimmer) | 大型 App 实例 |

构建参数：

- 名称最多 31 字节，简介最多 47 字节（UTF-8，1 个汉字占 3 字节）。中英文都必填。
- `--icon icon.png` 可选，会转换为 64×64。没有图标时显示名称首字。
- `--min-platform` 写实际需要的最低版本，没有特殊需要用 `0x00030106`。
- 输出文件已存在时会拒绝覆盖，先删除旧文件。

## 3. 编译环境

目标是 Cortex-A9 单核，Thumb 指令，有硬件浮点（`float` 可以直接用）。编译带 `-Wall -Wextra -Werror`，警告即错误。

以下写法在没有运行库时会链接失败【源码】：

| 写法 | 缺少的符号 |
|---|---|
| `a / b`、`a % b`，`b` 是变量 | `__aeabi_uidiv` 等 |
| 64 位除法 | `__aeabi_uldivmod` |
| `struct x s = {0};` | `__aeabi_memclr8` |
| `s1 = s2;`（较大的结构体） | `__aeabi_memcpy8` |

解决办法：在**一个** C 文件里加上 `#include "fsx_app_rt.h"`。它提供这些函数和 `memcpy`、`memset`、`memmove`【仿真】。64 位除法较慢，不要放在逐点循环里。除数是常量的 32 位除法不需要它。

## 4. App 的生命周期

```c
int app_main(const fsx_v3_ctx *k)
{
    if (k == NULL || k->abi_version != FSX_V3_ABI_VERSION || k->struct_size < sizeof(*k))
        return FSX_V3_E_INVALID;
    /* 初始化 */
    while (!k->sys.exit_requested()) {
        /* 读输入 → 更新状态 → 画图 → present */
        k->time.delay_ticks(2);   /* 1 tick = 10 ms */
    }
    /* 关闭文件、停止音频、归还旋钮、恢复 BACK 模式 */
    return FSX_V3_OK;
}
```

- 同一时间只运行一个 App。返回后平台会回收文件、任务和内存，但仍应自己清理。
- 长任务要拆成小块，块与块之间让出 CPU 并检查退出。
- App 主函数和平台共用一个 32 KiB 的栈。大数组用 `static`，不要放在函数里。

返回码：`0` 成功，`-1` 参数无效，`-2` 不支持，`-3` 已满，`-4` 句柄失效，`-5` 超出范围，`-6` 超时，`-7` 读写错误，`-8` 忙，`-9` 打开文件过多。

## 5. 按键

用 `input.pop_key_event(&code, &type)` 逐个取出事件，返回 0 表示没有了。`type`：`0` 松开，`1` 按下，`2` 长按。队列只有 16 个，满了会丢掉新事件，所以每轮都要取空。

| 键码 | 按键 | 说明 |
|---|---|---|
| `0x0300` | GM | |
| `0x0301` | SDX | **长按由平台用于截图**，App 收不到长按 |
| `0x0302` | PMG | |
| `0x0303` | BAND | |
| `0x0304` | MODE | |
| `0x0305` | SPLIT | |
| `0x0306` | V/M | |
| `0x0307` | M►V | |
| `0x0308` | QMB | |
| `0x0309` | CLAR | |
| `0x030A` | BACK | 默认用于退出，见下文 |
| `0x030B` | FAST | |
| `0x030C` | DISP | |
| `0x031F` | 电源/LOCK | 平台始终处理，长按关机。App 能看到事件，但不能拦截 |
| `0x0320` | 按下 SUB DIAL 旋钮 | |
| `0x0321` | 按下 SUB DSP 旋钮 | |
| `0x0322` | 按下 FUNC 旋钮 | |
| `0x0323` | 按下 MAIN DSP（音量）旋钮 | |

键码来自平台和 CW、FT8 App 的源码。`0x0301`、`0x030A`、`0x031F`、`0x0322` 由平台直接使用；其余键名请用“系统信息”App 的“键/钮”页在实机上核对。

**App 运行时，电台不会收到这些按键**（电源键除外）。要让某个键保留原厂功能，用 `input.set_key_passthrough(mask)`：第 n 位对应键码 `0x0300 + n`，只支持 `0x0300`–`0x031F`，旋钮按下键不支持。放行的键 App 就收不到了。

**BACK 键：**

- 默认：短按后 `sys.exit_requested()` 变为真，2 秒内必须返回。
- `input.set_back_mode(FSX_V3_BACK_MODE_KEY)`：短按变成普通按键事件，可以用来返回上一级菜单。App 要自己提供退出方法。
- 长按 BACK 始终是强制退出。**任何模式下按 BACK 都会先停止正在进行的发射。**

手咪上的按键（P1–P4、UP/DOWN 等）由 MAIN 处理，平台没有提供给 App 的接口。

## 6. 旋钮（滚轮）

`input.poll_encoder(id)` 返回上次读取以来的增量并清零，正负表示方向。

| id | 旋钮 | App 运行时的默认行为 |
|---|---|---|
| 0 | MAIN DIAL（主调谐） | **仍然调电台频率** |
| 1 | SUB DIAL | **仍然传给电台** |
| 2 | SUB DSP | 不传给电台 |
| 3 | FUNC | 不传给电台 |
| 4 | MAIN DSP（音量） | **仍然调音量** |

- 0、1、4 默认会同时作用于电台和 App。要独占，调用 `input.encoder_claim(1u << id)`。
- `encoder_claim(mask)` 是**整体替换**，不是追加。要同时独占 0 和 1，传 `0x3`。退出前传 `0`。
- 建议不要独占音量旋钮，否则用户无法调音量。
- 独占后先读一次并丢弃，清掉之前累积的增量。
- 平台桌面把正值当作“向后”。快速转动时一次可能返回多格，用 `增量 × 步进` 计算，不要只判断正负。

## 7. 触摸

`input.poll_touch(&x, &y)`：返回 1 表示正在触摸，坐标是屏幕像素（800×480）；返回 0 表示没有触摸，此时坐标为 0。自己记录上一轮状态，用“0 变 1”判断按下，用“1 变 0”判断松开，松开时使用上一次的坐标。按钮建议不小于 80×44 像素。

## 8. 读取电台状态

用 `radio.get_live_state(&s)`。**每个字段都要先检查 `s.valid_mask` 对应的位**，刚启动时可能全部无效。

| 内容 | 字段 | 有效位 |
|---|---|---|
| 主/副 VFO 频率（Hz） | `state.main_freq_hz`、`state.sub_freq_hz` | `VALID_FREQUENCIES` |
| 当前 VFO | `state.active_vfo`，0 主 1 副 | `VALID_ACTIVE_VFO` |
| 模式 | `extended.mode`，见 `enum fsx_v3_radio_mode` | `VALID_MODES` |
| S 表 | `state.main_s_cal`、`sub_s_cal`，0–180 | `VALID_S_METERS` |
| 是否在发射 | `state.tx_active` | `VALID_TX_STATE` |
| 功率、驻波、ALC、电压 | `extended` 里的字段 | 各自的位 |

有效位的完整名称以 `FSX_V31_RADIO_` 开头。`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、GPS 和 `my_grid` 目前恒为 0，没有数据来源。`state.main_mode` 是原厂原始值，请用 `extended.mode`。状态更新频率【未实测】，用 `last_update_ms` 判断数据是否变旧。

## 9. 调节频率和模式

需要 `FSX_V3_CAP_RADIO_CONTROL`。它依赖配套的 MAIN 固件，建议作为可选功能在运行时检查，不可用时只显示不控制。

**两种调频方式：**

- **不接管**：什么都不用做，主旋钮照常调频，App 读取频率即可。大多数 App 用这种。
- **接管**：独占旋钮 0，自己计算频率后调用 `set_freq_hz`。

```c
const int32_t turn = k->input.poll_encoder(0);
if (turn != 0) {
    int64_t next = (int64_t)want_hz + (int64_t)turn * step_hz;
    if (next < 30000) next = 30000;
    if (next > 470000000) next = 470000000;
    want_hz = (uint32_t)next;
    k->radio.set_freq_hz(vfo, want_hz);   /* vfo：0 主，1 副 */
}
```

- **返回 0 只表示命令已排队**，不代表电台已经改变。显示用自己的目标值，之后再与读回的频率核对。完整做法见 `RADIOPAD.c`。
- 每轮最多发 1 条，只在频率变化时发。命令队列有 32 条，满了会丢掉最旧的。
- 平台只限制上限 999,999,999 Hz，不检查频率是否合法。CAT 文档给出的范围是 30 kHz–470 MHz。
- 正在发射时不要改频率。

| 接口 | 说明 |
|---|---|
| `set_mode(vfo, mode)` | 用 `enum fsx_v3_radio_mode` 的值 |
| `set_filter_hz(hz)` | 作用于当前 VFO。CW 取最接近的档位，其他模式按 150 Hz 一档 |
| `set_tx_power_dw(dw)` | 单位 0.1 W，按整瓦取整。单机最高 10 W，接 SPA-1 最高 100 W |
| `set_split_hz(on, tx_hz)` | 开启时把副 VFO 设为发射频率 |

其他设置用 CAT：`radio.cat_rpc(cmd, resp, cap, timeout_ms)`，需要 `FSX_V3_CAP_CAT_RPC`。命令以 `;` 结尾，最长 55 字节；响应最长 60 字节。成功时返回响应长度，不需要响应时 `resp` 传 `NULL`。例如 `"SQ0;"` 读静噪，`"AG0;"` 读音量，`"MG;"` 读话筒增益。**CAT 可以改写电台设置，`TX`、`KY` 等命令会发射**，只用你清楚后果的命令。

## 10. 声音：喇叭、麦克风和接收音频

| 想做什么 | 能不能做 |
|---|---|
| 喇叭播放接收的声音 | 电台照常播放，App 不用处理 |
| 获取接收音频 | 可以，见下文 |
| 提示音 | `input.beep(1)` 点击、`2` 确认、`3` 错误。需要配套 MAIN 固件，不可用时返回错误，忽略即可 |
| 调音量 | 音量旋钮照常可用，也可以用 CAT 的 `AG` |
| **让喇叭播放 App 生成的声音** | **不能**，目前没有接口 |
| **读取麦克风** | **不能**，目前没有接口。`rx_read` 得到的是接收音频，不是麦克风 |
| 调话筒增益 | CAT 的 `MG` |

需要做不到的功能，请[提交 issue](https://github.com/SernRounder/FTX1_FXP/issues/new/choose)，不要自己访问硬件。

**接收音频**：需要 `FSX_V3_CAP_AUDIO_RING`。16 位有符号单声道，原始采样率 16 kHz。

```c
k->audio.set_sample_rate(16000u);        /* 只支持 8000、12000、16000 */
k->audio.rx_ring_enable(1u);
uint32_t n;
while ((n = k->audio.rx_read(pcm, 800u, NULL, NULL)) != 0u)
    process(pcm, n);                     /* n 可能小于请求的数量 */
k->audio.rx_ring_enable(0u);             /* 退出前关闭 */
```

- 缓冲有 8 块，每块最多 2000 点，16 kHz 时最长约 1 秒。处理不及时会丢失，用 `stream_info()` 查看丢失数量。
- 这是经过电台解调和滤波的音频，不是 IQ 或鉴频器输出。
- 发射时这里是什么内容【未实测】。

## 11. PTT 和发射

**物理 PTT**（手咪或外接）由 MAIN 直接处理。App 不能拦截，也收不到按键事件，只能通过 `state.tx_active` 知道正在发射。发射时 App 应停止改频率。

**由 App 发射音频**需要 `FSX_V3_CAP_TX`。没有单独的“按下 PTT”接口，`tx.start()` 会自动键控：

1. 用户在界面上确认；检查 `tx.version == FSX_V3_TX_API_VERSION` 且 `tx.available()` 为 1。
2. `set_tx_power_dw()` 设置功率。
3. `tx.start(&params, &token)`，设好 `max_lease_ms`（最长 30 秒）和 `max_swr_x100`（300 表示 3.0）。
4. 等 `tx.state()` 变为 `KEYED`。在此之前 `tx.space()` 为 0，写不进数据。**等待时要设超时**，并检查 `FAULT` 和退出请求。
5. 按 `tx.space()` 的大小分批 `tx.write()`。缓冲约 0.4 秒，断供会触发拖尾并结束发射。
6. 正常结束用 `tx.end()`，立即停止用 `tx.abort()`。
7. 故障后等状态回到 `IDLE`，再调用 `tx.clear_fault()`。

CW 用 `tx.cw_send_text(text, wpm)`（一次最多 44 个字符，4–60 WPM）或 `tx.cw_key(down, wpm)`；停止用 `tx.cw_abort()`。使用 `cw_key` 时必须保证所有退出路径都会松键。细节见[发射接口文档](https://github.com/SernRounder/FTX1_FXP/blob/main/docs/TX-API.md)。

> 发射链路【未实测】。测试请接假负载，从最低功率开始，并遵守当地法规。

## 12. 显示

屏幕 800×480，颜色 RGB565。

```c
uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();   /* 启动时取一次 */
k->gfx.fill_rect(fb, 0, 0, 800, 480, 0x0843);
k->gfx.draw_text_aa(fb, 40, 40, "你好", 0xFFFF, 1);
k->gfx.present(0, 480);                                       /* 显示 */
```

- 字号：`0` 是 14 px，`1` 是 18 px，`2` 是 42 px（由 14 px 放大，适合大数字）。电台屏幕上 14 px 偏小，正文建议 18 px 以上。
- `measure_text_aa()` 返回文字宽度，用来居中和截断。
- `present(y, h)` 可以只更新一段，减少开销。
- `fill_circle_aa` 的坐标和半径要乘以 256。
- **画布只在代码加静态数据不超过 18,432 字节时可用**，否则 `canvas_acquire()` 返回空。更大的 App 每帧用 `gfx.backbuffer()` 取得地址，画满整屏，再 `present(0, 480)`；下一帧要重新取地址，因为会翻页。
- 界面文字按 `sys.lang()` 区分：`FSX_V3_LANG_ZH` 或 `FSX_V3_LANG_EN`。

## 13. 内存

App 固定加载在 `0x607E8B40`，**代码、数据和静态变量合计最多 786,432 字节**。超出会在链接时报错。静态变量启动时为 0。

小型 App 直接用 `static` 数组即可。不够时使用下面的内存区。这是一个 3 KB 小 App 用 `mem.regions()` 得到的结果【仿真】：

| 地址范围 | 大小（字节） | 缓存 | 用途 |
|---|---:|---|---|
| App 末尾–`0x607ED340` | 约 18,000 | 有 | App 自己的余量，不能租用 |
| `0x607ED340`–`0x608A8B40` | 768,000 | 有 | 画布。取用后不要另作他用 |
| `0x608F278C`–`0x60904780` | 73,716 | 有 | **可租用，适合频繁计算** |
| `0x609ECF80`–`0x609FFFF0` | 77,936 | 有 | **可租用，适合频繁计算** |
| `0x600BB800`–`0x60177000` | 768,000 | 无 | 可租用，适合录音、大表 |
| `0x602EE000`–`0x603A9800` | 768,000 | 无 | 可租用，适合录音、大表 |
| `0x6017E080`–`0x60217000` | 626,560 | 无 | 可租用。之后的区域是音频 DMA，不能碰 |
| `0x60000000` 或 `0x60232800` 起 | 768,000 | 无 | 显示后台页，可能拒绝租用 |

**地址和大小会随平台版本和 App 大小变化，不要写死。** 运行时查询并租用：

```c
fsx_v3_mem_region_t r[12];
fsx_v3_mem_lease_t lease;
uint32_t n = k->mem.regions(r, 12u);
for (uint32_t i = 0u; i < n; ++i) {
    if ((r[i].flags & FSX_V3_MEM_CACHEABLE) && !(r[i].flags & FSX_V3_MEM_CODE) &&
        k->mem.lease(i, 65536u, 8u, &lease) == FSX_V3_OK)
        break;      /* 用 lease.base；结束时 k->mem.release(lease.token) */
}
```

- 租来的内存内容是随机的，先清零再用。
- 最多同时租 16 块，对齐最大 4096。
- `mem.pool_alloc()` 更简单，但不能单独释放，**而且不知道 `lease` 已占用的范围**。只用其中一种；必须混用时，先完成全部 `pool_alloc`，再 `lease`。
- 没有缓存的内存逐字节访问很慢，适合成块复制。

**不要使用的区域**：运行时模块 `0x60904780`–`0x6091C780`，平台栈 `0x6091C780`–`0x60924780`，音频和频谱 DMA `0x60217000`–`0x60232700`，以及表中没有的其他地址。写坏这些区域可能死机，甚至影响电台设置。

## 14. 文件

- 相对路径从 `FTX-1/APP/` 算起。数据放在自己的目录，例如 `DATA/MYAPP/SCORE.BIN`。先对 `DATA`、再对 `DATA/MYAPP` 调用 `fs.mkdir()`。
- 只能访问 SD 卡的 `FTX-1` 目录。**平台不会阻止 App 改写系统文件**，不要碰 `UI/`、`SWAP.BIN`、`FSX.LOG` 和其他 App。
- 模式：`"rb"`、`"wb"`、`"ab"`、`"r+b"`。`open()` 返回 0 表示失败，用 `sys.fs_last_error()` 查原因。
- `read()`、`write()` 要同时检查返回码和实际字节数。
- SD 卡读写可能阻塞较久。每次读写几 KB，不要在按键或音频处理中途写大文件。
- 平台没有提供剩余空间查询。录音类 App 要自己限制文件大小。

## 15. 多任务、时间和频谱

- **任务**：需要 `FSX_V3_CAP_RTOS_TASKS`。最多 4 个，优先级 4–8，栈至少 2048 字节且为 8 的倍数，栈内存必须在任务结束前保持有效。退出前 `task_request_stop()`，再 `task_wait()`。大多数 App 不需要多任务。
- **时间**：`utc.now_ms()`、`utc.now_us()` 用于计时；`utc.get_utc_sync()` 取 UTC，先看 `locked`。`time.rtc_bcd()` 目前没有实现，不要使用。
- **射频频谱**：需要 `FSX_V3_CAP_SCOPE`。`scope.rx_enable(1)` 后用 `scope.rx_read()`，每帧 800 点，中心约在第 400 点。帧率和对应的频宽【未实测】。

## 16. 能力位

`--capabilities` 传以下数值之和。接收类小 App 通常用 `0x85F`。

| 数值 | 名称 | 内容 |
|---:|---|---|
| `0x1` | GFX | 显示 |
| `0x2` | FS | 文件 |
| `0x4` | INPUT | 按键、触摸、旋钮 |
| `0x8` | TIME | 时间 |
| `0x10` | MEM | 内存 |
| `0x20` | RTOS_TASKS | 任务 |
| `0x40` | SYS | 系统、退出 |
| `0x80` | SCREENSHOT | 截图 |
| `0x100` | ENCODER_EXCLUSIVE | 独占旋钮 |
| `0x400` | AUDIO | 一次性录音接口 |
| `0x800` | RADIO_READ | 读电台状态 |
| `0x1000` | RADIO_CONTROL | 改频率、模式、功率 |
| `0x2000` | TX | 音频发射 |
| `0x4000` | CW | CW 发射 |
| `0x8000` | SWR_SCAN | 驻波扫描（会发射） |
| `0x10000` | AUDIO_RING | 连续接收音频 |
| `0x20000` | SCOPE | 射频频谱 |
| `0x40000` | CAT_RPC | CAT 命令 |
| `0x80000` | RTOS_SYNC | 信号量、事件 |
| `0x100000` | USB_TRANSPORT | USB 通道 |

`0x1000`、`0x2000`、`0x4000`、`0x8000`、`0x40000` 依赖 MAIN 链路。链路没有就绪时，声明了它们的 App 无法启动。除非离开该功能就毫无用处，否则不要声明，改为运行时检查：

```c
if (k->capabilities & FSX_V3_CAP_RADIO_CONTROL) { /* 显示调频功能 */ }
```

用到但没有声明的可选能力，请写进 App 的说明。

## 17. 提交前检查

- [ ] 构建没有警告，中英文界面都看过，文字没有超出屏幕。
- [ ] 短按 BACK 能在 2 秒内退出；反复进出 10 次正常。
- [ ] 退出时归还了旋钮、恢复了 BACK 模式、关闭了音频和文件。
- [ ] 没有 SD 卡、没有电台数据、没有可选能力时不会卡死。
- [ ] 主旋钮和音量旋钮的行为符合预期。
- [ ] 有发射功能时：默认不发射，任何退出方式都会停发，已接假负载测试。
- [ ] 写明了测试过的平台版本；没有实机测试就标 `untested`。

出问题时查看 SD 卡上的 `FTX-1/APP/FSX.LOG`。App 被拒绝启动时，原因会写在里面，也会显示在桌面底部。

## 18. 提交到 App 市场

提交到 [FTX1_FXP-apps](https://github.com/iCassius/FTX1_FXP-apps)，规则以它的 [CONTRIBUTING](https://github.com/iCassius/FTX1_FXP-apps/blob/main/CONTRIBUTING.md) 为准：

1. Fork 仓库，新建 `apps/<id>/app.json` 和 `package.lock.json`，照 `apps/bricks/` 的格式填写。
2. 把包放到 `incoming/<id>/<NAME>.ftx1app`，文件名用大写字母、数字、`_` 或 `-`。
3. `app.json` 的中英文名称、简介和 `minPlatformVersion` 必须与构建时填写的完全一致。`minPlatformVersion` 用十进制，`0x00030106` 写作 `196870`。
4. `sizeBytes` 和 `sha256` 填实际文件的值。`sourceUrl` 指向公开源码。
5. 运行 `python3 -m unittest discover -s tests -p 'test_*.py'`，然后提交 PR，写明功能、是否发射和实机测试结果。

## 19. 给 agent 的工作建议

- 先读 `RADIOPAD.c` 和 `fsx_v3_api.h`，再动手。本文与头文件不一致时，以头文件为准，并提 issue 指出。
- 从示例改起，每加一个功能就构建一次。
- 不要猜接口、键码或地址。找不到就告诉用户，或提 issue 申请。
- 不要为了通过构建而去掉检查、关闭警告或申请多余能力。
- 交付时列出：做了什么、怎么构建、测试了哪些、哪些没有在实机上验证。
