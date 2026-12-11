/* submit_guard.h -- navv23: the read-modify-write guard around every level-2 camera submit.
 *
 * WHY (the measured problem, not a hunch)
 *   reports/p0-rest-rows-2026-12-11.md: 13 of page 0's 14 un-opened rows change ANOTHER row's
 *   declared field BEFORE the emulator aborts -- e.g. 0x0613B63D 00->01 (0x005B's field) is written
 *   by 12 of them, and it is written even when the row itself fails.  The whitelist's answer was
 *   "close them all", which is safe but unmeasurable.  This module makes such a write DETECTABLE and
 *   REVERSIBLE, so a row can be tried on the real camera and the result measured per row.
 *
 * THE FIVE STEPS (the contract; every step is observable in a:\\NAVW10.LOG / a:\\NAVW11.LOG)
 *   1  read live      snapshot the regions below BEFORE the G_BLOCK store / p_call
 *   2  submit         G_BLOCK{page,item,value,level=2,table} -> p_call(0x04270043)
 *   3  read back      snapshot again; diff every byte against step 1
 *   4  judge          the diff must be a subset of THIS row's mask (its field address + bit range,
 *                     see sg_plan).  If not:
 *                     4a write the out-of-mask bytes back from the step-1 snapshot (best effort)
 *                     4b snapshot a third time and record whether the write-back really landed
 *                        (`rb=ok|fail`; a failed write-back is reported, never assumed away)
 *                     4c the caller reports ok=0 why=guard and the page shows "Rolled back"
 *   5  log            `guard=ok|rollback|cap`, `side=<out-of-mask bytes>`, and up to SG_NAMED
 *                     `addr:old:new` triples
 *
 * THE THREE LIMITS (why this cannot become a blind rewrite)
 *   * SG_MAX_CHANGED = 64.  A legitimate single-field commit changes at most 2 bytes in the window
 *     and 2 in the eep copy (measured: 0x0016 = 2 bytes, a bitfield = 1-2).  64 is 16x that, and it
 *     is 1/10 of the mirror window: a mask that is wrong in the "too wide" direction fails the cap
 *     instead of dropping a large write through.  Over the cap: fail + roll back.
 *   * the write-back is byte-for-byte from the snapshot, never a re-computation, and it is
 *     CONFIRMED by a third read.  `rollback=fail` is a legal outcome, and then the page does not
 *     pretend otherwise.
 *   * SG_CTR (loader_status) is OUR counter area: the guard notices a change there (`ctr=`) and
 *     never writes it back.  A crash counter we undo is not a crash counter.
 *
 * WHERE THE MASK COMES FROM (never typed by hand)
 *   page0_live.c / page9_live.c build the sg_plan from the compiled P0F[]/P9F[] rows
 *   (page0_fields.h / page9_fields.h, themselves generated from out/page0-map/items.json and
 *   out/page-map-others/items.json): addr = f->addr, width = f->width, bits = 0xFF for a direct
 *   byte/halfword and 1<<f->bit for a bitfield.  sg_mask_of() exports the same plan for the tests,
 *   which re-derive every mask from the header and compare.
 *
 * REGIONS (see sg_reg[] in submit_guard.c)
 *   SG_WIN  0x06137C90 + 0x4740  the settings mirror window: every page-0/9 field address lives in
 *                                it, and it CONTAINS SG_MIR (0x0613B518 + 0x664).
 *   SG_EEP  0x03EAF000 + 0x664   the eep copy the case bodies re-pump.
 *   SG_CTR  0x03E9F100 + 0x20    loader_status -- ours, exempt.
 *   WHY THE WINDOW AND NOT ONLY THE TWO 664 B BLOCKS: measured in out/sidebar-whitelist/
 *   whitelist.json, 0x000A Metering Mode (the known SIDEBAR row) writes its 3 side bytes at
 *   0x061381FA / 0x061381FB / 0x06138201 -- BELOW 0x0613B518, i.e. outside both 664 B blocks.
 *   A guard that snapshotted only the two blocks would call 0x000A clean, which is exactly the
 *   mistake this module exists to catch.  GUARD_WIN=0 restores the two-block behaviour so the
 *   difference can be demonstrated (test_navv23_guard.py proves both directions).
 */
