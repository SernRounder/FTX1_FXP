# FXP v2.0 FT8 / FT4 / JS8

将构建输出的 `FTX-1` 目录合并到已运行 FXP v2.0 的 SD 卡根目录。主界面通过 **FUNC → PLUGINS → FT8 / FT4 / JS8** 启动，点击顶部按钮切换模式。进入 **BAND/SYNC** 选择当前模式的频率预设。切换模式时保留当前 VFO，重新打开插件先进入 FT8。

## 收发

- **FT8** 使用 15 秒时隙，提供接收译码、瀑布图、频率与时隙选择、通联模板发射和 ADIF 日志。
- **FT4** 使用 7.5 秒时隙。A 对应每分钟 00、15、30、45 秒，B 对应 07.5、22.5、37.5、52.5 秒。**TX MSG** 可选择 CQ、通联模板和自由文本，**TX NEXT** 排入所选时隙。
- **JS8** 使用 JS8Call Normal 15 秒时隙。打开 **TX MSG → EDIT TEXT**，输入至多 32 个键盘字符，再按 **TX NEXT**。长度超过一帧时，后续帧在连续时隙发送。接收列表按帧显示，点击一行可查看该帧完整文本。
- **HALT TX** 取消排队或停止本次发射。更换模式或频段前须结束当前发射。
- JS8 压缩文本通过 `FTX-1/PLUGINS/DATA/ft8/JSC/` 中的字典译码。界面支持手动文本收发，接收时显示常见 CQ、心跳及定向帧。JS8Call 的其他速率、自动应答、收件箱、转发和接收端多帧拼接未实现。字典中的非 ASCII 字符显示为 `?`。

## 构建和验证

在仓库根目录安装 [构建依赖](../../README.md#从源码构建)，然后生成可复制到 SD 卡的目录。

```sh
python -B plugins/ft8/build_ft8_v2.py --sd-root build/digital
```

构建脚本下载并校验固定版本的 JS8Call v3.0.3 协议表与字典源码。已有该版本的源码时，可传入 `--js8-source <源码目录>` 离线构建。也可用 `build_fxp_release.py --plugins-only` 一次生成所有插件和字典。

在 Windows 上运行以下测试验证接收、发射、界面和时隙。FT8 测试使用 [WSJT-X 的样本录音](https://sourceforge.net/projects/wsjt/files/samples/FT8/)。

```sh
python -B tests/test_ft8_fxp.py --fxp build/digital/FTX-1/PLUGINS/FT8.FXP --wav /path/to/210703_133430.wav
python -B tests/test_ft4_js8_fxp.py
```

FT4 和 JS8 测试支持 `--js8-source`、`--wsjtx` 和 `--js8call`，可加入上游录音与两个参考解码器进行互通验证。

插件自有源码采用 [MIT 许可证](../../LICENSE)。构建时生成的 JS8 协议表和字典沿用上游许可，字典目录附上游许可证和源代码位置。 [FT4 与 FT8 协议](https://wsjt.sourceforge.io/FT4_FT8_QEX.pdf) · [第三方声明](../../THIRD_PARTY_NOTICES.md)
