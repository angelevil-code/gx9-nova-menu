ENTRY(fwdisp_entry)
/* GX9 variant of repo/developer/fwdisp.ld: the card dispatcher is a:\\GX9LDR.BIN, read by the
 * GX9 loader stub (0x03E9F000) to 0x00A13000 and entered at +9, exactly like GX80LDR.BIN at
 * 0x800000 on the GX80.  Same 2 KiB reservation at the start of the payload (nova_payload.ld). */
SECTIONS { . = 0x00A13000;
  .hdr  : { LONG(0x444c5847) LONG(__end - 0x00A13000) }
  .text : { *(.text.entry) *(.text*) *(.rodata*) *(.data*) *(.bss*) *(COMMON) }
  . = ALIGN(4); __end = .;
  ASSERT(__end <= 0x00A13800, "dispatcher larger than the 2 KiB reserved at the start of the GX9 payload")
  ASSERT(fwdisp_stub_end - fwdisp_stub_start <= 0xc0, "dispatcher stub > 0xc0")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) } }
