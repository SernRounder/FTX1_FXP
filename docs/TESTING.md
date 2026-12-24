# FTX-1 显示固件测试指南

本文说明日常快速验证、交付前完整管线、资源计划和测试分层。逐用例分层清单见 [`impl/TEST_TIERS.md`](../impl/TEST_TIERS.md)。

## 日常开发：quick/dev

在仓库根目录运行 `run_tests.py quick --changed-since <基线目录>`。基线必须是改动前的完整仓库快照；quick 先构建中英文 DISPLAY，再依据 `impl/test_impact.json` 选择受影响用例，结果缓存默认开启，未登记或危险改动会回退到全量用例。未提供 `--changed-since` 时，改动无法分析，quick 会按全量用例运行。

```sh
export TMPDIR="$PWD/tmp"
export FSX_TASK_TMPDIR="$PWD/tmp"
export FSX_TEST_TIER=dev
cp -a release-root tmp/quick-baseline-v315
bash -c 'ulimit -v 16000000; exec python3 impl/run_tests.py quick --changed-since tmp/quick-baseline-v315'
```

基线快照应在本轮修改前创建并保留。没有基线时仍可运行 `quick`，但它会选择所有用例。本项目刻意不支持 `FSX_QUICK_BASELINE` 或其他默认基线环境变量；基线由命令显式指定，可避免误用过期快照，也让本次影响分析可复现。

不要用一个 `python -m unittest` 进程串行执行多条用例。需要挑选多条用例时使用 `run_tests.py` 的并行调度器，或让每条用例在各自的独立进程中运行。调度器、资源规划和 manifest 单测归入 `platform`，并始终加入 `quick` 且绕过结果缓存执行，以便测试基础设施改动能在日常验证中及时发现。

## 交付前：full

完整管线会构建中英文版本、并行运行每条 platform/apps 用例、构建独立英文副本并逐条运行 smoke、执行审计和全部变异。所有这些任务共享一个自适应任务池；`--jobs` 省略时按 CPU、cgroup 配额、近期系统 CPU 占用、可用内存和用例历史 RSS 自动决定并发度。

```sh
export TMPDIR="$PWD/tmp"
export FSX_TASK_TMPDIR="$PWD/tmp"
export FSX_TEST_MEM_RESERVE_GB=20  # 与本机常驻模型共享内存时
export FSX_STOCK_BASELINE_SFL=/path/to/official/FTX-1_DISPLAY_V0110.SFL
export FSX_ZH_BASELINE_SFL="$PWD/release-inputs/baselines/zh/FTX-1_DISPLAY_V0110.SFL"
export FSX_EN_BASELINE_SFL="$PWD/apps/tmp/sq9pd-v35/FTX-1_DISPLAY_V0110.SFL"
export FSX_FONTS_DIR=/path/to/locked/fonts
export FXP_ZIG=/path/to/zig-0.14.1/zig
export FXP_RX_TOOLCHAIN=/path/to/gcc-rx-elf-13.2.0/bin
bash -c 'ulimit -v 16000000; exec python3 impl/verify_pipeline.py run'
```

流水线要求所有官方 DISPLAY 基线、字体和工具链输入齐全；缺失输入会以非零状态退出，不能按 `SKIP` 通过。运行状态写入 `tmp/pipeline/state.json`，各用例结果写入 `tmp/pipeline/{platform,apps,smoke}.json`，逐用例耗时、峰值 RSS 和启动时实际并发度汇总在 `tmp/pipeline/case-summary.tsv`。历史测试耗时和 RSS 记录在 `impl/test_stats.json`。

查看状态或只重试失败任务：

```sh
python3 impl/verify_pipeline.py status tmp/pipeline/state.json
bash -c 'ulimit -v 16000000; exec python3 impl/verify_pipeline.py run --retry-failed tmp/pipeline/state.json'
```

## 资源计划与分层

启动时会打印一行 `RESOURCE_PLAN`。默认系统预留内存为 `max(4 GiB, MemTotal 的 15%)`；可用 `FSX_TEST_MEM_RESERVE_GB` 或 `--mem-reserve-gb` 调整。`--jobs` 或 `FSX_TEST_JOBS` 可手动覆盖检测值；超过检测值会警告后照常运行。运行中按实时 `MemAvailable` 暂停新任务，worker 默认受 `ulimit -v 16000000` 限制；可用 `FSX_TEST_ULIMIT_KB` 配置。

用参数模拟 8 核、16 GiB 协作者机器，只打印计划而不启动测试：

```sh
FSX_TEST_MEM_RESERVE_GB=4 python3 impl/verify_pipeline.py run \
  --assume-cpus 8 --assume-mem-gb 16 --plan-only
```

`quick` 默认使用 `FSX_TEST_TIER=dev`，昂贵的循环回归各执行 5 轮；完整管线默认 `full`，保留 22 次重入、20 次 BACK 往返和 10 次 PROBE 重启。也可显式设置 `FSX_TEST_TIER=dev|full`。慢速 SD 时间线仍覆盖同样的进度、首帧预算、动画阶段和画面完整性断言，但把每字节模拟周期从 12 降到 4，以保留慢卡阻塞情形并缩短等待。

