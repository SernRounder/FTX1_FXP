# Release Notes: FSX v3.0.2

## Highlights & Features (ABI `0x0301` compatible / Platform `0x00030002`)

- **SUB DIAL Launcher Navigation & Press-to-Launch**:
  - Claims `FSX_ENC_SUB_DIAL` while on the FSX desktop (leaving `MAIN_DIAL` VFO and `MAIN_DSP` AF volume passed straight through to stock radio control) and resets cleanly before launching apps or returning to stock.
  - Rotating `SUB DIAL` steps smoothly through all installed apps with seamless wrap-around, multi-detent support, automatic page flipping across page boundaries, throttled click feedback, and focus synchronization with `FUNC` page turns and touchscreen taps.
  - Renders a crisp high-contrast cyan focus frame, highlighted label, and indicator bar on the selected icon (with clean background restoration during incremental icon updates to prevent double-alpha darkening).
  - Pressing `SUB DIAL` (`0x0320` press edge with hold/return guards) launches the selected app via the standard zoom animation path; safely ignored for app launching while the About screen is open (where `SUB DIAL` turns pages and pressing it or `BACK` closes About).
- **Backward Compatibility**: Bumps `FSX_V3_PLATFORM_VERSION` to `0x00030002` while keeping `FSX_V3_ABI_VERSION` at `0x0301` for full compatibility with v3.0.1 applications.

## Audit Fixes, Runtime Hardening & App Upgrades

- **Platform & TX Link Hardening**: Consolidates all v3.0.1 on-radio audit fixes (UART TX/ACK race & encoder semaphore fixes, AF volume passthrough, VFPv3-D32/NEON multi-task switching, managed RTOS sync, CAT RPC, RF scope ring, and removal of temporary bring-up guardrails).
- **FT8 / FT4 / JS8 & CW Skimmer Upgrades**:
  - **FT8 / FT4 / JS8**: Migrated all hot deep-decoder buffers (`spec`, `fft_buf`, `ft8_deep`, `channel`, twiddles) into a 480 KiB static cacheable Write-Back **B0 SRAM** arena (~632 KiB total zero-spill `fast_pool`) to eliminate uncached SO VRAM stalls; added 800 ms coalesced UI repaint throttling during active decoding (with immediate redraw on user input and decode completion); hardened Fake-It Split, TX state machine, and JS8 dictionary/multi-frame continuation — all 7 host verification suites passing.
  - **CW Skimmer**: Capped active decoder pool to 4 channels (`CW_SKIMMER_MAX_CH = 4`, `HI_BIN = 256` / 3 kHz) and eliminated `cw-dec` audio ring backlog and `state_sem` lock contention; added per-FB (`FB0`/`FB1`) 17-region dirty-rect tracking, zero-VRAM-read opaque AA tiles, and even-aligned 32-byte `STMIA` burst blits, cutting dual-pane steady-state render time to ~4.5 ms/frame (sustained 20 fps) while preserving RF+AF dual-pane and single-pane RF views.

---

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
