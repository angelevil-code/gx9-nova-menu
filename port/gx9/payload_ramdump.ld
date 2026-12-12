/* Link the RAM-dump payload so that its whole image is contiguous from
 * 0x00A13008 (the loader calls base+8 with the 8-byte "GXLD" header before it). */
SECTIONS
{
  . = 0x00A13008;
  .text : { *(.text*) }
  .rodata : { *(.rodata*) }
  .data : { *(.data*) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes*) *(.comment*) *(.bss*) *(.note*) }
}
