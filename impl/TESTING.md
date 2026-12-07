# FSX-R9 测试与实机放行

在仓库根目录运行时，测试命令统一使用工作区内的临时目录和 Python 3（完整使用说明见 [`docs/TESTING.md`](../docs/TESTING.md)）：

```sh
TMPDIR=$PWD/tmp python3 impl/run_tests.py quick --changed-since /path/to/baseline --jobs 10
TMPDIR=$PWD/tmp python3 impl/run_tests.py smoke --jobs 10
TMPDIR=$PWD/tmp python3 impl/run_tests.py full --jobs 10
```

`quick` 运行影响分析选出的用例、安全集和 `audit_r9.py`；没有基准目录，或遇到未登记路径/函数时，会回退到 full。`smoke` 固定运行快速冒烟集和审计。`full` 运行全部 unittest 用例（数量见 `run_tests.py` 的 `EXPECTED_UNITTEST_CASES`）和审计。三套件都支持 `--no-cache`；对比结果或需要重新验证时使用它。

## 实时进度与看门狗状态

每个用例结束时立即打印 `[完成数/总数] 状态 用例名 耗时 | 运行中 N | 已用时间 | 预计剩余`；预计剩余按 `test_stats.json` 历史耗时、当前运行时长和并发数估算。运行期间每 30 秒列出活动用例和已运行时长，超过历史耗时两倍会标记“超时风险”。失败一经发现即打印该用例日志末尾 30 行。

运行状态每轮调度循环原子写入 JSON，默认路径为 `$TMPDIR/status/<run-id>.json`，也可用 `--status-file PATH` 指定。状态含套件、开始时间、用例总数/完成数/通过/失败/跳过、活动用例及开始时间、预计剩余，以及最近失败的日志路径和末 20 行。可在运行中读取：

```sh
TMPDIR=$PWD/tmp python3 impl/run_tests.py status tmp/status/<run-id>.json
```

结束摘要列出最慢 10 项、最长单项占用的用例耗时比例和每个 worker 槽位的忙碌时间/利用率。`test_run_tests_memory.py` 也覆盖状态计数、活动用例及历史耗时 ETA 的估算。

## 调度与缓存

每个 unittest 用例和 `audit_r9.py` 各自在独立进程运行。用例按历史耗时从长到短排队，`--jobs` 是并发上限，默认值为 CPU 数减 2（至少为 1）。每个进程都带 `ulimit -v 16000000`。调度器每 0.5 秒统计本机测试进程及其子进程的 RSS，也纳入 `unittest`、pytest 和本调度器启动的其他测试进程。每次准入新用例前，都会重新读取实时 `MemAvailable`。`--mem-reserve-gb` 指定系统预留内存，缺省为 4 GiB，也可用 `FSX_TEST_MEM_RESERVE_GB` 设置；启动阈值为预留值加 2 GiB，预留值是 RSS 预算的硬下限。实际 RSS 预算是 `min(配置预算, max(0, MemAvailable - 预留值))`，其中配置预算由 `--mem-budget-gb` 指定，缺省为启动时 `MemAvailable - 预留值`。准入还要求当前测试 RSS 加待启动用例历史峰值不超过该实时预算。结果 JSON 记录运行开始和准入期间的最低可用内存及本轮预留值。单进程超过 4 GiB 会记录警告。

`test_run_tests_memory.py` 覆盖缺省 4 GiB 预留、6 GiB 启动阈值、显式 20 GiB 预留时的 22 GiB 启动阈值，以及实时预算上限，不依赖宿主机当前内存状态。结果 JSON 记录启动时与准入期间最低 `MemAvailable`，以及观测到的最低实时预算上限。

full 调度按历史耗时从长到短提交任务。关键用例保持普通进程优先级，其他 worker 以 `nice 10` 运行；所有 worker 仍在进程启动前设置 `ulimit -v 16000000`。字体覆盖用例拆成一个字符覆盖检查和四个字符串绘制分片；每片遍历一个互斥的源字符串索引子集，合计覆盖全部来源字符串和两种字体尺寸，保留原有 `rendered > 3000` 总量门槛并逐片核对绘制调用数。四片历史首次运行前按 200 秒估算排队。优先级集合和命令构造由 `test_worker_priority_reserves_normal_nice_for_longest_cases` 覆盖。该策略用于减少短用例与长 Unicorn 仿真争抢 CPU 的时间。

资源循环用例保留全部往返和资源断言，旁路只绘制像素的启动/退出动画循环：20 次 R12 APP/SWAP roundtrip、22 次 v3 kernel semaphore 重入、10 次 PROBE relaunch，以及 DEMO 一帧应用的反复 launch/draw/back。动画播放、入口和退出时间线、损坏动画回退仍由 `test_23`、`test_25`、`test_67`、`test_69`、`test_70`、`test_72`、`test_73` 覆盖。

