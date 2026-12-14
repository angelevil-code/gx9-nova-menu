/* toast77.h -- navv75: the look-NAME label, drawn out of the LUT relay.  NO SECOND SITE.
 * ===========================================================================
 * WHAT CHANGED AGAINST navv73 (the second real-camera pass, 2026-12-14)
 *   navv73's plate WAS visible on the camera and stayed put -- the OSD-plane write path is proven
 *   on hardware now.  Three things the user asked for after seeing it:
 *
 *     1  BOOT SHOWS THE NAME.  navv73 only published on a switch, so a fresh boot showed nothing
 *        until the first Fn2.  toast77_boot() publishes the boot look (factory slot -> OFF) from
 *        entry(), so the very first relay exchange after power-on paints it.
 *     2  UP AND BIGGER.  The plate moved up (POS1 y 84 -> 56, the user's "再挪一两行") and the
 *        face doubles by default (TOASTSCALE=2): each font pixel becomes a 2x2 block, so the 5x7
 *        face becomes a 97x16 plate (navv73's was 49x9).
 *     3  THE DOUBLE-ENTRY GATE lives in navanav.c, not here -- but the plate benefits from it:
 *        one entry, one publish.
 *
 * THE FOUR PLATE SIZES (font x scale; every one is FIXED, independent of the name's length):
 *      5x7 @ 1 = 49x9     5x7 @ 2 = 97x16   <- the default
 *      3x5 @ 1 = 33x7     3x5 @ 2 = 65x12
 *   A fixed plate is what makes "a short name after a long one" safe: the whole plate is rewritten
 *   every frame, so no column of the previous name can survive.  A variable-width plate would have
 *   to "restore" the pixels it grew over, and this payload has nothing to restore them WITH (the
 *   camera does not repaint our rect; the live view is a plane BELOW this one).  On every switch
 *   and at boot the plate is rewritten from the first pixel, so the previous width is cleared by
 *   construction -- the lead's "先按上次的宽度清一遍" is this, every frame in every mode.
 *
 * THE FOUR RULES (unchanged from private/toast / navv58 / navv72 / navv73)
 *   1  write BOTH scan-out buffers (OSD0 and OSD1) -- one buffer flashes on the flip;
 *   2  every pixel store goes to the non-cacheable alias (base | 0x10000000) and the paint ends
 *      with exactly ONE `dsb sy`; there is no dcache clean in this file;
 *   3  only the plate is written: tw x th words at (x,y), nothing else;
 *   4  outside an open/always window, zero pixels: `arm == 0` or the mode-1 deadline passed
 *      returns before a single store (the dead path does not even bump a counter).
 *
 * THE TWO MERGE RULES (unchanged)
 *   5  NO GEOMETRY QUERY IN THE RELAY.  The panel shows the top-left 864x480 of the 1280x720
 *      render surface 1:1 (reports/blackbands-2026-12-12.md 3.2, and the 2026-12-14 camera showed
 *      the navv73 plate at its written coordinates).  The stride is fixed at 5120 B.  frame()
 *      refuses any rect that would leave the 864x480 window, so even a bad card key cannot write
 *      outside it.
 *   6  NO CARD I/O IN THE RELAY.  The name table is compiled into the payload; entry() configures
 *      this module once, before the hook goes in.
 *
 * CROSS-CONTEXT PUBLICATION (same contract as navv72/73)
 *   notify/boot run in task context: build into the buffer that is NOT published, store every tile
 *   word, then x/y/tw/th, then `idx`, then FINALLY `arm`, then one plat_flush + dsb sy.  frame()
 *   reads `arm` first and only then the geometry, so a fresh word always names a complete plate.
 * =========================================================================== */
#ifndef TOAST77_H_INC
#define TOAST77_H_INC

#include "plat_gx9.h"

/* ---- the modes (TOAST=) ------------------------------------------------------------------- */
#define T77_MODE_WINDOW     1u   /* show for TOASTMS, starting at the RELEASE                 */
#define T77_MODE_ALWAYS     2u   /* show until the next switch  <- the default                */
#define T77_MODE_OFF        3u   /* never paint                                               */

/* ---- the window (TOASTMS=), mode 1 only --------------------------------------------------- */
#define T77_MS_DEFAULT      8000u
#define T77_MS_MIN          500u
#define T77_MS_MAX          60000u

/* ---- the faces (TOASTFONT=) and the scale (TOASTSCALE=) ----------------------------------- */
#define T77_FONT_5X7        5u   /* 5x7 glyphs                                                */
#define T77_FONT_3X5        3u   /* 3x5 glyphs                                                */
#define T77_SCALE_1         1u
#define T77_SCALE_2         2u   /* every font pixel becomes a 2x2 block  <- the default      */

