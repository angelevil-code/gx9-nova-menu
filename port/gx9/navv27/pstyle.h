/* pstyle.h -- navv27: PSTYLE_SET, the first control that really changes the camera's Photo Style.
 *
 * WHAT IS "THE PHOTO STYLE" (reports/ps-u1-2026-12-12.md, grade A)
 *   The 664 B settings block is at 0x03EAF000 in the EEP copy and at 0x0613B518 in the RAM copy
 *   (the same block lives INSIDE the 0x06137C90 mirror at +0x3888).  Its block header is
 *
 *       +0 = 0x48, +1 = 0x00, +2 = STYLE, +3 = VARIANT ...
 *
 *   `+2/+3` is the authoritative storage:
 *     * 0x0613B51A/B (RAM copy) is DERIVED -- the publisher 0x0401C530 starts with
 *       memcpy(0x0613B518, 0x03EAF000, 0x664), so any direct write there is overwritten;
 *     * 0x0613810C/D (mirror+0x47C/+0x47D, the "effective" copy read by the apply path) is also
 *       DERIVED -- the whole image has exactly ONE writer, 0x0401C550/0x0401C562 inside the same
 *       publisher;
 *     * 0x06350C68 is NOT a third copy (PS-engine working code; 11 dumps have it 00).
 *
 *   The publisher is reached from the republish hook 0x0401E03E (36 bl + 130 b.w callers, one per
 *   settings-setter tail).  The hook reads EEP+2/+3 through 0x0401DC60 and calls the publisher.
 *
 * WHAT THIS MODULE DOES
 *   1. snapshot the 664 B block (and the 0x20 B counter region) in RAM;
 *   2. write exactly 2 bytes: EEP+2 = style code, EEP+3 = variant;
 *   3. ask the firmware to publish:
 *        PSTYLE_PUB=1  call the hook 0x0401E03E (opt-in; see "UNPROVEN" below);
 *        PSTYLE_PUB=0  do not call it -- the next firmware republish (any settings-setter tail,
 *                      which is what the 130 b.w sites are) will pick the two bytes up.  The
 *                      deferred check at release re-reads the three sites and reports what really
 *                      happened.
 *   4. read back all three sites; a strict mask proves nothing else in the 664 B EEP block, the
 *      664 B RAM block or the 0x03E9F100 counter region moved; the effective copy +2/+3 must be
 *      the requested pair;
 *   5. on FAIL, restore the original two bytes (and republish, when the publisher was called) and
 *      say so in the log (`rb=ok` / `rb=fail`).
 *
 * REVERSIBILITY
 *   Before writing, the original pair is saved to a:\NAVPS27.ORIG (8 B: 'P','S','2','7', style,
 *   variant, ~style, ~variant).  A later flight with PSTYLE_RESTORE=1 (or the menu row
 *   "Restore style") puts it back -- also across a power cycle, which RAM alone cannot do.
 *
 * UNPROVEN (reports/navv27-2026-12-12.md 3)
 *   The publisher call was executed in unicorn: the three authoritative stores LAND (EEP+2,
 *   RAM+2 and mirror+0x47C all become the requested byte), but the function does NOT RETURN in the
 *   offline model.  It enters the firmware's IRQ lock/restore helpers (0x04326468 / 0x041B1C30,
 *   ARM mode: cpsid i / mrs / mrc p15 / ldrex/strex), reads the hardware register 0x10000000 (not
 *   mapped in the dump model) and finally jumps through RAM-resident state the dump does not carry.
 *   So the offline answer is: "not certifiable", NOT "safe".  Hence PSTYLE_PUB defaults to 0 and a
 *   card that wants the direct call must spell PSTYLE_PUB=1.
 */
#ifndef PSTYLE_H
#define PSTYLE_H

#include "plat_gx9.h"

