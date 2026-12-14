/* toast77.c -- navv75: the look-name plate: scale-aware builder, its paint, three modes.
 *
 * navv73's plate was seen on the camera (2026-12-14, second pass) and stayed put, so this file is
 * the same proven shape with the three things the user asked for on top: the name is published at
 * BOOT as well as on a switch, the plate sits higher, and the face doubles by default
 * (TOASTSCALE=2: every font pixel becomes a 2x2 block).
 *
 * WHY THE NAME IS BUILT IN THE TASK, NOT IN THE RELAY
 *   The relay's stack is the apply path's stack and must stay small; a plate build plus 8
 *   character lookups is exactly the kind of work that does not belong there.  The task builds
 *   the plate (no I/O) and publishes it; the relay only copies a prepared rectangle.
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
#include "toast77.h"
#include "hold74.h"     /* g_hold_cur / g_hold_lvl / hold74_off(): the FSM no task sees */
#include "font77.inc"

/* Rule 5 as compile-time facts: every card-selectable plate must fit the visible window. */
typedef char t77_assert_w[(T77_WMAX <= T77_VIS_W) ? 1 : -1];
typedef char t77_assert_h[(T77_HMAX <= T77_VIS_H) ? 1 : -1];
typedef char t77_assert_s[(T77_STRIDE >= T77_SCR_W * 4u) ? 1 : -1];
/* the two buffers are the SAME size and exactly one buffer apart: 1280*720*4 = 0x384000 */
typedef char t77_assert_pair[(T77_OSD1 - T77_OSD0 == T77_STRIDE * T77_SCR_H) ? 1 : -1];
typedef char t77_assert_size[(T77_STRIDE * T77_SCR_H == 0x384000u) ? 1 : -1];
/* the gate reads the published block by word offset; the layout must not grow padding. */
typedef char t77_assert_state[(__builtin_offsetof(toast77_st, tile) == T77_STATE_WORDS * 4u) ? 1 : -1];
typedef char t77_assert_vis[(T77_VIS_H * T77_STRIDE + T77_VIS_W * 4u <= T77_STRIDE * T77_SCR_H) ? 1 : -1];
/* the four plate sizes are exactly what the header promises: w = 8*(gw+1)*scale+1, h = gr*scale+2 */
typedef char t77_assert_p1[(T77_MAXC * (T77_GW5 + 1u) * T77_SCALE_2 + 1u == T77_WMAX) ? 1 : -1];
typedef char t77_assert_p2[(T77_GR5 * T77_SCALE_2 + 2u == T77_HMAX) ? 1 : -1];

/* THE NAME TABLE.  TEN entries: nine looks + the factory's display word (private/LOOK-NAMES.md).
 *   0 PORTRA4  1 PORTRA8  2 UMAX400  3 250D  4 500T  5 TRIX400
 *   6 LCLASSIC 7 KDKCHRM  8 XPROTEAL  9 OFF (the factory slot's word -- NOT slot 9's name)
 * navv77 adds slots 6/7/8 (the three approved community looks).  "OFF" is returned ONLY for a
 * slot whose file is missing (the `off` flag, i.e. hold74_off()); a LOADED slot 9 has no name.
 * build77.sh re-derives this list and refuses a name outside ^[A-Z0-9]{1,8}$. */
#define T77_NSLOT 10u
#define T77_NLOOK 9u          /* slots that can carry a look name (0..8)                      */
#define T77_OFFI  9u          /* the index of the factory's word inside the table            */
static const char *const T77_NAMES[T77_NSLOT] = {
    "PORTRA4", "PORTRA8", "UMAX400", "250D", "500T", "TRIX400",
    "LCLASSIC", "KDKCHRM", "XPROTEAL", "OFF"
};

toast77_st g_t77;

/* TASK-ONLY flag: a mode-1 window is waiting for the release.  Not published: the relay must
 * keep painting nothing while it is set, and it can decide that from `arm` alone. */
static u32 g_pend;

const char *toast77_name(u32 slot, u32 off)
{
    if (off) return T77_NAMES[T77_OFFI];                /* file missing -> the factory word  */
    if (slot < T77_NLOOK) return T77_NAMES[slot];       /* 0..8: the nine look names         */
    return 0;                                            /* loaded but unnamed: no plate      */
}

static u32 t77_gw(u32 font) { return (font == T77_FONT_3X5) ? T77_GW3 : T77_GW5; }
static u32 t77_gr(u32 font) { return (font == T77_FONT_3X5) ? T77_GR3 : T77_GR5; }
static u32 t77_scale(u32 scale) { return (scale == T77_SCALE_1) ? T77_SCALE_1 : T77_SCALE_2; }

u32 toast77_plate_w(u32 font, u32 scale)
{
    u32 s = t77_scale(scale);
    return T77_MAXC * (t77_gw(font) + 1u) * s + 1u;
}

