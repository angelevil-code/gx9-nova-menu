/* plane_gx9.h -- GX9 "self-built plane" (自建上屏) constants and descriptor.
 *
 * WHAT THIS HEADER IS
 * -------------------
 * The whole point of this route is that we do NOT need the OSD framebuffer
 * address (reports/nova-minimal.md 3.1, the one address that is statically
 * unsolvable).  Instead we call the firmware's own display-source API and point
 * the UI plane at a buffer that is ours:
 *
 *     AVIO_PLANE_SetGfxDisplaySource(struct *src, u32 cb)      @ 0x0405F850
 *
 * Every constant below is *measured*, not guessed.  The proof is executable:
 *
 *     python port/gx9/nova_min/emu_plane.py        # 32 assertions, all PASS
 *
 * which runs the real firmware body at 0x0405F850 inside unicorn with only its
 * leaf driver calls stubbed, then checks field by field what the firmware does
 * with the descriptor.  Line by line provenance:
 *
 *   PLANE_SET_SOURCE      0x0405F850   reports/symbol-hunt.md 2.10 (mapped from
 *                                      GX80 v1.2 0x000D027A = SET_SRC, src/disp.c:22);
 *                                      emu_plane.py L5 proves the log string inside it
 *                                      is "AVIO_PLANE_SetGfxDisplaySource(...)" and not
 *                                      the sibling "...SetOsdDisplaySource(...)".
 *   PLANE_CB_SENTINEL     0x0406EB1D   literal at 0x0405FA74, compared with r1 at
 *                                      0x0405F882/0x0405FB8A: when cb equals it the
 *                                      function does NOT enter/leave a critical
 *                                      section.  Both real callers pass exactly it.
 *   PLANE_TABLE_LIT       0x0405FAB8   the literal slot the function reads; its value
 *                                      is 0x05F8D7D0 (emu_plane.py L1).
 *   PLANE_TABLE_BASE      0x05F8D890   = u32(0x0405FAB8) + 0xC0 = the 0x44-byte
 *                                      config table for output 0 (LCD).  Output 1
 *                                      (TV/HDMI) is at +4*0x44 = 0x05F8D9A0.
 *   PLANE_TABLE_ENTRY     0x44         sizeof one config entry (memcpy length at
 *                                      0x0405F990/0x0405FB42).
 *   PLANE_SEL_GFX         6            plane selector -> table index 0 through the
 *                                      firmware's own map at 0x0405FC5A
 *                                      (6->0, 18->1, 19->2, 20->3); emu_plane.py T3.
 *
 * THE STRUCT IS 2 ARGUMENTS.  Not a guess either: emu_plane.py T2 poisons r2/r3
 * with two different pairs of values and the resulting firmware config table is
 * bit-identical, i.e. the function never reads them.
 *
 * FIELD MAP (measured, emu_plane.py T1.1..T1.11 -- left column = our struct,
 * right column = the 0x44-byte config the firmware stores for the hardware):
 *
 *   s[0] out      -> C[0x04]   output: 0 = LCD, 1 = the second output
 *   s[1] sel      -> C[0x08]   plane selector (6 = graphics/UI plane)
 *   s[2] addr     -> C[0x0c]   source address; a bit-28 "bus handle" flag rides
 *                              along (the v1.2 NOVA code preserves it: src/disp.c
 *                              disp_setsrc() does src & 0x10000000)
 *   s[3] stride   -> C[0x14] = (s[3]+0x3F)>>6, i.e. the line pitch in 64-byte
 *                              units.  *This is a stride, not a buffer size*:
 *                              0x384000/720 = 5120 = 0x50 * 64 (the GX80
 *                              1280x720x4 pitch) and the out==1 path doubles it
 *                              for an interlaced pair while halving vSize.
 *   s[4] hPos     -> C[0x20] += the driver's own h offset
 *   s[5] vPos     -> C[0x24] and C[0x28] += the driver's own v offset
 *   s[6] hSize    -> C[0x18]
 *   s[7] vSize    -> C[0x1c]
 *   s[8] lcdevf   -> argument of the driver offset lookup 0x0406E60A (0 = main)
 *
 * THE DESCRIPTOR DOES NOT HAVE TO OUTLIVE THE CALL: the function normalises it,
 * hands the normalised 0x44 bytes to the hardware programmer (0x0407FE3C), and
 * *copies it into the table above*.  So our buffer can live on the stack.
 *
 * RED LINE: this payload never writes an OSD/framebuffer address. The only RAM
 * it writes is (a) its own 896 KiB buffer, (b) the firmware's plane config table
 * through the firmware's own API, and it restores the original entry afterwards.
 */
