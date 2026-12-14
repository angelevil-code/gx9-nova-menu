/* toast78.c -- navv78: the look-name plate, and THE LIVE-VIEW GATE.
 *
 * WHAT NAVV78 ADDS TO NAVV77 (one function, one branch, one firmware read)
 *   t78_paint() now starts with the gate: it reads the firmware's UI-screen cell ONCE per exchange
 *   (0x05EC0B4C, the address the firmware's own 0x1001/0x3001 predicates read) and paints only while
 *   it says 0x1001.  The first exchange that sees anything else erases the rectangle the plate last
 *   painted -- alpha=0, BOTH scan-out buffers, one dsb -- and then stores nothing until the live view
 *   comes back, at which point the first exchange paints the plate again.  TOASTGATE=0 skips the read
 *   and the erase entirely; what it paints is navv77's output byte for byte (the only remaining
 *   difference is the one-word `on` store, which nothing reads while the gate is off).
 *
 * WHY THIS FILE IS OTHERWISE NAVV75'S (unchanged builder, unchanged paint loop)
 *   navv73's plate was seen on the camera (2026-12-14) and stayed put, so the builder and the paint
 *   below are that proven shape, byte for byte: the fixed plate, the glyph centring, the 1 px
 *   outline, TOASTBG 0/1/2, TOASTFONT 5x7/3x5, TOASTSCALE 1/2, TOASTPOS 1/2/3.  navv78 adds the
 *   gate at the TOP of t78_paint and nothing else; Q56-Q58 of the suite compare the whole buffers
 *   against navv77's output to keep that promise honest.
 *
 * WHERE THE PLATE IS BUILT (navv74/77 shape, unchanged)
 *   There is no kernel task.  entry() publishes the boot look; the relay detects a switch from the
 *   FSM's RAM and publishes the new plate in the same call that then paints it.  The build is a
 *   fixed 1552-word rectangle either way; it does no card I/O and allocates nothing.
 *
 * PIXEL FORMAT.  The OSD words are 0xRRGGBBAA with alpha in the LOW byte (reports/osd-publish.md,
 * navv58 overlay.c).  White = 0xFFFFFFFF is byte-order safe; an outline written 0xFF000000 would
 * be transparent black and the glyph would sit on the live view with no contrast.
 *
 * PIXEL PATH.  Every store is (base | 0x10000000), the non-cacheable alias, and the only barrier
 * is one `dsb sy` after both buffers.  There is no plat_flush / dcache_clean call in the paint:
 * a clean in the exchange is the one thing this project has learned not to do.
 *
 * COST (5x7 @ scale 2, the default), measured on the emulator, not estimated:
 *   plate 97x16 = 1552 words per buffer -> 3104 pixel stores per exchange, 12 416 B
 *   at the finder's ~30 exchanges/s that is 372 KB/s of UNcached writes, against the
 *   864x480x4 = 1.66 MB the panel itself scans out per frame (0.75 %).  What the bus matrix does
 *   with a 4 B write inside a 32 B line is a hardware question: 未证.  TOASTEVERY=2 halves it.
 *   (navv73's 49x9 plate was 882 stores / 3 528 B per exchange.)
 */
#include "plat_gx9.h"
#include "toast78.h"
#include "hold74.h"     /* g_hold_cur / g_hold_lvl / hold74_off(): the FSM no task sees */
#include "font78.inc"

