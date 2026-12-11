/* navset.h -- every address, size and log token navset touches, in one place.
 *
 * PROVENANCE (read-only analysis, 2026-12-09)
 *   reports/l2-commit-2026-12-09.md resolved the GX9 level-2 commit path statically (33 A-level
 *   assertions).  This payload turns that recipe into a closed loop: read the current value, write
 *   a different one through the firmware's own dispatcher, read it back, and put the old value
 *   back.  Every number below is from that report or from the disassembly re-checked while this
 *   payload was written (see README "what was re-checked").
 *
 * THE DISPATCHER CONTRACT (A: disassembly + unicorn execution of the real bytes)
 *   G_BLOCK = 0x0613B0E0, 0x2C bytes (NOT GX80's 0x28):
 *     +0x00 page (u8)   +0x02 item (u16)   +0x04 value (u16)
 *     +0x0A level (u8)  +0x0C table (u32)
 *   p_call(0x04270043, 0,0,0,0) reads G_LEVEL and branches:
 *     level 0 -> 0x0427006C: per-page "current row" source; for page 0 it calls 0x0413EE8C, which
 *                VALIDATES the cursor id against G_TBL and writes it into G_ITEM (+2), then sets
 *                G_LEVEL = 1.  It does NOT write G_VAL.  (The l2-commit report's "level 0 writes
 *                the current value into G_VAL" is an arithmetic slip: r4 = mirror+0x3452 =
 *                0x0613B0E2 = G_ITEM, and 0x0413EE8C stores at r4-8 = 0x0613B0E2.)
 *     level 1 -> 0x042700BA: per-page "open sub screen" handler.  NEVER used by this payload.
 *     level 2 -> 0x04270152: per-page commit handler; page 0/9/0x0C/0x13 -> 0x0426E066, which
 *                first calls the gate 0x0413F8BE (item row + value state==4) and then the case
 *                body.  Item 0x0C (Aspect Ratio) -> 0x0426E364: reads mirror+0x47C and G_VAL,
 *                calls 0x040163CE(mode, value), which stores the value at mirror+0x48C.
 *
 * WHY THE READBACK IS mirror+0x48C
 *   The level-0 branch gives us an item id, not a value (see above), so it cannot be the value
 *   read-back the recipe needs.  But the commit body itself writes the new value to
 *   MIRROR+0x48C (0x040163CE: `strh r5,[r2,#0x48c]`), the getter 0x04016332 reads the same field,
 *   and the hardware RAM dump holds 0x0100 (= Aspect Ratio 4:3, a legal value id) there.  So the
 *   closed loop uses the firmware's own destination as v0 / v1' -- that is the strongest readback
 *   available without opening a sub-screen.
 *
 * SAFETY
 *   * L2SET=0 (default): no level-1 and no level-2 call at all; the only camera-memory stores are
 *     the five G_BLOCK pokes of the level-0 read recipe (which the firmware itself expects).
 *   * L2SET=1: exactly one page-0 item, four value candidates, at most three level-2 calls
 *     (write v1, restore v0, one restore retry), and G_BLOCK is put back on every exit path.
 *   * fail-closed: a firmware-identity gate (dispatcher prologue), a row/sub/value-state gate and
 *     a "v0 is a legal value id" gate must ALL pass before a level-2 call; any failure is a log
 *     line, not a guess.
 */
#pragma once

/* --------------------------------------------------------------------------- card contract
 * New 8.3 names for this payload.  NOVAHOLD.CFG is accepted as a fallback so a card that still
 * carries the navprobe config runs this payload read-only (L2SET defaults to 0). */
#define NAVSET_LOG_PATH  "a:\\NAVSET.LOG"
#define NAVSET_CFG_PATH  "a:\\NAVSET.CFG"
#define NAVSET_CFG_ALT   "a:\\NOVAHOLD.CFG"

/* --------------------------------------------------------------------------- G_BLOCK (A) */
#define G_BLOCK          0x0613B0E0u
#define G_PAGE           (G_BLOCK + 0x0u)
#define G_ITEM           (G_BLOCK + 0x2u)
#define G_VAL            (G_BLOCK + 0x4u)
#define G_LEVEL          (G_BLOCK + 0xAu)
#define G_TBL            (G_BLOCK + 0xCu)
#define G_SAVE           0x2Cu          /* GX9 block length; GX80's 0x28 is wrong here */

