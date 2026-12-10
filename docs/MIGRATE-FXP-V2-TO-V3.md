# FXP V2 到 FSX v3 迁移指南

平台已放弃对 FXP V2（`FXP2` 容器、ABI `0x0200`）的兼容执行；桌面扫描或启动遇到 `FXP2` 文件时将提示“FXP V2 应用已不支持，请升级到 v3”。本文档对照 FXP V2 SDK（`fxp_sdk.h`、`fxp_types.h`、`fxp_manifest.h`、`fxp_input.h`）与 FSX v3 接口（`apps/fsx_v3_api.h`、`impl/fsx_v3_format.h`），说明接口映射、架构差异与最小打包示例。

供 BD8DIN（SernRounder）或其 agent 迁移 FXP v2 插件的逐项清单见 [`FXP-V2-TO-V3-PLUGIN-MIGRATION.md`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md)，任务列表见 [`BD8DIN-TODO.md`](BD8DIN-TODO.md)。发射调用、状态和租约语义见 [`TX-API.md`](TX-API.md)。

## 1. 容器格式与入口差异

| 项目 | FXP V2 (`fxp_manifest.h` / `fxp_sdk.h`) | FSX v3 (`fsx_v3_format.h` / `fsx_v3_api.h`) | 迁移方式 |
|---|---|---|---|
| 文件扩展名与魔数 | `.FXP`，魔数 `FXP2` (`0x32505846`)，format `3`，ABI `0x0200` | `.ftx1app`，魔数 `FXV3` (`0x33565846`)，format `2`，ABI `0x0301` | 使用 `apps/fsx_v3_pack.py` 重新打包为 `FXV3` |
| 头长度与元数据 | 512 B `struct fxp_manifest`（单语言 `title`、`summary`、`icon_24x24_4bpp`） | 272 B `fsx_v3_app_header_t`（强制双语 `name_zh`/`name_en`、`summary_zh`/`summary_en`，可选 64×64 RGB565+A8 `ICO1` 图标） | 补齐中英文名称与摘要（`language_bitmap = 3`），图标改用 PNG 转 `ICO1` |
| 入口声明 | `FXP_DECLARE_PLUGIN(main_fn)`（`.fxp_entry` 段），`int plugin_main(const struct fxp_v2_ctx *k)` | 链接脚本 `ENTRY(app_main)`，签名 `int app_main(const fsx_v3_ctx *k)` | 删除 `FXP_DECLARE_PLUGIN` 宏，将入口改为 `app_main(const fsx_v3_ctx *k)` |
| 装载地址 | `FXP_PLUGIN_LOAD_BASE = 0x60100000`（64 KiB–384 KiB 弹性槽） | `FSX_V3_APP_LOAD_ADDR = 0x607E8B40`（B0 段，上限 768 KiB 至 `0x608A8B40`） | 改用链接脚本 `impl/demo_v3.ld`，重新编译链接 |
| 能力声明 | 无显式能力位表 | `required_capabilities`（64 位能力位图）与 `min_platform_version`（`0x00030105`，兼容 `0x00030001` / `0x00030000`） | 在打包时声明所需能力并在入口检查各子表 `struct_size` / `version` |
| 退出与事件泵 | `k->pump()` + `k->exit_requested()` | `k->sys.exit_requested()` + `k->input.back_pending()` + `k->time.delay_ticks()` | 删除 `pump()` 调用，主循环每次迭代调 `delay_ticks()` 并检查 `exit_requested()` |

## 2. 各组接口对照表

### 2.1 图形与显示（`gfx`）

