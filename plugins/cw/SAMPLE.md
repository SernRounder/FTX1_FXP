# CW Skimmer 源码示例

CW Skimmer 演示 FXP v2.0 插件怎样读取 PCM、在后台译码、刷新瀑布和译码卡片，并按电台模式选择硬件键控或 SSB/DATA 音频发报。

| 文件 | 阅读入口 |
| --- | --- |
| `manifest.json`、`build.json` | 启动器清单、源文件与编译参数 |
| `cw_skimmer_app.c`、`cw_app.h` | 插件入口、任务与内存池、RX/TX 状态、配置及日志 |
| `cw_ui.c` | 瀑布、译码卡片、软键盘及触摸输入 |
| `cw_skimmer.c`、`cw_skimmer.h` | CW 解码核心 |
| `cw_skimmer_tables.h`、`gen_cw_skimmer_tables.py` | 已生成的解码表及生成器 |

## 构建

安装 FXP 项目 README 列出的 Python 构建依赖和 Zig。在 FXP 项目根目录运行。

```sh
python -B build_fxp_plugin.py release/samples/cw -o build/cw-sample/CW.FXP
python -B tools/fxp_pack.py inspect build/cw-sample/CW.FXP
```

将构建好的 `CW.FXP` 复制到 SD 卡的 `FTX-1/PLUGINS/`，从电台的 `FUNC → PLUGINS → CW Skimmer` 打开。插件开发接口见项目根目录的 `docs/DEVELOPMENT.md`。

发布脚本从项目根目录的 `plugins/cw/` 复制本示例。维护正式插件时，在 `plugins/cw/` 修改源码，再重新生成发布目录。
