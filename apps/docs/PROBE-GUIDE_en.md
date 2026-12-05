# PROBE Hardware-Use Guide

## Files and preparation

This package delivers the bilingual FXV3 diagnostic app `PROBE.ftx1app`. The firmware must have a matching `FSX.ftx1sys` v3 runtime. The v1 FXA1 app has been removed; the desktop rejects legacy files and displays “v1 apps are no longer supported”. Copy `out/apps/PROBE.ftx1app` to `I:\FTX-1\APP\PROBE.ftx1app`. First create the log directory `I:\FTX-1\APP\PROBE\`. The probe does not need to transmit and will not transmit; all RF operations are receive-only.

After starting a compatible FSX build, launch “Capability Probe / PROBE” from the app list. Turn the MAIN dial to move, tap or press SDX to run, and press BACK to return. The bottom bar shows the current summary; the completion screen shows the save status. Each run creates a pair of files with an 8.3 filename:

- `I:\FTX-1\APP\PROBE\P0001.CSV`
- `I:\FTX-1\APP\PROBE\P0001.TXT`

The next sequence number is one greater than the highest number in any `P####.CSV` or `P####.TXT` file in the directory. For example, if `P0007.TXT` and `P0042.CSV` exist, the next run uses `P0043.CSV` and `P0043.TXT`. No new files are created after 9999, and existing files are never overwritten. The probe accumulates up to 192 KiB of CSV and 4 KiB of TXT in BSS. At the end of each measurement phase, it opens one file with `wb`, rewrites the complete buffer, closes it, then processes the other file. TXT reserves space for the final summary and truncation notice. If either buffer fills, the probe stops appending records and notes in TXT whether CSV or TXT was truncated. CSV stores event details; TXT stores the run summary. After the run, exit FSX normally and return both files with the same sequence number; do not send only a screenshot. If you do not see “SD files saved” or the Chinese save-complete message, first check that the SD card is mounted, the directory exists, and the card is writable.

## Suggested procedure and duration

Start with “Run all safe probes”. It collects cache descriptors, bandwidth for approved regions, memory-candidate sentinels, DSP, and audio information. It does not include the dangerous write-back mapping or NORTi stress tests. The total time depends on the approved memory regions and CPU. The memory-activity item includes an app-pool sentinel phase of about 10 seconds and six operation phases of about 10 seconds each, so expect at least about one minute; the complete safe run usually takes several minutes.

During the memory phase, follow the on-screen prompts in order:

1. Listen with RX quiet.
2. Receive a valid signal.
3. Turn the MAIN and SUB dials.
4. Press keys and touch the screen.
5. Change receive frequency or mode to increase MAIN communications.
6. Let the probe start AUDIOCAP and receive audio in RX; the capture ends after 48,000 samples or about 10 seconds at most.

During each phase, perform only the prompted receive-side operation; do not press PTT. The screen polls once per second. For pages in a writable lease explicitly granted by FSX, it checks sentinels at four addresses; for candidate pages without write permission, it samples only the first and last words of each page. The probe keeps an initial snapshot of its sentinel-metadata table and checks it with CRC. If metadata changes, the `sentinel_metadata_corrupt` CSV row reports the address and byte range of PROBE's own metadata buffer; the event phase and counts are also recorded. `sentinel_changed`, `readonly_changed`, MAIN counters, audio overruns, and canary state in the logs include a phase name. No observed change means only that no write was seen during this test interval; it does not prove that the region is permanently unused. At normal completion, the probe restores each of the four words only if it still matches the original sentinel, and FSX restores SWAP on exit.

Other safe menu items can be run individually:

- **Memory use and sentinels:** Records candidate/owned status for FB0–FB4, B0, each B1 region, A tail, FXP EXTRA/MAIN, audio-DMA candidates, and app_pool. GR2 display regions in FB0/FB3 and FXP DMA `[0x60217000,0x60232800)` are never written. FXP EXTRA/MAIN are aliases overlapping FB1/FB2 and are not written a second time.
- **Memory bandwidth:** Measures memset, sequential read, random read, and memcpy (when a second granted block is available) in writable regions actually granted by FSX `mem_regions`. Block sizes are 4 KiB, 64 KiB, and 768,000 B; each result is the median of three runs. If RTC is available, its 3-second second-counter interval is used to cross-check measured PMCCNTR frequency; otherwise the fallback is 5,879,110 Hz. Items without permission or enough memory are marked `skip`.
- **Cache/MMU descriptors:** Reads TTBR0, L1 descriptors for `0x600`/`0x601`/`0x602`, and FPSID/MVFR registers only; it does not modify mappings.
- **Floating-point and DSP performance:** Records scalar float/double, NEON, complex multiply, float FFTs of 256–8192 points, FIRs with 32/64/128 taps, software-approximation math functions, and Viterbi/Golay/bit-operation proxies and Q15 FFT. FT8 frame rate and CW bandwidth are rough estimates from FFT/FIR throughput, not throughput measurements of a complete protocol decoder.
- **Audio sample rate and DMA:** Uses FSX AUDIOCAP to capture into the probe's B0 buffer and calculate the observed sample rate. The API path is documented as 16 kHz mono. TXT also records the first and last raw audio frame headers. FXP DMA candidate addresses are reported read-only because the ABI does not expose the actual hardware DMA address.

## Dangerous items

- **Danger: FB1 write-back mapping.** Do not run by default. It requires two explicit touch/long-press confirmations. The item temporarily remaps the full 1 MiB region at `0x60100000` as WB, masks interrupts, and writes/measures only the 64 KiB FB1 buffer granted by FSX. It then restores the original L1 descriptor and synchronizes the TLB. If the operation fails, display or cache state may be unstable; a watchdog reboot or long BACK press may be needed. Skip this unless cache-performance verification is specifically required.
- **Danger: NORTi threads/semaphores.** Do not run by default. It attempts to create at most 16 cooperative tasks and measures stack high-water marks, semaphore round trips, UI/key response at priorities 4–8, and event flags. All tasks receive a cooperative stop request. There is no verified `ter_tsk` or task-delete entry point, and the probe does not test forcibly killing a task that holds a semaphore. Afterward, task TCBs and event flags may still occupy slots; a radio reboot is recommended to reclaim them. Semaphores are deleted. Confirm that a reboot can be scheduled before running this item.

## Return files and interpretation

Return the `.CSV` and `.TXT` files with the same test sequence number, and include the radio/firmware version, language, menu items run, whether the receive, dial, touch, MAIN, and AUDIOCAP actions were completed, whether any canary failure occurred, and whether any dangerous item was run. Do not interpret “no sentinel change observed” as proof that a region can be permanently allocated. Do not interpret the largest contiguous app_pool allocation as the total free capacity.

This package has undergone source/byte static audits and partial offline Unicorn validation. Actual memory layout, task limits, PMCCNTR/cache behavior, and the physical audio path still require HIL results on compatible equipment. This directory does not deliver firmware SFL files and does not include flashing instructions.
