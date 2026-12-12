/* proof.ld — same shape as repo/developer/nova.ld, minimal: text at NOVA's base. */
ENTRY(proof_entry)
SECTIONS
{
  . = 0x0080c000;
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  . = ALIGN(4);
  .data : { *(.data*) *(.bss*) *(COMMON) }
  _end = .;
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) }
}
