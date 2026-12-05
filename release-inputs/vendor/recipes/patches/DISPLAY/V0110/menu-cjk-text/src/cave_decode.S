@ FTX-1 DISPLAY V0110 text-code expansion: shared core and entry stubs.
@ Assembled by apply_cjk_text.py; @@SECTION markers and __PLACEHOLDERS__ are
@ substituted there.  ARM mode, little-endian.
@
@ Register contract of decode_core: r0 = 16-bit unit array, r1 = unit count.
@ Returns r1 = compacted count.  A 0x0080/0x009F unit followed by a unit below
@ 0x100 whose table entry is non-zero becomes one Unicode code point (2 units
@ shrink to 1).  Everything else is copied unchanged.  The array must be
@ writable because output is compacted in place.

@@SECTION cave0
cave0:                              @ original 0x60423D64 entry
    push {r0-r12, lr}
    ldr r0, [sp, #4]                @ saved r1: unit array
    ldr r1, [sp, #8]                @ saved r2: unit count
    bl #{CORE}
    str r1, [sp, #8]                @ write compacted count back to saved r2
    pop {r0-r12, lr}
    push {r0-r12, lr}               @ replay the original prologue
    b #{RETURN}

@@SECTION cavea
caveA:                              @ 0x6042C8F8 call to 0x604243D4
    push {r0-r12, lr}
    ldr r0, [sp, #4]
    ldr r1, [sp, #8]
    bl #{CORE}
    str r1, [sp, #8]
    pop {r0-r12, lr}
    b #{A_TAIL}                     @ lr was restored to 0x6042C8FC

@@SECTION core
decode_core:
    mov r5, r0                      @ r5 = write pointer
    mov r2, #0                      @ r2 = read index
    movw r7, #{TABLE80_L}
    movt r7, #{TABLE80_H}
    movw r12, #{TABLE9F_L}
    movt r12, #{TABLE9F_H}
loop:
    cmp r2, r1
    bge done
    add r4, r0, r2, lsl #1
    ldrh r4, [r4]
    cmp r4, #0x80
    beq decode
    cmp r4, #0x9f
    bne copy
decode:
    add r6, r2, #1
    cmp r6, r1
    bge copy
    add r6, r0, r6, lsl #1
    ldrh r6, [r6]
    cmp r6, #0x100                  @ index must be one byte
    bhs copy
    cmp r4, #0x80
    bne is9f
    mov r8, r7
    b lookup
is9f:
    mov r8, r12
    cmp r6, #{TABLE9F_MAX}          @ 0x9F table only spans indices 0x21..0x7E
    bhs copy
lookup:
    add r8, r8, r6, lsl #1
    ldrh r9, [r8]
    cmp r9, #0                      @ unassigned index: pass both units
    beq copy
    strh r9, [r5], #2
    add r2, r2, #2
    b loop
copy:
    strh r4, [r5], #2
    add r2, r2, #1
    b loop
done:
    sub r1, r5, r0
    lsr r1, r1, #1
    bx lr

@@SECTION caveb
caveB:                              @ 0x604758E4 ldrb r0,[r4] in 0x604758BC
    ldrb r0, [r4]                   @ r4=src byte*, r5=dst u16*, r7=flag*
    cmp r0, #0x80
    beq try_pair
    cmp r0, #0x9f
    bne replay
try_pair:
    ldrb r1, [r4, #1]               @ candidate index
    cmp r0, #0x9f                   @ 0x9F table is 254 B (indices 0x21..0x7E)
    bne bindex_ok
    cmp r1, #0x7f                   @ index >= 0x7F would read past the table
    bhs replay
bindex_ok:
    movw r2, #{TABLE80_L}
    movt r2, #{TABLE80_H}
    movw r3, #{TABLE9F_L}
    movt r3, #{TABLE9F_H}
    cmp r0, #0x80
    movne r2, r3
    add r2, r2, r1, lsl #1
    ldrh r2, [r2]
    cmp r2, #0
    beq replay
    strb r8, [r7]                   @ original multibyte flag
    add r4, r4, #2
    strb r2, [r5]                   @ little-endian code point
    lsr r3, r2, #8
    strb r3, [r5, #1]
    add r5, r5, #2
    b #{B_STORE}
replay:
    ldrb r0, [r4]
    b #{B_REPLAY}
