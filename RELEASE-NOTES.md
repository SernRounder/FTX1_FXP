# 发布说明：FSX v3.1.9（2026-12-30 实机通过）

FSX v3.1.9 重点改进 USB 文件通道的传输速度和稳定性，已在实机通过 PC 测速与网页安装 App 验证，传输过程没有停顿。

## 主要变化（相对 v3.1.6l）

- **传输更快**：64 KiB 测速，逐帧由 v3.1.7 的 3.14 KiB/s 提高到 5.19 KiB/s；连发 2 帧由 4.13 KiB/s 提高到 6.38 KiB/s。逐帧发送的旧客户端同样受益。
- **接收窗口为 2 帧**：电台取走一帧后立即归还接收额度，客户端可以同时保持 2 帧在途。
- **减少等待**：DISPLAY 回复前等满原厂约 3 ms 的发包间隔后立即发送，不再推迟到下一轮桌面循环；传输期间循环由 20 ms 缩短到 10 ms，每轮最多处理 2 帧。
- **传输更稳定**：平台控制包不再占用原厂“等待确认”状态；每次归还都恢复全部接收额度，个别回执丢失时由下一个补回；周期心跳错开发送。
- **MAIN 补丁代码更紧凑**：功能不变，为后续诊断功能留出空间。
- `FSX.LOG` 新增 `I_BRIDGE_BUSY`，记录串口忙的来源。
- `tools/selftest/` 新增 `--bench` 测速、`--window 2` 连发和停顿统计；卡上没有 `APP/DATA` 目录时也能测速。

## 给客户端开发者

经 HRI 串口访问文件通道时请注意：

- MAIN 要求一次 USB 传输恰好一帧。连发时两帧至少间隔 20 ms，最多 2 帧在途。
- 整帧长度不能是 64 字节的整倍数，否则 MAIN 不会完成接收。路径类请求可以补 1 个尾随字节，数据块可以少发 1 字节。
- 使用 Web Serial 时，`bufferSize` 要大于一次会话的总写入量，否则跨越缓冲末尾的帧会被拆成两次传输。

## 版本、兼容与校验

平台版本字段为 `0x00030109`，应用与模块 ABI `0x0301` 不变，已有 App 无需重新编译。DISPLAY 前 `0x2B40` 字节不变。相对 v3.1.6l，MAIN 与 DISPLAY 均有变化，**两个模块都需要刷写**。

已知问题：关于页的署名行仍显示“FSX 平台 v3.1.7”，页面标题和 `BUILD.ID` 显示正确版本 v3.1.9，不影响使用。

| 文件 | SHA-256 |
|---|---|
| 中文 MAIN | `66ad159da22ad3309f177732b99393bfd2e36ecf61e6adc4a8946e4fce05da97` |
| 中文 DISPLAY | `884e92276610bc9beda024b92077fd009e807c084a02d8fcfaa912afbdc78d5c` |
| 英文 MAIN | `a2c1a83221cd70adf350227329c0a3aacbf6912ba61a88379d599393fe27290e` |
| 英文 DISPLAY | `5fedbee8f76c7faf1a52f78f42f25a4da93b6f9ac9f76fb2859db3b238e5678d` |

v3.1.7 与 v3.1.8 是开发中的测试版本，没有单独发布。

# 历史发布说明：FSX v3.1.6（v3.1.6l，2026-12-25 实机通过）

FSX v3.1.6l 已在实机通过安装和运行验证，App 内频率与表头刷新正常。

## USB 文件通道

电台进入 FSX 平台桌面后，电脑可通过电台 USB 的 HRI 串口（`0x26AA:0x0030`）与平台通信，支持列目录、读取和写入数据文件、安装和删除 App，以及查询剩余空间。配套工具包括网页 APP 平台（社区市场、电台 App 与文件管理）、PC 自测工具（随 GitHub Release 发布包内的 `selftest/` 目录提供；Windows 在该目录运行 `python .\fsx_selftest.py --port COMx`），以及独立网页工具 `tools/webserial/`。

