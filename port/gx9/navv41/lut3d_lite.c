/* lut3d_lite.c -- see lut3d_lite.h.  Freestanding: integer only, no libc, no VFP. */
#include "lut3d_lite.h"

/* group order inside a sub-lattice: which axes sit at lattice index 8 (bit2 = a, bit1 = b,
 * bit0 = c): core, a-face, c-face, b-face, ac-edge, ab-edge, bc-edge, corner.
 * COPIED VERBATIM from repo/developer/src/lut3d.c -- do not sort, do not "optimise". */
static const u8 grp_order[8] = { 0, 4, 1, 2, 5, 6, 3, 7 };

void lut3d_pack(u16 *packed, const u8 *lut)
{
    u32 n = 0, d, g, i, j, k;
    for (d = 0; d < 8; d++) {
        u32 pb = d & 1, pc = (d >> 1) & 1, pa = (d >> 2) & 1;   /* parity of b, c, a */
        for (g = 0; g < 8; g++) {
            u32 want = grp_order[g];
            for (i = pa; i <= 8; i += 2)            /* a = Y   : outer  */
                for (k = pc; k <= 8; k += 2)        /* c = Cb  : middle */
                    for (j = pb; j <= 8; j += 2) {  /* b = Cr  : inner  */
                        u32 m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8);
                        const u8 *e;
                        if (m != want) continue;
                        /* table index: (iy*9 + icb)*9 + icr  with iy = i, icb = k, icr = j */
                        e = lut + ((i * 9 + k) * 9 + j) * 3;
                        packed[2 * n]     = (u16)(e[0] & 63);                              /* a = Y        */
                        packed[2 * n + 1] = (u16)((e[2] & 63) | ((u32)(e[1] & 63) << 6));  /* b = Cr, c = Cb */
                        n++;
                    }
        }
    }
}

/* navv21: the INVERSE of lut3d_pack().  Same permutation, same loops, written the other way
 * round: it walks the hardware order and fills the (iy,icb,icr) table, so the node order has ONE
 * definition in this file and the strength module cannot invent a second one.  Round-trip
 * (unpack(pack(x)) == x) is asserted by test_navv21_str.py on random tables. */
void lut3d_unpack(u8 *lut, const u16 *packed)
{
    u32 n = 0, d, g, i, j, k;
    for (d = 0; d < 8; d++) {
        u32 pb = d & 1, pc = (d >> 1) & 1, pa = (d >> 2) & 1;
        for (g = 0; g < 8; g++) {
            u32 want = grp_order[g];
            for (i = pa; i <= 8; i += 2)
                for (k = pc; k <= 8; k += 2)
                    for (j = pb; j <= 8; j += 2) {
                        u32 m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8);
                        u8 *e;
                        if (m != want) continue;
                        e = lut + ((i * 9 + k) * 9 + j) * 3;
                        e[0] = (u8)(packed[2 * n] & 63);                    /* a = Y  */
                        e[1] = (u8)((packed[2 * n + 1] >> 6) & 63);         /* c = Cb */
                        e[2] = (u8)(packed[2 * n + 1] & 63);                /* b = Cr */
                        n++;
                    }
        }
    }
}

void lut3d_node_ijk(u32 n, u32 *iy, u32 *icb, u32 *icr)
{
    u32 d, g, i, j, k, at = 0;
    for (d = 0; d < 8; d++) {
        u32 pb = d & 1, pc = (d >> 1) & 1, pa = (d >> 2) & 1;
        for (g = 0; g < 8; g++) {
            u32 want = grp_order[g];
            for (i = pa; i <= 8; i += 2)
                for (k = pc; k <= 8; k += 2)
                    for (j = pb; j <= 8; j += 2) {
                        u32 m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8);
                        if (m != want) continue;
                        if (at == n) { *iy = i; *icb = k; *icr = j; return; }
                        at++;
                    }
        }
    }
    *iy = 0; *icb = 0; *icr = 0;                     /* out of range: never on the frame path */
}

