# FSX v3 平台契约（CONTRACT-V3）

- **平台版本**：`FSX_V3_PLATFORM_VERSION = 0x00030106`（FSX v3.1.6l，ABI `0x0301`；patch 字母不编码在 u32 字段中）。
- **适用基线**：FSX v3.1.6l 发布源码（平台源码、应用 SDK 头文件及已登记的测试）。
- **证据等级**：`[A]` 为源码、头文件、静态断言或构建清单直接证实；`[B]` 为源码与平台仿真测试互证；`[I]` 为代码边界或未完成实机确认的判断。
- **状态含义**：**已实现**表示文档保证在当前基线中有实现；**部分实现**表示存在本文指出的边界或执行缺口；**未实现**表示接口或功能当前不可用。平台测试在仿真中通过不等于实机验证。
- **应用通则**：应用必须按 `abi_version`、`platform_version`、能力位和各接口表的 `struct_size` / `version` 检查兼容性；不得依赖标为“实现细节”的内存布局，不得向平台接口传入无效指针。
- **验证名称**：下文测试名均来自 `impl/TEST_TIERS.md` 和 `impl/run_tests.py`；契约检查脚本按仓库相对路径标出。

---

## FSU1｜网页文件通道契约（v3.1.6l）

- 网页侧直接执行写入、安装和删除，不再需要电台屏幕确认（2026-12-24 用户决定）。`HELLO` payload 偏移 10 的确认要求字段为 `0`；FSU1 帧结构、ABI `0x0301` 和 `CAPS` 固件写入标志不变，不新增能力位。平台版本字段保持 `0x00030106`，补丁字母 `l` 仅由 About 和构建 variant 标识。
- 可写、可删路径仅为 `FTX-1/APP/*.ftx1app` 和 `FTX-1/APP/DATA/**`。`APP/UI/` 及其 `FSX.ftx1sys`、`FONT.FXF` 等平台文件，以及 `SWAP.BIN`、`FSX.LOG`、`BUILD.ID`、OTA 中间文件、`.PART` 和 `.TMP` 均禁止覆盖或删除。App 同名上传返回 `FSU_BUSY(4)`，不覆盖。App 运行期间安装和删除返回 `FSU_BUSY(4)`。
- 删除 App 包成功后会请求桌面重扫登记和图标缓存。活动 FSU 会话空闲 60 秒后失效，旧会话请求返回 `FSU_BAD_SESSION(3)`；客户端重新执行 `HELLO` + `OPEN`。会话中有效请求刷新空闲时间。
- **状态：已实现。** FSU 服务路径和包校验由 `impl/fsu_service_core.c` 执行；文件系统回调与桌面重扫由 `impl/fsu_host.c` 和 `impl/fsx_shell.c` 执行。离线 FSU/Unicorn 回归通过不替代实机验证。

## M｜内存契约

### M1：应用装载区

- 平台将 v3 应用固定装载至 B0 `0x607E8B40`；代码与 BSS 合计最多 `786,432 B`（768 KiB）。入口必须落在代码范围内。平台校验包头、代码 CRC、边界，清零 BSS 并执行指令/数据缓存同步；应用退出后由 SWAP 恢复原有区域。[A]
- 应用必须固定链接到该地址、置 `FSX_V3_APP_FLAG_FIXED_LOAD`，不得使用重定位；不得超过上限或将入口放到代码范围之外。
- **状态：已实现。** 依据：`impl/fsx_v3_format.h` 的 `FSX_V3_APP_LOAD_ADDR` / `FSX_V3_APP_MAX_BYTES`，`impl/fsx_shell.c` 的 `launch_v3_plugin_with_anim()`，`impl/fsx_v3_module.c` 的 `v3_app_header_valid()`。
- **验证方式**：`test_v3.V3FormatTests.test_bss_may_fill_b0_exactly_but_may_not_overflow`；`test_fsx_r9.FSXR9FullTests.test_17_v3_demo_launch_present_and_return`。[B]

### M2：B0 离屏画布

- 当应用代码与 BSS 合计不超过 `18,432 B` 时，`gfx.canvas_acquire()` 可返回 800×480 RGB565 离屏画布；更大的应用获得 `NULL`。成功获取画布后，`gfx.present(y, height)` 将指定行复制到显示后缓冲并提交。[A]
- 应用不得在 `canvas_acquire()` 返回 `NULL` 时读写画布地址；应改用 `gfx.backbuffer()` 及受支持的绘制接口。
- **实现缺口**：`impl/fsx.c` 的 `api_mem_regions()` 在较大应用占用下可能没有列出 B0 中画布以外的剩余区。因此，`mem.regions()` 的 B0 结果不能作为该剩余区可用的保证。[A]
- **状态：部分实现。** 依据：`impl/fsx_api.h` 的 `FXA_OFFSCREEN_B0_ADDR` / `FXA_OFFSCREEN_B0_MAX`，`impl/fsx_v3_module.c` 的 `api_gfx_canvas()`，`impl/fsx.c` 的 `api_mem_regions()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_62_mem_regions_excludes_active_b0_offscreen_canvas`；`test_fsx_r9.FSXR9FullTests.test_70_large_plugin_power_notice_never_writes_b0_canvas`。[B]

### M3：显示缓冲与应用可租区域

- 显示以 800×480 RGB565 双缓冲工作。当前前缓冲不通过应用内存接口暴露；后缓冲由 `gfx.backbuffer()` 提供。处于可用状态时，非活动的 FB1、FB4 和 FB2 安全池可经 `mem.regions()` 查询，并按接口标志租用。[A]
- 应用必须以 `gfx.backbuffer()`、`mem.regions()` 和成功的 `mem.lease()` 返回值确定内存地址，不得硬编码帧缓冲地址。
- **状态：已实现。** 依据：`impl/fsx.c` 的 `api_get_back_fb()`、`api_mem_regions()`；`impl/fsx_v3_module.c` 的 `api_mem_lease()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2`；`test_fsx_r9.FSXR9FullTests.test_62_mem_regions_excludes_active_b0_offscreen_canvas`。[B]

### M4：内存池、运行时模块槽与容量