/* Rule 5 as compile-time facts: every card-selectable plate must fit the visible window. */
typedef char t78_assert_w[(T78_WMAX <= T78_VIS_W) ? 1 : -1];
typedef char t78_assert_h[(T78_HMAX <= T78_VIS_H) ? 1 : -1];
typedef char t78_assert_s[(T78_STRIDE >= T78_SCR_W * 4u) ? 1 : -1];
/* the two buffers are the SAME size and exactly one buffer apart: 1280*720*4 = 0x384000 */
typedef char t78_assert_pair[(T78_OSD1 - T78_OSD0 == T78_STRIDE * T78_SCR_H) ? 1 : -1];
typedef char t78_assert_size[(T78_STRIDE * T78_SCR_H == 0x384000u) ? 1 : -1];
/* the gate reads the published block by word offset; the layout must not grow padding. */
typedef char t78_assert_state[(__builtin_offsetof(toast78_st, tile) == T78_STATE_WORDS * 4u) ? 1 : -1];
typedef char t78_assert_vis[(T78_VIS_H * T78_STRIDE + T78_VIS_W * 4u <= T78_STRIDE * T78_SCR_H) ? 1 : -1];
/* the four plate sizes are exactly what the header promises: w = 8*(gw+1)*scale+1, h = gr*scale+2 */
typedef char t78_assert_p1[(T78_MAXC * (T78_GW5 + 1u) * T78_SCALE_2 + 1u == T78_WMAX) ? 1 : -1];
typedef char t78_assert_p2[(T78_GR5 * T78_SCALE_2 + 2u == T78_HMAX) ? 1 : -1];

/* THE NAME TABLE.  TEN entries: nine looks + the factory's display word (private/LOOK-NAMES.md).
 *   0 PORTRA4  1 PORTRA8  2 UMAX400  3 250D  4 500T  5 TRIX400
 *   6 LCLASSIC 7 KDKCHRM  8 XPROTEAL  9 OFF (the factory slot's word -- NOT slot 9's name)
 * navv77 adds slots 6/7/8 (the three approved community looks).  "OFF" is returned ONLY for a
 * slot whose file is missing (the `off` flag, i.e. hold74_off()); a LOADED slot 9 has no name.
 * build78.sh re-derives this list and refuses a name outside ^[A-Z0-9]{1,8}$. */
#define T78_NSLOT 10u
#define T78_NLOOK 9u          /* slots that can carry a look name (0..8)                      */
#define T78_OFFI  9u          /* the index of the factory's word inside the table            */
static const char *const T78_NAMES[T78_NSLOT] = {
    "PORTRA4", "PORTRA8", "UMAX400", "250D", "500T", "TRIX400",
    "LCLASSIC", "KDKCHRM", "XPROTEAL", "OFF"
};

toast78_st g_t78;

/* navv78: the two words the relay publishes into the telemetry block (TEL_RAM+24/+28).  They are
 * plain globals, not struct members, because the RELAY is assembly and must address them by symbol;
 * a struct offset hard-coded in .S would be an unguarded duplicate of the C layout.  The next boot's
 * log prints both (`tscr=` / `terase=`), which is how a flight answers "did the gate ever see a
 * non-live value?" without a scope. */
volatile u32 g_t78_scr   = 0xFFFFu;   /* the last UI-screen value the gate read (0xFFFF = none)  */
volatile u32 g_t78_erase = 0u;        /* erases performed this flight                            */

/* TASK-ONLY flag: a mode-1 window is waiting for the release.  Not published: the relay must
 * keep painting nothing while it is set, and it can decide that from `arm` alone. */
static u32 g_pend;

const char *toast78_name(u32 slot, u32 off)
{
    if (off) return T78_NAMES[T78_OFFI];                /* file missing -> the factory word  */
    if (slot < T78_NLOOK) return T78_NAMES[slot];       /* 0..8: the nine look names         */
    return 0;                                            /* loaded but unnamed: no plate      */
}

static u32 t78_gw(u32 font) { return (font == T78_FONT_3X5) ? T78_GW3 : T78_GW5; }
static u32 t78_gr(u32 font) { return (font == T78_FONT_3X5) ? T78_GR3 : T78_GR5; }
static u32 t78_scale(u32 scale) { return (scale == T78_SCALE_1) ? T78_SCALE_1 : T78_SCALE_2; }

u32 toast78_plate_w(u32 font, u32 scale)
{
    u32 s = t78_scale(scale);
    return T78_MAXC * (t78_gw(font) + 1u) * s + 1u;
}

