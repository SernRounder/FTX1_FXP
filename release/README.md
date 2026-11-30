# FXP v2.0 发布说明

适用基线为 Yaesu FTX-1 的 DISPLAY V01-10 和 MAIN V01-13。更新前先备份电台设置、存储信道与对应的原厂固件，确认三键更新入口可用。使用稳定的外部供电，在写入期间保持供电和 SD 卡连接。操作界面参见 [Yaesu FTX-1 固件更新手册](https://www.yaesu.com/Files/BB2B47AE-1018-01AF-FAE48FDCB1919193/Firmware_Ver_Up_Manual_ENG_FTX-1_2511-C.pdf?ts=11%2F25%2F2025+4%3A33%3A06+AM)。

## 文件

| 文件                                         | 用途                                                     |
| -------------------------------------------- | -------------------------------------------------------- |
| `FTX-1_DISPLAY_V0110.SFL`                  | DISPLAY 插件加载器和运行平台                             |
| `FTX-1_MAIN_V0113.SFL`                     | 标准基线 MAIN，提供 `PLUGINS` 入口、链路命令和发射保护 |
| `FTX-1_MAIN_V0113-uv-wide-usa-mars.SFL`    | 用独立扩频底包生成的可选 MAIN，按设备地区和操作权限选用  |
| [CW.FXP](sd/FTX-1/PLUGINS/CW.FXP)             | 主要插件。CW 瀑布、译码与发报界面                        |
| [CW 源码示例](samples/cw/README.md)            | 完整插件源码、构建配置和解码表生成器                     |
| [SPECTRUM.FXP](sd/FTX-1/PLUGINS/SPECTRUM.FXP) | 参考示例。频谱、后台 DSP 和音频环                        |
| [sdk/](sdk/)                                  | 插件开发头文件、链接脚本和静态库                         |
| [SHA256SUMS.txt](SHA256SUMS.txt)              | 全量本地构建产物的 SHA-256                               |

从 Git 检出的目录按 [构建说明](../README.md#从源码构建) 本地生成 SFL。校验完整本地输出时，在本目录运行 `sha256sum -c SHA256SUMS.txt`。只有已提交的 SDK 和插件时，可用 `sha256sum --ignore-missing -c SHA256SUMS.txt` 校验现有文件。

在 Windows PowerShell 中可校验完整本地输出。

```powershell
Get-Content -LiteralPath SHA256SUMS.txt | ForEach-Object {
    $expected, $file = $_ -split '  ', 2
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $file -ErrorAction Stop).Hash
    if ($actual -ine $expected) { throw "SHA-256 mismatch: $file" }
    "$file OK"
}
```

## 更新 DISPLAY 和 MAIN

1. 使用由电台格式化的 microSD 卡。把已校验的 DISPLAY SFL 和与你设备相符的一份 MAIN SFL 复制到卡的 `FTX-1/` 目录。同一模块只保留一份待刷 SFL。使用扩频版时，将复制到卡上的文件改名为 `FTX-1_MAIN_V0113.SFL`。
2. 关机并插卡，同时按住 `QMB`、`V/M`、`M►V` 开机。看到 `FIRMWARE UPDATE` 后直接触摸屏幕。保持 `FUNC` 旋钮静止，以免转入写入引导区的 `YAESU BOOT LOADER`。
3. 更新列表中只选本次要更新的 DISPLAY 和 MAIN。在确认页核对模块及版本，按屏幕指示确认并等待完成。
4. 按屏幕指示重启。进入 `EXTENSION SETTING → SOFT VER` 核对 DISPLAY V01-10、MAIN V01-13，再检查主界面和 `PLUGINS` 入口。

## 安装和运行插件

从源码构建的 SD 目录也包含 `SWR.FXP`、`FT8.FXP` 和 JS8 接收字典。 [SWR 扫描](../plugins/swr_scan/README.md) · [FT8 / FT4 / JS8](../plugins/ft8/README.md)

1. 将 `sd/FTX-1/` 合并复制到 microSD 卡根目录。插件位于 `FTX-1/PLUGINS/`，JS8 字典位于同一目录下的 `DATA/ft8/JSC/`。
2. 若 `FUNC` 中还没有 `PLUGINS`，在 `DISPLAY SETTINGS → BUTTON SETUP` 为一个自定义按钮分配 `PLUGINS`。打开启动器，选中插件后点 `LAUNCH`。`SCAN` 会重新扫描卡上的插件。
3. 插件可以通过物理 `BACK` 返回启动器（发射中 CW 先请求停发）。在启动器点 `EXIT` 或按 `BACK` 返回电台界面。


## 恢复

1. 用备份的官方 `FTX-1_DISPLAY_V0110.SFL` / `FTX-1_MAIN_V0113.SFL` 替换卡上对应的修改版，保持官方文件名。只放入要恢复的模块。
2. 关机后三键开机。若出现 `FIRMWARE UPDATE` 且可触摸，保持 `FUNC` 静止，触摸屏幕进入列表，选择要恢复的模块，完成后重启。
3. 三键界面黑屏或触摸无法确认时，SD 恢复无法完成。此时需要检修或硬件编程恢复。刷写前应先确认三键入口能在当前设备上进入更新列表。
