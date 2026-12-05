# mic-func-no-longpress (MAIN)

After `mic-func-cjk`, this recipe lowers the upper limit on five MIC P menu items from 24 to 23, removing “long press: menu” from the selectable values. Value 22 (short press: previous) and value 23 (short press: menu) remain. The dispatch code and value strings are unchanged.

## Writes

Nine 3-byte counter instructions, all within ranges already registered by `mic-func-cjk`. This recipe decrements them a second time at the same addresses (`3d 85 18`→`3d 85 17`, `75 42 18`→`75 42 17`, `75 51 19`→`75 51 18`); it registers no new addresses. The tool compares each byte against the `mic-func-cjk` output and exits if any byte differs.

## Build

```sh
python -I patches/MAIN/V0113/mic-func-no-longpress/src/mic_no_longpress.py \
    --main-sfl <mic-func-cjk MAIN output> --out-dir <OUT>
```

`requires: mic-func-cjk`. The output is `FTX-1_MAIN_V0113.SFL`. On the v1.7 baseline dated 2026-11-23, its SHA-256 is `14fdbc96…` (CRC `0927FF41`).

## Verification and HIL

`tests/test_recipe.py` checks the write table and dependency. On hardware, the MIC P1..P4 value list should contain only “short press: previous” and “short press: menu”; short presses should execute the selected function. See `device-tests/MAIN/V0113/2026-11-23-baseline-v1.7.md`.
