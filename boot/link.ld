ENTRY(fil_entry)
SECTIONS {
  . = 0x40000000;
  .text : { *(.text.entry) *(.text .text.*) }
  ASSERT(. <= 0x40010000, "code overlaps NX data")
  . = 0x40010000;
  .rodata : { *(.rodata .rodata.*) }
  ASSERT(. <= 0x40020000, "constants overlap writable region")
  . = 0x40020000;
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.* COMMON) }
  ASSERT(. <= 0x40100000, "bss overlaps mailboxes")
  /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) *(.llvm_addrsig) }
}