- 应用可查询的 5 段池由 B1 暂存区、A 尾段、FB1、FB4 和 FB2 安全池组成。当前未分配且相应区域启用时，段容量分别为 **73,716 B、82,368 B、768,000 B、768,000 B、626,560 B**，总量 **2,318,644 B**；其中缓存区为 156,084 B，帧缓冲池为 2,162,560 B。运行期可用性受 SWAP、动画和显示状态影响，应用必须以 `mem.regions()` / `mem.pool_avail()` 的返回值为准。[A]
- B1 内运行时模块槽为 **96 KiB**，从 `0x60904780` 开始，止于 FSX 主栈底部；B1 暂存区只到该模块槽起点。应用不得依赖固定的池容量或地址。
- `mem.pool_alloc()` 是单调分配，`mem.lease()` 有独立的租约表。当前 `pool_alloc()` 不检查活跃租约，因此同一池段混用两种分配方式可能重叠。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_format.h` 的 `FSX_V3_MODULE_SLOT_BYTES`，`impl/fsx_shell_abi.h` 的 B1 布局常量，`impl/fsx.c` 的 `pool_reset()` / `api_pool_alloc()`，`impl/fsx_v3_module.c` 的 `api_mem_lease()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_68_v3_module_reservation_is_excluded_from_b1_pool_and_mem_regions`；`test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token`；`test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit`。[B]

### M5：FB2 保留区

- FB2 池只覆盖 `0x6017E080` 至 `0x60217000`，共 **626,560 B**。前部 `28,800 B` 留给截图提示恢复；末尾 `112,640 B` 保留给音频 DMA 区及安全余量，不得由 `mem.regions()`、`mem.lease()` 或 `mem.pool_alloc()` 返回。[A]
- 应用不得读写两个保留区。音频 DMA 实际结构大小受 `fsx_tx.h` 的编译期大小断言约束；保留给该结构的区域边界以 FB2 尾部保留区为准。
- **状态：已实现。** 依据：`impl/fsx.c` 的 `FB2_POOL_ADDR` / `FB2_POOL_BYTES`，`impl/fsx_tx.h` 的 `FSX_AD_BASE` / `FSX_AD_END` 及大小断言。
- **验证方式**：`test_batch1_regressions.Batch1RegressionTests.test_contract_M5_fb2_excludes_audio_dma_region`；`impl/contract_checks/verify_02_fb2_bounds.py`。[B]

### M6：系统内存与指针边界

- 系统代码、内核状态、模块槽、字体工作区、FSX 栈、金丝雀和音频 DMA 等平台区域不属于应用分配池；`mem.regions()` 对模块槽等明确切分排除。[A]
- 插件侧 `v3_ptr_valid()` 只拒绝空指针或零长度，不验证地址范围、可写权限、内存映射或保留区；字符串参数仍检查非空、非空串及终止符上限。它不是应用内存白名单。应用与系统仍共用地址空间，平台没有为应用启用 MMU 隔离；未经审核的原生代码仍可能直接访问系统地址。[A]
- **应用义务**：只读写应用自身代码/BSS、成功租用的内存、合法绘图目标和本任务栈；不得直接访问系统区、MMIO 或未分配地址。
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `v3_ptr_valid()` / `list_regions_unlocked()`；插件 API 不提供地址白名单或 MMU 隔离。[A]
- **验证方式**：`test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback` 验证 B0 静态栈可建任务；空指针及音频长度溢出由 `verify_v31.py` 和 `verify_a8_audio_arm_null_overflow.py` 覆盖。[B]

### M7：栈与池金丝雀

- 平台维护 FSX 主栈底部和 A 尾内存池末端金丝雀，并提供 `sys.check_canary()`。检测到已覆盖金丝雀损坏时返回失败，并在桌面状态显示栈/池异常提示。[A]
- 当前没有为所有内存边界提供金丝雀：模块槽、B1 暂存区、字体工作区、每个 v3 子任务栈及 SWAP 头影子 CRC 等仍未全覆盖；金丝雀损坏也不保证自动写日志或自动恢复应用。[A]
- **状态：部分实现。** 依据：`impl/fsx.c` 的 `check_stack_canary()` / `check_pool_canary()` / `api_check_canary()`。
- **验证方式**：`test_batch1_regressions.Batch1RegressionTests.test_contract_M7_restore_stack_guard_zone`；`test_fsx_r9.FSXR9FullTests.test_04_r4_stack_canary_and_high_water`。[B]

### M8：应用上限与桌面图标缓存

- 桌面最多登记 **40** 个应用，按文件名排序；超出部分忽略并记录 `E_APP_LIMIT`。每个应用表项为 128 B。扫描时读取包头元数据，不在扫描阶段解码图标。[A]
- B1 常驻主图标缓存保持 **10 格**，每格 12 KiB；另外的桌面二级缓存仅在桌面可见、没有应用运行时借用 FB1，最多容纳 **40 × 12 KiB = 491,520 B**。应用启动前二级缓存有效位清零，FB1 按原内存池规则交给应用；应用运行期间二级缓存不得被当作有效图标数据。回到桌面后可在后台按块预读图标。[A]
- **状态：已实现。** 依据：`impl/fsx_shell_abi.h` 的 `MAX_PLUGINS` / `ICON_CACHE_SLOTS`，`impl/fsx_shell.c` 的 `plugin_entry_t`、`icon_secondary_invalidate()`、`launch_v3_plugin_with_anim()`、`icon_prefetch_step()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads`；`test_fsx_r9.FSXR9FullTests.test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips`；`test_fsx_r9.FSXR9FullTests.test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary`；`test_fsx_r9.FSXR9FullTests.test_78_t6_real_launch_clears_secondary_cache_and_restores_page_images`。[B]

---

## R｜资源契约

### R1：文件与目录句柄

- 应用可同时打开 **2 个文件**和最多 **4 个目录**。文件/目录句柄带代数，旧句柄或重复关闭会被拒绝；应用返回后平台关闭残留句柄。原厂 MiSPO NORTi FAT 允许 2 个并发文件句柄；当应用打开第 2 个并发文件时，运行时临时让出 `UI/FONT.FXF` 句柄（保持 RAM 索引和字形 LRU 缓存），待打开文件数回到 `< 2` 且出现字形缓存未命中时再按需重新打开（2 个文件打开期间未命中按 F2 优雅返回 `FTX_GLYPH_UNAVAILABLE`）。退出应用时平台会双重挂起 `UI/FONT.FXF`（`fsx_v3_module_entry` 返回前与 `finish_plugin_exit_prepare()`）并在回到桌面时校验恢复系统字库与当前页图标（`desktop_recover_resources()`），避免关闭应用句柄后遗留悬空指针或复用槽位。`stat()` 对处于打开状态的文件直接读取原厂 `FILE* + 0x2C` 长度，对已关闭文件或目录经目录遍历读取，不消耗文件句柄。[A]
- 应用应及时关闭句柄，并在退出前释放所有打开的文件与目录。
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `V3_MAX_FILES` / `V3_MAX_DIRS`、`api_fs_open()` / `api_fs_stat()` / `close_all_files()` / `close_all_dirs()`、`impl/fsx_v3_font.c` 的 `fsx_v3_font_suspend_file_locked()` / `font_recover_system()`，以及 `impl/fsx_shell.c` 的 `finish_plugin_exit_prepare()` / `desktop_recover_resources()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir`；`test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_loader_closes_app_file_and_enforces_one_file_quota_with_error`；`test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_exit_without_close_recovers_font_and_icons`。[B]

### R2：后台任务

- 最多 4 个并发后台任务。任务栈须为调用方管理的可写内存，至少 2,048 B、8 字节对齐；可使用 B0 静态栈，无须通过 `mem.lease()` 租用。应用须保证入口可执行、栈在任务结束前持续有效且任务间不重叠；优先级限制为 4 至 8。应用主函数返回时平台请求所有任务停止，并最多等待 5,000 ms；超时会进入平台重启回退。V3.0.1 通过 NORTi 三点上下文切换挂钩（`0x604BF700`/`0x604BF880`/`0x604BF9B4`）与 2 KiB 常驻表为最多 6 个并发任务保存/恢复完整 VFPv3-D32/NEON（`d0-d31` + `fpscr`）上下文。[A]
- 应用应周期性检查 `task_should_stop()`，退出前停止后台工作；若用租约作栈，不得在任务仍运行时释放该租约。
- **状态：已实现**（真实设备上的 NORTi 调度仍需实机确认 `[I]`）。依据：`impl/fsx_v3_module.c` 的 `V3_MAX_TASKS` / `V3_TASK_JOIN_MS`、`api_task_create()` / `api_task_wait()`，`impl/fsx_v3_task.S` 及 `impl/hooks.S` 的 VFP 上下文切换实现。
- **验证方式**：`test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`；`test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`。[B]

### R3：资源锁与同步

- 平台内部以常驻同步对象保护共享资源表和共享字体缓存；V3.0.1 在校验全部 13 个 NORTi 任务/信号量/事件标志 ROM 序言通过后，经 `FSX_V3_CAP_RTOS_SYNC`（bit 19）向应用公开 4 槽代数句柄信号量（`sem_create`/`delete`/`wait`/`signal`）与 4 槽事件标志（`flg_create`/`delete`/`set`/`clear`/`wait`，复用平台持有的 `kernel_flg_ids[4]`）。所有应用持有的同步对象在后台任务 join 屏障之后统一清理。NORTi 服务签名不匹配时，任务与同步能力会被关闭。[A]
- 应用不得绕过 SDK 直接占用原厂内核同步对象。
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `resource_lock()` / `resource_unlock()`、`v3_rom_tasks_compatible()` / `v3_rom_flg_compatible()`、`api_rtos_sem_*()` / `api_rtos_flg_*()` 与 `cleanup_all_sync_objects()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_19_r5_radio_state_15_opcode_gate_blocks_0x43`；`test_fsx_r9.FSXR9FullTests.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses`。[B]

### R4：内存租约

- 最多 16 个并发租约。区域和尺寸非法、空间不足、槽位不足、陈旧令牌及正在被任务用作栈的租约分别返回对应错误；活跃任务栈的租约不能提前释放。应用退出后平台回收租约表。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `V3_MAX_LEASES`、`api_mem_lease()` / `api_mem_release()` / `lease_find()`。
- **验证方式**：`test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token`；`test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`。[B]

### R5：池分配与退出回收

- `mem.pool_alloc()` 在当前启用池段中单调分配，`mem.pool_avail()` 返回剩余总量；零字节或无足够连续空间时返回空指针。平台在进入/退出应用边界重置池状态和相关应用资源。[A]
- 池块不能单独释放；应用需要可释放的独立块时应使用 `mem.lease()` / `mem.release()`。同一段内不得交错使用池分配和租约，因当前实现没有跨两种分配器的重叠检查（见 M4）。
- **状态：已实现**（池的边界与退出重置已覆盖；与租约混用的缺口见 M4）。依据：`impl/fsx.c` 的 `pool_reset()` / `api_pool_alloc()`，`impl/fsx_v3_module.c` 的租约表。
- **验证方式**：`test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit`；`test_fsx_r9.FSXR9FullTests.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2`。[B]

---

## P｜应用包契约

### P1：扫描、格式分类与数量上限

- 桌面扫描 `FTX-1/APP` 中的 `.ftx1app` 包，接受 `FXV3` 格式。旧格式或未知魔数不启动，拒绝原因显示在桌面；扫描超出 40 个有效应用时保留排序后的前 40 个、提示忽略数量并写入 `E_APP_LIMIT`。[A]
- 扫描只读包头元数据；图标数据在需要显示时读取。普通坏包的扫描期拒绝信息显示在桌面，不保证每种原因都写入日志。应用启动失败会记录日志。[A]
- **状态：部分实现**（应用上限与 `E_APP_LIMIT` 已实现；并非所有扫描拒绝都持久化到日志）。依据：`impl/fsx_shell.c` 的 `scan_sd_plugins()` / `insert_sorted_plugin()` / `set_reject_reason_ex()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads`；`test_batch1_regressions.Batch1RegressionTests.test_contract_P1_launch_magic_rejection_is_logged`。[B]

### P2：FXV3 包头与能力门控

- 包头为 272 B 小端结构，格式版本 2、ABI `0x0301`；固定加载标志必须设置，平台最小版本不得高于 `0x00030105`（`0x00030001` 与 `0x00030000` 等历史下限兼容包仍可通过）。平台验证包头 CRC、标志、地址、能力位、语言字段、保留字段及相关偏移；无效包不会进入 `app_main()`。[A]
- 包头元数据先用于扫描；完整兼容性检查在应用加载时执行。当前加载流程会先将代码暂存到 B0，再由运行时模块拒绝无效包；因此“拒绝执行”有保证，“拷贝前拒绝”不作保证。[A]
- **状态：已实现**（加载执行门控；提前到 B0 拷贝前的预检未承诺）。依据：`impl/fsx_v3_format.h` 的格式常量，`impl/fsx_v3_module.c` 的 `v3_app_header_valid()`。
- **验证方式**：`test_v3.V3FormatTests.test_bad_magic_and_header_crc_rejected`；`test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`；`test_v3.V3FormatTests.test_fixed_load_flag_is_required`。[B]

### P3：载荷、尺寸、BSS 与入口

- 载荷 CRC、包文件范围、代码与 BSS 合计上限、入口偏移及相关区段重叠均经校验；代码 CRC 不符或 BSS 越界时应用不执行。合法 BSS 在进入应用前清零。[A]
- **状态：已实现。** 依据：`impl/fsx_shell.c` 的 `validate_v3_app_header()` / `launch_v3_plugin_with_anim()`，`impl/fsx_v3_module.c` 的 `v3_app_header_valid()`。
- **验证方式**：`test_v3.V3FormatTests.test_valid_app_header_and_payload`；`test_v3.V3FormatTests.test_bad_payload_crc_rejected`；`test_v3.V3FormatTests.test_bss_may_fill_b0_exactly_but_may_not_overflow`。[B]

### P4：图标、补充字库与双语元数据

- 包含中英名称、简介、语言位图和可选图标。图标尺寸/格式与 CRC 不符时不会作为有效图标使用；可选补充字库受尺寸、边界及 CRC 校验，超限或损坏时拒绝挂载。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_format.h` 的 `fsx_v3_app_header_t`，`impl/fsx_shell.c` 的 `scan_v3_plugin_metadata()`，`impl/fsx_v3_font.c` 的补充字体加载逻辑。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_29_r6_reject_corrupt_icon_bad_header_and_oversize`；`test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_supplement_font_in_memory_and_oversize_rejected`；`test_font_runtime.FontRuntimeTests.test_app_supplement_mount_lookup_and_unmount`。[B]

---

## T｜时序与退出契约

### T1：让出处理器与协作式退出

- `time.delay_ticks()` 使出让当前任务，平台时间以 10 ms tick 计；`gfx.present()` 与平台主循环也推进调度和状态更新。[A]
- 应用应在持续工作期间定期让出处理器并检查 `sys.exit_requested()` / `input.back_pending()`；收到退出请求后应尽快停止工作并返回。
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `api_task_wait()` / `populate_context()`，`impl/fsx.c` 的 `api_get_uptime_ticks()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`；`test_fsx_r9.FSXR9FullTests.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses`。[B]

### T2：BACK 通知与软卡死宽限

- 默认模式（`FSX_V3_BACK_MODE_EXIT = 0`）下，BACK 短按会置退出待处理标志；调用 `input.set_back_mode(FSX_V3_BACK_MODE_KEY)` 后，短按 `KEY_BACK` 改投递至应用按键环，而长按 BACK 始终保留为平台强退。平台给应用 **200 tick（约 2.0 秒）**的清理宽限；V3 应用在宽限期内未返回时，触发重启回退。应用进出时自动复位 `back_mode = 0`。[A]
- 应用收到退出请求后应停止后台任务、结束音频/频谱采集、关闭文件/目录并释放租约后返回。不得依赖忽略 BACK 后平台仍保留当前会话。
- **状态：已实现。** 依据：`impl/fsx.c` 的 `fsx_key_event()` / `check_back_force_reenter()` 与 `BACK_GRACE_TICKS = 200u`，`impl/fsx_v3_module.c` 的 `api_input_set_back_mode()`。
- **验证方式**：`test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_grace_and_hard_hang_paths`；`test_v31_contract.V31ControlledTransmitTests.test_v31_back_soft_hang_has_stop_barrier`。[B]

### T3：硬卡死与长按 BACK

- 若应用不推进平台心跳，长按 BACK 由独立按键事件路径触发致命日志、立即停止受控发射并通过原厂重启入口返回电台。[A]
- **状态：已实现**（按键任务能否在目标设备上稳定抢占仍需实机确认 `[I]`）。依据：`impl/fsx.c` 的 `fsx_key_event()` / `reboot_after_plugin_hang()`。
- **验证方式**：`test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_hard_hang_reboots`；`impl/contract_checks/verify_07_back_hard_hang.py`。[B]

### T4：后台任务退出屏障

- `app_main()` 返回后平台向后台任务发停止请求，并最多等待 **5,000 ms**。超过时限会进入重启回退，避免回收仍在运行任务所用的栈和应用代码。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `V3_TASK_JOIN_MS`、`api_task_wait()` 及 `fsx_v3_module_entry()`。
- **验证方式**：`test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`。[B]

### T5：时间与 RTC

- `uptime_ticks()` 返回 FSX 内运行的 10 ms tick 计数；`pmccntr_read()` 提供 CPU 周期计数；`timezone_index()` 返回电台时区索引。当前 `rtc_bcd()` 返回 0 且不写输出缓冲。[A]
- 应用不得把 `rtc_bcd()` 的输出当作有效日期时间。
- **状态：已实现。** 依据：`impl/fsx.c` 的 `api_get_uptime_ticks()` / `api_get_rtc_bcd()` / `api_get_tz_index()`。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`。[B]

