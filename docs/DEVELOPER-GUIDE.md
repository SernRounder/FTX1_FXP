# Yaesu FTX-1 DISPLAY 开发指南

## 平台范围

当前平台基线为 FSX v3.1.5c，平台版本 `0x00030105`，应用和模块 ABI 为 `0x0301`。本指南说明仓库入口与文档分工；第三方 App 的完整开发规则、资源边界、生命周期、显示和设备测试步骤集中在 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。来源：`RELEASE-NOTES.md:2-4`、`docs/API-V3.md:6-8`。

## SDK 与构建入口

从 [`sdk/README_zh.md`](../sdk/README_zh.md) 和 [`sdk/template/main.c`](../sdk/template/main.c) 开始。SDK 模板提供 `app_main` 入口，`sdk/tools/build_app.py` 负责编译并打包 `.ftx1app`；命令参数和可选图标、能力位、最低平台版本见 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。来源：`sdk/README_zh.md:18-29`、`sdk/template/main.c:5-30`、`sdk/tools/build_app.py:29-58`。

## API、兼容性与能力

应用需使用 ABI `0x0301` 的公开 SDK 头文件，并在运行时检查 ABI、上下文与子表的 `struct_size`、版本和所需能力。具体 API 表、ROM 入口依赖及未实测的能力边界见 [`API-V3.md`](API-V3.md)、[`API-REFERENCE.md`](API-REFERENCE.md) 和 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。来源：`sdk/include/fsx_v3_api.h:466-495`、`docs/API-V3.md:6-8,81-100`。

新增或变更平台接口的 reserved 槽、能力位、平台小版本、测试与发布规则见 [`CONTRIBUTING.md`](../CONTRIBUTING.md)。不得把文档中存在的结构字段理解为当前固件必定开放的能力；运行时能力位和版本检查仍是应用兼容性依据。来源：`impl/fsx_v3_module.c:193-234,3108-3110`、`docs/API-V3.md:81-100`。

## 显示、资源与数据来源

缓冲映射、SWAP 行带与退出恢复路径见 [`MEMORY-MAP.md`](MEMORY-MAP.md)；常见显示和缓存陷阱见 [`PITFALLS.md`](PITFALLS.md)。电台状态字段、音频、频谱与控制命令的数据来源和限制见 [`DATA-SOURCES.md`](DATA-SOURCES.md) 与 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。相关容量是源码约束或固定池大小，不代表实测吞吐率。来源：`docs/CONTRACT-V3.md:15-56,238-256`、`docs/API-V3.md:74-100`。

## 验证与设备检查

平台完整验证、变异测试、显示层全屏比较和验证分层见 [`TESTING.md`](TESTING.md)。应用级策略扫描、宿主仿真、Unicorn 加载测试及 HIL 清单见 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。离线测试结果与实机验证应分别记录。来源：`docs/TESTING.md:20-37,60-75`、`docs/CONTRACT-V3.md:4-7`。

## 相关参考

- [`DEPENDENCIES.md`](DEPENDENCIES.md)：构建输入、哈希、环境变量和 ROM 绑定。
- [`MEMORY-MAP.md`](MEMORY-MAP.md)：DISPLAY RAM 与保存带。
- [`PITFALLS.md`](PITFALLS.md)：已知限制、修复状态和回归注意事项。
- [`TESTING.md`](TESTING.md)：平台测试流水线和变异检查。
- [`CONTRIBUTING.md`](../CONTRIBUTING.md)：需求、App、接口贡献与评审流程。