u32 toast78_plate_h(u32 font, u32 scale)
{
    u32 s = t78_scale(scale);
    return t78_gr(font) * s + 2u;
}

/* ===========================================================================
 * configuration (entry, before the hook is installed)
 * =========================================================================== */
void toast78_config(u32 mode, u32 ms, u32 font, u32 pos, u32 every, u32 scale, u32 bg, u32 gate)
{
    if (mode < T78_MODE_WINDOW || mode > T78_MODE_OFF) mode = T78_MODE_ALWAYS;
    if (ms < T78_MS_MIN) ms = T78_MS_MIN;
    if (ms > T78_MS_MAX) ms = T78_MS_MAX;
    if (font != T78_FONT_3X5) font = T78_FONT_5X7;
    if (pos < 1u || pos > 3u) pos = 1u;
    every = (every == 2u) ? 2u : 1u;

    g_t78.mode = mode;
    g_t78.ms = ms;
    g_t78.font = font;
    g_t78.scale = t78_scale(scale);
    g_t78.bg = (bg <= T78_BG_PANEL) ? bg : T78_BG_DEFAULT;   /* 0 / 1 / 2 are the only modes */
    g_t78.pos = pos;
    g_t78.every = every;
    g_t78.arm = 0u;
    g_t78.idx = 0u;
    g_t78.n = 0u;
    g_t78.tw = toast78_plate_w(font, g_t78.scale);
    g_t78.th = toast78_plate_h(font, g_t78.scale);
    g_t78.x = 0u;
    g_t78.y = 0u;
    g_t78.gate = (gate == T78_GATE_OFF) ? T78_GATE_OFF : T78_GATE_ON;
    g_t78.on = 0u;
    g_t78_scr = 0xFFFFu;                 /* "the gate has not read the cell yet"                  */
    g_t78_erase = 0u;
    g_pend = 0u;
}

/* ===========================================================================
 * the plate: fixed size per (face, scale), glyphs CENTRED, everything else black
 * =========================================================================== */
static u32 t78_len(const char *s)
{
    u32 n = 0u;
    while (s[n] != 0 && n <= T78_MAXC) n++;
    return n;
}

static int t78_font_index(char c)
{
    u32 i;
    for (i = 0; i < (u32)FONT_N; i++)
        if (FONT_CHARS[i] == c) return (int)i;
    return -1;
}

/* Build `name` into tile[dst] as one plate of tw x th, every font pixel as a scale x scale block.
 * Returns 1 on success, 0 when a character is not in the face.  The whole plate is written every
 * time -- that is the "short name after a long name" guarantee: there is no column of the previous
 * name left inside the plate, and the previous plate's width is overwritten by construction. */