/* --------------------------------------------------------------------------- dispatcher (A) */
#define FW_DISPATCH      0x04270042u    /* p_call(FW_DISPATCH | 1, 0,0,0,0)                 */
/* FIXED 2026-12-11 (hardware log hwlog-2026-12-11-navset.log): the 4 bytes at 0x04270042
 * are 2D E9 F0 41, so a LITTLE-ENDIAN u32 read is 0x41F0E92D.  The old 0x2DE9F041 was the
 * byte sequence typed as a number, so the gate always failed (why=0x31) and the three
 * level-0 reads never ran.  Hardware-found: match=0 got=41F0E92D want=2DE9F041. */
#define DISP_PROLOGUE    0x41F0E92Du    /* push.w {r4-r8,lr} @0x04270042, little-endian      */

/* --------------------------------------------------------------------------- page 0 (A) */
#define PG0_TABLE        0x05EB08E0u    /* page 0 row table: 32 x {u16 id,u8 st,u8 ty,u32 sub} */
#define PG0_LEN          0x00000100u
#define PG0_ROWS         32u
#define ROW_END          0xFFFFu
#define ITEM_ASPECT      0x000Cu        /* Aspect Ratio: row 0 of page 0                    */
#define ITEM_QUALITY     0x0003u        /* Quality: row 2 of page 0                         */
#define ASP_SUB          0x05EB0E98u    /* Aspect Ratio value table (4 values, all state 4)  */
#define VAL_END          0xFFFFu
#define VAL_STATE_MASK   0x00FFu        /* row {u16 id, u16 flags,...}: flags low byte = state */
#define VAL_STATE_ON     0x04u          /* state 4 = enabled (the firmware's own gate)       */
#define MAX_VALS         64u

/* --------------------------------------------------------------------------- the read-back */
#define MIRROR           0x06137C90u    /* settings-mirror base (C4)                        */
#define ASP_OFF          0x0000048Cu    /* 0x040163CE writes / 0x04016332 reads the aspect  */
#define ASP_FIELD        (MIRROR + ASP_OFF)                    /* 0x0613811C              */

/* The menu page-context the level-0 branch reads for "which row is selected": +2 is the cursor id
 * it validates against G_TBL (0x0413EE8C: ldr =0x05EC1A94 / ldrh [r1,#2] / bl 0x0413C938).  Read
 * only, and only to make the "item_after != poked item" column explainable. */
#define CURSOR_ADDR      0x05EC1A94u
#define CURSOR_OFF       0x00000002u

/* --------------------------------------------------------------------------- bounds/defaults */
#define LOGBUF           0x4000u        /* 16 KiB of text is ample; the margin is logged    */
#define CFGBUF           512u
#define DEF_SETTLE_MS    3000u          /* the UI is up by then (navprobe's evidence)        */
#define MAX_SETTLE_MS    60000u
#define MAX_READS        4u             /* 3 requested + 1 level-0 read-back inside L2SET=1 */

/* refusal / status codes (logged as why=0x..) */
#define WHY_OK           0x00u
#define WHY_GATE         0x31u          /* dispatcher prologue does not match: nothing called */
#define WHY_CFG          0x32u          /* cfg was clamped                                         */
#define WHY_SKIP         0x33u          /* level-2 gate refused: nothing written                   */
#define WHY_LOG          0x34u          /* the log could not be written: no level-2 write          */
#define WHY_NODATA       0x35u          /* the page-0 table is unusable                            */

/* l2skip reasons (printed together with why=0x33) */
#define L2R_ROW          0x41u          /* the 0x0C row is missing or not state 4                  */
#define L2R_SUB          0x42u          /* the row's sub is not ASP_SUB                            */
#define L2R_V0           0x43u          /* mirror+0x48C is not a state-4 value of that table        */
#define L2R_NVAL         0x44u          /* fewer than two state-4 values: nothing to switch to      */

/* the log writer's chunk: the RAM-dump payload proved 8 KiB fs_write chunks on this firmware */
#define NAVSET_LOG_CHUNK 8192u

u32 navset_log_write(const char *path, const u8 *src, u32 len);
