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
    push {r12}
    ldr r12, =fsx_observe_root_task
    blx r12
    ldr r12, =fsx_key_state
    ldr r12, [r12]
    cmp r12, #3
    beq 2f
    pop {r12}
    msr cpsr_f, r12
    pop {r0-r3, r12, lr}
    ldr r12, =0x604B0BAD
    ldr lr, =0x60443AEC
    bx r12
2:
    pop {r12}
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
 *     2) Forward FSX_ENC_MAIN_DIAL (0) and FSX_ENC_SUB_DIAL (1) to stock E1 path
 *        unless claimed via fsx_enc_claim_mask (bit 1<<type). Types 2..4 stay suppressed.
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
    ldrb r1, [r0]
    cmp r1, #5
    bxhs lr
    ldrsb r2, [r0, #1]
    ldr r3, =fsx_enc_accum
    add r3, r3, r1, lsl #2
    push {r0, r4}
2:
    ldrex r12, [r3]
    add r12, r12, r2
    strex r4, r12, [r3]
    cmp r4, #0
    bne 2b
    dmb ish
    pop {r0, r4}
    cmp r1, #2
    bxhs lr
    ldr r2, =fsx_enc_claim_mask
    ldr r2, [r2]
    mov r3, #1
    lsl r3, r3, r1
    tst r2, r3
    bxne lr
    push {r3, r4, r5, lr}
    ldr pc, =0x60414EB4
.size fsx_enc_hook, .-fsx_enc_hook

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
    mov r2, #0
1:
    ldrex r1, [r0]
    strex r3, r2, [r0]
    cmp r3, #0
    bne 1b
    dmb ish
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
 *   r1 = packet pointer, r2 = length; preserves all regs/lr and tail-jumps to 0x604C965C.
 */
.global fsx_uart_readback
.type fsx_uart_readback,%function
fsx_uart_readback:
    push {r0-r5, r12, lr}
    mov r0, r1
    mov r1, r2
    ldr r12, =fsx_on_uart_packet
    blx r12
    pop {r0-r5, r12, lr}
    ldr pc, =0x604C965C
.size fsx_uart_readback, .-fsx_uart_readback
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

.section .text.aeabi_div,"ax",%progbits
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
