.syntax unified
.arm
.fpu vfpv3-d16

.section .text.v3_task_entry,"ax",%progbits
.align 2
.global fsx_v3_task_entry
.type fsx_v3_task_entry,%function
fsx_v3_task_entry:
    push {r4, r5, lr}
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
    pop {r4, r5, lr}
    ldr pc, =0x60479894
.size fsx_v3_task_entry, .-fsx_v3_task_entry

/* Preserve the VFPv3-D16 caller state around each plugin-owned task callback. */
.section .text.v3_vfp_call,"ax",%progbits
.align 2
.global fsx_v3_vfp_call
.type fsx_v3_vfp_call,%function
fsx_v3_vfp_call:
    push {r4-r8, lr}
    mov r8, r0
    mov r7, r1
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
    mov r3, #0
    vmsr fpscr, r3
    mov r0, r7
    blx r8
    vpop {d0-d15}
    vmsr fpscr, r6
    vmsr fpexc, r5
    mcr p15, 0, r4, c1, c0, 2
    isb
    pop {r4-r8, pc}
1:
    mov r0, r7
    blx r8
    pop {r4-r8, pc}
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
