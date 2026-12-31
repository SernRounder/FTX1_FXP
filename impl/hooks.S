.syntax unified
.arm

.section .stub_hooks,"ax",%progbits
.global fsx_sender_hook
.type fsx_sender_hook,%function
fsx_sender_hook:
    push {r4-r7, r11, lr}
    mov r4, r0
    mov r5, r1
    mov r0, r4
    mov r1, r5
    ldr r12, =fsx_key_event
    blx r12
    cmp r0, #0
    bne 1f
    mov r0, r4
    mov r1, r5
    pop {r4-r7, r11, lr}
    push {r4-r7, lr}
    ldr pc, =0x604128B4
1:
    pop {r4-r7, r11, lr}
    bx lr
.size fsx_sender_hook, .-fsx_sender_hook

.global fsx_sender_original
.type fsx_sender_original,%function
fsx_sender_original:
    push {r4-r7, r11, lr}
    ldr lr, =1f
    push {r4-r7, lr}
    ldr pc, =0x604128B4
1:
    pop {r4-r7, r11, lr}
    bx lr
.size fsx_sender_original, .-fsx_sender_original

.global fsx_root_hook
.type fsx_root_hook,%function
fsx_root_hook:
    push {r0-r3, r12, lr}
    mrs r12, cpsr
    push {r4, r12}
    ldr r12, =fsx_observe_root_task
    blx r12
    ldr r12, =fsx_key_state
    ldr r12, [r12]
    cmp r12, #3
    beq 2f
    pop {r4, r12}
    msr cpsr_f, r12
    pop {r0-r3, r12, lr}
    ldr r12, =0x604B0BAD
    ldr lr, =0x60443AEC
    bx r12
2:
    pop {r4, r12}
    msr cpsr_f, r12
    pop {r0-r3, r12, lr}
    push {r0, r1}
    mov r0, #0
    b fsx_save_ctx_and_enter
.size fsx_root_hook, .-fsx_root_hook

.global fsx_root_sleep_return_hook
.type fsx_root_sleep_return_hook,%function
fsx_root_sleep_return_hook:
    push {r0-r3, r12, lr}
    mrs r12, cpsr
    push {r12}
    /* Poll the lean-SWAP redraw handoff from stock TID 64 context. */
    sub sp, sp, #4
    ldr r12, =fsx_root_redraw_progress
    blx r12
    add sp, sp, #4
    ldr r12, =fsx_key_state
    ldr r12, [r12]
    cmp r12, #3
    beq 4f
    pop {r12}
    msr cpsr_f, r12
    add sp, sp, #4
    pop {r1-r3, r12, lr}
    /* 0x60443B14: LDR r0,[pc,#0x294], effective literal address 0x60443DB0. */
    ldr r0, =0x60443DB0
    ldr r0, [r0]
    ldr pc, =0x60443B18
4:
    pop {r12}
    msr cpsr_f, r12
    pop {r0-r3, r12, lr}
    push {r0, r1}
    mov r0, #1
    b fsx_save_ctx_and_enter
.size fsx_root_sleep_return_hook, .-fsx_root_sleep_return_hook

/*
 * Save complete root CPU context (entry_id, r0..r12, sp, lr, cpsr),
 * identify GR1 front/back and switch SP to the private temporary stack outside SWAP,
 * and enter fsx_main(gr1_front, orig_cpsr).
 */
