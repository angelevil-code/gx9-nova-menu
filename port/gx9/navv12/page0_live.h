/* page0_live.h -- the camera's page 0, read live and written through the firmware's own commit.
 *
 * The row table (0x05EB08E0, 32 rows + 0xFFFF) is the camera's own menu page 0.  For 24 of its rows
 * the page0-map analysis found the field the row's case body writes (`mirror + off`, evidence A/B);
 * 22 of those also pass the firmware's level-2 gate, so a value can be committed through it:
 *
 *   read    p_peek the field  ->  reverse lookup in the row's own sub value table  ->  display index
 *   write   poke G_BLOCK{page,item,value,level=2,table} -> p_call(0x04270043) -> read the field back
 *
 * Nothing here writes a field directly.  Two reasons, both measured: the case bodies write BOTH the
 * mirror field and an eeprom copy (only the firmware knows the second offset), and the six bitfield
 * rows share one 32-bit word (the case body does the read-modify-write with `bfi`, so the other bits
 * of that word are preserved by construction rather than by our arithmetic).
 *
 * FAIL-SAFE RULES (a row we cannot be sure about is READ-ONLY, never "close enough"):
 *   * the field's value is not in the row's sub table (or the row has no sub table) -> display "?"
 *     and refuse SET.  0x1A is the live example: the hardware dump holds 0x08, its table has no 8.
 *   * the row's item id is one of the nine whose sub table is 0 (the level-2 gate 0x0413F8BE would
 *     reject the call and the firmware would return "success" without writing anything) -> SET opens
 *     the camera's OWN screen at level 1 instead (P0_CAT_GATE / P0_CAT_NONE).
 *   * the write reads back a different value -> restore the DISPLAYED value from the read-back, say
 *     "Not applied", and log ok=0.  A failed write never leaves the row showing what we asked for.
 *
 * REAL=0 (CFG) disables every entry point here: p0_refresh()/p0_open()/p0_commit() return without a
 * single load or store, the camera page is not in the model, and no log field is added -- that is
 * what makes navv10 with REAL=0 byte-identical to navv9.
 */
#ifndef PAGE0_LIVE_H
#define PAGE0_LIVE_H

#include "page0_fields.h"

/* why codes for a refused/failed commit (log `why=`), 0 = the commit verified */
#define P0_WHY_NONE 0u
#define P0_WHY_GATE 1u   /* the row's sub table is 0: the level-2 gate would silently drop the call */
#define P0_WHY_BACK 2u   /* the field did not read back as the value we asked for                 */
#define P0_WHY_RANGE 3u  /* the requested display index is not one of the row's values             */
#define P0_WHY_UITIMEOUT 4u /* navv12 UIQ=1: the UI task did not run the job in 1500 ms           */

/* navv12 UIQ=0/1: when 1, p0_commit() does NOT call the dispatcher itself -- it queues p0_job()
 * into the camera UI task (ui_queue.c) and waits 1500 ms.  The job does the G_BLOCK save/call/
 * restore and the read-back; the event ring is filled in the UI task but the ring's FILE is
 * written by the caller after the wait (a job must not do file IO).  Default 0 = navv11's direct
 * call, byte for byte (test_navv12_equiv.py). */
void p0_set_uiq(int on);
int  p0_uiq(void);

/* REAL=0/1 (CFG).  Set once, right after cfg_load(); default 1. */
void p0_set_real(int on);
int  p0_real(void);

/* the camera's page 0 as a menu page: 1 when navv10 appends it (REAL=1), 0 in REAL=0 */
#define P0_MENU_PAGE 9

/* Read all 32 rows into the cache (one p_peek per field row) and update the counters the log
 * prints.  Called when the camera page is built -- i.e. before anything of that page is drawn.
 * No-op in REAL=0. */
void p0_refresh(void);

/* the cached display index of a row: -1 = unknown (no field, no sub table, or the value is not in
 * the row's table).  Never a guess: -1 is drawn as "?" and makes the row read-only. */
int  p0_index(int row);
u32  p0_raw(int row);            /* the raw field value read last (bit value for P0K_BIT) */

/* the address the UI stores its value index in.  page_build() hands this pointer to item.val, so the
 * existing EDIT path (ui_value_get/set, value_of, the preview card) works unchanged. */
int *p0_slot(int row);

/* Display list of a row: the row's own sub values (P0F[].sub), rendered as a name when the GX80
 * model's label sequence matched exactly, else as the raw code.  0 entries = the row has no list. */
int  p0_choices(int row);
const char *p0_choice(int row, int k);

/* Commit display index `idx` of `row` through the firmware's level-2 dispatcher and verify it by
 * reading the field back.  1 = verified, 0 = refused/failed (p0_last_why() says which).  Failed
 * writes leave p0_index(row) at what the CAMERA really holds now (re-read), never at `idx`. */
int  p0_commit(int row, int idx);
u32  p0_last_why(void);

/* Open the camera's OWN screen for this row (level 1 = the firmware's open handler 0x0426F412).
 * The payload cannot draw that screen (it is the camera's), so the caller releases the frozen frame
 * right after this.  Returns 0 when the row does not need it or REAL=0. */
int  p0_open(int row);
int  p0_needs_native(int row);   /* 1 = SET on this row must NOT enter EDIT: level-1 instead */

/* Push one p0rd line for the row the operator is looking at (navanav's nav_move/nav_page_step), so
 * the log names the row being DISPLAYED and not only the rows whose value could not be mapped. */
void p0_note_row(int row);

/* ---- logging ---------------------------------------------------------------------------------
 * A small ring of one-line events (p0rd/p0wr/p0l1), appended to the main log by log_emit() and
 * written on its own to a:\NAVW10.LOG after every write attempt, so a flight that dies mid-hold still
 * leaves the evidence of what was written. */
#define P0_LOG_CAP 800                        /* >= 16 events x 40 chars + NUL */

void p0_log_reset(void);
int  p0_log_text(char *dst, int cap);          /* returns the byte count written (NUL-terminated) */
void p0_evt_save(void);                        /* a:\NAVW10.LOG = the ring (fail-closed on error) */
u32  p0_stat_rd(void);                         /* rows read at the last refresh                     */
u32  p0_stat_map(void);                        /* ... of which mapped to a displayed value           */
u32  p0_stat_unk(void);                        /* ... read but not in the row's table                */
u32  p0_stat_none(void);                       /* rows with no field at all                          */
u32  p0_stat_wr(void);                         /* commits attempted                                  */
u32  p0_stat_wrok(void);                       /* commits verified by read-back                      */
u32  p0_stat_l1(void);                         /* level-1 opens issued                               */

#endif /* PAGE0_LIVE_H */
