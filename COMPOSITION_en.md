# FSX v3 Firmware Composition Guide

This guide records the input/output hashes and layer order used by `tools/build_release.py` for Chinese and English MAIN and DISPLAY builds. Addresses, byte counts, and stage results are based on `release-manifest.json`, `tools/compose_main.py`, recipe `patch.json` / `writes.json` files, and the DISPLAY build manifest. SHA-256 values below are hashes of complete SFL files. “Changed bytes” is the number of bytes that differ from the layer input. SQ9PD's FTX-1 MAIN V40 and DISPLAY V35 are upstream sources, and authorization to distribute them has been confirmed.

## Chinese MAIN

The `main-zh` step in `build_release.py` calls `tools/compose_main.py`. Composition starts from the official JP/CHN MAIN. FXP MAIN does not apply SQ9PD a second time. After FXP, the MIC localization data and hook are moved to C4 to avoid the C2 conflict.

| Layer / build step | Input SHA-256 | Output SHA-256 | Changed bytes |
|---|---|---|---:|
| Official MAIN V01-13 → SQ9PD V40 (322 segments) | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | 10,573 |
| `lo-98-99-fix` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | 1 |
| `atas-cat-down-fix` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | 1 |
| `aprs-path-select-1-4` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | 3 |
| `menu-cjk-text --skip-aprs-code` (MAIN text side) | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | `5ff8d9091bfcb2aa063522ae46dcc044bf7a68e56afa51dbf6fdab5e29126262` | 5,140 |
| BD8DIN FXP MAIN (SQ9PD not reapplied) | `5ff8d9091bfcb2aa063522ae46dcc044bf7a68e56afa51dbf6fdab5e29126262` | `1c00187952d890b72e79c8f7979e504f0acf3a84ba5bce464295e9b7bdeb1cc3` | 3,055 |
| `mic-func-cjk` (text/hook moved to C4) | `1c00187952d890b72e79c8f7979e504f0acf3a84ba5bce464295e9b7bdeb1cc3` | `8217ef65adb3f887ee0cc00b93ed653ceba411dfa45dad8a0335ae2546c9002a` | 628 |
| `mic-func-no-longpress` | `8217ef65adb3f887ee0cc00b93ed653ceba411dfa45dad8a0335ae2546c9002a` | `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f` | 9 |

Final Chinese MAIN: SHA-256 `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f`, SFL CRC `2ADC84C0` (3,245,284 B). The corresponding build step is `main-zh` → `compose_main.py`.

### Chinese MAIN recipe purpose and write ranges

Ranges are inclusive. Length is the registered write coverage for the recipe; “actual changes” comes from the composed-layer diff statistics, so the two values may differ when a byte in a covered range already has the target value.

