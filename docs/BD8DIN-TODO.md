# BD8DIN 插件迁移 TODO

> **供 BD8DIN（SernRounder）或其 agent 使用。** FSX 维护方不修改 FXP 插件，迁移由插件作者自行完成。

对应迁移细节见 [`FXP v2 到 v3 插件迁移文档`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md)。

## 插件迁移清单

- [x] [CW Skimmer / `plugins/cw/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#插件清单)：已迁至 `apps/cw_skimmer/`（FSX v3.0.1 / ABI `0x0301`，双瀑布图、RX/TX、CW 键控、BACK/退出清理）。
- [x] [FT8 / FT4 / JS8 / `plugins/ft8/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#插件清单)：已迁至 `apps/ft8/`（FSX v3.0.1 / ABI `0x0301`，RX 环、UTC、时隙调度、CAT RPC、JSC 词典生成器与主机端仿真）。
- [ ] [SWR Scanner / `plugins/swr_scan/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#插件清单)：`tx.swr_*` 生命周期、调谐、CSV 与退出清理。
- [ ] [Spectrum Modem 参考示例 / `examples/spectrum_modem/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#插件清单)：按需更新示例；此项不属于发布插件包。

## 发射插件适配步骤

1. 检查 `FSX_V3_CAP_TX`、`tx.struct_size` 和 `tx.version == FSX_V3_TX_API_VERSION`；根据使用项检查 CW、SWR 和 radio-control 能力。
2. 完成插件自己的 ARM/用户确认；发射前设置并确认所需功率，显示频率、模式、功率和 TX 状态。
3. CW 模式迁移到 `tx.cw_send_text()` / `tx.cw_key()`；音频发射迁移到 16 kHz `tx.start()` / `space()` / `write()` / `end()` / `abort()`。
4. 按 `tx.state()` 和 `tx.fault_reason()` 更新界面；处理故障 1–4；状态回到 `IDLE` 后按需调用 `tx.clear_fault()`。
5. 运行期间保持应用响应退出请求。平台负责 400 ms MAIN 心跳和租约续租；BACK/退出时应用停止发射并返回。
6. 实机链路尚待验证；API 的参数、租约、握手和退出行为见 [`TX-API.md`](TX-API.md)。

## 迁移后验收

- [ ] 仿真：FXV3 包格式和能力检查，应用扫描/启动，正常返回与 BACK 返回，任务/文件句柄清理。
- [ ] 仿真：音频缓冲写入、排空、取消、故障显示与清除；数字模式时隙与取消；SWR 扫描停止。
- [ ] 实机：配套 MAIN/DISPLAY 下检查 UI、触摸/旋钮、接收音频、SD 文件和 radio 状态/控制。
- [ ] 如适配发射：先核对握手、功率设置、状态回读和停止/心跳故障，再按插件作者的 RF 测试流程验证 CW、音频 TX 和 SWR。
- [ ] 记录 MAIN/DISPLAY 版本、FXV3 插件 SHA-256、测试步骤、结果及未完成项。

## `main` 切换记录

已于 2026-12-07 完成切换：

1. `v3.1.2` 分支同时保留 v3.1.0 与 BD8DIN v3.0.1/feat/v3.0.2 两边的提交历史。
2. 切换前的 `main`（FXP v2）另存为 `v2` 分支（与已有 `v2.0` 标签不重名）。
3. `main` 已于 v3.1.3a 通过实机 HIL 后快进到 `v3.1.3`，旧分支 `v3.0.1`、`v3.1.0`、`feat/v3.0.2` 全部保留。2026-12-09 v3.1.4b 通过实机测试后，`main` 再快进到 `v3.1.4`；2026-12-10 v3.1.5c 通过实机测试后，快进到 `v3.1.5`。

## 需要与 FSX 维护方协调

- `docs/TX-API.md` 或 `docs/API-V3.md` 与实现不一致的接口、返回值、能力位和结构版本。
- 实机 E8/F8 握手、心跳/状态读取、功率/CW/TX/SWR 行为的复现信息。
- 需要新增或调整的 SDK 示例、能力位、错误码、包元数据或发布测试入口。
- v2 历史、署名、第三方组件许可及发布附件的确认。

---

## English

> **For BD8DIN (SernRounder) or his agent.** FSX maintainers do not modify FXP plugins; the plugin author performs the migration.

See the [`FXP v2 to v3 plugin migration guide`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md) for interface details.

### Plugin migration list

- [x] [CW Skimmer / `plugins/cw/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#plugin-inventory): migrated to `apps/cw_skimmer/` (FSX v3.0.1 / ABI `0x0301`, dual waterfall, RX/TX, CW keying, BACK/exit cleanup).
- [x] [FT8 / FT4 / JS8 / `plugins/ft8/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#plugin-inventory): migrated to `apps/ft8/` (FSX v3.0.1 / ABI `0x0301`, RX ring, UTC, slot scheduling, CAT RPC, JSC dictionary builder, and host simulation).
- [ ] [SWR Scanner / `plugins/swr_scan/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#plugin-inventory): `tx.swr_*` lifecycle, tuning, CSV, and exit cleanup.
- [ ] [Spectrum Modem reference example / `examples/spectrum_modem/`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md#plugin-inventory): update as useful; this is not a release plugin package.

### Transmit-plugin adaptation steps

1. Check `FSX_V3_CAP_TX`, `tx.struct_size`, and `tx.version == FSX_V3_TX_API_VERSION`; check CW, SWR, and radio-control capabilities for those operations.
2. Complete the plugin's own ARM/user-confirmation flow. Before transmit, set and confirm power and display frequency, mode, power, and TX state.
3. Map CW mode to `tx.cw_send_text()` / `tx.cw_key()`; map audio transmit to the 16 kHz `tx.start()` / `space()` / `write()` / `end()` / `abort()` path.
4. Update the UI from `tx.state()` and `tx.fault_reason()`, handle fault codes 1–4, and call `tx.clear_fault()` when appropriate after returning to `IDLE`.
5. Keep the app responsive to exit requests. The platform provides the 400 ms MAIN heartbeat and lease renewal; on BACK/exit the app stops transmit and returns.
6. On-radio link behavior remains to be verified. See [`TX-API_en.md`](TX-API_en.md) for parameters, leases, handshake, and exit behavior.

### Post-migration acceptance

- [ ] Simulation: FXV3 format/capability checks, app scan/start, normal return and BACK, task/file-handle cleanup.
- [ ] Simulation: audio write/drain/cancel, fault display/clear, digital-mode slots/cancel, SWR stop.
- [ ] On radio: with a matching MAIN/DISPLAY pair, check UI, touch/encoders, RX audio, SD files, and radio status/control.
- [ ] If transmit is adapted: first check handshake, power setup, state readback, and stop/heartbeat faults; then follow the plugin author's RF procedure for CW, audio TX, and SWR.
- [ ] Record MAIN/DISPLAY versions, FXV3 plugin SHA-256, test steps/results, and open items.

### `main` switch

The switch was completed on 2026-12-07:

1. Branch `v3.1.2` preserves both the v3.1.0 and BD8DIN v3.0.1/feat/v3.0.2 commit histories.
2. The pre-switch FXP v2 `main` is saved on branch `v2` (no collision with the existing `v2.0` tag).
3. After v3.1.3a passed real-device HIL, `main` fast-forwarded to `v3.1.3`; older branches `v3.0.1`, `v3.1.0`, and `feat/v3.0.2` remain. On 2026-12-09, after v3.1.4b passed real-device testing, `main` fast-forwarded to `v3.1.4`; on 2026-12-10, after v3.1.5c passed, it fast-forwarded to `v3.1.5`.

### Items to coordinate with FSX maintainers

- Any mismatch between `docs/TX-API_en.md` or `docs/API-V3_en.md` and the implementation: calls, return values, capability bits, or table versions.
- Reproduction details for on-radio E8/F8 handshake, heartbeat/state readback, power/CW/TX/SWR behavior.
- Requested SDK examples, capabilities, error codes, package metadata, or release-test entry points.
- Confirmation of v2 history, attribution, third-party licenses, and release attachments.
