# FSX v3 Pitfalls

Evidence scope: the current v3.1.5c DISPLAY V0110 source, release notes, and maintainer offline analysis. Historical claims retain A / I / needs-HIL grades; items without public source or device verification are marked as maintainer analysis or unconfirmed. Current display bands and HIL status are in `RELEASE-NOTES_en.md:2-4,8-11`.

## Display, memory, and runtime

### Cache inconsistency can hang cold code

- **Symptom:** v3.1.3 hung after loading cold-region code; simulation did not expose the failure.
- **Root cause:** Cache clean and instruction-cache invalidation were incomplete or incorrectly ordered after the cold code was written. The simulator did not cover the device's I-cache / D-cache behavior.
- **Fixed in:** Maintainer historical notes report a v3.1.3a fix; current cache-maintenance ordering is covered by source and regression tests.
- **Regression test:** `test_fsx_r9.py` checks cold-code writes, D-cache clean, I-cache invalidate, and first instruction fetch. A mutation removing maintenance calls should fail.
- **Rule:** Before executing newly written code, verify the sequence “write → D-cache clean → I-cache invalidate → DSB/ISB → first execution.” A passing simulation does not establish device cache behavior.
- **Evidence:** `impl/test_fsx_r9.py:623-667,916-932`; the historical fix version is a maintainer record (A/I).

### Spectrum history becomes a black band

- **Symptom:** After lean exit in v3.1.3a, spectrum / waterfall history is black or appears gradually over subsequent frames.
- **Root cause:** History stored in B2 does not mean the OEM redraws the complete image into GR1. `0x60427738` / `0x604276B0` update incrementally. DUMP simulation fell from 144,724 non-zero pixels to 1,202 after four frames.
- **Fixed in:** v3.1.3b falls back to full SWAP in spectrum mode. v3.1.5c saves the 275-row GR1 history band at `y=146..420`. The 2026-12-10 on-radio test included spectrum and waterfall history. Evidence: `RELEASE-NOTES_en.md:2-4,8-11`.
- **Regression test:** Test spectrum on/off, 3DSS, and waterfall on stock and v17 separately. Compare all `y=215..420` rows in both GR1 pages. Test save/restore mutations, not just the presence of pixels after four frames.
- **Rule:** Do not equate a cached data source with a redrawable display history. Prove the exit path for each mode.
- **Evidence:** Maintainer offline DUMP simulation (A/I); incremental update code is in `impl/fsx.c:83-90,3941-3963` and `RELEASE-NOTES_en.md:2-4`.

### Spectrum grid disappears

- **Symptom:** The FB2 spectrum grid disappears after lean exit.
- **Root cause:** The grid is static GR0 / FB2 content. After clearing the framebuffer, the ordinary OEM first frame cannot be relied on to redraw it.
- **Fixed in:** v3.1.5b uses mask `0x303` to add an FB2 save band for `y=215..420`. The earlier claim that the OEM redraws the grid on exit was corrected by later DUMP evidence.
- **Regression test:** Test dynamic GR1 history and the static FB2 grid separately. Mutations that omit a band, shift its address, skip its save, or remove cache cleaning must fail. See `impl/fsx.c:3928-3959,4230-4249` and `impl/mutation_checks.py:298-308`.
- **Rule:** Verify dynamic GR1 history and static FB2 grid independently; do not compare only the composited layers or the grid during normal mode operation.
- **Evidence:** Current band writes are in `impl/fsx.c:3928-3959,4230-4249`; the earlier redraw claim was corrected by maintainer offline dump analysis (A/I). Current status is in `RELEASE-NOTES_en.md:2-4,8-11`.

### ATT / IPO / DNF / AGC panel disappears

- **Symptom:** The four upper-left function panels disappear after exiting the platform in v3.1.5b.
- **Root cause:** The panel is on GR1 at approximately `x=0..440, y=146..214`; the current GR1 save band starts at y=215. Its OEM draw function and dirty flag have not been identified.
- **Fixed in:** v3.1.5c extends the GR1 exit-save band to `y=146..420`, covering panel pixels without relying on OEM redraw. The 2026-12-10 on-radio test included the ATT / IPO / DNF / AGC panel and filter window.
- **Regression test:** Maintainer offline regressions cover plain-lean panel-band preservation, legacy scope/grid-header compatibility, band addressing, and cache cleaning. Public implementation and mutation checks are `impl/fsx.c:83-90,3941-3963` and `impl/mutation_checks.py:298-308`.
- **Rule:** No panel-specific redraw flag has been identified. Preserve GR1 row-band save and restore instead of relying on a redraw request that does not exist. Regress plain lean, scope lean, and on-radio exit output when changing this path.
- **Evidence:** `RELEASE-NOTES_en.md:2-4,8-11`; `impl/fsx.c:83-90,3941-3963`; `impl/mutation_checks.py:298-308`. The maintainer HIL check on 2026-12-10 included the panel and filter window.

