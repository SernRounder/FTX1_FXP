# CW Skimmer（CW.FXP）

CW Skimmer 是 FXP v2.0 的主要示例插件，包含多通道 CW 接收译码、发报文本编辑与音频发射。运行在配对的 FXP DISPLAY V01-10 和 MAIN V01-13 上。

## 安装与接收

将 [CW.FXP](../../release/sd/FTX-1/PLUGINS/CW.FXP) 放到 SD 卡的 `FTX-1/PLUGINS/`。从 `FUNC → PLUGINS → CW Skimmer` 打开，详见 [安装说明](../../release/README.md#安装和运行插件)。

- 左侧是 0–3 kHz 瀑布和实时频谱，右侧最多显示 4 张译码卡片。引擎最多同时跟踪 8 路。
- 点瀑布选择首选频率，附近已有通道时吸附。点卡片选中译码通道，`QSY` 可按当前模式与选中音频偏移调整 VFO。
- 点增益切换 `AUTO`、`+6dB`、`+12dB` 或 `−6dB`。`HOLD` / `RESUME` 冻结或继续显示，`CLEAR` 清空译码。
- `SAVE TXT` 将译码追加到 `FTX-1/PLUGINS/DATA/cwskim/cw_log.txt`。配置保存在同目录的 `config.bin`，正常退出时保存。

## 发报

点底部发射文本区打开软键盘，最多输入 44 个字符。可用 `CQ`、`599`、`73` 等快捷宏。键速可选 12、15、18、20、24 或 28 WPM，音调可设为 300–2700 Hz，也可跟随选中的通道。

| 电台模式 | 当前行为 |
| --- | --- |
| USB / LSB / DATA-U / DATA-L | `SEND` 生成 16 kHz 的升余弦成形莫尔斯音频，经 FXP 发射环排送。维护者已实机确认 SSB 发报正常，DATA 模式待验证。 |
| CW-U / CW-L | `SEND` 交 MAIN 进行硬件文本键控。MAIN 把报文写入 CW 文本内存 1，再用 `KY01;` 播放。修复后的硬件发报待实机验证。 |
| 其它模式或发射受限 | 插件提示不可用。 |

`STOP TX` 可请求中止。按 `BACK` 会先关闭已打开的软键盘。键盘关闭时，发射中按 `BACK` 请求停发，空闲时返回启动器。已有实机报告记录过从接收到发射再回到接收后卡死重启，原因仍待确认。

移植代码时留意，当前插件在高优先级任务内用浮点合成发报音频。原厂调度器的 VFP/NEON 限制见 [任务与 UI 约定](../../docs/DEVELOPMENT.md#任务ui-与时间)，此路径的抢占行为仍待验证。

## 源码与验证

| 文件 | 用途 |
| --- | --- |
| [cw_skimmer.c](cw_skimmer.c) | 解码引擎，包含重采样、FFT、通道跟踪、莫尔斯时序和文本切分 |
| [cw_skimmer_app.c](cw_skimmer_app.c) | 插件入口、两条工作任务、收发状态、配置和文本日志 |
| [cw_ui.c](cw_ui.c) | 瀑布、卡片、软键盘和触摸操作 |
| [gen_cw_skimmer_tables.py](gen_cw_skimmer_tables.py) | 生成解码引擎表，表文件随源码提供 |

在仓库根目录运行。

```sh
python -B build_fxp_plugin.py plugins/cw
python -B tools/fxp_pack.py inspect build/plugins/cw/CW.FXP
python -B plugins/cw/gen_cw_skimmer_tables.py --out build/cw_skimmer_tables.h
python -B run_tests.py --only test_cw_skimmer_host.py
```
