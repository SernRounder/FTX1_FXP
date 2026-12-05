# cjk-font-locator (DISPLAY V0110)

**Recipe type:** `code`. This enables DISPLAY to use a byte-level modified TrueType font stored in the app payload at `0x2D0000`, allowing Simplified Chinese channel labels.

**Method:** The font locator entry at `0x60415BAC` branches to locator code in P1. Within the NOR window, the locator looks for a `CJKT` package whose CRC and build value match, then returns the font in that slot. If none is found, it follows the original path (the stock font locator at NOR `0x4000`). Rendering, glyph lookup, and preflight code are not modified.

**Input:** The font file supplied with `--font` is produced by the `cjk-font` font-source recipe and the selected glyph-table recipe (`inputs/fonts.lock.json` is in `cjk-font/`). This recipe has `requires: ["cjk-font"]`.

**Build** (the script is valid only for V0110): `src/cjk_font_locator.py build --sfl <SFL> --font <font> --out <DIR>`. It writes only the entry and P1 locator code, and appends the font as a CJKT package at `0x2D0000`. NOR export is a separate `nor-dump` recipe. For boot emulation, run `cjk-font/src/font_init_emu.py <SFL>`.

**Risk:** Font constraints are documented in section 5 of `modules/DISPLAY/V0110/topics/cjk-font/REPORT.md` (glyph count, upper bound for cmap growth, and prohibition on saving the whole font with fontTools).

**Verification:** `device-tests/DISPLAY/V0110/2026-11-13-v15.md`.