### FB1 secondary icon cache flickers during paging

- **Symptom:** Desktop icons appear one at a time while paging, or an old cached image briefly appears.
- **Root cause:** Cold-page icons were read and presented one by one. Reusing FB1 before SWAP completed could also contaminate the image that still needed saving.
- **Fixed in:** The current desktop-cache path fills the page before one present and gates reuse on I/O idle and `swap_ready`. Source: `impl/fsx_shell.c:571-577,1195-1206`. Historical device feedback is a maintainer record and was not repeated in this task.
- **Regression test:** Cover first frame, pending SWAP, background I/O, and page changes. Verify that the invisible-cache phase does not write the current FB1 front page.
- **Rule:** Reuse the FB1 secondary cache only when the desktop is visible, no app is running, I/O is idle, and SWAP is ready.
- **Evidence:** Current cache gates are in `impl/fsx_shell.c:571-577,1195-1206`; no new device test was run for this task.

### Translucent top-bar layers accumulate

- **Symptom:** Partial refreshes accumulate top-bar tint or leave old text behind.
- **Root cause:** A translucent strip was repeatedly drawn over its previous background without restoring the dirty area first.
- **Fixed in:** v3.1.4b restores the `y=0..77` background before drawing.
- **Regression test:** `test_105` checks repeated refresh, background restoration, and pixels outside the strip; the report records zero difference.
- **Rule:** Restore the background before redrawing translucent content, and verify pixels outside the dirty region remain unchanged.
- **Evidence:** Background restoration is covered by `impl/test_fsx_r9.py:6499-6568`; historical fix details are maintainer offline notes (A/I).

### App exit deadline and long-press BACK

- **Symptom:** After short BACK, an app must exit in about 2 s. If the platform heartbeat does not advance during a long press, recovery restarts the radio.
- **Root cause:** The exit grace is 200 ticks at 100 Hz. A blocking long task that does not yield delays heartbeat and exit handling.
- **Fixed in:** The v3.1.5 snapshot has the 2 s grace and hard-hang check. The first version introducing the deadline and the maximum latency for long SD reads are unconfirmed.
- **Regression test:** Existing tests cover BACK exit, forced re-entry, and blocked-task wakeup. Add long SD-read / long-compute cases that verify bounded yielding and exit time.
- **Rule:** Split long operations into bounded batches and yield or return to the main loop between them. Complete cleanup and stop workers within the grace period; do not rely on long-press events continuing to run.
- **Evidence:** maintainer offline analysis (DUMP simulation, A/I); `impl/fsx.c:178,829-856,2053-2057,4441-4450`; `impl/fsx_v3_module.c:1363-1369`; maintainer offline analysis (DUMP simulation, A/I).

### Simulation does not model display-controller DRAM reads

- **Historical symptom:** An earlier maintainer offline simulation did not catch the missing FB2 row-band cache clean after writeback (I).
- **Root cause:** The simulator does not model the display controller fetching pixels from DRAM. Correct CPU-side readback does not prove that VDC sees updated pixels.
- **Fixed in:** v3.1.5c performs cache cleaning after GR1 and FB2 row-band writes. Current formal mutations cover removal of both clean operations. Evidence: `impl/fsx.c:3941-3963`; `impl/mutation_checks.py:298-308`.
- **Regression test:** Assert that clean address and length cover every saved region. Mutations removing GR1 and FB2 row-band cleaning must both fail their target assertions, followed by an HIL image check. Implementation: `impl/mutation_checks.py:298-308`.
- **Rule:** Simulation cannot replace a cache-visibility test. Verify cache maintenance and device output for GR1 and FB2 separately.
- **Evidence:** The historical simulation gap is recorded in maintainer offline analysis (DUMP simulation, A/I). Current row-band writes and HIL status are in `RELEASE-NOTES_en.md:2-4` and `impl/fsx.c:3941-3963`; cache-clean mutations are in `impl/mutation_checks.py:298-308`.

## Build, resources, and release

### FAT supports at most 2 simultaneous open files

