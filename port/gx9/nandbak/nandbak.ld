/* nandbak.ld -- the layout of the read-only factory-partition backup payload.
 *
 * Exactly navprobe's navprobe.ld: the shared GX9 payload layout (GXLD header + .text at
 * 0x00A13000, .data copied by init_mem(), .bss after it, FAR pool above) lives in
 * ../nova_payload_gx9.ld, a read-only input of this build.  There is no .text.entry trampoline,
 * no near stub and no cache/flush section: the payload installs nothing and takes over nothing.
 */
ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