#ifndef SUBMIT_GUARD_H
#define SUBMIT_GUARD_H

#include "plat_gx9.h"

/* ---- the three snapshot regions ------------------------------------------------------------- */
#define SG_WIN      0x06137C90u     /* the settings mirror window (page0-map P0WIN's core)    */
#define SG_WIN_LEN  0x4740u         /* .. 0x0613C3D0: every declared page-0/9 field address  */
#define SG_EEP      0x03EAF000u     /* the eep copy the case bodies re-pump                  */
#define SG_EEP_LEN  0x664u          /* 0x03EAF000..0x03EAF664                                */
#define SG_MIR      0x0613B518u     /* the eep_fix RAM mirror -- INSIDE SG_WIN, named        */
#define SG_MIR_LEN  0x664u          /* because the task and eep_audit name this block         */
#define SG_CTR      0x03E9F100u     /* loader_status: OUR counts, exempt from the write-back */
#define SG_CTR_LEN  0x20u           /* 4 u32 (stub_ver / payload_len / start / end)           */
#define SG_NREG     3u
#define SG_TOTAL    (SG_WIN_LEN + SG_EEP_LEN + SG_CTR_LEN)

/* ---- verdicts (also the log's guard= spelling) ---------------------------------------------- */
#define SG_OK   0                   /* guard=ok       diff subset of the mask                     */
#define SG_RB   1                   /* guard=rollback out-of-mask bytes written back              */
#define SG_CAP  2                   /* guard=cap      more than SG_MAX_CHANGED bytes: fail+rb     */
#define SG_MISS 3                   /* guard=none     no mask was armed for this submit           */

#define SG_NAMED      8u            /* how many side bytes the log names (the count is exact)     */
#define SG_MAX_CHANGED 64u          /* see the header comment                                     */

/* rollback confirmation (sg_rb / the log's rb=) */
#define SG_RB_NA   0                /* nothing was written back                                   */
#define SG_RB_OK   1                /* every written byte reads back                              */
#define SG_RB_FAIL (-1)             /* at least one does not -- reported, never hidden            */

/* the mask of one row, derived from P0F[]/P9F[] by the page module that owns the table */
typedef struct {
    u16 page;                       /* 0 or 9                                                     */
    u16 item;                       /* the menu item id the row commits                           */
    u32 addr;                       /* the field's address (mask base)                            */
    u32 width;                      /* 1 / 2 / 4 bytes                                            */
    u32 bits;                       /* allowed bits inside the ONE allowed byte (0xFF or 1<<bit)  */
    u32 eep;                        /* the eep copy address, 0 when the field is outside SG_EEP   */
    u8  isbit;                      /* 1 = bitfield: only one bit of one byte may move            */
    u8  bitoff;                     /* the byte inside the field that holds that bit (0..3)       */
    u8  in_win;                     /* 1 = [addr,addr+width) inside SG_WIN                        */
    u8  in_eep;                     /* 1 = [eep,eep+width) inside SG_EEP                          */
} sg_plan;

/* ---- the switches (CFG, default OFF: SUBMIT_GUARD=0 is navv19 byte for byte) ---------------- */
int  sg_on(void);       void sg_set_on(int on);          /* SUBMIT_GUARD=0/1  (default 0)      */
int  sg_win(void);      void sg_set_win(int on);         /* GUARD_WIN=0/1     (default 1)      */
int  sg_measure(void);  void sg_set_measure(int on);     /* GUARD_MEASURE=0/1 (default 0)      */
u32  sg_max(void);                                        /* SG_MAX_CHANGED, for the log/tests  */

/* ---- steps 1..5 (called from p0_call()/p9_call() around the L2 submit) ---------------------- */
void sg_begin(const sg_plan *p);        /* step 1: snapshot every region                       */
int  sg_end(void);                      /* steps 3-5: read back, judge, roll back, name the
                                         * side bytes.  Returns the verdict (SG_*).            */

