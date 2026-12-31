[简体中文](LOCALIZATION.md) | **English**

# Localization guide

To build FTX-1 firmware in another language, use the Chinese version as a reference. It has two independent parts, and you can do just one of them. Please open an issue first with the language and scope.

## 1. The FSX platform interface

This is the platform's own text. It is the smaller job, so it is a good place to start.

| Content | Location |
|---|---|
| Desktop, notices, and errors | `impl/fsx_strings.h`, one set of strings per language |
| About pages | `apps/about/about_zh.txt` and `about_en.txt`, packed by `gen_about.py` |
| Font | `impl/gen_fxf.py` builds `FONT.FXF`; see the [font format](FONT-FORMAT_en.md) |
| Version line on the boot screen | `impl/startup_caption.py`; the version comes from the About page |
| Build language | `--lang` in `impl/build_r9.py` |

The platform and the app package format currently know only Chinese and English. A third language needs new language numbers and app metadata, so discuss it in an issue first to keep existing apps working.

## 2. The radio's own menus

Menu text is spread across the MAIN and DISPLAY modules in fixed-length fields, one byte per character. The Chinese version works like this:

| Step | Approach | Reference |
|---|---|---|
| Glyphs | Put a TrueType font with the needed glyphs into DISPLAY and make the font locator find it | [cjk-font-locator](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/cjk-font-locator/README_en.md) |
| Encoding | Store each Chinese character in 2 bytes; DISPLAY decodes it to Unicode | [menu-cjk-text](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/menu-cjk-text/README_en.md) |
| Translations | Keep all text in one CSV with addresses and maximum lengths | [MENU-CJK-TABLE.csv](../release-inputs/vendor/recipes/patches/DISPLAY/V0110/menu-cjk-text/inputs/MENU-CJK-TABLE.csv) |
| Matching constants | DISPLAY finds the update page by its text, so both modules must use the same translation | `sync_match_consts.py` |
| Microphone menu | Translated microphone key options | [mic-func-cjk](../release-inputs/vendor/recipes/patches/MAIN/V0113/mic-func-cjk/README_en.md) |

A language in the Latin alphabet can replace the text directly if the stock font has every glyph, without a new font or 2-byte encoding. Check the font first for accented letters.

## Things to watch

- A translation must not be longer than the original field, or it overwrites neighboring data. The tools check this and reject text that is too long.
- MAIN and DISPLAY must come from the same build, or the firmware update page may not open.
- Do not change the first `0x2B40` bytes of DISPLAY or other protected regions. Three-key recovery depends on them.
- Use only fonts you may distribute, and list them in the [third-party notices](../THIRD_PARTY_NOTICES_en.md).
- Before flashing, have the official firmware ready and confirm that three-key recovery works.

See [building from source](BUILD_en.md) and the [contributing guide](../CONTRIBUTING_en.md).
