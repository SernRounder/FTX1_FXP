.syntax unified
.arm
.fpu neon

.section .text.v3_task_entry,"ax",%progbits
.align 2
.global fsx_v3_task_entry
.type fsx_v3_task_entry,%function
fsx_v3_task_entry:
    push {r4, r5, r6, lr}
    sub sp, sp, #8
    mov r4, r0
    mov r1, sp
    bl fsx_v3_task_prepare
    cmp r0, #0
    beq 1f
    mov r5, sp
    ldr r0, [r5]
    bic r0, r0, #7
    mov sp, r0
    ldr r0, =fsx_v3_task_run
    mov r1, r4
    bl fsx_v3_vfp_call
    mov sp, r5
1:
    mov r0, r4
    bl fsx_v3_task_finish
    add sp, sp, #8
    pop {r4, r5, r6, lr}
    ldr pc, =0x60479894
.size fsx_v3_task_entry, .-fsx_v3_task_entry

/* Safe per-task NEON/VFPv3-D32 wrapper: registers current NORTi task in the
 * resident vfp_state table (passed via fsx_v3_vfp_state_ptr) for automatic
 * d0-d31 + fpscr save/restore across NORTi IRQ/SVC/EXT task switches.
 * Falls back to stack d0-d31 preservation if vfp_state is null/uninitialized
 * or NORTi curr_tid == 0. */
.section .text.v3_vfp_call,"ax",%progbits
.align 2
.global fsx_v3_vfp_call
.type fsx_v3_vfp_call,%function
fsx_v3_vfp_call:
    push {r4-r10, lr}
    mov r8, r0
    mov r9, r1
    ldr r4, =fsx_v3_vfp_state_ptr
    ldr r4, [r4]
    cmp r4, #0
    beq .Lvfp_single
    ldr r0, [r4, #0]
    ldr r1, =0x56465032          /* "VFP2" */
    cmp r0, r1
    bne .Lvfp_single
    ldr r0, =0x608bfe10          /* NORTi curr_tid */
    ldrb r5, [r0]
    cmp r5, #0
    beq .Lvfp_single

    mrs r7, cpsr
    cpsid i

    /* Already registered on this tid (nested call)? */
    add r3, r4, #0x20
    ldrb r6, [r3, r5]
    cmp r6, #6
    blo .Lvfp_nested

    /* Allocate a free VFP slot 0..5 */
    add r3, r4, #0x14
    mov r6, #0
.Lvfp_find_slot:
    ldrb r0, [r3, r6]
    cmp r0, #0
    beq .Lvfp_got_slot
    add r6, r6, #1
    cmp r6, #6
    blo .Lvfp_find_slot
    msr cpsr_c, r7
    b .Lvfp_single

.Lvfp_got_slot:
    ldr r10, [r4, #4]            /* active_cnt */
    cmp r10, #0
    bne .Lvfp_already_on

    /* First active VFP task: save stock CPACR & FPEXC and enable VFP/NEON */
    mrc p15, 0, r0, c1, c0, 2
    str r0, [r4, #0x0c]
    orr r1, r0, #0x00f00000
    mcr p15, 0, r1, c1, c0, 2
    isb
    mrc p15, 0, r1, c1, c0, 2
    tst r1, #0x00f00000
    beq .Lvfp_no_hw
    vmrs r0, fpexc
    str r0, [r4, #0x10]
    mov r1, #0x40000000
    vmsr fpexc, r1
    b .Lvfp_claim_slot

.Lvfp_already_on:
    /* Ensure VFP is enabled, then flush previous hardware owner if different */
    mrc p15, 0, r1, c1, c0, 2
    orr r1, r1, #0x00f00000
    mcr p15, 0, r1, c1, c0, 2
    isb
    mov r1, #0x40000000
    vmsr fpexc, r1

    ldr r0, [r4, #8]             /* owner_tid */
    cmp r0, #0
    beq .Lvfp_claim_slot
    cmp r0, r5
    beq .Lvfp_claim_slot
    and r0, r0, #0xff
    add r3, r4, #0x20
    ldrb r2, [r3, r0]            /* s_old */
    cmp r2, #6
    bhs .Lvfp_claim_slot
    add r12, r4, #0x120
    add r12, r12, r2, lsl #8
    add r12, r12, r2, lsl #4
    vmrs r2, fpscr
    str r2, [r12], #8
    vstmia r12!, {d0-d15}
    vstmia r12!, {d16-d31}

.Lvfp_claim_slot:
    mov r0, #1
    add r3, r4, #0x14
    strb r0, [r3, r6]            /* slot_used[s] = 1 */
    add r3, r4, #0x20
    strb r6, [r3, r5]            /* tid_to_slot[cur_tid] = s */
    str r5, [r4, #8]             /* owner_tid = cur_tid */
    add r10, r10, #1
    str r10, [r4, #4]            /* active_cnt++ */
    mov r0, #0
    vmsr fpscr, r0
    msr cpsr_c, r7

    mov r0, r9
    blx r8
    mov r9, r0

    mrs r7, cpsr
    cpsid i
    mov r0, #0xff
    add r3, r4, #0x20
    strb r0, [r3, r5]            /* tid_to_slot[cur_tid] = 0xFF */
    mov r0, #0
    add r3, r4, #0x14
    strb r0, [r3, r6]            /* slot_used[s] = 0 */
    ldr r1, [r4, #8]
    cmp r1, r5
    streq r0, [r4, #8]           /* if owner_tid == cur_tid: owner_tid = 0 */
    ldr r10, [r4, #4]
    subs r10, r10, #1
    movmi r10, #0
    str r10, [r4, #4]
    bne .Lvfp_leave_done
    ldr r0, [r4, #0x10]
    vmsr fpexc, r0
    ldr r0, [r4, #0x0c]
    mcr p15, 0, r0, c1, c0, 2
    isb
.Lvfp_leave_done:
    msr cpsr_c, r7
    mov r0, r9
    pop {r4-r10, pc}

.Lvfp_nested:
    msr cpsr_c, r7
    vmrs r6, fpscr
    vpush {d0-d15}
    vpush {d16-d31}
    mov r3, #0
    vmsr fpscr, r3
    mov r0, r9
    blx r8
    vpop {d16-d31}
    vpop {d0-d15}
    vmsr fpscr, r6
    pop {r4-r10, pc}

.Lvfp_no_hw:
    msr cpsr_c, r7
    mov r0, r9
    blx r8
    pop {r4-r10, pc}

.Lvfp_single:
    mrc p15, 0, r4, c1, c0, 2
    orr r3, r4, #0x00f00000
    mcr p15, 0, r3, c1, c0, 2
    isb
    mrc p15, 0, r3, c1, c0, 2
    tst r3, #0x00f00000
    beq 1f
    vmrs r5, fpexc
    mov r3, #0x40000000
    vmsr fpexc, r3
    vmrs r6, fpscr
    vpush {d0-d15}
    vpush {d16-d31}
    mov r3, #0
    vmsr fpscr, r3
    mov r0, r9
    blx r8
    vpop {d16-d31}
    vpop {d0-d15}
    vmsr fpscr, r6
    vmsr fpexc, r5
    mcr p15, 0, r4, c1, c0, 2
    isb
    pop {r4-r10, pc}
1:
    mov r0, r9
    blx r8
    pop {r4-r10, pc}
.size fsx_v3_vfp_call, .-fsx_v3_vfp_call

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