| FXP V2 (`struct fxp_gfx_ops`) | FSX v3 (`fsx_v3_gfx_api_t`) | 说明与差异 |
|---|---|---|
| `acquire_back(out, wait_vsync)` | `canvas_acquire()` 或 `backbuffer()` | v3 分为两种模式：**画布模式**调用 `canvas_acquire()`（仅当代码+BSS ≤ `0x4800` B 时返回 `0x607ED340` 缓存画布）；**直写后台缓冲模式**直接调用 `backbuffer()` 获取非缓存 GR2 后台帧缓冲地址（`0x60000000` 或 `0x60232800`） |
| `present()` | `present(y, height)` | v3 支持全屏 `(0, 480)` 或脏矩形呈递。**合同约束**：调用过 `canvas_acquire()` 的会话，`present()` 从 `0x607ED340` 拷贝到后台缓冲并翻页；未调用 `canvas_acquire()` 的会话（直写 `backbuffer()` 或从租借缓冲 `blit_rect()` 到 `backbuffer()`），`present()` 仅翻页，不用画布覆盖 |
| `fill_rect(s, x, y, w, h, color)` | `fill_rect(fb, x, y, w, h, color)` | v3 第一个参数为目标帧缓冲地址 `uint32_t fb`（不再使用 `struct fxp_surface *`） |
| `blend_rect(...)` / `round_card(...)` / `pill(...)` | `fill_rrect_aa(...)`、`fill_grad_v(...)`、`frosted_rrect(...)`、`fill_circle_aa(...)` | v3 原生提供圆角矩形、垂直渐变、毛玻璃圆角矩形与抗锯齿圆；不再提供固定控件 `pill` |
| `text(s, x, y, txt, font_px, fg, bg, flags)` | `draw_text_aa(fb, x, y, text, color, size_id)`、`measure_text_aa(text, size_id)`、`draw_utf8(...)`、`draw_utf8_scale(...)` | AA 字体由平台 `FONT.FXF` 与可选应用附带字库提供，`size_id`：`0`=14 px、`1`=18 px、`2`=42 px |
| `blit_rgb565(...)` | `blit_rect(dst_fb, src, dst_x, dst_y, w, h, src_stride_px)` | 同为 RGB565 行距拷贝；v3 目标参数为 `uint32_t dst_fb` |
| `line` / `aa_line` / `aa_dot` / `blit_indexed8` / `scale_bilinear_rgb565` / `blit_bilinear_rgb565` / YCbCr / BGR888 转换 | 无直接对应 | 需在应用内自行实现（推荐在缓存画布或可写缓存池内完成栅格化后再 `blit_rect`） |
| 无 | `screenshot_request()` | 同步截图到 SD 卡，仅在前台主线程调用 |

### 2.2 输入（`input`）

| FXP V2 (`struct fxp_input_ops`) | FSX v3 (`fsx_v3_input_api_t`) | 说明与差异 |
|---|---|---|
| `poll(struct fxp_input_event *out)` | `poll_touch(&x, &y)`、`pop_key_event(&code, &subtype)`、`poll_keys(&last_key)`、`poll_encoder(id)` | v3 将事件队列拆分为触摸、按键事件环与编码器增量；编码器 ID：`0`=MAIN、`1`=SUB、`2`=SUB_DSP、`3`=FUNC、`4`=MAIN_DSP（注意与 v2 `fxp_dial_id` 顺序不同！） |
| `set_dial_passthrough(dial_id, pass_through)` | `encoder_claim(mask)` | v3 使用位掩码独占编码器（bit `i`=1 独占编码器 `i`，抑制原厂 E1 转发）；退出时由运行时自动释放 |
| 无直接对应 | `back_pending()`、`get_touch_diag(...)` | `back_pending()` 查询平台全局 BACK 短按退出请求 |
| `set_key_passthrough` / `forward_key` / `beep` | 无对应 | v3 不提供按键重映射转发或蜂鸣器控制 |

### 2.3 时间（`time`）

