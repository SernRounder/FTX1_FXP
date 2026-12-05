OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(fsx_entry)

SECTIONS
{
    . = 0x606C2FBC;
    __fsx_start = .;
    .stub_payload : {
        KEEP(*(.stub_hooks))
        *(.text .text.*)
        *(.rodata .rodata.*)
        *(.stub_restore_stack)
        *(.stub_data_ext)
        *(.data .data.*)
    }
    __fsx_end = .;
    ASSERT(__fsx_end <= 0x606CD3C0, "FSX code/data overlaps reserved tail")

    . = 0x6052C670;
    __fsx_second_start = .;
    .second_payload : {
        KEEP(*(.second_code))
        KEEP(*(.second_code.*))
        KEEP(*(.second_rodata))
        KEEP(*(.second_rodata.*))
    }
    __fsx_second_end = .;
    ASSERT(__fsx_second_start == 0x6052C670, "Cold code load address changed")
    ASSERT((__fsx_second_end - __fsx_second_start) <= 0x28DA,
           "Cold code must leave at least 512 bytes free in its original image window")
    ASSERT(__fsx_second_end <= 0x6052F14A, "FSX second code overlaps next stock resource")
    ASSERT((__fsx_second_end - __fsx_second_start) <= 0x2ADA,
           "Cold code exceeds the SWAP.BIN reserved payload or original image window")

    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.extab*) *(.ARM.exidx*) *(.ARM.attributes) }
}
