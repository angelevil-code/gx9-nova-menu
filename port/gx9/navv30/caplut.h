/* caplut.h -- navv30: CAPLUT, the photo half of the LUT (get the look into the JPEG).
 *
 * WHY THIS EXISTS  (reports/ps0c-lut-2026-12-12.md, evidence level A for every address below)
 *   navv26/navv28 write the 3D LUT into the *display* section, so the live view carries the look.
 *   The photo does not: the stills pipeline builds its own develop record on the stack
 *   (0x040513BC/0x04051A46) and hands it to 0x041D09C0 -> 0x041C7E80.  That function does NOT
 *   test the user's Photo Style; it tests ONE field:
 *
 *       if (record[0x18C] != 0) { sec[8] = 7; copy 729 nodes from record[0x18C]; }
 *
 *   and the firmware's own style 0x0C branch (which is the only thing that ever fills that field)
 *   never runs on a GX9 because the boot code clears the global slot table.  So the shortest,
 *   safest way to get the look into the photo is to hand 0x041C7E80 the record it wants:
 *
 *     record[0x18C] = &D           (our 64 B, 8 x {u16 count; u16 pad; u32 src} descriptor)
 *     record[0x190] = record[0x194] = 0   (model/version; C level -- semantics never read, see 5.3)
 *     sec[4]        = 0x07         (after 0x041C7E80: its tail overwrites the byte with 0x05,
 *                                   the chroma-only trap, from the style table at 0x04693244)
 *
 *   It writes NO EEP, NO 0x074F2544, NO 0x05F7EB5C, and it does NOT patch 0x041C7E80.
 *
 * THE THREE SITES (all four-byte, all verified against out/gx9_dec/03_program.bin)
 *   A  0x04051C82  `mov r1,r5 ; mov r0,sp`  -> b.w  stub A
 *      right after the stills record builder returns, before `bl 0x041D09C0` (0x04051C86).
 *   B  0x041D0CC4  `bl 0x041D10BC`          -> bl   stub B
 *      the one call site that READS sec[4] (and turns it into the strength 0x83), reached from
 *      0x041D0CBE `bl 0x041C7E80`, i.e. after the firmware's own flags overwrite.
 *   C  0x04052412  `bl 0x0420435E`          -> bl   stub C       (ONLY with CAPLUT_SCOPE=1)
 *      the second record path (0x04052394, record kind 1) built with the SAME builder; it is the
 *      only other caller of 0x040513BC, so SCOPE=1 is "the photo AND the other image".
 *
 * THE VIDEO PATH IS NOT TOUCHED.  The kind-8 single-image wrapper 0x04050C66 -> 0x040508FC calls
 * the same develop (0x041D09C0) but its builder ZEROES record[0x188]/[0x18C] explicitly, so the
 * 0x0C branch cannot fire there; none of our three sites is on that chain (0x04050C6E/0x04050C76).
 *
 * FAIL-CLOSED
 *   install(): the LUT engine must be the one and only table source (LUTHOOK=1, a validated
 *   a:\NOVALUT.BIN); each site word AND its two neighbours must be the analysed bytes; the stub
 *   page (0x03E9F120, the 3552 B of 0xFF right after loader_status that EVERY hardware dump shows
 *   untouched) must still be 0xFF or our own previous stub; every write is read back; any failure
 *   restores whatever was already written and returns a CAPLUT_WHY_* code with no site patched.
 *   release(): a site is restored only when it still holds OUR word; the stubs are NEVER wiped
 *   (the P0 rule: another core may still hold the branch in its I-cache).
 *
 * NO STACK IN THE STUBS.  The three stubs are assembled blobs (caplut_stub.S) copied into the
 * firmware's near page; they only use r2/r3 (caller-saved and dead at every continuation), never
 * touch SP, and leave r0/r1/r4-r11/SP/LR exactly as the displaced instruction did.
 */
#ifndef CAPLUT_H
#define CAPLUT_H

#include "plat_gx9.h"

/* ---------------------------------------------------------------------------------------------
 * 1. the firmware sites (A: image bytes, rediscovered by check_navv30.py from 03_program.bin)
 * ------------------------------------------------------------------------------------------- */
#define CAPLUT_SITE_A          0x04051C82u
#define CAPLUT_SITE_A_ORIG     0x46684629u   /* 29 46 68 46 = mov r1,r5 ; mov r0,sp            */
#define CAPLUT_SITE_A_CONT     0x04051C86u   /* bl 0x041D09C0 (the develop call)               */
#define CAPLUT_SITE_A_NEXT     0xF17Eu       /* u16 @0x04051C86: the first half of that BL     */
#define CAPLUT_SITE_A_PREV     0xF7FFu       /* u16 @0x04051C7E: the first half of the builder  */
                                             /* call 0x04051C7E `bl 0x040513BC` (a neighbour)   */

