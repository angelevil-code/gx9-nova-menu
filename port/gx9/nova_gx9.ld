ENTRY(nova_entry)
/* NOVA-GX9: NOVA.BIN layout for the GX9 memory plan (T05/T06).
 *
 * Anchor comes from out/gx9_memplan.json -> layout.payload_base = 0x00A13000.
 * It is NOT 0x9F0000: that is the start of the hole / the GX9 FAR pool, not the
 * payload anchor.  The hole is [0x009F0000, 0x00C40000); postboot1 is loaded at
 * 0x00C40000, so _end must stay strictly below it.
 *
 * Sibling script: nova_payload_gx9.ld (GXLD header, the file the loader reads).
 * Both are hard-coded to the same memplan anchor; port/gx9/build-tree.sh refuses
 * to build if either script drifts from out/gx9_memplan.json.
 *
 * Layout rules are unchanged from the GX80 dag: .data runs OUTSIDE the file
 * image (VMA after the image, LMA inside it) and is copied by nova_entry, so the
 * loader's re-copy only rewrites code, constants and the .data initialiser.
 */
SECTIONS {
  . = 0x00A13000;
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  .loadmark : { KEEP(*(.loadmark)) }
  . = ALIGN(4); __data_load = .;
  .data ALIGN(__data_load + SIZEOF(.data), 64) : AT(__data_load) {
    __data_start = .; *(.data*) . = ALIGN(4); __data_end = .; }
  ASSERT(__data_end - __data_start <= 0x2000, ".data grew past its 8 KiB slot: raise the gap in the linker scripts")
  . = ALIGN(4); __bss_start = .; .bss : { *(.bss*) *(COMMON) } . = ALIGN(4); __bss_end = .; _end = .;
  /* memplan slot_end = 0x00B33000: journal at 0xB1D800, stub at 0xB1EF00, scratch ends 0xB33000 */
  ASSERT(_end <= 0x00B33000, "GX9 payload crosses memplan slot_end 0xB33000 (journal/stub/scratch live there)")
  /* the hard hole bound: postboot1 starts at 0xC40000 */
  ASSERT(_end < 0x00C40000, "GX9 payload crosses the hole end 0xC40000 (postboot1 image starts there)")
  /* FAR pool moved from GX80 0x7DD300 to GX9 memplan layout.far_base = 0x009F0000,
   * and must end before the payload anchor. */
  .far 0x009F0000 (NOLOAD) : { __far_start = .; *(.far) . = ALIGN(4); __far_end = .; }
  ASSERT(__far_end <= 0x00A13000, "GX9 FAR pool runs into the payload anchor 0xA13000")
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) }
}
