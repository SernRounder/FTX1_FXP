# 本地构建的固件基线

从 [Yaesu FTX-1 官方更新公告](https://connect.yaesu.com/indivisual/news/detail/?id=2061) 获取 2026-08-28 更新包，提取 DISPLAY V01-10 和 MAIN V01-13 到本目录。构建只读取输入文件，不修改它们。原厂 SFL 与本地可选扩频底包由 Git 忽略。

| 输入 | SFL 文件 SHA-256 |
| --- | --- |
| `FTX-1_DISPLAY_V0110.SFL`（本次重建所用文件） | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` |
| `FTX-1_MAIN_V0113.SFL`（JP/CHN 基线，与本地预编译 MAIN 一致） | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` |
| `FTX-1_MAIN_V0113.SFL`（USA，构建器接受的另一基线） | `d42f7d8614fb346906972ce95d9fc882102867f3ea5a551ea0c37d687d322410` |
| `FTX-1_MAIN_V0113-uv-wide-usa-mars-base.SFL`（可选独立底包） | `b4b5ac4b1dca2e7ab5d78de1f3dc2d793e329730bc5635a8b6d2c298fe769417` |

DISPLAY 构建器校验解包后镜像的 SHA-256、钩子原始字节和本目录 [保护区表](DISPLAY_V0110_protected.json) 的 7 个区间。MAIN 构建器先检查整个 SFL 的 SHA-256，再校验补丁覆盖的原始字节与镜像边界。使用标准 MAIN 时运行 `python -B build_fxp_release.py --no-mars`。

输入也可留在其它目录。在仓库根目录运行。

```sh
python -B build_fxp_release.py --display-stock "/path/to/FTX-1_DISPLAY_V0110.SFL" --main-base "/path/to/FTX-1_MAIN_V0113.SFL" --no-mars
```

已扩频的 MAIN 底包用于可选的 USA/MARS 构建，通过 `--mars-base` 指定。本项目的构建脚本从已具备对应变更的底包叠加 FXP。