| 层级 | 入口 | 用途 |
|---|---|---|
| `quick` / `dev` | `impl/run_tests.py quick` | 日常改动分析、缓存、两种语言构建和受影响回归 |
| `full` | `impl/verify_pipeline.py run` | 交付前完整测试与变异门禁；platform 与 apps 均需通过 |
| HIL | 真实电台 | LCD、触摸、音频 DMA、UART/RF 与看门狗等实机行为 |

## 变异检查

`impl/mutation_checks.py` 单独运行时也使用相同资源计划；`all` 按自适应并发度启动。仿真器钩子变异直接复用已构建产物；源码变异在隔离副本中构建，再要求目标断言捕获故障。调度依赖、耗时排序和资源并发下限变异会在隔离测试基础设施副本中运行对应单测。完整管线把每项变异作为单任务放入共享池。

## Bridge 诊断日志采集

采集 `I_BRIDGE_*` 日志时，建议桌面保持至少 70 秒，并在诊断刷新后保持至少 2 秒连续安全空闲。`I_BRIDGE_ON` 是 session marker，单独入队不会解锁写盘；非 marker 活动事件才会设置活动标志。`I_BRIDGE_PATH` 最早在 60 秒诊断周期后入队，日志队列每 10 秒最多落盘一条。若要同时看到 `I_BRIDGE_ON` 和后续诊断行，应为队列间隔再留出至少 10 秒，并避免 SWAP、动画、插件运行和活动 SD 写入打断安全空闲。短于 60 秒的会话没有 bridge 行，不足以证明日志回归。该采集方式不修改 logger，也不放宽 FFLUSH 断言。

## App 验证范围

应用策略扫描、宿主 API 仿真、Unicorn 装载测试和 HIL 检查清单见 [`APP-DEVELOPMENT.md`](APP-DEVELOPMENT.md)。本指南继续说明平台完整管线、资源计划、变异门禁和显示层全屏对照，不重复应用级测试细节。

## 显示层、退出与保存区变更回归

修改 SWAP、退出清理或显示保存区前，先为原始转储状态建立基准，并逐层做全屏对照。每种状态都要覆盖频谱开启、频谱关闭、菜单和弹窗页面；从应用进入平台再退出后，采集各层并与同状态原始基准逐像素/逐行比较，不能只检查最终合成画面或局部截图。差异必须落在本次变更明确声明的保存带内，否则不得验收。未有实机对照时，标注为离线验证，不得写成设备已验证。

在变更相关输入或构建产物后，重新核对官方输入哈希、字体锁和发布清单；确认 SHA256SUMS 与最终文件一致，并运行完整管线。不得仅为消除校验失败而手动重写哈希清单。变异测试应在隔离副本中进行，每个变异都必须被目标断言捕获，不能污染基线或正式输出。

## 已知限制：截断 E9 与 MAIN credit 恢复

若串口字节流在完整 270 B E9 到达前中断，原厂 DISPLAY UART 任务会在 3 次 `-0x32` 读取超时后清空累积区，不再经过 E9 Hook。当前候选刻意不在 1..269 B 前缀阶段回 credit，也未新增 timeout hook；因此不完整帧占用的 MAIN credit 不会由该路径退回，连续丢失 2 帧可能耗尽初始额度。本候选对此不改 MAIN。

离线反汇编与 MAIN 桥仿真确认恢复路径：`FXP_BRIDGE_CTL_OFF` 关闭 gate、将 credit 清零并重置 RX/TX 队列与 `tx_inflight`；随后 `FXP_BRIDGE_CTL_ON` 再次重置队列，并把 credit 设为传入的 1..2 值。DISPLAY 平台退出会发 OFF，重新进入会发 ON 且 value=2，因此退出并重新进入可恢复为 2 个 credit、空队列。即使 DISPLAY 直接重发 ON，MAIN 也会重置额度与队列。该恢复路径尚未经过实机验证；需单独评估时，应新增仅在原厂接收超时后的 refund 处理，而不能在 E9 前缀上回 credit。

## 必需输入

- Python 依赖：`unicorn`、`capstone`、`keystone-engine`、`pyelftools`、`Pillow`、`fontTools`、`numpy`。
- DISPLAY 工具链：`clang`/`ld.lld` 或 Zig 0.14.1；MAIN 审计使用 GNU-RX 13.2.0。
- `FSX_STOCK_BASELINE_SFL` 指向官方 DISPLAY；`FSX_ZH_BASELINE_SFL` 指向中文基线；`FSX_EN_BASELINE_SFL` 指向 SQ9PD 英文基线。
- `FSX_FONTS_DIR` 指向包含 Noto Sans CJK、Noto Sans 和 DejaVu Sans 的字体目录；`FXP_ZIG` 与 `FXP_RX_TOOLCHAIN` 按 `TOOLCHAINS.lock.md` 设置。
