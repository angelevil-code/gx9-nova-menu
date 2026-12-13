/* page9_live.h -- the camera's page 9, read live and written through the firmware's own commit.
 *
 * WHY PAGE 9 CAN REUSE THE PAGE-0 MACHINE
 *   The analysis (reports/page-map-others-2026-12-09.md, grade A) found that page 9 is dispatched by
 *   the SAME level-2 handler as page 0 -- 0x0426E066, the same 163-entry jump table 0x0426E0D8 --
 *   and guarded by the same gate 0x0413F8BE.  Only the row table differs: 0x05EB23C0, 22 rows
 *   (page 0's is 0x05EB08E0, 32 rows).  The ten item ids the two pages share
 *   (0x06/07/0A/19/1F/29/32/55/5B/7E) have the same field, kind and evidence in both artefacts.
 *   So the two directions are page 0's, with page 9's row table and page number:
 *
 *     read    p_peek the field -> reverse lookup in the row's own sub value table -> display index
 *     write   poke G_BLOCK{page=9,item,value,level=2,table=0x05EB23C0} -> p_call(0x04270043)
 *             -> read the SAME field back -> compare
 *
 *   Nothing here writes a field directly, for the same measured reasons as page 0: several case
 *   bodies double-write an EEPROM copy only the firmware knows, and FIVE bitfields share two words
 *   (0x0025/0x002D/0x0027/0x002A live in mirror+0x390C bits 3/4/8/9; 0x007E in mirror+0x3910
 *   bit 11), so the firmware's own `bfi` is the only read-modify-write that cannot clobber a
 *   neighbour bit.
 *
 * FAIL-SAFE RULES (identical to page 0's)
 *   * the value is not in the row's sub table (or there is none) -> display "?" and refuse SET.
 *     0x0008 Rec Quality is the page-9 example: it has mirror+0x3988 but sub==0, so the gate would
 *     refuse the commit -- read-only, SET opens the camera's own screen at level 1.
 *   * the six rows that cannot be committed here -- the four sub==0 rows
 *     (0x0008/0x0032/0x0055/0x0028) and the two no-op rows with a value table
 *     (0x0023/0x001F) -- go to level 1 instead of a level-2 call that would be silently dropped.
 *   * a commit that reads back different restores the DISPLAYED value from the read-back and says
 *     "Not applied" -- a failed write never leaves the row showing what we asked for.
 *
 * P9REAL=0 (CFG) isolates page 9: p9_refresh()/p9_open()/p9_commit() return without a single load
 * or store, every row displays "?" and is read-only, and no p9rd/p9wr/p9l1 line is added.  The page
 * itself stays in the menu (the isolation knob must not renumber the pages a screenshot depends on).
 */
#ifndef PAGE9_LIVE_H
#define PAGE9_LIVE_H

#include "page9_fields.h"
#include "submit_guard.h"    /* navv23: sg_plan for the mask prototypes */

/* why codes for a refused/failed commit (log `why=`), 0 = the commit verified */
#define P9_WHY_NONE 0u
#define P9_WHY_GATE 1u   /* the row's sub table is 0: the level-2 gate would silently drop the call */
#define P9_WHY_BACK 2u   /* the field did not read back as the value we asked for                 */
#define P9_WHY_RANGE 3u  /* the requested display index is not one of the row's values             */
#define P9_WHY_UITIMEOUT 4u /* navv12 UIQ=1: the UI task did not run the job in 1500 ms           */
#define P9_WHY_NOTWL 5u  /* navv18: item not on the measured write whitelist; NO dispatcher call */
#define P9_WHY_GUARD 7u  /* navv23: SUBMIT_GUARD=1 and the guard found bytes outside the row's
                          * mask; it wrote them back from its snapshot, put the field back and the
                          * page shows "Rolled back" (or "Rollback failed", see p9_guard_rb()). */
#define P9_WHY_SIDEBAR 6u/* navv18: a whitelisted commit moved a byte outside its own field/eep
                          * copy; the value was rolled back (best effort) and p9_side() has the
                          * count. */

/* navv12 UIQ=0/1: page 0's switch, for page 9's commit.  1 = p9_commit() queues p9_job() into the
 * camera UI task and waits 1500 ms; the job does the G_BLOCK save/call/restore and the read-back,
 * and the ring's FILE is written by the caller after the wait.  Default 0 = navv11's direct call. */