/* ---- the plate geometry: one FIXED plate per (face, scale) -------------------------------- */
#define T77_MAXC            8u   /* never more than 8 characters                              */
#define T77_WMAX            97u  /* 5x7 @ 2: 8*(5+1)*2 + 1                                    */
#define T77_HMAX            16u  /* 5x7 @ 2: 7*2 + 2                                          */
#define T77_GW5             5u   /* 5x7: glyph columns / rows                                 */
#define T77_GR5             7u
#define T77_GW3             3u   /* 3x5                                                       */
#define T77_GR3             5u
#define T77_OUTLINE         1u   /* the 1 px black frame around the glyphs                    */

/* ---- RULE 5: the fixed geometry (never read from the scan-out record) --------------------- */
#define T77_OSD0            0x09A2C800u
#define T77_OSD1            0x09DB0800u
#define T77_UNCACHED        0x10000000u
#define T77_STRIDE          5120u   /* 1280 * 4 B: the buffer stride these two buffers use     */
#define T77_SCR_W           1280u
#define T77_SCR_H           720u
#define T77_VIS_W           864u    /* the panel shows exactly this much, 1:1, from (0,0)      */
#define T77_VIS_H           480u

/* the pixel words: 0xRRGGBBAA, alpha in the LOW byte (reports/osd-publish.md) */
#define T77_WHITE           0xFFFFFFFFu
#define T77_BLACK           0x000000FFu

/* ---- the plate background (TOASTBG=) -------------------------------------------------------
 * The user, after seeing navv73's solid black plate on the camera: "可以参考系统界面那种，就是个字
 * 就行，背景是透明的".  Three renderings of the SAME fixed plate:
 *
 *   BG_SOLID   1  the whole plate is opaque black, white glyphs on it      <- default, proven
 *   BG_GLYPH   0  only the glyphs (white) + a dark 1-font-pixel outline; every other pixel of
 *                 the plate is written ALPHA=0 (0x00000000) so the blend, IF the display plane
 *                 honours alpha, shows the finder through.  If it does NOT honour alpha, the
 *                 transparent pixels come out black and this degrades to BG_SOLID -- which is a
 *                 benign failure, not garbage.
 *   BG_PANEL   2  like BG_GLYPH but the background is a dark plate at alpha 0x60 (~38 %):
 *                 translucent if blending works, a dark grey plate if it does not.  The safe
 *                 middle ground, and the one the camera's own OSD looks closest to.
 *
 * NOTE ON THE ALPHA QUESTION.  We write the UI render surface, the one the GPU already composited
 * the live view into (navv38 3.2: the panel shows the top-left 864x480 of that surface; navv65's
 * LUT is applied to the live section the GPU renders).  So the alpha of OUR writes can only erase
 * to whatever is UNDER the UI plane.  If the UI plane is composited with alpha blending enabled
 * and a live-view plane sits below it, alpha=0 reveals that plane; if the live view is inside this
 * same surface, alpha=0 reveals black.  Which one it is, is UNPROVEN (未证); the card lets the
 * user tell us in one shot by switching TOASTBG between 0 and 2.
 * WIDTHS: every background mode still writes the WHOLE fixed plate (that is the erase), so BG_GLYPH
 * costs exactly what BG_SOLID costs: 2 * tw * th stores per exchange.
 * -------------------------------------------------------------------------------------------- */
#define T77_BG_SOLID        1u
#define T77_BG_GLYPH        0u
#define T77_BG_PANEL        2u
#define T77_BG_DEFAULT      T77_BG_SOLID
#define T77_TRANSPARENT     0x00000000u   /* RGBA 0,0,0,0: "erase" if the plane blends           */
#define T77_PANEL_WORD      0x00000060u   /* RGBA 0,0,0,0x60: a ~38 % dark plate                 */
#define T77_OUTLINE_WORD    0x000000FFu   /* the glyph outline: opaque black                     */

/* ---- the published release word ----------------------------------------------------------- */
#define T77_ARM_PERM        0xFFFFFFFFu   /* arm says "always": mode 2, never expires          */

/* ---- the three card-selectable positions, all inside the 864x480 visible window ------------
 * Each POS is (centre x, top y) of the plate.  private/toast-position-study.md has the study;
 * POS1's y moved 84 -> 56 after the 2026-12-14 camera showed the plate (it was clear at 84 and
 * the centre pocket measured from the panel photo starts at y~26; 56 keeps ~30 px above and 10 px
 * below, and clears the camera's first icon row). */
