# FSX v3 插件开发手册 / FSX v3 Plugin Development Guide

本手册只描述 FXV3 应用格式和 v3 API。FSX v1 (`FXA1`) 与 FXP V2 (`FXP2`) 均已不再支持，旧应用会被桌面拒绝并提示升级到 v3。FXP V2 迁移方法见 [`docs/MIGRATE-FXP-V2-TO-V3.md`](../../docs/MIGRATE-FXP-V2-TO-V3.md)。

This guide covers only the FXV3 application format and v3 API. Both FSX v1 (`FXA1`) and FXP V2 (`FXP2`) are unsupported; the desktop rejects legacy packages and prompts users to upgrade to v3. See [`docs/MIGRATE-FXP-V2-TO-V3.md`](../../docs/MIGRATE-FXP-V2-TO-V3.md) for migrating from FXP V2.

## 生命周期 / Lifecycle

入口是 `int app_main(const fsx_v3_ctx *ctx)`。逐组检查 `struct_size`、`version` 和所需能力位；只使用 `ctx` 中提供的服务。应用返回前关闭文件、停止并 join 自建任务、释放租约并响应 BACK。平台 v3 runtime 会再次执行资源回收和退出屏障。

The entry point is `int app_main(const fsx_v3_ctx *ctx)`. Check each group's `struct_size`, `version`, and required capability bits. Use only services supplied by `ctx`. Close files, stop and join owned tasks, release leases, and honor BACK before returning. The v3 runtime enforces a second cleanup and exit barrier.

所有应用都必须提供中英文名称和界面文字。需要原生诊断访问的包必须由构建器标记为 `trusted_diagnostic`，并在 `sys.trusted_diagnostic()` 返回真时才启用相应代码。该标志是受信任软件标记，不是安全隔离或签名验证。

Provide Chinese and English names and UI text. Apps that need native diagnostic access must be marked `trusted_diagnostic` by the packer and must check `sys.trusted_diagnostic()` before enabling those paths. This flag identifies trusted software; it is not isolation or signature verification.

## 内存与显示 / Memory and display

帧缓冲区不可缓存，仅可作为 `blit_rect()` 目标（或静态界面直接绘制目标）。优先使用 `gfx.canvas_acquire()` 获取位于 `0x607ED340` 的缓存画布（要求代码+BSS ≤ `0x4800` B），此时 `gfx.present()` 会从 `0x607ED340` 拷贝到后台缓冲并翻页；若应用直接绘制到 `gfx.backbuffer()`（或从租借缓冲 blit 到 `backbuffer()`），请勿调用 `gfx.canvas_acquire()`，此时 `gfx.present()` 仅执行翻页且不会用画布覆盖。使用 `mem.regions()` 返回的范围和权限，不推算固定地址。代码、BSS、租约、画布和运行时模块不得重叠。

Framebuffers are uncached and should normally only be `blit_rect()` destinations (or direct targets for low-rate static screens). Prefer the cacheable canvas at `0x607ED340` from `gfx.canvas_acquire()` (available when code+BSS <= `0x4800` B); `gfx.present()` then copies from `0x607ED340` to the backbuffer and flips. If an app draws directly into `gfx.backbuffer()` (or blits a leased buffer into `backbuffer()`), do not call `gfx.canvas_acquire()`, and `gfx.present()` will flip without overwriting the backbuffer from B0. Use ranges and permissions returned by `mem.regions()`; do not derive fixed addresses. Code, BSS, leases, canvases, and the runtime module must not overlap.

每帧调用 `time.delay_ticks()`，长操作期间检查 `input.back_pending()`。无线电快照和接收音频采集是只读接口，不提供发射或播放控制。文件操作通过 `fs` 组的生成句柄；不能把原始平台句柄保存在应用间共享状态中。**注意：v3 应用同时只能打开 1 个文件**——原厂 FAT 同时最多只支持打开 2 个文件，而系统分页字库 `UI/FONT.FXF` 在 FSX 运行期间持续占用 1 个名额（`.ftx1app` 与不超过 12 KiB 的补充字形包在进入 `app_main` 前已完成装载并关闭），因此应用同一时刻只能持有 1 个打开的文件句柄，读完或写完应立即 `fs.close()` 再打开下一个文件；若同时打开超过 1 个，`fs.open()` 返回 `0`，可通过 `sys.fs_last_error()` / `sys.fs_error_string()` 查得 `FSX_V3_E_TOO_MANY_OPEN`（“同时打开的文件过多”）。

Call `time.delay_ticks()` each frame and check `input.back_pending()` during long operations. Radio snapshots and receive audio capture are read-only; no transmit or playback controls are exposed. Use generation-tagged handles from the `fs` group and do not share raw platform handles between apps. **Note: a v3 app can have at most 1 file open at a time** — stock MiSPO FAT allows at most 2 concurrent open files, and the paged system font `UI/FONT.FXF` stays open throughout FSX (`.ftx1app` and any `<= 12 KiB` supplement font are loaded into memory and closed before `app_main`). Always `fs.close()` one file before opening the next; exceeding the limit causes `fs.open()` to return `0` with `sys.fs_last_error() == FSX_V3_E_TOO_MANY_OPEN` (`"Too many open files"`).

## 构建与格式 / Build and format

SD 应用使用 `.ftx1app` 扩展名，容器 magic 为 `FXV3`。使用 `apps/fsx_v3_pack.py` 打包，并随包部署与固件 CRC 匹配的 `APP/UI/FSX.ftx1sys`。不要生成 `FXA1`、`.FXA` 或 `FXP2` 应用包。

SD applications use the `.ftx1app` extension and the `FXV3` container magic. Package with `apps/fsx_v3_pack.py` and deploy the `APP/UI/FSX.ftx1sys` runtime whose CRC matches the firmware. Do not create `FXA1`, `.FXA`, or `FXP2` application packages.

完整的容器字段、能力位、内存布局及任务退出约束见 [`docs/API-V3.md`](../../docs/API-V3.md)。

See [`docs/API-V3.md`](../../docs/API-V3.md) for container fields, capabilities, memory layout, and task exit requirements.
