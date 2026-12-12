/* navsub.ld -- layout of the single-purpose sub-table experiment payload.
 *
 * Same shared GX9 payload layout as navprobe2/navset: GXLD header + .text at 0x00A13000,
 * .data copied by init_mem(), .bss after it (nova_payload_gx9.ld is a read-only input).
 * No near stub, no cache/flush section, no hook: this image only calls firmware functions.
 */
ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
