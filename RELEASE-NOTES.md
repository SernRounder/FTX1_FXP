# 发布说明：FSX v3.0.1

## 新功能与增强（ABI `0x0301` / 平台版本 `0x00030001`）

- **RF 频谱流接口（`ctx->scope`，`FSX_V3_CAP_SCOPE` bit 17）**：挂钩 DISPLAY RSPI2 频谱路径（`0x6044500C`），在 `AD` 保留区提供 4 槽 800-bin 频谱采集环（`rx_enable`/`rx_read`/`stream_info`），未开启时零开销直通原厂，应用退出或急停时自动关闭。
- **统一 ASCII CAT RPC 与电台状态修复（`ctx->radio.cat_rpc`，`FSX_V3_CAP_CAT_RPC` bit 18）**：
  - MAIN（RX651 C4 段 `0xFFF7C880..0xFFF7D4E4`，与 `mic-func-cjk` 严格不重叠）新增统一 ASCII CAT RPC 网关（`FSX_OP_CAT_REQ = 0x0C`）及 35 字节 `0x43` 响应分块，同时保留全部旧版控制操作码兼容。
  - 修复 `radio.get_state_ex()` 未按 `active_vfo` 切换 VFO-A/B 模式的问题，移除无 GPS 时的 `"PM01"` 硬编码（改为空串 `""`），并新增实时发射功率表 `po_meter_raw` / `po_meter_valid`（结合 UART 状态帧及 MAIN 偏移 32 遥测）。
- **文件系统扩展与 2 并发文件配额（`FONT.FXF` 惰性让出）**：
  - 新增 `fs.mkdir()`、`fs.remove()`、`fs.rename()`、`fs.stat()`（通过 `opendir`/`readdir` 读取 FAT 目录项，不消耗文件句柄）和 `fs.tell()`；`remove` 与 `rename` 双路径均保持系统受保护文件防误删检查。
  - 当应用打开第 2 个并发文件时，运行时自动临时关闭 `UI/FONT.FXF` 句柄（保留 RAM 索引与字形 LRU 缓存），使应用可同时打开 **2 个文件**；并发数降至 `< 2` 且发生字形缓存未命中时按需自动重开。
- **BACK 宽限延长与按键/蜂鸣控制**：
  - `BACK_GRACE_TICKS` 从 30 tick（300 ms）延长至 **200 tick（2.0 s）**。
  - 新增 `input.set_back_mode(0=EXIT / 1=KEY)`（长按 BACK 始终保留为平台强退）、`input.set_key_passthrough(mask)` 与 `input.beep(1..3)`；应用进出时自动复位。
- **完整 VFPv3-D32 / NEON 多任务上下文切换**：
  - 挂钩原厂 NORTi 三处任务切换点（`0x604BF700`、`0x604BF880`、`0x604BF9B4`），升级 `fsx_v3_task.S` 至 `.fpu neon`，为最多 6 个并发任务自动保存/恢复完整 `d0-d31` + `fpscr`（无状态表或 `curr_tid == 0` 时优雅回退至栈保存）。
- **受管 RTOS 信号量与事件标志（`FSX_V3_CAP_RTOS_SYNC` bit 19）**：
  - 在校验全部 4 个 `*_flg` 及 4 个 `*_sem` ROM 序言后，提供 4 槽代数句柄 `sem_create`/`delete`/`wait`/`signal` 与 `flg_create`/`delete`/`set`/`clear`/`wait`（跨重载复用平台持有的 `kernel_flg_ids[4]`），并在后台任务 join 屏障完成后统一清理。
- **UTC 时区偏移修正与 RTC 节流**：`sync_rtc_anchor()` 正确扣除原厂时区偏移（`0x607C01C4`）并将 I2C RTC 轮询节流至 ~1 Hz，确保 `utc.get_utc_sync()` 无锁安全。
- **前向兼容子表布局**：所有 `fsx_v3_ctx` 子表末尾均加入 `reserved[]` 预留槽位，方便后续小版本无破坏扩展。

## 实机稳定性与关键修复