从 v3.1.6l 起，写入、安装和删除操作不再需要电台屏幕确认。路径白名单仍只允许 `FTX-1/APP/*.ftx1app` 与 `FTX-1/APP/DATA/**`；FXV3 包头与 SHA-256 校验、App 运行时拒绝安装或删除、同名文件不覆盖等保护继续生效。系统文件 `APP/UI/`、`FSX.ftx1sys`、`FONT.FXF`、`BUILD.ID`、`SWAP.BIN`、`FSX.LOG` 不可删改。会话空闲 60 s 后失效，客户端会自动重新打开会话。

## 主要修复

- MAIN 串口接收首字节分类原先会将 E9 帧误判为 SQ9PD 改版 SWR 扫描的 7 B 回包，导致 270 B 桥接回复被截断。现在桥接通道打开时按 270 B 接收；桥接通道关闭时保留 SQ9PD 原有 7 B 路径，SWR 扫描不受影响。
- MAIN 的 E9 分派层也绕开 SQ9PD 的 7 B 分支。
- DISPLAY 逐字节接收 E9 时不再把尚未收齐的前缀当作短帧处理。
- 平台桌面空闲且没有 App 运行时，MAIN 周期状态帧降至约 4 Hz，为 USB 桥让出串口。App 启动、PTT 发射、心跳超时或退出平台时立即恢复全速。
- 桥心跳超时从 1.5 s 放宽至 4 s。DISPLAY 回复遇到串口忙时持续重试，期限为 2 s；`FSX.LOG` 记录每条回复结果和心跳统计。

## 版本、兼容与校验

平台版本字段保持 `0x00030106`，补丁字母不编码在字段中；About 页面与 `BUILD.ID` 显示 `v3.1.6l`。应用与模块 ABI `0x0301` 不变，已有 App 无需重新编译。DISPLAY 前 `0x2B40` 字节不变。相对 v3.1.5c，MAIN 与 DISPLAY 均有变化，因此两个模块都需要刷写。

| 文件 | SHA-256 |
|---|---|
| 中文 MAIN | `2a5aaa2717f66c50c7bc95fe4e9d7788b7761c14e245147a54dea63f8feb3c51` |
| 中文 DISPLAY | `4307dcf7178e84d219899c6ef33625c150e45f37a06796fcac95f091708d04a5` |
| 英文 MAIN | `a5dd5f4d02e557a07fe4f069c2ebe7740e2fe7da96652db52c4619591eec58ab` |
| 英文 DISPLAY | `3a83ea7a14fb5f1462c6c4c0be5fdb8bd71736973efc8a60976f84f2b2e765fc` |

## v3.1.6 开发过程

开发过程先修复 E9 桥帧分派与 DISPLAY 逐字节接收，再完善 MAIN 串口调度、桥心跳和 DISPLAY 回复重试；相关改动在 v3.1.6l 完成实机验证。

SWR 扫描与底栏自定义是 SQ9PD 的工作。本版修复了与其 7 B SWR 扫描回包的接收冲突，同时保留这两项功能。

## 历史版本：FSX v3.1.5c

FSX v3.1.5 将 DISPLAY 平台版本更新为 `0x00030105`，应用与模块 ABI `0x0301` 及全部表偏移保持不变；关于页和 BUILD.ID 显示 `v3.1.5c`。2026-12-10 通过实机测试（进入/退出、频谱与瀑布历史、频谱网格、ATT/IPO/DNF/AGC 面板、滤波器小窗、SD 卡原厂功能）。

开着频谱时不再整块保存 5 块帧缓冲（v3.1.4b 约 5 MB），只保存 B0/B1 和几段显示行：GR1 的 y=146..420（440,000 B，包含功能面板与频谱/瀑布历史），以及 FB2 的 y=215..420 网格行（329,600 B）。原厂频谱每帧只画新的一行、不会回放历史，网格和功能面板也只在状态变化时才画，所以这些行必须由平台保存。退出时在原厂第一帧画完、图层重新打开之前写回，写回后做 D-cache clean。SWAP.BIN 仍为 5,120,000 B，区域偏移不变。

