.syntax unified
.arm
.fpu neon

.section .text.probe_norti_task_entry,"ax",%progbits
.global probe_norti_task_entry
.type probe_norti_task_entry,%function
probe_norti_task_entry:
    push {r4, r5, lr}
    sub sp, sp, #8
    mov r4, r0
    mov r1, sp
    bl probe_task_prepare
    cmp r0, #0
    beq 1f
    mov r5, sp
    ldr r0, [r5]
    bic r0, r0, #7
    mov sp, r0
    ldr r0, =probe_task_body
    mov r1, r4
    blx r0
    mov sp, r5
1:
    mov r0, r4
    bl probe_task_finish
    add sp, sp, #8
    pop {r4, r5, lr}
    ldr r12, =0x60479894
    blx r12
2:
    b 2b
.size probe_norti_task_entry, .-probe_norti_task_entry
