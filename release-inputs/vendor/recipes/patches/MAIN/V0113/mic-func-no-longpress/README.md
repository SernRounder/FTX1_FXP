# mic-func-no-longpress（MAIN）

在 `mic-func-cjk` 之后，把 5 个 MIC P 菜单项的取值上限从 24 降到 23，使“长按菜单”不再出现在可选值里。
菜单值 22（短按上一次）、23（短按菜单）保留；分派代码与值文本不变。

## 写入

9 处 3 B 计数字节，全部位于 `mic-func-cjk` 已登记的区间内；本配方在同一地址做第二遍递减
（`3d 85 18`→`3d 85 17`、`75 42 18`→`75 42 17`、`75 51 19`→`75 51 18`），不新增地址登记。
工具逐处比对 `mic-func-cjk` 输出字节，不符即退出。

## 构建

```
python -I patches/MAIN/V0113/mic-func-no-longpress/src/mic_no_longpress.py \
    --main-sfl <mic-func-cjk 输出 MAIN> --out-dir <OUT>
```

`requires: mic-func-cjk`。输出 `FTX-1_MAIN_V0113.SFL`，2026-11-23 基准 v1.7 上为
`14fdbc96…`（CRC `0927FF41`）。

## 验证与 HIL

`tests/test_recipe.py` 检查写入表与依赖。实机：MIC P1..P4 的值列表只剩“短按上一次 / 短按菜单”，
短按动作按所选功能执行；见 `device-tests/MAIN/V0113/2026-11-23-baseline-v1.7.md`。
