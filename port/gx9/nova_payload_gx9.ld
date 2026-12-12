ENTRY(nova_entry)
/* NOVA-GX9: SD-boot payload layout (a:\GX80LDR.BIN analogue for the GX9 slot).
 *
 * Anchor = out/gx9_memplan.json -> layout.payload_base = 0x00A13000.
 * The 8-byte GXLD header is followed by nova_entry, so the loader enters at
 * 0x00A13009 (Thumb bit).  The first 0x800 bytes are reserved for the header +
 * entry, as upstream does for the card dispatcher.
 *
 * Same hole proof as nova_gx9.ld: [0x009F0000, 0x00C40000), slot_end 0xB33000.
 */
SECTIONS {
  . = 0x00A13000;
  .hdr : { LONG(0x444c5847) LONG(__data_load + (__data_end - __data_start) - 0x00A13000) }
  .text : { *(.text.entry) . = ALIGN(0x800); *(.text*) *(.rodata*) }
  .loadmark : { KEEP(*(.loadmark)) }
  . = ALIGN(4); __data_load = .;
  .data ALIGN(__data_load + SIZEOF(.data), 64) : AT(__data_load) {
    __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; }
  ASSERT(__data_end - __data_start <= 0x2000, ".data grew past its 8 KiB slot: raise the gap in the linker scripts")
  . = ALIGN(4); __bss_start = .; .bss : { *(.bss*) *(COMMON) } . = ALIGN(4); __bss_end = .; _end = .;
  ASSERT(_end <= 0x00B33000, "GX9 payload crosses memplan slot_end 0xB33000 (journal/stub/scratch live there)")
  ASSERT(_end < 0x00C40000, "GX9 payload crosses the hole end 0xC40000 (postboot1 image starts there)")
  /* loader limit measured on the GX80 loader (1 MiB); kept as the outer file bound */
  ASSERT(__data_load + (__data_end - __data_start) - 0x00A13000 <= 0x100000, "payload file > 1 MiB: the loader reads at most 1 MiB")
  .far 0x009F0000 (NOLOAD) : { __far_start = .; *(.far) . = ALIGN(4); __far_end = .; }
  ASSERT(__far_end <= 0x00A13000, "GX9 FAR pool runs into the payload anchor 0xA13000")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) }
}
