# FSX v3 App 开发指南

## 目标与证据等级

本指南以 FSX v3.1.6c 为目标，平台版本为 `0x00030106`，App 与模块 ABI 为 `0x0301`。SDK 文档、格式头文件和实现提供的是源码约束；速率、时延和电台行为只有在标明 HIL 实测时才可视为设备结果。来源：`RELEASE-NOTES.md:2-4`、`docs/API-V3.md:6-8`、`docs/CONTRACT-V3.md:4-7`。

## 快速开始

### SDK 模板与构建

需要 Python 3、Clang 和 LLD，或 Zig `0.14.1`。从 `sdk/template/main.c` 开始，按目标修改源码，并为 `TMPDIR` 指定可写目录。来源：`sdk/README_zh.md:18-29`、`sdk/template/main.c:1-30`。

```sh
mkdir -p out tmp
export TMPDIR="$PWD/tmp"
python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "FSX v3 示例" --summary-en "FSX v3 example" \
  --capabilities 0x49 --min-platform 0x00030106
```

`build_app.py` 要求输入源文件、输出路径、中英文名称与摘要；图标、能力位、最低平台版本、Clang、LLD 和临时目录可以指定。默认能力掩码为 `0x1FF`，默认最低平台版本为 `0x00030000`。新 App 应显式声明实际使用的能力，不要依赖默认宽能力集。打包器拒绝覆盖已有输出。来源：`sdk/tools/build_app.py:29-58`。

### 包格式、语言与图标

输出文件扩展名为 `.ftx1app`，使用 `FXV3` magic、格式版本 `2`、ABI `0x0301` 和 `272` 字节头；装载地址为 B0 `0x607E8B40`，代码与 BSS 共用最多 `786,432 B`。头部记录最低平台版本、能力位、语言位图、入口、CRC 和中英文元数据。来源：`docs/API-V3.md:9-22,24-49`、`sdk/impl/fsx_v3_format.h:7-19`。

语言位图 bit 0 表示中文、bit 1 表示英文；当前格式要求位图为 `3`。中英文名称和摘要都必须提供。图标可省略；传入 PNG 时，打包器将其转换为 `64×64` RGB565+A8 的 `ICO1` 区块，大小为 `12,304 B`。来源：`docs/API-V3.md:38-48`、`sdk/tools/fsx_v3_pack.py:66-85,165-173`。

### 安装到 SD 卡

单个 App 放入 `I:\FTX-1\APP\`。运行时模块位于 `I:\FTX-1\APP\UI\FSX.ftx1sys`，须与配套固件版本一致。安装或升级完整平台时，将同一语言发布包的整个 `FTX-1` 目录复制到 SD 卡根目录，并按发布说明配套更新 MAIN 与 DISPLAY；不要混用语言包或版本。来源：`docs/API-V3.md:57-61`、`docs/MIGRATE-FXP-V2-TO-V3.md:170`、`README.md:17-20`。

## 生命周期与调度

### 主入口与周期让出

平台同时运行一个 App。入口为 `int app_main(const fsx_v3_ctx *ctx)`，返回 FSX 状态码。入口应检查 context 的 ABI 与 `struct_size`、所用子表的版本和 `struct_size`、所需能力位，以及要调用的函数指针。长期循环要轮询 `ctx->sys.exit_requested()`，按有界批次处理工作，并调用 `ctx->time.delay_ticks()` 让出处理器。当前 tick 为 `10 ms`；模板调用 `delay_ticks(2)`，即让出约 `20 ms`，不是吞吐率保证。来源：`sdk/template/main.c:4-10,19-29`、`sdk/include/fsx_v3_api.h:153-162,324-348,466-495`、`impl/fsx_v3_format.h:46-81`、`docs/CONTRACT-V3.md:145-149`。

```c
#include <stddef.h>
#include <stdint.h>
#include "fsx_v3_api.h"

#define FIELD_END(type, field) \
    (offsetof(type, field) + sizeof(((type *)0)->field))

