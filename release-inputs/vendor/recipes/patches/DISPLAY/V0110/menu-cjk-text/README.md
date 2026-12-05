# menu-cjk-text（DISPLAY 侧）

菜单/按键文字汉化。原厂文本路径把每个字节原样变成 16 位码元，本配方在三个入口挂 2 字节解码，
把“前导 `0x80`/`0x9F` + 索引”展开为 Unicode 码点；文字仍在原字符串槽内原位替换，不改字体 cmap。

| 件 | 地址 | 长度 | 说明 |
|---|---|---:|---|
| 入口跳板 `cave0` | `0x60481D88` | 60 B | `0x60423D64` 改为 `b cave0`；帧内取 `r1/r2` 解码后重放原 `push` |
| A 跳板 `caveA` | `0x60481DA8` | 28 B | `0x6042C8F8` 的 `bl` 改指此处，解码后尾跳 `0x604243D4` |
| 码表 0x80 | `0x60481E40` | 512 B | 254 个索引，禁用 0 |
| 码表 0x9F | `0x604104F8` | 254 B | 只用索引 `0x21–0x7E`（跳过 `0x5C`） |
| 共享核心 | `0x604105F8` | 164 B | 压缩 2 单元 → 1 码点，返回新个数 |
| B 跳板 `caveB` | `0x6041069C` | 116 B | `0x604758E4` 的字节循环；命中码表写码点，否则重放原指令 |

## 构建

工具为 `src/apply_cjk_text.py`，一次读入同批的 DISPLAY 与 MAIN 底包，同时输出两模块的 SFL。
`src/sync_match_consts.py` 是第二步：DISPLAY 在 `0x604C6834`/`0x604C68F4` 用 `strcmp` 比对
`0x606BF60E`/`0x606BF623` 两个常量，汉化后的 MAIN 字段必须原样写进这两个常量，更新页才会打开。

```
python -I patches/DISPLAY/V0110/menu-cjk-text/src/apply_cjk_text.py \
    --display-base <DISPLAY 底包> --main-base <MAIN 底包> \
    --csv patches/DISPLAY/V0110/menu-cjk-text/inputs/MENU-CJK-TABLE.csv \
    --out-dir <OUT> --skip-aprs-code
python -I patches/DISPLAY/V0110/menu-cjk-text/src/sync_match_consts.py \
    --display-sfl <apply 输出 DISPLAY> --main-sfl <同批构建的 MAIN 最终 SFL> --out-dir <OUT>
```

- CSV 是本配方唯一文本来源（`inputs/MENU-CJK-TABLE.csv`，742 行生效、309 个汉字）。值文本按原英文可见长度强制检查，
  超长或跨 2 字节对边界即拒写；右对齐 21 B 值槽保留 12 B 前导空格。
- 码表由 CSV 译文自动生成，增删译文会改变索引，必须同时更新 `patch.json`。
- 构建依赖 keystone-engine（汇编 `src/cave_decode.S`）与 fontTools（字库核对）；SFL 容器处理自带。
- 输入必须已含 `0x2D0000` 的 `CJKT` 字体包（先构建 `cjk-font` + `cjk-font-locator`）。

## APRS 与 SQ9PD

- 默认写入 APRS STN LIST / MSG LIST 两行标签（`台站`/`消息`），并检查前一行 `操作`/`显示类型` 已汉化；
  前提不成立即拒绝。三个 PATH 上限字节由 `aprs-path-select-1-4` 写入，本层用 `--skip-aprs-code` 跳过。
- 组合已应用 `sq9pd-v40-v35-external` 时，本配方同时写入 SQ9PD 持有的 17 条 DISPLAY 底栏标签；
  这些写入在 `patch.json` 中标 `conditional: sq9pd-v40-v35-external`。未含 SQ9PD 时自动跳过，码表字符集不变。

## 未包含

- 不含 APRS PATH1..4 的值槽文本（那是用户 EEPROM 里的呼号+SSID）。
- `PAGE 1-1`、LOCK/UNLOCK 按钮首行保持英文（来源未定位）。

## 验证

`tests/check_manifest.py --module DISPLAY --manifest <OUT>/manifest.json` 核对 `patch.json` 的聚簇写入。
复现（2026-11-23）：在 FT8 只接收底包（DISPLAY `6032006a…`、MAIN `6468e648…`）上运行本配方与
`sync_match_consts.py`，DISPLAY 输出 `c0bfb5c4…`，再叠开屏注释得到 `eed9cb4b…`。
