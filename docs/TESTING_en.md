# FSX v3 Testing and Verification Guide

This document describes the offline test tiers, required dependencies, portable environment variables, pipeline and single-case execution, mutation testing, and how to add new tests in the FSX v3.1.3 repository.

---

## 1. Test tiers

Tests are organized into three tiers (see [`impl/TEST_TIERS.md`](../impl/TEST_TIERS.md) for the per-case registry):

| Tier | Entry points | Coverage | Gate |
|---|---|---|---|
| **platform** | `impl/run_tests.py platform`, `impl/contract_checks/*.py`, `impl/mutation_checks.py` | Firmware builds, memory margins & ABI layout, 23 patch sites & bidirectional ARM/Thumb decode, first `0x2B40` byte invariance, SWAP/B1/FB2/AD memory isolation, tiered BACK exit & TX stop scope, 2-file quota & unified FAT semantics (`stat`/`rename`/`remove`/`rmdir`/`mkdir`), path normalization/format/length and permitted UI writes, exit font/icon recovery, RTOS sync wakeup & teardown, ROM signature safe degradation, TX FSM & 30 s lease clamp, fault mutations | Required gate whenever firmware, boot, SWAP, isolation, or TX code changes |
| **apps** | `impl/run_tests.py apps`, `apps/test_probe_unicorn.py`, `apps/ft8/test_ft8_v3_host.py` | Built-in apps (DEMO, DEMO3, CUBE3D, FREQHUD, SYSINFO, AUDIOCAP, DMRDIAG, TOUCHCAL, VFPBENCH), `PROBE`, diagnostic/test apps (including `RATEPROBE` CSV/error reporting), and app container/simulator checks | App and UI regressions |
| **HIL (on radio)** | On-radio flashing and panel/key/RF checks | Real LCD timing, touch calibration, physical audio DMA sample rates, UART E8/F8 baud & handshake, RSPI2 spectrum stream, RF transmit path, and hardware watchdog recovery | Hardware behavior that offline simulation cannot replace |

The v3.1.3 platform gate also covers lean SWAP saving B0/B1, clearing five framebuffers, preserving B2, reopening layers after the stock first-frame redraw, full-mode fallback on signature mismatch, combined region CRCs and B0/B1 handoff rechecks, sequential region I/O, animation frame bounds, and entry/exit timing. Build separately with `FSX_SWAP_LEAN=0` and run the complete SWAP regression. The release pipeline must receive the official, Chinese, and English DISPLAY baselines, fonts, and toolchains explicitly; a missing input or any `SKIP` is not a pass. [A]

Two fast subsets are also available:
- `smoke` (`impl/run_tests.py smoke`): 18 key smoke tests plus the static audit (`impl/audit_r9.py`).
- `quick` (`impl/run_tests.py quick --changed-since <baseline-dir>`): function-level impact analysis via `impl/test_impact.json`; falls back to full verification for unregistered files or dangerous regions.

---

## 2. Dependencies and external inputs

### Python and toolchain dependencies

- **Python 3.10+** with:
  - `unicorn` (ARM Cortex-A9 emulation)
  - `capstone` (ARM/Thumb disassembly & policy scan)
  - `keystone-engine` (ARM/RX assembly & recipe patching)
  - `pyelftools` (ELF and symbol-table inspection)
  - `Pillow` (icon & glyph rasterization)
  - `fontTools` (font cmap coverage validation)
  - `numpy` (audio/FFT simulation checks)
- **Cross-compilers**:
  - DISPLAY firmware and apps: `clang` + `ld.lld` (ARMv7-A / Cortex-A9), or Zig `0.14.1` via `FXP_ZIG` (automatic fallback when `clang` is absent).
  - MAIN firmware build and disassembly audit: GNU-RX `13.2.0` (`rx-elf-gcc` / `rx-elf-objdump`) via `FXP_RX_TOOLCHAIN`.

### External inputs and environment variables

The repository does not bundle official Yaesu SFL files or font binaries. Provide them via environment variables (when missing, the pipeline and affected unit tests print a clear `SKIP` notice instead of crashing):

