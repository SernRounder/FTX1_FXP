OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(app_main)

SECTIONS
{
    . = 0x607E8B40;
    __v3_app_start = .;
    .text : { *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .data : { *(.data .data.*) }
    __v3_app_load_end = .;
    . = ALIGN(8);
    __v3_bss_start = .;
    .bss (NOLOAD) : { *(.bss .bss.*) *(COMMON) }
    __v3_bss_end = .;
    /* Names consumed by the in-app PROBE body; they alias its v3 image bounds. */
    __fxa_start = __v3_app_start;
    __fxa_bss_end = __v3_bss_end;
    ASSERT(__v3_bss_end <= 0x608A8B40, "v3 application exceeds the B0 span")
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.extab*) *(.ARM.exidx*) *(.ARM.attributes) }
}