#pragma once

/* C11 allows a repeated typedef of the same type, so this composes with gx9.h
 * (device build) and with plane_host.h (host build). */
typedef unsigned int u32;

/* ------------------------------------------------------------------ addresses */
#define PLANE_SET_SOURCE     0x0405F850u  /* AVIO_PLANE_SetGfxDisplaySource(struct*, u32 cb) */
#define PLANE_CB_SENTINEL    0x0406EB1Du  /* "no critical section" sentinel */
#define PLANE_TABLE_LIT      0x0405FAB8u  /* literal slot inside the function (0x05F8D7D0) */
#define PLANE_TABLE_BASE     0x05F8D890u  /* output 0 (LCD), entry 0 = plane selector 6 */
#define PLANE_TABLE_ENTRY    0x44u        /* bytes per entry */
#define PLANE_TABLE_ENTRIES  4u           /* 4 plane slots per output */
#define PLANE_TABLE_OUT1     (PLANE_TABLE_BASE + PLANE_TABLE_ENTRIES * PLANE_TABLE_ENTRY)

#define PLANE_OUT_LCD        0u
#define PLANE_OUT_TV         1u           /* the second output */
#define PLANE_SEL_GFX        6u           /* -> table index 0 */
#define PLANE_BUS_BIT        0x10000000u  /* kept from the live entry, never invented */

/* config-word indices (C[i] = u32 at PLANE_TABLE_BASE + 4*i) */
#define C_DRVBASE   0u   /* 0x0406E602(out) result, not derived from us */
#define C_OUT       1u   /* 0x04 */
#define C_SEL       2u   /* 0x08 */
#define C_ADDR      3u   /* 0x0c */
#define C_ADDR2     4u   /* 0x10 (address of the second field on output 1) */
#define C_STRIDE64  5u   /* 0x14 line pitch / 64 */
#define C_HSIZE     6u   /* 0x18 */
#define C_VSIZE     7u   /* 0x1c */
#define C_HPOS      8u   /* 0x20 s[4] + driver h offset */
#define C_VPOS      9u   /* 0x24 s[5] + driver v offset */
#define C_VPOS2    10u   /* 0x28 s[5] + driver v offset (again) */
#define C_WORDS    17u   /* 0x44 / 4 */

/* ------------------------------------------------------------- descriptor */
/* Exactly the 9 words the function reads; r2/r3 do not exist. */
typedef struct {
    u32 out;      /* 0 */
    u32 sel;      /* 1 */
    u32 addr;     /* 2 */
    u32 stride;   /* 3  bytes per line */
    u32 hpos;     /* 4 */
    u32 vpos;     /* 5 */
    u32 hsize;    /* 6 */
    u32 vsize;    /* 7 */
    u32 lcdevf;   /* 8 */
} plane_src;

/* ---------------------------------------------------------------- our buffer
 * Inside the payload's own memplan slot, above the loaded image and below the
 * project's journal (0x00B1D800) / stub (0x00B1EF00).  A full 1280x720x4 frame
 * (0x384000 = 3.6 MiB) does not fit here -- that is the whole reason this route
 * shows a *band* of our buffer instead of a whole frame: the API's vSize is the
 * plane window height, so we point at the same address with a shorter window
 * and the firmware fetches exactly vSize*stride bytes from us.
 *
 * Conflicts: reports/gx9-memory-map.md reserves 0xA1F000 for a NOVA.BIN image.
 * This payload does not install NOVA.BIN; if one is ever installed, move FB.
 */
#define FB_BASE      0x00A40000u
#define FB_BYTES     0x000D0000u              /* 832 KiB, 0xA40000..0xB10000 */
#define FB_END       (FB_BASE + FB_BYTES)
#define SLOT_JOURNAL 0x00B1D800u              /* project journal: stay below it */

