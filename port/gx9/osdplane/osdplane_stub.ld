/* osdplane_stub.ld -- assemble the trampoline at its final address.
 * 0x03E9F0C8 is the loader-hook padding right after NOVAHOLD's 48-byte swap stub
 * (the same slot planepin uses; the two modules are mutually exclusive there).
 */
ENTRY(op_stub)
SECTIONS {
  . = 0x03E9F0C8;
  .stubv : { *(.stubv) }
  /DISCARD/ : { *(.ARM.attributes) *(.note*) *(.comment) *(.ARM.exidx*) }
}
