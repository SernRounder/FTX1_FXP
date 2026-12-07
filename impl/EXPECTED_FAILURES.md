# Expected failures and uncovered probe work

## Current expected failures

- `contract_A1`, `A2`, `A3`, `A5`, `A6`, `A8`, `A9`, `A10`: isolated probes pass a non-NULL MMIO pointer (`0xFCFF7000`) to a v3 API output/destination. These are marked `expectedFailure` because Batch 3 pointer-range validation is not present in the v20/int firmware. A failure is caught inside a fresh Unicorn machine; it cannot affect a device or another probe.
- `contract_R2` is covered by `ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`: the checked `sta_tsk` fixture models immediate worker completion so the simulator can verify four occupied slots, the fifth `FSX_V3_E_FULL`, and slot reclamation on app exit.

## Remaining work

- `contract_R3`: semaphore lifecycle is internal and not exposed to v3 applications. `test_fsx_reentry_preserves_kernel_sem_across_22_cycles` covers persistent kernel-semaphore reuse and is classified against R3.
