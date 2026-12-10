# 测试运行约定

完整说明见 [`docs/TESTING.md`](../docs/TESTING.md)。

## 常用命令

```sh
export TMPDIR="$PWD/../tmp"
export FSX_TASK_TMPDIR="$PWD/../tmp"
bash -c 'ulimit -v 16000000; exec python3 impl/run_tests.py quick --changed-since release-root'
bash -c 'ulimit -v 16000000; exec python3 impl/verify_pipeline.py run'
```

`quick --changed-since <基线目录>` 会先构建 ZH/EN，再按 `test_impact.json` 选择用例并默认使用结果缓存；它把 `FSX_TEST_TIER` 设为 `dev`，循环类回归减少重复次数。基线应是改动前的完整仓库快照，例如从仓库根目录预先复制 `release-root` 到 `tmp/quick-baseline-v315`，再运行 `python3 impl/run_tests.py quick --changed-since tmp/quick-baseline-v315`。不传基线时改动无法分析，quick 会选择全部用例。本项目刻意不支持 `FSX_QUICK_BASELINE` 等默认基线环境变量；由命令显式传入基线可避免隐式使用旧快照，并使影响分析可复现。`test_verify_pipeline` 中的调度器、资源计划与 manifest 用例始终加入 quick、绕过结果缓存执行，并归入 platform。交付前运行一次完整的 `verify_pipeline.py run`，默认 `full`、自动检测资源，不传 `--jobs`。

不要在一个 unittest 进程中串行运行多个用例。使用 `run_tests.py` 调度器，或为每条用例启独立进程。worker 默认在启动前设置 `ulimit -v 16000000`，每轮资源计划会结合 CPU 亲和性、cgroup 配额、约 1 秒系统 CPU 采样、实时可用内存和 `test_stats.json` 中的历史 RSS。

`FSX_TEST_MEM_RESERVE_GB` 设置系统预留内存，默认 `max(4 GiB, MemTotal 的 15%)`；本机与常驻模型共用内存时设置为 `20`。`FSX_TEST_JOBS`、`--jobs` 可覆盖自动并发度，超出计划时会提示但按指定值运行。模拟小机器可运行：

```sh
python3 impl/verify_pipeline.py run --assume-cpus 8 --assume-mem-gb 16 --plan-only
```

完整管线包含 ZH/EN 构建、逐用例 platform/apps、独立英文构建与 smoke、审计和全部变异。状态在 `tmp/pipeline/state.json`；用例耗时、RSS 与启动并发写入 `tmp/pipeline/{platform,apps,smoke}.json` 和 `tmp/pipeline/case-summary.tsv`。所需 DISPLAY 基线、字体和工具链缺失时以非零退出，不把 `SKIP` 当成通过。