| FXP V2 (`struct fxp_time_ops`) | FSX v3 (`fsx_v3_time_api_t`) | 说明与差异 |
|---|---|---|
| `now_ms()` | `uptime_ticks()`（10 ms/tick）或 `pmccntr_read()`（5,879,110 Hz） | `uptime_ticks() * 10` 为毫秒级运行时间；高精度短间隔用 `pmccntr_read() / 5879`（微秒） |
| `now_us()` | `pmccntr_read()` | 需自行按 PMCCNTR 频率换算并处理 32 位回绕 |
| `rtos.delay_ms(ms)` | `time.delay_ticks(ticks)` | 每 tick = 10 ms（NORTi `dly_tsk`） |
| 无直接对应 | `rtc_bcd(out_bcd[7])`、`timezone_index()` | 直接读取原厂 BCD RTC（年/月/日/周/时/分/秒）与 30 分钟步进时区索引 |
| `get_utc_sync` / `adjust_utc_ms` | 无对应 | v3 不修改时钟/GPS 同步状态，仅可读取 `rtc_bcd` 与 `timezone_index` |

### 2.4 文件系统（`fs`）

| FXP V2 (`struct fxp_fs_ops`) | FSX v3 (`fsx_v3_fs_api_t`) | 说明与差异 |
|---|---|---|
| `fopen(full_path, mode)` | `open(path, mode)` | 返回代次标记的 32 位句柄 `fsx_v3_file_t`（**v3 应用同时只能打开 1 个文件**：原厂 FAT 上限 2 个句柄，`UI/FONT.FXF` 长期占用 1 个，`.ftx1app` 在进入 `app_main` 前已关闭；读/写完一个文件必须先 `close()` 再开下一个；名额不足时返回 `0`，可通过 `k->sys.fs_last_error()` 查得 `FSX_V3_E_TOO_MANY_OPEN` / `k->sys.fs_error_string()` 返回“同时打开的文件过多”） |
| `fread(ptr, bytes, f)` | `read(file, buffer, bytes, &read_bytes)` | 返回 `FSX_V3_OK` 或负错误码，实际字节数通过 `read_bytes` 返回 |
| `fwrite(ptr, bytes, f)` | `write(file, buffer, bytes, &written_bytes)` | 同上，实际写入字节数通过 `written_bytes` 返回 |
| `fclose(f)` | `close(file)` | 关闭代次句柄 |
| 无 | `seek(file, offset, origin)`、`mounted()` | `origin`：`0`=SET、`1`=CUR、`2`=END；`mounted()` 查询 SD 卡挂载状态 |
| `opendir` / `readdir` / `closedir` | `opendir(path)` / `readdir(dir, out_name, capacity, &out_attr)` / `closedir(dir)` | 返回代次标记 `fsx_v3_dir_t`（最多 4 个并发目录句柄，退出时自动关闭）；`readdir` 返回 `1`=读到一项、`0`=末尾、`<0`=错误 |
| `remove` / `rename` / `mkdir` / `stat` | 无对应 | v3 第一阶段暂不暴露删除/重命名/建目录/文件元信息接口 |

### 2.5 内存管理（`mem`）

| FXP V2 (`fxp_v2_ctx.mem` / `mem_count`) | FSX v3 (`fsx_v3_mem_api_t`) | 说明与差异 |
|---|---|---|
| `k->mem[i]`（`FAST_SRAM` / `MAIN_VRAM` / `EXTRA_VRAM`） | `regions(out, max_regions)` + `lease(region_index, bytes, alignment, &out)` + `release(token)` | 先通过 `regions()` 查询实际地址、大小与权限/缓存属性标志（`FSX_V3_MEM_CACHEABLE` / `FRAMEBUFFER` / `CODE`），再按区域租借；不可释放仍被活动任务栈占用的租约 |
| 自行管理堆 | `pool_alloc(bytes, alignment)`、`pool_avail()` | 单调递增平台池分配器（应用退出时由平台 `pool_reset()` 统一回收） |

### 2.6 任务与同步（`rtos`）

