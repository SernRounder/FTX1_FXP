# FSX v3 Controlled Transmit API

Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using this document.

This document describes the v3 TX and CAT RPC APIs in `apps/fsx_v3_api.h` (ABI `0x0301`). The interface is available when its capability bits and the MAIN E8/F8 link handshake are active. The `tx` table version is `FSX_V3_TX_API_VERSION == 4`. Before handshake, `tx.version` is 0 and `FSX_V3_CAP_TX`, `FSX_V3_CAP_CW`, `FSX_V3_CAP_SWR_SCAN`, `FSX_V3_CAP_RADIO_CONTROL`, and `FSX_V3_CAP_CAT_RPC` are clear.

## Call sequence

1. Check `ctx->abi_version` and `ctx->struct_size`, then check `tx.struct_size`, `tx.version == FSX_V3_TX_API_VERSION`, and `FSX_V3_CAP_TX`. Also check the matching capability and function pointer before using CW, SWR, or radio controls.
2. Complete the app's user-confirmation flow. TXTEST's ARM button opens a three-second confirmation window; after the user presses TRANSMIT within that window, the app calls `tx.start()`. v3 has no separate `tx.arm()` function. `tx.start()` moves the platform state to `ARMED` and starts the link request.
3. Fill `fsx_v3_tx_params_t` and call `tx.start(&params, &token)`. After success, check the writable PCM count with `tx.space()` and write signed 16-bit mono samples at 16 kHz with `tx.write()`.
4. During transmit, periodically query state, buffer space, and faults. The platform sends the MAIN heartbeat automatically every 400 ms and automatically renews an active lease when half of its duration remains. The app has no separate heartbeat or renewal function.
5. When audio input is complete, call `tx.end()` so the platform drains the buffer and completes the hang interval. Call `tx.abort()` for an immediate stop request.
6. Check the result with `tx.state()` and `tx.fault_reason()`. After fault handling returns to `IDLE`, call `tx.clear_fault()` to clear the latched fault.

Before transmitting, an app can use `radio.set_tx_power_dw()` to set the requested transmit power and check that it succeeded, then display the current frequency, mode, and power with `radio.get_state_ex()`. TXTEST uses 10 dW (1 W) as its minimum-power request and uses a 16 kHz sample rate.

## Parameters and runtime semantics

| Field | Meaning |
|---|---|
| `target_utc_us` | 0 requests immediate transmit; a nonzero value schedules the transmit boundary at a UTC time. |
| `ptt_lead_ms` | PTT lead time before the requested boundary, in milliseconds. |
| `hang_ms` | PA hang interval after the PCM buffer empties, in milliseconds. |
| `max_lease_ms` | Duration of one lease, in milliseconds. A value of 0 defaults to 30,000 ms; a nonzero value is clamped hard to `<= 30,000 ms` (`impl/fsx_tx.c`). TXTEST explicitly supplies 5,000 ms. |
| `max_swr_x100` | Automatic SWR-protection threshold in hundredths; 0 selects the default value of 300 (3.00). |

`tx.start()` returns a status and writes a start identifier through `out_token`. The current TX operation table does not require later calls to pass that token. `tx.write()` returns the number of accepted samples; check `tx.space()` before writing. `tx.end()` ends input and starts the drain/hang sequence; `tx.abort()` requests an immediate abort.

When the paired MAIN firmware is ready, DISPLAY and MAIN communicate using nine-byte E8/F8 command frames. After FSX enters its main screen and the intro animation ends, the platform sends `MODE_CTRL(1)`. It sends a `MODE_CTRL(2)` heartbeat every 400 ms while running and sends `MODE_CTRL(0)` when FSX exits. Lease renewal is handled automatically by the platform at the half-lease point. The state-frame hook reads the FXP fields at offsets 9, 32, and 33 and restores the checksum byte; during TX, offset 32 multiplexes live PO meter (`101..126`, mapped to `po_meter_raw`/`po_meter_valid`), live SWR (`0xA0..0xBF`), and target power (`0..100`).

V3.0.1 also adds the unified ASCII CAT RPC channel `radio.cat_rpc(cmd, resp, resp_cap, timeout_ms)` (requiring `FSX_V3_CAP_CAT_RPC`, bit 18): DISPLAY chunks ASCII CAT commands in `FSX_OP_CAT_REQ (0x0C)` frames to MAIN (keeping replies internal without USB/RS-232 leakage and blocking voice-memory TX `PB`). MAIN forwards all other valid ASCII CAT commands directly to stock `stock_cat_dispatch()` without platform filtering (note: configuration CAT commands such as `EX...;` can alter radio settings/EEPROM; see X3 in `CONTRACT-V3_en.md`) and returns chunked 35-byte `0x43` responses.

In default mode (`FSX_V3_BACK_MODE_EXIT`), short BACK sets the pending-exit state; apps can call `input.set_back_mode(FSX_V3_BACK_MODE_KEY)` to route short BACK to the key ring while long BACK stays reserved for forced exit, with a **200-tick (2.0 s)** grace period. Normal app return, shutdown, system reboot, SD-card removal, and forced reboot paths invoke unified TX/CW/SWR/Scope cleanup.

## States and fault codes

| State | Value | Meaning |
|---|---:|---|
| `IDLE` | 0 | No active audio-transmit lease. |
| `ARMED` | 1 | Audio-transmit parameters were accepted; start is being prepared. |
| `REQUESTING` | 2 | PTT/transmit permission was requested from MAIN; awaiting state readback. |
| `KEYED` | 3 | The link entered audio transmit and PCM can be supplied. |
| `HANG` | 4 | PCM input ended temporarily; waiting for hang expiry or more samples. |
| `DRAINING` | 5 | The stream is being drained and transmit is stopping. |
| `COOLDOWN` | 6 | Cooldown interval after transmit stops. |
| `FAULT` | 7 | A fault is latched; query `fault_reason()` for the reason. |

| Fault code | Meaning |
|---:|---|
| 1 | DMA or keying timeout. |
| 2 | MAIN link lost lock. |
| 3 | SWR above the threshold. |
| 4 | MAIN heartbeat/state-readback timeout during transmit (1.5 seconds). |

A fault stops the active transmit and remains latched. After draining returns to `IDLE`, call `clear_fault()` to clear it; check the function pointer and capability bit again before reuse.

## Minimal call skeleton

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

    /* Complete an explicit app-level ARM/confirmation step first. */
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

This skeleton shows the audio TX call order. An app still needs to generate suitable PCM, handle partial writes, observe state until drain completes, and present the current radio state through the `radio` group. CW and SWR calls are the `cw_*` and `swr_*` entries in `apps/fsx_v3_api.h`.