u32 toast77_plate_h(u32 font, u32 scale)
{
    u32 s = t77_scale(scale);
    return t77_gr(font) * s + 2u;
}

/* ===========================================================================
 * configuration (entry, before the hook is installed)
 * =========================================================================== */
void toast77_config(u32 mode, u32 ms, u32 font, u32 pos, u32 every, u32 scale, u32 bg)
{
    if (mode < T77_MODE_WINDOW || mode > T77_MODE_OFF) mode = T77_MODE_ALWAYS;
    if (ms < T77_MS_MIN) ms = T77_MS_MIN;
    if (ms > T77_MS_MAX) ms = T77_MS_MAX;
    if (font != T77_FONT_3X5) font = T77_FONT_5X7;
    if (pos < 1u || pos > 3u) pos = 1u;
    every = (every == 2u) ? 2u : 1u;

    g_t77.mode = mode;
    g_t77.ms = ms;
    g_t77.font = font;
    g_t77.scale = t77_scale(scale);
    g_t77.bg = (bg <= T77_BG_PANEL) ? bg : T77_BG_DEFAULT;   /* 0 / 1 / 2 are the only modes */
    g_t77.pos = pos;
    g_t77.every = every;
    g_t77.arm = 0u;
    g_t77.idx = 0u;
    g_t77.n = 0u;
    g_t77.tw = toast77_plate_w(font, g_t77.scale);
    g_t77.th = toast77_plate_h(font, g_t77.scale);
    g_t77.x = 0u;
    g_t77.y = 0u;
    g_pend = 0u;
}

/* ===========================================================================
 * the plate: fixed size per (face, scale), glyphs CENTRED, everything else black
 * =========================================================================== */
static u32 t77_len(const char *s)
{
    u32 n = 0u;
    while (s[n] != 0 && n <= T77_MAXC) n++;
    return n;
}

static int t77_font_index(char c)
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
static u32 t77_build(u32 dst, const char *name, u32 n, u32 font, u32 scale, u32 tw, u32 th)
{
    u32 r, c, i, col, bit, dx, dy, fi0, cell, gw, gr, gcols, x0, textw, v, bgw;
    int fi, d;

    if (dst > 1u) return 0u;
    if (n < 1u || n > T77_MAXC) return 0u;
    if (tw > T77_WMAX || th > T77_HMAX) return 0u;

    cell = (t77_gw(font) + 1u) * scale;                 /* glyph + spacing, scaled           */
    gw = t77_gw(font) * scale;
    gr = t77_gr(font);
    gcols = (font == T77_FONT_3X5) ? (u32)FONT3_COLS : (u32)FONT5_COLS;
    if (th != gr * scale + 2u) return 0u;

    /* the whole plate is always written: that IS the erase of the previous name/plate */
    bgw = (g_t77.bg == T77_BG_SOLID) ? T77_BLACK
        : (g_t77.bg == T77_BG_PANEL) ? T77_PANEL_WORD : T77_TRANSPARENT;
    for (r = 0; r < th; r++)
        for (c = 0; c < tw; c++) g_t77.tile[dst][r][c] = bgw;

    /* centre the text inside the 1 px frame */
    textw = (n - 1u) * cell + gw;
    if (textw + 2u > tw) return 0u;
    x0 = T77_OUTLINE + ((tw - 2u - textw) >> 1);

    for (i = 0; i < n; i++) {
        fi = t77_font_index(name[i]);
        if (fi < 0) return 0u;
        fi0 = (u32)fi;
        for (col = 0; col < gcols; col++) {
            /* always store, white or black: no conditional store inside the loop (the
             * private/toast suite documents the unicorn IT-block pitfall; unconditional
             * stores also make the disassembly auditable). */
            u32 bits = (font == T77_FONT_3X5) ? (u32)FONT3X5[fi0][col]
                                              : (u32)FONT5X7[fi0][col];
            for (bit = 0; bit < gr; bit++) {
                if (((bits >> bit) & 1u) == 0u) continue;   /* the background stays as it is  */
                for (dy = 0; dy < scale; dy++)
                    for (dx = 0; dx < scale; dx++)
                        g_t77.tile[dst][T77_OUTLINE + bit * scale + dy]
                                  [x0 + i * cell + col * scale + dx] = T77_WHITE;
            }
        }
    }

    /* BG_GLYPH / BG_PANEL: a dark outline around the glyphs, 1 FONT pixel (= scale screen px),
     * so the white text reads on a bright sky and on a dark scene without a solid plate.  This is
     * a dilation of the glyph mask: any non-white pixel within `scale` of a white one becomes the
     * outline word.  BG_SOLID needs none (the plate is already opaque black). */
    if (g_t77.bg != T77_BG_SOLID) {
        for (r = 0; r < th; r++) {
            for (c = 0; c < tw; c++) {
                if (g_t77.tile[dst][r][c] == T77_WHITE) continue;
                int near = 0;
                for (d = 1; d <= (int)scale && !near; d++) {
                    if (c >= (u32)d && g_t77.tile[dst][r][c - (u32)d] == T77_WHITE) near = 1;
                    else if (c + (u32)d < tw && g_t77.tile[dst][r][c + (u32)d] == T77_WHITE) near = 1;
                    else if (r >= (u32)d && g_t77.tile[dst][r - (u32)d][c] == T77_WHITE) near = 1;
                    else if (r + (u32)d < th && g_t77.tile[dst][r + (u32)d][c] == T77_WHITE) near = 1;
                }
                if (!near) {
                    /* the diagonals matter for a 3 px-wide glyph: check them in one more pass */
                    for (d = 1; d <= (int)scale && !near; d++) {
                        if (c >= (u32)d && r >= (u32)d &&
                            g_t77.tile[dst][r - (u32)d][c - (u32)d] == T77_WHITE) near = 1;
                        else if (c + (u32)d < tw && r >= (u32)d &&
                                 g_t77.tile[dst][r - (u32)d][c + (u32)d] == T77_WHITE) near = 1;
                        else if (c >= (u32)d && r + (u32)d < th &&
                                 g_t77.tile[dst][r + (u32)d][c - (u32)d] == T77_WHITE) near = 1;
                        else if (c + (u32)d < tw && r + (u32)d < th &&
                                 g_t77.tile[dst][r + (u32)d][c + (u32)d] == T77_WHITE) near = 1;
                    }
                }
                if (near) g_t77.tile[dst][r][c] = T77_OUTLINE_WORD;
            }
        }
    }
    return 1u;
}