| FXP V2 (`struct fxp_rtos_ops`) | FSX v3 (`fsx_v3_rtos_api_t`) | 说明与差异 |
|---|---|---|
| `task_create(entry, arg, stack, bytes, prio, name)` | `task_create(entry, arg, stack, stack_bytes, priority, name, &out_task)` | 最多 4 个任务；优先级 `4..8`；调用方提供可写栈，大小 `>= 2048` B 且 8 B 对齐；不要求 `mem.lease()`，可使用 B0 静态栈；入口须可执行、栈须保持有效且与其他活动栈不重叠 |
| `task_join(handle, timeout_ms)` | `task_wait(task, timeout_ms)` | 前台线程阻塞等待任务退出；若超时（如 `5000` ms）未退出，平台将触发安全重启兜底 |
| `delay_ms` / `yield` | `time.delay_ticks(ticks)` | NORTi tick 延时（10 ms/tick） |
| 无直接对应 | `task_request_stop(task)`、`task_should_stop(task)` | 协作式停止通知：应用返回前必须通知并 join 全部自建任务 |
| `flg_*`（事件标志）、`sem_*`（信号量） | 无应用态对应 | v3 不向应用暴露事件标志或信号量句柄；工作线程与主线程间可用原子/易失标志配合 `delay_ticks()`，或使用 Cortex-A9 内存屏障通信 |

### 2.7 音频与无线电（`audio` / `radio`）

| FXP V2 (`fxp_audio_ops` / `fxp_radio_ops`) | FSX v3 (`fsx_v3_audio_api_t` / `fsx_v3_radio_api_t`) | 说明与差异 |
|---|---|---|
| `rx_enable` + `rx_read` | `audio.arm_rx(dst, max_samples)`、`disarm_rx()`、`rx_status(...)` | 仅支持只读 16 kHz 单声道 AF 接收采样（IRQ4 tap），直接写入应用提供的 `int16_t` 缓存；应用退出前应 disarm |
| `set_sample_rate` / `tx_*` / `get_stream_info` | `audio.set_sample_rate()`、`rx_ring_enable()`、`rx_read()`、`stream_info()`；音频 TX 使用 `tx.start()`、`space()`、`write()`、`end()`、`abort()` | RX 环支持 8/12/16 kHz 输出；TX 使用受租约约束的音频环与 DMA 钩子，能力位和 MAIN E8/F8 链路就绪后才可用。发射接口：实机链路尚待验证；需要发射功能的开发者请按 [`TX-API.md`](TX-API.md) 自行适配 |
| `radio.get_state` | `radio.snapshot(fsx_v3_radio_state_t *out)` | 只读状态快照（VFO、TX 状态、主/副频率、模式、S 表校准值等） |
| `set_freq_hz` / `set_mode` / `set_filter_hz` / `set_tx_power_dw` / `set_split_hz` / `cw_*` / `swr_*` | `radio` 组电台控制、`tx` 组 CW 键控/发报与 SWR 扫描 | 对应 `FSX_V3_CAP_RADIO_CONTROL`、`FSX_V3_CAP_CW`、`FSX_V3_CAP_SWR_SCAN` 能力位；仅在 MAIN E8/F8 链路握手就绪时开放。调用方式与运行语义见 [`TX-API.md`](TX-API.md) |

## 3. v3 中没有对应、必须重写的部分