- **Symptom:** An app reaches the platform file-handle quota when opening two files; the font file also consumes filesystem resources.
- **Root cause:** The filesystem interface allows at most 2 concurrent open files. Before the second app file opens, the platform temporarily suspends the font file and restores it on exit.
- **Fixed in:** The v3.1.5 runtime has the suspend / restore path; the limit is not an app-configurable parameter.
- **Regression test:** Cover two handles, font pre-read, the second open, and exit cleanup. Confirm predictable failure for a third concurrent file.
- **Rule:** Design around no more than 2 open files; open briefly and close promptly. Do not bypass platform handle management.
- **Evidence:** Current font-handle suspension is in `impl/fsx_v3_module.c:545-555`; tests are in `impl/test_fsx_r9.py:475-482,6167,6256`; the API contract states the two-file quota in `docs/CONTRACT-V3_en.md:76-81`.

### The 448,248 B kernel heap is not extra app budget

- **Symptom:** A maintainer offline memory-pool experiment was followed by an OEM allocation failure; another record notes a failed `53,392` B task-stack allocation.
- **Root cause:** In one display dump stopped at the SD menu, the NORTi main-heap chain at `0x607C05F0` had one free block of `448,248` B starting at `0x60752908`. Another offline record shows availability falling from `448,311` B to `55,055` B. Pool allocation and lower availability were observed, but the freeze mechanism remains unresolved (A/I).
- **Fixed in:** Maintainers proposed a smaller session-private pool and minimum reserve; no public validation evidence is available.
- **Regression test:** Model the maintainer-recorded cold-start heap state. Verify OEM stack allocation, reject pool creation when the heap is insufficient, and check object cleanup after repeated entry / exit.
- **Rule:** Do not treat `448,248` B as extra budget or a fixed heap limit. Measure the largest free block before allocation, reserve space for OEM allocations, and record allocator, runtime state, and high-water usage.
- **Evidence:** Maintainer offline heap measurements (A/I); the final freeze mechanism remains unconfirmed and should not be generalized as an app heap budget.

### The platform must own persistent NORTi objects; app objects follow API cleanup

- **Symptom:** Sync objects may remain allocated after re-entry or exit, exhaust slots, or leave stale handles.
- **Root cause:** If the resource lock or object pool is tied to state cleared on reload, its handle is lost while the NORTi object remains. App sync objects have a separate lifecycle: semaphores are created / deleted through the API, event flags are lazily created and reused because the OEM has no `del_flg`, and app objects must be cleaned after tasks join.
- **Fixed in:** The v3.1.5 snapshot contains app-object tracking and exit cleanup. The resource lock and preallocated object pool must live in persistent platform state; the initial fixing version was not established from release records.
- **Regression test:** Cover object counts, repeated entry, waiter wakeup, task join, slot reclamation, and handles across reload. Confirm no app-owned objects remain after exit.
- **Rule:** Persistent resource locks and cross-reload object pools must be owned by resident platform code / data. Apps use sync objects only through documented platform APIs; never keep raw NORTi IDs in reloadable state or assume the OEM reclaims them automatically.
- **Evidence:** Sync-object lifecycle and cleanup are in `impl/fsx_v3_module.c:1493-1545,1548-1574,1625-1676,3344-3345`; regression tests are in `impl/test_v31a_contract.py:383-399`.

### `__DATE__` makes build hashes nondeterministic

- **Symptom:** Identical source produces different binary bytes and hashes on different build dates.
- **Root cause:** `__DATE__` / `__TIME__` are compiled into the binary and break reproducibility.
- **Fixed in:** Current checks prohibit those macros in the relevant sources and use a fixed build date or `SOURCE_DATE_EPOCH`; the first fixing version is unconfirmed.
- **Regression test:** Build twice and compare hashes; use a negative mutation to verify the reproducibility check.
- **Rule:** Do not embed the current date in binaries; build dates must be deterministic.
- **Evidence:** `impl/contract_checks/verify_05_reproducible_build.py:42-68`; `impl/build_r9.py:219-224,1071-1085`.

### Hash lock and release SFL mismatch