static u32 t78_build(u32 dst, const char *name, u32 n, u32 font, u32 scale, u32 tw, u32 th)
{
    u32 r, c, i, col, bit, dx, dy, fi0, cell, gw, gr, gcols, x0, textw, v, bgw;
    int fi, d;

    if (dst > 1u) return 0u;
    if (n < 1u || n > T78_MAXC) return 0u;
    if (tw > T78_WMAX || th > T78_HMAX) return 0u;

    cell = (t78_gw(font) + 1u) * scale;                 /* glyph + spacing, scaled           */
    gw = t78_gw(font) * scale;
    gr = t78_gr(font);
    gcols = (font == T78_FONT_3X5) ? (u32)FONT3_COLS : (u32)FONT5_COLS;
    if (th != gr * scale + 2u) return 0u;

    /* the whole plate is always written: that IS the erase of the previous name/plate */
    bgw = (g_t78.bg == T78_BG_SOLID) ? T78_BLACK
        : (g_t78.bg == T78_BG_PANEL) ? T78_PANEL_WORD : T78_TRANSPARENT;
    for (r = 0; r < th; r++)
        for (c = 0; c < tw; c++) g_t78.tile[dst][r][c] = bgw;

    /* centre the text inside the 1 px frame */
    textw = (n - 1u) * cell + gw;
    if (textw + 2u > tw) return 0u;
    x0 = T78_OUTLINE + ((tw - 2u - textw) >> 1);

    for (i = 0; i < n; i++) {
        fi = t78_font_index(name[i]);
        if (fi < 0) return 0u;
        fi0 = (u32)fi;
        for (col = 0; col < gcols; col++) {
            /* always store, white or black: no conditional store inside the loop (the
             * private/toast suite documents the unicorn IT-block pitfall; unconditional
             * stores also make the disassembly auditable). */
            u32 bits = (font == T78_FONT_3X5) ? (u32)FONT3X5[fi0][col]
                                              : (u32)FONT5X7[fi0][col];
            for (bit = 0; bit < gr; bit++) {
                if (((bits >> bit) & 1u) == 0u) continue;   /* the background stays as it is  */
                for (dy = 0; dy < scale; dy++)
                    for (dx = 0; dx < scale; dx++)
                        g_t78.tile[dst][T78_OUTLINE + bit * scale + dy]
                                  [x0 + i * cell + col * scale + dx] = T78_WHITE;
            }
        }
    }

    /* BG_GLYPH / BG_PANEL: a dark outline around the glyphs, 1 FONT pixel (= scale screen px),
     * so the white text reads on a bright sky and on a dark scene without a solid plate.  This is
     * a dilation of the glyph mask: any non-white pixel within `scale` of a white one becomes the
     * outline word.  BG_SOLID needs none (the plate is already opaque black). */
    if (g_t78.bg != T78_BG_SOLID) {
        for (r = 0; r < th; r++) {
            for (c = 0; c < tw; c++) {
                if (g_t78.tile[dst][r][c] == T78_WHITE) continue;
                int near = 0;
                for (d = 1; d <= (int)scale && !near; d++) {
                    if (c >= (u32)d && g_t78.tile[dst][r][c - (u32)d] == T78_WHITE) near = 1;
                    else if (c + (u32)d < tw && g_t78.tile[dst][r][c + (u32)d] == T78_WHITE) near = 1;
                    else if (r >= (u32)d && g_t78.tile[dst][r - (u32)d][c] == T78_WHITE) near = 1;
                    else if (r + (u32)d < th && g_t78.tile[dst][r + (u32)d][c] == T78_WHITE) near = 1;
                }
                if (!near) {
                    /* the diagonals matter for a 3 px-wide glyph: check them in one more pass */
                    for (d = 1; d <= (int)scale && !near; d++) {
                        if (c >= (u32)d && r >= (u32)d &&
                            g_t78.tile[dst][r - (u32)d][c - (u32)d] == T78_WHITE) near = 1;
                        else if (c + (u32)d < tw && r >= (u32)d &&
                                 g_t78.tile[dst][r - (u32)d][c + (u32)d] == T78_WHITE) near = 1;
                        else if (c >= (u32)d && r + (u32)d < th &&
                                 g_t78.tile[dst][r + (u32)d][c - (u32)d] == T78_WHITE) near = 1;
                        else if (c + (u32)d < tw && r + (u32)d < th &&
                                 g_t78.tile[dst][r + (u32)d][c + (u32)d] == T78_WHITE) near = 1;
                    }
                }
                if (near) g_t78.tile[dst][r][c] = T78_OUTLINE_WORD;
            }
        }
    }
    return 1u;
}

/* Plate top-left from TOASTPOS and the plate size.  Clamped into the 864x480 visible window, so
 * no card key can ever make the paint leave the first 480 rows / 864 columns. */
