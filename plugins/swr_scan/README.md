# FXP v2.0 SWR Scanner

将 `SWR.FXP` 放入运行 FXP v2.0 的电台 SD 卡的 `FTX-1/PLUGINS/`，从 **FUNC → PLUGINS → SWR Scanner** 启动。插件通过 FXP 的电台接口调用配套 MAIN 和 DISPLAY 固件的扫频功能。

- 用 **SPAN** 选择 50 kHz、100 kHz、500 kHz 或 1 MHz 的跨度。按 **SCAN** 扫描 101 个频点，按 **STOP** 或物理 **BACK** 停止。
- 触摸曲线或转动 MAIN、SUB 旋钮移动光标。**TUNE MIN** 将 VFO A 调到已测得的最低 SWR 频点。
- **SAVE CSV** 将频率与 SWR 写入 `FTX-1/PLUGINS/DATA/swrscan/`。相同中心频率的后续导出使用编号后缀。

从仓库根目录构建并校验插件。

```sh
python -B build_fxp_plugin.py plugins/swr_scan -o build/SWR.FXP
python -B tools/fxp_pack.py inspect build/SWR.FXP
```

模拟器已验证插件启动、扫频、最低点调谐、CSV 和退出。实机射频扫频待验证。

插件源码采用 [MIT 许可证](../../LICENSE)。
