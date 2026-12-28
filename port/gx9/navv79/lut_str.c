/* lut_str.c -- see lut_str.h.  All arithmetic comes from the byte-exact lutc.c port (lut9.c); all
 * node ordering comes from lut3d_lite.c.  This file only decides WHICH rung means what and which
 * signature serial the result carries.
 *
 * Freestanding: no libc, no heap, no I/O, integer only.
 */
#include "lut_str.h"
#include "lut9.h"

/* two 729x3 tables of scratch (static: a strength change must not spend the payload's stack) */
static u8 g_card_lut[LUT9_BYTES];
static u8 g_mix_lut[LUT9_BYTES];

u32 lut_str_valid(u32 rung) { return rung < LUT_STR_STEPS ? 1u : 0u; }

u32 lut_str_clamp(u32 rung) { return rung < LUT_STR_STEPS ? rung : LUT_STR_STEPS - 1u; }

u32 lut_str_pct(u32 rung) { return lut_str_clamp(rung) * (u32)LUT9_STRENGTH_PCT; }

void lut_str_unpack(const u16 *packed, u8 *lut) { lut3d_unpack(lut, packed); }

void lut_str_build(const u16 *card_packed, u32 rung, u32 card_serial,
                   u16 *out, u32 *serial_out)
{
    u32 i;
    rung = lut_str_clamp(rung);

    /* 100%: the card table itself.  A byte copy (not a 100% blend) so the default rung provably
     * writes navv20's section bytes, and so a future change to the blend cannot move it. */
    if (rung == LUT_STR_STEPS - 1u) {
        for (i = 0; i < LUT3D_PACKED_U16; i++) out[i] = card_packed[i];
        *serial_out = card_serial;
        return;
    }

    lut_str_unpack(card_packed, g_card_lut);
    lut9_strength(g_card_lut, g_mix_lut, (int)lut_str_pct(rung));
    lut3d_pack(out, g_mix_lut);
    *serial_out = (card_serial & 0x00FFFFFFu) |
                  ((u32)(LUT_STR_SERIAL_HI + rung) << 24);
}

u32 lut_str_same(const u16 *a, const u16 *b)
{
    u32 i;
    for (i = 0; i < LUT3D_PACKED_U16; i++) if (a[i] != b[i]) return 0u;
    return 1u;
}