void lut3d_sig_bytes(u8 *sig, u32 serial)
{
    /* every serial bit lands in a compared byte; byte 3 is ignored by the firmware's compare */
    sig[0] = (u8)serial;
    sig[1] = (u8)(serial >> 8);
    sig[2] = (u8)(serial >> 16);
    sig[3] = 'L';
    sig[4] = (u8)(0x5800u | (serial >> 24));   /* low byte of the u16 */
    sig[5] = (u8)((0x5800u | (serial >> 24)) >> 8);
    sig[6] = 0x33u;                            /* "3L" magic */
    sig[7] = 0x4Cu;
}

void lut3d_sig_write(u8 *sec, u32 serial)
{
    lut3d_sig_bytes(sec + LUT3D_SIG_OFF, serial);
}

/* navv35 F1: the EXACT rule the firmware's compare 0x0423C628 applies -- bytes 0..2, u16@4 and
 * u16@6; byte 3 is ignored.  1 = the gate would treat the two as the same table (no upload). */
u32 lut3d_sig_equal(const u8 *a, const u8 *b)
{
    if (a[0] != b[0] || a[1] != b[1] || a[2] != b[2]) return 0u;
    if (a[4] != b[4] || a[5] != b[5]) return 0u;      /* u16 @4 */
    if (a[6] != b[6] || a[7] != b[7]) return 0u;      /* u16 @6 */
    return 1u;
}

u32 lut3d_sig_serial(const u8 *sec)
{
    return (u32)sec[LUT3D_SIG_OFF + 0]
         | ((u32)sec[LUT3D_SIG_OFF + 1] << 8)
         | ((u32)sec[LUT3D_SIG_OFF + 2] << 16)
         | (((u32)sec[LUT3D_SIG_OFF + 4]) << 24);
}

void lut3d_apply_packed(u8 *sec, const u16 *packed, u32 serial)
{
    volatile u32 *dst = (volatile u32 *)(void *)(sec + LUT3D_NODE_OFF);
    u32 i;
    for (i = 0; i < LUT3D_NODES; i++) {
        u32 w = (u32)packed[2 * i] | ((u32)packed[2 * i + 1] << 16);
        dst[i] = w;
    }
    sec[0x04] = LUT3D_FLAGS_FULL;        /* GX9: 0x07, not upstream's 0x05 (bit1 = Y from LUT) */
    sec[0x05] = 0;
    sec[0x06] = 0;                       /* u16 value */
    sec[0x07] = 0;
    sec[0x08] = (u8)LUT3D_MODE_CUSTOM;
    sec[0x09] = 0;
    sec[0x0A] = 0;
    sec[0x0B] = 0;
    lut3d_sig_write(sec, serial);
}

void lut3d_disable(u8 *sec)
{
    sec[0x04] = 0;                       /* flags */
    sec[0x05] = 0;
    sec[0x06] = 0;
    sec[0x07] = 0;
    sec[0x08] = 0;                       /* mode 0 = off */
    sec[0x09] = 0;
    sec[0x0A] = 0;
    sec[0x0B] = 0;
}

u32 lut3d_packed_valid(const u16 *packed)
{
    u32 i;
    for (i = 0; i < LUT3D_PACKED_U16; i += 2) {
        if (packed[i] > LUT3D_NODE_MAX0) return 0;
        if (packed[i + 1] > LUT3D_NODE_MAX1) return 0;
    }
    return 1;
}

void lut3d_identity_lut(u8 *lut)
{
    u32 i, j, k, at = 0;
    for (i = 0; i <= 8; i++)              /* iy */
        for (j = 0; j <= 8; j++)          /* icb */
            for (k = 0; k <= 8; k++) {    /* icr */
                u32 y = i * 8u, cb = j * 8u, cr = k * 8u;
                if (y > 63u) y = 63u;
                if (cb > 63u) cb = 63u;
                if (cr > 63u) cr = 63u;
                lut[at + 0] = (u8)y;      /* index (iy*9+icb)*9+icr */
                lut[at + 1] = (u8)cb;
                lut[at + 2] = (u8)cr;
                at += 3;
            }
}

void lut3d_unpack_node(const u16 *packed, u32 n, u8 e[3])
{
    u16 w0 = packed[2 * n], w1 = packed[2 * n + 1];
    e[0] = (u8)(w0 & 63u);                /* Y  */
    e[1] = (u8)((w1 >> 6) & 63u);         /* Cb */
    e[2] = (u8)(w1 & 63u);                /* Cr */
}
