/* lut3d_lite.h -- navv13: the 3D LUT section layout and the NOVA packing/apply rules.
 *
 * WHY THIS EXISTS
 *   NOVA's Looks/Film engine is built on lut3d.c (repo/developer/src/lut3d.c, GX80 1.2).  That file
 *   is compiled for the host tree, but on the GX9 the section offset, the flags byte and the apply
 *   call site are DIFFERENT (reports/lut-debug-2026-12-09.md):
 *
 *     image + 0x14e4   section (NOT 0x205c: 0x205c = 0x14e4 + 0xb78 is the 0xA8 block after the
 *                      8-byte signature, reports/lut-audit-2026-12-09.md)
 *       +0x000 u32  unit
 *       +0x004 u8   flags   GX9 apply splits it into bit0 / bit1 / bit3 (bit2 is never read);
 *                           control word = b0 | b1<<1 | b0<<2 | b3<<3 -> 0x7C028E00.
 *                           0x05 and 0x07 differ in bit1 only; 0x07 is the complete LUT
 *                           (GX80 measured + the third-party GX9 route; 0x05 = chroma only).
 *       +0x006 u16  value
 *       +0x008 u32  mode    7 = custom (nodes are taken from this section)
 *       +0x00c      729 nodes x {u16 a, u16 bc}, eight parity sub-lattices in the order
 *                   {0,4,1,2,5,6,3,7}, counts 125/100/100/80/100/80/80/64
 *       +0xb70 u8[8] signature: compared bytes 0..2 and u16 @4 / u16 @6; byte 3 is IGNORED
 *       +0xb78..    the 0xA8 block that belongs to the builder -- never touched here
 *
 * WHAT IS BYTE-IDENTICAL TO NOVA
 *   lut3d_pack() is a line-for-line port of repo/developer/src/lut3d.c:lut3d_pack() (the parity
 *   sub-lattice order).  A host test compiles the ORIGINAL file and this one and compares their
 *   output on the same tables (test_lut3d_pack.py).  The third-party packer uses axis-major order
 *   n=(iy*9+icb)*9+icr; on an asymmetric table that differs from NOVA in 727/729 nodes, which is
 *   exactly why identity tables cannot catch it.  Do not "simplify" this loop.
 *
 * WHAT IS DELIBERATELY DIFFERENT
 *   lut3d_apply_packed() writes flags 0x07 (not NOVA's 0x05) because the GX9's own apply code at
 *   0x0403e990 proves bit1 is a separate control bit.  The value/mode are 0/7 as upstream.
 *
 * This file is freestanding: no libc, no floating point, no 64-bit division.
 */
#ifndef LUT3D_LITE_H
#define LUT3D_LITE_H

#ifdef LUT3D_HOST
#include <stdint.h>
typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
#else
#include "plat_gx9.h"
#endif

#define LUT3D_NODES        729u
#define LUT3D_NODE_OFF     0x00Cu      /* first node, inside the section                       */
#define LUT3D_SEC_OFF      0x14E4u     /* section = image + 0x14E4                            */
#define LUT3D_SIG_OFF      0xB70u      /* 8-byte signature                                    */
#define LUT3D_SEC_LEN      0xB78u      /* section length; +0xB78 starts the builder's 0xA8 block */
#define LUT3D_PACKED_U16   1458u       /* 729 x 2 u16                                          */
#define LUT3D_PACKED_BYTES 2916u       /* 729 x 4 bytes: what one apply copies                */
#define LUT3D_MODE_CUSTOM  7u
#define LUT3D_FLAGS_FULL   0x07u       /* b0 | b1 | b3 == 0; b0 enable, b1 Y-from-LUT, b3 delta */
#define LUT3D_NODE_MAX0    63u         /* first u16: 6-bit Y                                   */
#define LUT3D_NODE_MAX1    4095u       /* second u16: 6-bit Cr | Cb<<6                         */

/* Pack a 729x3 table {Y,Cb,Cr} (entry index (iy*9+icb)*9+icr, each value 0..63) into the hardware
 * node order.  Byte-identical to NOVA lut3d_pack(); see the header comment. */
void lut3d_pack(u16 *packed, const u8 *lut);

/* navv21: the inverse of lut3d_pack() -- hardware order back into the 729x3 (iy,icb,icr) table.
 * Same permutation as lut3d_pack(), written from the same loops; unpack(pack(x)) == x. */
void lut3d_unpack(u8 *lut, const u16 *packed);

/* The (iy, icb, icr) of hardware node n (0..728), by replaying the same eight sub-lattices.
 * Used by the tests and by the identity verifier; not on the frame path. */
void lut3d_node_ijk(u32 n, u32 *iy, u32 *icb, u32 *icr);

/* Write the whole section for custom mode 7: 2916-byte node copy, flags 0x07, value 0, mode 7,
 * signature.  `packed` must be 4-byte aligned; `sec` is image+0x14E4 (4-byte aligned). */
void lut3d_apply_packed(u8 *sec, const u16 *packed, u32 serial);

/* Switch the section off the way lut3d_disable() does: flags 0, value 0, mode 0. */
void lut3d_disable(u8 *sec);

/* Signature write: serial bits land ONLY in bytes the firmware compares (0..2, u16@4, u16@6);
 * byte 3 is the constant 'L' and u16@6 is the "3L" magic. */
void lut3d_sig_write(u8 *sec, u32 serial);
u32  lut3d_sig_serial(const u8 *sec);          /* the inverse, for the log (bytes 0..2 + u16@4) */

/* navv35 F1: format the SAME eight bytes without a section (what the relay would store). */
void lut3d_sig_bytes(u8 *sig, u32 serial);

/* navv35 F1: the firmware's own "same table?" rule (0x0423C628): compare bytes 0..2, u16@4, u16@6;
 * byte 3 is ignored.  1 = the gate would NOT upload (the two signatures are the same to it). */
u32  lut3d_sig_equal(const u8 *a, const u8 *b);

/* 1 = every node word is in range (first u16 <= 63, second <= 4095); 0 = not a packed table. */
u32 lut3d_packed_valid(const u16 *packed);

/* Fill a 729x3 table with the identity LUT: entry (i,j,k) -> {min(8*i,63), min(8*j,63), min(8*k,63)}
 * with the table order (iy=i, icb=j, icr=k) this project uses. */
void lut3d_identity_lut(u8 *lut);

/* One node of a packed table -> the three 6-bit table bytes (inverse of the pack for that node). */
void lut3d_unpack_node(const u16 *packed, u32 n, u8 e[3]);

#endif /* LUT3D_LITE_H */
