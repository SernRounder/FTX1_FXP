    .section .text.fxp_hooks,"ax"
    .equ stock_power_report, 0x1b49c
    .global fxp_main_command_hook
fxp_main_command_hook:
    bsr.a _fxp_main_command
    bra.a stock_e8_return

    .global fxp_main_status_hook
fxp_main_status_hook:
    mov.l 36[r0],r1
    cmp #0xffee401d,r1            /* 0x20 builder */
    beq.b 1f
    cmp #0xffed7999,r1            /* 0x60 setup builder */
    beq.b 1f
    cmp #0xffedcc3d,r1            /* common header copy */
    bne.b 2f
    mov.l 40[r0],r1
    cmp #0xffee4074,r1            /* 0x62 builder */
    beq.b 1f
    cmp #0xffee43e6,r1            /* alternate 0x62 builder */
    beq.b 1f
2:
    movu.w 16[r0],r1              /* displaced zero store */
    mov.l #0x1b47c,r14
    mov.l #0,r15
    mov.b r15,[r14,r1]
    rts
1:
    pushm r2-r5
    mov.l #0x50f4,r1
    movu.b [r1],r1
    and #1,r1
    push.l r1
    bsr.a _fxp_main_telem_byte
    bsr.a _fxp_main_ram_telem_byte
    mov.l #stock_power_report,r3
    mov.b r1,[r3]
    pop r1
    mov.l #0x3f870,r5
    movu.b 15[r5],r2               /* ui_state + FXP_LINK_MODE_TAG */
    bset #7,r2
    or r2,r1
    mov.b r1,1[r3]
    bsr.w _fxp_main_rf_state
    mov.l #0x3f870,r5
    movu.b 12[r5],r3               /* phase */
    cmp #1,r3
    bne.s 1f
    cmp r3,r1
    stnz #2,r1                     /* active and not keyed: PENDING */
    bra.b 3f
1:
    or r1,r3
    bne.b 2f
    push.l r5
    bsr.w _fxp_main_tx_mode
    pop r5
    cmp #0,r1
    mov.l #0,r1
    bne.s 3f
2:
    mov.l #3,r1
3:
    movu.b 13[r5],r3               /* token */
    bset #7,r3
    or r3,r1
    mov.w [r5],r3
    btst #9,r3                     /* 512-tick heartbeat */
    bmne #5,r1
    mov.l #0x1b485,r3
    mov.b r1,[r3]
    popm r2-r5
    rts

    .global fxp_main_voice_status_hook
fxp_main_voice_status_hook:
    mov.l #0x3f87c,r1
    movu.b [r1],r1
    sub #1,r1
    beq.s 1f
    movu.b [r14,r15],r1
    shll #4,r1
1:
    rts

    .global _fxp_main_rf_state
_fxp_main_rf_state:
    mov.l #0x17b54,r14             /* TX_REASON */
    movu.b [r14],r2
    mov.l #3,r1                    /* FXP_LINK_BUSY */
    cmp #0,r2
    beq.s 2f
    cmp #10,r2                     /* VOICE_REASON */
    bne.b 4f
2:
    mov.l #0x822d62,r14            /* TX_ACCEPTED */
    movu.b [r14],r3
    mov.l #0x801324,r14            /* TX_SEQUENCE */
    movu.b [r14],r4
    mov.l #0x8c02b,r14             /* SEND_A_PORT */
    movu.b [r14],r14
    and #8,r14                     /* SEND_A */
    mov.l #2,r1                    /* FXP_LINK_PENDING */
    cmp #0,r2
    beq.b 3f
    cmp #3,r4                      /* TX_SEQUENCE_ON */
    bne.b 4f
    shlr #3,r14
    and r3,r14
    beq.b 4f
    mov.l #1,r1                    /* FXP_LINK_KEYED */
    rts
3:
    or r14,r3
    bne.s 4f
    cmp #8,r4                      /* TX_SEQUENCE_RX */
    bne.s 4f
    mov.l #0,r1                    /* FXP_LINK_IDLE */
4:
    rts

    .section .c2_text,"ax"
    .global fxp_custom_key_by_id_hook
fxp_custom_key_by_id_hook:
    cmp #0xee,r1
    bne.b 1f
    mov.l #_fxp_custom_key_plugins,r1
    rts
1:
    cmp #224,r1
    bra.a _sq9pd_key_by_id_fb

    .global fxp_custom_key_by_code_hook