| Variable | Purpose | Default / fallback |
|---|---|---|
| `TMPDIR` | Scratch & sandbox root | Recommended: `$PWD/tmp` |
| `FSX_STOCK_BASELINE_SFL` | Official `FTX-1_DISPLAY_V0110.SFL` | Checks env var, `release-inputs/official/FTX-1_DISPLAY_V0110.SFL`, `inputs/FTX-1_DISPLAY_V0110.SFL` |
| `FSX_OFFICIAL_MAIN_SFL` | Official `FTX-1_MAIN_V0113.SFL` (for `tools/build_release.py`) | Passed via `--official-main` |
| `FSX_FONTS_DIR` | External fonts directory (`NotoSansCJK-Regular.ttc`, `NotoSans-Regular.ttf`, `DejaVuSans.ttf`) | Falls back to repo `fonts/` or `/usr/share/fonts/...` |
| `FXP_ZIG` / `FSX_ZIG` | Path to Zig 0.14.1 binary | Checks `tools/zig/zig` or `PATH` |
| `FXP_RX_TOOLCHAIN` | Path to GNU-RX 13.2.0 `bin` directory | Checks `tools/rx-toolchain/bin` or `PATH` |
| `FSX_ZH_BASELINE_SFL` | Chinese `baseline-v2-dev` DISPLAY SFL | Defaults to bundled `release-inputs/baselines/zh/FTX-1_DISPLAY_V0110.SFL` |
| `FSX_EN_BASELINE_SFL` | English SQ9PD V35 DISPLAY SFL | Auto-generated into `tmp/sq9pd-v35/` from `FSX_STOCK_BASELINE_SFL` + `sq9pd_apply.py` if unset |
| `FSX_FXP_ROOT` | Upstream FXP source directory | Defaults to bundled `release-inputs/vendor/fxp` |
| `FSX_TEST_MEM_RESERVE_GB` | System memory reserve in GiB | Default `4` (launch threshold = reserve + 2 GiB = 6 GiB) |

---

## 3. Running tests

Run test processes under `ulimit -v 16000000` from the repository root:

### Full release build and verification pipeline

```sh
export TMPDIR="$PWD/tmp"
export FSX_STOCK_BASELINE_SFL="$PWD/inputs/FTX-1_DISPLAY_V0110.SFL"
export FSX_FONTS_DIR="$PWD/fonts"
export FXP_ZIG="/path/to/zig"
export FXP_RX_TOOLCHAIN="/path/to/gcc-rx-elf/bin"
mkdir -p "$TMPDIR"

# 1. Build release packages and verify the 4 SFL hashes + SD trees
python3 tools/build_release.py \
  --official-main "$PWD/inputs/FTX-1_MAIN_V0113.SFL" \
  --official-display "$FSX_STOCK_BASELINE_SFL" \
  --fonts-dir "$FSX_FONTS_DIR" \
  --out-dir "$PWD/tmp/release-out"

# 2. Run full verification pipeline (ZH/EN builds, platform, apps, EN clean-copy smoke, manifest, all mutations)
FSX_TEST_MEM_RESERVE_GB=4 python3 impl/verify_pipeline.py run --jobs 26
```

Monitor or resume a pipeline run:

```sh
python3 impl/verify_pipeline.py status tmp/pipeline/state.json
python3 impl/verify_pipeline.py run --jobs 26 --retry-failed tmp/pipeline/state.json
```

### Tier suites and single cases

```sh
# Build ZH/EN DISPLAY outputs and run platform/apps suites
bash -c 'ulimit -v 16000000; python3 impl/build_r9.py'
bash -c 'ulimit -v 16000000; python3 impl/build_r9.py --lang en --output-dir out/en'
bash -c 'ulimit -v 16000000; python3 impl/run_tests.py platform --jobs 12 --no-cache'
bash -c 'ulimit -v 16000000; python3 impl/run_tests.py apps --jobs 12 --no-cache'

# Run a single unittest case (limit concurrent heavy Unicorn runs to <= 2)
bash -c 'ulimit -v 16000000; PYTHONPATH=impl:apps python3 -m unittest -v test_v31_contract.V31ControlledTransmitTests.test_v31_app_return_stops_tx_after_keyed_probe'

# Run standalone contract checks
bash -c 'ulimit -v 16000000; python3 impl/contract_checks/verify_v31.py'
bash -c 'ulimit -v 16000000; python3 impl/contract_checks/b2a/verify_b2a.py'
```

---

## 4. Mutation checks (`impl/mutation_checks.py`)

