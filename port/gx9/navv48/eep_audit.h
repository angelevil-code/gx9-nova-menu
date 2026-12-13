/* eep_audit.h -- navv14: the side-write audit the red team's P0-1 asked for.
 *
 * WHAT THE FIRMWARE REALLY DOES
 *   A level-2 commit is not "write one field".  The case body re-pumps the whole 664-byte settings
 *   block 0x03EAF000..0x03EAF664 into the RAM mirror at 0x0613B518 (the `eep_fix` block), so ONE
 *   item can silently change OTHER items.  Measured on the real dump (reports/redteam-*.md):
 *     0x007B=1  ->  0x0008 Rec Quality 0x0020 -> 0x0021, 0x005B 0x00 -> 0x01
 *     0x002A=1  ->  Rec Quality 0x0020 -> 0x8020
 *   ...and writing the original value back still leaves 33-35 bytes that are not what they were,
 *   while page 9 keeps showing 0x005B=OFF.  A payload that only reads back ITS row cannot see this.
 *
 * WHAT THIS MODULE DOES
 *   ea_begin()  snapshot eep[0..0x664)
 *   ea_end()    read it again, diff, and keep the first EA_LOG (addr, old, new) triples plus the
 *               FULL changed-byte count.  ea_text() renders them as `addr:old:new;...` for the log;
 *               the count is always the true one, even when more than EA_LOG bytes moved.
 *
 * WHERE IT IS CALLED
 *   inside p0_call()/p9_call() -- i.e. around EVERY firmware dispatcher call of either camera page,
 *   level 1 and level 2, in both the direct (UIQ=0) and the UI-task (UIQ=1) paths.  Nothing here
 *   runs when REAL=0 or P9REAL=0: those paths never reach a call.
 *
 * COST
 *   two 1636-byte snapshots in .bss and 2 x 1636 byte loads per call.  Commits are user-paced.
 */
#ifndef EEP_AUDIT_H
#define EEP_AUDIT_H

#include "plat_gx9.h"           /* u8/u16/u32 + p_peek8 */

#define EA_BASE 0x03EAF000u     /* the settings block (gx9.h EEP_BASE)                          */
#define EA_MIR  0x0613B518u     /* ... and its RAM mirror (the `eep_fix` block the case bodies
                                 * re-pump).  The red team measured the visible damage HERE
                                 * (0x0613B618 0x20->0x21, 0x0613B63D 0x00->0x01 for 0x007B=1),
                                 * so both copies are audited: offsets [0,EA_LEN) = eep,
                                 * [EA_LEN,2*EA_LEN) = mirror.  */
#define EA_LEN  0x664u          /* 664 B each: 0x03EAF000..0x03EAF664 and 0x0613B518..+0x664   */
#define EA_LOG  16u             /* how many changed bytes the log names (the count is exact)   */
#define EA_TEXT 300             /* 16 * "03EAF008:20:21;" (15) + NUL + slack                  */

/* snapshot / diff.  ea_end() returns the number of changed bytes of this call. */
void ea_begin(void);
u32  ea_end(void);

/* the last call's numbers: changed bytes, how many were named, and the text ("a:o:n;a:o:n;") */
u32  ea_count(void);
u32  ea_named(void);
int  ea_text(char *dst, int cap);       /* 0 = nothing changed (dst[0] = 0) */


void ea_reset(void);                    /* entry(): forget everything (REAL=0 prints no field) */

/* navv18: the first changed byte whose address is NOT in either half-open range, or 0xFFFFFFFF.
 * The commit paths use it to name the byte a side write touched: [field, field+width) in the
 * mirror and the same range in the eep copy are "ours", everything else is the report's SIDEBAR.
 * Only the first EA_LOG changed bytes are named, which is enough for the whitelist (0-2 own
 * bytes + the side bytes a case body can add). */
u32  ea_first_outside(u32 lo_a, u32 hi_a, u32 lo_b, u32 hi_b);

#endif /* EEP_AUDIT_H */
