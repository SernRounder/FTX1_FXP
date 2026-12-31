**简体中文** | [English](README_en.md)

# FSX：Yaesu FTX-1 应用平台与中文固件

FSX 在 Yaesu FTX-1 上增加了一个可以安装 App 的桌面，并提供简体中文界面、按键自定义、驻波扫描和多项缺陷修复。App 放在 SD 卡上，也可以用浏览器通过 USB 直接安装。开发者可以用 C 语言和随附的 SDK 编写自己的 App。

**当前版本：v3.1.10a**（2026-12-31 发布，已通过实机验证）· [下载](https://github.com/SernRounder/FTX1_FXP/releases/latest) · [发布说明](RELEASE-NOTES.md) · [网页平台](https://s.dunklive.cn/) · [App 市场仓库](https://github.com/iCassius/FTX1_FXP-apps)

![FSX 桌面](docs/images/desktop-zh.png)

> [!NOTE]
> **平台还在早期开发阶段，更新可能比较频繁。** 欢迎开发者编写 App 来扩展电台功能。如果你的 App 需要平台提供新的能力，请[提交 issue](https://github.com/SernRounder/FTX1_FXP/issues/new/choose)。

> [!WARNING]
> 这是非官方固件，与 Yaesu 无隶属关系。刷写有风险，可能影响保修。请先备份电台设置，并准备好官方 MAIN 和 DISPLAY 固件用于恢复。发射类功能请先接假负载测试，并遵守当地法规。

## 功能

### 电台功能

| 功能 | 说明 | 作者 |
|---|---|---|
| 简体中文 | 中文菜单、中文信道名和地名（仅中文版） | BI7KGD |
| 手咪 P1–P4 | 增加“短按上一次”和“短按菜单”（仅中文版） | BI7KGD |
| APRS 自定义路径 | 可选 PATH1–PATH4，用网页平台写入 | BI7KGD |
| 底栏自定义 | 4 页共 20 个按键 | SQ9PD |
| 驻波扫描 | 扫描并绘制驻波曲线；**扫描时会发射** | SQ9PD |
| 98–99 MHz 接收修复 | 修正该频段的本振参数 | BD7PPA |
| CAT 控制 ATAS 修复 | 修复只能向上调的问题 | BI7KGD |

### 应用平台

- **桌面**：图标式桌面，支持触摸和旋钮，界面可用中文或英文。
- **USB 安装**：浏览器连接电台后，可以安装和删除 App、管理数据文件，不用拔 SD 卡。
- **系统文件保护**：USB 通道只能写入 App 和 App 数据，不能改动系统文件，也不能刷写固件。
- **App 接口**：图形、文件、输入、音频、频谱、电台状态、多任务等，见 [API 手册](docs/API-V3.md)。
- **开放源码**：平台、SDK、测试和构建脚本都在本仓库。

### App

| App | 说明 | 获取方式 | 状态 |
|---|---|---|---|
| CW 译码 | 双瀑布图，最多 4 通道译码 | App 市场 | 可用；发射部分未经实机验证 |
| FT8 / FT4 / JS8 | 数字模式 | [自行构建](docs/BUILD.md#可选插件cw--ft8--ft4--js8) | 发射链路未经实机验证 |
| 频率仪表 | 大字频率和 S 表 | 随发布包提供 | 可用 |
| 音频采集 | 录制接收音频，显示波形和频谱 | 随发布包提供 | 可用 |
| 系统信息 | 系统、电台和存储诊断 | 随发布包提供 | 可用 |
| 触摸校准、CUBE3D、性能测试等 | 工具和示例 | 随发布包提供 | 可用 |
| 打砖块 | 旋钮控制的小游戏 | App 市场 | 未经实机验证 |
| DMR 同步诊断 | 早期开发工具 | 随发布包提供 | 仅供开发，不能收听 DMR |

## 截图

| CW 译码 | 频率仪表 |
|---|---|
| ![CW 译码](docs/images/app-cw-zh.png) | ![频率仪表](docs/images/app-freqhud-zh.png) |
| **音频采集** | **CUBE3D** |
| ![音频采集](docs/images/app-audiocap-zh.png) | ![CUBE3D](docs/images/app-cube3d-zh.png) |

网页平台的 App 管理：

![网页 App 平台](docs/images/web-apps-zh.png)

截图由仿真器运行正式固件和 App 生成，网页连接的是模拟电台；频率等数据为示例。

## 安装

**适用版本**：基于官方 MAIN V01-13 和 DISPLAY V01-10。其他模块保持官方版本，不需要刷写。

1. 从 [Releases](https://github.com/SernRounder/FTX1_FXP/releases/latest) 下载中文包 `zh` 或英文包 `en`，并核对 SHA-256。
2. 把包内的 `FTX-1` 文件夹复制到 SD 卡根目录并覆盖。已安装的 App 可以保留。
3. 关机，按住 `QMB`、`V/M`、`M►V` 三个键开机，进入 `FIRMWARE UPDATE`。**不要转动 `FUNC` 旋钮，直接触摸屏幕选择。**
4. 刷写对应的模块，全程不要断电：

   | 原来的版本 | 需要刷写 |
   |---|---|
   | 官方固件，或 v3.1.6 及更早版本 | MAIN 和 DISPLAY |
   | v3.1.9 或 v3.1.10 | 只刷 DISPLAY |

5. 重新开机，SD 卡保持插入。按底栏的 `APP` 键（或长按 `FUNC`）进入平台，在“关于”页确认版本为 v3.1.10a。

MAIN 和 DISPLAY 必须来自同一个语言包，不要混用。

### 用网页安装 App

1. 用 USB 线连接电台，进入 FSX 桌面，标题栏显示“USB 就绪”。
2. 用桌面版 Chrome 或 Edge 打开[网页平台](https://s.dunklive.cn/)，进入“APP 平台”并连接电台。
3. 在社区市场点“安装到电台”，也可以选择本地的 `.ftx1app` 文件。

### 恢复官方固件

把官方 MAIN 和 DISPLAY 的 SFL 文件放到 SD 卡的 `FTX-1` 文件夹，用同样的三键方式进入更新页，把两个模块都刷回官方版本。

## 常见问题

<details>
<summary>点 App 没有反应，或者提示被拒绝</summary>

看屏幕底部的提示。常见原因是 App 要求更高的平台版本，或者文件损坏。更新平台或重新安装 App 即可。
</details>

<details>
<summary>网页找不到电台</summary>

需要桌面版 Chrome 或 Edge，电台要停留在 FSX 桌面，并选择名称含 HRI 的串口。不要让其他软件占用这个串口。
</details>

<details>
<summary>旧的 App 还能用吗？</summary>

能。v3 系列的 App 接口（ABI `0x0301`）没有变化。v2 的 `.FXP` 插件需要[迁移](docs/MIGRATE-FXP-V2-TO-V3.md)。
</details>

<details>
<summary>怎样反馈问题？</summary>

在 [Issues](https://github.com/SernRounder/FTX1_FXP/issues) 选择“问题反馈”，附上版本号、操作步骤和 SD 卡上的 `FTX-1/APP/FSX.LOG`。上传前请检查日志和截图里有没有呼号、DMR ID 等个人信息。
</details>

## 开发方向

平台还在早期阶段，更新会比较频繁；已有的 App 接口会尽量保持兼容。接下来以 App 为主，**特别需要更多开发者参与**。以下是方向，不是承诺的时间表。

| 方向 | 状态 |
|---|---|
| 发射链路的实机验证（CW、数字模式） | 接口已有，待验证，欢迎有测试条件的开发者参与 |
| FT8 / FT4 / JS8 完善并进入 App 市场 | 源码已迁移到 v3 |
| 驻波扫描 App | 待从 v2 迁移；电台自带的驻波扫描可以正常使用 |
| DMR 接收 | 研究阶段，正在评估机内音频能否用于解码 |
| App 市场开放投稿 | 目前由维护者审核发布，可以提交 PR |
| 更多宽带频谱和电台状态接口 | 调研阶段 |

有想法请开一个[功能建议](https://github.com/SernRounder/FTX1_FXP/issues/new/choose)。

## 参与贡献

- **写 App**：先读 [App 开发指南（供 agent 与开发者）](AGENT-APP-GUIDE.md)，它说明按键、旋钮、调频、音频、PTT 和内存，也可以直接交给 AI agent 使用；完成后提交到 [App 市场仓库](https://github.com/iCassius/FTX1_FXP-apps)。
- **需要新的平台能力**：App 用到的数据或控制平台还没有提供时，[提交功能建议](https://github.com/SernRounder/FTX1_FXP/issues/new/choose)，写明用途、需要的数据、速率和延迟。
- **做其他语言的固件**：参考中文版的实现，见[多语言固件指南](docs/LOCALIZATION.md)。
- **改平台**：先看[贡献指南](CONTRIBUTING.md)，再看[从源码构建](docs/BUILD.md)和[测试说明](docs/TESTING.md)。
- **测试**：反馈不同使用场景的实机结果，特别是发射功能和长时间运行。
- **翻译**：改进中英文界面和文档。

最小的 App 只需要一个 C 文件：

```sh
mkdir -p out tmp
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "第一个 App" --summary-en "My first app"
```

## 文档

| 主题 | 文档 |
|---|---|
| App 开发 | [**agent 与开发者指南**](AGENT-APP-GUIDE.md) · [SDK](sdk/README_zh.md) · [详细规则](docs/APP-DEVELOPMENT.md) · [API 手册](docs/API-V3.md) · [API 参考](docs/API-REFERENCE.md) · [发射接口](docs/TX-API.md) · [常见陷阱](docs/PITFALLS.md) |
| 平台开发 | [架构](docs/ARCHITECTURE.md) · [平台契约](docs/CONTRACT-V3.md) · [内存布局](docs/MEMORY-MAP.md) · [构建](docs/BUILD.md) · [多语言固件](docs/LOCALIZATION.md) · [测试](docs/TESTING.md) |
| 固件来源 | [固件组合](COMPOSITION.md) · [数据来源](docs/DATA-SOURCES.md) · [第三方声明](THIRD_PARTY_NOTICES.md) |

## 作者与致谢

| 贡献 | 作者 |
|---|---|
| FSX 平台（合作开发） | BI7KGD（[iCassius](https://github.com/iCassius)）、BD8DIN（[SernRounder](https://github.com/SernRounder)） |
| 中文支持与汉化、中文写频、手咪和 APRS 自定义、ATAS 修复 | BI7KGD |
| CW 译码、FT8/FT4/JS8、FXP v2 插件平台 | BD8DIN |
| 底栏自定义、驻波扫描 | SQ9PD（[Yaesu-FTX-1-mod](https://github.com/sq9pd/Yaesu-FTX-1-mod)） |
| 98–99 MHz 接收修复 | BD7PPA |

## 许可

平台代码、SDK、构建工具和文档采用 [MIT 许可证](LICENSE)。许可**不包括** Yaesu 原厂固件；SQ9PD 的修改和其他第三方组件按各自的条款，见[第三方声明](THIRD_PARTY_NOTICES.md)。Yaesu 和 FTX-1 是其所有者的商标。
