/* lut_str.h -- navv21: the LUT strength rung turned into an actual node table.
 *
 * THE PROBLEM
 *   The GX9 firmware has no "LUT strength" field (that is why navv13 could only print " *" on the
 *   Looks page's third row).  NOVA's own engine does it the only way that can work here: mix the
 *   card table with the identity table on the CPU and upload the RESULT as the table
 *   (repo/developer/src/lutc.c:lut9_strength).  So "strength" is not a new firmware knob, it is one
 *   more table on the SAME section path navv13/navv19/navv20 already own.
 *
 * THIS MODULE
 *   A pure function from (packed card table, rung, card serial) to (packed mixed table, serial):
 *
 *     rung 4 (100%) -> the card table, copied byte for byte (navv21 == navv20 at 100%)
 *     rung 0 (  0%) -> the identity table (= "no LUT" pixels, but the LUT stays switched on)
 *     rung 1..3     -> pack(lut9_strength(unpack(card), 25*rung))   [lutc.c arithmetic, verbatim]
 *
 *   The 6-bit table lives in {Y,Cb,Cr} order (index (iy*9+icb)*9+icr); the section wants the
 *   hardware's parity sub-lattice order.  lut3d_lite.c owns that permutation, so this file unpacks
 *   with lut3d_node_ijk() and repacks with lut3d_pack() -- it never invents a node order.
 *
 * SIGNATURE
 *   The firmware compares the 8-byte signature's bytes 0..2 and u16@4/u16@6, which is how a new
 *   table is told apart from the one already loaded (reports/lut-audit-2026-12-09.md; navv13's
 *   sig_write maps a serial onto exactly those bytes).  A mixed table must therefore carry a
 *   DIFFERENT serial from the card table, or the firmware could keep the old one:
 *       rung 4        : the card's own serial (byte-identical to navv20)
 *       rung 0..3     : (card_serial & 0x00FFFFFF) | ((0x4D + rung) << 24)
 *   which is 4 distinct values that never collide with rung 4's.
 *
 * FREESTANDING: no libc, no I/O.  Static scratch only (4.4 KB); call it from the menu task.
 */
#ifndef LUT_STR_H
#define LUT_STR_H

#include "lut3d_lite.h"

#define LUT_STR_STEPS   5u      /* 0 / 25 / 50 / 75 / 100 percent                       */
#define LUT_STR_DEFAULT 4u      /* 100%: a card that never stored a rung gets navv20's   */
#define LUT_STR_SERIAL_HI 0x4Du /* rung 0..3 -> 0x4D..0x50 in the serial's top byte      */

/* 1 = the rung is addressable by the menu (0..4); callers clamp with lut_str_clamp() instead */
u32  lut_str_valid(u32 rung);
u32  lut_str_clamp(u32 rung);

/* The percent a rung means, in lutc.c's units (0/25/50/75/100). */
u32  lut_str_pct(u32 rung);

/* Unpack the hardware order into the 729x3 {Y,Cb,Cr} table lutc.c works on. */
void lut_str_unpack(const u16 *packed, u8 *lut);

/* Build the mixed packed table for `rung` from the PURE card table.
 *   card_packed : 1458 u16, exactly what a:\NOVALUT.BIN holds (hardware order)
 *   card_serial : the serial the card table carries
 *   out         : 1458 u16, the table to upload
 *   serial_out  : the serial to sign `out` with
 * rung 4 copies card_packed and returns card_serial, so a build at the default rung writes the
 * same 2924 section bytes as navv20. */
void lut_str_build(const u16 *card_packed, u32 rung, u32 card_serial,
                   u16 *out, u32 *serial_out);

/* 1 = the two packed tables are equal (for the log/tests: "the rung moved nothing") */
u32  lut_str_same(const u16 *a, const u16 *b);

#endif /* LUT_STR_H */
