OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(fsx_v3_module_entry)

SECTIONS
{
    . = 0x60904780;
    __v3_module_start = .;
    .v3_image : {
        KEEP(*(.text.v3_task_entry))
        KEEP(*(.text.v3_vfp_call))
        KEEP(*(.text.font_service_get))
        KEEP(*(.text.shell_service_get))
        *(.text .text.*)
        *(.second_code .second_code.*)
        *(.rodata .rodata.*)
        *(.second_rodata .second_rodata.*)
        *(.data .data.*)
    }
    __v3_image_end = .;
    . = ALIGN(8);
    __v3_bss_start = .;
    .v3_bss (NOLOAD) : {
        *(.bss .bss.*)
        *(COMMON)
    }
    __v3_bss_end = .;
    ASSERT(__v3_image_end <= 0x6091C780, "v3 runtime image exceeds reserved B1 module slot")
    ASSERT(__v3_bss_end <= 0x6091C780, "v3 runtime BSS exceeds reserved B1 module slot")
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.extab*) *(.ARM.exidx*) *(.ARM.attributes) }
}
