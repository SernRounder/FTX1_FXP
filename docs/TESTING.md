# FSX v3 测试与验证指南

本文档说明 FSX v3.1.3 仓库的离线测试分层、依赖环境、可移植环境变量、完整流水线与单项测试运行方式、变异检查机制，以及新增测试的规范。

---

## 1. 测试分层

仓库测试分为三层，各自边界与门禁要求见 [`impl/TEST_TIERS.md`](../impl/TEST_TIERS.md)：

| 分层 | 入口 / 用例来源 | 验证内容 | 放行范围 |
|---|---|---|---|
| **platform** | `impl/run_tests.py platform`、`impl/contract_checks/*.py`、`impl/mutation_checks.py` | 固件构建、空间与 ABI 边界、23 处补丁点与双向反汇编解码、前 `0x2B40` 字节不变、SWAP/B1/FB2/AD 内存隔离、BACK 分级退出与停发、2 并发文件与统一 FAT 语义（`stat`/`rename`/`remove`/`rmdir`/`mkdir`）、路径归一/格式/长度检查与 UI 写入回归、退出字体/图标恢复、RTOS 同步与唤醒、ROM 签名安全降级、TX 状态机与 30 s 租约钳位、故障变异 | 触及固件、启动、SWAP、安全隔离或发射路径时的必过门槛 |
| **apps** | `impl/run_tests.py apps`、`apps/test_probe_unicorn.py`、`apps/ft8/test_ft8_v3_host.py` | 内置应用（DEMO/DEMO3/CUBE3D/FREQHUD/SYSINFO/AUDIOCAP/DMRDIAG/TOUCHCAL/VFPBENCH）、`PROBE`、实机测试应用（含 `RATEPROBE` 文件写入与实时基准）及第三方/移植应用容器与离线仿真 | 应用层与 UI 改动回归 |
| **实机（HIL）** | 实机刷写与面板/按键/RF 测试 | 真实电台 LCD 时序、触摸校准、音频 DMA 真实采样率、UART E8/F8 物理波特率与链路握手、RSPI2 频谱流、发射链路与看门狗恢复 | 离线仿真不能替代的实机确认项 |

v3.1.3 平台门槛还须覆盖 lean SWAP 的 B0/B1 保存、五块帧缓冲清零、B2 不变、首帧回绘后开层、签名不匹配 full 回退、分区 CRC 合成与 B0/B1 交还前复核、分区内顺序 I/O、动画坏帧边界及进入/退出计时。`FSX_SWAP_LEAN=0` 必须单独构建并运行完整 SWAP 回归。发布流水线需要显式提供官方 DISPLAY、中文与英文 DISPLAY 基线、字体和工具链；缺少任一项或出现 `SKIP` 都不是通过。[A]

另外还提供两个快捷子集：
- `smoke`（`impl/run_tests.py smoke`）：18 项关键冒烟用例与静态审计（`impl/audit_r9.py`）。
- `quick`（`impl/run_tests.py quick --changed-since <基线目录>`）：基于 `impl/test_impact.json` 做函数级影响分析，仅运行受影响用例；未登记改动或触及危险路径时自动回退到全量检查。

---

## 2. 依赖与外部输入

### Python 与工具链依赖

- **Python 3.10+**，需安装以下第三方包：
  - `unicorn`（ARM Cortex-A9 离线仿真）
  - `capstone`（ARM/Thumb 双向反汇编与策略扫描）
  - `keystone-engine`（ARM/RX 汇编与配方构建）
  - `pyelftools`（ELF 与符号表解析）
  - `Pillow`（PNG 图标与字体栅格化）
  - `fontTools`（字体 cmap 覆盖校验）
  - `numpy`（音频/FFT 仿真测试）
- **C/汇编交叉工具链**：
  - DISPLAY 固件与应用编译：`clang` + `ld.lld`（ARMv7-A / Cortex-A9），或 Zig `0.14.1`（通过 `FXP_ZIG` 指定，缺失 `clang` 时自动回退至 `zig cc` / `zig ld.lld`）
  - MAIN 固件编译与反汇编审计：GNU-RX `13.2.0`（`rx-elf-gcc` / `rx-elf-objdump`，通过 `FXP_RX_TOOLCHAIN` 指定）

### 外部输入与环境变量

仓库不包含 Yaesu 官方原始 SFL 和字体源文件。运行需要构建固件或对比官方 SFL 的测试时，通过以下环境变量提供外部输入（缺省时若未找到官方 SFL 或字体，流水线和测试会打印明确的 `SKIP` 提示并跳过，不会崩溃）：

