# FSX v3.1.5 API 参考（由 `apps/fsx_v3_api.h` 生成）

本页逐项解析 `apps/fsx_v3_api.h`（ABI `0x0301`，当前平台 `0x00030105`，兼容 `min_platform >= 0x00030001`）中的函数指针。函数签名与参数来自头文件；返回语义、能力和实现提示依据 `impl/fsx_v3_module.c` 归纳。未由源码确定的线程安全或时间上限明确标为未保证/待实测。

## 全局错误码

全局格式错误码（具体函数返回其实现使用的子集）

证据：`impl/fsx_v3_format.h:enum fsx_v3_status`；[A]。

- `0 FSX_V3_OK` 成功。
- `-1 INVALID` 参数、空指针、路径格式或长度无效。
- `-2 UNSUPPORTED` 能力、版本、链路状态或底层服务不可用。
- `-3 FULL` 资源池/队列无空位。
- `-4 STALE` 过期或已释放句柄。
- `-5 RANGE` 范围/数量无效。
- `-6 TIMEOUT` 等待超时。
- `-7 IO` 文件或底层 I/O 错误。
- `-8 BUSY` 资源忙/冲突。
- `-9 TOO_MANY_OPEN` 并发打开文件句柄数达到上限（2 个）。

## 函数表

### `fsx_v3_gfx_api_t`

#### `canvas_acquire`

- **C 签名:** `void * (*canvas_acquire)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `void *`；按函数声明语义解释。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.canvas_acquire`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `present`

- **C 签名:** `int32_t (*present)(uint32_t y, uint32_t height)`
- **参数:** 参数名与 C 类型：`y` (`uint32_t`)、`height` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.present`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `backbuffer`

- **C 签名:** `uint32_t (*backbuffer)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.backbuffer`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_rect`

- **C 签名:** `void (*fill_rect)(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t color)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`uint32_t`)、`y` (`uint32_t`)、`w` (`uint32_t`)、`h` (`uint32_t`)、`color` (`uint16_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_rect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `blit_rect`