fxp_custom_key_by_code_hook:
    cmp #0x0596,r1
    bne.b 1f
    mov.l #_fxp_custom_key_plugins,r1
    rts
1:
    cmp #0x58b,r1
    bra.a _sq9pd_key_by_code_fb

    .global fxp_custom_softkey_enable_hook
fxp_custom_softkey_enable_hook:
    movu.b r1,r1
    cmp #0xee,r1
    beq.b 1f
    bra.a _sq9pd_softkey_enable
1:
    mov.l #0x84c6,r14
    movu.b [r14],r14
    mov.l #0,r1
    cmp #0,r14
    stz #1,r1
    rts

    .global fxp_custom_softkey_fmt_hook
fxp_custom_softkey_fmt_hook:
    cmp #0xee,r1
    beq.b 1f
    cmp #224,r1
    bra.a _sq9pd_softkey_fmt_fb
1:
    mov.l #0x84c6,r14
    movu.b [r14],r14
    cmp #0,r14
    beq.b 2f
    mov.l 20[r0],r14
    mov.b #0,[r14]
    mov.l 24[r0],r1
    mov.l #0,r2
    mov.l #11,r3
    sstr.b
    mov.l #1,r1
    rtsd #32
2:
    bra.a _sq9pd_softkey_fmt_e9

    .global _fxp_main_telem_byte
_fxp_main_telem_byte:
    mov.l #0x3f870,r14
    mov.b 15[r14],r2
    and #6,r2
    cmp #2,r2
    bne.b 1f
    /* During active RF TX (TX_REASON != 0), interleave live PO (101..126),
     * live SWR (0xA0..0xBF), and SET power (0..100) at ~50 ms cadence so
     * plugins always show both PO and SWR regardless of front-panel meter. */
    mov.l #0x17b54,r3
    movu.b [r3],r3
    cmp #0,r3
    beq.b 7f
    mov.l [r14],r2
    shlr #9,r2
    and #3,r2
    cmp #3,r2
    beq.b 1f
    cmp #1,r2
    beq.b 8f
    /* Live PO meter: r1 = spa_present (0/1) on entry */
    mov.l #_stock_meter_po,r14
    cmp #0,r1
    beq.b 9f
    mov.l #_stock_meter_po_spa,r14
9:
    jsr r14
    movu.b r1,r1
    mul #26,r1
    shlr #8,r1
    min #25,r1
    add #101,r1
    rts
8:
    /* Live SWR meter during TX (channel 1 -> 0xA0..0xBF) */
    push.l r6
    mov.l #1,r6
    cmp #0,r1
    beq.b 5f
    mov.l #_stock_meter_swr_spa,r14
    bra.b 4f
7:
    mov.l [r14],r2
    btst #10,r2
    bne.b 2f
1:
    bsr.a _stock_tx_power
    and #0x7f,r1
    rts
2:
    push.l r6
    shlr #11,r2
    and #3,r2
    mov.l r2,r6
    cmp #2,r6
    bne.b 3f
    mov.l #0x505b,r14
    movu.b [r14],r1
    shlr #1,r1
    bra.b 6f
3:
    mov.l #_stock_meter_alc,r14
    cmp #0,r6
    beq.b 4f
    cmp #0,r1
    beq.b 5f
    mov.l #_stock_meter_swr_spa,r14
    cmp #1,r6
    beq.b 4f
    mov.l #_stock_meter_vdd_spa,r14
    bra.b 4f
5:
    mov.l #_stock_meter_swr,r14
    cmp #1,r6
    beq.b 4f
    mov.l #_stock_meter_vdd,r14
4:
    jsr r14
    movu.b r1,r1
    shlr #3,r1
6:
    min #31,r1
    shll #5,r6
    or r6,r1
    or #0x80,r1
    rtsd #4,r6-r6

    .section .c4_text,"ax"
    .global fxp_bridge_hri_hook
fxp_bridge_hri_hook:
    mov.l 12[r0],r1
    movu.b 1[r1],r14
    cmp #0x5a,r14
    bne.b 1f
    add #6,r1
    movu.w 4[r0],r2
    bsr.a _fxp_bridge_hri_z
    bra.a stock_hri_ret
1:
    movu.w 4[r0],r1
    cmp #0,r1
    ble.b 2f
    bra.a stock_hri_nz
2:
    bra.a stock_hri_copy

    .global fxp_sci1_rx_e9_hook
