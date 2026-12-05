.syntax unified
.arm
.fpu vfpv3-d16

/*
 * Safe VFPv3-D16 enable without touching 0x60400004 (S4 protected vector):
 *   uint32_t fsx_vfp_enable_asm(uint32_t *fpsid_out);
 */
.section .text.fsx_vfp_enable_asm,"ax",%progbits
.arm
.align 2
.global fsx_vfp_enable_asm
.type fsx_vfp_enable_asm,%function
fsx_vfp_enable_asm:
    push {r4, lr}
    mov r4, r0                      /* save fpsid_out */

    mrc p15, 0, r1, c1, c0, 2       /* r1 = original CPACR */
    orr r2, r1, #0x00F00000
    mcr p15, 0, r2, c1, c0, 2       /* CPACR |= cp10|cp11 */
    isb

    mrc p15, 0, r3, c1, c0, 2       /* read back CPACR */
    and r3, r3, #0x00F00000
    cmp r3, #0x00F00000
    bne .Lvfp_fail_no_vfp

    mov r2, #0x40000000
    vmsr fpexc, r2                  /* FPEXC.EN = 1 */
    isb

    vmrs r2, fpsid                  /* read FPSID */
    cmp r4, #0
    strne r2, [r4]

    /* Smoke test: 1.0f + 1.0f == 2.0f */
    movw r2, #0x0000
    movt r2, #0x3F80                /* 1.0f */
    vmov s0, r2
    vmov s1, r2
    vadd.f32 s2, s0, s1
    vmov r3, s2
    movw r2, #0x0000
    movt r2, #0x4000                /* 2.0f */
    cmp r3, r2
    bne .Lvfp_fail_restore

    mov r0, #1
    pop {r4, pc}

.Lvfp_fail_restore:
    mov r2, #0
    vmsr fpexc, r2
    isb
    mcr p15, 0, r1, c1, c0, 2
    isb
.Lvfp_fail_no_vfp:
    cmp r4, #0
    mov r2, #0
    strne r2, [r4]
    mov r0, #0
    pop {r4, pc}
.size fsx_vfp_enable_asm, .-fsx_vfp_enable_asm

/*
 * Fast 32-byte burst copy from cacheable offscreen buffer to uncached GR1 FB:
 *   void fsx_fast_copy32(void *dst, const void *src, uint32_t words);
 * Integer-only (no VFP instructions), safe regardless of VFP state.
 */
.section .text.fsx_fast_copy32,"ax",%progbits
.arm
.align 2
.global fsx_fast_copy32
.type fsx_fast_copy32,%function
fsx_fast_copy32:
    push {r4-r10, lr}
    cmp r2, #8
    blo .Ltail_words
.Lburst8:
    ldmia r1!, {r3-r10}
    stmia r0!, {r3-r10}
    subs r2, r2, #8
    cmp r2, #8
    bhs .Lburst8
.Ltail_words:
    cmp r2, #0
    beq .Ldone_copy
.Lsingle_word:
    ldr r3, [r1], #4
    str r3, [r0], #4
    subs r2, r2, #1
    bne .Lsingle_word
.Ldone_copy:
    pop {r4-r10, pc}
.size fsx_fast_copy32, .-fsx_fast_copy32