/* --------------------------------------------------------------- behaviour */
#ifndef PLANE_WAIT_MS
#define PLANE_WAIT_MS   8000u    /* poll the config table this long for a live entry */
#endif
#ifndef PLANE_POLL_MS
#define PLANE_POLL_MS   250u
#endif
#ifndef PLANE_HOLD_MS
#define PLANE_HOLD_MS   15000u   /* keep our buffer on screen this long */
#endif
#ifndef PLANE_REISSUE_MS
#define PLANE_REISSUE_MS 500u    /* re-assert; also measures whether the firmware re-points */
#endif
#ifndef PLANE_ROLLBACK
#define PLANE_ROLLBACK  1        /* restore the original source at the end */
#endif
#define PLANE_MIN_LINES 32u      /* a shorter band is not worth the risk */

/* Pattern: solid magenta for the top PLANE_SOLID_LINES rows (unmistakable),
 * then a 64x64 checkerboard of magenta / white so a wrong stride or a wrong
 * channel order is still recognisably "our memory". OSD word order is
 * 0xRRGGBBAA (repo/developer/src/gfx.c g_to_osd). */
#define PLANE_WORD_A    0xFF00FFFFu   /* magenta */
#define PLANE_WORD_B    0xFFFFFFFFu   /* white   */
#define PLANE_SOLID_LINES 64u

/* --------------------------------------------------------- refuse reasons */
#define WHY_OK            0u
#define WHY_NO_TABLE      1u   /* no live plane config appeared within PLANE_WAIT_MS */
#define WHY_SHAPE         2u   /* the live entry is not (out=0, sel=6) */
#define WHY_GEOM          3u   /* stride / hSize / vSize implausible */
#define WHY_TOO_SMALL     4u   /* fewer than PLANE_MIN_LINES lines fit our buffer */
#define WHY_CALL          5u   /* plane_set_source returned non-zero */
#define WHY_ROLLBACK_CALL 6u   /* the restore call returned non-zero */
#define WHY_ROLLBACK_TBL  7u   /* the restore call did not put the old address back */
#define WHY_LITERAL       8u   /* the running image is not the measured firmware */

/* ---------------------------------------------------------------- guards */
#include <stddef.h>   /* offsetof, host and freestanding clang both provide it */

_Static_assert(sizeof(plane_src) == 9u * 4u, "the descriptor must stay 9 words");
_Static_assert(offsetof(plane_src, out) == 0x00, "s[0] is the output");
_Static_assert(offsetof(plane_src, sel) == 0x04, "s[1] is the plane selector");
_Static_assert(offsetof(plane_src, addr) == 0x08, "s[2] is the source address");
_Static_assert(offsetof(plane_src, stride) == 0x0c, "s[3] is the stride");
_Static_assert(offsetof(plane_src, hpos) == 0x10, "s[4] is the h position");
_Static_assert(offsetof(plane_src, vpos) == 0x14, "s[5] is the v position");
_Static_assert(offsetof(plane_src, hsize) == 0x18, "s[6] is the h size");
_Static_assert(offsetof(plane_src, vsize) == 0x1c, "s[7] is the v size");
_Static_assert(offsetof(plane_src, lcdevf) == 0x20, "s[8] is the driver flag");

_Static_assert((PLANE_TABLE_BASE & 3u) == 0u, "plane table must be word aligned");
_Static_assert(PLANE_TABLE_BASE >= 0x04000000u, "plane table must be in GX9 RAM");
_Static_assert(PLANE_TABLE_BASE < 0x40000000u, "plane table must stay below 0x40000000");
_Static_assert(PLANE_TABLE_ENTRY == 0x44u, "entry size is the firmware's memcpy length");
_Static_assert(PLANE_TABLE_OUT1 < 0x40000000u, "output-1 table stays in RAM");

_Static_assert((FB_BASE & 3u) == 0u, "the plane reads words: 4-byte align the buffer");
_Static_assert(FB_BASE >= 0x00A13000u + 0x20000u, "buffer must sit clear of the payload image");
_Static_assert(FB_END <= SLOT_JOURNAL, "buffer must not reach the project journal");
_Static_assert(FB_END < 0x40000000u, "buffer must stay below the forbidden 0x40000000");
_Static_assert(PLANE_SOLID_LINES >= PLANE_MIN_LINES, "the solid part must clear the minimum");