`mutation_checks.py` verifies that test assertions actually catch regressions:
1. **Harness mutations** inject single-point faults in the Unicorn simulator or test harness (e.g. corrupting return registers, leaking `.ftx1app` file handles, drawing into the visible framebuffer).
2. **Firmware mutations** (`FIRMWARE_MUTATIONS`) copy the tree into `tmp/mutation-checks/<name>`, inject a single-point regression (e.g. restoring fabricated `cw_pitch=900` / `filter=2400` defaults in `get_state_ex()`, skipping exit `suspend_file()` / `desktop_recover_resources()`, breaking idempotent `mkdir` on an existing directory, bypassing `release_all_sync_waiters()`, removing the 30 s TX lease clamp), rebuild the firmware, and run the target test.
3. A mutation check passes (`caught: true`) only when the fault was injected and the target test fails with the expected assertion message.

Notable tests and mutations added in v3.0.1 / v3.1.3:
- `test_min_platform_v301_package_accepted_on_v312_platform` (`platform`): verifies that `min_platform=0x00030001` (and `0x00030000`) packages execute cleanly without recompilation on `0x00030103`.
- `test_v31_v31test_files_page_sequence_and_normalization` (`platform`): replays the `V31TEST` Files page sequence, mixed-case/slash normalization, cross-directory move, and empty-directory removal.
- `test_v31_exit_without_close_recovers_font_and_icons` (`platform`) + `w2d-exit-resource-recovery`: verifies that exiting with leaked open files and uncached glyph reads cleanly suspends and recovers desktop fonts and page icons.
- `test_contract_A2_path_normalization_and_ui_write` (`platform`): verifies UI-file writes, SWAP reads, and rejection of overlong paths; the platform does not block writes to system paths.
- `test_w2e_mkdir_existing_dir_is_idempotent` (`platform`) + `w2e-mkdir-existing`: verifies that `mkdir` on an existing directory returns `FSX_V3_OK` without logging a denial.
- `test_81_w4b_sub_dial_selects_across_pages_and_press_launches` (`platform`): verifies that SUB DIAL selects apps across pages and a press launches the selected entry.
- `test_rateprobe_writes_csv_and_shows_write_error` (`apps`): verifies `RATEPROBE` writes `DATA\RATEPROBE\RATEPROBE.CSV/.LOG` with real-time references and reports I/O error codes on failure.
- `w2c-fake-defaults`: catches fabricated `get_state_ex()` defaults via `verify_v31.py`.

```sh
bash -c 'ulimit -v 16000000; python3 impl/mutation_checks.py w2c-fake-defaults'
bash -c 'ulimit -v 16000000; python3 impl/mutation_checks.py all'
```

---

## 5. Adding new tests

1. Add a `unittest.TestCase` method in `impl/test_*.py` (or a standalone checker in `impl/contract_checks/` wrapped by a `test_*.py` suite). Never hardcode machine-local paths; use `resolve_*` helpers in `impl/v3_test_support.py`.
2. Update `SUITES` and `EXPECTED_UNITTEST_CASES` in `impl/run_tests.py` if adding new cases.
3. Register the case in `impl/TEST_TIERS.md` and `impl/test_impact.json`.
4. Add a corresponding regression mutation in `impl/mutation_checks.py` (`TARGETS`, `FIRMWARE_MUTATIONS`, `_mutate_firmware_copy()`, and `expected`) so removing the protection or feature breaks the test.

---

## 6. Troubleshooting

- **`SKIP: missing official DISPLAY V0110 SFL` or `SKIP: missing NotoSansCJK-Regular.ttc`**: Set `FSX_STOCK_BASELINE_SFL` and `FSX_FONTS_DIR` as described in Section 2.
- **Missing Python packages**: Verify `unicorn`, `capstone`, `keystone`, `elftools`, `PIL`, `fontTools`, and `numpy` are importable from the `python3` executable running the suite.
- **Memory admission wait (`MemAvailable is below ...`)**: Free system RAM or adjust `--mem-reserve-gb` / `--jobs`.
- **`clang not found` / `zig not found`**: Ensure `clang` + `ld.lld` are on `PATH` or set `FXP_ZIG` to Zig 0.14.1.
- **`EXPECTED_UNITTEST_CASES` mismatch**: Update the count in `impl/run_tests.py` when adding or removing `test_*` methods.
