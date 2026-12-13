ENTRY(entry)
INCLUDE ../nova_payload_gx9.ld
/* navv49: THE FUSE RECORD MUST NEVER BE INSIDE OUR OWN IMAGE.
 *
 * The record is a fixed 32 B at 0x00B2F000 (fuse.h): above the loader's whole 1 MiB read window
 * (0x00A13000 + 0x00100000 = 0x00B13000), below the memplan slot end 0x00B33000, and outside the
 * runtime program segment [0x03E80000, 0x047F0000).  fuse.h proves those three facts with
 * _Static_assert; this link-time assert additionally keeps .bss (which grows with the payload)
 * from ever reaching the record and the two canaries below it:
 *
 *     0x00B12000  canary A  (inside the loader read window -- the control of the DRAM experiment)
 *     0x00B2E000  canary B  (outside it)
 *     0x00B2F000  fuse record, 32 B
 *
 * If a future payload grows .bss past 0x00B10000 the link fails instead of silently placing the
 * counter inside the reloaded image -- the exact defect that made navv24's 0x03E9F100 fuse a
 * no-op (reports/navv24-2026-12-11.md). */
ASSERT(_end <= 0x00B10000, "navv49: .bss reached canary A at 0x00B10000 -- move the canaries or slim .bss")
ASSERT(_end <= 0x00B2E000, "navv49: .bss reached canary B at 0x00B2E000 -- move them or slim .bss")
