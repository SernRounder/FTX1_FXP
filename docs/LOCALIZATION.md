**简体中文** | [English](LOCALIZATION_en.md)

# 多语言固件指南

想为 FTX-1 制作其他语言的固件，可以参考中文版的做法。中文版分为互相独立的两部分，可以只做其中一部分。开始前建议先开一个 issue，说明语言和范围。

## 1. FSX 平台界面

平台自己的文字，改动最小，建议先做这部分。

| 内容 | 位置 |
|---|---|
| 桌面、提示和错误信息 | `impl/fsx_strings.h`，每种语言一组字符串 |
| 关于页 | `apps/about/about_zh.txt`、`about_en.txt`，由 `gen_about.py` 打包 |
| 字库 | `impl/gen_fxf.py` 生成 `FONT.FXF`，格式见[字库格式](FONT-FORMAT.md) |
| 开屏版本说明 | `impl/startup_caption.py`，版本号自动取自关于页 |
| 构建语言 | `impl/build_r9.py` 的 `--lang` |

目前平台和 App 包格式只区分中文和英文。增加第三种语言需要扩展语言编号和 App 元数据，请先开 issue 讨论，避免与现有 App 不兼容。

## 2. 电台原厂菜单

原厂菜单的文字分布在 MAIN 和 DISPLAY 两个模块里，按固定长度存放，每个字符 1 字节。中文版的做法如下：

| 步骤 | 做法 | 参考 |
|---|---|---|
| 显示字形 | 把包含所需字形的 TrueType 字体放进 DISPLAY，并让字体定位函数找到它 | [cjk-font-locator](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/cjk-font-locator/README.md) |
| 编码 | 用 2 字节表示 1 个汉字，由 DISPLAY 解码成 Unicode | [menu-cjk-text](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/menu-cjk-text/README.md) |
| 译文 | 所有译文集中在一个 CSV 表里，写明地址和最大长度 | [MENU-CJK-TABLE.csv](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/menu-cjk-text/inputs/MENU-CJK-TABLE.csv) |
| 同步常量 | DISPLAY 用文字匹配更新页，两个模块的译文必须一致 | `sync_match_consts.py` |
| 手咪菜单 | 手咪按键选项的译文 | [mic-func-cjk](../release-inputs/vendor/recipes/patches/MAIN/V0113/mic-func-cjk/README.md) |

使用拉丁字母的语言，如果原厂字体已有所需字形，可以直接替换文字，不需要新字体和 2 字节编码。带重音符号等字符是否可用，需要先在字体里确认。

## 注意事项

- 译文不能超过原字段长度，否则会覆盖相邻数据。工具会检查并拒绝过长的译文。
- MAIN 和 DISPLAY 必须来自同一次构建，否则固件更新页可能打不开。
- 不要修改 DISPLAY 开头的 `0x2B40` 字节和其他受保护区域，三键恢复依赖它们。
- 只使用有权分发的字体，并在[第三方声明](../THIRD_PARTY_NOTICES.md)中注明。
- 刷写前准备好官方固件，先确认能用三键方式恢复。

构建方法见[从源码构建](BUILD.md)，提交方法见[贡献指南](../CONTRIBUTING.md)。