static void t78_place(u32 pos, u32 tw, u32 th, u32 *px, u32 *py)
{
    u32 cx, x, y;

    if (pos == 2u)      { cx = T78_POS2_CX; y = T78_POS2_Y; }
    else if (pos == 3u) { cx = T78_POS3_CX; y = T78_POS3_Y; }
    else                { cx = T78_POS1_CX; y = T78_POS1_Y; }

    if (tw > T78_VIS_W) tw = T78_VIS_W;
    if (th > T78_VIS_H) th = T78_VIS_H;
    if (cx < (tw >> 1)) cx = tw >> 1;                   /* no division: the payload has no libgcc */
    x = cx - (tw >> 1);
    if (x + tw > T78_VIS_W) x = T78_VIS_W - tw;
    if (y + th > T78_VIS_H) y = T78_VIS_H - th;
    *px = x;
    *py = y;
}

/* Close the label without painting. */
static void t78_close(u32 counted)
{
    g_pend = 0u;
    if (counted && g_t78.skip < 0xFFFFFFFFu) g_t78.skip++;
    g_t78.arm = 0u;
    plat_flush((void *)&g_t78.arm, 4u);
    __asm volatile("dsb sy" ::: "memory");
}

/* Publish a name.  `boot` = 1 means "no release is coming" (entry), so a mode-1 window starts at
 * `now`; boot = 0 is a switch, where the window waits for the finger to come up. */
static void t78_publish(u32 slot, u32 off, u32 now, u32 boot)
{
    const char *nm;
    u32 n, dst, tw, th, x = 0u, y = 0u;

    if (g_t78.mode == T78_MODE_OFF) { t78_close(0u); return; }

    nm = toast78_name(slot, off);
    if (nm == 0) { t78_close(1u); return; }              /* loaded but unnamed: show nothing   */
    n = t78_len(nm);
    if (n < 1u || n > T78_MAXC) { t78_close(1u); return; }

    tw = toast78_plate_w(g_t78.font, g_t78.scale);
    th = toast78_plate_h(g_t78.font, g_t78.scale);
    dst = g_t78.idx ^ 1u;                                /* never the published buffer         */
    if (!t78_build(dst, nm, n, g_t78.font, g_t78.scale, tw, th)) { t78_close(1u); return; }
    t78_place(g_t78.pos, tw, th, &x, &y);

    g_t78.tw = tw;
    g_t78.th = th;
    g_t78.x = x;
    g_t78.y = y;
    g_t78.n = n;
    g_t78.slot = slot;
    g_t78.off = off;
    g_t78.idx = dst;                                     /* publish the plate ...              */
    if (g_t78.notify < 0xFFFFFFFFu) g_t78.notify++;
    if (g_t78.mode == T78_MODE_ALWAYS) {
        g_pend = 0u;
        g_t78.arm = T78_ARM_PERM;                        /* ... and mode 2's release word      */
    } else if (boot) {
        g_pend = 0u;
        g_t78.arm = now + g_t78.ms;                      /* boot: the window starts NOW        */
        if (g_t78.relarm < 0xFFFFFFFFu) g_t78.relarm++;
    } else {
        g_pend = 1u;
        g_t78.arm = 0u;                                  /* mode 1: dark until the RELEASE     */
    }
    plat_flush((void *)&g_t78, (u32)sizeof g_t78);
    __asm volatile("dsb sy" ::: "memory");
}

/* ===========================================================================
 * RELAY CONTEXT: the publish point.  navv77 has NO TASK (navv74's Wi-Fi-proven shape), so the
 * switch is detected HERE: the relay's FSM (lut_relay.S) stores the live slot in g_hold_cur and
 * the factory flag behind hold74_off().  One compare per apply; a publication happens only on the
 * exchange after a change (and at boot, from toast78_boot()).
 * =========================================================================== */
static u32 t78_paint(void);             /* defined below: the pixel half of one exchange       */
static u32 g_seen_slot = 0xFFFFFFFFu;   /* 0xFFFFFFFF = "nothing published yet"               */
static u32 g_seen_off = 0xFFFFFFFFu;

void toast78_boot(u32 slot, u32 off, u32 now)
{
    t78_publish(slot, off, now, 1u);
    g_seen_slot = slot;
    g_seen_off = off;
}