## v2.0 发布前测试清单

### T2 本轮离线执行记录（2026-12-04）

新增 `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_malformed_package_matrix_is_logged_and_desktop_remains_live`，经真实桌面启动路径注入截断、未知魔数、载荷 CRC、文件尺寸、BSS 上限、ABI 和入口偏移七种包；逐项核对失败状态非空、应用不保持 active、应用文件句柄归零，并在全部拒绝后成功启动有效空应用。**现状差异**：未知魔数在桌面扫描阶段被丢弃，因而没有对应 `FSX.LOG` 行；其余六种均产生日志。未知魔数日志需要固件侧决定是否补齐。

`run_tests.py` 的正常优先级集合现按本次 `test_stats.json` 的历史时长自动选择前 11 项；无历史值时使用用例耗时提示和 60 秒缺省值。调度排序和 worker nice 行为均有单测。

专项验证通过：中文构建；动态优先级两项单测；畸形包桌面矩阵单测（66.8 秒）；`smoke --jobs 12 --no-cache` 为 18 项通过、0 项失败，wall 182.10 秒、最长单项 181.17 秒。尚未完成全量流水线、混合十应用三轮单次会话 soak、全部资源上限耗尽、完整 gfx/fs/mem/sys/radio/audio 参数矩阵及新矩阵专属代码变异验证。相关风险仍列为发布前缺口，不能据此宣称发布测试全通过。

| 发布风险 | 当前覆盖 | 状态/边界 |
|---|---|---|
| 全部应用连续轮换浸泡 | `test_r12` 的插件轮换、`test_probe` 的 10 次重启、v3 桌面生命周期测试 | 已有分段浸泡；尚无一次覆盖全部插件的超长混合轮换 soak，发布前建议补一轮 HIL 长跑。 |
| 内存池、文件句柄、任务、信号量耗尽 | 池 canary/可用量、FD 配额与泄漏回收、v3 task/sem 生命周期及能力拒绝 | 已有池/FD/有限任务和信号量检查；完整逐项逼近每个资源上限并验证耗尽恢复仍缺。 |
| 损坏/恶意包：头、CRC、尺寸、BSS、版本 | `test_v3` 格式边界、头/载荷 CRC、尺寸/能力、format/ABI 版本；BSS 正好占满 B0 与超 1 字节负例；运行时模块 CRC；桌面拒绝旧 FXP2 | 常见边界已有离线仿真；恶意段交叠/组合仍需扩展负例。 |
| v3 接口参数边界与非法值 | v3 runtime、画布几何、包边界与加载失败用例 | 部分已有；需要对每个公开 API 的空指针、越界地址、长度极值和非法枚举建立矩阵。 |
| SD 中途拔出或写满 | DMRDIAG 中途移除/重试、缺卡、短写/打开/关闭/回读故障 | 中途移除和 I/O 故障已有模拟；“卷满”独立故障注入缺失，实机拔卡/写保护/容量边界只能 HIL。 |
| 中英双语 | 中英构建、语言绑定 manifest、英文副本 smoke、双语界面错误消息 | 已有自动覆盖；设备菜单与字体实显需 HIL 确认。 |
| 慢卡 | `test_69` 慢 SD I/O 预算及进度、SWAP 预算测试 | HIL 清单：分别准备 10 个和 40 个有效应用，测量并记录进入桌面的时间；同时检查真实低速/碎片化 SD 卡吞吐。仿真不计 FAT 文件打开及目录遍历耗时。 |
| 动画缺失或损坏 | `test_25` 缺失/损坏动画回退、`test_67` CRC/尺寸/空帧拒绝 | 已有仿真。 |
| 长时间运行 | `test_r12` 20 次强制返回、桌面 22 次重入、PROBE 10 次重启 | 已有定量循环；持续数小时的设备 soak 仅能 HIL。 |
| 应用卡死后强制退出 | v3 任务超时与平台 reboot fallback 仿真 | 已有超时回退验证；目标机 RTOS 的真实挂死/看门狗/电源键恢复只能 HIL，`ter_tsk` 能力仍未解析。 |

缺失项的发布前动作：增加 v3 API 参数负例；模拟卷满并确认文件句柄回收；在设备上完成全应用混合轮换、慢卡、真实卡拔出及卡死恢复。需要固件新增能力的事项应交 F 路评估；本清单不声称已经通过设备测试。

## 完整验证流水线

