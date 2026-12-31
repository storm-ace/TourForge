/* Fictional address map for the CPU emulator only. */
ENTRY(reset)
MEMORY {
    code (rx) : ORIGIN = 0, LENGTH = 60K
    ram (rw) : ORIGIN = 0x20000000, LENGTH = 16K
}
SECTIONS {
    .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > code
    .data : { *(.data*) } > ram
    .bss : { *(.bss*) *(COMMON) } > ram
    ASSERT(SIZEOF(.data) == 0 && SIZEOF(.bss) == 0, "No startup data on virtual board")
}
