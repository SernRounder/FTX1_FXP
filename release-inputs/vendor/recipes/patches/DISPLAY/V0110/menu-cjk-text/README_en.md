# menu-cjk-text (DISPLAY side)

Localizes menu and key text. The stock text path turns each byte directly into a 16-bit code unit. This recipe hooks three entry points with a two-byte decoder, expanding “lead byte `0x80`/`0x9F` + index” into Unicode code points. Strings remain replaced in place in their original slots; the font cmap is not changed.

| Item | Address | Length | Description |
|---|---:|---:|---|
| Entry trampoline `cave0` | `0x60481D88` | 60 B | Change `0x60423D64` to `b cave0`; decode `r1/r2` in the current frame, then replay the original `push` |
| A trampoline `caveA` | `0x60481DA8` | 28 B | Redirect the `bl` at `0x6042C8F8` here; decode, then tail-branch to `0x604243D4` |
| `0x80` code table | `0x60481E40` | 512 B | 254 indices; index 0 is disabled |
| `0x9F` code table | `0x604104F8` | 254 B | Uses indices `0x21–0x7E`, skipping `0x5C` |
| Shared core | `0x604105F8` | 164 B | Compress two code units into one code point and return the new count |
| B trampoline `caveB` | `0x6041069C` | 116 B | Byte loop at `0x604758E4`; write a code point on a table hit, otherwise replay the original instruction |

## Build

The tool is `src/apply_cjk_text.py`. It reads the DISPLAY and MAIN bases for this build together and outputs SFL files for both modules. `src/sync_match_consts.py` is the second step: DISPLAY uses `strcmp` at `0x604C6834`/`0x604C68F4` to compare constants at `0x606BF60E`/`0x606BF623`. The localized MAIN fields must be copied byte-for-byte to these constants for the firmware-update page to open.

```sh
python -I patches/DISPLAY/V0110/menu-cjk-text/src/apply_cjk_text.py \
    --display-base <DISPLAY base> --main-base <MAIN base> \
    --csv patches/DISPLAY/V0110/menu-cjk-text/inputs/MENU-CJK-TABLE.csv \
    --out-dir <OUT> --skip-aprs-code
python -I patches/DISPLAY/V0110/menu-cjk-text/src/sync_match_consts.py \
    --display-sfl <DISPLAY output from apply> --main-sfl <final MAIN SFL from the same build> --out-dir <OUT>
```

- The CSV is the recipe's only text source (`inputs/MENU-CJK-TABLE.csv`: 742 active rows and 309 Chinese characters). Value strings are checked against the original English display length; overlong strings or pairs crossing a two-byte boundary are rejected. Right-aligned 21 B value slots retain 12 B of leading spaces.
- The code tables are generated from CSV translations. Adding or removing translations changes their indices, so `patch.json` must be updated at the same time.
- Build dependencies are keystone-engine (assembling `src/cave_decode.S`) and fontTools (font checks); SFL container handling is included.
- The input must already contain the `CJKT` font package at `0x2D0000` (build `cjk-font` and `cjk-font-locator` first).

## APRS and SQ9PD

- By default, the recipe writes the APRS STN LIST / MSG LIST row labels (`台站`/`消息`) and checks that the preceding `操作`/`显示类型` row is already localized; it refuses to proceed if the precondition fails. The three PATH-limit bytes are written by `aprs-path-select-1-4`; use `--skip-aprs-code` here to skip them.
- When combined with `sq9pd-v40-v35-external`, the recipe also writes 17 DISPLAY bottom-bar labels owned by SQ9PD. These writes are marked `conditional: sq9pd-v40-v35-external` in `patch.json`. They are automatically skipped without SQ9PD, and the code-table character set is unchanged.

## Not included

- No value-slot strings for APRS PATH1..4; those are callsign and SSID values in the user's EEPROM.
- The first row of the `PAGE 1-1` and LOCK/UNLOCK buttons remains in English because its source has not been located.

## Verification

Run `tests/check_manifest.py --module DISPLAY` and `tests/test_patch_json.py`. Review the device-tested results in `device-tests/DISPLAY/V0110/2026-11-13-v15.md`.