---

## A｜接口契约

### A1：`gfx` 图形接口与桌面翻页

- `gfx` 提供画布获取、绘制、后缓冲访问、呈现和截图接口。`present()` 对零高度或超出屏幕范围的区域返回错误；应用应只向合法的画布、后缓冲或租用帧缓冲绘制。[A]
- 桌面翻页必须一次提交完整的新页；缺失的图标先显示空白占位。一次翻页只 present 一次；快速旋钮输入可合并到最终页。后台图标载入只提交对应图标格，不能先提交空白整页或中间画面。[B]
- 部分接口接收的 `fb`、图像源或文本指针尚未做完整的应用范围和容量校验；应用仍必须自行保证地址、步幅、缓冲容量及字符串结束符正确。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `api_gfx_canvas()` / `api_gfx_present()`，`impl/fsx_shell.c` 的 `render_and_present_launcher()` / `render_and_present_launcher_icon()`。
- **验证方式**：桌面行为由 `test_fsx_r9.FSXR9FullTests.test_75_u4_11_and_40_app_page_flip_presents_one_complete_frame`、`test_fsx_r9.FSXR9FullTests.test_76_u4_fast_func_dial_delta_presents_only_the_last_page`、`test_fsx_r9.FSXR9FullTests.test_77_u4_background_icon_refill_changes_only_its_grid_cell` 和 `test_fsx_r9.FSXR9FullTests.test_81_w4b_sub_dial_selects_across_pages_and_press_launches` 验证；指针范围由调用方负责，插件 API 不提供统一地址白名单。[B]