| Recipe | Purpose | Registered write ranges and byte counts |
|---|---|---|
| `lo-98-99-fix` | Correct profile N in entry 26 of MAIN's 98–99 MHz local-oscillator table A from 21 to 20. | `0xFFE952F2–0xFFE952F2` (1 B; 1 B changed) |
| `atas-cat-down-fix` | Change the CAT `AC` ATAS down-step direction test to match the up-step test. | `0xFFF377A9–0xFFF377A9` (1 B; 1 B changed) |
| `aprs-path-select-1-4` | Open the PATH SELECT and CAT `EX060401` range through 0..6 and increase the MY PACKET preview length. | `0xFFF135CD–0xFFF135CE` (2 B); `0xFFF241F8–0xFFF241FA` (3 B); `0xFFF60E6E–0xFFF60E6F` (2 B). 7 B registered; 3 B changed. |
| `menu-cjk-text` (MAIN text side) | Replace MAIN menu text in place from the CSV; APRS PATH-limit bytes are written by the preceding recipe, so this step uses `--skip-aprs-code`. | 39 ranges, 12,520 B registered, 5,140 B changed: `0xFFE86468–0xFFE86591` (298 B), `0xFFE8659F–0xFFE867B3` (533 B), `0xFFE868EF–0xFFE8692D` (63 B), `0xFFE86CF4–0xFFE86D08` (21 B), `0xFFE86D1E–0xFFE86D32` (21 B), `0xFFE8725E–0xFFE872DB` (126 B), `0xFFE87330–0xFFE8736E` (63 B), `0xFFE873D8–0xFFE87401` (42 B), `0xFFE87495–0xFFE874BE` (42 B), `0xFFE874E9–0xFFE87527` (63 B), `0xFFE87552–0xFFE87566` (21 B), `0xFFE8768D–0xFFE876A1` (21 B), `0xFFE876B7–0xFFE876CB` (21 B), `0xFFE876E1–0xFFE876F5` (21 B), `0xFFE8770B–0xFFE87749` (63 B), `0xFFE87774–0xFFE877C7` (84 B), `0xFFE8781C–0xFFE87956` (315 B), `0xFFE87981–0xFFE879BF` (63 B), `0xFFE87A7D–0xFFE87A91` (21 B), `0xFFE87C21–0xFFE87E18` (504 B), `0xFFE87E58–0xFFE87F53` (252 B), `0xFFE87FFC–0xFFE8808E` (147 B), `0xFFE8821E–0xFFE88232` (21 B), `0xFFE88830–0xFFE88859` (42 B), `0xFFE88899–0xFFE888C2` (42 B), `0xFFE8914B–0xFFE891B3` (105 B), `0xFFE89493–0xFFE894FB` (105 B), `0xFFE8997F–0xFFE89A26` (168 B), `0xFFE89A3C–0xFFE89B8B` (336 B), `0xFFE89C73–0xFFE89CC6` (84 B), `0xFFE8BB81–0xFFE8C486` (2,310 B), `0xFFE8C49C–0xFFE8CC90` (2,037 B), `0xFFE8CCE5–0xFFE8CE0A` (294 B), `0xFFE8CE20–0xFFE8CF99` (378 B), `0xFFE8CFAF–0xFFE8D056` (168 B), `0xFFE8D096–0xFFE8D63E` (1,449 B), `0xFFE8D654–0xFFE8D6D1` (126 B), `0xFFE8D6E7–0xFFE8DEDB` (2,037 B), `0xFFF102BB–0xFFF102C7` (13 B). |
| BD8DIN FXP MAIN | Compiles FXP MAIN v3.0.1 code and applies its hooks, button table, and C2/C4 segments: 525 B of MAIN code, 1,248 B in C2, and 1,264 B in C4 (allocated within `0xFFF7C880..0xFFF7D4E4`, strictly after `mic-func-cjk` with no overlap). | 20 registered ranges, 3,115 B total; 3,055 B changed: `0xFFE9B7E0–0xFFE9B7E3` (4 B), `0xFFEA12FB–0xFFEA12FE` (4 B), `0xFFED60CB–0xFFED60CF` (5 B), `0xFFED7AF1–0xFFED7AF5` (5 B), `0xFFED7F3F–0xFFED7F4B` (13 B), `0xFFF004F3–0xFFF004F6` (4 B), `0xFFF0C7F6–0xFFF0C7F8` (3 B), `0xFFF0CC47–0xFFF0CC4A` (4 B), `0xFFF0CFEE–0xFFF0CFF0` (3 B), `0xFFF0CFF5–0xFFF0CFFA` (6 B), `0xFFF0D03E–0xFFF0D040` (3 B), `0xFFF0D076–0xFFF0D079` (4 B), `0xFFF0D0B7–0xFFF0D0B9` (3 B), `0xFFF0D297–0xFFF0D29B` (5 B), `0xFFF0ED42–0xFFF0ED45` (4 B), `0xFFF0EDC5–0xFFF0EDC8` (4 B), `0xFFF0F1CE–0xFFF0F1D1` (4 B), `0xFFF68BA0–0xFFF6907F` (1,248 B), `0xFFF7C880–0xFFF7CD6F` (1,264 B), `0xFFF87DC2–0xFFF87FCE` (525 B). |
| `mic-func-cjk` (relocated build) | Adds MIC P1..P4 values such as “short press: previous / short press: menu”; places the 525 B value table and 90 B dispatch hook in C4, with a 3 B gap. | 13 ranges, 652 B registered, 628 B changed: `0xFFEED0DA–0xFFEED0DD` (4 B), `0xFFF07ADB–0xFFF07ADD` (3 B), `0xFFF07AE8–0xFFF07AED` (6 B), `0xFFF12E92–0xFFF12E94` (3 B), `0xFFF12EA6–0xFFF12EA8` (3 B), `0xFFF12EBA–0xFFF12EBC` (3 B), `0xFFF12ECE–0xFFF12ED0` (3 B), `0xFFF21B37–0xFFF21B39` (3 B), `0xFFF21BA7–0xFFF21BA9` (3 B), `0xFFF21C17–0xFFF21C19` (3 B), `0xFFF21C87–0xFFF21C89` (3 B), C4 text `0xFFF7C600–0xFFF7C80C` (525 B), C4 hook `0xFFF7C810–0xFFF7C869` (90 B). |
| `mic-func-no-longpress` | Decreases nine counters from 24 to 23 after the preceding layer, hiding the long-press-menu option. | Nine registered 3 B instruction ranges, with 1 B changed in each (9 B total): `0xFFF07ADB–0xFFF07ADD`, `0xFFF12E92–0xFFF12E94`, `0xFFF12EA6–0xFFF12EA8`, `0xFFF12EBA–0xFFF12EBC`, `0xFFF12ECE–0xFFF12ED0`, `0xFFF21B37–0xFFF21B39`, `0xFFF21BA7–0xFFF21BA9`, `0xFFF21C17–0xFFF21C19`, and `0xFFF21C87–0xFFF21C89`. All are within ranges already registered by `mic-func-cjk`. |

