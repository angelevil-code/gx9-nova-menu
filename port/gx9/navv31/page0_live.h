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
 *     and refuse SET.  0x1A is the exception navv14 makes: the store holds 0x08, its table has no 8,
 *     but 0x08 is the KNOWN "AUTO" state (P0_IDX_AUTO: drawn "AUTO", still editable) -- navv14
 *     row-3 fix, reports/row3-fix-2026-12-09.md.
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
#include "submit_guard.h"    /* navv23: sg_plan for the mask prototypes */

/* why codes for a refused/failed commit (log `why=`), 0 = the commit verified */
#define P0_WHY_NONE 0u
#define P0_WHY_GATE 1u   /* the row's sub table is 0: the level-2 gate would silently drop the call */
#define P0_WHY_BACK 2u   /* the field did not read back as the value we asked for                 */
#define P0_WHY_RANGE 3u  /* the requested display index is not one of the row's values             */
#define P0_WHY_UITIMEOUT 4u /* navv12 UIQ=1: the UI task did not run the job in 1500 ms           */
#define P0_WHY_MONOTONIC 5u /* navv14 row-3 fix, 0x1A only: current < requested, so the firmware's
                             * own monotonic gate (0x0401FB9E cmp r1,r4 / 0x0401FBA0 blo) does
                             * not store.  This is the DESIGNED result for a single shot on a
                             * factory card (current 0x08), not a write failure -- see
                             * reports/row3-fix-2026-12-09.md.  It is 5 and not the patch's 4
                             * because navv12 already owns 4 (P0_WHY_UITIMEOUT). */
#define P0_WHY_NOTWL 6u     /* navv18: the item is not on the measured write whitelist.  NO
                             * dispatcher call was made; p0_last_class() says why (blacklist /
                             * waitbench / unproven / strict / preview). */
#define P0_WHY_SIDEBAR 7u   /* navv18: a WHITELISTED commit changed a byte outside its own
                             * field/eep copy.  The value was rolled back to the original with one
                             * more level-2 call (best effort) and p0_side() names the count. */
#define P0_WHY_GUARD 8u     /* navv23: SUBMIT_GUARD=1 and the guard found bytes outside the row's
                             * mask.  The guard wrote them back from its own pre-submit snapshot
                             * (p0_guard_rb() says whether the write-back read back), put the
                             * row's field back, and the page shows "Rolled back". */

/* ---- the row-3 read-back fix (reports/row3-fix-2026-12-09.md; ported into navv14) ------------
 * The three rows navv10..navv13 called "not applied" DO store the value; the old read-back watched
 * a field the firmware derives from it.  The store addresses, straight from the firmware bytes:
 *
 *   0x07 Stabilizer    0x04021A3E strb.w r0,[eep,#0x6a]   <- the setting (eep+0x6A)
 *                      mirror+0x38F2 is re-computed by 0x04018E02: g(1)=4, g(2)=5, g(4)=4, g(5)=5
 *   0x36 Shading Comp. 0x04026B92 bfi / 0x04026B96 str     <- eep+0x84 bit19 (read-modify-write)
 *                      mirror+0x390C bit19 is re-computed from capability checks (offline: 0)
 *   0x1A ISO Limit     0x040268F8 strb.w r0,[eep,#0x1ff] / 0x040268FE strb r0,[mirror+0x3A87]
 *                      but only when the current value >= the requested one (monotonic gate)
 *   0x7C 4K PHOTO     0x0401E3AC bfi r2,r0,#9,#1 / 0x0401E3B2 str r2,[eep+0x88]  <- eep+0x88 bit9
 *                      mirror+0x3910 bit9 is a derived copy: the refresh chain clears it (lead's
 *                      sub-zero-revive, 2026-12-09); it is logged as eff= only
 */
#define P0_RB_EEP6A   0x03EAF06Au   /* 0x07: eep+0x6A, the byte the setter stores              */
#define P0_RB_EFF38F2 0x0613B582u   /* 0x07: mirror+0x38F2, the derived effective code (log)   */
#define P0_RB_EEP84   0x03EAF084u   /* 0x36: the word whose bit19 the case body RMWs          */
#define P0_RB_EFF390C 0x0613B59Cu   /* 0x36: mirror+0x390C, the capability-gated bit (log)     */
#define P0_RB_EEP88   0x03EAF088u   /* 0x7C: the word whose bit9 the case body RMWs           */
#define P0_RB_EFF3910 0x0613B5A0u   /* 0x7C: mirror+0x3910, the derived bit (log)             */
#define P0_RB_1A_MIR  0x0613B717u   /* 0x1A: mirror+0x3A87, the gate's current value           */
#define P0_RB_1A_EEP  0x03EAF1FFu   /* 0x1A: eep+0x1FF, the persistent copy                    */
#define P0_1A_UNLOCK  0x2Bu         /* L1A2STEP=1: the always-legal code poked into 0x3A87 first */
#define P0_IDX_AUTO   (-2)          /* display index: 0x1A holds 0x08, shown as "AUTO" (raw kept) */

