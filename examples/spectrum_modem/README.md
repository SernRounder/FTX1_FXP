# Spectrum & Modem（SPECTRUM.FXP）

这是 FXP v2.0 SDK 的参考示例。它从接收音频计算多个频段的能量并画出瀑布图，包含自备栈的后台 DSP 任务、双缓冲、音频环、输入转发、SD 写入及两秒单音发射测试。主机模拟器用它覆盖插件启动、运行和退出。

在仓库根目录构建和检查。

```sh
python -B build_fxp_plugin.py examples/spectrum_modem -o build/SPECTRUM.FXP
python -B tools/fxp_pack.py inspect build/SPECTRUM.FXP
python -B run_tests.py --only test_fxp_platform.py
```

最后一条模拟器命令需要 Windows。预编译 [SPECTRUM.FXP](../../release/sd/FTX-1/PLUGINS/SPECTRUM.FXP) 可按 [发布说明](../../release/README.md#安装和运行插件) 安装。写新插件时可从 [入口源码](spectrum_modem.c) 和 [开发约定](../../docs/DEVELOPMENT.md) 开始。
