/* tel68.h -- RAM-only telemetry, so "is the task alive after a photo?" is answerable next boot.
 * ===========================================================================
 * The task updates a fixed 32-byte block every TEL_PERIOD ticks (and on key/switch/hold events).
 * The entry reads the PREVIOUS flight's block, writes five fields into NOVAHOLD.LOG (the only log
 * write, at entry) and clears it for this flight.  If the task died, `ptasks` stops at the last
 * flush and `plast` shows when; if the task is alive but the key is not seen, pkeys/psw show it.
 *
 *   0x00B2F200  32 B:  magic "NVT1" | tasks | keys | sw | holdms | last | scru16 | erases
 *
 * navv78 fills the two words that used to be reserved ("rsv") with the live-view gate's evidence:
 * +24 = the LAST UI-screen value the gate read (0xFFFF = the gate was off / read nothing), +28 =
 * how many erase passes it performed.  The relay publishes them from g_t78_scr / g_t78_erase with
 * the same one-line clean it already did, so there is no new cache maintenance.
 *
 * No fs in the task.  Not persistent across a battery pull (that is fine: RAM is the persistence).
 * =========================================================================== */
#ifndef TEL68_H
#define TEL68_H

#include "plat_gx9.h"

#define TEL_RAM       0x00B2F200u
#define TEL_MAGIC     0x3154564Eu   /* "NVT1" little endian */
#define TEL_PERIOD    100u          /* ~1 s at 10 ms */

/* entry: returns 1 + the previous flight's counters if the block is valid, else 0.
 * out = { tasks, keys, sw, holdms, last, screen_last, erases }  (navv78: 7 words) */
u32  tel68_entry_read(u32 out[7]);
/* entry: clear the block for this flight (after read). */
void tel68_entry_reset(void);
/* task start: zero the local counters and publish a valid empty block. */
void tel68_task_start(void);
/* task: one 10 ms tick. */
void tel68_tick(u32 now);
void tel68_key(void);
void tel68_switch(void);
void tel68_hold(u32 ms);
void tel68_flush(u32 now);

#endif /* TEL68_H */