- **C 签名:** `void (*blit_rect)(uint32_t dst_fb, const uint16_t *src, uint32_t dst_x, uint32_t dst_y, uint32_t w, uint32_t h, uint32_t src_stride_px)`
- **参数:** 参数名与 C 类型：`dst_fb` (`uint32_t`)、`src` (`const uint16_t *`)、`dst_x` (`uint32_t`)、`dst_y` (`uint32_t`)、`w` (`uint32_t`)、`h` (`uint32_t`)、`src_stride_px` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.blit_rect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_grad_v`

- **C 签名:** `void (*fill_grad_v)(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t top, uint16_t bottom)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`uint32_t`)、`y` (`uint32_t`)、`w` (`uint32_t`)、`h` (`uint32_t`)、`top` (`uint16_t`)、`bottom` (`uint16_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_grad_v`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_rrect_aa`

- **C 签名:** `void (*fill_rrect_aa)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h, int32_t radius, uint16_t color, uint8_t alpha)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`int32_t`)、`y` (`int32_t`)、`w` (`int32_t`)、`h` (`int32_t`)、`radius` (`int32_t`)、`color` (`uint16_t`)、`alpha` (`uint8_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_rrect_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fill_circle_aa`

- **C 签名:** `void (*fill_circle_aa)(uint32_t fb, int32_t cx_q8, int32_t cy_q8, int32_t radius_q8, uint16_t color, uint8_t alpha)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`cx_q8` (`int32_t`)、`cy_q8` (`int32_t`)、`radius_q8` (`int32_t`)、`color` (`uint16_t`)、`alpha` (`uint8_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.fill_circle_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_utf8_scale`

- **C 签名:** `void (*draw_utf8_scale)(uint32_t fb, int32_t x, int32_t y, const char *text, uint16_t color, uint32_t scale)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`int32_t`)、`y` (`int32_t`)、`text` (`const char *`)、`color` (`uint16_t`)、`scale` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_utf8_scale`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `frosted_rrect`

- **C 签名:** `void (*frosted_rrect)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h, int32_t radius, uint16_t tint, uint8_t alpha)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`int32_t`)、`y` (`int32_t`)、`w` (`int32_t`)、`h` (`int32_t`)、`radius` (`int32_t`)、`tint` (`uint16_t`)、`alpha` (`uint8_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.frosted_rrect`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_utf8`

- **C 签名:** `void (*draw_utf8)(uint32_t fb, uint32_t x, uint32_t y, const char *text, uint16_t color)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`uint32_t`)、`y` (`uint32_t`)、`text` (`const char *`)、`color` (`uint16_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_utf8`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `draw_text_aa`

- **C 签名:** `void (*draw_text_aa)(uint32_t fb, int32_t x, int32_t y, const char *text, uint16_t color, uint32_t size_id)`
- **参数:** 参数名与 C 类型：`fb` (`uint32_t`)、`x` (`int32_t`)、`y` (`int32_t`)、`text` (`const char *`)、`color` (`uint16_t`)、`size_id` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.draw_text_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `measure_text_aa`

- **C 签名:** `uint32_t (*measure_text_aa)(const char *text, uint32_t size_id)`
- **参数:** 参数名与 C 类型：`text` (`const char *`)、`size_id` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `GFX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.measure_text_aa`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `screenshot_request`

- **C 签名:** `int32_t (*screenshot_request)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SCREENSHOT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_gfx_api_t.screenshot_request`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_fs_api_t`

应用最多同时打开 2 个文件；打开第 2 个时运行时自动让出 `UI/FONT.FXF` 句柄并保留 RAM 索引与字形缓存，应用退出时也会双重挂起并在回桌面时校验恢复。`stat()` 对打开中的文件直接读取原厂 `FILE* + 0x2C` 的 RAM 长度，对已关闭文件或目录经 `opendir`/`readdir` 读取且不消耗文件句柄；`rename()` 同目录调用 `FAT_RENAME`（单级文件名）、跨目录调用 `FAT_MOVE`（`0x60473914`）；`remove()` 拒绝删除打开中的文件并支持删除空目录（通过受 `fsx_allow_rmdir` 门控的 `0x6046BF0C` 钩子）；`mkdir()` 对已存在的目录直接返回 `FSX_V3_OK`。路径仅做 `I:\...` 归一和格式/长度检查，不做平台系统文件路径写保护。v3.1.6a 的可选 `FSX_V3_CAP_USB_TRANSPORT`（bit 20）扩展存于既有 `fs.reserved[0]`，通过 `fsx_v3_get_fs_ext()` 获取；`transport_claim/read/write/release` 在同一 ABI 下提供 App 自管传输。 [证据: `apps/fsx_v3_api.h:fsx_v3_fs_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `open`

- **C 签名:** `fsx_v3_file_t (*open)(const char *path, const char *mode)`
- **参数:** 参数名与 C 类型：`path` (`const char *`)、`mode` (`const char *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `fsx_v3_file_t`；按函数声明语义解释。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.open`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `read`

- **C 签名:** `int32_t (*read)(fsx_v3_file_t file, void *buffer, uint32_t bytes, uint32_t *read_bytes)`
- **参数:** 参数名与 C 类型：`file` (`fsx_v3_file_t`)、`buffer` (`void *`)、`bytes` (`uint32_t`)、`read_bytes` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `write`

- **C 签名:** `int32_t (*write)(fsx_v3_file_t file, const void *buffer, uint32_t bytes, uint32_t *written_bytes)`
- **参数:** 参数名与 C 类型：`file` (`fsx_v3_file_t`)、`buffer` (`const void *`)、`bytes` (`uint32_t`)、`written_bytes` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.write`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `seek`

- **C 签名:** `int32_t (*seek)(fsx_v3_file_t file, int32_t offset, int32_t origin)`
- **参数:** 参数名与 C 类型：`file` (`fsx_v3_file_t`)、`offset` (`int32_t`)、`origin` (`int32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.seek`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `close`

- **C 签名:** `int32_t (*close)(fsx_v3_file_t file)`
- **参数:** 参数名与 C 类型：`file` (`fsx_v3_file_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.close`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `mounted`

- **C 签名:** `uint32_t (*mounted)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.mounted`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `opendir`

- **C 签名:** `fsx_v3_dir_t (*opendir)(const char *path)`
- **参数:** 参数名与 C 类型：`path` (`const char *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `fsx_v3_dir_t`；按函数声明语义解释。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.opendir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `readdir`

- **C 签名:** `int32_t (*readdir)(fsx_v3_dir_t dir, char *out_name, uint32_t capacity, uint8_t *out_attr)`
- **参数:** 参数名与 C 类型：`dir` (`fsx_v3_dir_t`)、`out_name` (`char *`)、`capacity` (`uint32_t`)、`out_attr` (`uint8_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.readdir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `closedir`

- **C 签名:** `int32_t (*closedir)(fsx_v3_dir_t dir)`
- **参数:** 参数名与 C 类型：`dir` (`fsx_v3_dir_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.closedir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `mkdir`

- **C 签名:** `int32_t (*mkdir)(const char *path)`
- **参数:** 参数名与 C 类型：`path` (`const char *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.mkdir`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `remove`

- **C 签名:** `int32_t (*remove)(const char *path)`
- **参数:** 参数名与 C 类型：`path` (`const char *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.remove`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rename`

- **C 签名:** `int32_t (*rename)(const char *old_path, const char *new_path)`
- **参数:** 参数名与 C 类型：`old_path` (`const char *`)、`new_path` (`const char *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.rename`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stat`

- **C 签名:** `int32_t (*stat)(const char *path, fsx_v3_file_stat_t *out)`
- **参数:** 参数名与 C 类型：`path` (`const char *`)、`out` (`fsx_v3_file_stat_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.stat`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `tell`

- **C 签名:** `int32_t (*tell)(fsx_v3_file_t file)`
- **参数:** 参数名与 C 类型：`file` (`fsx_v3_file_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步文件/介质调用；会获取内部资源锁或等待底层存储，延迟上限未规定。
- **所需能力:** `FS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_fs_api_t.tell`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_input_api_t`

`set_back_mode()` 切换短按 BACK 行为（`0`=退出、`1`=送入按键环）；长按 BACK 和 `KEY_POWER` 始终由平台保留。`set_key_passthrough()` 在退出时自动清零。 [证据: `apps/fsx_v3_api.h:fsx_v3_input_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `poll_touch`

- **C 签名:** `uint32_t (*poll_touch)(int32_t *x, int32_t *y)`
- **参数:** 参数名与 C 类型：`x` (`int32_t *`)、`y` (`int32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_touch`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `poll_keys`

- **C 签名:** `uint32_t (*poll_keys)(uint16_t *last_key)`
- **参数:** 参数名与 C 类型：`last_key` (`uint16_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_keys`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pop_key_event`

- **C 签名:** `uint32_t (*pop_key_event)(uint16_t *code, uint8_t *subtype)`
- **参数:** 参数名与 C 类型：`code` (`uint16_t *`)、`subtype` (`uint8_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.pop_key_event`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `poll_encoder`

- **C 签名:** `int32_t (*poll_encoder)(uint32_t id)`
- **参数:** 参数名与 C 类型：`id` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.poll_encoder`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `encoder_claim`

- **C 签名:** `uint32_t (*encoder_claim)(uint32_t mask)`
- **参数:** 参数名与 C 类型：`mask` (`uint32_t`)。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `ENCODER_EXCLUSIVE`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.encoder_claim`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `back_pending`

- **C 签名:** `uint32_t (*back_pending)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.back_pending`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_touch_diag`

- **C 签名:** `uint32_t (*get_touch_diag)(int32_t *cal_x, int32_t *cal_y, int32_t *pre_x, int32_t *pre_y, uint32_t *raw_event)`
- **参数:** 参数名与 C 类型：`cal_x` (`int32_t *`)、`cal_y` (`int32_t *`)、`pre_x` (`int32_t *`)、`pre_y` (`int32_t *`)、`raw_event` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.get_touch_diag`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_back_mode`

- **C 签名:** `uint32_t (*set_back_mode)(uint32_t mode)`
- **参数:** 参数名与 C 类型：`mode` (`uint32_t`)。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.set_back_mode`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_key_passthrough`

- **C 签名:** `uint32_t (*set_key_passthrough)(uint32_t mask)`
- **参数:** 参数名与 C 类型：`mask` (`uint32_t`)。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `INPUT`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.set_key_passthrough`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `beep`

- **C 签名:** `int32_t (*beep)(uint32_t type)`
- **参数:** 参数名与 C 类型：`type` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `无显式能力位门控`. 当前 wrapper 未显式门控能力位（例如 `beep` 需 MAIN 链路就绪，`tx.abort`/`state`/`fault_reason` 可在无 TX 位时安全调用）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_input_api_t.beep`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_time_api_t`

#### `pmccntr_read`

- **C 签名:** `uint32_t (*pmccntr_read)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.pmccntr_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `uptime_ticks`

- **C 签名:** `uint32_t (*uptime_ticks)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.uptime_ticks`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `delay_ticks`

- **C 签名:** `void (*delay_ticks)(int32_t ticks)`
- **参数:** 参数名与 C 类型：`ticks` (`int32_t`)。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 主动延时/让出；按 ticks 等待，1 tick = 10 ms。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.delay_ticks`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rtc_bcd`

- **C 签名:** `uint32_t (*rtc_bcd)(uint8_t out_bcd[7])`
- **参数:** 参数名与 C 类型：`out_bcd[7]` (`uint8_t`)。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.rtc_bcd`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `timezone_index`

- **C 签名:** `uint32_t (*timezone_index)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_time_api_t.timezone_index`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_mem_api_t`

#### `regions`

- **C 签名:** `uint32_t (*regions)(fsx_v3_mem_region_t *out, uint32_t max_regions)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_mem_region_t *`)、`max_regions` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `MEM`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.regions`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `lease`

- **C 签名:** `int32_t (*lease)(uint32_t region_index, uint32_t bytes, uint32_t alignment, fsx_v3_mem_lease_t *out)`
- **参数:** 参数名与 C 类型：`region_index` (`uint32_t`)、`bytes` (`uint32_t`)、`alignment` (`uint32_t`)、`out` (`fsx_v3_mem_lease_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `MEM`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.lease`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `release`

- **C 签名:** `int32_t (*release)(uint32_t token)`
- **参数:** 参数名与 C 类型：`token` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `MEM`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.release`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pool_alloc`

- **C 签名:** `void * (*pool_alloc)(uint32_t bytes, uint32_t alignment)`
- **参数:** 参数名与 C 类型：`bytes` (`uint32_t`)、`alignment` (`uint32_t`)。
- **返回值 / 错误:** 返回 `void *`；按函数声明语义解释。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `MEM`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.pool_alloc`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `pool_avail`

- **C 签名:** `uint32_t (*pool_avail)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `MEM`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_mem_api_t.pool_avail`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_rtos_api_t`

最多 4 个后台任务，栈至少 2,048 B 且 8 字节对齐，可使用 B0 静态栈或应用管理的可写内存；平台不要求栈来自 `mem.lease()`，但调用方须保证其生命周期与任务一致。v3.0.1 提供 4 槽代数句柄信号量与事件标志（`RTOS_SYNC`，需校验 8 个 NORTi ROM 序言）；退出时先唤醒阻塞等待者，再 join 后台任务，最后释放同步对象。 [证据: `apps/fsx_v3_api.h:fsx_v3_rtos_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `task_create`

- **C 签名:** `int32_t (*task_create)(fsx_v3_task_fn entry, void *arg, void *stack, uint32_t stack_bytes, uint32_t priority, const char *name, fsx_v3_task_t *out_task)`
- **参数:** 参数名与 C 类型：`entry` (`fsx_v3_task_fn`)、`arg` (`void *`)、`stack` (`void *`)、`stack_bytes` (`uint32_t`)、`priority` (`uint32_t`)、`name` (`const char *`)、`out_task` (`fsx_v3_task_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_TASKS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_wait`

- **C 签名:** `int32_t (*task_wait)(fsx_v3_task_t task, uint32_t timeout_ms)`
- **参数:** 参数名与 C 类型：`task` (`fsx_v3_task_t`)、`timeout_ms` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 可能阻塞，最长等待由 `timeout_ms` 参数决定；`FSX_V3_WAIT_FOREVER` 表示无限期等待（退出清理时会主动唤醒阻塞任务）。
- **所需能力:** `RTOS_TASKS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_request_stop`

- **C 签名:** `int32_t (*task_request_stop)(fsx_v3_task_t task)`
- **参数:** 参数名与 C 类型：`task` (`fsx_v3_task_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_TASKS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_request_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `task_should_stop`

- **C 签名:** `uint32_t (*task_should_stop)(fsx_v3_task_t task)`
- **参数:** 参数名与 C 类型：`task` (`fsx_v3_task_t`)。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_TASKS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.task_should_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_create`

- **C 签名:** `int32_t (*sem_create)(int32_t init_count, int32_t max_count, fsx_v3_sem_t *out_sem)`
- **参数:** 参数名与 C 类型：`init_count` (`int32_t`)、`max_count` (`int32_t`)、`out_sem` (`fsx_v3_sem_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_delete`

- **C 签名:** `int32_t (*sem_delete)(fsx_v3_sem_t sem)`
- **参数:** 参数名与 C 类型：`sem` (`fsx_v3_sem_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_delete`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_wait`

- **C 签名:** `int32_t (*sem_wait)(fsx_v3_sem_t sem, uint32_t timeout_ms)`
- **参数:** 参数名与 C 类型：`sem` (`fsx_v3_sem_t`)、`timeout_ms` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 可能阻塞，最长等待由 `timeout_ms` 参数决定；`FSX_V3_WAIT_FOREVER` 表示无限期等待（退出清理时会主动唤醒阻塞任务）。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `sem_signal`

- **C 签名:** `int32_t (*sem_signal)(fsx_v3_sem_t sem)`
- **参数:** 参数名与 C 类型：`sem` (`fsx_v3_sem_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.sem_signal`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_create`

- **C 签名:** `int32_t (*flg_create)(uint32_t init_ptn, fsx_v3_flg_t *out_flg)`
- **参数:** 参数名与 C 类型：`init_ptn` (`uint32_t`)、`out_flg` (`fsx_v3_flg_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_create`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_delete`

- **C 签名:** `int32_t (*flg_delete)(fsx_v3_flg_t flg)`
- **参数:** 参数名与 C 类型：`flg` (`fsx_v3_flg_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_delete`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_set`

- **C 签名:** `int32_t (*flg_set)(fsx_v3_flg_t flg, uint32_t ptn)`
- **参数:** 参数名与 C 类型：`flg` (`fsx_v3_flg_t`)、`ptn` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_set`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_clear`

- **C 签名:** `int32_t (*flg_clear)(fsx_v3_flg_t flg, uint32_t mask)`
- **参数:** 参数名与 C 类型：`flg` (`fsx_v3_flg_t`)、`mask` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_clear`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `flg_wait`

- **C 签名:** `int32_t (*flg_wait)(fsx_v3_flg_t flg, uint32_t waiptn, uint32_t wfmode, uint32_t *out_ptn, uint32_t timeout_ms)`
- **参数:** 参数名与 C 类型：`flg` (`fsx_v3_flg_t`)、`waiptn` (`uint32_t`)、`wfmode` (`uint32_t`)、`out_ptn` (`uint32_t *`)、`timeout_ms` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 可能阻塞，最长等待由 `timeout_ms` 参数决定；`FSX_V3_WAIT_FOREVER` 表示无限期等待（退出清理时会主动唤醒阻塞任务）。
- **所需能力:** `RTOS_SYNC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_rtos_api_t.flg_wait`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_audio_api_t`

`set_sample_rate`、`rx_ring_enable`、`rx_read` 与 `stream_info` 属 RX ring 组（`AUDIO_RING`）；legacy `arm_rx`/`disarm_rx`/`rx_status` 属 `AUDIO`。 [证据: `apps/fsx_v3_api.h:fsx_v3_audio_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `arm_rx`

- **C 签名:** `uint32_t (*arm_rx)(int16_t *dst, uint32_t max_samples)`
- **参数:** 参数名与 C 类型：`dst` (`int16_t *`)、`max_samples` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `AUDIO or AUDIO_RING (per method)`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.arm_rx`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `disarm_rx`

- **C 签名:** `void (*disarm_rx)(void)`
- **参数:** 无。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `AUDIO or AUDIO_RING (per method)`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.disarm_rx`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_status`

- **C 签名:** `void (*rx_status)(uint32_t *samples, uint32_t *frames, uint32_t *overflows, uint32_t *armed, uint32_t *first_header, uint32_t *last_header)`
- **参数:** 参数名与 C 类型：`samples` (`uint32_t *`)、`frames` (`uint32_t *`)、`overflows` (`uint32_t *`)、`armed` (`uint32_t *`)、`first_header` (`uint32_t *`)、`last_header` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `AUDIO or AUDIO_RING (per method)`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_status`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_sample_rate`

- **C 签名:** `int32_t (*set_sample_rate)(uint32_t hz)`
- **参数:** 参数名与 C 类型：`hz` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `AUDIO_RING`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.set_sample_rate`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_ring_enable`

- **C 签名:** `int32_t (*rx_ring_enable)(uint32_t enabled)`
- **参数:** 参数名与 C 类型：`enabled` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `AUDIO_RING`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_ring_enable`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_read`

- **C 签名:** `uint32_t (*rx_read)(int16_t *pcm_out, uint32_t max_samples, uint32_t *out_first_sample, uint32_t *out_irq_us)`
- **参数:** 参数名与 C 类型：`pcm_out` (`int16_t *`)、`max_samples` (`uint32_t`)、`out_first_sample` (`uint32_t *`)、`out_irq_us` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `AUDIO_RING`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.rx_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stream_info`

- **C 签名:** `void (*stream_info)(fsx_v3_audio_info_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_audio_info_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `AUDIO_RING`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_audio_api_t.stream_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_radio_api_t`

`get_state_ex()` 对无可靠实读来源的字段（`filter_hz`、`cw_pitch_hz`、`af_vol`、`sql_level`、`gps_*`、`my_grid`）保持 0/空串，`get_live_state()` 返回带 `valid_mask` 的实时真值结构。`cat_rpc()` 将 ASCII CAT 命令直接转发至 MAIN C4 网关（无平台级指令拦截，可能修改电台设置与 EEPROM，后果由应用自负）。 [证据: `apps/fsx_v3_api.h:fsx_v3_radio_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `snapshot`

- **C 签名:** `uint32_t (*snapshot)(fsx_v3_radio_state_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_radio_state_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_READ`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.snapshot`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_state_ex`

- **C 签名:** `int32_t (*get_state_ex)(fsx_v3_radio_state_ex_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_radio_state_ex_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_READ`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.get_state_ex`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_freq_hz`

- **C 签名:** `int32_t (*set_freq_hz)(uint8_t vfo, uint64_t hz)`
- **参数:** 参数名与 C 类型：`vfo` (`uint8_t`)、`hz` (`uint64_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_CONTROL`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_freq_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_mode`

- **C 签名:** `int32_t (*set_mode)(uint8_t vfo, uint8_t mode)`
- **参数:** 参数名与 C 类型：`vfo` (`uint8_t`)、`mode` (`uint8_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_CONTROL`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_mode`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_filter_hz`

- **C 签名:** `int32_t (*set_filter_hz)(uint16_t hz)`
- **参数:** 参数名与 C 类型：`hz` (`uint16_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_CONTROL`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_filter_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_tx_power_dw`

- **C 签名:** `int32_t (*set_tx_power_dw)(uint16_t deciwatts)`
- **参数:** 参数名与 C 类型：`deciwatts` (`uint16_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_CONTROL`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_tx_power_dw`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `set_split_hz`

- **C 签名:** `int32_t (*set_split_hz)(int32_t enabled, uint64_t tx_vfo_hz)`
- **参数:** 参数名与 C 类型：`enabled` (`int32_t`)、`tx_vfo_hz` (`uint64_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_CONTROL`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.set_split_hz`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cat_rpc`

- **C 签名:** `int32_t (*cat_rpc)(const char *cmd, char *resp, uint32_t resp_cap, uint32_t timeout_ms)`
- **参数:** 参数名与 C 类型：`cmd` (`const char *`)、`resp` (`char *`)、`resp_cap` (`uint32_t`)、`timeout_ms` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `CAT_RPC`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.cat_rpc`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_live_state`

- **C 签名:** `int32_t (*get_live_state)(fsx_v31_radio_state_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v31_radio_state_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `RADIO_READ`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_radio_api_t.get_live_state`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_sys_api_t`

#### `lang`

- **C 签名:** `uint32_t (*lang)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.lang`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `platform_version`

- **C 签名:** `uint32_t (*platform_version)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.platform_version`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `exit_requested`

- **C 签名:** `uint32_t (*exit_requested)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.exit_requested`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `request_exit`

- **C 签名:** `void (*request_exit)(void)`
- **参数:** 无。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.request_exit`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `vfp_enabled`

- **C 签名:** `uint32_t (*vfp_enabled)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.vfp_enabled`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `vfp_fpsid`

- **C 签名:** `uint32_t (*vfp_fpsid)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.vfp_fpsid`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `main_msg_count`

- **C 签名:** `uint32_t (*main_msg_count)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.main_msg_count`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `check_canary`

- **C 签名:** `uint32_t (*check_canary)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.check_canary`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `exit_reboot`

- **C 签名:** `void (*exit_reboot)(void)`
- **参数:** 无。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.exit_reboot`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `memory_info`

- **C 签名:** `uint32_t (*memory_info)(uint32_t *stack_base, uint32_t *stack_size, uint32_t *stack_hw, uint32_t *icon_count, uint32_t *pool_used, uint32_t *pool_total)`
- **参数:** 参数名与 C 类型：`stack_base` (`uint32_t *`)、`stack_size` (`uint32_t *`)、`stack_hw` (`uint32_t *`)、`icon_count` (`uint32_t *`)、`pool_used` (`uint32_t *`)、`pool_total` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.memory_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fs_last_error`

- **C 签名:** `int32_t (*fs_last_error)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.fs_last_error`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fs_error_string`

- **C 签名:** `const char * (*fs_error_string)(int32_t err)`
- **参数:** 参数名与 C 类型：`err` (`int32_t`)。
- **返回值 / 错误:** 返回 `const char *`；按函数声明语义解释。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步返回；源码未规定 WCET/实时延迟上限。
- **所需能力:** `SYS`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_sys_api_t.fs_error_string`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_tx_api_t`

单次 TX 租约 `max_lease_ms` 在 API 层与 `fsx_tx` 底层均强制钳位至 30,000 ms（传 0 默认 30,000 ms）。BACK 键只停止受控发射/CW/SWR，不关闭 RX 音频环。 [证据: `apps/fsx_v3_api.h:fsx_v3_tx_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `available`

- **C 签名:** `int32_t (*available)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.available`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `start`

- **C 签名:** `int32_t (*start)(const fsx_v3_tx_params_t *params, uint32_t *out_token)`
- **参数:** 参数名与 C 类型：`params` (`const fsx_v3_tx_params_t *`)、`out_token` (`uint32_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.start`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `space`

- **C 签名:** `uint32_t (*space)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.space`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `write`

- **C 签名:** `uint32_t (*write)(const int16_t *pcm, uint32_t samples)`
- **参数:** 参数名与 C 类型：`pcm` (`const int16_t *`)、`samples` (`uint32_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.write`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `end`

- **C 签名:** `int32_t (*end)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.end`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `abort`

- **C 签名:** `void (*abort)(void)`
- **参数:** 无。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `无显式能力位门控`. 当前 wrapper 未显式门控能力位（例如 `beep` 需 MAIN 链路就绪，`tx.abort`/`state`/`fault_reason` 可在无 TX 位时安全调用）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.abort`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `state`

- **C 签名:** `int32_t (*state)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `无显式能力位门控`. 当前 wrapper 未显式门控能力位（例如 `beep` 需 MAIN 链路就绪，`tx.abort`/`state`/`fault_reason` 可在无 TX 位时安全调用）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.state`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `fault_reason`

- **C 签名:** `int32_t (*fault_reason)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `无显式能力位门控`. 当前 wrapper 未显式门控能力位（例如 `beep` 需 MAIN 链路就绪，`tx.abort`/`state`/`fault_reason` 可在无 TX 位时安全调用）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.fault_reason`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_key`

- **C 签名:** `int32_t (*cw_key)(int32_t down, uint8_t wpm)`
- **参数:** 参数名与 C 类型：`down` (`int32_t`)、`wpm` (`uint8_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `CW`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_key`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_send_text`

- **C 签名:** `int32_t (*cw_send_text)(const char *ascii, uint8_t wpm)`
- **参数:** 参数名与 C 类型：`ascii` (`const char *`)、`wpm` (`uint8_t`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `CW`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_send_text`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `cw_abort`

- **C 签名:** `void (*cw_abort)(void)`
- **参数:** 无。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `CW`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.cw_abort`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_open`

- **C 签名:** `int32_t (*swr_open)(uint8_t span_idx)`
- **参数:** 参数名与 C 类型：`span_idx` (`uint8_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SWR_SCAN`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_open`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_start`

- **C 签名:** `int32_t (*swr_start)(uint8_t span_idx)`
- **参数:** 参数名与 C 类型：`span_idx` (`uint8_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SWR_SCAN`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_start`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_stop`

- **C 签名:** `int32_t (*swr_stop)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SWR_SCAN`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_stop`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_close`

- **C 签名:** `int32_t (*swr_close)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SWR_SCAN`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_close`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `swr_poll`

- **C 签名:** `int32_t (*swr_poll)(fsx_v3_swr_status_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_swr_status_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SWR_SCAN`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.swr_poll`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `clear_fault`

- **C 签名:** `int32_t (*clear_fault)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TX`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线组；ABI `0x0301` 就地修订（TX 表版本 4）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_tx_api_t.clear_fault`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_utc_api_t`

#### `now_ms`

- **C 签名:** `uint32_t (*now_ms)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.now_ms`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `now_us`

- **C 签名:** `uint32_t (*now_us)(void)`
- **参数:** 无。
- **返回值 / 错误:** 返回计数、状态、时间值、布尔值或句柄，语义由函数名与输出参数限定；0 的含义因函数而异，不作通用错误码。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.now_us`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `get_utc_sync`

- **C 签名:** `int32_t (*get_utc_sync)(fsx_v3_time_sync_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_time_sync_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.get_utc_sync`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `adjust_utc_ms`

- **C 签名:** `int32_t (*adjust_utc_ms)(int32_t delta_ms)`
- **参数:** 参数名与 C 类型：`delta_ms` (`int32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `TIME`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0 基线接口（ABI `0x0301` 重编译兼容）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_utc_api_t.adjust_utc_ms`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

### `fsx_v3_scope_api_t`

v3.0.1 新增 RSPI2 800-bin 频谱采集环（4 槽，位于 AD 保留区），应用退出或急停时自动关闭。 [证据: `apps/fsx_v3_api.h:fsx_v3_scope_api_t`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]

#### `rx_enable`

- **C 签名:** `int32_t (*rx_enable)(uint32_t enabled)`
- **参数:** 参数名与 C 类型：`enabled` (`uint32_t`)。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 同步提交命令或读取状态；外设/状态机后续行为异步，不提供一般实时期限。
- **所需能力:** `SCOPE`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.rx_enable`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `rx_read`

- **C 签名:** `int32_t (*rx_read)(fsx_v3_scope_frame_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_scope_frame_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 返回 `FSX_V3_OK` 或本函数使用的负错误码；错误表列出格式级定义，具体子集由实现决定。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `SCOPE`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.rx_read`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

#### `stream_info`

- **C 签名:** `void (*stream_info)(fsx_v3_scope_info_t *out)`
- **参数:** 参数名与 C 类型：`out` (`fsx_v3_scope_info_t *`)。指针指向的内存由调用方提供，须保证访问方向与长度有效。
- **返回值 / 错误:** 无返回值；结果通过输出参数或后续状态查询取得。
- **调用上下文:** 由 `app_main()` 或应用通过 `rtos.task_create()` 创建的任务调用。平台未为所有 API 承诺跨任务可重入；应用共享状态应自行同步。
- **阻塞性:** 轮询/读取当前缓存或环形缓冲；不等待新事件，延迟上限未规定。
- **所需能力:** `SCOPE`. 能力须在 FXV3 包头声明，并在入口检查 `ctx->capabilities` 实际授权位（TX 组和 CAT_RPC 仅在 MAIN E8/F8 链路就绪时置位）。
- **版本边界:** v3.0.1 新增（ABI `0x0301`，平台 `0x00030001`）.
- **证据:** `apps/fsx_v3_api.h:fsx_v3_scope_api_t.stream_info`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; `impl/fsx_v3_format.h:enum fsx_v3_capability`; [A]

## ABI 说明

头文件声明 ABI `0x0301`、平台版本 `0x00030105`（v3.1.5，兼容 `min_platform` 不高于 `0x00030105` 且 ABI 为 `0x0301` 的包），采用原地修订的子表布局并全部末尾保留 `reserved[]` 槽位（`offsetof(fsx_v3_ctx, sys) == 556`、`offsetof(fsx_v3_ctx, scope) == 784`）。旧 `0x0300` 应用须使用 `0x0301` 头文件重新编译。应用入口应核验 `abi_version`、`struct_size`、`platform_version` 与所需能力后再调用。

**Evidence:** `apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_API_VERSION/FSX_V3_TX_API_VERSION/FSX_V3_PLATFORM_VERSION`, `fsx_v3_ctx`, static ABI assertions; [A].
