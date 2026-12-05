# Release Notes: FSX v3.0.0

## Features

- The platform and application interfaces use v3. The FXV3 application ABI is `0x0300`, and the minimum platform version is `0x00030000`.
- The launcher registers up to 40 applications. Icons for the current page stay in the 10-slot B1 primary cache. While the desktop is active, FB1 is also borrowed for a secondary icon cache holding up to 40 icons. The secondary cache is invalidated before an app starts, and the memory is handed to the app unchanged, so the app's available memory is unchanged.
- A page turn submits one screen update. Icons that are not ready yet use a blank placeholder; once loaded, only that icon's region is updated. Rapid dial rotation jumps to the final page.
- The bilingual About page shows the platform version, build information, contributor credits, and project status.
- The DISPLAY runtime module and applications load from the SD card. Complete Chinese and English SD-card trees are included.
- Documentation covers the updated animation, paged-font, and application SDK formats.

## Transmit interface

Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using the [TX API documentation](docs/TX-API_en.md). Transmit features built into FXP applications are unaffected.

## Integrated contributions

- Simplified Chinese support, menu localization, Chinese frequency entry, microphone/APRS customization, and the ATAS CAT fix — By BI7KGD
- CW and FT8 decoding, and the FXP plugin platform — By BD8DIN
- 98–99 MHz fix — By BD7PPA
- SWR scan and four-page bottom-bar customization — By SQ9PD

## Fixes in this release

- Fixed screen flicker when turning pages with the dial (the same page was being submitted more than once).
- Fixed icons briefly showing the default image for about half a second when turning pages or returning from an app.
- Fixed stack overflow and FB2 pool overrun on the app-return path, and the inability to leave an app after a hard BACK hang (a long BACK press forces a return).
- Moved the runtime module and launcher to the SD card to free resident memory and improve app stability.
- Added capability bits and link-state gating to the transmit, audio-ring, and radio-control interfaces.

## Known limitations

See section 9 of `docs/CONTRACT-V3.md`. Known limitations include the absence of MMU app isolation and incomplete pointer validation for some interfaces. The `docs/TX-API_en.md` document describes transmit calls and runtime behavior.
