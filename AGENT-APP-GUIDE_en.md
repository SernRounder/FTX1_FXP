[简体中文](AGENT-APP-GUIDE.md) | **English**

# FTX-1 app development guide (for AI agents and developers)

This guide is enough to write, build, and submit an FSX app from scratch. It is based on the FSX v3.1.10a source (platform version `0x0003010A`, ABI `0x0301`). The original is in [FTX1_FXP](https://github.com/SernRounder/FTX1_FXP/blob/main/AGENT-APP-GUIDE_en.md); the app market repository holds a copy.

Labels: **[source]** confirmed in the source code; **[emulated]** confirmed by running it in the emulator; **[untested]** no data from a real radio, so do not state it as fact in code or documentation.

## 1. Hard rules first

1. **Never transmit by default.** Transmit only after the user clearly confirms it in the app, with the frequency, mode, and power on screen. The transmit path has not been verified on a real radio.
2. **Do not touch hardware registers or memory addresses that this guide does not list.** Use only the interfaces in `ctx`.
3. **Every pass of the main loop does two things**: check `sys.exit_requested()`, and yield the CPU with `time.delay_ticks()`.
4. **Return within 2 seconds after the user presses BACK.** Otherwise the platform ends the app by force, and the radio shuts down or restarts.
5. **Declare only the capabilities you must have.** An app that declares a capability the radio cannot provide right now is refused at launch. For optional features, check `ctx->capabilities` at run time; no declaration is needed.
6. **There is no C standard library.** No `printf`, `malloc`, or `memcpy`. Dividing by a variable, or clearing or copying a struct, fails to link; section 3 has the fix.
7. **At most 2 files can be open at once.**
8. **Do not submit callsigns, DMR IDs, recordings, or device logs.**
9. **If you have not tested on a real radio, say so.**

## 2. Quick start

You need Python 3, Clang, and LLD.

```sh
git clone https://github.com/SernRounder/FTX1_FXP.git && cd FTX1_FXP
mkdir -p out tmp
TMPDIR="$PWD/tmp" python3 sdk/tools/build_app.py sdk/examples/RADIOPAD.c \
  --out out/RADIOPAD.ftx1app \
  --name-zh "电台控制示例" --name-en "RadioPad" \
  --summary-zh "按键旋钮调频示例" --summary-en "Keys, dials and tuning" \
  --capabilities 0x85F --min-platform 0x00030106
```

Copy the `.ftx1app` to `FTX-1/APP/` on the SD card, or install it from the [web platform](https://s.dunklive.cn/), then open it on the radio.

| Reference | Purpose |
|---|---|
| [`sdk/template/main.c`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/template/main.c) | The smallest app |
| [`sdk/examples/RADIOPAD.c`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/examples/RADIOPAD.c) | **Complete example of keys, dials, tuning, receive audio, and clean exit. Start from this one** |
| [`sdk/include/fsx_v3_api.h`](https://github.com/SernRounder/FTX1_FXP/blob/main/sdk/include/fsx_v3_api.h) | Every interface; this file is authoritative |
| [`apps/cw_skimmer/`](https://github.com/SernRounder/FTX1_FXP/tree/main/apps/cw_skimmer) | A large app |

Build options:

- Names are at most 31 bytes and summaries 47 bytes in UTF-8 (a Chinese character takes 3). Both languages are required.
- `--icon icon.png` is optional and is converted to 64×64. Without an icon, the desktop shows the first character of the name.
- `--min-platform` is the lowest version the app really needs. Use `0x00030106` unless you need something newer.
- The tool refuses to overwrite an existing output file; delete the old one first.

## 3. Build environment

The target is a single-core Cortex-A9 in Thumb mode with hardware floating point, so `float` works directly. The build uses `-Wall -Wextra -Werror`: warnings are errors.

Without a runtime library, these fail to link [source]:

| Code | Missing symbol |
|---|---|
| `a / b` or `a % b` where `b` is a variable | `__aeabi_uidiv` and similar |
| 64-bit division | `__aeabi_uldivmod` |
| `struct x s = {0};` | `__aeabi_memclr8` |
| `s1 = s2;` for larger structs | `__aeabi_memcpy8` |

To fix this, add `#include "fsx_app_rt.h"` to **one** C file. It provides these functions along with `memcpy`, `memset`, and `memmove` [emulated]. 64-bit division is slow, so keep it out of per-sample loops. A 32-bit division by a constant does not need it.

## 4. App lifecycle

```c
int app_main(const fsx_v3_ctx *k)
{
    if (k == NULL || k->abi_version != FSX_V3_ABI_VERSION || k->struct_size < sizeof(*k))
        return FSX_V3_E_INVALID;
    /* set up */
    while (!k->sys.exit_requested()) {
        /* read input -> update state -> draw -> present */
        k->time.delay_ticks(2);   /* 1 tick = 10 ms */
    }
    /* close files, stop audio, release dials, restore the BACK mode */
    return FSX_V3_OK;
}
```

- Only one app runs at a time. The platform reclaims files, tasks, and memory after it returns, but clean up yourself anyway.
- Split long work into small pieces, and yield and check for exit between them.
- The app's main function shares one 32 KiB stack with the platform. Make large arrays `static`, not local.

Return codes: `0` OK, `-1` invalid argument, `-2` unsupported, `-3` full, `-4` stale handle, `-5` out of range, `-6` timeout, `-7` I/O error, `-8` busy, `-9` too many open files.

## 5. Keys

Take events one at a time with `input.pop_key_event(&code, &type)`; it returns 0 when none are left. `type` is `0` for release, `1` for press, `2` for long press. The queue holds only 16 events and drops new ones when full, so empty it on every pass.

| Code | Key | Notes |
|---|---|---|
| `0x0300` | GM | |
| `0x0301` | SDX | **The platform uses a long press for screenshots**; apps do not receive it |
| `0x0302` | PMG | |
| `0x0303` | BAND | |
| `0x0304` | MODE | |
| `0x0305` | SPLIT | |
| `0x0306` | V/M | |
| `0x0307` | M►V | |
| `0x0308` | QMB | |
| `0x0309` | CLAR | |
| `0x030A` | BACK | Exits by default; see below |
| `0x030B` | FAST | |
| `0x030C` | DISP | |
| `0x031F` | Power/LOCK | Always handled by the platform; a long press powers off. Apps see the event but cannot block it |
| `0x0320` | SUB DIAL pressed | |
| `0x0321` | SUB DSP pressed | |
| `0x0322` | FUNC pressed | |
| `0x0323` | MAIN DSP (volume) pressed | |

The codes come from the source of the platform and of the CW and FT8 apps. The platform itself uses `0x0301`, `0x030A`, `0x031F`, and `0x0322`. Check the other names on a real radio with the Keys/Dials page of the SYSINFO app.

**While an app runs, the radio does not receive these keys**, except power. To let a key keep its stock function, use `input.set_key_passthrough(mask)`: bit n stands for code `0x0300 + n`. It covers `0x0300`–`0x031F` only, not dial presses. The app no longer receives a key that is passed through.

**The BACK key:**

- By default, a short press makes `sys.exit_requested()` true, and the app must return within 2 seconds.
- With `input.set_back_mode(FSX_V3_BACK_MODE_KEY)`, a short press becomes an ordinary key event, for example to go up one menu level. The app must then offer its own way out.
- A long press always forces an exit. **In either mode, pressing BACK first stops any transmission in progress.**

The microphone's keys (P1–P4, UP/DOWN, and so on) are handled by MAIN. The platform has no interface for them.

## 6. Dials

`input.poll_encoder(id)` returns the change since the last read and resets it to zero. The sign gives the direction.

| id | Dial | Default behavior while an app runs |
|---|---|---|
| 0 | MAIN DIAL (main tuning) | **Still tunes the radio** |
| 1 | SUB DIAL | **Still sent to the radio** |
| 2 | SUB DSP | Not sent to the radio |
| 3 | FUNC | Not sent to the radio |
| 4 | MAIN DSP (volume) | **Still changes the volume** |

- Dials 0, 1, and 4 act on both the radio and the app by default. Call `input.encoder_claim(1u << id)` to take one over.
- `encoder_claim(mask)` **replaces** the whole mask; it does not add to it. For dials 0 and 1 together, pass `0x3`. Pass `0` before exiting.
- Leave the volume dial alone, or the user cannot change the volume.
- After claiming a dial, read it once and discard the result to clear old movement.
- The desktop treats positive values as "next". A fast turn can return several steps at once, so compute `change × step size` instead of looking only at the sign.

## 7. Touch

`input.poll_touch(&x, &y)` returns 1 while the screen is touched, with pixel coordinates (800×480). It returns 0 otherwise, with both coordinates 0. Remember the previous state: 0 to 1 is a press, 1 to 0 is a release, and a release uses the last coordinates. Make buttons at least 80×44 pixels.

## 8. Reading the radio's state

Use `radio.get_live_state(&s)`. **Check the matching bit in `s.valid_mask` before using any field**; right after launch, none may be valid.

| Content | Field | Valid bit |
|---|---|---|
| Main and sub VFO frequency (Hz) | `state.main_freq_hz`, `state.sub_freq_hz` | `VALID_FREQUENCIES` |
| Active VFO | `state.active_vfo`: 0 main, 1 sub | `VALID_ACTIVE_VFO` |
| Mode | `extended.mode`, see `enum fsx_v3_radio_mode` | `VALID_MODES` |
| S-meter | `state.main_s_cal`, `sub_s_cal`, 0–180 | `VALID_S_METERS` |
| Transmitting | `state.tx_active` | `VALID_TX_STATE` |
| Power, SWR, ALC, voltage | Fields in `extended` | One bit each |

The full names of the bits start with `FSX_V31_RADIO_`. `filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, GPS, and `my_grid` are always 0 for now because they have no data source. `state.main_mode` is the stock raw value; use `extended.mode`. How often the state updates is [untested]; use `last_update_ms` to detect old data.

## 9. Changing frequency and mode

This needs `FSX_V3_CAP_RADIO_CONTROL`, which depends on the matching MAIN firmware. Treat it as optional: check at run time, and show without controlling when it is missing.

**Two ways to tune:**

- **Leave it to the radio**: do nothing. The main dial tunes as usual and the app reads the frequency. Most apps should do this.
- **Take over**: claim dial 0, compute the frequency yourself, and call `set_freq_hz`.

```c
const int32_t turn = k->input.poll_encoder(0);
if (turn != 0) {
    int64_t next = (int64_t)want_hz + (int64_t)turn * step_hz;
    if (next < 30000) next = 30000;
    if (next > 470000000) next = 470000000;
    want_hz = (uint32_t)next;
    k->radio.set_freq_hz(vfo, want_hz);   /* vfo: 0 main, 1 sub */
}
```

- **A result of 0 means only that the command was queued**, not that the radio changed. Display your own target first, then compare it with the frequency read back. `RADIOPAD.c` shows the full method.
- Send at most one command per pass, and only when the frequency changes. The queue holds 32 commands and drops the oldest when full.
- The platform only caps the value at 999,999,999 Hz and does not check that it is legal. The CAT documentation gives 30 kHz–470 MHz.
- Do not change frequency while transmitting.

| Interface | Notes |
|---|---|
| `set_mode(vfo, mode)` | Takes values from `enum fsx_v3_radio_mode` |
| `set_filter_hz(hz)` | Acts on the active VFO. CW picks the nearest width; other modes use 150 Hz steps |
| `set_tx_power_dw(dw)` | In 0.1 W, rounded to whole watts. Up to 10 W on the radio alone, 100 W with an SPA-1 |
| `set_split_hz(on, tx_hz)` | Turning it on makes the sub VFO the transmit frequency |

For other settings use CAT: `radio.cat_rpc(cmd, resp, cap, timeout_ms)`, which needs `FSX_V3_CAP_CAT_RPC`. A command ends with `;` and is at most 55 bytes; a response is at most 60 bytes. On success it returns the response length. Pass `NULL` for `resp` if you do not need one. For example, `"SQ0;"` reads squelch, `"AG0;"` reads volume, and `"MG;"` reads microphone gain. **CAT can change radio settings, and commands such as `TX` and `KY` transmit**, so use only commands whose effects you know.

## 10. Sound: speaker, microphone, and receive audio

| What you want | Possible? |
|---|---|
| Received audio from the speaker | The radio plays it as usual; the app does nothing |
| Getting the received audio | Yes; see below |
| Beeps | `input.beep(1)` click, `2` confirm, `3` error. Needs the matching MAIN firmware; it returns an error otherwise, which you can ignore |
| Changing the volume | The volume dial works as usual, or use CAT `AG` |
| **Playing the app's own sound through the speaker** | **No**, there is no interface for it |
| **Reading the microphone** | **No**, there is no interface for it. `rx_read` returns received audio, not the microphone |
| Changing microphone gain | CAT `MG` |

If you need something that is not possible, [open an issue](https://github.com/SernRounder/FTX1_FXP/issues/new/choose). Do not access the hardware yourself.

**Receive audio** needs `FSX_V3_CAP_AUDIO_RING`. It is 16-bit signed mono with a native rate of 16 kHz.

```c
k->audio.set_sample_rate(16000u);        /* 8000, 12000 or 16000 only */
k->audio.rx_ring_enable(1u);
uint32_t n;
while ((n = k->audio.rx_read(pcm, 800u, NULL, NULL)) != 0u)
    process(pcm, n);                     /* n may be less than requested */
k->audio.rx_ring_enable(0u);             /* turn off before exiting */
```

- The buffer has 8 blocks of up to 2000 samples each, about 1 second at most at 16 kHz. Samples are lost if you fall behind; `stream_info()` reports how many.
- This audio has already been demodulated and filtered by the radio. It is not IQ or discriminator output.
- What it contains during transmit is [untested].

## 11. PTT and transmitting

**The physical PTT** (microphone or external) is handled directly by MAIN. An app cannot block it and gets no key event; it can only see `state.tx_active`. Stop changing frequency while it is set.

**Transmitting audio from an app** needs `FSX_V3_CAP_TX`. There is no separate "press PTT" call; `tx.start()` keys the radio:

1. The user confirms on screen. Check that `tx.version == FSX_V3_TX_API_VERSION` and `tx.available()` returns 1.
2. Set the power with `set_tx_power_dw()`.
3. Call `tx.start(&params, &token)` with `max_lease_ms` (30 seconds at most) and `max_swr_x100` (300 means 3.0).
4. Wait for `tx.state()` to become `KEYED`. Until then `tx.space()` is 0 and nothing can be written. **Give this wait a timeout**, and check for `FAULT` and exit requests.
5. Call `tx.write()` in pieces no larger than `tx.space()`. The buffer holds about 0.4 seconds. If it runs dry, the hang time starts and the transmission ends.
6. End normally with `tx.end()`, or stop at once with `tx.abort()`.
7. After a fault, wait for `IDLE` and then call `tx.clear_fault()`.

For CW, use `tx.cw_send_text(text, wpm)` (up to 44 characters at a time, 4–60 WPM) or `tx.cw_key(down, wpm)`; stop with `tx.cw_abort()`. If you use `cw_key`, make sure every way out of the app releases the key. Details are in the [transmit API](https://github.com/SernRounder/FTX1_FXP/blob/main/docs/TX-API_en.md).

> The transmit path is [untested]. Use a dummy load, start at the lowest power, and follow your local regulations.

## 12. Display

The screen is 800×480 in RGB565.

```c
uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();   /* once, at start */
k->gfx.fill_rect(fb, 0, 0, 800, 480, 0x0843);
k->gfx.draw_text_aa(fb, 40, 40, "Hello", 0xFFFF, 1);
k->gfx.present(0, 480);                                       /* show it */
```

- Text sizes: `0` is 14 px, `1` is 18 px, and `2` is 42 px (enlarged from 14 px, good for large numbers). 14 px is small on this screen; use 18 px or more for body text.
- `measure_text_aa()` returns the text width, for centering and shortening.
- `present(y, h)` can update just a band, which costs less.
- `fill_circle_aa` takes its center and radius multiplied by 256.
- **The canvas is available only when code plus static data is at most 18,432 bytes**; otherwise `canvas_acquire()` returns null. A larger app gets the address from `gfx.backbuffer()` on every frame, fills the whole screen, and calls `present(0, 480)`. Get the address again for the next frame, because the pages swap.
- Choose interface text with `sys.lang()`: `FSX_V3_LANG_ZH` or `FSX_V3_LANG_EN`.

## 13. Memory

Apps always load at `0x607E8B40`. **Code, data, and static variables together are limited to 786,432 bytes**; going over is a link error. Static variables start at 0.

Small apps can simply use `static` arrays. When that is not enough, use the regions below. This is what `mem.regions()` returned for a tiny app [emulated]:

| Address range | Bytes | Cached | Use |
|---|---:|---|---|
| End of the app – `0x607ED340` | About 18,000 | Yes | The app's own headroom; cannot be leased |
| `0x607ED340`–`0x608A8B40` | 768,000 | Yes | The canvas. Do not use it for anything else once acquired |
| `0x608F278C`–`0x60904780` | 73,716 | Yes | **Can be leased; good for heavy computation** |
| `0x609ECF80`–`0x609FFFF0` | 77,936 | Yes | **Can be leased; good for heavy computation** |
| `0x600BB800`–`0x60177000` | 768,000 | No | Can be leased; good for recordings and large tables |
| `0x602EE000`–`0x603A9800` | 768,000 | No | Can be leased; good for recordings and large tables |
| `0x6017E080`–`0x60217000` | 626,560 | No | Can be leased. Audio DMA follows it and must not be touched |
| From `0x60000000` or `0x60232800` | 768,000 | No | A display back page; a lease may be refused |

**Addresses and sizes change with the platform version and the app's size. Do not hard-code them.** Query and lease at run time:

```c
fsx_v3_mem_region_t r[12];
fsx_v3_mem_lease_t lease;
uint32_t n = k->mem.regions(r, 12u);
for (uint32_t i = 0u; i < n; ++i) {
    if ((r[i].flags & FSX_V3_MEM_CACHEABLE) && !(r[i].flags & FSX_V3_MEM_CODE) &&
        k->mem.lease(i, 65536u, 8u, &lease) == FSX_V3_OK)
        break;      /* use lease.base; k->mem.release(lease.token) when done */
}
```

- Leased memory holds random content; clear it before use.
- At most 16 leases at once, with alignment up to 4096.
- `mem.pool_alloc()` is simpler, but its blocks cannot be freed one by one, **and it does not know what `lease` has already taken**. Use only one of them. If you must mix them, finish every `pool_alloc` before the first `lease`.
- Uncached memory is very slow byte by byte; use it for block copies.

**Never use**: the runtime module at `0x60904780`–`0x6091C780`, the platform stack at `0x6091C780`–`0x60924780`, audio and spectrum DMA at `0x60217000`–`0x60232700`, or any other address not in the table. Damaging these can crash the radio and may even affect its settings.

## 14. Files

- Relative paths start at `FTX-1/APP/`. Keep data in your own directory, for example `DATA/MYAPP/SCORE.BIN`. Call `fs.mkdir()` for `DATA` first and then for `DATA/MYAPP`.
- Only the `FTX-1` directory on the SD card is accessible. **The platform does not stop an app from changing system files**, so leave `UI/`, `SWAP.BIN`, `FSX.LOG`, and other apps alone.
- Modes are `"rb"`, `"wb"`, `"ab"`, and `"r+b"`. `open()` returns 0 on failure; `sys.fs_last_error()` gives the reason.
- For `read()` and `write()`, check both the return code and the byte count.
- SD card access can block for a while. Read and write a few KB at a time, and do not write large files in the middle of key or audio handling.
- The platform cannot report free space. Recording apps must limit their own file sizes.

## 15. Tasks, time, and spectrum

- **Tasks** need `FSX_V3_CAP_RTOS_TASKS`. Up to 4 tasks, priority 4–8, with a stack of at least 2048 bytes in multiples of 8 that stays valid until the task ends. Before exiting, call `task_request_stop()` and then `task_wait()`. Most apps do not need tasks.
- **Time**: `utc.now_ms()` and `utc.now_us()` measure time. `utc.get_utc_sync()` returns UTC; check `locked` first. `time.rtc_bcd()` is not implemented, so do not use it.
- **RF spectrum** needs `FSX_V3_CAP_SCOPE`. After `scope.rx_enable(1)`, `scope.rx_read()` returns frames of 800 points with the center near point 400. The frame rate and the bandwidth covered are [untested].

## 16. Capabilities

`--capabilities` is the sum of these values. A small receive-only app usually needs `0x85F`.

| Value | Name | Content |
|---:|---|---|
| `0x1` | GFX | Display |
| `0x2` | FS | Files |
| `0x4` | INPUT | Keys, touch, dials |
| `0x8` | TIME | Time |
| `0x10` | MEM | Memory |
| `0x20` | RTOS_TASKS | Tasks |
| `0x40` | SYS | System, exit |
| `0x80` | SCREENSHOT | Screenshots |
| `0x100` | ENCODER_EXCLUSIVE | Taking over dials |
| `0x400` | AUDIO | One-shot recording |
| `0x800` | RADIO_READ | Reading the radio's state |
| `0x1000` | RADIO_CONTROL | Changing frequency, mode, power |
| `0x2000` | TX | Audio transmit |
| `0x4000` | CW | CW transmit |
| `0x8000` | SWR_SCAN | SWR sweep (transmits) |
| `0x10000` | AUDIO_RING | Continuous receive audio |
| `0x20000` | SCOPE | RF spectrum |
| `0x40000` | CAT_RPC | CAT commands |
| `0x80000` | RTOS_SYNC | Semaphores and events |
| `0x100000` | USB_TRANSPORT | USB channel |

`0x1000`, `0x2000`, `0x4000`, `0x8000`, and `0x40000` depend on the link to MAIN. An app that declares them cannot start while the link is down. Unless the app is useless without the feature, do not declare it; check at run time instead:

```c
if (k->capabilities & FSX_V3_CAP_RADIO_CONTROL) { /* show the tuning controls */ }
```

Mention optional capabilities that you use but do not declare in the app's description.

## 17. Before you submit

- [ ] It builds without warnings; you have looked at both languages, and no text runs off the screen.
- [ ] A short press of BACK exits within 2 seconds; opening and closing the app 10 times works.
- [ ] On exit it releases the dials, restores the BACK mode, and closes audio and files.
- [ ] It does not hang without an SD card, radio data, or optional capabilities.
- [ ] The main and volume dials behave as intended.
- [ ] If it can transmit: it does not do so by default, every way out stops the transmission, and it was tested into a dummy load.
- [ ] It states the platform version it was tested on, or is marked `untested`.

If something goes wrong, read `FTX-1/APP/FSX.LOG` on the SD card. When an app is refused at launch, the reason is written there and shown at the bottom of the desktop.

## 18. Submitting to the app market

Submit to [FTX1_FXP-apps](https://github.com/iCassius/FTX1_FXP-apps). Its [contributing guide](https://github.com/iCassius/FTX1_FXP-apps/blob/main/CONTRIBUTING_en.md) has the final word:

1. Fork the repository and create `apps/<id>/app.json` and `package.lock.json`, following `apps/bricks/`.
2. Put the package at `incoming/<id>/<NAME>.ftx1app`, using uppercase letters, digits, `_`, or `-` in the name.
3. The Chinese and English names and summaries and `minPlatformVersion` in `app.json` must match the build options exactly. `minPlatformVersion` is decimal: `0x00030106` is `196870`.
4. Fill in `sizeBytes` and `sha256` from the actual file. `sourceUrl` points to public source code.
5. Run `python3 -m unittest discover -s tests -p 'test_*.py'`, then open a pull request that states what the app does, whether it transmits, and the results from a real radio.

## 19. Advice for agents

- Read `RADIOPAD.c` and `fsx_v3_api.h` before you start. If this guide and the header disagree, trust the header and open an issue about it.
- Start from the example and build after each feature you add.
- Do not guess interfaces, key codes, or addresses. If you cannot find one, tell the user or request it in an issue.
- Do not remove checks, silence warnings, or declare extra capabilities just to make a build pass.
- When you hand over, list what you did, how to build it, what you tested, and what has not been verified on a real radio.