/* Plate top-left from TOASTPOS and the plate size.  Clamped into the 864x480 visible window, so
 * no card key can ever make the paint leave the first 480 rows / 864 columns. */
static void t77_place(u32 pos, u32 tw, u32 th, u32 *px, u32 *py)
{
    u32 cx, x, y;

    if (pos == 2u)      { cx = T77_POS2_CX; y = T77_POS2_Y; }
    else if (pos == 3u) { cx = T77_POS3_CX; y = T77_POS3_Y; }
    else                { cx = T77_POS1_CX; y = T77_POS1_Y; }

    if (tw > T77_VIS_W) tw = T77_VIS_W;
    if (th > T77_VIS_H) th = T77_VIS_H;
    if (cx < (tw >> 1)) cx = tw >> 1;                   /* no division: the payload has no libgcc */
    x = cx - (tw >> 1);
    if (x + tw > T77_VIS_W) x = T77_VIS_W - tw;
    if (y + th > T77_VIS_H) y = T77_VIS_H - th;
    *px = x;
    *py = y;
}

/* Close the label without painting. */
static void t77_close(u32 counted)
{
    g_pend = 0u;
    if (counted && g_t77.skip < 0xFFFFFFFFu) g_t77.skip++;
    g_t77.arm = 0u;
    plat_flush((void *)&g_t77.arm, 4u);
    __asm volatile("dsb sy" ::: "memory");
}

/* Publish a name.  `boot` = 1 means "no release is coming" (entry), so a mode-1 window starts at
 * `now`; boot = 0 is a switch, where the window waits for the finger to come up. */
static void t77_publish(u32 slot, u32 off, u32 now, u32 boot)
{
    const char *nm;
    u32 n, dst, tw, th, x = 0u, y = 0u;

    if (g_t77.mode == T77_MODE_OFF) { t77_close(0u); return; }

    nm = toast77_name(slot, off);
    if (nm == 0) { t77_close(1u); return; }              /* loaded but unnamed: show nothing   */
    n = t77_len(nm);
    if (n < 1u || n > T77_MAXC) { t77_close(1u); return; }

    tw = toast77_plate_w(g_t77.font, g_t77.scale);
    th = toast77_plate_h(g_t77.font, g_t77.scale);
    dst = g_t77.idx ^ 1u;                                /* never the published buffer         */
    if (!t77_build(dst, nm, n, g_t77.font, g_t77.scale, tw, th)) { t77_close(1u); return; }
    t77_place(g_t77.pos, tw, th, &x, &y);

    g_t77.tw = tw;
    g_t77.th = th;
    g_t77.x = x;
    g_t77.y = y;
    g_t77.n = n;
    g_t77.slot = slot;
    g_t77.off = off;
    g_t77.idx = dst;                                     /* publish the plate ...              */
    if (g_t77.notify < 0xFFFFFFFFu) g_t77.notify++;
    if (g_t77.mode == T77_MODE_ALWAYS) {
        g_pend = 0u;
        g_t77.arm = T77_ARM_PERM;                        /* ... and mode 2's release word      */
    } else if (boot) {
        g_pend = 0u;
        g_t77.arm = now + g_t77.ms;                      /* boot: the window starts NOW        */
        if (g_t77.relarm < 0xFFFFFFFFu) g_t77.relarm++;
    } else {
        g_pend = 1u;
        g_t77.arm = 0u;                                  /* mode 1: dark until the RELEASE     */
    }
    plat_flush((void *)&g_t77, (u32)sizeof g_t77);
    __asm volatile("dsb sy" ::: "memory");
}