/* one exchange: detect a switch, arm mode 1 on the release, then paint.  Called from the relay. */
u32 toast78_frame(void)
{
    u32 slot, off, now;

    slot = (u32)g_hold_cur;
    off = hold74_off();
    if (slot != g_seen_slot || off != g_seen_off) {
        now = p_ticks();
        t78_publish(slot, off, now, 0u);        /* mode 1 stays pending while the key is down */
        g_seen_slot = slot;
        g_seen_off = off;
    }
    if (g_pend && g_hold_lvl == 0u) {            /* THE RELEASE: the FSM says the key is up   */
        now = p_ticks();
        g_pend = 0u;
        if (g_t78.mode == T78_MODE_WINDOW) {
            g_t78.arm = now + g_t78.ms;
            if (g_t78.relarm < 0xFFFFFFFFu) g_t78.relarm++;
            if (g_t78.rel < 0xFFFFFFFFu) g_t78.rel++;
            plat_flush((void *)&g_t78.arm, 4u);
            __asm volatile("dsb sy" ::: "memory");
        }
    }
    return t78_paint();
}


/* ===========================================================================
 * RELAY CONTEXT: erase the rectangle the plate last painted -- ONCE.
 *
 * The user's camera proved that alpha=0 is transparent (TOASTBG=0: "透明底生效"), so alpha=0 is the
 * only "restore what is underneath" this payload has.  The rectangle is the PUBLISHED plate's
 * rectangle: it is fixed for the whole flight (x/y from TOASTPOS, tw/th from TOASTFONT x TOASTSCALE)
 * and the paint at `on == 1` wrote exactly this rectangle into BOTH buffers, so erasing it cannot
 * touch a pixel the paint did not write.  The checks are the paint's checks, repeated here so a torn
 * or corrupt published state can never turn an erase into a write outside the 864x480 window.
 *
 * Four rules, same as the paint: both buffers / non-cacheable alias + exactly one dsb sy / only the
 * rectangle / zero stores outside it.
 * =========================================================================== */
static u32 t78_erase(void)
{
    u32 idx = g_t78.idx, n = g_t78.n;
    u32 tw = g_t78.tw, th = g_t78.th;
    u32 x = g_t78.x, y = g_t78.y;
    u32 i, r;
    volatile u32 *p0, *p1;

    if (idx > 1u || n == 0u || n > T78_MAXC) return 0u;
    if (tw != toast78_plate_w(g_t78.font, g_t78.scale) ||
        th != toast78_plate_h(g_t78.font, g_t78.scale)) return 0u;
    if (tw > T78_WMAX || th > T78_HMAX) return 0u;
    if (x + tw > T78_VIS_W || y + th > T78_VIS_H) return 0u;

    for (r = 0; r < th; r++) {
        p0 = (volatile u32 *)((T78_OSD0 | T78_UNCACHED) + (y + r) * T78_STRIDE + x * 4u);
        p1 = (volatile u32 *)((T78_OSD1 | T78_UNCACHED) + (y + r) * T78_STRIDE + x * 4u);
        for (i = 0; i < tw; i++) p0[i] = T78_TRANSPARENT;
        for (i = 0; i < tw; i++) p1[i] = T78_TRANSPARENT;
    }
    __asm volatile("dsb sy" ::: "memory");                /* the one barrier                    */

    if (g_t78_erase < 0xFFFFFFFFu) g_t78_erase++;
    return 2u * tw * th;
}

/* navv78: the LEAVING EDGE, exactly once.  Kept as its own function so the gate in t78_paint is
 * one load, one compare, one branch (no second compare on the fall-through) and so "which edge
 * erases" has exactly one implementation.  Returns 0 when the plate was not on the screen, else
 * the number of stores the erase issued (2 * tw * th). */
