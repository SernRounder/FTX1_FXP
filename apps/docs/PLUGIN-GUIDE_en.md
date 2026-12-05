# FSX v3 Plugin Development Guide

This guide covers only the FXV3 application format and v3 API. Both FSX v1 (`FXA1`) and FXP V2 (`FXP2`) are unsupported; the desktop rejects legacy packages and prompts users to upgrade to v3. See [`docs/MIGRATE-FXP-V2-TO-V3.md`](../../docs/MIGRATE-FXP-V2-TO-V3.md) for migrating from FXP V2.

## Lifecycle

The entry point is `int app_main(const fsx_v3_ctx *ctx)`. Check each group's `struct_size`, `version`, and required capability bits. Use only services supplied by `ctx`. Close files, stop and join owned tasks, release leases, and honor BACK before returning. The v3 runtime enforces a second cleanup and exit barrier.

Provide Chinese and English names and UI text. Apps that need native diagnostic access must be marked `trusted_diagnostic` by the packer and must check `sys.trusted_diagnostic()` before enabling those paths. This flag identifies trusted software; it is not isolation or signature verification.

## Memory and display

Framebuffers are uncached and should normally only be `blit_rect()` destinations (or direct targets for low-rate static screens). Prefer the cacheable canvas at `0x607ED340` from `gfx.canvas_acquire()` (available when code+BSS ≤ `0x4800` B); `gfx.present()` then copies from `0x607ED340` to the backbuffer and flips. If an app draws directly into `gfx.backbuffer()` (or blits a leased buffer into `backbuffer()`), do not call `gfx.canvas_acquire()`, and `gfx.present()` will flip without overwriting the backbuffer from B0. Use ranges and permissions returned by `mem.regions()`; do not derive fixed addresses. Code, BSS, leases, canvases, and the runtime module must not overlap.

Call `time.delay_ticks()` each frame and check `input.back_pending()` during long operations. Radio snapshots and receive audio capture are read-only; no transmit or playback controls are exposed. Use generation-tagged handles from the `fs` group and do not share raw platform handles between apps. **Note: a v3 app can have at most 1 file open at a time** — stock MiSPO FAT allows at most 2 concurrent open files, and the paged system font `UI/FONT.FXF` stays open throughout FSX (`.ftx1app` and any `<= 12 KiB` supplement font are loaded into memory and closed before `app_main`). Always `fs.close()` one file before opening the next; exceeding the limit causes `fs.open()` to return `0` with `sys.fs_last_error() == FSX_V3_E_TOO_MANY_OPEN` (`"Too many open files"`).

## Build and format

SD applications use the `.ftx1app` extension and the `FXV3` container magic. Package with `apps/fsx_v3_pack.py` and deploy the `APP/UI/FSX.ftx1sys` runtime whose CRC matches the firmware. Do not create `FXA1`, `.FXA`, or `FXP2` application packages.

See [`docs/API-V3.md`](../../docs/API-V3.md) for container fields, capabilities, memory layout, and task exit requirements.