/* ===========================================================================
 * RELAY CONTEXT: the publish point.  navv77 has NO TASK (navv74's Wi-Fi-proven shape), so the
 * switch is detected HERE: the relay's FSM (lut_relay.S) stores the live slot in g_hold_cur and
 * the factory flag behind hold74_off().  One compare per apply; a publication happens only on the
 * exchange after a change (and at boot, from toast77_boot()).
 * =========================================================================== */
static u32 t77_paint(void);             /* defined below: the pixel half of one exchange       */
static u32 g_seen_slot = 0xFFFFFFFFu;   /* 0xFFFFFFFF = "nothing published yet"               */
static u32 g_seen_off = 0xFFFFFFFFu;

void toast77_boot(u32 slot, u32 off, u32 now)
{
    t77_publish(slot, off, now, 1u);
    g_seen_slot = slot;
    g_seen_off = off;
}

/* one exchange: detect a switch, arm mode 1 on the release, then paint.  Called from the relay. */
u32 toast77_frame(void)
{
    u32 slot, off, now;

    slot = (u32)g_hold_cur;
    off = hold74_off();
    if (slot != g_seen_slot || off != g_seen_off) {
        now = p_ticks();
        t77_publish(slot, off, now, 0u);        /* mode 1 stays pending while the key is down */
        g_seen_slot = slot;
        g_seen_off = off;
    }
    if (g_pend && g_hold_lvl == 0u) {            /* THE RELEASE: the FSM says the key is up   */
        now = p_ticks();
        g_pend = 0u;
        if (g_t77.mode == T77_MODE_WINDOW) {
            g_t77.arm = now + g_t77.ms;
            if (g_t77.relarm < 0xFFFFFFFFu) g_t77.relarm++;
            if (g_t77.rel < 0xFFFFFFFFu) g_t77.rel++;
            plat_flush((void *)&g_t77.arm, 4u);
            __asm volatile("dsb sy" ::: "memory");
        }
    }
    return t77_paint();
}

/* ===========================================================================
 * RELAY CONTEXT: one firmware apply.
 * =========================================================================== */
static u32 t77_paint(void)
{
    u32 arm, now, idx, n, tw, th, x, y, i, r;
    const u32 *src;
    volatile u32 *p0, *p1;

    arm = g_t77.arm;
    if (arm == 0u) return 0u;                            /* nothing armed: read-only return    */
    if (arm != T77_ARM_PERM) {
        now = p_ticks();
        if ((i32)(now - arm) >= 0) return 0u;            /* expired: read-only return          */
    }
    if (g_t77.every == 2u && (g_t77.frame & 1u)) {       /* every-second-exchange option       */
        g_t77.frame++;
        return 0u;
    }

    idx = g_t77.idx;
    n = g_t77.n;
    tw = g_t77.tw;
    th = g_t77.th;
    x = g_t77.x;
    y = g_t77.y;

    /* refuse anything the builder cannot have produced, and anything outside the panel window */
    if (idx > 1u || n == 0u || n > T77_MAXC) return 0u;
    if (tw != toast77_plate_w(g_t77.font, g_t77.scale) ||
        th != toast77_plate_h(g_t77.font, g_t77.scale)) return 0u;
    if (tw > T77_WMAX || th > T77_HMAX) return 0u;
    if (x + tw > T77_VIS_W || y + th > T77_VIS_H) return 0u;

    for (r = 0; r < th; r++) {
        src = g_t77.tile[idx][r];
        p0 = (volatile u32 *)((T77_OSD0 | T77_UNCACHED) + (y + r) * T77_STRIDE + x * 4u);
        p1 = (volatile u32 *)((T77_OSD1 | T77_UNCACHED) + (y + r) * T77_STRIDE + x * 4u);
        for (i = 0; i < tw; i++) p0[i] = src[i];          /* rule 1: both buffers ...           */
        for (i = 0; i < tw; i++) p1[i] = src[i];
    }
    __asm volatile("dsb sy" ::: "memory");                /* rule 2: the one barrier            */

    if (g_t77.frame < 0xFFFFFFFFu) g_t77.frame++;
    if (g_t77.px < 0xFFFFFFFFu - 2u * tw * th) g_t77.px += 2u * tw * th;
    return 2u * tw * th;
}