/* ---- the measured addresses (reports/ps-u1-2026-12-12.md 2.1/2.2) ---------------------------- */
#define PS_EEP_BASE      0x03EAF000u
#define PS_RAM_BASE      0x0613B518u
#define PS_MIR_BASE      0x06137C90u
#define PS_BLOCK_LEN     0x664u
#define PS_EEP_STYLE     (PS_EEP_BASE + 2u)
#define PS_EEP_VAR       (PS_EEP_BASE + 3u)
#define PS_RAM_STYLE     (PS_RAM_BASE + 2u)
#define PS_RAM_VAR       (PS_RAM_BASE + 3u)
#define PS_MIR_STYLE     (PS_MIR_BASE + 0x47Cu)
#define PS_MIR_VAR       (PS_MIR_BASE + 0x47Du)
#define PS_CTR_BASE      0x03E9F100u
#define PS_CTR_LEN       0x20u
#define PS_PUB_ADDR      0x0401E03Eu         /* the republish hook, called with the Thumb bit */
#define PS_PUB_PRE0      0x5FFCE92Du         /* "2d e9 fc 5f" push.w {r2,r3,r4-r8,sb,sl,fp,ip,lr} */
#define PS_PUB_PRE1      0x46682100u         /* "00 21 68 46" movs r1,#0 ; mov r0,sp          */
#define PS_ORIG_PATH     "a:\\NAVPS27.ORIG"
#define PS_LOG_PATH      "a:\\NAVPS27.LOG"

/* ---- refusal reasons (the log's why=) -------------------------------------------------------- */
#define PS_WHY_NONE      0u
#define PS_WHY_SWITCH    1u   /* PSTYLE_SET=0                                                   */
#define PS_WHY_REAL      2u   /* PSTYLE_SET=1 but REAL=0                                        */
#define PS_WHY_GUARD     3u   /* PSTYLE_SET=1 but SUBMIT_GUARD=0 (never write without a way back)*/
#define PS_WHY_STYLE     4u   /* PSTYLE_STYLE outside the measured 13-entry code table           */
#define PS_WHY_VAR       5u   /* PSTYLE_VAR outside 0..3                                         */
#define PS_WHY_PRE       6u   /* the publisher prelude is not the measured V1.51 bytes           */
#define PS_WHY_ORIG      7u   /* PSTYLE_RESTORE=1 and there is no saved original                  */

/* ---- the measured style code table ----------------------------------------------------------
 * 0x0401DC60 (the firmware's own "read style/variant" function) singles out exactly these 13 codes
 * for special handling: {0x0B,0x10,0x11,0x12,0x27,0x34,0x44,0x49,0x4A,0x4B,0x52,0x56,0x64}.
 * GX9 is the 13-entry Photo Style list, so PSTYLE_STYLE is an INDEX into this table.  The order is
 * the numeric/compare order of that function; it is NOT proven to be the on-screen order (that
 * needs a menu-walk dump -- still open, reports/ps-u1 3.3).  Index 0 = 0x0B = the style every dump
 * of this camera carries, i.e. "no change" when the key is omitted.
 */
u32 pst_style_count(void);
u32 pst_style_code(u32 idx);

/* ---- lifecycle ------------------------------------------------------------------------------ */
/* latch the card's request.  `set`/`restore`/`pub` are the switches, `style`/`var` the requested
 * pair, `real`/`guard` the two gates PSTYLE_SET needs (REAL=1, SUBMIT_GUARD=1). */
void pst_init(u32 set, u32 restore, u32 pub, u32 style, u32 var, u32 real, u32 guard);
int  pst_on(void);                 /* PSTYLE_SET latched on (REAL=1 and SUBMIT_GUARD=1 too)      */
int  pst_restore_on(void);         /* PSTYLE_RESTORE latched on                                   */
int  pst_done(void);               /* this flight already ran its one-shot                        */
int  pst_rest_ran(void);           /* the restore direction already ran                           */
int  pst_ran(void);
u32  pst_ok(void);                 /* the last run ended with every site at the requested pair   */
u32  pst_why(void);
u32  pst_pub(void);                /* 1 = the publisher was called                                */
u32  pst_sync_code(void);          /* 0 skip, 1 ok, 2 fail                                        */
u32  pst_log_write(void);          /* write a:\NAVPS27.LOG (only when a switch is on)              */
u32  pst_log_bytes(void);

/* ---- the one-shot runs ---------------------------------------------------------------------- */
int  pst_run(void);                /* write + publish + read back + mask; 0 = refused/done       */
int  pst_restore(u32 why, u32 force);  /* put the saved original back (force = the menu row)     */
void pst_defer_check(void);        /* release-time re-read for the PSTYLE_PUB=0 path             */

/* the NOVAHOLD.LOG line ("" when the card never asked) */
const char *pst_line(void);

#endif /* PSTYLE_H */