/* L1A2STEP=0/1 (CFG, default 0).  1 = the two-step ISO-limit recipe: poke mirror+0x3A87 = 0x2B
 * (the always-legal special code) so the monotonic gate lets the next commit through, then submit.
 * Latched once, right after p0_set_real(); 0 leaves the one-shot path (which reports
 * P0_WHY_MONOTONIC instead of a failure). */
void p0_set_two_step(int on);
int  p0_two_step(void);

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
 * writes leave p0_index(row) at what the CAMERA really holds now (re-read), never at `idx`.
 *
 * navv18: p0_commit() is GATED.  Only the items in whitelist.c (13 with WHITELIST_STRICT=0, 12
 * with 1) reach p_call(); every other row is refused BEFORE any G_BLOCK store, with ok=0
 * why=notwhitelisted and class=<blacklist|waitbench|unproven|strict|preview> in a:\\NAVW10.LOG.
 * A whitelisted commit additionally runs the navv14 eep_audit; if it moved a byte outside its own
 * field/eep copy (asserted to be 0 by the offline evidence), the value is rolled back and the
 * line says ok=0 why=sidebar side=N. */
int  p0_commit(int row, int idx);
u32  p0_last_why(void);
u32  p0_last_class(void);   /* navv18: whitelist class of the last refusal (whitelist.h)  */
u32  p0_side(void);         /* navv18: bytes changed outside this row's own field on the last
                             * commit; 0 on every whitelisted row (measured).              */
/* navv18: 1 = this row has a value list but its item is NOT on the measured whitelist, so the menu
 * draws " *" after the value and SET->confirm refuses without a call.  0 for whitelisted rows and
 * for rows without a value case (those keep the level-1 behaviour, unchanged). */
int  p0_row_value_locked(int row);
/* navv14 P0-1: how many OTHER rows of this page moved during the last commit.  The firmware's case
 * body re-pumps the whole 664 B settings block, so this is not always 0 -- when it is not, the card
 * says so and asks for a reboot (only a power cycle restores the RAM mirror). */
u32  p0_cross(void);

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
/* navv23: the guard's own verdict, side-byte count and rollback confirmation of the last commit.
 * All zero/`na` when SUBMIT_GUARD=0 (the guard did not run for that commit). */
u32  p0_guard(void);        /* 1 = the guard ran for the last commit; 0 = it did not       */
int  p0_guard_v(void);      /* SG_OK / SG_RB / SG_CAP / SG_MISS (submit_guard.h)           */
u32  p0_guard_side(void);   /* out-of-mask bytes the guard saw                             */
int  p0_guard_rb(void);     /* SG_RB_OK / SG_RB_FAIL / SG_RB_NA                            */

/* navv23: the mask this payload uses for a row's item, straight from P0F[] (see
 * submit_guard.h).  1 = filled, 0 = the item has no field on this page. */
int  p0_mask(u16 item, sg_plan *p);
/* navv23 GUARD_MEASURE: the k-th CLOSED row of page 0 (a row the whitelist does not open):
 * 1 = handled (and one a:\NAVGUARD.LOG line queued), 0 = no such row. */
int  p0_meas_emit(int k);

/* ---- logging ---------------------------------------------------------------------------------
 * A small ring of one-line events (p0rd/p0wr/p0l1), appended to the main log by log_emit() and
 * written on its own to a:\NAVW10.LOG after every write attempt, so a flight that dies mid-hold still
 * leaves the evidence of what was written. */
#define P0_EVL 88                              /* navv23: the guard adds guard=/side=/rb= to a
                                                * p0wr line (navv18's 80 was one field short) */
#define P0_GDN 2                               /* guard detail lines kept (addr:old:new list) */
#define P0_GDL 140
#define P0_LOG_CAP 1704                        /* >= 16 events x 88 + 2 guard detail x 140 + 16 */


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