1. **固定装载地址 `0x60100000`**：v2 将插件装载于 `0x60100000`（VRAM 重映射区），v3 应用必须链接在 B0 固定基址 `0x607E8B40`（`impl/demo_v3.ld`），最大代码+BSS 为 `0x000C0000`（768 KiB）。注意：若需使用 `gfx.canvas_acquire()` 的缓存画布（位于 `0x607ED340`），代码+BSS 必须 `<= 0x4800`（18 KiB）；超过 18 KiB 的应用应使用 `mem.regions()`/`mem.lease()` 租借未激活帧缓冲或 B1 缓存池作图，再 `blit_rect()` 到 `gfx.backbuffer()` 并 `present()`。
2. **`EXTRA_VRAM` 写回映射（`0x600BC000`）与 L2 页表切换**：v3 运行在平台原生 MMU 映射下，不修改页表或重映射 VRAM。原依赖 `EXTRA_VRAM` 写回缓冲区的代码必须改用 `mem.regions()` 返回的 `FSX_V3_MEM_CACHEABLE` 区域（B1 池或租约），通过 `mem.lease()` 或 `mem.pool_alloc()` 获取。
3. **FB2 尾部的音频 DMA 区**：v2 将音频 DMA 环形缓冲放在 FB2 尾部；v3 平台使用 `FB2 + 0x7080` 作为 `FB2_POOL` 池段（前 `0x7080` B 保留给截图提示备份），禁止硬编码访问 FB2 尾部或修改音频 DMA 寄存器。音频采集必须通过 `k->audio.arm_rx(dst, max_samples)` 写入由应用 `pool_alloc`/`mem.lease` 分配的合法缓冲区。
4. **MAIN 侧补丁与发射/控制路径**：v2 通过 MAIN 侧补丁实现调频、模式切换、CW 键控、音频 TX 与 SWR 扫描；FSX v3 在 DISPLAY 侧实现 E8/F8 链路，并在配套 MAIN 握手就绪后按能力位开放对应接口。发射接口：实机链路尚待验证；需要发射功能的开发者请按 [`TX-API.md`](TX-API.md) 自行适配。FXP 应用自带的发射功能不受影响。
5. **DSP 数学库（`fxp_dsp_ops`）与同步原语**：`k->dsp.version` 为 `0`，FFT/FIR/NCO/三角函数查表需在应用内自带实现；平台已开启 VFPv3-D16（可通过 `k->sys.vfp_enabled()` 查询），可直接用 `-mfloat-abi=softfp -mfpu=vfpv3-d16` 或 `-mfloat-abi=hard` 编译浮点代码。

## 4. 最小 v3 应用示例与打包命令

### 4.1 最小源码示例（`min_v3.c`）

```c
#include <stdint.h>
#include "fsx_v3_api.h"

int app_main(const fsx_v3_ctx *k)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        k->gfx.canvas_acquire == 0 || k->gfx.present == 0 ||
        k->gfx.fill_rect == 0 || k->gfx.draw_text_aa == 0)
        return FSX_V3_E_INVALID;

    uint32_t canvas = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (canvas == 0u)
        return FSX_V3_E_UNSUPPORTED;

    const char *msg = (k->sys.lang() == FSX_V3_LANG_ZH)
                          ? "最小 v3 示例 (按 BACK 退出)"
                          : "Minimal v3 app (press BACK)";
    k->gfx.fill_rect(canvas, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, 0x0841u);
    k->gfx.fill_rect(canvas, 40u, 40u, 720u, 400u, 0x18E3u);
    k->gfx.draw_text_aa(canvas, 80, 220, msg, 0xFFFFu, 1u);
    (void)k->gfx.present(0u, FSX_V3_SCREEN_H);

    while (k->sys.exit_requested() == 0u)
        k->time.delay_ticks(2);
    return FSX_V3_OK;
}
```

### 4.2 编译、链接与打包命令

在仓库根目录下执行：

```sh
clang --target=armv7a-none-eabi -mcpu=cortex-a9 -mthumb \
    -mfloat-abi=softfp -mfpu=vfpv3-d16 -Os -Wall -Wextra -Werror \
    -ffunction-sections -fdata-sections -fno-builtin \
    -fno-unwind-tables -fno-asynchronous-unwind-tables \
    -I apps -c min_v3.c -o tmp/min_v3.o

ld.lld -T impl/demo_v3.ld --gc-sections --no-undefined \
    tmp/min_v3.o -o tmp/min_v3.elf

python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "apps")
import fsx_v3_pack

meta = fsx_v3_pack.pack_app(
    Path("tmp/min_v3.elf"),
    Path("tmp/MINV3.ftx1app"),
    name_zh="最小示例",
    name_en="Minimal Demo",
    summary_zh="FXV3 最小迁移示例",
    summary_en="Minimal FXV3 migration sample",
)
print(meta)
PY
```

校验已打包的 `.ftx1app`：

```sh
python3 apps/fsx_v3_pack.py inspect tmp/MINV3.ftx1app
```

将生成的 `MINV3.ftx1app` 放入 SD 卡 `I:\FTX-1\APP\` 目录，并确保 `I:\FTX-1\APP\UI\FSX.ftx1sys` 与当前 DISPLAY SFL 构建匹配即可运行。