.global fsx_save_ctx_and_enter
.type fsx_save_ctx_and_enter,%function
fsx_save_ctx_and_enter:
    ldr r1, =fsx_root_ctx
    str r0, [r1, #0]                /* +0x00: entry_id (0=0x60443AE8, 1=0x60443B14) */
    mrs r0, cpsr
    str r0, [r1, #0x40]             /* +0x40: orig CPSR */
    add r0, r1, #12
    stmia r0!, {r2-r12}             /* +0x0C..+0x34: r2..r12 */
    str lr, [r1, #0x3C]             /* +0x3C: orig LR */
    pop {r2, r3}                    /* restore stack to exact root SP */
    str r2, [r1, #4]                /* +0x04: orig r0 */
    str r3, [r1, #8]                /* +0x08: orig r1 */
    str sp, [r1, #0x38]             /* +0x38: orig SP */

    ldr r12, =fsx_current_framebuffer
    blx r12
    cmp r0, #0
    bne 3f
    ldr r12, =fsx_framebuffer_failed
    blx r12
    ldr r0, =0x600BB800
3:
    ldr r12, =fsx_active
    mov r3, #1
    str r3, [r12]
    dmb ish
    ldr r12, =fsx_key_state
    mov r3, #4
    str r3, [r12]
    dmb ish

    ldr r2, =fsx_restore_stack
    add r2, r2, #4096
    bic r2, r2, #7
    mov sp, r2                      /* Private 4 KiB stack; no SWAP region touched */
    ldr r1, =fsx_root_ctx
    ldr r1, [r1, #0x40]             /* r1 = entry_cpsr */
    ldr r3, =fsx_main
    bx r3
.size fsx_save_ctx_and_enter, .-fsx_save_ctx_and_enter

/*
 * Switch SP temporarily to new_sp and invoke fn(arg):
 *   uint32_t fsx_call_on_stack(uint32_t (*fn)(void *), void *arg, uint32_t new_sp);
 */
.global fsx_call_on_stack
.type fsx_call_on_stack,%function
fsx_call_on_stack:
    push {r4, lr}
    mov r4, sp
    mov sp, r2
    mov r12, r0
    mov r0, r1
    blx r12
    mov sp, r4
    pop {r4, pc}
.size fsx_call_on_stack, .-fsx_call_on_stack

/* Enter a callback on an independent stack and never resume the old caller. */
.global fsx_enter_on_stack_noreturn
.type fsx_enter_on_stack_noreturn,%function
fsx_enter_on_stack_noreturn:
    mov sp, r2
    mov r12, r0
    mov r0, r1
    ldr lr, =fsx_restore_unexpected_return
    bx r12
.size fsx_enter_on_stack_noreturn, .-fsx_enter_on_stack_noreturn

.global fsx_restore_unexpected_return
.type fsx_restore_unexpected_return,%function
fsx_restore_unexpected_return:
    ldr r12, =0x6041445C
    blx r12
1:
    wfi
    b 1b
.size fsx_restore_unexpected_return, .-fsx_restore_unexpected_return

/*
 * Switch SP back to saved root SP, optionally sync GR1_BACK from restored GR1_FRONT,
 * restore all saved root registers/flags, and resume stock root continuation:
 *   void fsx_return_to_root(uint32_t gr1_back, uint32_t gr1_front, uint32_t copy_words);
 */
.global fsx_return_to_root
.type fsx_return_to_root,%function
fsx_return_to_root:
    ldr r3, =fsx_root_ctx
    ldr sp, [r3, #0x38]             /* Restore root SP before touching GR1_BACK */
    cmp r2, #0
    beq 1f
    ldr r12, =fsx_fast_copy32
    blx r12
1:
    ldr r0, =fsx_root_ctx
    ldr r1, [r0, #0]
    cmp r1, #0
    bne 2f
    ldr r12, [r0, #0x40]
    msr cpsr_f, r12
    ldr lr, [r0, #0x3C]
    add r12, r0, #4
    ldmia r12, {r0-r11}
    ldr r12, =0x604B0BAD
    ldr lr, =0x60443AEC
    bx r12
2:
    ldr r1, [r0, #0x40]
    msr cpsr_f, r1
    ldr lr, [r0, #0x3C]
    add r1, r0, #8
    ldmia r1, {r1-r12}
    ldr r0, =0x60443DB0
    ldr r0, [r0]
    ldr pc, =0x60443B18
.size fsx_return_to_root, .-fsx_return_to_root

/*
 * Hook at 0x60423474 (A32, replaces `bl 0x60414A1C`):
 *   r0 = frame buffer pointer, r1 = frame length
 * - When fsx_active != 0: drop all touch frames.
 * - When E0 01/00 00 0k 00 (k=1..5): call fsx_check_app_softkey(press, k).
 *   If main screen & slot k == 0xEE: press triggers FSX launch, drop both.
 * - Also drop legacy E0 .. 05 96/97 frames if ever emitted.
 */
.global fsx_touch_frame_hook
.type fsx_touch_frame_hook,%function
fsx_touch_frame_hook:
    ldr r12, =fsx_active
    ldr r12, [r12]
    cmp r12, #0
    bne 1f
    cmp r1, #4
    blo 2f
    ldrb r12, [r0]
    cmp r12, #0xE0
    bne 2f
    ldrb r12, [r0, #2]
    cmp r12, #0x05
    bne 3f
    ldrb r12, [r0, #3]
    cmp r12, #0x96
    beq 1f
    cmp r12, #0x97
    beq 1f
    b 2f
3:
    cmp r12, #0x00
    bne 2f
    cmp r1, #5
    blo 2f
    ldrb r12, [r0, #4]
    cmp r12, #0x00
    bne 2f
    ldrb r12, [r0, #3]
    cmp r12, #1
    blo 2f
    cmp r12, #5
    bhi 2f
    push {r0-r3, r12, lr}
    mov r3, r12                 /* r3 = slot k (1..5) */
    ldrb r0, [r0, #1]           /* r0 = press (1) / release (0) */
    mov r1, r3
    ldr r12, =fsx_check_app_softkey
    blx r12
    cmp r0, #0
    pop {r0-r3, r12, lr}
    bne 1f
2:
    ldr r12, =0x60414A1C
    ldr lr, =0x60423478
    bx r12
1:
    ldr pc, =0x60423478
.size fsx_touch_frame_hook, .-fsx_touch_frame_hook

/*
 * FSX entry: switch SP to top of B1 32 KiB private stack (0x60924780, 8B aligned).
 * B1 = 0x608C478C..0x6092478C; [0x6091C780, 0x60924780) is strictly reserved
 * for FSX + MiSPO NORTi FAT + .FXA plugin stack, excluded from pool_alloc.
 */
.global fsx_entry
.type fsx_entry,%function
fsx_entry:
    movw r2, #0x4780
    movt r2, #0x6092
    mov sp, r2
    mrs r1, cpsr
    ldr r3, =fsx_main
    bx r3
.size fsx_entry, .-fsx_entry

/*
 * Encoder E1 send hook at 0x60414EB0 (A32, replaces `push {r3, r4, r5, lr}`):
 *   r0 = &enc_buf[5] where enc_buf[0] = type (0..4), enc_buf[1] = (int8_t)delta
 * - When fsx_active == 0: execute exact original `push {r3, r4, r5, lr}` and jump to 0x60414EB4.
 * - When fsx_active != 0:
 *     1) Atomically add signed delta to fsx_enc_accum[type] for all types 0..4.
 *     2) Forward MAIN_DIAL (0), SUB_DIAL (1), and MAIN_DSP / AF VOL (4) to stock E1 path
 *        unless claimed via fsx_enc_claim_mask (bit 1<<type). SUB_DSP (2) and FUNC (3) stay suppressed.
 */
.global fsx_enc_hook
.type fsx_enc_hook,%function
fsx_enc_hook:
    ldr r12, =fsx_active
    ldr r12, [r12]
    cmp r12, #0
    bne 1f
    push {r3, r4, r5, lr}
    ldr pc, =0x60414EB4
1:
    push {r0-r4}
    ldrb r1, [r0]
    cmp r1, #5
    bhs 3f
    ldrsb r2, [r0, #1]
    ldr r3, =fsx_enc_accum
    add r3, r3, r1, lsl #2
    mrs r4, cpsr
    cpsid i
    ldr r12, [r3]
    add r12, r12, r2
    str r12, [r3]
    msr cpsr_c, r4
    cmp r1, #2
    beq 2f
    cmp r1, #3
    beq 2f
    ldr r2, =fsx_enc_claim_mask
    ldr r2, [r2]
    mov r3, #1
    lsl r3, r3, r1
    tst r2, r3
    bne 2f
    pop {r0-r4}
    push {r3, r4, r5, lr}
    ldr pc, =0x60414EB4
2:
    mov r3, #0
    strb r3, [r0, #1]
3:
    pop {r0-r4}
    bx lr
.size fsx_enc_hook, .-fsx_enc_hook

/*
 * Stock DISPLAY V0110 UART TX / ACK race & encoder semaphore leak fixes:
 *
 * 1) fsx_proto_claim_hook @ 0x604146B4 (replaces `ldrb r1, [r5, #5]` in STOCK_PROTO_SEND inner):
 *    E9 frames branch to the existing raw-checksum path at 0x60414720, leaving 0x60414694 stock.
 *    Other opcodes atomically claim [0x607C02BD] = 1 and reset [0x607C02BF] = 0 BEFORE the
 *    20 KB retry-buffer memset and UART TX enqueue, eliminating concurrent entry from Priority 5
 *    encoder tasks and the fast-ACK race before stock's post-TX store at 0x604147E4.
 */
.global fsx_proto_claim_hook
.type fsx_proto_claim_hook,%function
fsx_proto_claim_hook:
    cmp r0, #0xE9
    ldreq pc, =0x60414720           /* E9 uses the existing raw checksum path */
    cmp r0, #0xE8
    bne .Lproto_normal_claim
    ldrh r1, [r4, #6]               /* frame object total length */
    cmp r1, #10
    bne .Lproto_normal_claim
    ldrb r1, [r4, #10]              /* wire byte 2 */
    cmp r1, #0xF8
    bne .Lproto_normal_claim
    ldrb r1, [r4, #9]               /* wire byte 1: FXP opcode */
    /* Only the periodic link-control frames skip the ACK transaction: MAIN never
     * ACKs them, and every 400 ms heartbeat would otherwise pin the ACK-active latch.
     * TX/CW/CAT/setter opcodes keep the stock claim so their retransmissions remain. */
    cmp r1, #0x02                   /* MODE_CTRL (enter/exit/heartbeat/desktop idle) */
    beq .Lproto_raw_checksum
    cmp r1, #0x16                   /* BRIDGE_CTL (ON/OFF/HB/CREDIT) */
    bne .Lproto_normal_claim
.Lproto_raw_checksum:
    ldr pc, =0x60414720
.Lproto_normal_claim:
    mov r7, #1
    mrs r12, cpsr
    cpsid i
    ldrb r1, [r5, #5]               /* [0x607C02BD] */
    cmp r1, #0
    strbeq r7, [r5, #5]             /* Atomically claim UART TX busy */
    strbeq r8, [r5, #7]             /* Atomically reset retry count (r8 == 0) */
    msr cpsr_c, r12
    cmp r1, #0
    ldreq pc, =0x60414770           /* Claimed -> immediate TX path */
    ldr pc, =0x604146C4             /* Already busy -> pending buffer path */
.size fsx_proto_claim_hook, .-fsx_proto_claim_hook

/*
 * 2) fsx_proto_tx_commit_hook @ 0x604147E0 (replaces `bl 0x604C1A1C` in STOCK_PROTO_SEND inner):
 *    Enqueues UART TX via 0x604C1A1C, skips stock's post-TX `[r5,#5]=1` store at 0x604147E4
 *    (which would re-latch busy=1 if 0x06 ACK already arrived), and starts the ACK timeout alarm
 *    only if [0x607C02BD] is still non-zero.
 */
.global fsx_proto_tx_commit_hook
.type fsx_proto_tx_commit_hook,%function
fsx_proto_tx_commit_hook:
    dmb ish
    ldr r12, =0x604C1A1C
    blx r12
    ldrb r12, [r5, #5]
    cmp r12, #0
    ldrne r0, [r5, #0x2C]
    pop {r4, r5, r6, r7, r8, r9, r10, lr}
    ldrne pc, =0x6047A748           /* sta_alm(almid) */
    bx lr
.size fsx_proto_tx_commit_hook, .-fsx_proto_tx_commit_hook

/*
 * 3) fsx_enc_claim_hook @ 0x60414D50 (replaces `ldrb r0, [r6, #5]` in STOCK_ENC_SEND):
 *    Atomically claims [0x607C02BD] = 1 and resets [0x607C02BF] = 0 before building E1.
 */
.global fsx_enc_claim_hook
.type fsx_enc_claim_hook,%function
fsx_enc_claim_hook:
    mrs r12, cpsr
    cpsid i
    ldrb r0, [r6, #5]               /* [0x607C02BD] */
    cmp r0, #0
    strbeq r7, [r6, #5]             /* Atomically claim UART TX busy (r7 == 1) */
    strbeq r0, [r6, #7]             /* Atomically reset retry count (r0 == 0 when eq) */
    msr cpsr_c, r12
    cmp r0, #0
    ldreq pc, =0x60414DB0           /* Claimed -> immediate E1 TX path */
    ldr pc, =0x60414D5C             /* Busy -> pending encoder coalescing */
.size fsx_enc_claim_hook, .-fsx_enc_claim_hook

/*
 * 4) fsx_enc_tx_commit_hook @ 0x60414E54 (replaces `bl 0x604C1A1C` in STOCK_ENC_SEND):
 *    Enqueues E1 via 0x604C1A1C, skips stock's redundant post-TX `[r6,#5]=1` store at 0x60414E58,
 *    and arms the ACK timeout alarm only if [0x607C02BD] is still non-zero.
 */
.global fsx_enc_tx_commit_hook
.type fsx_enc_tx_commit_hook,%function
fsx_enc_tx_commit_hook:
    dmb ish
    ldr r12, =0x604C1A1C
    blx r12
    ldrb r12, [r6, #5]
    cmp r12, #0
    ldrne r0, [r6, #0x2C]
    pop {r4, r5, r6, r7, r8, r9, r10, lr}
    ldrne pc, =0x6047A748           /* sta_alm(almid) */
    bx lr
.size fsx_enc_tx_commit_hook, .-fsx_enc_tx_commit_hook

/*
 * 5) fsx_enc_drain_sem_fix @ 0x60415360 (replaces `add sp, sp, #8` in 0x604152F4 error return):
 *    Releases encoder pending semaphore [0x607C02DC] before returning so encoder tasks can never
 *    deadlock permanently if [0x607C02BE] has no valid bit in 0..4.
 */
.global fsx_enc_drain_sem_fix
.type fsx_enc_drain_sem_fix,%function
fsx_enc_drain_sem_fix:
    ldr r0, [r6, #0x24]             /* [0x607C02DC] encoder pending semaphore */
    ldr r12, =0x6047A4C8            /* sig_sem(semid) */
    blx r12
    add sp, sp, #8
    pop {r4, r5, r6, pc}
.size fsx_enc_drain_sem_fix, .-fsx_enc_drain_sem_fix

/*
 * FUNC cursor update skip hook at 0x6041086C (A32, replaces `bl 0x604440D4`):
 * - When fsx_active == 0: tail-call stock 0x604440D4 with r0 and lr=0x60410870 intact.
 * - When fsx_active != 0: return directly to 0x60410870 without modifying 0x607C0AD2.
 */
.global fsx_func_cursor_hook
.type fsx_func_cursor_hook,%function
fsx_func_cursor_hook:
    ldr r12, =fsx_active
    ldr r12, [r12]
    cmp r12, #0
    bxne lr
    ldr pc, =0x604440D4
.size fsx_func_cursor_hook, .-fsx_func_cursor_hook

/*
 * Atomic read-and-zero helper for encoder accumulators:
 *   int32_t fsx_enc_exchange_zero(volatile int32_t *ptr);
 */
.global fsx_enc_exchange_zero
.type fsx_enc_exchange_zero,%function
fsx_enc_exchange_zero:
    mrs r3, cpsr
    cpsid i
    ldr r1, [r0]
    mov r2, #0
    str r2, [r0]
    msr cpsr_c, r3
    mov r0, r1
    bx lr
.size fsx_enc_exchange_zero, .-fsx_enc_exchange_zero

/*
 * Read-only audio capture tap at 0x60445170 (A32, replaces `bl 0x604450B4`, word 0xEBFFFFCF):
 *   r0 = frame pointer (0x603ABB20 or 0x603ADD80, buf + 0x320)
 * - When both fsx_audiocap_armed == 0 and fsx_rx_ring_enabled == 0: tail-jump directly to 0x604450B4.
 * - Otherwise: call 0x604450B4 first, then call fsx_audiocap_tap(frame),
 *   preserving 0x604450B4's return value in r0.
 */
.global fsx_audiocap_hook
.type fsx_audiocap_hook,%function
fsx_audiocap_hook:
    ldr r12, =fsx_audiocap_armed
    ldr r12, [r12]
    cmp r12, #0
    ldreq r12, =fsx_rx_ring_enabled
    ldreq r12, [r12]
    cmpeq r12, #0
    ldreq pc, =0x604450B4
    push {r0, r4, r12, lr}
    ldr r12, =0x604450B4
    blx r12
    mov r4, r0
    ldr r0, [sp]
    ldr r12, =fsx_audiocap_tap
    blx r12
    mov r0, r4
    pop {r1, r4, r12, pc}
.size fsx_audiocap_hook, .-fsx_audiocap_hook

/*
 * V3-1 DMA TX source hook at 0x604452B4 (A32, replaces `str r0, [r6, #0xc0]`, word 0xE58600C0):
 *   r0 = stock DMA source buffer address (silence 0x6095C500 when idle)
 */
.global fsx_dma_tx_source
.type fsx_dma_tx_source,%function
fsx_dma_tx_source:
    push {r1-r4, r12, lr}
    ldr r12, =fsx_radio_dma_source
    blx r12
    pop {r1-r4, r12, lr}
    str r0, [r6, #0xc0]
    ldr pc, =0x604452B8
.size fsx_dma_tx_source, .-fsx_dma_tx_source

/*
 * FAT_REMOVE directory gate hook at 0x6046BF0C (A32, replaces `tst r0, #0x10`, word 0xE3100010):
 *   r0 = dirent attr byte (ldrb r0, [sp, #0x23] at 0x6046BF08).
 * - Stock callers (fsx_allow_rmdir == 0): behave identically to stock (`bne 0x6046BED0` => -3).
 * - Platform api_sd_rmdir (fsx_allow_rmdir != 0): continue to 0x6046BF14 for verified empty dirs.
 */
.global fsx_fat_remove_dir_hook
.type fsx_fat_remove_dir_hook,%function
fsx_fat_remove_dir_hook:
    tst r0, #0x10
    beq 1f
    ldr r12, =fsx_allow_rmdir
    ldr r12, [r12]
    cmp r12, #0
    beq 2f
1:
    ldr pc, =0x6046BF14
2:
    ldr pc, =0x6046BED0
.size fsx_fat_remove_dir_hook, .-fsx_fat_remove_dir_hook

/*
 * V3-1 DMA TX done hook at 0x60463DBC (A32, replaces `str r0, [r1]`, word 0xE5810000, next `bx lr`):
 */
.global fsx_dma_tx_done
.type fsx_dma_tx_done,%function
fsx_dma_tx_done:
    str r0, [r1]
    push {r0-r3, r12, lr}
    ldr r12, =fsx_radio_dma_done
    blx r12
    pop {r0-r3, r12, lr}
    bx lr
.size fsx_dma_tx_done, .-fsx_dma_tx_done

/*
 * V3-1 MAIN UART readback hook at 0x604C9D00 (A32, replaces `bl 0x604C965C`, word 0xEBFFFE55):
 *   r1 = packet pointer, r2 = length.
 *   If fsx_on_uart_packet() returns non-zero (consumed 0x43 CAT RPC response),
 *   return directly to caller without invoking stock 0x604C965C.
 */
.global fsx_uart_readback
.type fsx_uart_readback,%function
fsx_uart_readback:
    push {r0-r5, r12, lr}
    mov r0, r1
    mov r1, r2
    ldr r12, =fsx_on_uart_packet
    blx r12
    cmp r0, #0
    pop {r0-r5, r12, lr}
    bxne lr
    ldr pc, =0x604C965C
.size fsx_uart_readback, .-fsx_uart_readback

/*
 * W21 DISPLAY UART RX 0xE9 hook at 0x604C98F4 (A32, replaces `mov r0, r5`, word 0xE1A00005):
 *   Entered on table miss in 0x604C9858 with r2=buf[0], r1=buf, r5=accumulated length.
 *   0x604C9904 calls the dispatcher after each appended RX byte; return 0 for E9 prefixes
 *   and dispatch once the complete 270-byte frame has accumulated.
 */
.global fsx_uart_rx_e9_hook
.type fsx_uart_rx_e9_hook,%function
fsx_uart_rx_e9_hook:
    cmp r2, #0xE9
    bne 1f
    ldr r12, =270
    cmp r5, r12
    blo 2f
    mov r0, r1
    mov r1, r5
    ldr r12, =fsx_uart_rx_e9_dispatch
    blx r12
    pop {r4, r5, r6, pc}
2:
    mov r0, #0
    pop {r4, r5, r6, pc}
1:
    mov r0, r5
    pop {r4, r5, r6, pc}
.size fsx_uart_rx_e9_hook, .-fsx_uart_rx_e9_hook

/*
 * V3.0.1 RSPI2 RF Scope capture tap at 0x6044500C (A32, replaces `bl 0x60461394`, word 0xEB0070E0):
 *   r0 = raw RSPI2 scope frame pointer (25 B header + 800 spectrum bins).
 * - When fsx_scope_enabled == 0: fast tail-jump directly to stock 0x60461394.
 * - Otherwise: call stock 0x60461394 first, then invoke soft-float fsx_scope_capture(frame).
 */
.global fsx_scope_hook
.type fsx_scope_hook,%function
fsx_scope_hook:
    ldr r12, =fsx_scope_enabled
    ldr r12, [r12]
    cmp r12, #0
    ldreq pc, =0x60461394
    push {r0, r4, r12, lr}
    ldr r12, =0x60461394
    blx r12
    mov r4, r0
    ldr r0, [sp]
    ldr r12, =fsx_scope_capture
    blx r12
    mov r0, r4
    pop {r1, r4, r12, pc}
.size fsx_scope_hook, .-fsx_scope_hook

/*
 * V3.0.1 NORTi 3-point per-task VFPv3-D32/NEON context switch hooks
 * (zero stack usage; IRQs disabled).
 *   0x604BF700: replaces `strb r1, [r0]` (0xE5C01000), resumes at 0x604BF704
 *   0x604BF880: replaces `ldrb r0, [r0]` (0xE5D00000), resumes at 0x604BF884
 *   0x604BF9B4: replaces `strb r4, [r0]` (0xE5C04000), resumes at 0x604BF9B8
 * Preserves r0, r1, r3, r4, sp across all 3 switch sites; clobbers r2, r5, r6, r7, r12, lr.
 */
.fpu neon
.global fsx_vfp_irq_sw
.type fsx_vfp_irq_sw,%function
fsx_vfp_irq_sw:
    strb r1, [r0]
    mov r2, r1
    ldr lr, =0x604BF704
    b fsx_vfp_switch_common
.size fsx_vfp_irq_sw, .-fsx_vfp_irq_sw

.global fsx_vfp_svc_sw
.type fsx_vfp_svc_sw,%function
fsx_vfp_svc_sw:
    ldrb r0, [r0]
    mov r2, r0
    ldr lr, =0x604BF884
    b fsx_vfp_switch_common
.size fsx_vfp_svc_sw, .-fsx_vfp_svc_sw

.global fsx_vfp_ext_sw
.type fsx_vfp_ext_sw,%function
fsx_vfp_ext_sw:
    strb r4, [r0]
    mov r2, r4
    ldr lr, =0x604BF9B8
    b fsx_vfp_switch_common
.size fsx_vfp_ext_sw, .-fsx_vfp_ext_sw

.type fsx_vfp_switch_common,%function
fsx_vfp_switch_common:
    ldr r5, =fsx_vfp_state
    ldr r6, [r5, #0]                /* magic */
    ldr r7, =0x56465032             /* "VFP2" */
    cmp r6, r7
    bxne lr
    ldr r6, [r5, #4]                /* active_cnt */
    cmp r6, #0
    bxeq lr
    and r2, r2, #0xFF
    add r12, r5, #0x20
    ldrb r6, [r12, r2]              /* s_new = tid_to_slot[new_tid] */
    cmp r6, #6
    bxhs lr                         /* Stock non-VFP task: keep current owner intact */
    ldr r7, [r5, #8]                /* owner_tid */
    cmp r7, r2
    bxeq lr                         /* Same VFP task resuming: zero save/restore */

    mrc p15, 0, r12, c1, c0, 2
    orr r12, r12, #0x00F00000
    mcr p15, 0, r12, c1, c0, 2
    isb
    mov r12, #0x40000000
    vmsr fpexc, r12

    cmp r7, #0
    beq 1f
    and r7, r7, #0xFF
    add r12, r5, #0x20
    ldrb r7, [r12, r7]              /* s_old = tid_to_slot[owner_tid] */
    cmp r7, #6
    bhs 1f
    add r12, r5, #0x120
    add r12, r12, r7, lsl #8
    add r12, r12, r7, lsl #4        /* &slots[s_old] */
    vmrs r7, fpscr
    str r7, [r12], #8
    vstmia r12!, {d0-d15}
    vstmia r12!, {d16-d31}
1:
    add r12, r5, #0x120
    add r12, r12, r6, lsl #8
    add r12, r12, r6, lsl #4        /* &slots[s_new] */
    ldr r7, [r12], #8
    vldmia r12!, {d0-d15}
    vldmia r12!, {d16-d31}
    vmsr fpscr, r7
    str r2, [r5, #8]                /* owner_tid = new_tid */
    bx lr
.size fsx_vfp_switch_common, .-fsx_vfp_switch_common
.fpu softvfp
.ltorg

/*
 * Thumb button label extension hooked at 0x6041F3A8 (after 0x6040AA3C handles
 * 0xE9..0xED and computes ip = r4 - 0xE0):
 *   r4  = button ID (0x00..0xFF)
 *   r0  = stock label pointer table (entries 0x00..0xBC)
 *   ip  = r4 - 0xE0
 *   out = r1 (const char *), return via bx lr.
 * Preserves 0x00..0xBC and 0xE0..0xE8 identical to v1.7, maps 0xEE -> "APP",
 * and returns "" for all out-of-range IDs (0xBD..0xDF, 0xEF..0xFF) so 0xEF
 * can never OOB-read the stock table.
 */
.thumb
.align 2
.global fsx_app_label_hook
.type fsx_app_label_hook,%function
fsx_app_label_hook:
    cmp r4, #0xEE
    bne 1f
    ldr r1, =fsx_app_label_str
    bx lr
1:
    cmp.w ip, #8
    bhi 2f
    ldr r1, =0x6041F3CC
    ldr.w r1, [r1, ip, lsl #2]
    bx lr
2:
    cmp r4, #0xBC
    bhi 3f
    ldr.w r1, [r0, r4, lsl #2]
    bx lr
3:
    ldr r1, =fsx_empty_label_str
    bx lr
.size fsx_app_label_hook, .-fsx_app_label_hook
.ltorg

.align 2
fsx_app_label_str:
    .asciz "APP"
.align 2
fsx_empty_label_str:
    .asciz ""

.section .text.aeabi_uidiv,"ax",%progbits
.thumb
.align 2
.global __aeabi_uidiv
.global __aeabi_uidivmod
.type __aeabi_uidiv,%function
.type __aeabi_uidivmod,%function
.thumb_func
__aeabi_uidiv:
.thumb_func
__aeabi_uidivmod:
    push {r4, lr}
    cmp r1, #0
    beq 9f
    movs r2, #1
    movs r3, #0
1:
    lsrs r4, r1, #31
    bne 2f
    lsls r4, r1, #1
    cmp r4, r0
    bhi 2f
    mov r1, r4
    lsls r2, r2, #1
    b 1b
2:
    cmp r0, r1
    blo 3f
    subs r0, r0, r1
    orrs r3, r3, r2
3:
    lsrs r1, r1, #1
    lsrs r2, r2, #1
    bne 2b
    mov r1, r0
    mov r0, r3
    pop {r4, pc}
9:
    movs r0, #0
    movs r1, #0
    pop {r4, pc}
.size __aeabi_uidiv, .-__aeabi_uidiv
.size __aeabi_uidivmod, .-__aeabi_uidivmod

.section .text.aeabi_idiv,"ax",%progbits
.align 2
.global __aeabi_idiv
.global __aeabi_idivmod
.type __aeabi_idiv,%function
.type __aeabi_idivmod,%function
.thumb_func
__aeabi_idiv:
.thumb_func
__aeabi_idivmod:
    push {r4, r5, lr}
    mov r4, r0
    mov r5, r1
    cmp r0, #0
    bge 1f
    rsbs r0, r0, #0
1:
    cmp r1, #0
    bge 2f
    rsbs r1, r1, #0
2:
    bl __aeabi_uidivmod
    eors r2, r4, r5
    bpl 3f
    rsbs r0, r0, #0
3:
    cmp r4, #0
    bge 4f
    rsbs r1, r1, #0
4:
    pop {r4, r5, pc}
.size __aeabi_idiv, .-__aeabi_idiv
.size __aeabi_idivmod, .-__aeabi_idivmod

#ifdef FSX_BOOT_CAPTION
/*
 * English boot screen: replaces the single `bl 0x60462818` at 0x60442F48 (stock logo,
 * r0=framebuffer, r1=y, r2=x, r3=sprite). Draw the logo first, then a white 1-bit caption.
 * Runs once per boot, outside the stock wait loop, and uses no platform state.
 */
.include "boot_caption.inc"
.section .text.fsx_boot_caption_hook,"ax",%progbits
.align 2
.arm
.global fsx_boot_caption_hook
.type fsx_boot_caption_hook,%function
fsx_boot_caption_hook:
    push {r0-r2, r4-r8, r12, lr}
    ldr r12, =0x60462818
    blx r12
    ldm sp, {r0-r2}
    ldr r3, =(480 - CAPTION_DY - CAPTION_H)
    cmp r1, r3
    ldrls r3, =(800 - CAPTION_DX - CAPTION_W)
    cmpls r2, r3
    bhi 4f
    add r1, r1, #CAPTION_DY
    ldr r3, =CAPTION_DX
    add r2, r2, r3
    mov r3, #800
    mla r2, r1, r3, r2
    add r0, r0, r2, lsl #1
    adr r4, 5f
    mov r5, #CAPTION_H
    mvn r8, #0
1:  mov r6, r0
    mov r7, #CAPTION_ROW_BYTES
2:  ldrb r1, [r4], #1
    lsl r1, r1, #24
    mov r2, r6
3:  cmp r1, #0
    strhmi r8, [r2]
    add r2, r2, #2
    lsls r1, r1, #1
    bne 3b
    add r6, r6, #16
    subs r7, r7, #1
    bne 2b
    add r0, r0, #1600
    subs r5, r5, #1
    bne 1b
4:  pop {r0-r2, r4-r8, r12, pc}
    .align 2
5:  CAPTION_BITS
    .align 2
.ltorg
.size fsx_boot_caption_hook, .-fsx_boot_caption_hook
#endif
