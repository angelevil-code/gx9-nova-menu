/* whitelist.h -- navv18: the write gate for the camera pages 0 and 9.
 *
 * WHERE THE LIST COMES FROM (not invented here)
 *   reports/sidebar-whitelist-2026-12-11.md + out/sidebar-whitelist/whitelist.json, produced by
 *   out/sidebar-whitelist/build.py: the REAL firmware image (out/gx9_dec/03_program.bin), the
 *   REAL GXRM dump (out/ramdump/GX9RAM.BIN) and the REAL level-2 dispatcher (p_call(0x04270043)),
 *   one commit per row.  "CLEAN" there means: the only changed bytes are the row's own declared
 *   field (for a bitfield only its own bit) plus that field's eep copy, and writing the ORIGINAL
 *   value back restores both.  Anything else was SIDEBAR, ABORT or not measured.
 *
 * THE FOUR REFUSAL CLASSES (the log prints class=<name>)
 *   blacklist   measured SIDEBAR.  The commit changes bytes the row does not own and writing the
 *               original value back does NOT restore them.  0x000A (both pages), 0x001A (page 0).
 *   waitbench   the call did not return to STOP in the simulator (ABORT), but the value WAS stored
 *               before the abort.  Its handler tail is not modelled, so nothing about it can be
 *               certified.  Page 9: 0x0027 0x005B 0x007B 0x0025 0x0019 0x002A 0x0006.  (abort8
 *               2026-12-11: the 22 ABORT rows are a SIMULATOR gap -- dump coverage + NEON -- and
 *               10 of page 9's rows close with stubs.  A stub we wrote is not evidence.)
 *   unproven    0x0007 Stabilizer, both pages.  row state=2 (the camera greys it out) and its value
 *               encoding is unproven: writing 1 reads back 4, writing 2 reads back 5.  It must not
 *               be exposed even though it is not a side-write case.
 *   preview     every other measured write path.  Not CLEAN, not proven: refused.
 *
 *   "completed" and "the value landed" are two different judgements (abort8): 15/16 page-9 rows
 *   moved their mirror field even when the dispatcher did not return.  So "the ABORT count" is NOT
 *   evidence that nothing was written -- which is exactly why these rows stay closed.
 *
 * TWO COUNTING MODES (WHITELIST_STRICT=)
 *   0 (default)  13 rows: page 0's six + page 9's seven.
 *   1            12 rows: page 9 loses 0x0022 Wind Cut.  Its field and side bytes restore, but the
 *                write-back also syncs a 1-byte eep/mirror divergence that existed BEFORE the
 *                commit (0x03EAF09E 04 -> 00), so the two 664 B blocks are not byte-identical to the
 *                pre-commit state.  Strict = "both blocks byte-identical"; 0 = "field + side
 *                bytes restored" (the report's whitelist definition).  Both are honest; the card
 *                says which one it is running (`strict=` in the log).
 *
 * WHAT IS NOT HERE: the other 25 write paths.  In particular the 22 ABORT rows are NOT "safe
 * because they only failed in the simulator": their tail is unmodelled, so a real flight could
 * still write.  No row is admitted on anything weaker than the report's CLEAN + restore test.
 */
#ifndef WHITELIST_H
#define WHITELIST_H

#include "plat_gx9.h"

#define WL_PAGE0 0u
#define WL_PAGE9 9u

/* classes.  WL_OK is the only one a commit may reach; the order is also the log/README order. */
#define WL_OK      0
#define WL_BLACK   1
#define WL_WAIT    2
#define WL_UNPROV  3
#define WL_STRICT  4     /* 0x0022 under WHITELIST_STRICT=1: measured, but not byte-identical */
#define WL_PREVIEW 5     /* every other measured write path: no cleanliness evidence            */
#define WL_NCLASS  6

/* WHITELIST_STRICT=0/1 (CFG, default 0).  Latched once, before the first commit. */
void wl_set_strict(int on);
int  wl_strict(void);

/* the class of (page, item).  WL_PREVIEW for any item that is not in the measured table. */
int  wl_class(int page, u16 item);

/* 1 = this item may reach p_call().  The ONLY function the commit paths ask. */
int  wl_open(int page, u16 item);

/* how many rows the gate would open (strict-aware) and how many rows each class holds. */
u32  wl_count(int page);
u32  wl_class_count(int klass);

/* names for the log (`class=blacklist`) and the UI (toast / help text). */
const char *wl_class_name(int klass);
const char *wl_help(int klass);
const char *wl_toast(int klass);

#endif /* WHITELIST_H */
