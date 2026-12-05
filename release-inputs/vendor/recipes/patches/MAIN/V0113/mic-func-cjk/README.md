# mic-func-cjk（MAIN V0113）

**功能**：MIC P1..P4 的取值范围从 0..21 扩到 0..24，新增 22 短按上一次、23 短按菜单、24 长按菜单；值文本移到 C2，手咪 P 键的分派入口改为 C2 钩子。

**原理与写入点**：`modules/MAIN/V0113/topics/mic-func/REPORT.md` §5–§10。
11 处入口（范围上限 4、步进上限 4、钳位 1、文本表基址 1、分派入口 1）+ C2 数据 618 B（值文本 25×21 B、钩子 90 B）。

手咪 P1..P4 是键码 859..862，唯一分派调用点 `0xFFEED0DA` 以 `bsr.a 0xFFF02E41` 进入，后者把 859..862 交给 `0xFFF02918`，由 `0xFFF03F88` 读出当前值、`0xFFF040A2` 换成键码。`0xFFF040A2` 的上界是 21，值 22..24 返回 `0xFFFF` 使 `0xFFF02918` 立即返回——这是上一版（把新值接到五张高值表）在实机上 P 键无反应的原因。本版把入口改成钩子：钩子只对 859..862 读 `0x4B1B+(码-859)`，值 22/23/24 分别以 `r1=0`（点按）、`1`（点按）、`1`（长按）调面板 FUNC 处理函数 `0xFFEFDF89`，其余原样回调 `0xFFF02E41`。

**构建**：解官方 SFL → 在 S-Record 文本里原地改数据字节、重算每行校验和 → `pack_sfl`。不追加记录、不改记录地址/长度，载荷长度不变。

```bash
python -I patches/MAIN/V0113/mic-func-cjk/src/mic_cjk.py build \
  --sfl <official MAIN SFL> \
  --out tmp/mic-cjk
```

**风险**：
- 值 22..24 不经过 `0xFFEA65FD(1/2)`，没有原有的按键提示音；页面门控也不再拦截（面板 FUNC 自身按页面语义处理）。
- 值 22..24 的中文显示依赖 DISPLAY 别名字体（v14 起有字形），否则值栏为空。
- 手咪上游 `0x83B1D8` 的生产者未展开（#75 只闭合到“P 键经 `0xFFF02E41`”）。
- CAT EX 的查找键与手册候选三元组存在差异，见 REPORT §12.2。

**验证**：`patches/MAIN/V0113/mic-func-cjk/tests/test_mic_cjk.py`（构建、往返、原字节、钩子反汇编与判定表、值→键码表、指令边界、变异）。状态 `offline-verified`，本版未实机。

**刷写与恢复**：SD 卡 `FTX-1\` 只放修改版 `FTX-1_MAIN_V0113.SFL`，并另存官方文件备份。三键 [QMB]+[V/M]+[M►V] 开机 → “FIRMWARE UPDATE” 出现后**不转 [FUNC]**，直接触摸屏幕 → 选 MAIN。失败时用同一入口刷回官方 `FTX-1_MAIN_V0113.SFL`；三键更新由 DISPLAY 执行、MAIN 接收端不在 SFL 内（update-receiver §4），所以 MAIN 应用起不来时该入口仍可用。整机无法开机时按 SAFETY §5 先刷官方 DISPLAY。
