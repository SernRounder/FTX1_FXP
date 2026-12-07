# FSX v3 受控发射 API

发射接口：实机链路尚待验证；需要发射功能的开发者请按本文档自行适配。

本文描述 `apps/fsx_v3_api.h` 中的 v3 TX 与 CAT RPC 接口（ABI `0x0301`）。接口在能力位和 MAIN E8/F8 链路握手有效时提供。`tx` 表版本为 `FSX_V3_TX_API_VERSION == 4`；未握手时 `tx.version` 为 0，能力位 `FSX_V3_CAP_TX`、`FSX_V3_CAP_CW`、`FSX_V3_CAP_SWR_SCAN`、`FSX_V3_CAP_RADIO_CONTROL` 与 `FSX_V3_CAP_CAT_RPC` 不置位。

## 调用顺序

1. 检查 `ctx->abi_version`、`ctx->struct_size`，再检查 `tx.struct_size`、`tx.version == FSX_V3_TX_API_VERSION` 和 `FSX_V3_CAP_TX`。若调用 CW、SWR 或电台控制，还要分别检查对应能力位和函数指针。
2. 应用先完成自己的用户确认流程。示例 TXTEST 的“准备”按钮建立 3 秒确认窗口；用户在窗口内按“发射”后，应用才调用 `tx.start()`。v3 没有独立的 `tx.arm()` 函数；`tx.start()` 会令平台状态进入 `ARMED`，并启动链路请求。
3. 填写 `fsx_v3_tx_params_t` 并调用 `tx.start(&params, &token)`。成功后，使用 `tx.space()` 检查可写 PCM 数量，以 `tx.write()` 写入 16 kHz 有符号 16 位单声道样本。
4. 发射期间周期性查询状态、缓冲和故障。MAIN 心跳由平台每 400 ms 自动发送；活动租约在剩余时间到达租约的一半时由平台自动续租。应用没有单独的心跳或续租函数。
5. 结束当前音频输入时调用 `tx.end()`，让平台排空缓冲并完成拖尾。需要立即停止时调用 `tx.abort()`。
6. 用 `tx.state()` 和 `tx.fault_reason()` 检查结果。故障收尾回到 `IDLE` 后，调用 `tx.clear_fault()` 清除锁存的故障。

建议应用在调用发射前使用 `radio.set_tx_power_dw()` 设置所需发射功率，并先确认返回值成功；随后通过 `radio.get_state_ex()` 显示当前频率、模式与功率。TXTEST 示例以 10 dW（1 W）作为最低功率请求，并使用 16 kHz 采样。

## 参数和运行语义

| 字段 | 含义 |
|---|---|
| `target_utc_us` | 0 表示立即请求；非零值表示按 UTC 时间安排发射边界。 |
| `ptt_lead_ms` | 目标边界前的 PTT 提前量，单位毫秒。 |
| `hang_ms` | PCM 缓冲耗尽后的 PA 拖尾时间，单位毫秒。 |
| `max_lease_ms` | 单次租约时长，单位毫秒。传 0 时采用 30,000 ms 默认值；非零值按调用方提供时长运行并硬钳位至 `<= 30,000 ms`（`impl/fsx_tx.c`）。TXTEST 显式传入 5,000 ms。 |
| `max_swr_x100` | 驻波自动保护阈值，单位为 0.01；传 0 时采用 300（3.00）。 |

`tx.start()` 会返回状态码，并通过 `out_token` 写出启动标识。当前 TX 操作表不要求后续调用传入 token。`tx.write()` 返回接受的样本数；写入前应查看 `tx.space()`。`tx.end()` 使输入结束并进入排空/拖尾流程；`tx.abort()` 请求立即中止。

MAIN 配套固件就绪后，DISPLAY 与 MAIN 通过 9 字节 E8/F8 命令帧通信。进入 FSX 主界面且入场动画结束后，平台发送 `MODE_CTRL(1)`；运行期间每 400 ms 发送 `MODE_CTRL(2)` 心跳；退出 FSX 时发送 `MODE_CTRL(0)`。TX 租约续租由平台按半租约时点自动执行。状态帧回读挂钩使用偏移 9、32、33 的 FXP 字段并恢复校验字节；发射期间偏移 32 轮流携带实时 PO 功率表（`101..126`，映射到 `radio.get_state_ex()` 的 `po_meter_raw`/`po_meter_valid`）、实时 SWR（`0xA0..0xBF`）与设定功率（`0..100`）。