在源码根目录运行一条命令完成构建、全量验证、英文副本 smoke、变异和 manifest 检查：

```sh
TMPDIR=$PWD/tmp FSX_TEST_MEM_RESERVE_GB=4 python3 impl/verify_pipeline.py run --jobs 26
```

步骤图按依赖启动中文和英文构建及英文副本准备；构建完成后，中文 full 与英文副本构建并行。`--jobs` 是全局槽位数，默认 CPU 数减 2、无上限；full 使用 `jobs-2` 个槽位，英文副本 smoke 使用 2 个槽位；其余变异/探针步骤在可用槽位内运行。内存预留读取 `--mem-reserve-gb` 或 `FSX_TEST_MEM_RESERVE_GB`，默认 4 GiB；启动门槛为预留值加 2 GiB，保留线为预留值。每个子进程设置 `ulimit -v 16000000`，日志在 `tmp/pipeline/logs/`，原子状态文件在 `tmp/pipeline/state.json`。

`impl/run_tests.py full` 已包含 `test_v3.py`、`test_v3_runtime.py`、`test_font_runtime.py` 和离线 `test_probe` 的 unittest 用例，因此流水线不重复单独运行这些专项。`apps/test_probe_unicorn.py` 的各项检查由 `test_probe_unicorn_suite.py` 拆成独立用例纳入 full 并行调度，流水线也不再单独运行。`mutation_checks.py` 的 `TARGETS` 中每一项 mutation 各自为可重跑步骤（清单自动读取，新增变异无需改流水线）；失败不会取消其他独立步骤。指定 `--retry-failed tmp/pipeline/state.json` 会复用上次成功步骤，只重跑失败和因依赖失败而阻塞的步骤。运行中可用 `impl/verify_pipeline.py status tmp/pipeline/state.json` 查看状态。

流水线检查中文和英文 `FSX-R9-manifest.json`：每个 exact diff 必须落在 manifest 的登记写入范围内，差异不得进入 `[0x6052C66A, 0x6052F14A)`，最低差异地址和 6 个保护范围会列入状态外的 manifest-check 结果；同时要求 SFL CRC 标记有效且 `BUILD.ID` 所含 SFL SHA-256 与 manifest 一致。构建结果含 `__DATE__`（关于页），需要与已交付 SFL 逐字节比对时设 `SOURCE_DATE_EPOCH` 为原构建日期。流水线汇总并列出各步实测耗时之和（同轮串行等效耗时）和并行总耗时。

每个并发槽位复用一个独立沙盒；沙盒内容在该槽位的用例间保留。沙盒复制 tools/、samples/ 和 device-logs/；v3 包边界检查只复制所需的应用、PROBE、DEMO3、运行时模块 ELF，其余 tmp/ 内容不共享。每例的输入指纹包含测试模块、SFL、应用与 SD 包、构建脚本、影响映射及调度器哈希。只有相同指纹上一次通过的用例会显示为 `cached-pass`。缓存和运行结果保存在 `TMPDIR` 指向的目录中，测试时长与峰值 RSS 保存在 `impl/test_stats.json`。

## 实机放行

运行结束会打印本次改动的实机放行结论，规则如下：

- **危险改动必须先 full 通过**：触及 NOR/Flash 擦写、引导保护区、前 `0x2B40` 字节、`hooks.S` 接入点或 `build_r9.py` patch site；NVM/EEPROM 写入；发射或功率路径；MAIN、IFDSP、DSP 固件；SWAP 区域布局或恢复失败重启兜底逻辑。SWAP、功率、NVM/EEPROM、NOR/Flash 标签会按危险处理。
- **一般改动 quick 通过即可上机**：插件、桌面与界面绘制、About、字体、动画、文档、测试代码，以及不属于上述危险类别的平台函数。随后在后台补跑 full 并补报结果。
- 改动分析使用 `--changed-since <基准目录>` 比较源快照。`fsx.c` 按 C 函数解析，汇编按标签解析；变更文件/函数没有登记，或函数级解析无法覆盖文件级改动时，会回退 full 并按危险处理。
- 影响比较忽略根目录下生成的 `out/`、`tmp/` 与 Python 缓存目录；生成的 SFL 和 SD 包仍参与结果缓存指纹。基准目录应是源码快照。
- 未提供基准目录时，按危险改动处理。`smoke` 是诊断套件，不能单独放行危险或无法判定的改动。

`audit_r9.py`、SWAP test_55 和检查 NOR 写入调用的 DMRDiag、SYSINFO、AUDIOCAP 用例会始终进入 `quick`。`mutation_checks.py all` 分三批运行五项变异检查，每批最多两个独立子进程。