### A2：`fs` 文件接口

- 文件接口提供打开、读写、定位、查询位置（`tell`）、关闭、目录遍历以及 `mkdir`/`remove`/`rename`/`stat`。所有路径在调用底层 FAT 前均经 `v3_normalize_path_pair()` 规范化为 `I:\...`，并检查盘符、格式、根目录边界和长度；失效句柄、无效参数、未挂载 SD 和并发文件超限会返回错误。应用最多同时打开 **2 个文件**（经 `FONT.FXF` 惰性让出）和 **4 个目录**；`stat()` 对打开中的文件读取原厂 `FILE* + 0x2C` 长度，其余情况经目录遍历读取且不消耗文件句柄。[A]
- 插件 API 不再检查平台系统文件路径写保护：应用可对可访问路径调用写入、建删目录及重命名；应用代码须自行避免破坏 `UI/`、`SWAP.BIN`、构建标识、日志和其他系统文件。`fs.mkdir()` 对已存在目录返回 `FSX_V3_OK`；`fs.rename()` 同目录调用 `FAT_RENAME`、跨目录调用 `FAT_MOVE`（`0x60473914`），并拒绝打开中的源文件；`fs.remove()` 拒绝删除打开中的文件（`FSX_V3_E_BUSY`），支持通过 `0x6046BF0C` 删除空目录并拒绝非空目录。读写及句柄关闭会检查 SD/底层 I/O 状态。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `v3_normalize_path_pair()` / `api_fs_open()` / `api_fs_read()` / `api_fs_write()` / `api_fs_readdir()` / `api_fs_mkdir()` / `api_fs_remove()` / `api_fs_rename()` / `api_fs_stat()` / `api_fs_tell()`，`impl/fsx.c` 的 `api_sd_rename()` / `api_sd_rmdir()`，以及 `impl/hooks.S` 的 `fsx_fat_remove_dir_hook`。
- **验证方式**：UI 写入许可与路径长度检查由 `test_batch1_regressions.Batch1RegressionTests.test_contract_A2_path_normalization_and_ui_write` 验证；已存在目录幂等由 `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_w2e_mkdir_existing_dir_is_idempotent` 验证；SD 文件服务及 `stat`/`rename`/`remove`/`rmdir` 语义由 `test_fsx_r9.FSXR9FullTests.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir` 与 `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_v31test_files_page_sequence_and_normalization` 覆盖。[B]