SQ9PD V40 has 322 registered ranges and changes 10,573 B. The full range list and expected preimage bytes are in `release-inputs/vendor/fxp/tools/sq9pd_mod_data.json`; the generated MAIN layer manifest records all 322 ranges. FXP MAIN's toolchain output matches the locked FXP MAIN target; this composition does not apply SQ9PD again.

## English MAIN

The `main-en` step in `build_release.py` calls `tools/build_main_en.py`. English MAIN retains the language-independent 98–99 MHz, ATAS CAT down-step, and APRS PATH recipes. It excludes `menu-cjk-text`, `mic-func-cjk`, and `mic-func-no-longpress`, and does not synchronize Chinese menu-match constants.

| Layer / build step | Input SHA-256 | Output SHA-256 | Changed bytes |
|---|---|---|---:|
| Official MAIN V01-13 → SQ9PD V40 | `de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | 10,573 |
| `lo-98-99-fix` | `a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | 1 |
| `atas-cat-down-fix` | `930a683f95e1cb1926246b7fc740790e8edeb8670bf5d9572f467bdfcedcf53e` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | 1 |
| `aprs-path-select-1-4` | `88e708ab63f5948fb5b03268d189b8ed34150436c11aa34f4a2a26b8826cdefb` | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | 3 |
| BD8DIN FXP MAIN | `43a44b27d4877c654c8a937668f8efd97a933c0cb3db0f43fd2d094df612835a` | `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4` | 3,055 |

Final English MAIN: SHA-256 `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4`, SFL CRC `91E8BB15` (3,245,284 B). The English write ranges correspond to the three repair recipes above and FXP MAIN; FXP's 20 ranges are the same as in the Chinese branch. The build step is `main-en` → `build_main_en.py`.

## DISPLAY composition

`build_release.py` first creates the SQ9PD V35 menu base from the official DISPLAY input. Both language builds share this layer.

