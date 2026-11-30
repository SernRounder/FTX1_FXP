# FXP v2.0 插件开发约定

以 [SDK 头文件](../include/fxp_sdk.h)、[类型定义](../include/fxp_types.h) 和 [容器定义](../include/fxp_manifest.h) 为接口依据。推荐从 [SPECTRUM 示例](../examples/spectrum_modem/README.md) 起步，音频收发和多任务可参考 [CW Skimmer](../plugins/cw/README.md)。

## 目录、构建与打包

- 每个插件一个目录，至少包含 C 源码和 `manifest.json`。清单使用小写唯一 `id`，并填写 `title`、`author`、`version`、`summary`、`category`。类别可选 `modem`、`decoder`、`analyzer`、`logger` 或 `utility`。字符串使用 ASCII，长度见容器头中的字段大小并留一个结尾 NUL。打包器会将非 ASCII 字符替换为 `?`。
- 可选 `build.json` 通过 `sources`、`defines`、`includes` 和 `max_image_bytes` 固定构建配方。源文件可指定 `opt`、`warnings`、`frame_limit`。需要 freestanding libc 头文件和兼容宏的源文件可设置 `libc_shim: true`。默认编译目录内的 `*.c`，采用 `-Oz -Wall -Wextra -Werror`。UI 跑在原厂 root 任务上，保持局部变量小，较大的缓冲区放在插件内存池中。
- 使用 Zig 的 Cortex-A9 Thumb-2 工具链，保留 `-mfloat-abi=softfp`、`-mfpu=neon`、`-mstrict-align` 和 freestanding 构建参数。按需静态链接 SDK runtime 和 TLSF。插件采用 [链接脚本](../ld/fxp_plugin.ld) 生成位于 `0x60100000` 的单个 PT_LOAD，代码和 BSS 合计最多 384 KiB。
- 一个插件只声明一次 `FXP_DECLARE_PLUGIN(my_main);`。入口原型为 `static int my_main(const struct fxp_v2_ctx *k)`。平台使用 `FXP2` 格式版本 3 和 ABI `0x0200`。修改公开 ABI 时同步检查入口表、容器、加载器和测试。

```sh
python -B build_fxp_plugin.py examples/spectrum_modem -o build/SPECTRUM.FXP
python -B tools/fxp_pack.py inspect build/SPECTRUM.FXP
```

已有 ELF 时，使用 `python -B tools/fxp_pack.py pack --elf my.elf --manifest manifest.json -o MY.FXP`。自定义 PNG/BMP 图标用同一命令的 `--icon`，打包器会转换为 24 × 24 的 16 色图标。

## 主循环、内存与退出

1. 枚举至 `k->mem_count`，按 `k->mem[i].flags` 和容量选区。高速 SRAM 可能缺席，主 VRAM 容量取决于弹性代码槽。池、工作栈、队列和大块 DSP 缓冲区都由插件管理。TLSF 可选，跨任务访问同一分配器时由调用方同步。
2. 在 UI 主循环频繁调用 `k->pump()`，处理链路、发射租约和 RTC。用 `k->input.poll()` 取完当前事件，再让出 CPU。耗时 DSP 或 SD 写入适合交给后台任务。
3. 检查 `k->exit_requested()`，并为物理 `BACK` 提供清楚的退出行为。退出前停发或等已提交的发射排空，停 RX 通知，置退出标志并唤醒工作任务。确认 `task_join()` 成功后再释放其栈、同步对象和内存，关闭文件及扫描，归还输入控制，最后从入口返回。

FXP 一次运行一个受信任插件。平台交付可执行内存与电台控制接口给插件，容器 CRC 仅检查数据完整性。只装可信来源的 `.FXP`。

## 任务、UI 与时间

| 优先级 | 用途 |
| --- | --- |
| 4 `FXP_PRIO_AUDIO` | 简短的 PCM 搬运、通知及环形队列处理 |
| 5 `FXP_PRIO_HIGH` | 必要的实时辅助任务 |
| 6 `FXP_PRIO_UI` | `plugin_main(k)` 所在原厂 root 任务 |
| 7 `FXP_PRIO_IO` | SD I/O |
| 8 `FXP_PRIO_BG` | 译码或其它重计算 |

- 最多 4 个自建任务。为每个任务提供独立栈并检查 `task_create()` 失败返回值 `-1`。任务入口和出口的 VFP 包裹覆盖调用边界，原厂调度器不会为每次抢占保存 `d0–d31`。把绘图留在 UI 任务，高优先级音频任务保持整数路径。跨优先级使用 VFP/NEON 时，单独验证任务抢占下的寄存器保存。
- 在 UI 里调用 `gfx.acquire_back(&fb, 1)` 取得后台 RGB565 表面，绘制后调用 `gfx.present()`。每帧重新取后台缓冲。
- `time.get_utc_sync()` 可跨任务调用，读取主循环经 `pump()` 发布的时间快照。SD 路径形如 `I:\FTX-1\PLUGINS\DATA\<id>\config.bin`。

## 音频及电台控制

- RX 先设采样率，再用 `audio.rx_enable(1, flag, bit)` 订阅通知。用 `rx_read()` 的实际返回样本数和起始采样序号识别间断。停 RX 时调用 `audio.rx_enable(0, 0, 0)`。
- TX 先检查 `radio.get_state()`、`audio.tx_available()` 和 `tx_start()`。在容量范围内向 `tx_write()` 提交 PCM，按实际接收样本数推进。全部提交后调用 `tx_end()` 并持续 `pump()`，直到租约结束或进入故障状态。取消和异常使用 `tx_abort()`。实际射频状态以设备反馈和测量为准。
- 切换电台状态时检查返回值。用完 SWR 扫描后调用 `swr_stop()` / `swr_close()`。MAIN 的心跳保护只在 TX 或 CW 发射态生效。CW 发报路径与实机记录见 [CW 使用说明](../plugins/cw/README.md#发报)。

## 验证改动

```sh
python -B run_tests.py
python -B run_tests.py --only test_cw_skimmer_host.py
python -B run_tests.py --only test_fxp_tx.py
```

主机模拟器验证 SPECTRUM 的入口、绘图、任务、音频环与退出，Windows 提供该用例。CW 音频夹具针对解码引擎。Unicorn 用例执行 DISPLAY ELF 中的发射租约和 DMA 故障路径。MAIN 用例需要原厂 MAIN SFL、GNU-RX 及刚构建的 `release/FTX-1_MAIN_V0113.SFL`。改动固件钩子之前确认 [基线与保护区](../stock/README.md)，改动真实收发时另记设备型号、基线、模式、操作序列和实测结果。