/* the last verdict, for the commit path's logging/verdict */
int  sg_verdict(void);
u32  sg_side(void);                     /* out-of-mask bytes of the last guarded submit       */
u32  sg_changed(void);                  /* every changed byte of the last guarded submit      */
u32  sg_ctr(void);                      /* exempt counter bytes the last submit changed       */
int  sg_rollback(void);                 /* SG_RB_NA / SG_RB_OK / SG_RB_FAIL                   */
u32  sg_side_named(void);               /* how many addresses sg_text() will name             */
u32  sg_side_at(u32 k);                 /* k-th out-of-mask address (0xFFFFFFFF = none)        */
int  sg_text(char *dst, int cap);       /* "addr:old:new;..." for <= SG_NAMED side bytes       */
const char *sg_name(int verdict);       /* "ok" / "rollback" / "cap" / "none"                  */
const char *sg_rb_name(int rb);         /* "ok" / "fail" / "na"                                */

/* cumulative counters over the flight (the REAL=1 summary prints them only when guard is on) */
void sg_reset(void);
u32  sg_n(void);                        /* guarded submits                                    */
u32  sg_nok(void);
u32  sg_nrb(void);
u32  sg_ncap(void);
u32  sg_nside(void);                    /* total out-of-mask bytes written back               */
u32  sg_nctr(void);                     /* exempt counter writes seen                         */

/* ---- GUARD_MEASURE=1: the per-row measurement round ----------------------------------------
 * Runs the 26 closed page-0 rows + page 9's closed measured rows, one guarded commit of a legal
 * value each, restores the original value after every row, then re-snapshots everything and writes
 * a:\\NAVGUARD.LOG (one line per row, plus the round's own line).  It is OFF by default and needs
 * BOTH SUBMIT_GUARD=1 and GUARD_MEASURE=1: it really changes camera settings. */
#define SG_MLOG_MAX 9000
void sg_mlog_reset(void);
int  sg_mlog_add(const char *line);             /* append one line (no file IO)               */
int  sg_mlog_put_s(char *d, int n, int cap, const char *s);
int  sg_mlog_put_d(char *d, int n, int cap, u32 v);
int  sg_mlog_put_x4(char *d, int n, int cap, u32 v);
int  sg_mlog_flush(void);                       /* p_file_write(a:\\NAVGUARD.LOG)              */
int  sg_measure_round(void);                    /* 1 = ran; 0 = not armed                     */
int  sg_measure_done(void);
int  sg_measure_armed_page(int *page, int *row); /* the one row the whitelist gate must let pass */
void sg_measure_arm(int page, int row);
void sg_measure_disarm(void);
void sg_measure_base(void);                     /* pre-round snapshot (for the final compare) */
u32  sg_measure_residual(void);                 /* bytes still different from that snapshot   */
/* fold one row's result into the round line (skip=1: the row has no value table) */
void sg_meas_note(int skip, int verdict, int rest_ok, u32 side);
/* 1 = (page,row) is exactly the row the measure round is testing right now.  The whitelist gate
 * asks this before it lets a CLOSED row reach p_call(); nothing else can open one. */
int  sg_measure_row_ok(int page, int row);

/* ---- implemented by page0_live.c / page9_live.c (they own the compiled field tables) ---------
 * The prototypes live here, NOT in page0_live.h, so this module never pulls the generated tables
 * into a second translation unit. */
int  p0_mask(u16 item, sg_plan *p);             /* 0 = this item has no field                 */
int  p9_mask(u16 item, sg_plan *p);
int  p0_meas_emit(int k);                       /* k-th closed row -> one NAVGUARD line       */
int  p9_meas_emit(int k);

/* the mask the payload really uses for (page,item): o = {addr, eep, width, bits};
 * 0 = this item has no field (or no page table entry).  Used by the tests to re-derive masks. */
int  sg_mask_of(u16 page, u16 item, u32 *o);

/* 1 = addr is in the exempt counter region (never written back).  Exported for the tests. */
int  sg_exempt(u32 addr);

#endif /* SUBMIT_GUARD_H */
