# 第三方组件与致谢

| 本地内容 | 来源与授权状态 |
| --- | --- |
| [tools/decode_sfl.py](tools/decode_sfl.py) | Nikolay-Kha 的 [ft710-internals](https://github.com/Nikolay-Kha/ft710-internals)，保留 [Unlicense](tools/decode_sfl.LICENSE)。上游亦致谢 fventuri 的 [ft891-internals](https://github.com/fventuri/ft891-internals)。 |
| [tools/sq9pd_mod_data.json](tools/sq9pd_mod_data.json) | 来自 sq9pd 的自定义按钮及 SWR 扫频补丁（MAIN V40 + DISPLAY V35），记录了参考提交和二进制差异数据。上游公开仓库里未找到明确授权。公开分发该数据或包含该补丁的镜像前，请确认相应发布许可。 [源提交](https://github.com/sq9pd/Yaesu-FTX-1-mod/blob/ee71225da9db6200a8098547f4f00b6caf438371/README.md) |
| `stock/*.SFL`、`release/*.SFL` | Yaesu Musen Co., Ltd. 的原厂或衍生固件。衍生 SFL 含原厂代码，FXP 源码许可证的授权范围仅涵盖相应的 FXP 自有内容。公开分发这些镜像前请确认权利。 [Yaesu 官方更新说明](https://connect.yaesu.com/indivisual/news/detail/?id=2061) |
| `host/fxp_font.c` | 随项目保存的 8×14 生成字形表，文件未记录原始字形的来源。公开发布前请核对来源和相应声明。 |

Zig、GNU-RX 与 [Python 依赖](requirements.txt) 由开发环境另行安装。FTX-1 和 Yaesu 用于标识目标设备与厂商，本项目为非官方修改。