static u32 t78_leave(void)
{
    if (g_t78.on == 0u) return 0u;          /* already erased on this edge                  */
    g_t78.on = 0u;
    return t78_erase();
}

/* ===========================================================================
 * RELAY CONTEXT: one firmware apply.
 * =========================================================================== */
static u32 t78_paint(void)
{
    u32 arm, now, idx, n, tw, th, x, y, i, r;
    const u32 *src;
    volatile u32 *p0, *p1;

    /* ---- navv78: THE LIVE-VIEW GATE -------------------------------------------------------
     * ONE u16 read, ONE compare, and -- only on the leaving edge -- the erase.  This sits BEFORE
     * the arm early-outs on purpose: a window that expired while the plate was still on screen
     * must still be erased when the camera leaves the live view.
     *   on == 1  the plate is on the screen -> this leaving edge owes exactly one erase;
     *   on == 0  nothing of ours is on the screen -> return with ZERO framebuffer stores.
     * `on` is cleared BEFORE the erase writes, so the next gated exchange cannot erase again. */
    if (g_t78.gate != T78_GATE_OFF) {
        /* A single `ldrh`: plat_rd16() exists, but under -fno-inline it is a CALL, and this path
         * must stay one load + one compare (the constant-cost promise). */
        u32 screen = (u32)(*(volatile const u16 *)T78_UI_SCREEN);

        g_t78_scr = screen;                  /* what the judgement saw (next boot's log)       */
        /* ONE compare: live falls through, every other value takes the leaving edge.  `goto`
         * is deliberate here -- written as `if (bad) return ...;` clang merges the return with
         * the paint's epilogue and re-materialises the same compare, i.e. two 2 B cmps per
         * frame instead of one.  The label is one line below and has no other entry. */
        if (screen != T78_SCREEN_LIVE) goto leave;
    }

    arm = g_t78.arm;
    if (arm == 0u) return 0u;                            /* nothing armed: read-only return    */
    if (arm != T78_ARM_PERM) {
        now = p_ticks();
        if ((i32)(now - arm) >= 0) return 0u;            /* expired: read-only return          */
    }
    if (g_t78.every == 2u && (g_t78.frame & 1u)) {       /* every-second-exchange option       */
        g_t78.frame++;
        return 0u;
    }

    idx = g_t78.idx;
    n = g_t78.n;
    tw = g_t78.tw;
    th = g_t78.th;
    x = g_t78.x;
    y = g_t78.y;

    /* refuse anything the builder cannot have produced, and anything outside the panel window */
    if (idx > 1u || n == 0u || n > T78_MAXC) return 0u;
    if (tw != toast78_plate_w(g_t78.font, g_t78.scale) ||
        th != toast78_plate_h(g_t78.font, g_t78.scale)) return 0u;
    if (tw > T78_WMAX || th > T78_HMAX) return 0u;
    if (x + tw > T78_VIS_W || y + th > T78_VIS_H) return 0u;

    for (r = 0; r < th; r++) {
        src = g_t78.tile[idx][r];
        p0 = (volatile u32 *)((T78_OSD0 | T78_UNCACHED) + (y + r) * T78_STRIDE + x * 4u);
        p1 = (volatile u32 *)((T78_OSD1 | T78_UNCACHED) + (y + r) * T78_STRIDE + x * 4u);
        for (i = 0; i < tw; i++) p0[i] = src[i];          /* rule 1: both buffers ...           */
        for (i = 0; i < tw; i++) p1[i] = src[i];
    }
    __asm volatile("dsb sy" ::: "memory");                /* rule 2: the one barrier            */

    g_t78.on = 1u;                                        /* navv78: the rect is on screen now  */
    if (g_t78.frame < 0xFFFFFFFFu) g_t78.frame++;
    if (g_t78.px < 0xFFFFFFFFu - 2u * tw * th) g_t78.px += 2u * tw * th;
    return 2u * tw * th;

leave:                               /* navv78: the leaving edge -- erase once, then return     */
    return t78_leave();
}
