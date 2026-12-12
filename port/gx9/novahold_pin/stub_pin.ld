/* stub_pin.ld -- the two trampolines are assembled AT their final addresses.
 *
 * Why absolute: the stub is 28 bytes for 104/2 = 52 bytes of budget.  A
 * position-independent stub needs a literal for the continuation as well
 * (`ldr rX,=cont ; bx rX` = 8 B) and does not fit.  Assembling at 0x03E9F0C8 makes
 * `b.w <site+4>` a plain PC-relative branch (4 B) and the hook pointer the only
 * literal.  install() re-derives both continuations from the assembled bytes, so a
 * blob moved to any other address is refused, not silently mis-branched.
 */
ENTRY(pp_stub_v_start)

SECTIONS {
  . = 0x03E9F0C8;                       /* right after NOVAHOLD's 48 B swap stub */
  .stubv : { *(.stubv) }

  . = 0x03E9F0E4;
  .stubs : { *(.stubs) }

  /DISCARD/ : { *(.ARM.attributes) *(.note*) *(.comment) *(.ARM.exidx*) }
}
