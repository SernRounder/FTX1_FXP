# FSX v3 Build and Verification Dependencies

This document centralizes the toolchain, input assets, test dumps, and ROM bindings required for reproducible builds and regression tests. A separate `DEPENDENCIES_en.md` is used instead of expanding `ARCHITECTURE_en.md` because tool versions, hashes, environment variables, and patch bindings form the build / test input contract, not the runtime memory architecture.

This document targets DISPLAY V0110 and MAIN V0113 for v3.1.5c. Toolchain paths use environment variables or directory placeholders, not machine-specific absolute paths. See `README_en.md:3-5,28-55` and `docs/TESTING_en.md:21-38,70-75` for the current platform version, build, and test entry points.

## Toolchain

| Dependency | Version / flags | Use and constraints | Evidence |
|---|---|---|---|
| Zig | `0.14.1` | DISPLAY / MAIN build entry points accept environment variables such as `FXP_ZIG`. Keep the version aligned with the release lock for the build | `README_en.md:28-30`; `impl/build_r9.py:122-135` |
| GNU RX | `gcc-rx-elf 13.2.0` | MAIN audit and RX target tools; specify the toolchain `bin` directory through `FXP_RX_TOOLCHAIN` | `README_en.md:30`; `docs/TESTING_en.md:72-75` |
| Clang / LLD | Version is supplied by the calling environment; the snapshot does not lock it | Select `-mthumb` or `-marm` by target unit. Floating-point configurations include `-mfloat-abi=soft`, `softfp`, and `-mfpu=vfpv3-d16` | Do not treat a maintainer workstation compiler version as a project lock | Flags: `impl/build_r9.py:425-446,545-569`; SDK requirements: `sdk/README_en.md:18-29` |
| Python test environment | Python 3; test dependencies are listed in the testing guide | Use a dedicated Python venv. Package versions are managed by the calling environment, not locked by this snapshot. Before dump analysis, set `ulimit -v 16000000`; workers use the same default limit | `docs/TESTING_en.md:49,70-75` |
| FXP build environment | Python 3 and repository-listed build dependencies | Provide tool locations through `FXP_ZIG` / `FXP_RX_TOOLCHAIN`; do not hard-code a machine path | Exact interpreter and package versions are maintainer workstation records, not public version locks. See `README_en.md:30` and `docs/TESTING_en.md:70-75` |
| General analysis venv | Packages include `unicorn`, `capstone`, `keystone-engine`, and `fontTools` | Track separately from the FXP-specific environment; this snapshot does not lock local package versions | Package names: `docs/TESTING_en.md:70-75`; exact versions are supplied by the calling environment |

Portable path example using placeholders only, not new project options:

```sh
export TMPDIR="${TASK_TMPDIR}"
export FXP_ZIG="${TOOLCHAIN_ROOT}/zig"
export FXP_RX_TOOLCHAIN="${TOOLCHAIN_ROOT}/gcc-rx-elf/bin"
export FSX_FONTS_DIR="${FONTS_DIR}"
```

When Python dependencies need separation, `build_release.py` accepts distinct interpreters through `--fxp-python` and `--recipe-python`. The calling environment supplies the actual virtual-environment paths. Do not copy local absolute paths into release documentation.

## Official inputs, baselines, and fonts

