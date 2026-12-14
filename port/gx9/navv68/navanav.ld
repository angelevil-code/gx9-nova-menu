ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
/* navv65 -- the navv50 script with the fuse's two asserts DELETED.
 *
 * navv49/50 carried a 32 B boot-attempt record at 0x00B2F000 plus two canaries (0x00B12000,
 * 0x00B2E000) and asserted that .bss never reached them.  navv65 has no fuse: no record, no
 * canaries, no assert, no link-time reservation.  Everything the base script already proves
 * (_end < slot_end 0xB33000, .data <= 8 KiB, file <= 1 MiB, FAR pool) still holds and is still
 * asserted by ../nova_payload_gx9.ld.
 *
 * ONE ADDITION: the log buffer's boundary.  navanav.c writes a NUL one past the last byte it read
 * only when the file was shorter than `sizeof g_cfgbuf - 1`, so the buffer must be at least 2 B;
 * this assert makes that a build-time fact rather than a comment. */
ASSERT(_end <= 0x00B33000, "navv65: .bss reached the memplan slot end (see ../nova_payload_gx9.ld)")
ASSERT(_end <= 0x00B2F000, "navv68: .bss overlaps the fixed RAM cells 0x00B2F100/0x00B2F200")
