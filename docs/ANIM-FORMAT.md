# FTX-1 动画数据格式

`.ftx1on` 和 `.ftx1off` 是纯数据文件。平台只解码 RGB565 像素，不会从动画文件装载或调用代码。入场文件放在 `FTX-1/APP/UI/ENTER.ftx1on`，返回文件放在 `FTX-1/APP/UI/EXIT.ftx1off`。文件缺失、格式错误、超长或 CRC 无效时会跳过动画，不影响 SWAP 恢复路径。

所有整数均为小端序，当前格式版本为 1。文件最大为 **786,432 字节（768 KiB）**，对应平台 768 KiB 的 B0 暂存区。播放器使用现有的 750 KiB B0 画布存放一帧解码图像、4 KiB LZ4 历史窗口，以及 FSX 栈上的 512 字节输入暂存区；不会按文件总大小分配缓冲区。画布最大为 800×480，最多 512 帧，首帧必须是关键帧。

## 文件头：64 字节

| 偏移 | 大小 | 字段 | 含义 |
|---:|---:|---|---|
| 0 | 8 | magic | ASCII `FTX1ANIM` |
| 8 | 2 | version | `1` |
| 10 | 2 | header size | `64` |
| 12 | 2 | canvas width | 1–800 像素 |
| 14 | 2 | canvas height | 1–480 像素 |
| 16 | 2 | display X | 800×480 屏幕上的有符号 X 坐标 |
| 18 | 2 | display Y | 800×480 屏幕上的有符号 Y 坐标 |
| 20 | 2 | frame count | 1–512 |
| 22 | 2 | default frame delay | 默认帧间隔，毫秒；1–60,000 |
| 24 | 2 | background RGB565 | 初始化首帧画布时使用 |
| 26 | 1 | compression | `1` = RLE565，`2` = 原始 LZ4 块 |
| 27 | 1 | flags | 版本 1 必须为零 |
| 28 | 2 | frame header size | `12` |
| 30 | 2 | reserved | 零 |
| 32 | 4 | payload size | 本文件头之后的数据字节数 |
| 36 | 4 | payload CRC32 | 所有帧头和帧数据的 IEEE CRC-32 |
| 40 | 4 | header CRC32 | 字节 0–39 的 IEEE CRC-32 |
| 44 | 20 | reserved | 全部为零 |

文件长度必须等于 `64 + payload_size`，且不得超过 768 KiB。播放器会在绘制首帧前验证文件头、完整 payload CRC 和每个帧数据流。

## 帧记录：12 字节头部，后接编码像素

| 偏移 | 大小 | 字段 | 含义 |
|---:|---:|---|---|
| 0 | 4 | encoded size | 本记录之后 RLE 数据流的字节数 |
| 4 | 2 | delay override | 帧间隔毫秒；零表示使用文件默认值 |
| 6 | 1 | frame kind | `0` = 关键帧，`1` = 相对上一画布的 XOR 差分帧 |
| 7 | 1 | flags | 零 |
| 8 | 4 | reserved | 零 |

每帧解码后必须恰好为 `canvas_width × canvas_height × 2` 字节。RGB565 字以小端序存放。关键帧替换画布全部像素；差分帧对上一画布执行 XOR，跳过的像素保持不变。差分帧可压缩连续未变化区域，无需另分配一张画布。

## RLE565 命令

每个命令以小端序 16 位控制字开始。

| 控制字 | 后续字节 | 操作 |
|---|---|---|
| `0x0000`–`0x7FFF` | `2 × ((control & 0x7FFF) + 1)` | 原样写入 RGB565 像素 |
| `0x8000`–`0xBFFF` | 一个 RGB565 字 | 将该像素重复 `(control & 0x3FFF) + 1` 次 |
| `0xC000`–`0xFFFF` | 无 | 跳过 `(control & 0x3FFF) + 1` 个未变化像素；只允许用于 XOR 差分帧 |

解码器会拒绝超出画布范围的运行、被截断的像素字、关键帧中的跳过命令、未知帧类型、尾随字节、零帧和 CRC 不匹配。若有符号显示位置使画布部分位于屏幕外，允许在屏幕边缘裁切。

## LZ4 块数据流

文件头选择压缩方式 `2` 时，每帧数据是一个原始 LZ4 块，展开后为 `canvas_width × canvas_height × 2` 字节 RGB565（或 XOR 差分）数据。采用 LZ4 块的 token、literal 长度、16 位小端 match offset 和 match 长度布局。match offset 必须为 1–4096 字节；播放器维护 4 KiB 循环历史窗口。最后一个序列只能包含 literal。关键帧和 XOR 差分帧规则不变。

## 生成、检查与预览

`tools/make_ftx1anim.py` 接受按自然顺序排列 PNG/BMP/WebP 图片的目录，也接受动画 GIF。工具会按所选 RGB565 背景合成透明像素、等比缩放、居中放置，并周期性输出关键帧及其间的 XOR 差分帧。默认使用 LZ4；也可用 `--compression rle` 选择 RLE565。

```sh
python3 tools/make_ftx1anim.py encode frames ENTER.ftx1on \
  --canvas 800x480 --scale 1 --position 0,0 --fps 25 --keyframe-interval 120
python3 tools/make_ftx1anim.py check ENTER.ftx1on \
  --preview-dir preview --preview-count 8
python3 tools/make_ftx1anim.py preview EXIT.ftx1off preview-exit --preview-count 6
```

入场动画使用 `.ftx1on`，返回动画使用 `.ftx1off`。若文件超过 768 KiB，可降低缩放比例或帧数；FPS 决定帧间隔。`samples/RADAR.ftx1on` 是可选样例，不会复制进默认 SD 包。
