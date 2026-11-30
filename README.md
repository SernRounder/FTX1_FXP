# FXP — Yaesu FTX-1 插件平台（v2.0）

**FXP**（FTX-1 eXtension Platform）为 Yaesu FTX-1 提供插件系统。刷入配对的 DISPLAY（RZ/A1H）与 MAIN（RX651）后，通过 SD 卡上的 `.FXP` 安装和更新兼容插件。

本目录包含 FXP **v2.0**（Trusted Single-Plugin Exokernel）的平台固件源码、插件 SDK、构建脚本、离线测试、CW 与 FT8 / FT4 / JS8 收发插件、SWR 扫描插件及参考示例。本地 `release/` 还保留已构建的可刷写固件。

**English** — FXP is a plugin platform for the Yaesu FTX-1 transceiver. After pairing the patched DISPLAY and MAIN firmware, install and update plugins as `.FXP` files on the SD card. The v2.0 sources, SDK, offline tests, CW and FT8 / FT4 / JS8 modems, the SWR scanner and the Spectrum example are included here. The local handoff also includes built firmware. The documentation is written in Chinese.

> **📢 平台合并中（2026-11-30）**：FXP 正在与 BI7KGD 的 FSX 插件平台合并为统一的 FTX-1 插件平台。后续版本会有较大改动，包括插件格式、SDK 接口、内存布局与入口方式，本仓库现有的 v2.0 接口不保证向后兼容。
>
> **Platform merge in progress (2026-11-30):** FXP is being merged with BI7KGD's FSX plugin platform into a unified FTX-1 plugin platform. Upcoming updates will bring major changes, including the plugin format, SDK interface, memory layout and entry method. The current v2.0 interface is not guaranteed to stay backward compatible.

---

## ⚠️ 刷机前必读