实机计时（v3.1.5a 日志）：SD 写入约 0.5–0.7 s，读取约 0.19 s；进出耗时主要在进入/退出动画（约 3.3 s / 4.8 s）。

## 历史版本 v3.1.5 变更

- SWAP 掩码：普通 lean 页 `0x103`（B0/B1 + GR1 行带），频谱页 `0x303`（再加 FB2 网格行带），不支持的页面和 ROM 签名不符时仍为 full。旧版本写下的 `0x103`/`0x303` 头仍可读取。
- 行带写回失败（地址异常、读取或 CRC 错误）不再重启，只放弃这次的行带并在 `FSX.LOG` 记录 `W_SWAP_BAND`。
- 测试：DUMP stock/v17 的频谱、无频谱、旧头兼容用例；行带缺失、少一行、过早写回、不做 clean、面板起始行错误等变异；验证管线新增 `build_release.py` 哈希锁与发布 SFL 一致性检查。verify_pipeline 447/447，79 个变异全部捕获。
- 平台版本 `0x00030105`；最低版本声明为 `0x00030104` 的应用继续兼容。

# 历史发布说明：FSX v3.1.4b

v3.1.4 将 DISPLAY 平台版本更新为 `0x00030104`，应用与模块 ABI `0x0301` 保持不变。桌面首页图标仍在首帧前同步加载；空闲后台立即开始预读，优先下一页、上一页和其余页面，采用 1024 B 块并将单次慢卡读预算控制在 18 ms。触摸、按键或旋钮活动会取消当前后台读并关闭句柄；翻到未就绪页时，在提交翻页帧之前同步读完当前页图标，避免占位图逐个替换。

二级图标缓存仍借用 FB1，最多容纳 40 个 12,288 B 图标，即 480 KiB，小于 768,000 B 帧缓冲区；不改变应用内存池交接与应用启动/平台退出时的失效规则。每次预读最多打开一个应用文件，可与 `FONT.FXF` 共用原有 2 文件上限。DISPLAY 前 `0x2B40` 字节、23 个补丁点、`0x0301` 偏移、余量门槛和 cache 一致性模型保持不变。实机 HIL 尚待通过；`main` 仅在 v3.1.4b 通过实机测试后快进。

## v3.1.4 变更

- 缩短二级缓存预热并移除 8 循环延迟；空闲时用 1024 B 块预读下一页，再读上一页和其他页面。测试模型中的单块最大读取耗时为 17.625 ms，低于 18 ms 预算。
- 有触摸、按键、旋钮输入、动画或 SWAP 后台 I/O 时立即取消预读；翻页时同步补齐当前页未完成图标，并在一帧内呈现完整图标。
- v3.1.4a 仅在动画 I/O 空闲且 SWAP ready 后允许 FB1 作为二级图标缓存；新增 full SWAP pending、冷页及往返翻页完整帧测试，平台版本仍为 `0x00030104`。
- v3.1.4b 在顶部横条局部重画前恢复完整 78 行背景，并按整屏渐变位置填充，避免半透明背景和旧文字累积；横条提交区域覆盖第二行圆角条的全部像素。
- 首屏同步加载保持不变。应用返回后仍同步恢复当前页，并从新页面状态恢复后台预读。
- 频谱模式下，实时 `SNAPSHOT[0x22]` 或缓存 `RADIO_INIT_BUF[0x22]` 命中 `0xC0` 模式位时强制选择 full SWAP，完整保存帧缓冲，修复 lean 退出后频谱历史区变黑的问题；普通兼容页面仍可使用 lean。`swap_lean_runtime_ok()` 位于常驻 `FSX_AUX`，冷区余量门槛不变。
- 合入 W7c 统一调度器单元测试，新增 17 个用例覆盖依赖阻断、历史耗时排序、多槽公平性、并发与内存准入、资源计划边界和 manifest 校验。
- 平台版本为 `0x00030104`，ABI `0x0301`；未改变首段保护范围、补丁点、偏移、内存余量门槛或 cache 一致性检查。

# 历史发布说明：FSX v3.1.3a

