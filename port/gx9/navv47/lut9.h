/* lut9.h -- navv21: NOVA's LUT COMBINE MATHS (repo/developer/src/lutc.c), ported verbatim.
 *
 * WHAT THIS IS
 *   The one piece of upstream NOVA that is pure integer maths on the camera's 9x9x9 YCbCr table
 *   (repo/developer/src/lutc.c, 69 lines, sha256 177785fc...f5082e5; header lutc.h sha256
 *   44b969ba...2484595).  It contains NO firmware address, does not include plat.h and has no
 *   float and no 64-bit division -- reports/upstream-port-2026-12-11.md section 1.4 measured it as
 *   "0 dependencies, 0 unknown points", the only upstream colour module in that state.
 *
 *   This file exists so that the Looks page's third row ("LUT strength") can become a real control:
 *   the strength is not a knob in the GX9 firmware, so we compute a MIXED table here and hand the
 *   result to the SAME section writer navv13/navv19 already use (lut3d_pack + lut3d_apply_packed,
 *   i.e. lut_hook.c's lut3d_menu_apply()).  No new hook, no new firmware address.
 *
 * BYTE-EXACT CONTRACT (test_navv21_lut9.py)
 *   Every function below is a line-for-line copy of lutc.c.  The test compiles the ORIGINAL
 *   repo/developer/src/lutc.c for armv7a-none-eabi with -Dlut9_xxx=nova_lut9_xxx and runs it and
 *   this file in the same unicorn instance on the same inputs: the 2187-byte results must be equal
 *   for all five strengths 0/25/50/75/100 and for sample/compose/blend/luma/apply/identity.  If
 *   anyone "simplifies" a rounding term below, that test fails.
 *
 * WHAT WAS ADDED (and only this)
 *   - the 5-step strength scale the menu uses, LUT9_STRENGTH_STEPS / lut9_strength_s(), because
 *     upstream's 0..100 is a continuous parameter a 5-value menu row cannot address (README says
 *     why 5 and not 0..100: the row is cycled with a key, and upstream's own preview rungs are
 *     0/25/50/75/100 -- feat.c's strength walk is 25 apart).
 *   - nothing else: no new arithmetic, no reordered loop, no changed constant.
 *
 * FREESTANDING: no libc, no heap, no I/O, integer only.  Same build flags as lut3d_lite.c.
 */
#ifndef LUT9_H
#define LUT9_H

#ifdef LUT9_HOST
#include <stdint.h>
typedef uint8_t  lu8;
#else
#include "plat_gx9.h"
typedef u8 lu8;
#endif

#define LUT9_BYTES 2187            /* 729 nodes x {Y, Cb, Cr}, 6-bit values (lutc.h: LUT9_BYTES) */

/* The menu's strength scale.  Five rungs, 0..4, mapped to upstream's 0..100 percent by 25.
 * 4 == 100 == "the card table, untouched" -- that identity is asserted (a 100% mix must be a
 * byte-for-byte copy of the source table, so navv21 at 100% writes exactly navv20's bytes). */
#define LUT9_STRENGTH_STEPS 5u
#define LUT9_STRENGTH_PCT   25   /* one rung in upstream's units */

/* trilinear sample of table t at 8-bit YCbCr given in Q8 (code << 8); out[3] in Q8 6-bit units */
void lut9_sample(const lu8 *t, int yq8, int cbq8, int crq8, int out[3]);
/* out(node) = b(a(node)): the table that does "a, then b" in one pass.  out may alias a (not b). */
void lut9_compose(const lu8 *a, const lu8 *b, lu8 *out);
/* dst = identity + s/100 * (src - identity) (s 0..100; 0 = identity, 100 = src); dst may alias src */
void lut9_strength(const lu8 *src, lu8 *dst, int s);
/* dst = base + s/100 * (src - base); dst may alias src or base */
void lut9_blend(const lu8 *base, const lu8 *src, lu8 *dst, int s);
void lut9_identity(lu8 *dst);
/* output Y (8-bit code, Q4: 0..4080) of t for a neutral input of 8-bit code y (0..255) */
int  lut9_luma_q4(const lu8 *t, int y);
/* apply t to one 8-bit full-range BT.601 YCbCr pixel (previews) */
void lut9_apply_ycc(const lu8 *t, int y, int cb, int cr, int *oy, int *ocb, int *ocr);

/* ---- the menu scale ---------------------------------------------------------------------- */
/* rung (0..4, clamped) -> upstream percent (0/25/50/75/100) */
static inline int lut9_strength_s(unsigned rung)
{
    if (rung >= LUT9_STRENGTH_STEPS) rung = LUT9_STRENGTH_STEPS - 1u;
    return (int)rung * LUT9_STRENGTH_PCT;
}
/* 1 = two 729x3 tables are equal (used to prove "0% == identity" without libc) */
static inline int lut9_same(const lu8 *a, const lu8 *b)
{
    int i;
    for (i = 0; i < LUT9_BYTES; i++) if (a[i] != b[i]) return 0;
    return 1;
}

#endif /* LUT9_H */