V3.0.1 另新增统一 ASCII CAT RPC 通道 `radio.cat_rpc(cmd, resp, resp_cap, timeout_ms)`（需 `FSX_V3_CAP_CAT_RPC`，bit 18）：DISPLAY 以 `FSX_OP_CAT_REQ (0x0C)` 5 字节分块发送 ASCII CAT 指令至 MAIN（不经 USB/RS-232 泄露，禁止 `PB` 语音存储发射），MAIN 将其余合法 CAT 指令无过滤直接转发给原厂 `stock_cat_dispatch()`（注意：如 `EX...;` 等设置指令可修改电台配置/EEPROM，见 `CONTRACT-V3.md` X3 节），再通过 35 字节 `0x43` 帧分块回传响应并由 DISPLAY 消费组装（不传递给原厂解析器）。

BACK 短按在默认模式（`FSX_V3_BACK_MODE_EXIT`）下设置平台的待处理退出状态；应用也可通过 `input.set_back_mode(FSX_V3_BACK_MODE_KEY)` 将短按交给应用按键环，而长按 BACK 始终保留为平台强退通道。宽限期为 200 tick（2.0 秒）。应用正常返回、关机、系统重启、SD 卡拔出和强制重启路径均调用统一的 TX/CW/SWR/Scope 停止清理。

## 状态与故障码

| 状态 | 值 | 含义 |
|---|---:|---|
| `IDLE` | 0 | 当前无音频发射租约。 |
| `ARMED` | 1 | 已接受音频发射参数，正在准备开始。 |
| `REQUESTING` | 2 | 已向 MAIN 请求 PTT/发射许可，等待状态回读。 |
| `KEYED` | 3 | 链路已进入音频发射状态，可持续供给 PCM。 |
| `HANG` | 4 | PCM 输入暂时结束，正在等待拖尾或新样本。 |
| `DRAINING` | 5 | 正在排空和停止发射。 |
| `COOLDOWN` | 6 | 停发后的冷却阶段。 |
| `FAULT` | 7 | 故障已锁存；查询 `fault_reason()` 获取原因。 |

| 故障码 | 含义 |
|---:|---|
| 1 | DMA 或键控超时。 |
| 2 | MAIN 链路失锁。 |
| 3 | SWR 超过阈值。 |
| 4 | 发射期间 MAIN 心跳/状态回读超时（1.5 秒）。 |

故障会停止当前发射并锁存。完成排空并回到 `IDLE` 后，可调用 `clear_fault()` 清除；函数指针和能力位仍需重新检查。

## 最小调用骨架

```c
static int send_pcm(const fsx_v3_ctx *k, const int16_t *pcm, uint32_t count)
{
    if (k == 0 || k->abi_version != FSX_V3_ABI_VERSION ||
        k->tx.struct_size < sizeof(k->tx) ||
        k->tx.version != FSX_V3_TX_API_VERSION ||
        (k->capabilities & FSX_V3_CAP_TX) == 0u ||
        k->tx.start == 0 || k->tx.space == 0 || k->tx.write == 0 ||
        k->tx.end == 0 || k->tx.abort == 0 || k->tx.state == 0 ||
        k->tx.fault_reason == 0)
        return FSX_V3_E_UNSUPPORTED;

    /* 应用应在此之前完成明确的 ARM/确认交互。 */
    fsx_v3_tx_params_t p = {0};
    p.max_lease_ms = 5000u;
    p.hang_ms = 250u;
    p.max_swr_x100 = 300u;
    uint32_t token = 0u;
    if (k->tx.start(&p, &token) != FSX_V3_OK)
        return FSX_V3_E_INVALID;

    uint32_t offset = 0u;
    while (offset < count && k->sys.exit_requested() == 0u) {
        uint32_t space = k->tx.space();
        if (space == 0u) {
            if (k->tx.state() == FSX_V3_TX_FAULT)
                break;
            k->time.delay_ticks(1);
            continue;
        }
        uint32_t chunk = count - offset;
        if (chunk > space) chunk = space;
        offset += k->tx.write(pcm + offset, chunk);
    }

    if (k->sys.exit_requested() != 0u || k->tx.state() == FSX_V3_TX_FAULT)
        k->tx.abort();
    else
        (void)k->tx.end();
    return k->tx.fault_reason() == FSX_V3_TX_FAULT_NONE
               ? FSX_V3_OK : FSX_V3_E_INVALID;
}
```

此骨架仅说明音频 TX 表的调用顺序。实际应用还需生成适合的 PCM、处理部分写入、观察状态直到排空，并通过 `radio` 组展示当前状态。CW 与 SWR 调用见 `apps/fsx_v3_api.h` 中的 `cw_*`、`swr_*` 函数表。