### A3：`input` 输入接口

- 输入组提供触摸、按键、按键事件、旋钮、旋钮认领、BACK 状态、触摸诊断以及 V3.0.1 的 `set_back_mode()`、`set_key_passthrough()` 和 `beep()`；无效旋钮索引按安全空值处理。`KEY_POWER`、长按 `KEY_BACK`、长按 `KEY_SDX` 始终由平台保留不可透传；应用进出时自动复位 `back_mode` 与 `key_passthrough_mask`。[A]
- 输出指针的空值处理按各函数实现；非空非法地址未由统一指针白名单覆盖。应用必须给所有非空输出参数提供有效可写缓冲。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `populate_context()` 与 `impl/fsx.c` 输入服务函数。
- **验证方式**：输入事件由 `test_fsx_r9.FSXR9FullTests.test_46_t8_3_key_event_ring_and_pop_key_event` 覆盖；输出缓冲有效性由调用方负责。[B]

### A4：`time` 时间接口

- 时间组提供周期计数、uptime、延时、RTC BCD 和时区索引。当前 RTC BCD 为不可用状态，返回 0 且不改写输出。[A]
- 应用必须将返回值为 0 的 RTC 调用视作无有效时间数据。
- **状态：已实现。** 依据：`impl/fsx_v3_module.c` 的 `populate_context()` 与 `impl/fsx.c` 时间服务函数。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`。[B]

### A5：`mem` 内存接口

- 内存组提供区域枚举、租约、释放、池分配和可用量查询。租约对齐必须为不大于 4,096 的 2 次幂；小于 4 的对齐按实现提升。无效索引、越界、活动后缓冲、代码区和陈旧令牌会被拒绝。[A]
- `regions()` / `lease()` 的输出指针没有覆盖完整的地址/容量校验；`pool_alloc()` 与 `lease()` 也没有跨分配器冲突检查。应用须校验返回码和空指针，并遵守 M4。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `api_mem_regions()` / `api_mem_lease()` / `api_mem_release()`，`impl/fsx.c` 的 `api_pool_alloc()`。
- **验证方式**：租约/耗尽行为由 `test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token`、`test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit` 覆盖；输出缓冲有效性由调用方负责。[B]

### A6：`rtos` 后台任务接口

- 任务创建检查入口、栈和输出句柄非空，并验证任务数、栈大小/8 字节对齐、地址加法溢出、优先级及活动栈重叠；不检查任务入口位于应用镜像内，也不要求任务栈来自租约。`task_wait()`、停止请求与停止状态接受代数句柄。[A]
- `out_task`、名称等参数仍需应用提供有效内存；统一的可写/可读地址范围校验未覆盖所有参数。
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `api_task_create()` / `api_task_wait()`。
- **验证方式**：任务容量由 `test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`、`test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`、`test_v3_runtime.V3RuntimeTests.test_module_rejects_unavailable_task_capability_before_app` 覆盖；输出句柄缓冲有效性由调用方负责。[B]

### A7：`dsp` 接口

- DSP 表保留供兼容使用，`version` 为 0、保留指针为空，平台不声明 `FSX_V3_CAP_DSP`；当前没有可调用的 DSP 服务。[A]
- 应用只有在能力位和表版本均指示可用时才能调用 DSP；在 v3.1.5 中不得使用保留槽。
- **状态：已实现**（契约目标是明确报告 DSP 不可用）。依据：`apps/fsx_v3_api.h` 的 `fsx_v3_dsp_api_t`，`impl/fsx_v3_module.c` 的 `populate_context()`。
- **验证方式**：`test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`。[B]

### A8：`audio` 音频接口

- 音频组支持接收采集、环形缓冲、采样率选择和音频状态；环形接口支持 8 kHz、12 kHz、16 kHz。DMA 数据只在满足安全状态时读写，帧和缓冲边界会受检查。[A]
- `arm_rx()` 拒绝空目标、零长度及算术溢出，但不证明任意非空地址实际属于应用可写内存；所有非空输出缓冲必须有效，应用应在退出或释放缓冲前停止采集。[A]
- **状态：部分实现。** 依据：`impl/fsx.c` 的 `api_audiocap_arm()` / `fsx_audiocap_tap()`，`impl/fsx_v3_module.c` 的 `api_audio_rx_read()` / `api_audio_set_sample_rate()`。
- **验证方式**：空指针/溢出由 `test_batch1_regressions.Batch1RegressionTests.test_contract_A8_audio_null_and_overflow_are_rejected` 覆盖；非空缓冲的可访问性由调用方负责。[B]

### A9：`radio` 电台状态与控制

- `radio` 提供只读状态快照、扩展状态（`get_state_ex`，支持 VFO-A/B 模式区分、无 GPS 时 `my_grid` 置空、实时发射功率 `po_meter_raw`/`po_meter_valid`）、设频率/模式/滤波/功率/异频控制，以及 V3.0.1 统一 ASCII CAT RPC `cat_rpc()`（需 `FSX_V3_CAP_CAT_RPC` 与 MAIN 链路就绪）。[A]
- 输出结构须由应用提供可写缓冲。指针检查仅覆盖粗略 RAM 边界，不能替代完整的应用范围验证。实际电台行为需实机确认。[I]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `api_radio_snapshot()` / `api_radio_get_state_ex()` / `api_radio_cat_rpc()` / `api_radio_set_freq_hz()` / `api_radio_set_tx_power_dw()`。
- **验证方式**：链路与状态路径由 `test_v31_contract.V31ControlledTransmitTests.test_v31_e8_f8_protocol_uart_and_heartbeat` 覆盖；输出缓冲有效性由调用方负责。[B]

### A10：`sys` 系统信息与退出接口

- 系统组提供语言、平台版本、退出请求、重启、VFP、消息计数、金丝雀、内存信息和文件错误查询。`memory_info()` 的输出参数允许为空；诊断访问能力由包标志表示。[A]
- 非空 `memory_info()` 输出指针未经过完整可写地址白名单检查。诊断标志不是 MMU 或运行期安全隔离。[A]
- **状态：部分实现。** 依据：`impl/fsx_v3_module.c` 的 `api_sys_memory_info()` / `api_sys_exit_reboot()` / `populate_context()`。
- **验证方式**：系统信息调用由 `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo` 覆盖；输出缓冲有效性由调用方负责。[B]

### A11：`scope` RF 频谱采集接口

- V3.0.1 新增 RSPI2 800-bin 频谱采集环（`rx_enable`、`rx_read`、`stream_info`），由 `FSX_V3_CAP_SCOPE`（bit 17）门控。4 槽环形区位于 `AD` 保留区，采集挂钩（`0x6044500C`）在关闭时快速直通原厂例程，应用退出或急停时自动停采。[A]
- **状态：已实现**（真实硬件 RSPI2 时序与显示负载仍需实机确认 `[I]`）。依据：`impl/hooks.S` 的 `fsx_scope_hook`、`impl/fsx_tx.c` 的 `fsx_scope_capture()`、`impl/fsx_v3_module.c` 的 `api_scope_*()`。

---

## F｜故障与恢复契约

### F1：运行时模块缺失、损坏或不匹配

- `FSX.ftx1sys` 使用 `F3SY` 头、ABI/地址/容量校验、镜像 CRC 和固件内绑定的整文件 CRC。模块缺失或不匹配时不执行模块，并走返回电台的安全路径。[A]
- **状态：已实现。** 依据：`impl/fsx.c` 的 `verify_v3_module_file()` / `load_v3_font_module()`，`impl/fsx_v3_format.h` 的模块格式常量。
- **验证方式**：`test_v3_runtime.V3RuntimeTests.test_loader_rejects_module_file_crc_mismatch`；`test_v3.V3FormatTests.test_module_integrity_and_expected_crc_binding`。[B]

### F2：系统字库缺失或损坏

- `UI/FONT.FXF` 按头部、索引、边界和页 CRC 校验。缺失或损坏时平台可继续运行，中文未知字形以占位字形呈现，文本绘制不能依赖系统字库永远可用。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_font.c` 的字库装载与页缓存逻辑。
- **验证方式**：`test_font_runtime.FontRuntimeTests.test_missing_or_invalid_system_font_skips_unknown_and_real_missing_glyph_gets_box`；`test_font_runtime.FontRuntimeTests.test_cache_hit_eviction_and_io_gate`。[B]