v3.1.3a 保持 DISPLAY 平台版本为 `0x00030103`，ABI `0x0301` 不变。SWAP 采用 lean 模式时仍完整保存 B0/B1，仅省略五个帧缓冲与 A 尾段；退出前校验 B0/B1，关闭 VDC 图层并清空五个 FB，再等原厂首帧重绘后解层。运行时 ROM 签名或屏幕状态不匹配、或以 `FSX_SWAP_LEAN=0` 构建时，继续使用原八区完整 SWAP。SWAP 头长、区域表偏移与文件预分配尺寸保持不变，模式和掩码复用 `entry_id` 高位保留空间。新增进入/退出时序日志，并减少动画验证期间的解码与插件扫描寻址。实机 HIL 尚待通过；`main` 仅在实机 HIL 通过后快进。

## v3.1.3a 紧急修复

- `load_cold_code()` 在冷代码 CRC 通过后、首次调用冷区函数前，先 clean D-cache、失效 I-cache/分支预测器并执行 DSB/ISB；扩展段、模块、应用和退出清区路径均按“写入→同步→执行”审查。
- A 尾段内存池起点改为冷扩展结束后的 64 字节对齐地址，应用池与运行中的 SWAP/退出代码不再重叠。
- R9Machine 默认启用可执行代码 cache 一致性模型，覆盖冷区/扩展段/模块/应用首次取指，并加入对应的顺序与 I-cache 反向变异。

## v3.1.3 修改

- SWAP 区域仍用同一 192 B 头、8 项区域表与固定文件偏移；lean 保存 B0/B1，跳过五个 FB 和 A 尾段。退出时重新校验 B0/B1，随后清零五个 FB 并由原厂 UI 重绘；B2 频谱/瀑布数据保留。
- 使用 `entry_id` 高位记录模式及区域掩码，兼容无标志的 v3.1.2 SWAP 头（按全区处理）；设备 ROM 签名和屏幕模式检测失败时退回 full。
- 日志增加 SWAP 读写、CRC、seek、动画验证/播放、模块/冷段加载和首帧重绘计时。动画验证仅检查帧边界并串流 CRC，不在验证阶段逐帧解码。
- 插件目录扫描一次读取 FXV3 头；平台包与运行时版本更新为 v3.1.3，子表 ABI `0x0301` 与偏移不变。
- 离线仿真及构建不替代实机 HIL；通过实机 HIL 后再快进 `main`。

# 历史发布说明：FSX v3.1.2

v3.1.2 将 FSX v3.1.0 与 **BD8DIN v3.0.2** 合并，吸收上游固件、RTOS、UART、SUB DIAL 桌面、FT8/FT4/JS8 与 CW Skimmer 更新。平台版本为 `FSX_V3_PLATFORM_VERSION = 0x00030102`（`FSX v3.1.2`），应用与模块 **ABI 保持 `0x0301` 不变**，默认最低兼容平台仍为 `0x00030001`；DISPLAY 前 `0x2B40` 字节不变，保留 23 个补丁点。

## v3.1.2 合并内容与用户决定

- **合入 BD8DIN v3.0.2**：桌面支持 SUB DIAL 跨页选择和按压启动；同步 RTOS waiters、12 kHz 重采样、截图与 UART 修复及 NORTi 栈对齐；采用新版 FT8 深解码和 CW Skimmer 双帧渲染。MAIN 的 `PB` CAT 拦截已移除。
- **按用户决定移除插件层护栏**：不再按系统路径拒绝插件文件写入，也不再检查非空指针的地址范围、映射、权限或保留区；字符串终止/长度、路径盘符/根边界/格式/长度、空指针和零长度等参数检查继续有效。调用方负责提供可访问缓冲并保护 UI、SWAP 与其他系统资源。任务创建允许调用方管理的 B0 静态栈，不要求从 `mem.lease()` 分配，入口范围不由平台验证。
- **保留 v3.1.0 实机修复**：BACK 分级与只停发射、30 s TX 租约上限、`get_live_state()` / `valid_mask`、退出同步等待者唤醒、字库/图标恢复、`stat`/`rename`/`move`/`rmdir`/`mkdir` 幂等语义、ROM 签名安全降级及 ABI 偏移。
- **验证与交付**：公开回归清单移除了只证明已撤销护栏的断言，其他文件系统与内存/引导断言保留；`release/` 不含测试应用，HIL 树单独附带测试应用及 BD8DIN 插件。四份 SFL 的哈希锁定在 `tools/build_release.py`，发布文件校验和见 `release/SHA256SUMS.txt`；被删除的护栏断言逐条列在 v3.1.2 合并提交说明中。