- **这是非官方固件，与 Yaesu 无关。** 刷写修改过的固件有变砖风险，并可能影响保修。
- **固件更新需要显示和触摸确认。** 正常应用卡在开机画面时可尝试三键恢复。若三键更新界面也黑屏或触摸无法确认，则需要硬件恢复。
- **先做备份。** 保留电台设置，以及原厂 `FTX-1_DISPLAY_V0110.SFL` 与 `FTX-1_MAIN_V0113.SFL`。先按[恢复说明](release/README.md#恢复)进入三键 `FIRMWARE UPDATE` 列表确认入口可用。
- `-uv-wide-usa-mars` 版 MAIN 扩大了发射频率范围，使用时自行遵守当地法规。

## 功能一览

| 组成 | 内容 |
|---|---|
| DISPLAY 固件（Exokernel） | 进入插件时接管屏幕：L5 真双缓冲、弹性代码槽（64–384 KiB）、空闲内存裸区移交、自建任务（最多 4 个，插件自备栈）、无锁 UTC 时间、音频 DMA 环、薄封装 FatFs 与电台控制；退出后原厂 UI 无损恢复 |
| MAIN 固件 | `FUNC` 菜单 `PLUGINS` 入口、`0xE8` 链路命令处理、发射租约与 PA 保护（仅在 TX / CW 发射态监控心跳）、硬件 CW 与 SWR 扫频通道、扩展遥测 |
| 插件 SDK | 单一线性入口 `plugin_main(k)`，静态库 + 头文件 + 链接脚本，`tools/fxp_pack.py` 生成 `.FXP` |
| CW 插件 | 0–3 kHz 多通道 CW 接收解码（瀑布图 + 4 路译码卡片）、软键盘发报、硬件 CW / 音频两种发射路径 |
| 数字模式收发插件 | FT8、FT4 和 JS8 Normal 共用 `FT8.FXP`，支持接收译码、定时发射与时隙选择。 [安装与构建](plugins/ft8/README.md) |
| SWR 扫描插件 | 四档跨度、101 点扫频、最低点调谐和 CSV 导出。 [安装与构建](plugins/swr_scan/README.md) |
| 参考示例 | `SPECTRUM.FXP`：最小可用的后台 DSP 任务 + 双缓冲直绘 + 发射测试 |
| 工具链 | 自包含构建脚本（DISPLAY / MAIN / SDK / 插件 / 发布），产物可逐字节复现；离线测试套件 |

完整列表见 [docs/FEATURES.md](docs/FEATURES.md)。

## 目录结构

```
firmware/            DISPLAY 与 MAIN 平台固件源码（C + 汇编钩子 + 链接脚本）
include/             插件 SDK 头文件（fxp_sdk.h / fxp_types.h / fxp_input.h / fxp_manifest.h）
sdk_rt/              插件运行时：freestanding libc / math（libfxp_sdk_rt.a）
sdk_lib/             TLSF 内存分配器（libfxp_tlsf.a）
host/  dsp/          DISPLAY 侧绘图、字库与 NEON DSP 原语
ld/fxp_plugin.ld     插件链接脚本（0x60100000，最大 384 KiB）
plugins/cw/          CW Skimmer 收发插件（含解码引擎与表生成器）
plugins/ft8/         FT8、FT4 和 JS8 Normal 收发插件及字典生成器
plugins/swr_scan/    SWR 扫频插件
examples/            spectrum_modem：参考示例插件
tools/               .FXP 打包器、SFL 编解码（decode_sfl）、SFL 容器层、sq9pd 补丁数据
tests/               离线测试与主机模拟器
docs/                架构规范、功能列表、开发约定
stock/               放原厂固件（不入库），见 stock/README.md
release/             本地预编译固件、插件二进制、SDK、CW 源码示例及校验值
build_fxp_*.py       构建脚本；run_tests.py 跑全部离线测试
```

## 使用（刷机）

见 [release/README.md](release/README.md)：文件清单、校验、刷写步骤、插件安装与恢复方法。

## 从源码构建

**依赖**

| 工具 | 版本 | 说明 |
|---|---|---|
| Python | 3.11（已验证） | `python -m pip install -r requirements.txt`。依赖版本同时覆盖构建与离线测试 |
| Zig | 0.14.1 | 交叉编译 Cortex-A9 固件与插件。逐字节重建使用此版本 |
| GNU-RX | 13.2.0（`rx-elf-gcc`） | 只在构建 MAIN 固件时需要 |

工具链依次从环境变量、目录内的工具包和 `PATH` 查找。令 `FXP_ZIG` 指向 Zig 可执行文件，令 `FXP_RX_TOOLCHAIN` 指向含 `rx-elf-gcc`、`rx-elf-as` 和 `rx-elf-ld` 的 `bin`。也可分别解压到 `tools/zig/` 和 `tools/rx-toolchain/`。 [Zig 下载](https://ziglang.org/download/#release-0.14.1) · [GCC for RX 13.2.0](https://github.com/ckormanyos/gcc-rx-elf/releases/tag/v13.2.0)

**原厂固件**放在 `stock/`，文件来源和校验值见 [stock/README.md](stock/README.md)。构建器会在提供可选扩频底包时构建额外 MAIN。下列命令只重建标准基线。

```bash
python -m pip install -r requirements.txt
python -B build_fxp_release.py --no-mars
python -B run_tests.py                # 离线测试
```

发布脚本将选中的产物写入目标目录。需要一份仅包含本次输出的目录时，把 `--release-dir` 指向新目录。

只构建插件不需要原厂固件，也不需要 GNU-RX：

```bash
python -B build_fxp_plugin.py plugins/cw                # -> build/plugins/cw/CW.FXP
python -B plugins/ft8/build_ft8_v2.py                   # -> build/digital/FTX-1/PLUGINS/FT8.FXP
python -B build_fxp_plugin.py plugins/swr_scan -o build/SWR.FXP
python -B build_fxp_plugin.py examples/spectrum_modem -o build/SPECTRUM.FXP
python -B build_fxp_release.py --plugins-only --release-dir build/plugins-release
```

数字模式插件构建时从固定的 JS8Call v3.0.3 版本获取协议表和字典数据。独立构建和整包构建均可用 `--js8-source <源码目录>` 指定本地上游源码。

## 写一个插件

一个插件就是一个目录：`manifest.json`（启动器里显示的信息）、若干 `.c` 文件，可选的 `build.json`。入口只有一行：

```c
#include "fxp_sdk.h"

static int my_main(const struct fxp_v2_ctx *k)
{
    struct fxp_fb_buf fb;
    int running = 1;
    while (running && !k->exit_requested()) {
        k->pump();
        struct fxp_input_event ev;
        while (k->input.poll(&ev)) {
            if (ev.type == FXP_IN_KEY && ev.code == FXP_KEY_BACK &&
                ev.action == FXP_KEY_PRESS) {
                running = 0;
                break;
            }
        }
        if (running && k->gfx.acquire_back(&fb, 1) == 0) {
            k->gfx.fill_rect(&fb.surf, 0, 0, FXP_SCREEN_W, FXP_SCREEN_H, FXP_COL_BG);
            k->gfx.present();
        }
        k->rtos.delay_ms(16);
    }
    return 0; /* 交还给平台，通常返回插件启动器 */
}

FXP_DECLARE_PLUGIN(my_main);
```

- 最小完整示例（后台 DSP 任务、瀑布图、发射测试、SD 读写）：[examples/spectrum_modem/spectrum_modem.c](examples/spectrum_modem/spectrum_modem.c)
- 完整的收发示例包含双任务、内存池、软键盘和两种发射路径，随发布目录提供。 [CW 源码示例](release/samples/cw/README.md)
- 约定、API 说明与注意事项：[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)；架构设计：[docs/FXP_V2_0_DESIGN.md](docs/FXP_V2_0_DESIGN.md)

## 验证状态（截至 2026-11-30）

| 项目 | 离线验证 | 实机 |
|---|---|---|
| 构建可复现 | 本仓库源码重建出的固件、插件与静态库，与研究树原构建逐字节一致 | — |
| DISPLAY / MAIN 固件 | 模拟器全流程、Unicorn 下的发射租约与 DMA 故障路径、MAIN 钩子布局与镜像完整性 | 既有记录显示曾启动并运行 CW.FXP |
| CW 解码引擎 | 合成音频：单台 / 多台 / −9 dB 弱信号 / 衰落 / 500 Hz 窄带 / 8 通道上限 | 可解码 |
| CW 音频发报（USB/LSB/DATA） | 无自动化覆盖 | 维护者已实机确认 SSB 音频发报正常，DATA 模式待验证 |
| CW 硬件文本发报（CW-U/CW-L 路径） | MAIN 播放命令改为 `KY01;`，两份 SFL 通过离线校验 | 待实机验证 |
| FT8 / FT4 / JS8 Normal | Windows 模拟器中的收发、时隙和界面回归 | 待验证 |
| SWR 扫描 | 虚拟机中的扫频、最低点调谐、CSV 导出和退出 | 射频扫频待验证 |
| SPECTRUM 参考插件 | 模拟器全流程 | 无实机记录 |

Windows 上运行 `python -B run_tests.py` 已通过主机模拟器、CW 解码引擎、Unicorn 发射路径和 MAIN 构建检查。MAIN 用例需要 [固件输入与工具链](docs/DEVELOPMENT.md#验证改动)。未提供 `--wav-dir` 时，CW 测试使用合成音频。

## 已知问题

- **CW.FXP 实机卡死。** 实机上"接收 → 发射 → 接收"一段时间后出现过卡死并重启，根因未定位（2026-11-28 报告）。离线仿真与模拟器中无法复现。
- **NEON 寄存器不跨任务保存。** 原厂 NORTi 内核切换任务时不保存 `d0–d31`；高优先级任务里的绘图 / DSP 调用会破坏被抢占任务浮点计算的中间值。详见开发约定。
- **主机模拟器只支持 Windows**（`tests/sim_harness.c` 依赖 Win32 API）。
- **CW 解码引擎以 `-O2` 关闭告警编译**（`build.json` 里 `warnings: false`），未按 `-Wall -Wextra -Werror` 清理。

## 许可证与第三方

本仓库的平台自有源码、SDK、构建与测试工具、文档按 [MIT 许可证](LICENSE) 发布。

- **插件不受平台许可约束。** 运行在本平台上的插件，包括第三方开发、由他人引入或单独分发的插件，由各自作者自行选择许可证；使用平台 SDK 头文件、运行时库和链接脚本构建插件，不要求插件采用 MIT 或公开源码。
- **本仓库新增的 SWR 和 FT8 / FT4 / JS8 插件自有源码采用 [MIT 许可证](LICENSE)。**
- **第三方组件保留各自许可。** 来源和授权状态见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)（如 `tools/decode_sfl.py` 为 Unlicense）。
- **原厂固件不在 MIT 授权范围内。** `.SFL` 固件镜像含 Yaesu Musen Co., Ltd. 的原厂代码，MIT 只涵盖其中本项目自有的部分。

**License (English):** The platform's own source code, SDK, build and test tools, and documentation are released under the [MIT License](LICENSE). Plugins are not bound by the platform license: each plugin author chooses their own license. Third-party components keep their original licenses (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). Yaesu firmware code contained in `.SFL` images is not covered by the MIT License.
