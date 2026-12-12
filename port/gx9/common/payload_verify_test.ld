/* payload_verify_test.ld -- link layout for the unicorn harness only.
 *
 * The production payload linker script (port/gx9/nova_payload_gx9.ld) pins the image at
 * 0x00A13000 behind a GXLD head.  This one is simpler on purpose: the harness loads the flat
 * image at 0x00B00000 (a free RAM window, unused by every payload/test in this repo) and calls
 * the symbols directly, so there is no header, no .data copy and no runtime setup to get wrong.
 *
 * Sections: .text (functions), .rodata (the 64-byte CRC table), .bss (the selftest's 80-byte
 * scratch buffer; unicorn maps zeroed memory, so no clearing code is needed).
 * .ARM.exidx is discarded exactly as the real payload script discards it -- without this the
 * link would still succeed but the flat image would carry 8 dead bytes per function.
 */
SECTIONS {
  . = 0x00B00000;
  .text   : { *(.text*) }
  .rodata : { *(.rodata*) *(.data.rel.ro*) }
  .data   : { *(.data*) }
  . = ALIGN(4);
  __bss_start = .;
  .bss    : { *(.bss*) *(COMMON) }
  . = ALIGN(4);
  __bss_end = .;
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) *(.llvm_addrsig) }
}