### F3：进入/退出动画缺失或损坏

- 动画是数据文件。文件缺失、头/载荷校验失败或中途读失败时，平台跳过该动画并继续桌面切换或 SWAP 流程；动画文件不是平台运行的必要条件。[A]
- **状态：已实现。** 依据：`impl/fsx.c` 的 `anim_validate_file()` / 动画播放和回退路径。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs`；`test_fsx_r9.FSXR9FullTests.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames`。[B]

### F4：SWAP 缺失、损坏或校验失败

- SWAP 文件大小、192 B 头、8 项区域表及所有文件偏移固定不变；`entry_id` 高位记录模式与区域掩码。lean 保存完整 B0/B1，省略 FB0–FB4 和 A-tail；频谱/瀑布页使用 `lean+scope-band`（`0x303`：lean `0x03` + GR1 行带 `0x100` + FB2 网格带 `0x200`），另保存 GR1 和 FB2 在 y=215..420 的 206 行（各 329,600 B）。GR1 行带复用 region 2 文件槽，静态 FB2 网格复用 region 3 文件槽；历史 W11b `0x103` 头仍有效并只恢复 GR1 行带。无标志的 v3.1.2 头按 full 解释，编译开关或运行时签名/页面检查失败也使用 full。[A]
- 保存时每个已保存区域单独计算 CRC，并由 `crc32_combine` 合成数据 CRC；恢复按区域顺序读取与校验，交还原厂前再次校验 B0/B1。常规 SWAP 恢复校验失败时平台不继续使用半恢复内存，而调用原厂重启路径。lean 返回前关闭 VDC 图层并清零五块帧缓冲；原厂根循环完成首帧后，TID 64 休眠返回钩子把行带恢复到两个 GR1 缓冲再开层。GR1 前景不是 FB1/FB4、行带 seek/read 失败或 CRC 不符时，关闭并清零 SWAP 句柄、记录 `W_SWAP_BAND`、丢弃历史行带并继续图层及退出清理，不重启电台；重绘超时也会开层并记录超时。[A]
- 进入和退出各写一行结构化 PMCCNTR 计时到 `FSX.LOG`，只在 SWAP I/O 安全点写入。SWAP 无效时非活动帧缓冲池不可用。[A]
- **状态：已实现。** 依据：`impl/fsx.c` 的 `swap_restore_on_temp()` / `swap_restore_reboot_fallback()` / SWAP 区域 CRC 检查。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8`；`test_fsx_r9.FSXR9FullTests.test_57_t7_1_swap_fault_fallbacks`；`test_fsx_r9.FSXR9FullTests.test_65_r13c_bad_cold_code_crc_fails_closed_as_missing_swap`。[B]

