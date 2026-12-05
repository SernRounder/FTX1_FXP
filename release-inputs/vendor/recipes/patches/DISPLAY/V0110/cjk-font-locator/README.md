# cjk-font-locator（DISPLAY V0110）

**配方类型**：`code`。让 DISPLAY 使用放在应用载荷 `0x2D0000` 的字节级修改版 TrueType 字体，从而显示简体中文信道标签。

**原理**：字体定位函数 `0x60415BAC` 入口改为跳到 P1 中的定位代码。定位代码在 NOR 窗口内找到 CRC 与构建值一致的 `CJKT` 包时返回槽内字体；找不到时执行原逻辑（NOR `0x4000` 定位器指向的原厂字体）。不修改渲染、查字和预检代码。

**输入**：`--font` 给出的字体文件，由 font-source 配方 `cjk-font` 与选中的字表配方生成（`inputs/fonts.lock.json` 在 `cjk-font/`）。本配方 `requires: ["cjk-font"]`。

**构建**（脚本只对 V0110 有效）：`src/cjk_font_locator.py build --sfl <SFL> --font <字体> --out <DIR>`；只写入口与 P1 定位代码，并把字体打成 CJKT 包追加到 `0x2D0000`。NOR 导出是独立配方 `nor-dump`。开机仿真 `cjk-font/src/font_init_emu.py <SFL>`。

**风险**：字体的约束见 `modules/DISPLAY/V0110/topics/cjk-font/REPORT.md` §5（字形数、cmap 增量上界、禁止 fontTools 整体保存）。

**验证**：`device-tests/DISPLAY/V0110/2026-11-13-v15.md`。