## 历史：v3.1.0 平台修复摘要

- **基于 BD8DIN v3.0.1 上游功能**：集成 `scope` 800-bin RSPI2 频谱采集环、经 MAIN C4 网关的统一 ASCII CAT RPC、2 并发文件配额（`FONT.FXF` 惰性让出）、2.0 s BACK 宽限与 `set_back_mode`、按键透传与 `beep`、NORTi 三点 VFPv3-D32/NEON 上下文切换、4 槽代数句柄同步原语、UTC 时区偏移修正及 UART/编码器实机稳定性修复。
- **文件系统实机修复**：路径统一规范化为 `I:\...`；`fs.stat()` 对打开中的文件读取 RAM `FILE* + 0x2C` 长度；`fs.rename()` 同目录调用 `FAT_RENAME`（单级文件名）、跨目录调用 `FAT_MOVE`（`0x60473914`）；`fs.remove()` 拒删打开中文件并支持删除空目录（补丁点 `0x6046BF0C`）；`fs.mkdir()` 对已存在的受保护目录（含 `I:\FTX-1\APP`）幂等返回 `FSX_V3_OK` 且不写误报日志。
- **退出资源恢复**：在模块退出与壳层清理双重挂起 `UI/FONT.FXF`（`suspend_file()`），并在回桌面之前通过 `desktop_recover_resources()` 校验/恢复系统字库与当前页主缓存图标。
- **历史 v3.1.0 文件系统保护行为（v3.1.2 已按用户决定移除路径写保护）**：BACK 按键只停止受控发射/CW/SWR 而不关闭 RX 音频环；长按 BACK 保持健康应用回桌面、硬卡死重启、孤立长按不重启的分级处理；`tx.start()` 租约在 API 层与 `fsx_tx` 底层强制设上限 30 s；移除 `get_state_ex()` 伪造默认值并新增 `radio.get_live_state()`；应用退出先唤醒同步等待者再 join 任务；新增 ROM 序言签名校验（不匹配时安全降级）。
- **测试体系已公开**：仓库公开离线仿真测试、契约探针、48 项故障变异检查及可移植构建验证流水线（`impl/verify_pipeline.py`、`impl/mutation_checks.py`、`docs/TESTING.md`）。

## 历史：BD8DIN v3.0.1 原作工作（最初合入 v3.1.0）

- **RF 频谱流接口（`ctx->scope`，`FSX_V3_CAP_SCOPE` bit 17）**：挂钩 DISPLAY RSPI2 频谱路径（`0x6044500C`），在 `AD` 保留区提供 4 槽 800-bin 频谱采集环（`rx_enable`/`rx_read`/`stream_info`），未开启时零开销直通原厂，应用退出或急停时自动关闭。
- **统一 ASCII CAT RPC 与电台状态修复（`ctx->radio.cat_rpc`，`FSX_V3_CAP_CAT_RPC` bit 18）**：
  - MAIN（RX651 C4 段）新增统一 ASCII CAT RPC 网关（`FSX_OP_CAT_REQ = 0x0C`）及 35 字节 `0x43` 响应分块，同时保留旧版控制操作码兼容；在 MAIN 侧显式拦截 `PB`，其余合法 ASCII CAT 指令转发至原厂 `stock_cat_dispatch()`（见 `docs/CONTRACT-V3.md` X3 信任边界说明）。
  - 修复 `radio.get_state_ex()` 未按 `active_vfo` 切换 VFO-A/B 模式的问题，移除无 GPS 时的 `"PM01"` 硬编码（改为空串 `""`），并新增实时发射功率表 `po_meter_raw` / `po_meter_valid`（结合 UART 状态帧及 MAIN 偏移 32 遥测）。