void p9_set_uiq(int on);
int  p9_uiq(void);

/* P9REAL=0/1 (CFG).  Set once, right after cfg_load(); default 1.  P9REAL=0 also drops every
 * cached index to -1, so the page draws "?" rather than a stale/zero index. */
void p9_set_real(int on);
int  p9_real(void);

/* P9L1=0/1/2 (CFG), page-0 P0L1's semantics, applied to page 9:
 *   0 = say "Use the camera's own menu", call nothing;
 *   1 = call level 1 and hand the display back to the camera (default);
 *   2 = call level 1 but keep the frozen frame. */
void p9_set_l1(int mode);
int  p9_l1_mode(void);

/* the camera's page 9 as a menu page: always appended when REAL=1, live only when P9REAL=1 */
#define P9_MENU_PAGE 10

/* Read all 22 rows into the cache (one p_peek per field row).  Called when the page is built. */
void p9_refresh(void);

int  p9_index(int row);          /* cached display index; -1 = unknown -> "?" and read-only */
u32  p9_raw(int row);            /* raw field value read last (bit value for P9K_BIT) */
int *p9_slot(int row);           /* the int the EDIT path stores its value index in */
int  p9_choices(int row);        /* entries of the row's own value table; 0 when not live */
const char *p9_choice(int row, int k);

/* Commit display index `idx` of `row`: G_BLOCK{page 9,...} -> dispatch -> read the field back.
 * 1 = verified, 0 = refused/failed (p9_last_why()).  A failed commit leaves p9_index(row) at what
 * the camera really holds.
 *
 * navv18: p9_commit() is GATED by whitelist.c.  Only page 9's seven measured-clean items (six
 * under WHITELIST_STRICT=1, which drops 0x0022) reach p_call(); every other row is refused BEFORE
 * any G_BLOCK store with ok=0 why=notwhitelisted class=<...>.  A whitelisted commit re-runs the
 * navv14 eep_audit; a byte outside its own field/eep copy is rolled back (ok=0 why=sidebar
 * side=N). */
int  p9_commit(int row, int idx);
/* navv14 P0-1: how many OTHER page-9 rows moved during the last commit (see p0_cross). */
u32  p9_cross(void);
u32  p9_last_why(void);
u32  p9_last_class(void);   /* navv18: whitelist class of the last refusal  */
u32  p9_side(void);         /* navv18: side bytes of the last commit (0 = clean) */
/* navv18: 1 = the row has a value list but is not on the whitelist -> value gets " *" and SET
 * refuses without a call.  0 for whitelisted rows and rows without a value case. */
int  p9_row_value_locked(int row);

/* open the camera's OWN page for this row (level 1); returns 0 when the row needs no native screen,
 * P9REAL=0, or P9L1=0. */
int  p9_open(int row);
int  p9_needs_native(int row);

void p9_note_row(int row);

/* ---- logging ---------------------------------------------------------------------------------
 * p9rd / p9wr / p9l1 ring, appended to NOVAHOLD.LOG by log_emit() and written on its own to
 * a:\NAVW11.LOG after every write attempt (so a flight that dies mid-hold keeps the evidence).
 * navv18: 80 chars per line (class=/side=/rb=), 16 lines. */
/* navv23: the guard's verdict for the last commit + the mask the payload uses for an item. */
u32  p9_guard(void);
int  p9_guard_v(void);
u32  p9_guard_side(void);
int  p9_guard_rb(void);
int  p9_mask(u16 item, sg_plan *p);
/* navv23 GUARD_MEASURE: the k-th CLOSED page-9 row: 1 = handled, 0 = no such row. */
int  p9_meas_emit(int k);

#define P9_EVL 88                              /* navv23: guard=/side=/rb= on a p9wr line */
#define P9_GDN 2
#define P9_GDL 140
#define P9_LOG_CAP 1704                        /* >= 16 x 88 + 2 x 140 + NUL */

void p9_log_reset(void);
int  p9_log_text(char *dst, int cap);
void p9_evt_save(void);                        /* p9_commit() calls it on EVERY return (navv19) */
u32  p9_stat_rd(void);
u32  p9_stat_map(void);
u32  p9_stat_unk(void);
u32  p9_stat_none(void);
u32  p9_stat_wr(void);
u32  p9_stat_wrok(void);
u32  p9_stat_l1(void);

#endif /* PAGE9_LIVE_H */
