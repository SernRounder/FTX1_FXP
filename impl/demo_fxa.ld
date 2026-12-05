OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(fxa_entry)

SECTIONS
{
    . = 0x607E8B40;
    __fxa_start = .;
    .text : {
        KEEP(*(.text.fxa_entry))
        *(.text .text.*)
    }
    .rodata : ALIGN(4) {
        *(.rodata .rodata.*)
    }
    .data : ALIGN(4) {
        *(.data .data.*)
    }
    . = ALIGN(4);
    __fxa_load_end = .;
    .bss (NOLOAD) : ALIGN(4) {
        __fxa_bss_start = .;
        *(.bss .bss.*)
        *(COMMON)
        . = ALIGN(4);
        __fxa_bss_end = .;
    }
    ASSERT(__fxa_bss_end <= 0x608A8B40, "FXA exceeds B0 768 KiB limit")

    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.extab*) *(.ARM.exidx*) *(.ARM.attributes) }
}