#define T77_POS1_CX         432u   /* 1 top-centre pocket, between the two top clusters          */
#define T77_POS1_Y          58u
#define T77_POS2_CX         600u   /* 2 bottom-right, above the camera's bottom info band        */
#define T77_POS2_Y          404u
#define T77_POS3_CX         120u   /* 3 bottom-left, above the info band's exposure numbers      */
#define T77_POS3_Y          404u

/* the state words that are published before `arm`; tile[] starts right after them. */
#define T77_STATE_WORDS     22u

typedef struct {
    /* THE RELEASE WORD.  0 = nothing to paint (mode 3 / mode 1 waiting for the release).
     * T77_ARM_PERM = paint forever (mode 2).  Otherwise = the mode-1 deadline in p_ticks.
     * Written LAST by notify/boot/key_up, read FIRST by the relay. */
    volatile u32 arm;

    /* the published plate */
    volatile u32 idx;           /* 0/1: which tile buffer is complete                          */
    volatile u32 n;             /* characters (1..8)                                           */
    volatile u32 tw;            /* plate width in pixels                                       */
    volatile u32 th;            /* plate height in pixels                                      */
    volatile u32 x;             /* plate's left column in the 1280x720 buffer                  */
    volatile u32 y;             /* plate's top row                                             */
    volatile u32 slot;          /* the last notified slot                                      */
    volatile u32 off;           /* 1 = that slot was the FACTORY slot (the name is OFF)         */

    /* the card's choices, frozen at entry */
    volatile u32 mode;          /* T77_MODE_*                                                  */
    volatile u32 font;          /* T77_FONT_*                                                  */
    volatile u32 scale;         /* T77_SCALE_*                                                 */
    volatile u32 bg;            /* T77_BG_*                                                    */
    volatile u32 every;         /* 1 = paint every exchange, 2 = paint every 2nd               */
    volatile u32 ms;            /* mode-1 window length                                        */
    volatile u32 pos;           /* TOASTPOS 1..3                                               */

    /* evidence counters */
    volatile u32 notify;        /* notify/boot calls that published a name                     */
    volatile u32 frame;         /* relay exchanges that reached the paint                      */
    volatile u32 px;            /* 32-bit pixel stores, BOTH buffers summed                    */
    volatile u32 skip;          /* publish calls with no name (a loaded but unnamed slot)      */
    volatile u32 rel;           /* release edges the task reported                             */
    volatile u32 relarm;        /* mode-1 windows that a RELEASE opened                        */

    /* two plates so a switch during a paint cannot tear the one being copied:
     * [buffer][row][column]; only the first tw columns of the first th rows are ever painted. */
    u32 tile[2][T77_HMAX][T77_WMAX];
} toast77_st;

extern toast77_st g_t77;

/* ENTRY CONTEXT.  Freeze the card's choices before the hook is installed.  Out-of-range values
 * fall back to the documented defaults.  Never I/O. */
void toast77_config(u32 mode, u32 ms, u32 font, u32 pos, u32 every, u32 scale, u32 bg);

/* ENTRY CONTEXT.  entry() calls this once after the boot look is armed: publish the boot slot's
 * name (the factory slot => OFF) and, in mode 1, start the window NOW (a boot is not a held key).
 * This is what makes the name visible from the first frame after power-on. */
void toast77_boot(u32 slot, u32 off, u32 now);

/* RELAY CONTEXT.  Called from lut_relay.S on every apply (navv77 has NO TASK: this is the only
 * place the plate is maintained).  Per exchange it: detects a switch by comparing the FSM's live
 * slot (g_hold_cur / hold74_off()) with the last published one and publishes on a change; turns a
 * pending mode-1 window into an armed one when the FSM reports the key is up (g_hold_lvl == 0);
 * and paints while armed.  Returns the number of 32-bit pixel stores this exchange (2 * tw * th)
 * or 0 when nothing is armed; the 0 path stores NOTHING to the framebuffer. */
u32 toast77_frame(void);

/* The name table entry: "OFF" for the factory slot, the slot's name for 0..6, 0 for an unnamed
 * loaded slot.  Exposed so the gate can assert the table without reading .rodata. */
const char *toast77_name(u32 slot, u32 off);

/* The plate a (face, scale) pair produces; not used by the paint path. */
u32 toast77_plate_w(u32 font, u32 scale);
u32 toast77_plate_h(u32 font, u32 scale);

#endif /* TOAST77_H_INC */