| 环境变量 | 用途 | 默认查找路径 / 说明 |
|---|---|---|
| `TMPDIR` | 临时文件与沙盒缓存根目录 | 建议设为 `$PWD/tmp` |
| `FSX_STOCK_BASELINE_SFL` | 官方 `FTX-1_DISPLAY_V0110.SFL` 路径 | 依次检查环境变量、`release-inputs/official/FTX-1_DISPLAY_V0110.SFL`、`inputs/FTX-1_DISPLAY_V0110.SFL` |
| `FSX_OFFICIAL_MAIN_SFL` | 官方 `FTX-1_MAIN_V0113.SFL` 路径（用于 `tools/build_release.py`） | 通过 `--official-main` 传参或自定输入路径 |
| `FSX_FONTS_DIR` | 外置字体目录（含 `NotoSansCJK-Regular.ttc`、`NotoSans-Regular.ttf`、`DejaVuSans.ttf`） | 未设置时回退检查仓库根下 `fonts/` 或系统 `/usr/share/fonts/...` |
| `FXP_ZIG` / `FSX_ZIG` | Zig 0.14.1 可执行文件路径 | 未设置时查找 `tools/zig/zig` 或 `PATH` |
| `FXP_RX_TOOLCHAIN` | GNU-RX 13.2.0 `bin` 目录 | 未设置时查找 `tools/rx-toolchain/bin` 或 `PATH` |
| `FSX_ZH_BASELINE_SFL` | 中文 `baseline-v2-dev` DISPLAY SFL | 默认使用仓库内置 `release-inputs/baselines/zh/FTX-1_DISPLAY_V0110.SFL` |
| `FSX_EN_BASELINE_SFL` | 英文 SQ9PD V35 DISPLAY SFL | 未设置时由 `FSX_STOCK_BASELINE_SFL` 与 `release-inputs/vendor/fxp/tools/sq9pd_apply.py` 在 `tmp/sq9pd-v35/` 中自动生成 |
| `FSX_FXP_ROOT` | FXP 上游源码目录 | 默认使用仓库内置 `release-inputs/vendor/fxp` |
| `FSX_TEST_MEM_RESERVE_GB` | `run_tests.py` / `verify_pipeline.py` 系统预留内存（GiB） | 默认 `4`（启动门槛为预留值 + 2 GiB，即 6 GiB） |

---

## 3. 运行测试

所有测试进程建议通过 `ulimit -v 16000000` 限制单进程虚拟内存，并在仓库根目录执行：

### 完整发布构建与验证流水线

```sh
export TMPDIR="$PWD/tmp"
export FSX_STOCK_BASELINE_SFL="$PWD/inputs/FTX-1_DISPLAY_V0110.SFL"
export FSX_FONTS_DIR="$PWD/fonts"
export FXP_ZIG="/path/to/zig"
export FXP_RX_TOOLCHAIN="/path/to/gcc-rx-elf/bin"
mkdir -p "$TMPDIR"

# 1. 构建发布包（可选：验证四份 SFL 哈希与 SD 目录树）
python3 tools/build_release.py \
  --official-main "$PWD/inputs/FTX-1_MAIN_V0113.SFL" \
  --official-display "$FSX_STOCK_BASELINE_SFL" \
  --fonts-dir "$FSX_FONTS_DIR" \
  --out-dir "$PWD/tmp/release-out"

# 2. 运行完整验证流水线（ZH/EN 构建 + platform + apps + 英文独立构建冒烟 + manifest + 全量变异）
FSX_TEST_MEM_RESERVE_GB=4 python3 impl/verify_pipeline.py run --jobs 26
```

查看流水线状态或只重跑失败步骤：

```sh
python3 impl/verify_pipeline.py status tmp/pipeline/state.json
python3 impl/verify_pipeline.py run --jobs 26 --retry-failed tmp/pipeline/state.json
```

### 运行分层套件或单项测试

```sh
# 仅跑 platform 层或 apps 层（需先完成 ZH/EN 构建或由 verify_pipeline 触发）
bash -c 'ulimit -v 16000000; python3 impl/build_r9.py'
bash -c 'ulimit -v 16000000; python3 impl/build_r9.py --lang en --output-dir out/en'
bash -c 'ulimit -v 16000000; python3 impl/run_tests.py platform --jobs 12 --no-cache'
bash -c 'ulimit -v 16000000; python3 impl/run_tests.py apps --jobs 12 --no-cache'

# 运行单个 unittest 用例（最多 2 个大内存 Unicorn 用例同时启动）
bash -c 'ulimit -v 16000000; PYTHONPATH=impl:apps python3 -m unittest -v test_v31_contract.V31ControlledTransmitTests.test_v31_app_return_stops_tx_after_keyed_probe'

# 运行独立契约验证脚本
bash -c 'ulimit -v 16000000; python3 impl/contract_checks/verify_v31.py'
bash -c 'ulimit -v 16000000; python3 impl/contract_checks/b2a/verify_b2a.py'
```

---

## 4. 变异检查（`impl/mutation_checks.py`）