- **Symptom:** A maintainer strict-rebuild check found output hashes did not match the lock after release files changed.
- **Root cause:** The release hash lock was not updated after the build output changed; an earlier report described an unsuccessful strict rebuild as successful.
- **Fixed in:** The current pipeline checks lock-to-release-SFL consistency in `impl/verify_pipeline.py:174-221`; the earlier rebuild result is maintainer offline build evidence (A/I).
- **Regression test:** Verify all four language / module release hashes. The pipeline must fail if one lock value is mutated.
- **Rule:** Generate locks from final build outputs. Rebuild and compare every value before producing the release inventory.
- **Evidence:** maintainer offline analysis (DUMP simulation, A/I); `tools/build_release.py:30-33`; `impl/verify_pipeline.py:174-221`; `impl/test_verify_pipeline.py:372-401`.

### Stale SHA256SUMS

- **Symptom:** A release file changes while the checksum inventory remains old, so the package fails inventory verification.
- **Root cause:** The previous SHA256SUMS was retained after files were replaced.
- **Fixed in:** v3.1.4a history records the inventory update; the current verifier requires complete coverage and matching hashes.
- **Regression test:** Test missing, extra, and incorrect hashes; every discrepancy must fail.
- **Rule:** Regenerate and verify the inventory after every build. Do not copy old checksums manually.
- **Evidence:** Current inventory validation is in `impl/verify_pipeline.py:117-171` and `impl/test_verify_pipeline.py:347-370`; historical checksum correction is maintainer offline evidence (A/I).

### Merge and release-root drift

- **Symptom:** A report, test, or doc is updated in one tree but not in the other delivery tree.
- **Root cause:** Merge and release-root are separate copies; passing tests in one tree does not prove the other has matching contents.
- **Fixed in:** Maintainer historical delivery review recorded copy drift. Continue to compare source, docs, tools, and release assets as separate outputs.
- **Regression test:** Compare synchronized directories and run hash / inventory checks in both target trees.
- **Rule:** Include the sync scope in the delivery checklist. Verify docs, scripts, sources, and release files separately rather than relying on an informal copy.
- **Evidence:** Maintainer historical release review (I); current pipeline checks are in `impl/verify_pipeline.py:117-221`.

### `reserved` ABI slots are not app entry points

- **Symptom:** An app calls a reserved slot, or a new structure field is inserted and shifts existing ABI offsets.
- **Root cause:** A reserved slot exists for future platform ABI expansion; it is not a currently implemented callable function. Inserting fields in the middle changes the published `0x0301` offsets.
- **Fixed in:** Current ABI checks retain trailing slots and constrain existing offsets.
- **Regression test:** Check structure size, member offsets, and old-app compatibility. Apps must not call undocumented slots.
- **Rule:** Use only documented ABI fields and functions. Add platform API only to the agreed trailing reserved slots and update ABI tests.
- **Evidence:** Reserved-field positions are in `sdk/include/fsx_v3_api.h:113,133,150,161,173,195`; public API rules are in `docs/API-V3_en.md:81-92`.

### Test memory limits and parallelism

- **Symptom:** Multiple large workers can exceed total machine memory even when each process has its own limit.
- **Root cause:** `ulimit -v 16000000` limits virtual memory per worker, not the combined workers. Explicit `--jobs` can override the adaptive plan.
- **Fixed in:** The current pipeline adapts to available memory, CPU, and historical RSS, and limits each worker. A manual job count above the safe plan warns but still runs.
- **Regression test:** Exercise the resource planner and scheduler with modeled memory. Inspect `RESOURCE_PLAN` and actual concurrency before the run.
- **Rule:** Keep `ulimit -v 16000000` on each test process and choose concurrency against total available memory; a per-process cap is not a total budget.
- **Evidence:** Adaptive resource planning and worker limits are in `impl/verify_pipeline.py:665-677`; configuration is in `docs/TESTING_en.md:23,49`; regression tests are in `impl/test_verify_pipeline.py:263-284`.

### The `$(cmd) $?` status-reporting issue is unverified

- **Symptom:** The task list reports a possible false exit status in a command-substitution scenario, but no corresponding script or failure record was found in the current snapshot.
- **Root cause:** No reproducible command is available, so the historical mechanism cannot be asserted. In shell scripts, capture `$?` immediately after the command under test so a later command cannot replace it.
- **Fixed in:** Unconfirmed.
- **Regression test:** Use a success command and a command that exits non-zero to verify the runner's status propagation. Keep this item pending until the original case is reproduced.
- **Rule:** Capture the status immediately and prefer the child process `returncode`; do not label an unreproduced historical item as fixed.
- **Evidence:** Runner return-code handling is in `impl/run_tests.py:1210-1217` and `impl/verify_pipeline.py:751-753`. The maintainer could not reproduce the reported shell case (I, pending confirmation).
