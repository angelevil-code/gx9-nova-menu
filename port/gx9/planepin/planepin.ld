ENTRY(planepin_install)
/* T147 module image.  This is a MODULE, not a standalone payload: whatever links it
 * (NOVAHOLD today) supplies the entry, the card I/O and the arm/disarm calls.  The base
 * only has to be somewhere inside the memplan payload slot; 0x00A13000 is NOVAHOLD's
 * anchor, so the unicorn test loads the module exactly where it would really live.
 *
 * Nothing here assumes the base: all accesses are PC-relative (no .got, no absolute
 * statics), which is why the real payload can move it freely.
 */
SECTIONS {
  . = 0x00A13000;
  .text : { *(.text*) *(.rodata*) }
  .data : { *(.data*) }
  .bss  : { __bss_start = .; *(.bss*) *(COMMON) __bss_end = .; }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.note*) *(.comment) }
}