| Layer / build step | Input SHA-256 | Output SHA-256 | Notes |
|---|---|---|---|
| Official DISPLAY V01-10 → SQ9PD V35 (`sq9pd_v35_display`) | `962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba` | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | Shared by both languages; SFL CRC `C43EE84B`. |
| Font-fixture SFL → extracted v16a font | `d77fd9bdae140bee25096a5c867f8e46086c24320ce80fff6eb991314fe82bdc` | `f02dd56fc453cb2f801519920a273cf3ece28829146cf789742b86c99c88fc03` | Font-content SHA-256, 2,020,484 B, CRC32 `B3BC2DD2`. |
| Chinese font locator (`zh-cjk-font-locator`) | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `7a719bb9873eb120375fe6d39fe1aece960b15a316c4f459d6ae3947742f37e2` | Font-locator entry `0x60415BAC`, P1 code, and CJKT font package at NOR `0x2D0000`. |
| DISPLAY side of `menu-cjk-text` (`zh-display-menu-cjk`) | `7a719bb9873eb120375fe6d39fe1aece960b15a316c4f459d6ae3947742f37e2` | `5f85fd0adeae73bfcfc494da3f431d31c4dde03486c15db5e07ed632dab2aefb` | Adds DISPLAY decode hooks, code tables, and menu text; it also produces MAIN text-side output `5ff8d909…` from MAIN pre-menu hash `43a44b27…`. |
| Firmware-update-page match constants (`zh-display-main-match`) | `5f85fd0adeae73bfcfc494da3f431d31c4dde03486c15db5e07ed632dab2aefb` | `5984ba5f732e31ab28f5ee9e8bd867a6989d51c53e590fd46066a5825d37cf00` | Synchronizes `0x606BF60E` (20 B) and `0x606BF623` (21 B) with final Chinese MAIN `2e4ea15f…`. |
| Recipe-subset reconstruction candidate (including APP-button gate) | `5984ba5f732e31ab28f5ee9e8bd867a6989d51c53e590fd46066a5825d37cf00` | `701441ae9a3f91050f002eb35ea9f1aef51ac62bf03016dc4408b34b9e8d5ee9` | Writes 2 B at `0x604C04D6` (`09 2b`→`0e 2b`); for baseline comparison only, not the actual input to `display-zh`. |
| `display-zh`: FSX v3 (`impl/build_r9.py --lang zh`) | `f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac` | `aaf7efa98ea758a3d9a2a9fdfda182dbf8c52263e55ef0dde14de31b7045b8e9` | Uses the locked `baseline-v2-dev` Chinese DISPLAY as its actual baseline; output SFL CRC `CBFE54A9` (4,973,984 B). |
| `display-en`: FSX v3 (`impl/build_r9.py --lang en`) | `82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c` | `55ddd3ba27fa72923e2d85f648eaaf2f0f6cd488d4cfc4e05f2c07ea1976589a` | Builds directly from the English SQ9PD V35 base; it does not apply the Chinese font locator, menu localization, or Chinese update-page constants. Output SFL CRC `B6886520` (2,940,423 B). |

### Locked Chinese DISPLAY baseline difference

The current build can create a candidate SFL `701441ae…` from SQ9PD V35, the Chinese font locator, `menu-cjk-text`, and MAIN-match constants, then compare it with the locked Chinese baseline `f7edc069…`. `release-manifest.json` records 13,220 overlapping bytes that differ across 136 spans; the candidate is 3,788 B shorter than the locked baseline. The payloads are not identical. Therefore `display-zh` reads the locked `baseline-v2-dev` directly and then applies FSX v3. The candidate reconstruction hash is not the direct input to the final Chinese DISPLAY build. The English build uses the SQ9PD V35 base as the input to `build_r9.py` and omits the Chinese layers above.

## Release outputs and reproducible steps

Start with a matching pair of official MAIN V01-13 and DISPLAY V01-10 SFL files. `tools/build_release.py` then:

1. Checks the official inputs and `release-inputs/SHA256SUMS.json`, then creates `sq9pd_v35_display`.
2. Runs `main-zh` (`compose_main.py`) and `main-en` (`build_main_en.py`).
3. Runs `display-zh` / `display-en` (`impl/build_r9.py`) and combines each language's MAIN, DISPLAY, and SD tree.
4. Writes `release-manifest.json` with hashes for the outputs and SD files.

Final SHA-256 values for the four SFL files: Chinese MAIN `2e4ea15f79556b717e48d53ac78e4e0f266aa98abd2c19092d55964d972d777f`; Chinese DISPLAY `aaf7efa98ea758a3d9a2a9fdfda182dbf8c52263e55ef0dde14de31b7045b8e9`; English MAIN `1d1c7f7729679aa3230722d1b93cfedc09c72ab0b1da10c9f7336252dd6762e4`; English DISPLAY `55ddd3ba27fa72923e2d85f648eaaf2f0f6cd488d4cfc4e05f2c07ea1976589a`.
