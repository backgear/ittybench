/* ittybench MPS2 map; copy the firmware's .RamFunc with initialized data. */
MEMORY { FLASH (rx) : ORIGIN = 0x00000000, LENGTH = 4M
         RAM (rwx)  : ORIGIN = 0x20000000, LENGTH = 4M }
ENTRY(Reset_Handler)
SECTIONS {
  .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
  .ARM.exidx : { *(.ARM.exidx*) } > FLASH
  _sidata = .;
  .data : AT(_sidata) {
    /* Keep the data boundary distinct from the first function for profiling. */
    _sdata = .; BYTE(0); . = ALIGN(4);
    *(.RamFunc*) *(.data*) . = ALIGN(4); _edata = .;
  } > RAM
  .bss : {
    _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4);
    _ebss = .; end = .; _end = .;
  } > RAM
  _estack = ORIGIN(RAM) + LENGTH(RAM);
}
