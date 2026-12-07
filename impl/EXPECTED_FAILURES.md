# Expected failures and uncovered probe work

## Remaining uncovered work

- `contract_R3`: semaphore lifecycle is internal and is not exposed to v3 applications. `test_fsx_reentry_preserves_kernel_sem_across_22_cycles` covers persistent kernel-semaphore reuse and is classified against R3.
- `contract_R2`: the checked `sta_tsk` fixture models immediate worker completion, so the simulator verifies four occupied slots, fifth-task `FSX_V3_E_FULL`, and slot reclamation on app exit without modeling a live NORTi worker.