### F5：SD 卡故障

- SD 未挂载时文件接口报告 I/O 错误并停止继续操作；应用运行中移除 SD 会触发资源清理和返回/重启回退。日志和截图写入失败不应阻塞平台退出。[A]
- SDMMC 原厂驱动在真实热拔插或硬件故障下是否会永久阻塞，不能由离线测试保证。[I]
- **状态：部分实现**（接口错误路径已实现，热拔插驱动行为需实机确认）。依据：`impl/fsx_v3_module.c` 的 `api_fs_read()` / `api_fs_write()`，`impl/fsx.c` 的挂载与返回路径。
- **验证方式**：`test_batch1_regressions.Batch1RegressionTests.test_contract_F5_sd_pull_io_errors`；`test_contract_probes.ContractProbeTests.test_contract_F1_sd_removed_during_app_returns_to_desktop`。[B]

### F6：返回电台与硬件异常边界

- 正常退出经 SWAP 校验后恢复原厂显示与运行状态；不可恢复的常规 SWAP、任务或句柄错误通过原厂重启路径返回电台。单独的 GR1/FB2 scope-band 历史写回失败会记录 `W_SWAP_BAND` 并继续返回，不触发重启。物理电源键按原厂路径传递。[A]
- 目前没有动态切换异常向量。应用导致的未定义指令或数据/指令异常中止可能无法被平台恢复；实际硬件看门狗行为未由平台仿真证明。[I]
- **状态：部分实现。** 依据：`impl/fsx.c` 的 `swap_restore_and_return_to_root()` / `reboot_after_plugin_hang()` / 电源键处理。
- **验证方式**：`test_fsx_r9.FSXR9FullTests.test_54_root_and_restore_ram_write_watch`；`test_fsx_r9.FSXR9FullTests.test_57_t7_1_swap_fault_fallbacks`；实机层：异常向量与看门狗恢复。[B/I]

---

## X｜受限操作契约

### X1：受控发射

- 平台提供 `tx` 组以及发射音频、CW、SWR 和电台控制能力位；只有 MAIN E8/F8 链路握手就绪时才提供相应能力。发射接口：实机链路尚待验证；需要发射功能的开发者请按 [`docs/TX-API.md`](TX-API.md) 自行适配。FXP 应用自带的发射功能不受本条约束。[A/I]
- TXTEST 的应用级“准备”确认在 **3 秒**后失效，应用请求的单次租约为 **5 秒**。通用 `tx.start()` 使用 `max_lease_ms` 参数；传 0 时采用 30,000 ms 默认值，非零值在 30,000 ms 上限内按调用方输入设置并硬钳位至 `<= 30,000 ms`（`impl/fsx_tx.c`）。平台每 **400 ms** 发送 MAIN 心跳，并在租约剩余时间达到一半时自动续租；连续 **1.5 秒**没有有效 MAIN 状态回读时进入心跳故障并停发。故障码 1–4 分别表示 DMA/键控超时、MAIN 失锁、高 SWR 和心跳超时；故障回到 `IDLE` 后可显式清除。[A/B]
- BACK 事件设置待处理退出状态。应用返回时模块退出路径调用统一停发清理；应用未在 BACK 宽限期内返回时平台走强制重启回退。关机、系统重启、SD 卡拔出和强制重启路径也会调用统一停发清理。[A/I]
- **状态：部分实现。** 依据：`apps/fsx_v3_api.h` 的 TX 表、状态及故障码；`impl/fsx_tx.h` 的心跳常量；`impl/fsx_tx.c` 的租约续租和停发路径；`impl/fsx.c` 的 BACK 事件；`apps/txtest/txtest.c` 的 3 秒确认和 5 秒租约请求。
- **验证方式**：`test_v31_contract.V31ControlledTransmitTests.test_v31_e8_f8_protocol_uart_and_heartbeat`；`test_v31_contract.V31ControlledTransmitTests.test_v31_fsm_all_states_faults_and_clear`；`test_v31_contract.V31ControlledTransmitTests.test_v31_return_radio_stops_keyed_tx`；`test_txtest.TXTestTests.test_txtest_bilingual_package_two_step_lease_and_stop_mutations`。[B]

### X2：禁止 NOR 擦除与写入

- 普通应用不得擦除或写入 NOR、SPIBSC、固件更新载荷或显示启动包。SDK 不提供此类接口，构建/打包审计会检查已知禁止符号、地址和指令模式。[A]
- 平台未启用 MMU 隔离，不能声称会在运行期拦截任意原生机器码直接访问硬件寄存器或原厂函数。[A]
- **状态：部分实现**（规范禁止及离线审计已存在，运行期硬件隔离未实现）。依据：`impl/audit_r9.py`、`impl/signature_policy_scan.py` 与原厂区域保护清单检查。
- **验证方式**：构建审计 `impl/audit_r9.py` / `impl/signature_policy_scan.py`；运行期隔离不适用。[A]

### X3：禁止 NVM、EEPROM 与系统配置写入

- 普通应用不得写 EEPROM、NVM、系统配置、关机守卫字或音频 DMA 控制状态。SDK 不提供底层 NVM/EEPROM 写接口，离线扫描会拦截已知危险地址与内核调用。[A]
- **CAT RPC 例外与信任边界**：V3.0.1 的 `radio.cat_rpc()`（需 `FSX_V3_CAP_CAT_RPC` 与就绪的 MAIN E8/F8 链路）仅拦截语音发射指令 `PB`，其余合法 ASCII CAT 指令会无过滤地直接转发给原厂 MAIN 解析器 `stock_cat_dispatch()`；包含写设置指令（如 `EX...;`）在内的 CAT 操作会经原厂逻辑修改电台设置或 EEPROM，调用方须自行承担配置写入责任。[A]
- 平台没有 MMU 隔离，无法阻止未经审核的原生代码直接写系统地址；此项依赖应用义务和发布审计。[A]
- **状态：部分实现**（规范禁止及离线审计已存在，且 `CAT_RPC` 无平台级命令过滤、运行期硬件隔离未实现）。依据：`impl/signature_policy_scan.py`、`impl/audit_r9.py`、`apps/fsx_v3_api.h`、`release-inputs/vendor/fxp/firmware/fxp_main.c`（`cat_exec_frame`）。
- **验证方式**：构建审计 `impl/audit_r9.py` / `impl/signature_policy_scan.py`；运行期隔离不适用。[A]