#define CAPLUT_SITE_B          0x041D0CC4u
#define CAPLUT_SITE_B_ORIG     0xF9FAF000u   /* 00 f0 fa f9 = bl 0x041D10BC                    */
#define CAPLUT_SITE_B_CONT     0x041D0CC8u   /* the instruction the displaced BL returns to    */
#define CAPLUT_SITE_B_PREV     0x4620u       /* u16 @0x041D0CC2: mov r0,r4                     */
#define CAPLUT_SITE_B_NEXT     0x4620u       /* u16 @0x041D0CC8: mov r0,r4                     */
#define CAPLUT_APPLY_B         0x041D10BCu   /* the function that reads sec[4] (0x83 vs 0x80)  */

#define CAPLUT_SITE_C          0x04052412u   /* CAPLUT_SCOPE=1 only                            */
#define CAPLUT_SITE_C_ORIG     0xFFA4F1B1u   /* b1 f1 a4 ff = bl 0x0420435E                    */
#define CAPLUT_SITE_C_CONT     0x04052416u
#define CAPLUT_SITE_C_PREV     0x4668u       /* u16 @0x04052410: mov r0,sp                     */
#define CAPLUT_SITE_C_NEXT     0x6B60u       /* u16 @0x04052416: ldr r0,[r4,#0x34]             */
#define CAPLUT_NEXT_C          0x0420435Eu

/* the LUT section, relative to the image the record points at (record[0]) */
#define CAPLUT_SEC_OFF         0x14E4u       /* sec = image + 0x14E4                           */
#define CAPLUT_SEC_FLAGS       4u            /* sec[4] = flags; 0x07 = the full (Y+chroma) LUT */
#define CAPLUT_FLAGS_FULL      0x07u
#define CAPLUT_REC_DESC        0x18Cu
#define CAPLUT_REC_MODEL       0x190u
#define CAPLUT_REC_VERSION     0x194u
/* record[0x2A] = the STYLE BYTE.  0x041C7E80 dispatches on it (0x041C7EC0 ldrb [r5,#0x2a] /
 * 0x041C7EC6 subs #0xb / 0x041C7ECC tbb) and only the 0x0C entry reads record[0x18C]; a record
 * built for the operator's Standard style (0x0B) would ignore the descriptor completely.  The
 * stub therefore writes 0x0C into the RECORD only -- the camera setting is untouched.  This is
 * the 14th injected byte and the one deviation from the 13-byte list in
 * reports/ps0c-lut-2026-12-12.md 5.3 (see reports/navv30-2026-12-12.md 2.3). */
#define CAPLUT_REC_STYLE       0x2Au
#define CAPLUT_STYLE_CUSTOM    0x0Cu

/* ---------------------------------------------------------------------------------------------
 * 2. the near page: 0x03E9F120 is the 3552 B of 0xFF that follows loader_status (0x03E9F100+0x20)
 * -------------------------------------------------------------------------------------------
 * Evidence: all ten hardware dumps that cover the address (A1-liveview, B1..B4, D-downkey,
 * GX9RAM_full, K-aeflock, M-menukey, U-upkey) read 0xFF from 0x03E9F120 up to the end of the
 * covered block; the loader writes 0x03E9F000..0x03E9F11F (288 B) and loader_status, nothing
 * else.  So the page's tail is the second near slot the payload can own OUTRIGHT, without
 * borrowing the 104-byte loader-slot partition navv7..navv28 already fills.
 * A stub needs 8 B (ldr.w pc,[pc,#0] + relay) in the navv13/29 pattern; these stubs are the whole
 * body instead (<= 44 B each), because the payload is 56 MiB away and every jump out is a `bx`. */
#define CAPLUT_SLOT            0x03E9F120u
#define CAPLUT_SLOT_LEN        0x100u        /* what install() checks/uses (0x03E9F120..0x03E9F21F) */
#define CAPLUT_SLOT_FILL       0xFFu
#define CAPLUT_STUB_A          (CAPLUT_SLOT + 0x00u)
#define CAPLUT_STUB_B          (CAPLUT_SLOT + 0x40u)
#define CAPLUT_STUB_C          (CAPLUT_SLOT + 0x80u)
#define CAPLUT_STUB_STRIDE     0x40u

/* blob lengths and literal offsets -- VERIFIED at build time by disassembling caplut_stub.o
 * (build_navv30.sh) and re-derived from the object by check_navv30.py.  Every literal starts as 0
 * and is filled in by install(). */