| Input | Version / purpose | SHA-256 | Evidence and notes |
|---|---|---|---|
| Official DISPLAY SFL | V0110 maintainer build input | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` | Recorded in the maintainer's local official-input inventory. The raw input is not distributed publicly; the builder validates type, CRC, and hash in `tools/build_release.py:73-83,203-206` |
| Official MAIN SFL | V0113 paired build input | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | Recorded in the maintainer's local official-input inventory; the raw input is not distributed publicly |
| Chinese derived DISPLAY baseline | V0110 | `f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac` | `impl/build_r9.py:48-58`; not the original official SFL |
| SQ9PD English DISPLAY baseline | V35-derived baseline | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `impl/build_r9.py:48-58`; used as the English baseline, not a substitute for official MAIN / DISPLAY |
| `NotoSans-Regular.ttf` | Noto Sans | `89c3c497f618fdaa0b2d1e98fef93582f28c71debd2c4a8cdf41f190ced2909d` | `README_en.md:32-40`; use the file from the locked Ubuntu package |
| `NotoSansCJK-Regular.ttc` | Noto Sans CJK `2.004` | `b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a` | `README_en.md:32-40` |
| `DejaVuSans.ttf` | DejaVu Sans | `b4c632e3cdf9acc7f28758fb5a323c8524d7fc6660d46904d9b6cbe2809c419c` | `README_en.md:32-40` |
| SQ9PD font fixture `sq9pd-v35-font.SFL` | English-baseline font input | `d77fd9bdae140bee25096a5c867f8e46086c24320ce80fff6eb991314fe82bdc` | `release-inputs/SHA256SUMS.json:7,22-28` |

Original official SFL files and font sources are not distributed with the release-root snapshot. Their locked hashes identify the expected inputs; without those original files, this task cannot independently recompute them. See `release-inputs/README.md:2-4` for the public-input boundary.

## Test inputs and environment variables

| Input | Environment variable / parameter | Use | Evidence |
|---|---|---|---|
| Official DISPLAY baseline | `FSX_STOCK_BASELINE_SFL` | Points to the official DISPLAY V0110 SFL | `docs/TESTING_en.md:28-35,74` |
| Chinese DISPLAY baseline | `FSX_ZH_BASELINE_SFL` | Points to the locked Chinese V0110-derived baseline | `docs/TESTING_en.md:30-31,74` |
| SQ9PD English DISPLAY baseline | `FSX_EN_BASELINE_SFL` | Points to the locked SQ9PD English-derived baseline | `docs/TESTING_en.md:30-31,74` |
| Font directory | `FSX_FONTS_DIR` | Contains the locked fonts above | `docs/TESTING_en.md:32,75` |
| Zig / GNU RX | `FXP_ZIG`, `FXP_RX_TOOLCHAIN` | Receive executable and `bin` directory locations from the environment | `docs/TESTING_en.md:33-35,75` |
| DUMP v17 | `FSX_W9_DUMP_V17_DIR` | If unset, the associated DUMP case is skipped. Test data is parsed as 800×480 RGB565 framebuffers | `impl/test_w9_spectrum_unicorn.py:13-15,162-179`; dump statistics are maintainer offline analysis (A/I) |
| DUMP stock | `FSX_W9_DUMP_STOCK_DIR`; if unset, use `DUMP stock` beside `FSX_W9_DUMP_V17_DIR` | Used as the original official DISPLAY V0110 comparison. Both dumps must be available at parseable paths | `impl/test_w9_spectrum_unicorn.py:12-15,162-179` |

Maintainer offline dump metadata review (A) confirmed complete dumps and valid segment checks. The two dumps are runtime snapshots, not precise allocation measurements: stack, file buffers, and page state vary. Set `ulimit -v 16000000` before running Python dump analysis.

## v3.1.5c row-band regressions and resident margin

- The GR1 save band is `y=146..420`. Plain lean uses `0x103`; scope lean uses `0x303` and also saves FB2 `y=215..420`. Legacy `0x103` / `0x303` records retain their `y=215..420` interpretation. Evidence: `RELEASE-NOTES_en.md:2-4,8-11`, `impl/fsx.c:83-90,3941-3963`; legacy-header compatibility is maintainer offline analysis (A/I).
- Maintainer offline regressions cover plain-lean panel-band preservation and compatibility with legacy scope/grid headers (A/I). Current cache-clean mutations are covered by `impl/mutation_checks.py:298-308`.
- The resident stub is exactly at the `12,288 B` gate, leaving `0 B` margin. Move new resident implementation into the runtime module or an extension segment. Do not weaken the gate. Evidence: maintainer offline static-build review (A).

## DISPLAY ROM and build bindings

### 24 build-difference ranges

For v3.1.6c, `build_r9.py` tracks 24 allowed build-difference ranges: 23 fixed patch sites plus one FSX core-difference interval named `TAIL`. Relative to v3.1.5c, fixed sites increase from 22 to 23 and diff ranges increase from 23 to 24. The new site is the registered E9 RX hook at `0x604C98F4` in `claims.json`. E9 TX reuses the existing `PROTO_CLAIM` hook at `0x604146B4` and does not rewrite `0x60414694`. All six protected regions remain byte-identical. These addresses apply only to the DISPLAY V0110 baseline; verify original bytes at each site before patching. Definitions are in `impl/build_r9.py:62-120`; patch writes and diff verification are in `impl/build_r9.py:1030-1080`.

| Type | Name | Address | Type | Name | Address |
|---|---|---:|---|---|---:|
| A32 | `SENDER` | `0x604128B0` | A32 | `ROOT` | `0x60443AE8` |
| A32 | `TOUCH_SEND` | `0x60423474` | A32 | `ROOT_SLEEP_RETURN` | `0x60443B14` |
| A32 | `ENC_SEND` | `0x60414EB0` | A32 | `PROTO_CLAIM` | `0x604146B4` |
| A32 | `PROTO_COMMIT` | `0x604147E0` | A32 | `ENC_CLAIM` | `0x60414D50` |
| A32 | `ENC_COMMIT` | `0x60414E54` | A32 | `ENC_DRAIN_SEM` | `0x60415360` |
| A32 | `FUNC_CURSOR` | `0x6041086C` | A32 | `AUDIOCAP` | `0x60445170` |
| A32 | `DMA_TX_SOURCE` | `0x604452B4` | A32 | `DMA_TX_DONE` | `0x60463DBC` |
| A32 | `MAIN_STATUS` | `0x604C9D00` | A32 | `SCOPE_CAPTURE` | `0x6044500C` |
| A32 | `UART_RX_E9` | `0x604C98F4` | Reuse A32 | `PROTO_CLAIM` E9 TX | `0x604146B4` |
| A32 | `VFP_IRQ_SW` | `0x604BF700` | A32 | `VFP_SVC_SW` | `0x604BF880` |
| A32 | `VFP_EXT_SW` | `0x604BF9B4` | A32 | `FAT_REMOVE_DIR` | `0x6046BF0C` |
| Thumb | `LABEL_HOOK` | `0x6041F3A8` | Thumb | `THUMB_GATE` | `0x604C04D6` |
| Core interval | `TAIL` | `0x606C2FBC..0x606CDBC7` |  |  |  |

### ROM signature checks and OEM entry points

| Check | Meaning | Evidence |
|---|---|---|
| `fsx_rom_sig_equal` | Compares 12 bytes at the given entry address | `impl/fsx.c:466-474` |
| UI / VDC signatures required for lean mode | Page dispatcher, redraw entry, page refresh, scale refresh, VDC read-pointer switch, layer enable / disable; lean stays disabled if a required signature fails | `impl/fsx.c:3913-3923` |
| Signature registry JSON | `fsx_v3_rom_signatures.json` registers 27 address entries, including NORTi, FAT, UART, scope, and timing function entries | `impl/fsx_v3_rom_signatures.json:2-31` |
| Main OEM UI / VDC entries | `UI_DISPATCH 0x60441FF8`, `REDRAW_ENTRY 0x6044374C`, `PAGE_REFRESH 0x604410D0`, `SCALE_REFRESH 0x60424914`, `VDC5_CHANGE_READ 0x60416C98`, `LAYER_ENABLE 0x60416CF8`, `LAYER_DISABLE 0x60416D3C` | `impl/fsx.c:94-101` |
| OEM FAT entries | `FOPEN 0x6046995C`, `FREAD 0x6046A8F8`, `FWRITE 0x6046B51C`, `FSEEK 0x6046B5F0`, `FTELL 0x6046B660`, `FFLUSH 0x6046CC1C`, `FCLOSE 0x60469E90`, plus `OPENDIR / READDIR / CLOSEDIR / MKDIR / REMOVE / RENAME / MOVE` | `impl/fsx_shell_abi.h:47-61` |
| Cache-maintenance entries | `CACHE_CLEAN_DCACHE 0x60402FA8`, `CACHE_INV_DCACHE 0x60403000`, `CACHE_INV_ICACHE 0x60402EFC` | `impl/fsx_shell_abi.h:63-66` |
| NORTi / UART / scope signatures | Additional signatures cover tasks, semaphores, event flags, UART transmit, and the scope callback | `impl/fsx_v3_module.c:163-169,267-299`; `impl/fsx_tx.c:557-584,915-939` |

## Checks when MAIN or DISPLAY firmware changes

1. **Confirm version and pairing:** Validate SFL type, firmware version, container CRC, SHA-256, region, and language. Re-lock both inputs if the MAIN / DISPLAY pairing changes.
2. **Recheck DISPLAY patches:** Compare original bytes at all 23 fixed patch sites, verify `TAIL` capacity, OEM function entries, 12-byte signatures, and the protected prefix. E9 TX reuses `PROTO_CLAIM` and adds no write at `0x60414694`. The current build requires the first `0x2B40` DISPLAY bytes to remain unchanged, see `impl/build_r9.py:272,1040-1090`.
3. **Recheck display mapping:** Verify all 5 framebuffer addresses, VDC layers, shadow pointers, GR1 / FB2 bands, and overlay opcodes. Repeat per-row DUMP comparisons for stock and v17 on the new version.
4. **Recheck platform layout:** Validate B0, B1, B2, AD, A-tail, cold region, module slot, and stack bounds; verify SWAP headers, offsets, capacity, legacy compatibility, and cache maintenance.
5. **Rebuild and verify:** Rebuild Chinese and English packages, recheck hash locks and SHA256SUMS, run the full pipeline and full-layer comparisons for every UI state. Hardware cache visibility still requires device verification.
6. **Recheck MAIN separately:** DISPLAY ROM signatures do not establish MAIN compatibility. Revalidate CAT queries / readback, state and power fields, and paired inputs against the public API contract after a MAIN version change. This is a maintainer compatibility-review recommendation (I), not a result of this task's HIL.

The maintainer did not measure audio sample rate, DMA drops, scope frame rate, or sustained SD writes in this task; keep these items marked needs HIL (I).
