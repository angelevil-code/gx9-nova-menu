/* osd_stub.ld -- assemble the visibility trampoline at its final address.
 * 0x03E9F0C8 is the loader-slot padding right after NOVAHOLD's 48-byte swap stub (0x03E9F098);
 * the two stubs together use 76 of the 104 bytes, leaving 28 bytes of 0xFF.
 */
ENTRY(op_stub)
SECTIONS {
  . = 0x03E9F0C8;
  .stubv : { *(.stubv) }
  /DISCARD/ : { *(.ARM.attributes) *(.note*) *(.comment) *(.ARM.exidx*) }
}