- **文件系统扩展与 2 并发文件配额（`FONT.FXF` 惰性让出）**：
  - 新增 `fs.mkdir()`、`fs.remove()`、`fs.rename()`、`fs.stat()`（经 `opendir`/`readdir` 读取 FAT 目录项，不消耗文件句柄）和 `fs.tell()`；`remove` 与 `rename` 保持系统受保护文件检查。
  - 打开第 2 个并发文件时临时让出 `UI/FONT.FXF` 句柄（保留 RAM 索引与字形 LRU 缓存），使应用可同时打开 **2 个文件**；并发数回落至 `< 2` 且出现字形未命中时按需重开。
- **BACK 宽限延长与按键/蜂鸣控制**：
  - `BACK_GRACE_TICKS` 从 30 tick（300 ms）延长至 **200 tick（2.0 s）**。
  - 新增 `input.set_back_mode(0=EXIT / 1=KEY)`（长按 BACK 始终保留为平台强退）、`input.set_key_passthrough(mask)` 与 `input.beep(1..3)`；应用进出时自动复位。
- **完整 VFPv3-D32 / NEON 多任务上下文切换**：
  - 挂钩原厂 NORTi 三点上下文切换点（`0x604BF700`、`0x604BF880`、`0x604BF9B4`），升级 `fsx_v3_task.S` 至 `.fpu neon`，为最多 6 个并发任务保存/恢复完整 `d0-d31` + `fpscr`（无状态表或 `curr_tid == 0` 时回退至栈保存）。
- **受管 RTOS 信号量与事件标志（`FSX_V3_CAP_RTOS_SYNC` bit 19）**：
  - 校验全部 4 个 `*_flg` 及 4 个 `*_sem` ROM 序言后，提供 4 槽代数句柄 `sem_create`/`delete`/`wait`/`signal` 与 `flg_create`/`delete`/`set`/`clear`/`wait`（跨重载复用平台持有的 `kernel_flg_ids[4]`），并在后台任务 join 屏障完成后统一清理。
- **UTC 时区偏移修正与 RTC 节流**：`sync_rtc_anchor()` 扣除原厂时区偏移（`0x607C01C4`）并将 I2C RTC 轮询节流至 ~1 Hz，确保 `utc.get_utc_sync()` 无锁安全。
- **前向兼容子表布局**：`fsx_v3_ctx` 各子表末尾保留 `reserved[]` 槽位。
- **实机稳定性与关键修复**：
  - 挂钩原厂 DISPLAY V0110 串口发送与编码器队列（`0x604146B4`、`0x604147E0`、`0x60414D50`、`0x60414E54`、`0x60415360`），原子化抢占 `[0x607C02BD]` 并消除发包后覆盖 ACK 与空位图信号量泄漏问题；新增串口 TX 自愈看门狗（`0x60415470` 复位）及 10 分钟屏保帧（`0x7B`）自动 `0xE4` 唤醒。
  - 未声明占用时，`fsx_enc_hook` 将 `MAIN_DSP`（编码器 4）直通原厂音量调节。
  - 移除 RTOS 同步热路径中的全局资源锁；修复 `api_blit_rect` 行步长导致的频谱图花屏、`DATA-U` 二次发射失败、`ui_tid` 保护与 6 点校准 SWR 曲线。
- **已迁移应用（`apps/cw_skimmer/`、`apps/ft8/`）**：
  - **CW 译码器（`CW.ftx1app`）**：基于 FSX v3.0.1 重构双语界面，支持双瀑布图 RF+AF 频谱、多通道解码与硬件 CW/音频 TX。
  - **FT8 / FT4 / JS8（`FT8.ftx1app`、`FT4.ftx1app`、`JS8.ftx1app`）**：迁移至 ABI `0x0301`，支持双语界面、CAT RPC 与 TX/RX 环安全控制；JS8 Normal 词典由 `apps/ft8/build_js8_dictionary.py` 生成 256 个分页文件（`FTX-1/APP/DATA/js8/JSC/00.BIN..FF.BIN`）。