- **串口 TX/ACK 竞态与编码器永久锁死修复**：
  - 挂钩原厂 DISPLAY V0110 串口发送与编码器队列（`0x604146B4`、`0x604147E0`、`0x60414D50`、`0x60414E54`、`0x60415360`），原子化抢占 `[0x607C02BD]` 并消除发包后覆盖 ACK 与空位图信号量泄漏问题。
  - 在 `fsx_tx_poll()` / `fsx_tx_leave_mode()` 中新增串口 TX 自愈看门狗（异常卡死 ≥ 1500 ms 且 MAIN 存活时调用原厂 `0x60415470` 复位）及 10 分钟屏保帧（`0x7B`）自动 `0xE4` 唤醒。
- **AF 音量旋钮（`MAIN_DSP`）直通**：未声明占用时，`fsx_enc_hook` 将 `MAIN_DSP`（编码器 4）直通原厂硬件控制，应用内可直接调节音量。
- **多任务同步与发射修复**：移除 RTOS 信号量/事件标志热路径中的全局资源锁（避免与 UI 互斥死锁）；修复 `api_blit_rect` 行步长导致的频谱图花屏；修复 `DATA-U` 二次发射失败、`ui_tid` 保护与 6 点校准 SWR 曲线。

## 内置迁移应用（FXV3 / ABI `0x0301`）

- **CW 译码器（`apps/cw_skimmer/`）**：基于 FSX v3.0.1 重新设计双语界面（简中/英文同步平台语言），双瀑布图 RF+AF 频谱、多通道解码、高帧率无锁渲染与低延迟 100 Hz 交互。
- **FT8 / FT4 / JS8（`apps/ft8/`）**：迁移至 FSX v3.0.1 ABI，支持双语界面、CAT RPC 与音频环/发射租约安全控制，附带主机端测试脚本 `test_ft8_v3_host.py`。

---

# 发布说明：FSX v3.0.0

## 功能

- 平台和应用接口统一为 v3；FXV3 应用 ABI 为 `0x0300`，平台最低版本为 `0x00030000`。
- 桌面最多登记 40 个应用。当前页图标常驻 B1 主缓存（10 格）；桌面状态下另借用 FB1 作二级图标缓存（最多 40 个），启动应用前失效并把内存原样交给应用，应用可用内存不变。
- 翻页一次只刷新一次屏幕；尚未载入的图标先显示空白占位，载入后只刷新该图标所在区域；快速转动旋钮直接跳到最后一页。
- 新版双语关于页显示平台版本、构建信息、作者贡献和项目状态。
- DISPLAY 运行时模块与应用从 SD 卡加载，包含中文和英文完整 SD 目录。
- 更新的动画、分页字库和应用 SDK 格式支持文档。

## 发射接口

发射接口：实机链路尚待验证；需要发射功能的开发者请按[TX API 文档](docs/TX-API.md)自行适配。FXP 应用自带的发射功能不受影响。

## 集成内容

- 简中支持、菜单汉化、中文写频、手咪/APRS 自定义及 ATAS CAT 修复 — By BI7KGD
- CW、FT8 解码及 FXP 插件平台 — By BD8DIN
- 98–99 MHz 修复 — By BD7PPA
- 驻波扫描、底栏 4 页自定义 — By SQ9PD

## 本版本的修复

- 修复旋钮翻页时的屏幕闪烁（同一页重复刷新）。
- 修复翻页或从应用返回时图标先显示默认图标、约半秒后才恢复的问题。
- 修复应用恢复路径的栈溢出、FB2 内存池越界，以及 BACK 硬卡死时无法退出的问题（长按 BACK 可强制返回）。
- 运行时模块与桌面外置到 SD 卡，释放常驻内存，提高应用运行稳定性。
- 为发射、音频环和电台控制接口加入能力位和链路状态门控。

## 已知限制

详见 `docs/CONTRACT-V3.md` 第 9 节。已知限制包括：平台没有 MMU 隔离；部分接口的指针检查还不完整。发射接口的调用与运行时行为见 `docs/TX-API.md`。