`mutation_checks.py` 用于验证测试断言本身没有“走过场”。对每项条目：
1. 若属于工具链/测试桩变异（harness mutation），在内存中注入单点故障（如损坏恢复寄存器、泄漏 `.ftx1app` 句柄、模拟向可见帧缓冲绘制）；
2. 若属于固件变异（`FIRMWARE_MUTATIONS`），复制一份隔离工作树，在其中注入单点源码退化（如在 `get_state_ex()` 恢复 `cw_pitch=900` / `filter=2400` 伪造默认值、跳过退出时 `suspend_file()` 与 `desktop_recover_resources()`、破坏已存在目录 `mkdir` 的幂等行为、去掉 `release_all_sync_waiters()` 唤醒、取消 30 s TX 租约钳位），重新编译 SFL；
3. 运行对应的目标测试用例，并**断言该用例必然失败且输出匹配的错误信息**。只有故障成功注入且被目标测试抓到，`MUTATION_RESULT` 的 `caught` 才为 `true`。

主要新增测试与变异条目：
- `test_min_platform_v301_package_accepted_on_v312_platform`（`platform`）：验证 `min_platform=0x00030001`（及 `0x00030000`）旧应用包在 `0x00030103` 平台无需重编译即可通过装载与运行。
- `test_v31_v31test_files_page_sequence_and_normalization`（`platform`）：完整重演 `V31TEST` 文件页操作顺序与大小写/分隔符规范化、跨目录移动及空目录删除。
- `test_v31_exit_without_close_recovers_font_and_icons`（`platform`）+ `w2d-exit-resource-recovery` 变异：验证遗留打开文件及未缓存字形读取后退出可正常回收句柄并恢复桌面字库与图标。
- `test_contract_A2_path_normalization_and_ui_write`（`platform`）：验证 UI 文件可写、SWAP 可读及超长路径仍被拒绝；平台不拦截系统路径写入。
- `test_w2e_mkdir_existing_dir_is_idempotent`（`platform`）+ `w2e-mkdir-existing` 变异：验证对已存在目录执行 `mkdir` 返回 `FSX_V3_OK` 且不写拒绝日志。
- `test_81_w4b_sub_dial_selects_across_pages_and_press_launches`（`platform`）：验证 SUB DIAL 可跨页选择应用，按压启动当前选中项。
- `test_rateprobe_writes_csv_and_shows_write_error`（`apps`）：验证 `RATEPROBE` 将含实时参考基准的 CSV/日志写入 `DATA\RATEPROBE\`，并在 `mkdir`/写入失败时如实报错。
- `w2c-fake-defaults` 变异：验证 `get_state_ex()` 伪造默认值回归会被 `verify_v31.py` 捕获。

单独运行某项变异或全量变异（`all` 内部每次最多 2 个子进程并发）：

```sh
bash -c 'ulimit -v 16000000; python3 impl/mutation_checks.py w2c-fake-defaults'
bash -c 'ulimit -v 16000000; python3 impl/mutation_checks.py all'
```

---

## 5. 如何新增测试

1. **编写用例**：在 `impl/test_*.py` 中新增 `unittest.TestCase` 测试方法，或将独立契约探针放入 `impl/contract_checks/` 并由 `test_*.py` 封装调用；避免硬编码本机绝对路径，使用 `impl/v3_test_support.py` 中的 `resolve_*` 辅助函数。
2. **登记套件与计数**：若新增测试类或测试方法，在 `impl/run_tests.py` 的 `SUITES` 与 `EXPECTED_UNITTEST_CASES` 中同步更新数量。
3. **更新分层与影响映射**：在 `impl/TEST_TIERS.md` 与 `impl/test_impact.json` 中登记新用例对应的函数/文件依赖和所属分层（`platform` / `apps`）。
4. **添加变异验证**：对关键安全或契约测试，在 `impl/mutation_checks.py` 的 `TARGETS`、`FIRMWARE_MUTATIONS`、`_mutate_firmware_copy()` 与 `expected` 中增加反向变异，确保删掉或绕过实现时新测试必败。

---

## 6. 常见失败原因排查

- **提示 `SKIP: missing official DISPLAY V0110 SFL` 或 `SKIP: missing NotoSansCJK-Regular.ttc`**：未设置 `FSX_STOCK_BASELINE_SFL` 或 `FSX_FONTS_DIR`。按第 2 节准备好官方 SFL 与外置字体后重新运行。
- **提示 `Python 依赖缺失`（如 `No module named 'elftools'` / `'keystone'` / `'unicorn'`）**：确认当前使用的 `python3` 安装了第 2 节列出的全部 Python 包。
- **调度器一直等待 `MemAvailable is below ...`**：宿主机剩余可用内存低于 `FSX_TEST_MEM_RESERVE_GB + 2` GiB（默认 6 GiB）。可释放系统内存或显式调整 `--mem-reserve-gb` / `--jobs`。
- **提示 `clang not found` 或 `zig not found`**：确保 `clang` + `ld.lld` 在 `PATH` 中，或设置了 `FXP_ZIG` 指向 Zig 0.14.1 可执行文件。
- **预期用例数不匹配（`EXPECTED_UNITTEST_CASES`）**：新增或删除了 `impl/test_*.py` 中的 `test_*` 方法但未同步更新 `impl/run_tests.py`。