fxp_sci1_rx_e9_hook:
    cmp #0xe9,r14
    beq.b 1f
    cmp #240,r14
    beq.b 2f
    bra.a stock_sci1_rx_err
1:
    mov.l #0x3d222,r14
    mov.w #270,[r14]
    bra.a stock_sci1_rx_done
2:
    bra.a stock_sci1_rx_f0

    .global fxp_m2d_len_e9_hook
fxp_m2d_len_e9_hook:
    cmp #0xe9,r1
    beq.b 1f
    cmp #32,r1
    beq.b 2f
    bra.a stock_m2d_len_miss
1:
    mov.w #270,4[r0]
    bra.a stock_m2d_len_cmp
2:
    bra.a stock_m2d_len_20

    .global fxp_d2m_rxlen_e9_hook
fxp_d2m_rxlen_e9_hook:
    cmp #0xe9,r1
    beq.b 1f
    cmp #240,r1
    beq.b 2f
    bra.a stock_d2m_rxlen_miss
1:
    mov.w #270,4[r0]
    bra.a stock_d2m_rxlen_cmp
2:
    bra.a stock_d2m_rxlen_f0

    .global fxp_d2m_opset_e9_hook
fxp_d2m_opset_e9_hook:
    cmp #0xe9,r1
    beq.b 1f
    cmp #240,r1
    beq.b 2f
    bra.a stock_d2m_opset_miss
1:
    mov.w #270,2[r0]
    bra.a stock_d2m_opset_done
2:
    bra.a stock_d2m_opset_f0

    .global fxp_d2m_disp_e9_hook
fxp_d2m_disp_e9_hook:
    cmp #0xe9,r14
    beq.b 1f
    cmp #240,r14
    beq.b 2f
    bra.a stock_e8_return
1:
    mov.l [r0],r1
    bsr.a _fxp_bridge_disp_e9
    bra.a stock_e8_return
2:
    bra.a stock_d2m_disp_f0

    .section .c4_tail,"ax"
    .global fxp_d2m_e9_special_hook
fxp_d2m_e9_special_hook:
    cmp #0xe9,r14
    bne.b 3f
    movu.w 6[r0],r2
    mov.l #270,r14
    cmp r14,r2
    bne.b 1f
    mov.l 12[r0],r1
    bsr.a _fxp_d2m_e9_special_try
    cmp #0,r1
    beq.b 1f
    mov.l 28[r0],r1
    mov.b #0,[r1]
    bra.a stock_d2m_e9_cleanup
1:
    mov.l 12[r0],r1
    movu.b [r1],r14
    bra.a sq9pd_e9_legacy
3:
    bra.a stock_d2m_e9_non_e9

    .global fxp_m2d_handoff_success_hook
fxp_m2d_handoff_success_hook:
    /* Ignore non-bridge frames; only the active E9 may set success. */
    mov.l #0x1ad46,r14
    movu.b [r14],r1
    cmp #0xe9,r1
    bne.b .L316g_handoff_done
    mov.l #0x85f34d,r14
    bset #6,[r14].b
.L316g_handoff_done:
    mov.l #0x3c8ef,r14
    bra.a stock_m2d_handoff_success_return

    .global _fxp_main_service_v316g
_fxp_main_service_v316g:
    pushm r6-r15
    mov.l #0x85f010,r10
    mov.l #0x3f870,r14
    mov.l [r14],r8
    shlr #7,r8
    movu.b 4[r10],r11
    cmp #0,r11
    beq.w .L316g_off
    movu.b 6[r10],r11
    movu.b 7[r10],r6
    cmp r6,r11
    bne.b .L316g_pending
    mov.b #0,829[r10]
.L316g_pending:
    movu.b 829[r10],r12
    and #0x80,r12
    cmp #0,r12
    beq.w .L316g_normal
    movu.b 829[r10],r14
    and #0x40,r14
    cmp #0,r14
    beq.w .L316g_pending_failure
    movu.b 7[r10],r6
    add #1,r6
    mov.b r6,7[r10]
    movu.b 5[r10],r13
    cmp #0,r13
    beq.b .L316g_success_no_credit
    sub #1,r13
    mov.b r13,5[r10]
.L316g_success_no_credit:
    mov.b #0,829[r10]
    mov.b r8,1107[r10]
    bra.w .L316g_normal