#define CAPLUT_STUB_A_LEN      0x34u
#define CAPLUT_A_CNT_OFF       0x28u
#define CAPLUT_A_DESC_OFF      0x2Cu
#define CAPLUT_A_CONT_OFF      0x30u
#define CAPLUT_STUB_B_LEN      0x20u
#define CAPLUT_B_CNT_OFF       0x18u
#define CAPLUT_B_APPLY_OFF     0x1Cu
#define CAPLUT_STUB_C_LEN      0x30u
#define CAPLUT_C_CNT_OFF       0x24u
#define CAPLUT_C_DESC_OFF      0x28u
#define CAPLUT_C_NEXT_OFF      0x2Cu

/* the descriptor (64 B) and the node buffer (729 x u32 = 2916 B) live in the payload's own BSS:
 * the nodes ARE the existing packer's output (lut3d_pack_table(sel), 4-byte aligned), never a
 * re-implementation of the packing (reports/lut-capture-2026-12-12.md 12). */
#define CAPLUT_DESC_LEN        64u
#define CAPLUT_NODES           729u
#define CAPLUT_NODE_BYTES      2916u

/* ---------------------------------------------------------------------------------------------
 * 3. verdicts.  Distinct from navanav's 0x2x, mute's 0x4x, LUT's 0x6x and the release 0x7x.
 * ------------------------------------------------------------------------------------------- */
#define CAPLUT_OK              0x00u
#define CAPLUT_WHY_NOLUT       0x81u    /* LUTHOOK=0: there is no table to inject (log: skip nolut) */
#define CAPLUT_WHY_INIT        0x82u    /* the LUT module did not initialise                            */
#define CAPLUT_WHY_NOCARD      0x83u    /* no validated a:\NOVALUT.BIN                                  */
#define CAPLUT_WHY_TABLE       0x84u    /* the packer's table is missing or not 4-byte aligned           */
#define CAPLUT_WHY_SLOT        0x85u    /* the near page is neither 0xFF nor our own previous stubs      */
#define CAPLUT_WHY_SITE        0x86u    /* a site word or one of its neighbours is not what we analysed  */
#define CAPLUT_WHY_BLOB        0x87u    /* a stub blob is not the shape/time we claim                    */
#define CAPLUT_WHY_ENC         0x88u    /* a branch does not encode / decode back to the stub            */
#define CAPLUT_WHY_READBK      0x89u    /* a written stub or site word did not read back                 */
#define CAPLUT_WHY_SITE_C      0x8Au    /* SCOPE=1 and site C is not what we analysed                    */
#define CAPLUT_REL_OK          0x00u
#define CAPLUT_REL_READBK      0x8Bu
#define CAPLUT_REL_NOTOURS     0x8Cu
#define CAPLUT_REL_NONE        0x8Du

/* ---------------------------------------------------------------------------------------------
 * 4. API
 * ------------------------------------------------------------------------------------------- */
/* Install: luthook_on = CFG LUTHOOK, scope = CFG CAPLUT_SCOPE.  Returns CAPLUT_OK or a
 * CAPLUT_WHY_* code.  On any failure NOT ONE site byte is left changed (a partially written set is
 * rolled back) and caplut_armed() stays 0.  Never fatal: the caller logs and carries on. */
u32 caplut_install(u32 luthook_on, u32 scope);
/* Restore the site words we patched, read them back and set the release verdict.  Idempotent;
 * never wipes the stubs (P0 rule). */
u32 caplut_release(void);
/* Rebuild D + the stub literals for the CURRENT packer table (used by the menu's strength/sel
 * rows so a look changed from the menu also changes the photo).  No-op when not armed.
 * Returns CAPLUT_OK or CAPLUT_WHY_TABLE. */
u32 caplut_refresh(void);

u32 caplut_armed(void);          /* 1 = all sites patched right now                             */
u32 caplut_why(void);            /* the last install code (0 = armed)                           */
u32 caplut_rel(void);            /* the last release code                                       */
u32 caplut_nsites(void);         /* 2 = stills only, 3 = + the kind-1 record (SCOPE=1)          */
u32 caplut_fires(void);          /* total stub entries (the stubs bump one counter each)         */
u32 caplut_fires_at(u32 i);      /* 0 = site A, 1 = site B, 2 = site C                          */
u32 caplut_desc_addr(void);      /* &D  (what record[0x18C] receives)                           */
u32 caplut_nodes_addr(void);     /* the 2916 B node buffer D's entries point into               */
u32 caplut_sel(void);            /* which packer table (0 = identity, 1 = the card at LUTSTR)   */
u32 caplut_site_word(u32 i);     /* the patched word (0 = not patched)                          */

#endif /* CAPLUT_H */
