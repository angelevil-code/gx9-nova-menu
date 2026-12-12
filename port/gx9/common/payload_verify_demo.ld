/* payload_verify_demo.ld -- build the demo as a REAL GXLD image (head + entry at +8).
 *
 * Mirrors the shape of port/gx9/nova_payload_gx9.ld: 8-byte GXLD head, then the entry, and the
 * size word is the distance from the base to the end of the image (the real script pads up to
 * that word; the harness does the same).  No .data / .bss: the demo must prove that a payload
 * embedding payload_verify.c needs neither.
 */
ENTRY(entry)
SECTIONS {
  . = 0x00A13000;
  .hdr : { LONG(0x444c5847) LONG(__image_end - 0x00A13000) }
  .text : { *(.text.entry) *(.text*) *(.rodata*) }
  . = ALIGN(4);
  __image_end = .;
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) *(.llvm_addrsig) }
}
