# atas-cat-down-fix

CAT `AC` 的 ATAS 上下步进在 `0xFFF377A8` 用 `cmp #1,r14` 判下调方向，与上调
`0xFFF376CF` 的 `cmp #0,r14` 不对称，导致下调在两个 TUNER SELECT 配置下都走错分支。
修复为 `cmp #0,r14`：`0xFFF377A9` `0x1E` → `0x0E`（等长 2 字节，无重定位）。

- 原理与证据：`modules/MAIN/V0113/topics/cat-atas-direction/REPORT.md`。
- 边界：只影响 CAT `AC` 设置路径（`0xFFEAD5D9` 的三个调用点）；前面板/麦克风手动调谐走
  `0xFFF38210`/`0xFFF3824B`，不受影响。
- 风险：`175`（`0x8013BB`）到 ATAS 硬件的引脚级映射为 C 级，未闭合；本条不改变发射功率与频率。
- 构建与验证：离线字节核对与判定表；未上机。实机项见 README 末节。


## HIL 验收清单

1. TUNER SELECT=OPTION 与 ATAS 两种配置下，CAT `AC` P3=1（上调）与 P3=2（下调）各执行 3 次，
   外部帧/`175` 状态按 `cat-atas-direction/REPORT.md` 的修复表变化。
2. 前面板/麦克风手动调谐的上/下调行为不变。
3. 回刷官方后同一组命令恢复原行为（对照）。