## 历史：v3.1.0 合入与平台集成细节

- **FXP MAIN C4 段协同重定位**：将 FXP MAIN 增量 C4 段定位在 `0xFFF7C880..0xFFF7D4E4`（实际写入 `0xFFF7C880–0xFFF7CD6F`，1,264 B），严格排在 `mic-func-cjk` 迁移区间（`0xFFF7C600..0xFFF7C869`）之后互不重叠，保留中文 MAIN 全套配方并通过中文/英文双语构建锁哈希校验。
- **中英文平台基线与 10 个内置应用重建**：同步中英文 `FSX.ftx1sys`、10 个平台应用包及可复现 `tools/build_release.py`（锁定 FSX v3.1.0 四份发布 SFL 哈希）。
- **合约强化与未知字段回归防护**：修补 `CONTRACT-V3.md` / `CONTRACT-V3_en.md`（X3 CAT RPC 转发边界与 X1 30,000 ms 硬钳位）；加固 `impl/contract_checks/verify_v31.py` 及固件变异检查（新增 `w2c-fake-defaults` 检测 `get_state_ex()` 伪造默认值）。
- **实机文件系统问题全量修复与路径语义统一**：
  - 统一通过 `v3_normalize_path_pair()` 将正/反斜杠及大小写混写路径规范为原厂 `I:\...`；
  - `fs.stat()` 对处于打开中的文件直接读取原厂 `FILE* + 0x2C` 长度（解决未 `fclose` 时读取到旧目录项长度 0 的实机问题）；
  - `fs.rename()` 同目录切分单级文件名调用 `FAT_RENAME`、跨目录调用 `FAT_MOVE`（`0x60473914`），解决完整路径传给 `FAT_RENAME` 返回 `-7` 的实机问题；
  - `fs.remove()` 拒绝删除打开中的文件（`FSX_V3_E_BUSY`），并新增受 `fsx_allow_rmdir` 门控的补丁点 `0x6046BF0C`（总补丁点 23 处）支持删除空目录、拒绝非空目录；
  - `fs.mkdir()` 对已存在的目录（含 `I:\FTX-1\APP` 根目录）幂等返回 `FSX_V3_OK` 且不写 `deny write` 日志（消除 FT8/JS8 启动时的误报日志），仍拒绝不存在的受保护目录及受保护文件。
- **应用退出后字库与图标消失的实机根因修复**：
  - 在应用返回入口与壳层退出清理双重调用 `FONT.FXF` 句柄挂起（`suspend_file()`），防止 `close_all_plugin_fds()` 关闭应用重开的 `FONT.FXF` 句柄后留下悬空 `FILE *` 指针并破坏复用同槽位的 `.ftx1app` 图标读取；
  - 在回到桌面之前通过 `desktop_recover_resources()` 校验并按需恢复系统字库（`recover_system()` + 图集回退）及同步预加载当前页主缓存图标。
- **`RATEPROBE` 修复与公开测试体系对齐**：`apps/rateprobe/` 改写至 `DATA\RATEPROBE\RATEPROBE.CSV` 与 `RATEPROBE.LOG`，检查全部 I/O 返回值并在失败时显示错误码，同时增加 `utc.now_us` 与 `PMCCNTR` 实时时间参考；`R9Machine` FAT 仿真模型严格对齐原厂 DISPLAY V01-10 反汇编语义；清理 `impl/test_verify_pipeline.py` 既有 `KeyError`；新增 48 项故障变异检查（含 `w2c-fake-defaults`、`w2d-exit-resource-recovery`、`w2e-mkdir-existing-protected`）。
- **公开测试体系与双语文档补全**：去隐私化测试脚本与契约探针；新增 `docs/TESTING*.md`、`docs/ARCHITECTURE*.md`、`docs/DATA-SOURCES*.md`、`docs/DEVELOPER-GUIDE*.md`，并由 `tools/gen_api_reference.py` 基于 `apps/fsx_v3_api.h` 自动生成完整的 `docs/API-REFERENCE*.md`（覆盖 113 个 ABI `0x0301` 函数）。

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
