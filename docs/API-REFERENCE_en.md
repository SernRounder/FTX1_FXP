# FSX v3.1.5 API Reference (generated from `apps/fsx_v3_api.h`)

This page documents each function pointer in `apps/fsx_v3_api.h` (ABI `0x0301`, platform `0x00030105`, compatible with `min_platform >= 0x00030001`). Signatures and parameter names come from the header; return semantics, capability gates, and implementation notes are derived from `impl/fsx_v3_module.c`. Thread safety and timing bounds not established by source are marked unspecified/unmeasured.

## Global error codes

Global format error codes (individual functions return a subset)

Evidence: `impl/fsx_v3_format.h:enum fsx_v3_status`; [A].

- `0 FSX_V3_OK` success.
- `-1 INVALID` invalid argument, null pointer, path format, or path-length failure.
- `-2 UNSUPPORTED` unavailable capability, version, link state, or ROM signature mismatch.
- `-3 FULL` no free slot in a resource pool/queue.
- `-4 STALE` expired or released handle.
- `-5 RANGE` invalid range/count.
- `-6 TIMEOUT` wait timed out.
- `-7 IO` file or lower-level I/O error.
- `-8 BUSY` resource busy/conflict.
- `-9 TOO_MANY_OPEN` concurrent open file limit reached (2 handles).

## Function entries

### `fsx_v3_gfx_api_t`

#### `canvas_acquire`

- **C signature:** `void * (*canvas_acquire)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `void *`; interpret according to the function declaration.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.canvas_acquire`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `present`

- **C signature:** `int32_t (*present)(uint32_t y, uint32_t height)`
- **Parameters:** Parameter names and C types: `y` (`uint32_t`), `height` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.present`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `backbuffer`

- **C signature:** `uint32_t (*backbuffer)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.backbuffer`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_rect`

- **C signature:** `void (*fill_rect)(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t color)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`uint32_t`), `y` (`uint32_t`), `w` (`uint32_t`), `h` (`uint32_t`), `color` (`uint16_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_rect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `blit_rect`

