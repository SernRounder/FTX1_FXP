# FTX-1 Display Firmware Testing Guide

This guide covers daily quick verification, the pre-delivery full pipeline, adaptive resource planning, and test tiers. The per-case registry is [`impl/TEST_TIERS.md`](../impl/TEST_TIERS.md).

## Daily development: quick/dev

Run `run_tests.py quick --changed-since <baseline-directory>` from the repository root. The baseline must be a full repository snapshot made before the changes. Quick builds both DISPLAY languages, selects affected cases through `impl/test_impact.json`, and enables the result cache by default. Unmapped or dangerous changes fall back to the full case set. Without `--changed-since`, changes cannot be analyzed and quick selects every case.

```sh
export TMPDIR="$PWD/tmp"
export FSX_TASK_TMPDIR="$PWD/tmp"
export FSX_TEST_TIER=dev
cp -a release-root tmp/quick-baseline-v315
bash -c 'ulimit -v 16000000; exec python3 impl/run_tests.py quick --changed-since tmp/quick-baseline-v315'
```

Create and retain the baseline before making changes. Quick can run without one, but then it selects every case. The project intentionally does not support `FSX_QUICK_BASELINE` or another default-baseline environment variable: requiring an explicit command-line snapshot avoids stale inputs and makes impact selection reproducible.

Do not run several cases serially in one `python -m unittest` process. Use the parallel `run_tests.py` scheduler for selected cases, or start each case in its own process. Scheduler, resource-planning, and manifest tests belong to `platform` and are always included in `quick` with cache reuse disabled, so test-infrastructure changes are checked during daily verification.

## Pre-delivery: full

The full pipeline builds Chinese and English firmware, schedules every platform/apps case, builds an independent English copy and schedules its smoke cases individually, then runs audits and every mutation. All tasks share one adaptive pool. If `--jobs` is omitted, concurrency is derived from CPU affinity, cgroup quota, recent system CPU use, available memory, and historical per-case RSS.

```sh
export TMPDIR="$PWD/tmp"
export FSX_TASK_TMPDIR="$PWD/tmp"
export FSX_TEST_MEM_RESERVE_GB=20  # when sharing host memory with a resident model
export FSX_STOCK_BASELINE_SFL=/path/to/official/FTX-1_DISPLAY_V0110.SFL
export FSX_ZH_BASELINE_SFL="$PWD/release-inputs/baselines/zh/FTX-1_DISPLAY_V0110.SFL"
export FSX_EN_BASELINE_SFL="$PWD/apps/tmp/sq9pd-v35/FTX-1_DISPLAY_V0110.SFL"
export FSX_FONTS_DIR=/path/to/locked/fonts
export FXP_ZIG=/path/to/zig-0.14.1/zig
export FXP_RX_TOOLCHAIN=/path/to/gcc-rx-elf-13.2.0/bin
bash -c 'ulimit -v 16000000; exec python3 impl/verify_pipeline.py run'
```

All official DISPLAY baselines, fonts, and toolchains are required. Missing input exits nonzero; `SKIP` is not a pass. Live state is written to `tmp/pipeline/state.json`; suite results go to `tmp/pipeline/{platform,apps,smoke}.json`; `tmp/pipeline/case-summary.tsv` records each case's duration, peak RSS, and actual concurrency at launch. Historical durations and RSS are stored in `impl/test_stats.json`.

Inspect status or retry only failed tasks:

```sh
python3 impl/verify_pipeline.py status tmp/pipeline/state.json
bash -c 'ulimit -v 16000000; exec python3 impl/verify_pipeline.py run --retry-failed tmp/pipeline/state.json'
```

## Resource planning and tiers

Startup prints one `RESOURCE_PLAN` line. The default system reserve is `max(4 GiB, 15% of MemTotal)`; override it with `FSX_TEST_MEM_RESERVE_GB` or `--mem-reserve-gb`. `--jobs` and `FSX_TEST_JOBS` can override the detected count; an override above the safe plan warns and is still honored. Live `MemAvailable` gates new launches. Workers default to `ulimit -v 16000000`, configurable through `FSX_TEST_ULIMIT_KB`.

Simulate an 8-core, 16-GiB collaborator machine without running tests:

```sh
FSX_TEST_MEM_RESERVE_GB=4 python3 impl/verify_pipeline.py run \
  --assume-cpus 8 --assume-mem-gb 16 --plan-only
```

`quick` defaults to `FSX_TEST_TIER=dev`; expensive loop regressions run five iterations. The full pipeline defaults to `full`, retaining 22 re-entry cycles, 20 forced-BACK round trips, and 10 PROBE relaunches. Set `FSX_TEST_TIER=dev|full` explicitly when needed. Slow-SD timeline cases keep the progress, first-frame budget, animation-stage, and image-integrity assertions, while reducing simulated cycles per byte from 12 to 4 to shorten blocking waits.

| Tier | Entry point | Use |
|---|---|---|
| `quick` / `dev` | `impl/run_tests.py quick` | Daily impact analysis, cached results, both language builds, and affected regressions |
| `full` | `impl/verify_pipeline.py run` | Pre-delivery test and mutation gate; platform and apps must both pass |
| HIL | Real radio | Hardware LCD, touch, audio DMA, UART/RF, and watchdog behavior |

## Mutation checks

Standalone `impl/mutation_checks.py` uses the same resource plan; `all` uses adaptive concurrency. Simulator-hook mutations reuse the built artifacts. Source mutations build in isolated copies and require the target assertion to catch each injected fault. Dependency readiness, historical-duration ordering, and the resource jobs floor are mutated in isolated test-infrastructure copies and checked by their corresponding unit tests. In the full pipeline each mutation is a single task in the shared pool.

## App test scope

See [`APP-DEVELOPMENT_en.md`](APP-DEVELOPMENT_en.md) for app policy scans, host API simulation, Unicorn loading tests, and the HIL checklist. This guide remains focused on the platform-wide pipeline, resource plan, mutation gate, and full-screen display comparisons.

## Display layers, exit, and save-band regressions

Before changing SWAP, exit cleanup, or display save bands, establish a baseline from the original dump and compare every layer over the full screen. Cover spectrum on, spectrum off, menus, and dialogs. After entering and leaving the app, capture each layer and compare it pixel-by-pixel or line-by-line with the matching original state; checking only the composited screen or a cropped screenshot is insufficient. Every difference must stay within a save band explicitly declared by the change. Without an on-radio comparison, report the result as offline-verified, not device-verified.

When an input or build output changes, recheck official-input hashes, font locks, and the release inventory. Confirm SHA256SUMS matches the final files and run the full pipeline. Do not rewrite a hash inventory merely to silence a mismatch. Run mutations only in isolated copies, and require each mutation to be caught by its target assertion without altering the baseline or release output.

## Required inputs

- Python packages: `unicorn`, `capstone`, `keystone-engine`, `pyelftools`, `Pillow`, `fontTools`, and `numpy`.
- DISPLAY toolchain: `clang`/`ld.lld` or Zig 0.14.1; MAIN audit uses GNU-RX 13.2.0.
- `FSX_STOCK_BASELINE_SFL` points to the official DISPLAY image; `FSX_ZH_BASELINE_SFL` to the Chinese baseline; `FSX_EN_BASELINE_SFL` to the SQ9PD English baseline.
- `FSX_FONTS_DIR` points to the Noto Sans CJK, Noto Sans, and DejaVu Sans fonts. Set `FXP_ZIG` and `FXP_RX_TOOLCHAIN` according to `TOOLCHAINS.lock.md`.