int app_main(const fsx_v3_ctx *ctx)
{
    if (ctx == NULL || ctx->abi_version != FSX_V3_ABI_VERSION ||
        ctx->struct_size < sizeof(*ctx) ||
        ctx->gfx.version < 3u ||
        ctx->gfx.struct_size < FIELD_END(fsx_v3_gfx_api_t, draw_text_aa) ||
        ctx->sys.version < 3u ||
        ctx->sys.struct_size < FIELD_END(fsx_v3_sys_api_t, exit_requested) ||
        ctx->time.version < 3u ||
        ctx->time.struct_size < FIELD_END(fsx_v3_time_api_t, delay_ticks) ||
        ctx->gfx.canvas_acquire == NULL || ctx->gfx.fill_rect == NULL ||
        ctx->gfx.draw_text_aa == NULL || ctx->gfx.present == NULL ||
        ctx->sys.lang == NULL || ctx->sys.exit_requested == NULL ||
        ctx->time.delay_ticks == NULL)
        return FSX_V3_E_INVALID;

    const uint64_t required = FSX_V3_CAP_GFX | FSX_V3_CAP_TIME | FSX_V3_CAP_SYS;
    if ((ctx->capabilities & required) != required)
        return FSX_V3_E_UNSUPPORTED;

    uint32_t fb = (uint32_t)(uintptr_t)ctx->gfx.canvas_acquire();
    if (fb == 0u)
        return FSX_V3_E_UNSUPPORTED;

    const char *title = ctx->sys.lang() == FSX_V3_LANG_ZH
        ? "我的 v3 应用" : "My v3 app";
    ctx->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W,
                       FSX_V3_SCREEN_H, 0x0841u);
    ctx->gfx.draw_text_aa(fb, 64, 72, title, 0x07FFu, 2u);
    (void)ctx->gfx.present(0u, FSX_V3_SCREEN_H);

    while (ctx->sys.exit_requested() == 0u)
        ctx->time.delay_ticks(2);

    return FSX_V3_OK;
}
```

该例按 SDK 模板调用画布、绘图、呈现、语言查询、退出轮询和延时接口。来源：`sdk/template/main.c:4-29`、`sdk/include/fsx_v3_api.h:86-114,153-162,324-348`。

### Worker 任务与退出时限

最多登记 `4` 个后台任务。每个任务栈至少 `2,048 B`、`8` 字节对齐，并在任务结束前保持有效且不与其他活动栈重叠。停止是协作式的：主线程先请求任务停止，唤醒阻塞中的同步对象，再等待任务退出。来源：`docs/API-V3.md:72,103,121`、`docs/CONTRACT-V3.md:83-95`、`impl/fsx_v3_module.c:1282-1360,1493-1753`。

短按 BACK 的退出宽限为 `200` 个 `10 ms` tick，约 `2 s`。App 必须在该宽限内停止工作、释放资源并返回。若长按 BACK 时平台 heartbeat 不前进，平台走重启恢复路径。App 返回后，平台逐个等待后台任务，每个任务的 join 上限为 `5,000 ms`；这是逐任务清理上限，不是额外的共享 `5 s` BACK 宽限。禁止阻塞式长计算、无界文件操作和不让出处理器的循环。来源：`docs/CONTRACT-V3.md:145-169`、`docs/API-V3.md:105-107`、`impl/fsx.c:829-856,2053-2057,4441-4450`、`impl/fsx_v3_module.c:3329-3369`。

## API 能力边界与资源表

下表中的容量、周期和门控来自头文件或实现，不等于实测吞吐率或设备可用性。能力位表示平台声明和运行时门控；调用前仍须检查表版本、函数指针和实时能力。来源：`impl/fsx_v3_format.h:46-81`、`impl/fsx_v3_module.c:193-234,3108-3132`、`docs/CONTRACT-V3.md:4-7`。

| API | 能做什么；不能做什么 | 静态容量、速率及测量状态 | 能力位与 ROM / 回调依赖；来源 |
|---|---|---|---|
| `gfx` | 画图、文字、截图、取得离屏画布或 backbuffer、呈现部分行。不能在 canvas 不可用时使用空指针；绘图地址没有统一应用内存白名单校验。 | 屏幕 `800×480`；canvas 仅在 App 代码+BSS 不超过 `18,432 B` 时可用。无绘制速率或呈现时延保证。 | bit 0 `GFX`、bit 7 `SCREENSHOT`。截图依赖 host callback。`sdk/include/fsx_v3_api.h:86-114`、`impl/fsx_v3_module.c:1888-1913,3029-3044`、`docs/CONTRACT-V3.md:21-26`。 |
| `fs` | 文件读写、定位、目录遍历、建删、改名与 `stat`。不提供卷剩余空间查询，不保护 `UI/`、`SWAP.BIN` 等系统路径；`rename` 的原子替换语义未定义。 | 同时最多打开 `2` 个文件、`4` 个目录。同步 I/O 延迟和吞吐率没有上限保证。路径归一至 `I:\FTX-1\APP`。 | bit 1 `FS`；SD 挂载和 FAT 服务须可用，底层 FAT 操作有签名检查。`sdk/include/fsx_v3_api.h:116-134`、`impl/fsx_v3_module.c:386-501,513-577,682-707`、`impl/fsx.c:2295-2342`、`docs/CONTRACT-V3.md:76-81,189-195`。 |
| `input` | 触摸、按键和事件、旋钮、BACK 模式、透传、触摸诊断及提示音。电源键与长按 BACK 保留给平台；提示音要求 MAIN 链路就绪。 | 按键事件环 `16` 项；无采样率或轮询延迟保证。 | bit 2 `INPUT`、bit 8 `ENCODER_EXCLUSIVE`。按键行为经平台 hook 管理。`impl/fsx_v3_module.c:1980-2013,3063-3074`、`impl/fsx.c:192,262-272,623-644`、`docs/CONTRACT-V3.md:197-202`。 |
| `time` | PMCCNTR、uptime tick、让出处理器、时区索引和 RTC BCD 接口。`rtc_bcd()` 当前返回 `0` 且不写输出，不能作为有效时间。 | uptime tick `10 ms`；计时精度和延时上限未保证。 | bit 3 `TIME`；绑定平台 legacy 服务函数。`impl/fsx_v3_module.c:3076-3082`、`impl/fsx.c:2065-2083`、`docs/CONTRACT-V3.md:170-175,203-209`。 |
| `utc` | 单调毫秒/微秒计时、UTC 同步查询和校时。无设备侧精度或同步质量保证。 | 原厂 RTC 轮询节流约 `1 Hz` 是静态实现描述，不是本任务测量。 | 使用 bit 3 `TIME`；依赖 TX host-ops 服务，缺少服务时 `utc.version=0`。`impl/fsx_v3_module.c:2935-2962,3177-3182`、`impl/fsx_tx.c:23-30,194-213,221-260,302-342`。 |
| `mem` | 查询区域、租约和释放内存、池分配及查询可用量。不得租用代码区或当前活动 backbuffer；池分配与租约之间没有完整交叉重叠检查。 | App 代码+BSS 上限 `786,432 B`；运行时模块槽 `96 KiB`。5 个池合计 `2,318,644 B`，随 SWAP、动画和显示状态变化。FB2 lease 池 `626,560 B`；最多 `16` 个租约。 | bit 4 `MEM`；区域由 `regions()` 返回，不能写死动态可用量。`impl/fsx_v3_module.c:1092-1241,1888-1902,2015-2018`、`impl/fsx.c:1629-1687,2470-2533`、`docs/CONTRACT-V3.md:15-56,97-108,211-216`。 |
| `rtos` | 创建、停止、等待 worker；使用信号量和事件标志。任务入口属于应用镜像、栈生命周期及栈间隔由调用方负责。 | 最多 `4` 个任务；栈至少 `2,048 B`、`8` 字节对齐；信号量和事件标志各 `4` 槽；平台退出时每个任务 join 最多 `5,000 ms`。 | bit 5 `RTOS_TASKS`、bit 19 `RTOS_SYNC`。依赖 NORTi ROM 入口及函数序言检查；检查失败会关闭能力。汇编 hook 保存/恢复 `d0–d31` 与 `fpscr`。`impl/fsx_v3_module.c:18-31,266-298,1282-1360,1493-1753,3250-3312`、`impl/hooks.S:601-686`。 |
| `dsp` | 当前没有可调用 DSP 操作，只有保留表。不得调用 reserved 槽或据此推断有 DSP 服务。 | 无服务或速率；运行时 `dsp.version=0`。 | bit 9 `DSP` 虽有定义，但不在支持能力集合中。`impl/fsx_v3_format.h:46-81`、`impl/fsx_v3_module.c:3108-3110`、`sdk/include/fsx_v3_api.h:198-202`、`docs/CONTRACT-V3.md:224-230`。 |
| `audio` | RX 音频采集及连续 PCM 环读取；不是发射接口。调用方须在释放缓冲区前停止采集。 | 支持 `8,000`、`12,000`、`16,000 Hz`；RX 环 `8` 槽、每槽最多 `2,000` 样本，内部以 `16,000 Hz` 数据降采样。Tap 位于 RX AF 路径；是否为 DSP 处理后的 AF 属推断，因为源码没有标出 DSP 节点。实际采样率、频响、丢样和延迟未实测。 | bit 10 `AUDIO` 用于 legacy 采集，bit 16 `AUDIO_RING` 用于连续环。Tap 调用原厂 `0x604450B4`；缓冲区地址有效性由 App 保证。`impl/fsx_v3_module.c:2126-2263,3108-3120`、`impl/fsx_tx.h:101-142`、`impl/hooks.S:478-504`。（I，tap 信号位置待实测） |
| `scope` | 启停 RSPI2 频谱采集、读取帧和流状态。只能读取环内帧；不保证帧率，硬件时序和显示负载需 HIL。 | 每帧 `800` bins、`828 B`；环 `4` 槽，队列满时记丢帧；帧率待测。 | bit 17 `SCOPE`；host-ops callback `0x60461394` 需通过签名检查。`impl/fsx_v3_module.c:2494-2537,3184-3189`、`impl/fsx_tx.c:558-559,915-938,1323-1349`、`impl/hooks.S:577-598`。 |
| `radio` | 读取状态；开放时设置频率、模式、滤波、功率和异频。`get_live_state()` 必须按 `valid_mask` 判字段有效。核心来源组为 cache、活动 VFO、频率、模式、S-meter 和 TX 状态；host telemetry 可再标记 TX power、ALC、SWR、CW WPM、VDD、呼号字段、TX frequency 和 SPA 有效。 | CAT RPC 最多 `55` 个 ASCII 字符；控制响应时延无保证。`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_*` 等没有有效来源，当前为 `0`，不得当作实读值。 | bit 11 `RADIO_READ`、bit 12 `RADIO_CONTROL`、bit 18 `CAT_RPC`；控制与 RPC 受 MAIN E8/F8 链路门控。CAT RPC 只拦截 `PB`，其余合法 CAT 命令可能修改设置或 EEPROM。`sdk/include/fsx_v3_api.h:285-322`、`impl/fsx_v3_module.c:2287-2492,2365-2388,2539-2653,3122-3132`、`impl/fsx_tx.c:558-589,954-1034`、`docs/CONTRACT-V3.md:238-244,323-325`。 |
| `tx` | 受控音频发射租约、PCM 写入、CW、SWR scan 和故障状态。不是任意 DMA 发射接口；须满足能力位、MAIN 链路、租约与状态机条件。 | TX 环 `8` 帧、每帧 `800` 样本；单次租约默认及上限 `30,000 ms`；心跳 `400 ms`；状态回读中断 `1,500 ms` 触发故障。SWR 参数为静态保护阈值，不是现场测量。 | bit 13 `TX`、bit 14 `CW`、bit 15 `SWR_SCAN`；受 MAIN E8/F8 链路门控。使用 ROM 状态回读、DMA 与签名检查 hook。实机链路尚未验证。`impl/fsx_v3_module.c:2655-2787,2799-2932,3156-3175`、`impl/fsx_tx.h:101-119`、`impl/fsx_tx.c:632-696,788-910,1291-1295`、`impl/hooks.S:507-519,543-554`、`docs/CONTRACT-V3.md:305-311`。 |
| `sys` | 查询语言和平台版本、退出状态、VFP、消息计数、canary、内存诊断及文件错误。诊断标志不提供地址空间隔离。 | 实时查询延迟未定义；canary 只覆盖有限栈和池区域。 | bit 6 `SYS`。`sys` 服务由模块绑定；`impl/fsx_v3_module.c:3134-3154`、`impl/fsx.c:1605-1627,2436-2468`、`docs/CONTRACT-V3.md:58-63,245-251`。 |

### 内存、文件与实测边界

应用映像固定放在 B0，代码+BSS 上限 `786,432 B`；不要把电台 NORTi 主堆当作 App 私有堆预算。当前 contract 列出 5 个可租内存区，总量 `2,318,644 B`；可用量会随 SWAP、动画和显示状态变化。FB2 池可租 `626,560 B`，其中尾部为音频 DMA 保留区，另有截图恢复区。租约最多 `16` 个；实现不完整检查 pool allocation 与 lease 的交叉重叠，调用方应避免重复占用。来源：`docs/CONTRACT-V3.md:15-56,97-108`、`impl/fsx_v3_module.c:1092-1241`、`impl/fsx.c:1629-1687,2470-2533`。

文件系统同时最多打开 `2` 个文件和 `4` 个目录；应用路径从 `I:\FTX-1\APP` 解析。API 没有 SD 卷剩余空间查询。`rename` 支持同目录或跨目录移动，但源码没有承诺原子替换语义；不要把它当作事务或覆盖保护。不得写入 `UI/`、`SWAP.BIN`、`BUILD.ID`、`FSX.LOG` 或固件 SFL。来源：`sdk/include/fsx_v3_api.h:116-134`、`impl/fsx_v3_module.c:386-501,513-577,682-707`、`impl/fsx.c:2295-2342`。

源码中的 buffer 大小、计时阈值和能力位不构成实测速率保证。音频 DMA 样率与频响、scope 帧率、持续 SD 写入、CAT 响应时延和 TX 行为均待实机验证。来源：`docs/CONTRACT-V3.md:308-311,376-377`。

## 显示、字体与中英文

`canvas_acquire()` 返回 B0 离屏画布；`present(y, height)` 将画布选定行复制到 backbuffer 并呈现。直接绘制或 blit 到 backbuffer 后只调用 present，不会再从离屏画布覆盖它。背缓冲取自 API；不得假定地址常量或写入当前可见前缓冲。来源：`docs/API-V3.md:67`、`sdk/include/fsx_v3_api.h:86-114`、`docs/CONTRACT-V3.md:21-33`。

为减少闪烁，只在状态变化时重绘，尽量用局部 `present(y, height)`，控制刷新频率，并在不可见的画布或 backbuffer 中完成一帧后再呈现；不要先清除当前可见缓冲。需支持中英文时，提供中英文名称、摘要和 UI 文案，通过 `sys.lang()` 选择语言；平台语言选择元数据和 `ctx.language`，不会自动翻译 App 文本。SDK 包要求双语语言位图 `3`；图标可以不提供。系统查字先查补充字库，再查 `FONT.FXF`；两者都有效但均无字形时会画码点方框。字库 I/O 不可用时，非 ASCII 字符可能只推进字宽，不能据此确认字形已显示。补充字库上限为 `12,288 B` 并校验 CRC。CONTRACT 对无效系统字库描述的占位回退比实现更广；实现只有在存在有效字体源但缺少字形时画方框，无有效字体源时会跳过非 ASCII 绘制。字体缺失回退契约仍待维护者核对。来源：`docs/API-V3.md:38-48,67`、`docs/CONTRACT-V3.md:268-272`、`sdk/template/main.c:12-25`、`sdk/tools/fsx_v3_pack.py:66-85`、`impl/fsx_shell.c:800-814,858-866,1659-1669`、`impl/fsx_v3_font.c:129,726-773,929-950,974-1017,1020-1085`。

**实例（DMRPROBE，2026-12 实机闪烁）：** App 启动时只取了一次 `gfx.backbuffer()` 地址并一直沿用。每次 `present` 后前后缓冲互换，之后的绘制实际落在正在显示的缓冲上；再加上每 250 ms 整屏重绘一次，屏幕剧烈闪烁。正确做法：每帧重新调用 `gfx.backbuffer()` 取非显示缓冲，整帧画完再 `present`；需要增量更新时，present 后用 `blit_rect` 把已呈现的内容同步到新的后缓冲。只在状态变化时重绘，定时刷新不超过 1 Hz，两次 present 至少间隔 200 ms，进度条只局部 present。测试时在 Unicorn 装载测试中记录每次绘制的目标地址和 present 时间，断言绘制目标不是当前前缓冲，并给 present 间隔和整屏绘制次数设上限。证据等级：A（维护者离线复现与变异测试），修复后的实机复测待完成。

## 禁止事项

- 不调用任何标记为 `reserved` 的槽，不直接访问硬件寄存器或原厂内存。
- 不写 DSP、NVM 或 EEPROM；不通过 CAT 更改设置而不告知用户。
- 不长时间占用 CPU；所有长期计算和 I/O 都要有界并周期让出。
- 不把呼号或用户 ID 样本写入公开仓库。

这些条目属于 App 对平台资源的使用边界；相关公开接口和保留槽见 `sdk/include/fsx_v3_api.h:86-114,116-134,198-202`。

## 测试与 HIL

### 离线测试

- **策略扫描：** 检查禁止符号、能力声明和保留槽引用，并拒绝直接硬件访问或不允许的写操作。建议将扫描作为独立宿主检查步骤。
- **宿主仿真：** 使用 host API shim 替换 gfx/fs/input/audio 服务，覆盖正常路径、资源边界、失败注入和退出清理。
- **Unicorn 装载：** 将 FXV3 包装入 DISPLAY 平台模型，检查 magic、ABI、语言位图、入口、退出、错误路径和绘制呈现结果。来源：`docs/API-V3.md:9-22,38-48`。

上述三类方法是建议的应用级验证结构；每个 App 应随源码提供相应测试。平台完整管线与变异门禁见 [`TESTING.md`](TESTING.md)。来源：`docs/API-V3.md:9-22,38-48`、`docs/TESTING.md:20-37,60-75`。

### HIL 检查清单

- 确认包的 ABI、版本、语言和能力声明与实际平台一致；分别启动中文和英文 UI。
- 检查触摸、按键、旋钮和退出；短按 BACK 后确认 App 在约 `2 s` 内完成清理并返回。
- 在目标页面检查绘制、局部呈现、双缓冲、字体覆盖和退出后的原厂画面；用截图或逐层对比记录闪烁与残影。
- 检查文件打开上限、路径、关闭和失败处理；不能用 API 查询卷剩余空间。
- 对 audio、scope、radio 等能力逐项确认实际链路、时间戳、丢样和状态字段有效位；离线仿真不能替代实机测量。
- TX 功能必须单独评审，默认关闭；只有经过明确的设备检查流程后才测试租约、状态回读和故障停发。

测试层级和离线 / 实机证据口径见 `docs/TESTING.md:60-75`、`docs/CONTRACT-V3.md:4-7,308-311,376-377`。本指南不声称当前所有 API 都已 HIL 验证。

## 兼容性

App 与模块 ABI 为 `0x0301`。加载器要求 ABI 精确匹配，并拒绝高于当前平台版本的 `min_platform_version`。App 应按需检查 context 与每张 API 子表的 `struct_size`、`version`、可选函数指针，以及 `ctx->capabilities`；将链路能力设为可选时，运行时探测后应安全降级。平台在 ABI 与结构兼容时可更新而不要求 App 重编，但不得调用未知尾部或 `reserved` 槽。来源：`RELEASE-NOTES.md:2-4`、`docs/API-V3.md:6-8,32,81-100`、`impl/fsx_v3_module.c:193-234`、`sdk/include/fsx_v3_api.h:466-495`。

`min_platform_version` 应声明 App 实际依赖的最低平台版本。当前加载器只拒绝高于运行平台版本的声明；ABI 仍须精确匹配。依赖 FSX v3.1.6 平台能力的 App 应声明 `0x00030106`；较低值只有在对应 API 组合经过兼容测试后才使用。来源：`impl/fsx_v3_module.c:217-218`、`sdk/include/fsx_v3_api.h:6-9`。

## 进一步阅读

- [`DEVELOPER-GUIDE.md`](DEVELOPER-GUIDE.md)：仓库入口、接口与验证文档分工。
- [`API-V3.md`](API-V3.md) 与 [`API-REFERENCE.md`](API-REFERENCE.md)：API 表与函数细节。
- [`CONTRACT-V3.md`](CONTRACT-V3.md)：结构、容量和未完成实测边界。
- [`TESTING.md`](TESTING.md)：平台完整管线和变异测试。
- [`CONTRIBUTING.md`](../CONTRIBUTING.md)：接口、App 和发布贡献流程。
