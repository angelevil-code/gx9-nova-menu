/* plane_test.ld -- same memplan slot and the same fail-closed assertions as the
 * other GX9 payloads (nova_payload_gx9.ld): GXLD header at 0x00A13000, entry at
 * +8, _end <= 0x00B33000, file <= 1 MiB.
 *
 * Our framebuffer is NOT a section: it is the absolute window 0x00A30000..0x00B10000
 * (plane_gx9.h FB_BASE/FB_BYTES) written through pointers, so it never grows the
 * file. check_plane.py asserts that _end stays below FB_BASE -- if a future edit
 * makes the code bigger than 0x1D000 bytes, that check fails before anything is
 * copied to a card.
 */
ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