- **C signature:** `void (*blit_rect)(uint32_t dst_fb, const uint16_t *src, uint32_t dst_x, uint32_t dst_y, uint32_t w, uint32_t h, uint32_t src_stride_px)`
- **Parameters:** Parameter names and C types: `dst_fb` (`uint32_t`), `src` (`const uint16_t *`), `dst_x` (`uint32_t`), `dst_y` (`uint32_t`), `w` (`uint32_t`), `h` (`uint32_t`), `src_stride_px` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.blit_rect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_grad_v`

- **C signature:** `void (*fill_grad_v)(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t top, uint16_t bottom)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`uint32_t`), `y` (`uint32_t`), `w` (`uint32_t`), `h` (`uint32_t`), `top` (`uint16_t`), `bottom` (`uint16_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_grad_v`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_rrect_aa`

- **C signature:** `void (*fill_rrect_aa)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h, int32_t radius, uint16_t color, uint8_t alpha)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`int32_t`), `y` (`int32_t`), `w` (`int32_t`), `h` (`int32_t`), `radius` (`int32_t`), `color` (`uint16_t`), `alpha` (`uint8_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_rrect_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_circle_aa`

- **C signature:** `void (*fill_circle_aa)(uint32_t fb, int32_t cx_q8, int32_t cy_q8, int32_t radius_q8, uint16_t color, uint8_t alpha)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `cx_q8` (`int32_t`), `cy_q8` (`int32_t`), `radius_q8` (`int32_t`), `color` (`uint16_t`), `alpha` (`uint8_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_circle_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_utf8_scale`

- **C signature:** `void (*draw_utf8_scale)(uint32_t fb, int32_t x, int32_t y, const char *text, uint16_t color, uint32_t scale)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`int32_t`), `y` (`int32_t`), `text` (`const char *`), `color` (`uint16_t`), `scale` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_utf8_scale`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `frosted_rrect`

- **C signature:** `void (*frosted_rrect)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h, int32_t radius, uint16_t tint, uint8_t alpha)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`int32_t`), `y` (`int32_t`), `w` (`int32_t`), `h` (`int32_t`), `radius` (`int32_t`), `tint` (`uint16_t`), `alpha` (`uint8_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.frosted_rrect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_utf8`

- **C signature:** `void (*draw_utf8)(uint32_t fb, uint32_t x, uint32_t y, const char *text, uint16_t color)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`uint32_t`), `y` (`uint32_t`), `text` (`const char *`), `color` (`uint16_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_utf8`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_text_aa`

- **C signature:** `void (*draw_text_aa)(uint32_t fb, int32_t x, int32_t y, const char *text, uint16_t color, uint32_t size_id)`
- **Parameters:** Parameter names and C types: `fb` (`uint32_t`), `x` (`int32_t`), `y` (`int32_t`), `text` (`const char *`), `color` (`uint16_t`), `size_id` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_text_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `measure_text_aa`

- **C signature:** `uint32_t (*measure_text_aa)(const char *text, uint32_t size_id)`
- **Parameters:** Parameter names and C types: `text` (`const char *`), `size_id` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `GFX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.measure_text_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `screenshot_request`

- **C signature:** `int32_t (*screenshot_request)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SCREENSHOT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.screenshot_request`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_fs_api_t`

Apps may hold up to 2 concurrent open files; opening a 2nd file lazily suspends `UI/FONT.FXF` while retaining its RAM index and glyph LRU cache, and app exit suspends it and verifies/recovers the font service on desktop return. `stat()` reads the RAM size (`FILE* + 0x2C`) for currently open files and uses `opendir`/`readdir` without consuming a file handle for closed files or directories; `rename()` uses `FAT_RENAME` (leaf filename) within a directory and `FAT_MOVE` (`0x60473914`) across directories; `remove()` rejects open files (`FSX_V3_E_BUSY`) and removes empty directories (via the `fsx_allow_rmdir`-gated hook at `0x6046BF0C`); `mkdir()` returns `FSX_V3_OK` when the target already exists as a directory. Paths are normalized and checked for format/length, without protected-system-path write checks. v3.1.6a's optional `FSX_V3_CAP_USB_TRANSPORT` capability (bit 20) uses the existing `fs.reserved[0]` slot and is retrieved with `fsx_v3_get_fs_ext()`; `transport_claim/read/write/release` provide app-owned transport without changing ABI offsets. [Evidence: `apps/fsx_v3_api.h:fsx_v3_fs_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `open`

- **C signature:** `fsx_v3_file_t (*open)(const char *path, const char *mode)`
- **Parameters:** Parameter names and C types: `path` (`const char *`), `mode` (`const char *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `fsx_v3_file_t`; interpret according to the function declaration.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.open`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `read`

- **C signature:** `int32_t (*read)(fsx_v3_file_t file, void *buffer, uint32_t bytes, uint32_t *read_bytes)`
- **Parameters:** Parameter names and C types: `file` (`fsx_v3_file_t`), `buffer` (`void *`), `bytes` (`uint32_t`), `read_bytes` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `write`

- **C signature:** `int32_t (*write)(fsx_v3_file_t file, const void *buffer, uint32_t bytes, uint32_t *written_bytes)`
- **Parameters:** Parameter names and C types: `file` (`fsx_v3_file_t`), `buffer` (`const void *`), `bytes` (`uint32_t`), `written_bytes` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.write`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `seek`

- **C signature:** `int32_t (*seek)(fsx_v3_file_t file, int32_t offset, int32_t origin)`
- **Parameters:** Parameter names and C types: `file` (`fsx_v3_file_t`), `offset` (`int32_t`), `origin` (`int32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.seek`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `close`

- **C signature:** `int32_t (*close)(fsx_v3_file_t file)`
- **Parameters:** Parameter names and C types: `file` (`fsx_v3_file_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.close`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `mounted`

- **C signature:** `uint32_t (*mounted)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.mounted`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `opendir`

- **C signature:** `fsx_v3_dir_t (*opendir)(const char *path)`
- **Parameters:** Parameter names and C types: `path` (`const char *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `fsx_v3_dir_t`; interpret according to the function declaration.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.opendir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `readdir`

- **C signature:** `int32_t (*readdir)(fsx_v3_dir_t dir, char *out_name, uint32_t capacity, uint8_t *out_attr)`
- **Parameters:** Parameter names and C types: `dir` (`fsx_v3_dir_t`), `out_name` (`char *`), `capacity` (`uint32_t`), `out_attr` (`uint8_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.readdir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `closedir`

- **C signature:** `int32_t (*closedir)(fsx_v3_dir_t dir)`
- **Parameters:** Parameter names and C types: `dir` (`fsx_v3_dir_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.closedir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `mkdir`

- **C signature:** `int32_t (*mkdir)(const char *path)`
- **Parameters:** Parameter names and C types: `path` (`const char *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.mkdir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `remove`

- **C signature:** `int32_t (*remove)(const char *path)`
- **Parameters:** Parameter names and C types: `path` (`const char *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.remove`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rename`

- **C signature:** `int32_t (*rename)(const char *old_path, const char *new_path)`
- **Parameters:** Parameter names and C types: `old_path` (`const char *`), `new_path` (`const char *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.rename`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stat`

- **C signature:** `int32_t (*stat)(const char *path, fsx_v3_file_stat_t *out)`
- **Parameters:** Parameter names and C types: `path` (`const char *`), `out` (`fsx_v3_file_stat_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.stat`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `tell`

- **C signature:** `int32_t (*tell)(fsx_v3_file_t file)`
- **Parameters:** Parameter names and C types: `file` (`fsx_v3_file_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous file/media operation; acquires internal resource lock or waits on storage. No latency bound is specified.
- **Required capability:** `FS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.tell`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_input_api_t`

`set_back_mode()` switches short-press BACK between exit (`0`) and key-ring delivery (`1`); long-press BACK and `KEY_POWER` always remain platform-owned. `set_key_passthrough()` resets on app exit. [Evidence: `apps/fsx_v3_api.h:fsx_v3_input_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `poll_touch`

- **C signature:** `uint32_t (*poll_touch)(int32_t *x, int32_t *y)`
- **Parameters:** Parameter names and C types: `x` (`int32_t *`), `y` (`int32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_touch`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `poll_keys`

- **C signature:** `uint32_t (*poll_keys)(uint16_t *last_key)`
- **Parameters:** Parameter names and C types: `last_key` (`uint16_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_keys`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pop_key_event`

- **C signature:** `uint32_t (*pop_key_event)(uint16_t *code, uint8_t *subtype)`
- **Parameters:** Parameter names and C types: `code` (`uint16_t *`), `subtype` (`uint8_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.pop_key_event`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `poll_encoder`

- **C signature:** `int32_t (*poll_encoder)(uint32_t id)`
- **Parameters:** Parameter names and C types: `id` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_encoder`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `encoder_claim`

- **C signature:** `uint32_t (*encoder_claim)(uint32_t mask)`
- **Parameters:** Parameter names and C types: `mask` (`uint32_t`).
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `ENCODER_EXCLUSIVE`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.encoder_claim`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `back_pending`

- **C signature:** `uint32_t (*back_pending)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.back_pending`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_touch_diag`

- **C signature:** `uint32_t (*get_touch_diag)(int32_t *cal_x, int32_t *cal_y, int32_t *pre_x, int32_t *pre_y, uint32_t *raw_event)`
- **Parameters:** Parameter names and C types: `cal_x` (`int32_t *`), `cal_y` (`int32_t *`), `pre_x` (`int32_t *`), `pre_y` (`int32_t *`), `raw_event` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.get_touch_diag`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_back_mode`

- **C signature:** `uint32_t (*set_back_mode)(uint32_t mode)`
- **Parameters:** Parameter names and C types: `mode` (`uint32_t`).
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.set_back_mode`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_key_passthrough`

- **C signature:** `uint32_t (*set_key_passthrough)(uint32_t mask)`
- **Parameters:** Parameter names and C types: `mask` (`uint32_t`).
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `INPUT`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.set_key_passthrough`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `beep`

- **C signature:** `int32_t (*beep)(uint32_t type)`
- **Parameters:** Parameter names and C types: `type` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `No explicit capability-bit gate`. No explicit capability-bit gate in the wrapper (`beep` still requires an active MAIN link; `tx.abort`/`state`/`fault_reason` are safe to query even without TX capability).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.beep`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_time_api_t`

#### `pmccntr_read`

- **C signature:** `uint32_t (*pmccntr_read)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.pmccntr_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `uptime_ticks`

- **C signature:** `uint32_t (*uptime_ticks)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.uptime_ticks`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `delay_ticks`

- **C signature:** `void (*delay_ticks)(int32_t ticks)`
- **Parameters:** Parameter names and C types: `ticks` (`int32_t`).
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Explicit delay/yield; waits by ticks (1 tick = 10 ms).
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.delay_ticks`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rtc_bcd`

- **C signature:** `uint32_t (*rtc_bcd)(uint8_t out_bcd[7])`
- **Parameters:** Parameter names and C types: `out_bcd[7]` (`uint8_t`).
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.rtc_bcd`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `timezone_index`

- **C signature:** `uint32_t (*timezone_index)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.timezone_index`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_mem_api_t`

#### `regions`

- **C signature:** `uint32_t (*regions)(fsx_v3_mem_region_t *out, uint32_t max_regions)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_mem_region_t *`), `max_regions` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `MEM`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.regions`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `lease`

- **C signature:** `int32_t (*lease)(uint32_t region_index, uint32_t bytes, uint32_t alignment, fsx_v3_mem_lease_t *out)`
- **Parameters:** Parameter names and C types: `region_index` (`uint32_t`), `bytes` (`uint32_t`), `alignment` (`uint32_t`), `out` (`fsx_v3_mem_lease_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `MEM`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.lease`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `release`

- **C signature:** `int32_t (*release)(uint32_t token)`
- **Parameters:** Parameter names and C types: `token` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `MEM`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.release`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pool_alloc`

- **C signature:** `void * (*pool_alloc)(uint32_t bytes, uint32_t alignment)`
- **Parameters:** Parameter names and C types: `bytes` (`uint32_t`), `alignment` (`uint32_t`).
- **Return / errors:** Returns `void *`; interpret according to the function declaration.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `MEM`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.pool_alloc`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pool_avail`

- **C signature:** `uint32_t (*pool_avail)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `MEM`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.pool_avail`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_rtos_api_t`

Up to 4 background tasks may use caller-managed writable stacks that are at least 2,048 B and 8-byte aligned; B0 static stacks are supported and the platform does not require `mem.lease()`. The caller must keep each stack alive until its task exits. v3.0.1 adds 4-slot generational semaphores and event flags (`RTOS_SYNC`, gated by 8 verified NORTi ROM prologues). Exit teardown wakes blocked waiters before the task join barrier and releases all app sync objects. [Evidence: `apps/fsx_v3_api.h:fsx_v3_rtos_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `task_create`

- **C signature:** `int32_t (*task_create)(fsx_v3_task_fn entry, void *arg, void *stack, uint32_t stack_bytes, uint32_t priority, const char *name, fsx_v3_task_t *out_task)`
- **Parameters:** Parameter names and C types: `entry` (`fsx_v3_task_fn`), `arg` (`void *`), `stack` (`void *`), `stack_bytes` (`uint32_t`), `priority` (`uint32_t`), `name` (`const char *`), `out_task` (`fsx_v3_task_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_TASKS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_wait`

- **C signature:** `int32_t (*task_wait)(fsx_v3_task_t task, uint32_t timeout_ms)`
- **Parameters:** Parameter names and C types: `task` (`fsx_v3_task_t`), `timeout_ms` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** May block up to `timeout_ms`; `FSX_V3_WAIT_FOREVER` waits until signaled (exit teardown unblocks waiting threads before task join).
- **Required capability:** `RTOS_TASKS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_request_stop`

- **C signature:** `int32_t (*task_request_stop)(fsx_v3_task_t task)`
- **Parameters:** Parameter names and C types: `task` (`fsx_v3_task_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_TASKS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_request_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_should_stop`

- **C signature:** `uint32_t (*task_should_stop)(fsx_v3_task_t task)`
- **Parameters:** Parameter names and C types: `task` (`fsx_v3_task_t`).
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_TASKS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_should_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_create`

- **C signature:** `int32_t (*sem_create)(int32_t init_count, int32_t max_count, fsx_v3_sem_t *out_sem)`
- **Parameters:** Parameter names and C types: `init_count` (`int32_t`), `max_count` (`int32_t`), `out_sem` (`fsx_v3_sem_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_delete`

- **C signature:** `int32_t (*sem_delete)(fsx_v3_sem_t sem)`
- **Parameters:** Parameter names and C types: `sem` (`fsx_v3_sem_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_delete`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_wait`

- **C signature:** `int32_t (*sem_wait)(fsx_v3_sem_t sem, uint32_t timeout_ms)`
- **Parameters:** Parameter names and C types: `sem` (`fsx_v3_sem_t`), `timeout_ms` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** May block up to `timeout_ms`; `FSX_V3_WAIT_FOREVER` waits until signaled (exit teardown unblocks waiting threads before task join).
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_signal`

- **C signature:** `int32_t (*sem_signal)(fsx_v3_sem_t sem)`
- **Parameters:** Parameter names and C types: `sem` (`fsx_v3_sem_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_signal`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_create`

- **C signature:** `int32_t (*flg_create)(uint32_t init_ptn, fsx_v3_flg_t *out_flg)`
- **Parameters:** Parameter names and C types: `init_ptn` (`uint32_t`), `out_flg` (`fsx_v3_flg_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_delete`

- **C signature:** `int32_t (*flg_delete)(fsx_v3_flg_t flg)`
- **Parameters:** Parameter names and C types: `flg` (`fsx_v3_flg_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_delete`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_set`

- **C signature:** `int32_t (*flg_set)(fsx_v3_flg_t flg, uint32_t ptn)`
- **Parameters:** Parameter names and C types: `flg` (`fsx_v3_flg_t`), `ptn` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_set`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_clear`

- **C signature:** `int32_t (*flg_clear)(fsx_v3_flg_t flg, uint32_t mask)`
- **Parameters:** Parameter names and C types: `flg` (`fsx_v3_flg_t`), `mask` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_clear`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_wait`

- **C signature:** `int32_t (*flg_wait)(fsx_v3_flg_t flg, uint32_t waiptn, uint32_t wfmode, uint32_t *out_ptn, uint32_t timeout_ms)`
- **Parameters:** Parameter names and C types: `flg` (`fsx_v3_flg_t`), `waiptn` (`uint32_t`), `wfmode` (`uint32_t`), `out_ptn` (`uint32_t *`), `timeout_ms` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** May block up to `timeout_ms`; `FSX_V3_WAIT_FOREVER` waits until signaled (exit teardown unblocks waiting threads before task join).
- **Required capability:** `RTOS_SYNC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_audio_api_t`

`set_sample_rate`, `rx_ring_enable`, `rx_read`, and `stream_info` belong to the RX-ring group (`AUDIO_RING`); legacy `arm_rx`/`disarm_rx`/`rx_status` use `AUDIO`. [Evidence: `apps/fsx_v3_api.h:fsx_v3_audio_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `arm_rx`

- **C signature:** `uint32_t (*arm_rx)(int16_t *dst, uint32_t max_samples)`
- **Parameters:** Parameter names and C types: `dst` (`int16_t *`), `max_samples` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `AUDIO or AUDIO_RING (per method)`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.arm_rx`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `disarm_rx`

- **C signature:** `void (*disarm_rx)(void)`
- **Parameters:** None.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `AUDIO or AUDIO_RING (per method)`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.disarm_rx`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_status`

- **C signature:** `void (*rx_status)(uint32_t *samples, uint32_t *frames, uint32_t *overflows, uint32_t *armed, uint32_t *first_header, uint32_t *last_header)`
- **Parameters:** Parameter names and C types: `samples` (`uint32_t *`), `frames` (`uint32_t *`), `overflows` (`uint32_t *`), `armed` (`uint32_t *`), `first_header` (`uint32_t *`), `last_header` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `AUDIO or AUDIO_RING (per method)`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_status`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_sample_rate`

- **C signature:** `int32_t (*set_sample_rate)(uint32_t hz)`
- **Parameters:** Parameter names and C types: `hz` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `AUDIO_RING`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.set_sample_rate`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_ring_enable`

- **C signature:** `int32_t (*rx_ring_enable)(uint32_t enabled)`
- **Parameters:** Parameter names and C types: `enabled` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `AUDIO_RING`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_ring_enable`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_read`

- **C signature:** `uint32_t (*rx_read)(int16_t *pcm_out, uint32_t max_samples, uint32_t *out_first_sample, uint32_t *out_irq_us)`
- **Parameters:** Parameter names and C types: `pcm_out` (`int16_t *`), `max_samples` (`uint32_t`), `out_first_sample` (`uint32_t *`), `out_irq_us` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `AUDIO_RING`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stream_info`

- **C signature:** `void (*stream_info)(fsx_v3_audio_info_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_audio_info_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `AUDIO_RING`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.stream_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_radio_api_t`

`get_state_ex()` keeps unverified fields (`filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, `gps_*`, `my_grid`) at 0/empty; `get_live_state()` exposes `valid_mask` and `last_update_ms`. `cat_rpc()` forwards ASCII CAT commands to the MAIN C4 gateway (`0x0C`/`0x43`) without platform filtering (may alter settings/EEPROM; caller is responsible). [Evidence: `apps/fsx_v3_api.h:fsx_v3_radio_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `snapshot`

- **C signature:** `uint32_t (*snapshot)(fsx_v3_radio_state_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_radio_state_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_READ`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.snapshot`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_state_ex`

- **C signature:** `int32_t (*get_state_ex)(fsx_v3_radio_state_ex_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_radio_state_ex_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_READ`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.get_state_ex`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_freq_hz`

- **C signature:** `int32_t (*set_freq_hz)(uint8_t vfo, uint64_t hz)`
- **Parameters:** Parameter names and C types: `vfo` (`uint8_t`), `hz` (`uint64_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_CONTROL`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_freq_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_mode`

- **C signature:** `int32_t (*set_mode)(uint8_t vfo, uint8_t mode)`
- **Parameters:** Parameter names and C types: `vfo` (`uint8_t`), `mode` (`uint8_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_CONTROL`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_mode`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_filter_hz`

- **C signature:** `int32_t (*set_filter_hz)(uint16_t hz)`
- **Parameters:** Parameter names and C types: `hz` (`uint16_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_CONTROL`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_filter_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_tx_power_dw`

- **C signature:** `int32_t (*set_tx_power_dw)(uint16_t deciwatts)`
- **Parameters:** Parameter names and C types: `deciwatts` (`uint16_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_CONTROL`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_tx_power_dw`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_split_hz`

- **C signature:** `int32_t (*set_split_hz)(int32_t enabled, uint64_t tx_vfo_hz)`
- **Parameters:** Parameter names and C types: `enabled` (`int32_t`), `tx_vfo_hz` (`uint64_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_CONTROL`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_split_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cat_rpc`

- **C signature:** `int32_t (*cat_rpc)(const char *cmd, char *resp, uint32_t resp_cap, uint32_t timeout_ms)`
- **Parameters:** Parameter names and C types: `cmd` (`const char *`), `resp` (`char *`), `resp_cap` (`uint32_t`), `timeout_ms` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `CAT_RPC`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.cat_rpc`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_live_state`

- **C signature:** `int32_t (*get_live_state)(fsx_v31_radio_state_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v31_radio_state_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `RADIO_READ`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.get_live_state`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_sys_api_t`

#### `lang`

- **C signature:** `uint32_t (*lang)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.lang`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `platform_version`

- **C signature:** `uint32_t (*platform_version)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.platform_version`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `exit_requested`

- **C signature:** `uint32_t (*exit_requested)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.exit_requested`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `request_exit`

- **C signature:** `void (*request_exit)(void)`
- **Parameters:** None.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.request_exit`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `vfp_enabled`

- **C signature:** `uint32_t (*vfp_enabled)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.vfp_enabled`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `vfp_fpsid`

- **C signature:** `uint32_t (*vfp_fpsid)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.vfp_fpsid`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `main_msg_count`

- **C signature:** `uint32_t (*main_msg_count)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.main_msg_count`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `check_canary`

- **C signature:** `uint32_t (*check_canary)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.check_canary`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `exit_reboot`

- **C signature:** `void (*exit_reboot)(void)`
- **Parameters:** None.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.exit_reboot`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `memory_info`

- **C signature:** `uint32_t (*memory_info)(uint32_t *stack_base, uint32_t *stack_size, uint32_t *stack_hw, uint32_t *icon_count, uint32_t *pool_used, uint32_t *pool_total)`
- **Parameters:** Parameter names and C types: `stack_base` (`uint32_t *`), `stack_size` (`uint32_t *`), `stack_hw` (`uint32_t *`), `icon_count` (`uint32_t *`), `pool_used` (`uint32_t *`), `pool_total` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.memory_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fs_last_error`

- **C signature:** `int32_t (*fs_last_error)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.fs_last_error`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fs_error_string`

- **C signature:** `const char * (*fs_error_string)(int32_t err)`
- **Parameters:** Parameter names and C types: `err` (`int32_t`).
- **Return / errors:** Returns `const char *`; interpret according to the function declaration.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronous return; source gives no WCET/real-time latency bound.
- **Required capability:** `SYS`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.fs_error_string`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_tx_api_t`

Single TX lease `max_lease_ms` is clamped to 30,000 ms at both the API layer and `fsx_tx` (0 defaults to 30,000 ms). BACK stops controlled TX/CW/SWR without disabling the RX audio ring. [Evidence: `apps/fsx_v3_api.h:fsx_v3_tx_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `available`

- **C signature:** `int32_t (*available)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.available`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `start`

- **C signature:** `int32_t (*start)(const fsx_v3_tx_params_t *params, uint32_t *out_token)`
- **Parameters:** Parameter names and C types: `params` (`const fsx_v3_tx_params_t *`), `out_token` (`uint32_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.start`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `space`

- **C signature:** `uint32_t (*space)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.space`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `write`

- **C signature:** `uint32_t (*write)(const int16_t *pcm, uint32_t samples)`
- **Parameters:** Parameter names and C types: `pcm` (`const int16_t *`), `samples` (`uint32_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.write`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `end`

- **C signature:** `int32_t (*end)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.end`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `abort`

- **C signature:** `void (*abort)(void)`
- **Parameters:** None.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `No explicit capability-bit gate`. No explicit capability-bit gate in the wrapper (`beep` still requires an active MAIN link; `tx.abort`/`state`/`fault_reason` are safe to query even without TX capability).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.abort`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `state`

- **C signature:** `int32_t (*state)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `No explicit capability-bit gate`. No explicit capability-bit gate in the wrapper (`beep` still requires an active MAIN link; `tx.abort`/`state`/`fault_reason` are safe to query even without TX capability).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.state`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fault_reason`

- **C signature:** `int32_t (*fault_reason)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `No explicit capability-bit gate`. No explicit capability-bit gate in the wrapper (`beep` still requires an active MAIN link; `tx.abort`/`state`/`fault_reason` are safe to query even without TX capability).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.fault_reason`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_key`

- **C signature:** `int32_t (*cw_key)(int32_t down, uint8_t wpm)`
- **Parameters:** Parameter names and C types: `down` (`int32_t`), `wpm` (`uint8_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `CW`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_key`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_send_text`

- **C signature:** `int32_t (*cw_send_text)(const char *ascii, uint8_t wpm)`
- **Parameters:** Parameter names and C types: `ascii` (`const char *`), `wpm` (`uint8_t`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `CW`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_send_text`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_abort`

- **C signature:** `void (*cw_abort)(void)`
- **Parameters:** None.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `CW`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_abort`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_open`

- **C signature:** `int32_t (*swr_open)(uint8_t span_idx)`
- **Parameters:** Parameter names and C types: `span_idx` (`uint8_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SWR_SCAN`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_open`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_start`

- **C signature:** `int32_t (*swr_start)(uint8_t span_idx)`
- **Parameters:** Parameter names and C types: `span_idx` (`uint8_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SWR_SCAN`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_start`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_stop`

- **C signature:** `int32_t (*swr_stop)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SWR_SCAN`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_close`

- **C signature:** `int32_t (*swr_close)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SWR_SCAN`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_close`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_poll`

- **C signature:** `int32_t (*swr_poll)(fsx_v3_swr_status_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_swr_status_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SWR_SCAN`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_poll`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `clear_fault`

- **C signature:** `int32_t (*clear_fault)(void)`
- **Parameters:** None.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TX`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base group; ABI `0x0301` in-place layout (TX API v4).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.clear_fault`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_utc_api_t`

#### `now_ms`

- **C signature:** `uint32_t (*now_ms)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.now_ms`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `now_us`

- **C signature:** `uint32_t (*now_us)(void)`
- **Parameters:** None.
- **Return / errors:** Returns a count, state, time value, boolean, or handle as defined by the method. Zero is method-specific and not a universal error code.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.now_us`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_utc_sync`

- **C signature:** `int32_t (*get_utc_sync)(fsx_v3_time_sync_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_time_sync_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.get_utc_sync`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `adjust_utc_ms`

- **C signature:** `int32_t (*adjust_utc_ms)(int32_t delta_ms)`
- **Parameters:** Parameter names and C types: `delta_ms` (`int32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `TIME`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** v3.0 base interface (recompiled for ABI `0x0301`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.adjust_utc_ms`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_scope_api_t`

v3.0.1 adds a 4-slot 800-bin RSPI2 spectrum capture ring (`FSX_V3_CAP_SCOPE`) in the reserved AD arena; automatically disabled on app exit or emergency stop. [Evidence: `apps/fsx_v3_api.h:fsx_v3_scope_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `rx_enable`

- **C signature:** `int32_t (*rx_enable)(uint32_t enabled)`
- **Parameters:** Parameter names and C types: `enabled` (`uint32_t`).
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Synchronously submits a command or reads state; subsequent hardware/FSM behavior is asynchronous without a general real-time deadline.
- **Required capability:** `SCOPE`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.rx_enable`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_read`

- **C signature:** `int32_t (*rx_read)(fsx_v3_scope_frame_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_scope_frame_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** Returns `FSX_V3_OK` or a negative error code used by this method.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `SCOPE`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.rx_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stream_info`

- **C signature:** `void (*stream_info)(fsx_v3_scope_info_t *out)`
- **Parameters:** Parameter names and C types: `out` (`fsx_v3_scope_info_t *`). Caller-supplied pointers must be valid for the requested access and length.
- **Return / errors:** No return value; results are provided through output parameters or later status queries.
- **Caller context:** Call from `app_main()` or an app task created with `rtos.task_create()`. The platform does not promise every API is reentrant across tasks; synchronize shared app state yourself.
- **Blocking:** Polls/reads current cache or ring buffer; does not wait for a new event. No latency bound is specified.
- **Required capability:** `SCOPE`. Declare the capability in the FXV3 header and check runtime `ctx->capabilities` (TX-group bits and CAT_RPC are granted only when the MAIN E8/F8 link is active).
- **Version boundary:** Added in v3.0.1 (ABI `0x0301`, platform `0x00030001`).
- **Evidence:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.stream_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

## ABI notes

The header declares ABI `0x0301` and platform version `0x00030105` (v3.1.5, compatible with ABI `0x0301` packages whose `min_platform` is at most `0x00030105`), using in-place table slots with trailing `reserved[]` arrays (`offsetof(fsx_v3_ctx, sys) == 556`, `offsetof(fsx_v3_ctx, scope) == 784`). Legacy `0x0300` apps must be recompiled against the `0x0301` header. Check `abi_version`, `struct_size`, `platform_version`, and `capabilities` before calling.

**Evidence:** `apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_API_VERSION/FSX_V3_TX_API_VERSION/FSX_V3_PLATFORM_VERSION`, `fsx_v3_ctx`, static ABI assertions; [A].