.L316g_pending_failure:
    mov.l #0x3c8ef,r14
    movu.b [r14],r14
    cmp #0,r14
    bne.w .L316g_wait_pending
    mov.l #0x3c8f0,r14
    mov.b #0,[r14]
    mov.b #0,829[r10]
    bra.w .L316g_normal
.L316g_wait_pending:
    movu.b 5[r10],r13
    mov.b #0,5[r10]
    mov.l #1,r7
    bra.w .L316g_call_service
.L316g_normal:
    movu.b 5[r10],r13
    cmp #0,r13
    beq.b .L316g_credit_zero
    mov.b r8,1107[r10]
    bra.b .L316g_queue
.L316g_credit_zero:
    mov.l #0x85f463,r14
    movu.b [r14],r14
    mov.l r8,r7
    sub r14,r7
    and #0xff,r7
    cmp #234,r7
    bgtu.b .L316g_recover_credit
    bra.b .L316g_queue
.L316g_recover_credit:
    mov.b #1,5[r10]
.L316g_queue:
    movu.b 6[r10],r11
    movu.b 7[r10],r6
    cmp r6,r11
    beq.w .L316g_call_old
    movu.b 5[r10],r13
    cmp #0,r13
    beq.w .L316g_call_old
    mov.l #0x3c8ef,r14
    movu.b [r14],r14
    cmp #0,r14
    bne.w .L316g_call_old
    bsr.a _stock_sci1_tend_ready
    cmp #0,r1
    beq.w .L316g_tend_false
    movu.b 7[r10],r6
    movu.b 5[r10],r13
    bsr.a _fxp_main_service
    movu.b 4[r10],r14
    cmp #0,r14
    beq.w .L316g_off_clear
    movu.b 7[r10],r11
    cmp r6,r11
    beq.w .L316g_clear_meta
    mov.l #0x3c8f0,r14
    movu.b [r14],r14
    cmp #0,r14
    beq.w .L316g_sync_success
    mov.b r6,7[r10]
    mov.b r13,5[r10]
    mov.b #0x80,829[r10]
    bra.a .L316g_exit
.L316g_sync_success:
    mov.b #0,829[r10]
    bra.a .L316g_exit
.L316g_clear_meta:
    mov.b #0,829[r10]
    bra.a .L316g_exit
.L316g_tend_false:
    movu.b 5[r10],r13
    mov.b #0,5[r10]
.L316g_call_suppressed:
    mov.l #1,r7
    bra.a .L316g_call_service
.L316g_call_old:
    mov.l #0,r7
.L316g_call_service:
    bsr.a _fxp_main_service
    movu.b 4[r10],r14
    cmp #0,r14
    beq.w .L316g_off_clear
    cmp #0,r7
    beq.b .L316g_exit
    mov.b r13,5[r10]
    bra.a .L316g_exit
.L316g_off:
    mov.b #0,829[r10]
    bra.b .L316g_call_old
.L316g_off_clear:
    mov.b #0,829[r10]
.L316g_exit:
    popm r6-r15
    rts

    /* Keep legacy 7-byte E9 for SWR SCAN unless the MAIN bridge is open. */
    .global fxp_sci1_rx_e9_early_hook
fxp_sci1_rx_e9_early_hook:
    mov.l #0x8515,r15
    mov.b #1,[r15]
    bra.a fxp_sci1_rx_e9_hook

    .section .c2_tail,"ax"
    .global fxp_main_20_periodic_hook
fxp_main_20_periodic_hook:
    bsr.a _fxp_main_20_periodic_should_send
    cmp #0,r1
    beq.b .L20_periodic_skip
    bra.a stock_20_builder
.L20_periodic_skip:
    rts

    .section .payload_tail,"ax"
    .global fxp_main_command_v316i_hook
fxp_main_command_v316i_hook:
    push.l r1
    bsr.a _fxp_main_desktop_idle_dispatch
    pop r1
    bsr.a _fxp_main_command
    bra.a stock_e8_return

    /* r15 is saved by the SCI1 RXI prologue before this gate check. */
    .global fxp_sci1_rx_e9_gate_hook
fxp_sci1_rx_e9_gate_hook:
    mov.l #_fxp_bridge_gate_addr,r15
    mov.l [r15],r15
    movu.b [r15],r15
    cmp #0,r15
    bne.b 1f
    bra.a stock_sci1_rx_e9_legacy
1:
    bra.a fxp_sci1_rx_e9_early_hook
