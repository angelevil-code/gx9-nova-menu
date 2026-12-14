/* sel68.h -- navv68 v2: the selected look in a FIXED RAM CELL (no task file I/O).
 * ===========================================================================
 * WHY RAM, NOT A FILE (2026-12-14 hardware)
 *   The file version worked, but the task's fs_write collided with the camera's photo write
 *   (fs is not reentrant): after one photo the task never returned to the key loop, so a long
 *   press fell through to the camera's own Fn2 settings page.  The camera's "power off" is a soft
 *   switch and RAM is not cleared (the fuse record survived resets on hardware), so:
 *
 *     0x00B2F100  8 B:  "NVS1" | slot | ~slot | crc8 | 0xA5      (same record as the file)
 *
 *   entry reads it (falling back to CFG LUTSEL0 when invalid); a switch writes the 8 bytes in the
 *   task with three stores + DSB.  NO fs call is made from the task.  A battery pull clears RAM and
 *   falls back to CFG, which is acceptable.
 *
 * ONE-TIME MIGRATION (default OFF): with SELMIG=1 the entry may read the old a:\\NOVASEL.DAT once,
 * validate it and seed the RAM cell.  The task still never reads/writes a file.
 * =========================================================================== */
#ifndef SEL68_H
#define SEL68_H

#include "plat_gx9.h"

#define SEL_RAM         0x00B2F100u   /* below the memplan slot end; outside .bss/stack        */
#define SEL_MAGIC       0x3153564Eu   /* "NVS1" little endian                                  */
/* entry: read the RAM cell.  Returns 1 valid, 0 invalid; *slot only changed when valid. */
u32  sel68_load(u32 looks, u32 *slot);
/* the 8-byte record validator, shared with the entry-only migration code. */
u32  sel68_parse(const u8 *b, u32 looks, u32 *slot);
/* entry: record the migration result for the log (selfile/selbad). */
void sel68_note(u32 selfile, u32 selbad);
/* task: write the 8-byte record to the fixed RAM cell (three stores + DSB; no fs). */
void sel68_store(u32 slot);
/* navv74: word 1 of the record the relay stores by index (no CRC in the render path). */
u32  sel68_cell_word1(u32 slot);

u32  sel68_selfile(void);   /* 1 = a valid selection was found (RAM, or migrated from the file) */
u32  sel68_selbad(void);    /* 1 = the migration file existed but was not valid                 */
u32  sel68_selw(void);      /* 1 once the task stored this flight's switch                     */
u32  sel68_seltry(void);    /* always 0 in the RAM version (kept for the log)                  */
u32  sel68_last_slot(void);

#endif /* SEL68_H */
