/* navprobe3.ld -- the layout of the v3 probe payload.
 *
 * Exactly navv5's navanav.ld minus the stub sections: the shared GX9 payload layout (GXLD header +
 * .text at 0x00A13000, .data copied by init_mem(), .bss after it, FAR pool above) lives in
 * ../nova_payload_gx9.ld, which is a read-only input of this build.  There is no .text.entry
 * trampoline, no near stub and no cache/flush section here: the payload installs nothing.
 */
ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