---

## V｜版本与兼容契约

### V1：平台版本

- 平台版本号为 `0x00030105`，即 FSX v3.1.5。`min_platform_version` 不大于 `0x00030105`（包括 `0x00030001` 与 `0x00030000`）且 ABI 为 `0x0301` 的包均可兼容运行；高于 `0x00030105` 的包不兼容并被拒绝。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_format.h`、`apps/fsx_v3_api.h` 的 `FSX_V3_PLATFORM_VERSION`，`impl/fsx_v3_module.c` 的 `v3_app_header_valid()`。
- **验证方式**：`impl/contract_checks/verify_06_version_v20.py`；`test_v3_runtime.V3RuntimeTests.test_min_platform_v301_package_accepted_on_v312_platform`。[B]

### V2：ABI 与结构布局

- 应用 ABI 为 `0x0301`（模块 ABI 同为 `0x0301`）；包格式版本为 2、包头 272 B。普通 API 表版本为 3；TX API 表版本为 4。所有子表末尾均预留 `reserved[]` 槽位。应用必须先核验上下文/接口表尺寸和版本，不得依赖保留槽的当前值。[A]
- 同一 ABI 版本下不得改变现有成员偏移或调用签名；不兼容变化须升级 ABI。[A/I]
- **状态：已实现**（ABI 门控和布局断言已存在；冻结承诺由版本管理保证）。依据：`impl/fsx_v3_format.h` 的大小断言、`apps/fsx_v3_api.h` 的 API 结构、`impl/fsx_v3_module.c` 的入口校验。
- **验证方式**：`test_v3.V3FormatTests.test_v1_v3_v2_dispatch_magic_is_not_numeric_version`；`test_fsx_r9.FSXR9FullTests.test_51_abi_v6_host_table_remains_private_to_v3_bridge`。[B]

### V3：契约修订规则

- 本契约定义 FSX v3.1.5 的保证。保持 ABI 不变时，契约修订不得收紧既有应用义务或撤销既有保证；若必须作不兼容修改，应升级 ABI，并由包头校验拒绝不兼容应用。[A/I]
- 应用应使用平台版本、ABI 和能力位判断可用功能，不得从构建日期或未公开内存特征推断兼容性。
- **状态：已实现**（兼容门控已实现；治理规则由发布审查执行）。依据：`impl/fsx_v3_module.c` 的 `v3_app_header_valid()` / `fsx_v3_module_entry()`。
- **验证方式**：`test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`；`impl/contract_checks/verify_06_version_v20.py`。[B]

### V4：能力位与运行时模块绑定

- 应用包声明的能力必须是平台支持能力的子集。平台按实际链路和服务状态生成 `capabilities`；缺少所需能力时拒绝启动。DSP 能力不提供；受控发射/电台控制能力需通过链路状态门控。[A]
- `FSX.ftx1sys` 通过固件内 CRC 标识与当前 SFL 绑定，不匹配的模块不得执行。[A]
- **状态：已实现。** 依据：`impl/fsx_v3_format.h` 的能力位集合，`impl/fsx_v3_module.c` 的 `v3_app_header_valid()` / `populate_context()`，`impl/fsx.c` 的模块 CRC 校验。
- **验证方式**：`test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`；`test_v3.V3FormatTests.test_module_integrity_and_expected_crc_binding`；`test_v3_runtime.V3RuntimeTests.test_loader_rejects_module_file_crc_mismatch`。[B]

### V5：构建身份与日志

- 相同源码、工具链和输入应产生可复现构建；随 SD 部署的构建身份文件记录对应固件身份。平台日志采用统一格式并有容量轮转。[A]
- 应用不得篡改平台构建身份文件或日志文件。
- **状态：已实现。** 依据：`impl/build_r9.py` 的构建身份生成，`impl/fsx.c` 的 `append_fsx_log()` 与轮转逻辑。
- **验证方式**：`impl/contract_checks/verify_05_reproducible_build.py`；`impl/contract_checks/verify_04_fsx_log_unified.py`。[B]

---

## 9｜v3.1.5 已知限制与后续批次

- **受控发射与 CAT RPC 接口**：能力位和 `tx` 表版本由 MAIN E8/F8 握手状态门控。平台每 400 ms 发送心跳，并按 `max_lease_ms` 自动续租；通用 `tx.start()` 传入 0 时使用 30,000 ms 默认值，非零值在 30,000 ms 硬上限内运行。`radio.cat_rpc()`（仅屏蔽 `PB`）直接转发至原厂 `stock_cat_dispatch()`，平台不对 `EX` 等写配置/EEPROM 指令作过滤。实机链路行为尚待验证，调用方法见 `docs/TX-API.md`。[A/I]
- **无 MMU 隔离**：平台没有为应用切换隔离页表；X2/X3 的运行期保护依赖审核，无法约束任意原生代码。[A]
- **接口指针检查不完整**：部分接口具有空指针、长度或粗略范围检查，但不是覆盖全部函数的应用内存白名单。特别是绘图目标、输入输出指针、内存查询输出及 RX 音频缓冲仍需调用方正确传参。[A]
- **内存分配缺口**：M2 的 B0 剩余区枚举缺口和 M4 的池分配/租约交叠问题尚未补齐。[A]
- **金丝雀覆盖有限**：目前覆盖 FSX 主栈底和 A 尾池边界；模块槽、暂存区、字体工作区及全部子任务栈等保护仍未完成。[A]
- **退出路径**：BACK 软卡死宽限已扩展为 200 tick（2.0 秒）；v3 应用未及时返回时走重启回退。CPU 异常向量捕获和真实设备的异常恢复仍需后续实现与实机确认。[A/I]
- **实机确认项**：受控发射链路、CAT RPC、RSPI2 频谱采集、NORTi 三点 VFP/NEON 任务抢占、SD 热拔插驱动行为、电台控制及异常/看门狗恢复均不能仅由离线仿真结论替代。[I]

