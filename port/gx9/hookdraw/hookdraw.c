/* hookdraw.c -- stop the GX9 from exchanging buffers, so the frame we draw stays on the screen.
 *
 * WHY THIS FILE CHANGED DIRECTION (the first draft was "compose on every present")
 *   reports/docs-digest.md 2.1/2.2 (reading upstream NOVA's disp.c, which ran in full on a GX80)
 *   says the flicker is not "the firmware repaints over us every frame"; it is "the firmware
 *   exchanges front and back every frame". Any compose that happens *before* a swap is therefore
 *   one flip away from being replaced by the old frame -- which is exactly what NOVA-DRAW
 *   (out/GX9LDR_NOVADRAW.BIN) showed on the camera: a stable picture alternating with the
 *   firmware's. So the main line here is NOVA's own answer (disp.c:73,166-177,286-305):
 *
 *       suppress the exchange  ->  the scan-out address never changes  ->  nothing to flicker
 *
 *   The hook is the swap funnel 0x0480A442 -- the only exchange entry point (byte signature
 *   unique in 4,456,448 B of postboot1). On suppression it writes the *current* front index into
 *   the funnel's out-parameter, drains the GPU queue with eglWaitClient(), and returns 1 to the
 *   caller, so the firmware believes the swap succeeded. Nothing is copied and nobody is frozen:
 *   the GUI task keeps running, it just stops handing new frames to the display.
 *
 * WHAT THIS PAYLOAD DELIBERATELY DOES NOT DO (and says so)
 *   Swap inhibition alone is not a complete takeover: plane A (histogram / level gauge) is a
 *   separate hardware layer above the UI plane and can reappear on the frozen frame unless the
 *   visibility applier is hooked too (disp.c:220-227). The GX9 applier is resolved (call site
 *   0x0406C368 -> body 0x0407F9AA, reports/swap-hook-constants.md 1.4) but the record layout it
 *   programs is NOT measured, so hooking it would be a guess. Instead the read-only probe logs the
 *   four plane-table slots (sel 6/18/19/20) so the real log says whether plane A is active.
 *
 * FAIL-CLOSED
 *   Nothing is patched until the funnel's 4 bytes, its neighbour, its literal (0x0480A544 ==
 *   0x07DF5BFC, hard-coded address + read-back, no formula), the loader slot and the 104 B of stub
 *   padding have all matched, and the B.W decodes back to the stub. After writing, both the stub
 *   and the site are read back; one mismatch restores the original bytes and writes nothing else.
 *   The hook always returns into the firmware, whatever the record says: a bad record can only
 *   mean "this exchange was not suppressed", never a hang.
 *
 * WRITES: RAM only -- four bytes at 0x0480A442, 48 bytes at 0x03E9F098, the frozen frame in one
 *         scan-out buffer, our own bss, and one card log (a:\\HOOKDRAW.LOG). No flash, no UPD,
 *         no 0x70, nothing >= 0x40000000. Power cycle restores everything.
 *
 * DAMAGE LOCATOR (read-only; the reason this diagnostic payload exists)
 *   The hardware log intact=28/29 repairs=1 proves somebody rewrites our frozen frame, but not
 *   WHERE, WHEN or HOW MUCH.  compose() now stores one FNV-1a per 48-row band of the page it just
 *   wrote (st.hb[10], the same per-band hash NOVAHOLD keeps), and the sample tick re-hashes the
 *   scan-out buffer band by band BEFORE REPAIR is allowed to repaint over the evidence.  On a
 *   mismatch it re-renders ONLY the damaged bands into band_buf -- our own .bss, never the
 *   scan-out buffer -- to report the first differing word (x, y, got/want) and the number of
 *   differing words.  The probe only ever READS the framebuffer; the re-render is the "expected"
 *   side of the comparison, not a repair.  Log: dmg_n dmg_band dmg_x dmg_y dmg_got dmg_want
 *   dmg_at dmg_from dmg_ms dmg_nb dmg_ev, plus the buffer identity that separates "somebody
 *   painted over our buffer" from "the front moved to the other buffer": front_at_compose,
 *   front_at_sampled, idx_at_sampled, front_moves, dmg_front, dmg_idx.  DMG=0 disables it.
 *   PATTERN=4 paints through probe_extent() and has no band hashes, so it keeps the old 8x8 check.
 */
#include "plat_gx9.h"
#include "gfx.h"
#include "sites.h"

/* clean+invalidate (ARM mode, even address): see sites.h 4. Used only before READING a buffer the
 * GPU/firmware may have rewritten -- without it a stale cache line would fake "our frame survived". */
static void (* const dc_clean_inv)(void *, u32) = (void (*)(void *, u32))FW_DCACHE_CLEAN_INV;

/* ---------------------------------------------------------------------------
 * geometry / scene (unchanged from NOVA: fw.c:354-391 + gfx.c)
 * ------------------------------------------------------------------------- */
#define BAND_H   48
#define BANDS    (SCR_H / BAND_H)                 /* 480/48 = 10 */
#define CELL     24
#define MAX_STRIDE 8192u
#define BYTES_PX 4u

#define CFG_PATH "a:\\\\HOOKDRAW.CFG"
#define LOG_PATH "a:\\\\HOOKDRAW.LOG"

#define DEF_SETTLE_MS 3000u
#define DEF_FRAMES    300u                        /* suppressed exchanges before release */
#define DEF_WAIT_MS   10000u   /* bounded wait for the scan-out record after the settle */
#define POLL_MS       250u
#define DEF_HOLD_MS   15000u                      /* ... or this many ms, whichever first */
#define MAX_FRAMES    6000u
#define MAX_HOLD_MS   60000u
#define PROBE_N       60u

#define C_BG      RGB(0, 0, 0)
#define C_DARK    RGB(0x20, 0x20, 0x20)
#define C_LIGHT   RGB(0xE6, 0xE6, 0xE6)
#define C_MAGENTA RGB(0xFF, 0x00, 0xFF)
#define C_CYAN    RGB(0x00, 0xFF, 0xFF)

#define V_REFUSE   0u
#define V_HOOKED   1u
#define V_PROBEONLY 2u

#define WHY_SCR     0x11u     /* not one of the two screen entries                     */
#define WHY_REC     0x12u     /* S not a plausible pointer                             */
#define WHY_GEOM    0x13u     /* w/h/stride/index/buffers inconsistent                 */
#define WHY_PAIR    0x14u     /* the pair is not the measured {0x09DB0800,0x09A2C800}   */
#define WHY_RANGE   0x15u     /* outside the RAM window / would touch 0x40000000       */
#define WHY_FUNNEL  0x21u     /* the funnel, its literal or its neighbour changed      */
#define WHY_SLOT    0x22u     /* the loader slot or the 104 B stub padding is not ours */
#define WHY_SITE    0x23u     /* the hook site's own bytes changed                     */
#define WHY_BLOB    0x24u     /* the embedded stub blob is not the shape we expect     */
#define WHY_ENC     0x25u     /* the B.W could not be encoded / decoded back           */
#define WHY_READBK  0x26u     /* stub read-back mismatch                               */
#define WHY_VERIFY  0x27u     /* site read-back mismatch (original restored)           */
#define WHY_THUMB   0x28u     /* a firmware entry would be called even (ARM state)     */

extern const u8 stub_h_blob[], stub_h_blob_end[];
#define STUB_H_HOOK_OFF   0x24u   /* Lhook  .word 0     (payload fills in)   */
#define STUB_H_SITE_OFF   0x28u   /* Lsite  .word 0x0480A544                  */
#define STUB_H_CONT_OFF   0x2Cu   /* Lcont  .word 0x0480A447                  */

#define THUMB(fn) (((u32)(void *)(fn)) | 1u)

/* ---------------------------------------------------------------------------
 * state
 * ------------------------------------------------------------------------- */
typedef struct {
    u32 magic;
    u32 frames;                  /* exchanges routed through the hook          */
    u32 suppressed;              /* exchanges turned into a no-op              */
    u32 skipped;                 /* exchanges the hook let through (bad record) */
    u32 eglw;                    /* eglWaitClient calls                        */
    u32 waited;                  /* ms spent polling for the scan-out record */
    u32 idxflip;
    u32 cleaned;                 /* previous flight's stub cleaned off the padding */                 /* times the record's front index moved while frozen */
    u32 repairs;                 /* damaged samples re-composed instead of logged */
    u32 intact_n, intact_ok;     /* frozen frame still ours at the next exchange */
    /* damage locator (READ ONLY): hb[] is what each 48-row band MUST look like; the sample tick
     * compares the scan-out buffer against it before REPAIR can hide the evidence. */
    u32 hb[BANDS];               /* FNV-1a of each composed band, in g_present's word format */
    u32 have_hb;                 /* hb[] is valid (compose used the band path, not PATTERN=4) */
    u32 dmg_have;                /* 1 once the first damage has been recorded */
    u32 dmg_ev;                  /* damaged samples observed (log: dmg_ev=) */
    u32 dmg_last_ok;             /* exchange number of the last intact sample */
    u32 dmg_from;                /* dmg_last_ok at the first damage (damage window open end) */
    u32 dmg_at, dmg_ms;          /* first damaged exchange, ms after the hook was installed */
    u32 dmg_band, dmg_nb;        /* first damaged band / how many bands failed the hash */
    u32 dmg_x, dmg_y;            /* first differing word inside dmg_band */
    u32 dmg_got, dmg_want;       /* measured word vs the word we composed */
    u32 dmg_n;                   /* differing words, summed over every damaged band */
    /* buffer-identity evidence: if the record's front moved while frozen, the "damage" may be
     * the firmware scanning a different buffer, not somebody painting over ours. */
    u32 cmp_front;               /* the front buffer compose() actually painted */
    u32 smp_front, smp_idx;      /* record's front/idx at the most recent sample tick */
    u32 front_moves;             /* sample ticks whose front differed from cmp_front */
    u32 dmg_front, dmg_idx;      /* record's front/idx at the first damaged tick */
    u32 t0, last_ticks, composed;
    u32 done, logged_entry, logged_final;
    u32 patched, orig, stub_len;
    u32 rec, surf, idx, stride, w, h, front, back;
    u32 h_exp, have_exp, h_band;
    u32 why, verdict;
    /* KEY CAPTURE (READ ONLY, default off): record the raw key word every time it changes.
     * One flight with DRAW=0 turns "one dump per key" into "press every key once". */
    u32 keylast;                 /* last sampled word */
    u32 keyev;                   /* number of changes seen (may exceed the stored 16) */
    u32 keys[16];                /* the first 16 distinct words, in order */
} hstate;

static hstate st;
static u32 band_buf[SCR_W * BAND_H];     /* 138,240 B: NOVA's band buffer (fw.c:353) */

typedef struct { u32 hook, frames, hold_ms, settle_ms, wait_ms, probe, draw, intact, pattern, repair, inv, dmg, keys; u32 keyaddr; } cfg_t;
static cfg_t cfg;
static char cfgbuf[512];

/* ===========================================================================
 * helpers (index loops only: PAYLOAD-RULES 2)
 * ========================================================================= */
static void mem_copy(u8 *d, const u8 *s, u32 n) { u32 i; for (i = 0; i < n; i++) d[i] = s[i]; }
static u32 ro_u32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }

static int enc_bw(u32 at, u32 to, u8 out[4])
{
    /* Thumb-2 B.W T4; the same encoding the project already decodes
     * (port/gx9/osd_publish_xref.py bl_target, repo/developer/src/disp.c enc_b). */
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o;
    u16 h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    h1 = (u16)(0xF000u | (((o >> 24) & 1u) << 10) | ((o >> 12) & 0x3FFu));
    h2 = (u16)(0x9000u
               | (((~(((o >> 23) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 13)
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}

static u32 dec_bw(const u8 *p, u32 at)
{
    u16 h1 = (u16)((u16)p[0] | ((u16)p[1] << 8));
    u16 h2 = (u16)((u16)p[2] | ((u16)p[3] << 8));
    u32 s, i1, i2, j1, j2, imm;
    if ((h1 & 0xF800u) != 0xF000u) return 0xFFFFFFFFu;
    if ((h2 & 0xD000u) != 0x9000u) return 0xFFFFFFFFu;
    s = (h1 >> 10) & 1u;
    j1 = (h2 >> 13) & 1u;
    j2 = (h2 >> 11) & 1u;
    i1 = 1u - (j1 ^ s);
    i2 = 1u - (j2 ^ s);
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((u32)(h1 & 0x3FFu)) << 12) | (((u32)(h2 & 0x7FFu)) << 1);
    if (imm & (1u << 24)) imm -= (1u << 25);        /* 25-bit signed displacement */
    return (at + 4u + imm) & 0xFFFFFFFFu;
}

/* ===========================================================================
 * surface record (reports/surface-hunt.md 2.1) -- READ ONLY
 * ========================================================================= */
typedef struct { u32 scr, rec, surf, w, h, stride, idx, front, back, why; } rec_t;

static u32 rec_load(u32 scr, rec_t *r)
{
    u32 s, a, b, pa, pb, span;
    r->scr = scr; r->rec = 0; r->surf = 0; r->w = 0; r->h = 0; r->stride = 0; r->idx = 0;
    r->front = 0; r->back = 0; r->why = 0;
    if (scr != RO_SCR_LCD && scr != RO_SCR_TV) return (r->why = WHY_SCR);
    s = p_peek32(scr + SCR_REC_OFF);
    r->rec = s;
    if (s < 0x04000000u || s >= 0x40000000u || (s & 3u)) return (r->why = WHY_REC);
    r->surf = p_peek32(s + 0x04u);
    r->w = p_peek16(s + 0x08u);
    r->h = p_peek16(s + 0x0Au);
    r->stride = p_peek16(s + 0x0Cu);
    r->idx = p_peek16(s + 0x0Eu);
    a = p_peek32(s + 0x10u);
    b = p_peek32(s + 0x14u);
    if (r->w < SCR_W || r->w > 2048u) return (r->why = WHY_GEOM);
    if (r->h < SCR_H || r->h > 1200u) return (r->why = WHY_GEOM);
    if (r->stride < SCR_W * BYTES_PX || r->stride > MAX_STRIDE || (r->stride & 3u)) return (r->why = WHY_GEOM);
    if (r->stride != r->w * BYTES_PX) return (r->why = WHY_GEOM);
    if (r->idx > 1u) return (r->why = WHY_GEOM);
    if ((a & 3u) || (b & 3u) || a == b) return (r->why = WHY_GEOM);
    pa = a & ~BUS_BIT; pb = b & ~BUS_BIT;
    if ((pa == pb) || (pa & 3u) || (pb & 3u)) return (r->why = WHY_GEOM);
    if (!((pa == FB_A && pb == FB_B) || (pa == FB_B && pb == FB_A))) return (r->why = WHY_PAIR);
    span = (u32)(SCR_H - 1u) * r->stride + SCR_W * BYTES_PX;
    if (pa < 0x04000000u || pb < 0x04000000u) return (r->why = WHY_RANGE);
    if (pa + span >= 0x40000000u || pb + span >= 0x40000000u) return (r->why = WHY_RANGE);
    r->front = (r->idx == 1u) ? pa : pb;      /* disp.c:114 front_of()          */
    r->back  = (r->idx == 1u) ? pb : pa;
    return 0;
}

/* which screen entry owns this EGLSurface? (the funnel's caller does exactly [rec+4]) */
static u32 rec_find(u32 surface, rec_t *r)
{
    u32 why = rec_load(RO_SCR_LCD, r);
    if (!why && r->surf == surface) return 0;
    why = rec_load(RO_SCR_TV, r);
    if (!why && r->surf == surface) return 0;
    return (why ? why : WHY_SCR);
}

/* ===========================================================================
 * 8x8 fingerprint of the frozen frame (band 0), so "is it still ours?" is a
 * measurement, not a hope.
 * ========================================================================= */
#define SURV_ROWS 8
#define SURV_COLS 8
static const u16 surv_row[SURV_ROWS] = { 0, 6, 12, 18, 24, 30, 36, 42 };
static const u16 surv_col[SURV_COLS] = { 0, 90, 180, 270, 360, 450, 540, 630 };

static u32 hash_buffer(u32 base, u32 stride)
{
    u32 h = 0x811C9DC5u, i, j;
    for (i = 0; i < SURV_ROWS; i++)
        for (j = 0; j < SURV_COLS; j++) {
            u32 v = p_peek32(base + (u32)surv_row[i] * stride + (u32)surv_col[j] * 4u);
            h = (h ^ v) * 0x01000193u + (h >> 15);
        }
    return h;
}

static u32 sample_buffer(u32 base, u32 stride)
{
    u32 i;
    if (cfg.inv) for (i = 0; i < SURV_ROWS; i++)
        dc_clean_inv((void *)(base + (u32)surv_row[i] * stride), SCR_W * BYTES_PX);
    return hash_buffer(base, stride);
}

/* the same grid over the rendered band, converted exactly like gfx.c:368 g_present */
static u32 hash_band0(void)
{
    u32 h = 0x811C9DC5u, i, j;
    for (i = 0; i < SURV_ROWS; i++)
        for (j = 0; j < SURV_COLS; j++) {
            u32 c = band_buf[(u32)surv_row[i] * SCR_W + (u32)surv_col[j]];
            u32 a = c >> 24;
            u32 v = a ? ((c << 8) | a) : 0u;
            h = (h ^ v) * 0x01000193u + (h >> 15);
        }
    return h;
}

/* Per-band damage hashes: compose() stores what each 48-row band of the page MUST look like in
 * g_present's own word format (gfx.c:362: transparent -> 0, otherwise (c<<8)|alpha), and the
 * sample tick recomputes the same FNV-1a from the scan-out buffer.  Hashing the converted word
 * makes the comparison "what is on the screen" vs "what we put there" -- no inverse conversion
 * that could paper over an alpha difference. */
static u32 band_hash_page(void)
{
    u32 h = 0x811C9DC5u, i, c, a, v;
    for (i = 0; i < SCR_W * BAND_H; i++) {
        c = band_buf[i]; a = c >> 24;
        v = a ? ((c << 8) | a) : 0u;
        h = (h ^ v) * 0x01000193u + (h >> 15);
    }
    return h;
}

/* Direct volatile loads rather than p_peek32(): this walks 720*48 words per band and a call per
 * word would dominate the sample tick.  Reads only. */
static u32 band_hash_fb(u32 base, u32 stride, u32 y0)
{
    u32 h = 0x811C9DC5u, x, y;
    for (y = 0; y < BAND_H; y++) {
        const volatile u32 *row = (const volatile u32 *)(base + (y0 + y) * stride);
        for (x = 0; x < SCR_W; x++) {
            u32 v = row[x];
            h = (h ^ v) * 0x01000193u + (h >> 15);
        }
    }
    return h;
}

/* ===========================================================================
 * the frozen frame: NOVA renders it exactly the way fw.c:render() drives gfx.c
 * ========================================================================= */
static void scene(void)
{
    int cy, cx;
    if (cfg.pattern == 1u) {                              /* one colour: "is it ours?" */
        g_fill(0, 0, SCR_W, SCR_H, C_MAGENTA);
        return;
    }
    if (cfg.pattern == 3u) {
        /* the ruler: measure whether NOVA's 720x480 page maps 1:1 to the panel or is letterboxed.
         * White page, a 2-px frame exactly on the page's own edges, and a 100x100 square in the
         * middle.  What the operator reports -- "does the white touch all four edges?" and "is the
         * square square?" -- decides whether the page geometry needs to change at all. */
        g_fill(0, 0, SCR_W, SCR_H, C_LIGHT);
        g_fill(0, 0, SCR_W, 2, C_BG);
        g_fill(0, SCR_H - 2, SCR_W, 2, C_BG);
        g_fill(0, 0, 2, SCR_H, C_BG);
        g_fill(SCR_W - 2, 0, 2, SCR_H, C_BG);
        g_fill(SCR_W / 2 - 50, SCR_H / 2 - 50, 100, 100, C_BG);
        g_fill(SCR_W / 2 - 50, SCR_H / 2 - 50, 100, 4, C_CYAN);
        g_fill(SCR_W / 2 - 50, SCR_H / 2 + 46, 100, 4, C_CYAN);
        return;
    }
    g_fill(0, 0, SCR_W, SCR_H, C_BG);
    cy = 0;
    for (int y = 0; y < SCR_H; y += CELL, cy++) {
        cx = 0;
        for (int x = 0; x < SCR_W; x += CELL, cx++)
            g_fill(x, y, CELL, CELL, (((cx + cy) & 1) != 0) ? C_LIGHT : C_DARK);
    }
    g_fill(24, 24, 240, 120, C_MAGENTA);
    g_fill(456, 336, 240, 120, C_CYAN);
}

/* EXTENT PROBE (PATTERN=4): colour the whole 1280x720 surface by region, then frame the two
 * candidate "visible extents".  One photo then answers "how far does the panel actually show?" in
 * BUFFER coordinates -- no more estimating from proportions:
 *
 *      x <  720, y <  480  -> WHITE     (NOVA's 720x480 page)
 *      x <  864, y <  480  -> RED       (the plane width PL0 reports)
 *      x < 1280, y <  720  -> BLUE      (the whole render surface)
 *      y >= 480            -> GREEN
 *      +4 px MAGENTA frame exactly on x=864 / y=480
 *      +4 px YELLOW  frame exactly on x=720 / y=480
 *
 * Visible white only            -> the panel shows 720 px of the buffer
 * white + red, ends at magenta  -> 864 px
 * blue visible                  -> the panel shows the full 1280x720 surface
 */
static u32 probe_extent(u32 base, u32 stride)
{
    u32 x, y;
    u32 *p;
    const u32 MAG = (0xFFFF00FFu << 8) | 0xFFu;    /* magenta: the 864x480 edge */
    const u32 YEL = (0xFFFFFF00u << 8) | 0xFFu;    /* yellow:  the 720x480 edge */
    for (y = 0; y < 720u; y++) {
        p = (u32 *)(base + y * stride);
        for (x = 0; x < 1280u; x++) {
            u32 c;
            if (y >= 480u)     c = 0xFF00FF00u;    /* green  */
            else if (x < 720u) c = 0xFFFFFFFFu;    /* white  */
            else if (x < 864u) c = 0xFFFF0000u;    /* red    */
            else               c = 0xFF0000FFu;    /* blue   */
            p[x] = (c << 8) | 0xFFu;
        }
    }
    for (y = 0; y < 720u; y++) {                  /* magenta frame on x = 864 and y = 480 */
        p = (u32 *)(base + y * stride);
        if (y >= 477u && y <= 480u) {
            for (x = 0; x <= 867u; x++) p[x] = MAG;
        } else {
            for (x = 861u; x <= 867u; x++) p[x] = MAG;
        }
    }
    for (y = 0; y < 480u; y++) {                  /* yellow frame on x = 720 and y = 480 */
        p = (u32 *)(base + y * stride);
        if (y >= 477u && y <= 479u) {
            for (x = 0; x <= 723u; x++) p[x] = YEL;
        } else {
            for (x = 717u; x <= 723u; x++) p[x] = YEL;
        }
    }
    for (y = 0; y < 720u; y += 48u)
        plat_flush((void *)(base + y * stride), 48u * stride);
    return sample_buffer(base, stride);
}

static u32 compose(u32 base, u32 stride)
{
    u32 band, y0, span, h0 = 0;
    if (cfg.pattern == 4u) return probe_extent(base, stride);
    for (band = 0; band < BANDS; band++) {
        y0 = band * BAND_H;
        g_band(band_buf, (int)y0, BAND_H);
        scene();
        if (cfg.dmg) st.hb[band] = band_hash_page();             /* damage locator only */
        if (band == 0) { h0 = hash_band0(); st.h_band = g_band_hash(); }   /* NOVA's own FNV */
        g_present((u32 *)base, 0, (int)stride, 0);
        span = (u32)(BAND_H - 1) * stride + SCR_W * BYTES_PX;
        span = (span + 31u) & ~31u;
        plat_flush((void *)(base + y0 * stride), span);
    }
    if (cfg.dmg) st.have_hb = 1u;        /* the band path: damage_scan() may compare against hb[] */
    return h0;
}

/* ===========================================================================
 * damage locator (diagnostic; READ ONLY with respect to the framebuffer)
 * ========================================================================= */
typedef struct { u32 band, nb, x, y, got, want, n; } dmg_t;

/* Compare every 48-row band of the frozen front buffer with the hash compose() stored.  When a
 * band differs, re-render that band into band_buf -- OUR .bss, never the scan-out buffer -- and
 * compare it word by word: that tells us the first differing (x, y), the measured word, the word
 * we composed, and how many words differ in total.  It runs BEFORE the REPAIR branch, so the
 * evidence is recorded even when the same tick then repaints the page.
 *
 * Bounded by BANDS.  A fully overwritten frame costs one full page re-render into band_buf (the
 * same order as REPAIR itself); an intact frame costs one hash pass and no re-render.  The
 * framebuffer is only ever READ.  Returns 1 = damaged, 0 = intact. */
static u32 damage_scan(u32 base, u32 stride, dmg_t *d)
{
    u32 band, y, x, i, c, a, got, want, n = 0, nb = 0, mask = 0, first = 0;
    d->band = 0; d->nb = 0; d->x = 0; d->y = 0; d->got = 0; d->want = 0; d->n = 0;
    if (cfg.inv)
        for (band = 0; band < BANDS; band++)
            dc_clean_inv((void *)(base + band * BAND_H * stride), (u32)BAND_H * stride);
    for (band = 0; band < BANDS; band++) {
        if (band_hash_fb(base, stride, band * BAND_H) == st.hb[band]) continue;
        if (!nb) first = band;
        nb++;
        mask |= 1u << band;
    }
    if (!nb) return 0;
    for (band = 0; band < BANDS; band++) {
        if (!(mask & (1u << band))) continue;
        g_band(band_buf, (int)(band * BAND_H), BAND_H);
        scene();
        for (y = 0; y < BAND_H; y++) {
            const volatile u32 *row = (const volatile u32 *)(base + (band * BAND_H + y) * stride);
            for (x = 0; x < SCR_W; x++) {
                i = y * SCR_W + x;
                c = band_buf[i]; a = c >> 24;
                want = a ? ((c << 8) | a) : 0u;
                got = row[x];
                if (got == want) continue;
                if (!n) { d->band = band; d->x = x; d->y = band * BAND_H + y; d->got = got; d->want = want; }
                n++;
            }
        }
    }
    if (!n && nb) d->band = first;       /* hash-only disagreement: report the band, no word */
    d->nb = nb; d->n = n;
    return 1;
}

/* ===========================================================================
 * the hook: suppress the exchange, or let it happen
 * ========================================================================= */
static void log_entry(void);
static void log_final(void);

/* Give the borrowed padding back the way we found it.
 *
 * The 104 B at 0x03E9F098 are loader-slot padding that reads as 0xFF.  We write the 48 B stub there,
 * and the install path refuses (WHY_SLOT) if those bytes are not 0xFF again.  The camera's "power off"
 * does NOT clear this RAM -- measured on hardware: a flight that installed the stub left the bytes in
 * place, and the very next flight refused with why=0x22 before doing anything.  So the wipe is not
 * cosmetic; without it every flight after the first one fails closed. */
static void wipe_stub(void)
{
    for (u32 i = 0; i < STUB_SLOT_LEN; i++) ((u8 *)STUB_SLOT)[i] = (u8)STUB_SLOT_FILL;
    dcache_clean((void *)STUB_SLOT, STUB_SLOT_LEN);
    icache_invalidate_all();
}

/* Does the padding still hold OUR stub from a previous flight?
 * Never wipe on release: the hook is executing THROUGH those bytes (the B.W at the funnel branches to
 * the stub, the stub calls hook_swap, and its own return path runs the rest of the stub).  Wiping them
 * inside unhook() pulls the floor out from under the running hook -- that failed 4 unicorn checks.
 * So the leftover is cleaned on the NEXT install instead, and only when the bytes are byte-identical to
 * our own blob; anything else keeps WHY_SLOT (fail-closed). */
static int slot_is_our_stub(void)
{
    const u8 *blob = stub_h_blob;
    u32 blen = (u32)(stub_h_blob_end - stub_h_blob);
    u32 i;
    /* One word is genuinely runtime state: STUB_H_HOOK_OFF (offset 40) is the hook entry the payload
     * fills in at install and that a released run may have rewritten.  Everything else must match our
     * blob exactly, and the rest of the padding must still be 0xFF. */
    for (i = 0; i < blen; i++) {
        if (i >= STUB_H_HOOK_OFF && i < STUB_H_HOOK_OFF + 4u) continue;
        if (p_peek8(STUB_SLOT + i) != blob[i]) return 0;
    }
    for (; i < STUB_SLOT_LEN; i++) if (p_peek8(STUB_SLOT + i) != (u8)STUB_SLOT_FILL) return 0;
    return 1;
}

static void unhook(void)
{
    u8 orig[4];
    orig[0] = (u8)(st.orig); orig[1] = (u8)(st.orig >> 8);
    orig[2] = (u8)(st.orig >> 16); orig[3] = (u8)(st.orig >> 24);
    if (st.patched && p_peek32(FUNNEL) == st.patched) {     /* only undo our own patch */
        mem_copy((u8 *)FUNNEL, orig, 4);
        dcache_clean((void *)FUNNEL, 4u);
        icache_invalidate_all();
    }
    st.done = 1u;
}

/* returns 1 = suppress the exchange, 0 = let the funnel run.
 * Bounded work only: no file I/O except the single final log, no sleeping, no allocation. */
u32 hook_swap(u32 surface, u32 *idxp)
{
    rec_t r;
    u32 why;
    st.frames++;
    why = rec_find(surface, &r);
    if (why || !idxp) {
        st.skipped++;
        st.why = why ? why : WHY_SCR;
        return 0u;                                          /* let the firmware swap normally */
    }
    if (st.frames == 1u) {                                  /* first suppression: latch identity */
        st.rec = r.rec; st.surf = r.surf; st.w = r.w; st.h = r.h;
    }
    /* L1's whole claim is that this index never moves.  Counting deviations makes that a number
     * in the card log instead of an inference from the last frame's value; the first call latches
     * it, so it does not count as a flip. */
    if (st.frames > 1u && r.idx != st.idx) st.idxflip++;
    st.idx = r.idx; st.stride = r.stride; st.front = r.front; st.back = r.back;

    /* release: budget exhausted -> restore the funnel and let THIS exchange happen for real */
    if (st.frames > cfg.frames || (cfg.hold_ms && (p_ticks() - st.t0) >= cfg.hold_ms)) {
        unhook();
        log_final();
        return 0u;
    }

    /* Is the frozen frame still ours?  Checked on a cadence.  The band-hash locator runs FIRST,
     * before REPAIR: once the page is repainted the evidence is gone.  The legacy 8x8 grid stays
     * for PATTERN=4 (probe_extent() paints without band hashes) and for DMG=0. */
    if (cfg.intact && st.composed && (st.frames & 7u) == 0u) {
        st.intact_n++;
        /* Buffer identity at this sample.  A front that is not the buffer compose() painted means
         * the scan-out target moved: the "damage" may be the firmware looking at another buffer,
         * not somebody painting over ours.  Read-only evidence, no behaviour change. */
        st.smp_front = r.front; st.smp_idx = r.idx;
        if (r.front != st.cmp_front) st.front_moves++;
        if (cfg.dmg && st.have_hb) {
            dmg_t d;
            if (damage_scan(r.front, r.stride, &d)) {
                if (!st.dmg_have) {
                    st.dmg_have = 1u;
                    st.dmg_from = st.dmg_last_ok;
                    st.dmg_at = st.frames;
                    st.dmg_ms = p_ticks() - st.t0;
                    st.dmg_band = d.band; st.dmg_nb = d.nb;
                    st.dmg_x = d.x; st.dmg_y = d.y;
                    st.dmg_got = d.got; st.dmg_want = d.want;
                    st.dmg_n = d.n;
                    st.dmg_front = r.front; st.dmg_idx = r.idx;
                }
                st.dmg_ev++;
                if (cfg.repair) {
                    /* Real hardware: the firmware takes the frame back within a few hundred ms
                     * (measured 2026-12-06: intact=0/23 with no repair -- the pattern vanished in
                     * under a second).  Re-composing on the sample tick is what keeps our pixels on
                     * screen; NOVAHOLD has had this since the same evening, DISPHOLD did not. */
                    st.h_exp = compose(r.front, r.stride);
                    st.repairs++;
                }
            } else {
                st.intact_ok++;
                st.dmg_last_ok = st.frames;
            }
        } else if (sample_buffer(r.front, r.stride) == st.h_exp) {
            st.intact_ok++;
            st.dmg_last_ok = st.frames;
        } else if (cfg.repair) {
            st.h_exp = compose(r.front, r.stride);
            st.repairs++;
        }
    }

    if (cfg.keyaddr) {                                       /* READ ONLY key capture */
        u32 kw = p_peek32(cfg.keyaddr);
        if (kw != st.keylast) {
            st.keylast = kw;
            if (st.keyev < 16u) st.keys[st.keyev] = kw;
            st.keyev++;
        }
    }

    *idxp = (u32)r.idx;                                     /* "the exchange happened": same index */
    ((u32 (*)(void))(EGL_WAIT_CLIENT | 1u))();                /* drain the GPU queue (Thumb bit, rule 9) */
    st.eglw++;
    st.suppressed++;
    return 1u;
}

/* ===========================================================================
 * mechanism probe (READ ONLY before anything is patched)
 * ========================================================================= */
typedef struct {
    u32 n, flips, dAB, pl_ok, init_idx;
    u32 pl_out[4], pl_sel[4], pl_addr[4], pl_sq[4], pl_w[4], pl_h[4];
} probe_t;
static probe_t pr;

static void plane_read(void)
{
    u32 i;
    for (i = 0; i < 4u; i++) {
        u32 slot = RO_PLANE_TAB + i * PLANE_SLOT;
        pr.pl_out[i]  = p_peek32(slot + 0x04u);
        pr.pl_sel[i]  = p_peek32(slot + 0x08u);
        pr.pl_addr[i] = p_peek32(slot + 0x0Cu);
        pr.pl_sq[i]   = p_peek32(slot + 0x14u);
        pr.pl_w[i]    = p_peek32(slot + 0x18u);
        pr.pl_h[i]    = p_peek32(slot + 0x1Cu);
    }
}

static void probe_run(const rec_t *r)
{
    u32 i, j, k, a, b;
    pr.n = 0; pr.flips = 0; pr.dAB = 0; pr.init_idx = r->idx;
    for (i = 0; i < SURV_ROWS; i++) {
        if (cfg.inv) {
            dc_clean_inv((void *)(r->front + (u32)surv_row[i] * r->stride), SCR_W * BYTES_PX);
            dc_clean_inv((void *)(r->back + (u32)surv_row[i] * r->stride), SCR_W * BYTES_PX);
        }
        for (j = 0; j < SURV_COLS; j++) {
            a = p_peek32(r->front + (u32)surv_row[i] * r->stride + (u32)surv_col[j] * 4u);
            b = p_peek32(r->back + (u32)surv_row[i] * r->stride + (u32)surv_col[j] * 4u);
            if (a != b) pr.dAB++;
        }
    }
    plane_read();
    pr.pl_ok = 1u;
    for (k = 0; k < PROBE_N; k++) {                          /* present rate, index only */
        u32 idx = p_peek16(r->rec + 0x0Eu);
        if (idx != pr.init_idx) { pr.flips++; pr.init_idx = idx; }
        pr.n++;
        dly_tsk(16);
    }
}

/* ===========================================================================
 * install (fail-closed, in the order the checks have to happen)
 * ========================================================================= */
static u32 install(void)
{
    u32 blen = (u32)(stub_h_blob_end - stub_h_blob);
    u32 hook_val = THUMB(hook_swap);
    u8 bw[4];
    u8 tmp[STUB_SLOT_LEN];
    u32 i;
    st.stub_len = blen;
    if (!(hook_val & 1u)) return WHY_THUMB;                     /* PAYLOAD-RULES 9 */

    /* (a) the funnel we are riding on must be the one we analysed */
    if (p_peek32(FUNNEL) != FUNNEL_ORIG) return WHY_FUNNEL;
    if (p_peek16(FUNNEL_PREV) != 0xE8BDu) return WHY_FUNNEL;
    if (p_peek32(FUNNEL_LIT_ADDR) != FUNNEL_LIT_VALUE) return WHY_FUNNEL;   /* hard-coded address */
    if (p_peek16(CHK_INDEXWRITE) != CHK_INDEXWRITE2) return WHY_FUNNEL;     /* its only caller  */

    /* (b) the loader-hook slot must still be our 1.53 stub (first 8 bytes of out/loader_gx9.bin) */
    if (p_peek32(LOADER_SLOT) != LOADER_SLOT_W0) return WHY_SLOT;

    /* (c0) a previous flight may have left OUR stub here.  The camera's power-off does not clear this
     *      RAM (measured on hardware), so clean it up now -- but only when it is verifiably our own
     *      bytes, never a blind write. */
    if (p_peek8(STUB_SLOT) != (u8)STUB_SLOT_FILL && slot_is_our_stub()) { wipe_stub(); st.cleaned = 1u; }

    /* (c) the 104 B of padding we borrow must still be untouched */
    for (i = 0; i < STUB_SLOT_LEN; i++) if (p_peek8(STUB_SLOT + i) != STUB_SLOT_FILL) return WHY_SLOT;

    /* (d) the stub blob is the shape the offsets above claim */
    if (blen > STUB_SLOT_LEN || STUB_H_HOOK_OFF + 4u > blen || STUB_H_SITE_OFF + 4u > blen
        || STUB_H_CONT_OFF + 4u > blen) return WHY_BLOB;
    if (ro_u32(stub_h_blob + STUB_H_HOOK_OFF) != 0u) return WHY_BLOB;
    if (ro_u32(stub_h_blob + STUB_H_SITE_OFF) != FUNNEL_LIT_ADDR) return WHY_BLOB;
    if (ro_u32(stub_h_blob + STUB_H_CONT_OFF) != ((FUNNEL_CONT) | 1u)) return WHY_BLOB;

    /* (e) encode the B.W and prove it decodes back to the stub before it is written */
    if (enc_bw(FUNNEL, STUB_SLOT, bw)) return WHY_ENC;
    if (dec_bw(bw, FUNNEL) != STUB_SLOT) return WHY_ENC;

    /* (f) write the stub with its hook literal filled in, then read the whole thing back */
    for (i = 0; i < blen; i++) tmp[i] = stub_h_blob[i];
    tmp[STUB_H_HOOK_OFF + 0u] = (u8)(hook_val);
    tmp[STUB_H_HOOK_OFF + 1u] = (u8)(hook_val >> 8);
    tmp[STUB_H_HOOK_OFF + 2u] = (u8)(hook_val >> 16);
    tmp[STUB_H_HOOK_OFF + 3u] = (u8)(hook_val >> 24);
    for (i = 0; i < blen; i++) p_poke8(STUB_SLOT + i, tmp[i]);
    for (i = 0; i < blen; i++) if (p_peek8(STUB_SLOT + i) != tmp[i]) {
        for (i = 0; i < STUB_SLOT_LEN; i++) p_poke8(STUB_SLOT + i, STUB_SLOT_FILL);
        dcache_clean((void *)STUB_SLOT, STUB_SLOT_LEN);
        icache_invalidate_all();
        return WHY_READBK;
    }
    if (p_peek32(STUB_SLOT + STUB_H_HOOK_OFF) != hook_val) return WHY_READBK;
    dcache_clean((void *)STUB_SLOT, STUB_SLOT_LEN);
    icache_invalidate_all();

    /* (g) patch the funnel, flush, read back */
    st.orig = FUNNEL_ORIG;
    st.patched = (u32)bw[0] | ((u32)bw[1] << 8) | ((u32)bw[2] << 16) | ((u32)bw[3] << 24);
    for (i = 0; i < 4u; i++) p_poke8(FUNNEL + i, bw[i]);
    dcache_clean((void *)FUNNEL, 4u);
    icache_invalidate_all();
    if (p_peek32(FUNNEL) != st.patched) {
        u8 o[4];
        o[0] = (u8)(FUNNEL_ORIG); o[1] = (u8)(FUNNEL_ORIG >> 8);
        o[2] = (u8)(FUNNEL_ORIG >> 16); o[3] = (u8)(FUNNEL_ORIG >> 24);
        mem_copy((u8 *)FUNNEL, o, 4);
        dcache_clean((void *)FUNNEL, 4u);
        icache_invalidate_all();
        return WHY_VERIFY;
    }
    return 0;
}

/* ===========================================================================
 * logging (two truncate-writes max: one from entry, one from the release)
 * ========================================================================= */
typedef struct { char *p; u32 n; } sbuf;
static void sb_s(sbuf *s, const char *z) { u32 i = 0; while (z[i] && s->n) { s->p[0] = z[i]; s->p++; s->n--; i++; } }
static void sb_d(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0 && s->n; i--) { s->p[0] = t[i - 1]; s->p++; s->n--; }
}
static void sb_x8(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--; }
}

static void log_emit(u32 final)
{
    static char log[2048];
    sbuf s;
    u32 len, i;
    if (final) { if (st.logged_final) return; st.logged_final = 1u; }
    else { if (st.logged_entry) return; st.logged_entry = 1u; }

    s.p = log; s.n = (u32)sizeof log - 1u;
    sb_s(&s, "NOVA-GX9 DISPHOLD v1 gxld=0x"); sb_x8(&s, p_peek32(0x00A13000u + 4u));
    sb_s(&s, " when="); sb_s(&s, final ? "final" : "install");
    sb_s(&s, " verdict=");
    if (st.verdict == V_HOOKED) { sb_s(&s, st.done ? "HOOKED-THEN-RELEASED" : "HOOKED"); }
    else if (st.verdict == V_PROBEONLY) sb_s(&s, "PROBEONLY");
    else sb_s(&s, "REFUSE");
    sb_s(&s, " why=0x"); sb_x8(&s, st.why);
    sb_s(&s, " cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " site=0x"); sb_x8(&s, FUNNEL);
    sb_s(&s, " slot=0x"); sb_x8(&s, STUB_SLOT);
    sb_s(&s, " stub="); sb_d(&s, st.stub_len);
    sb_s(&s, " cleaned="); sb_d(&s, st.cleaned);

    sb_s(&s, "\nrec=0x"); sb_x8(&s, st.rec);
    sb_s(&s, " surf=0x"); sb_x8(&s, st.surf);
    sb_s(&s, " idx="); sb_d(&s, st.idx);
    sb_s(&s, " idxflips="); sb_d(&s, st.idxflip);
    sb_s(&s, " w="); sb_d(&s, st.w);
    sb_s(&s, " h="); sb_d(&s, st.h);
    sb_s(&s, " stride="); sb_d(&s, st.stride);
    sb_s(&s, " front=0x"); sb_x8(&s, st.front);
    sb_s(&s, " back=0x"); sb_x8(&s, st.back);

    sb_s(&s, "\nframes="); sb_d(&s, st.frames);
    sb_s(&s, " suppressed="); sb_d(&s, st.suppressed);
    sb_s(&s, " passed="); sb_d(&s, st.frames - st.suppressed);
    sb_s(&s, " skip="); sb_d(&s, st.skipped);
    sb_s(&s, " eglw="); sb_d(&s, st.eglw);
    sb_s(&s, " repairs="); sb_d(&s, st.repairs);
    sb_s(&s, " intact="); sb_d(&s, st.intact_ok); sb_s(&s, "/"); sb_d(&s, st.intact_n);
    sb_s(&s, " keyaddr=0x"); sb_x8(&s, cfg.keyaddr);
    sb_s(&s, " keyev="); sb_d(&s, st.keyev); sb_s(&s, " ks=");
    { u32 q; for (q = 0; q < 16u && q < st.keyev; q++) { sb_s(&s, "0x"); sb_x8(&s, st.keys[q]); sb_s(&s, ","); } }
    sb_s(&s, " waited="); sb_d(&s, st.waited);
    sb_s(&s, " held_ms="); sb_d(&s, (st.t0 ? (p_ticks() - st.t0) : 0u));
    sb_s(&s, " band0=0x"); sb_x8(&s, st.h_band);
    sb_s(&s, " mfb=0x"); sb_x8(&s, MEASURED_FB[0]); sb_s(&s, "/0x"); sb_x8(&s, MEASURED_FB[1]);
    sb_s(&s, "\ndmg_n="); sb_d(&s, st.dmg_n);
    sb_s(&s, " dmg_band="); sb_d(&s, st.dmg_band);
    sb_s(&s, " dmg_x="); sb_d(&s, st.dmg_x);
    sb_s(&s, " dmg_y="); sb_d(&s, st.dmg_y);
    sb_s(&s, " dmg_got=0x"); sb_x8(&s, st.dmg_got);
    sb_s(&s, " dmg_want=0x"); sb_x8(&s, st.dmg_want);
    sb_s(&s, " dmg_at="); sb_d(&s, st.dmg_at);
    sb_s(&s, " dmg_from="); sb_d(&s, st.dmg_from);
    sb_s(&s, " dmg_ms="); sb_d(&s, st.dmg_ms);
    sb_s(&s, " dmg_nb="); sb_d(&s, st.dmg_nb);
    sb_s(&s, " dmg_ev="); sb_d(&s, st.dmg_ev);
    sb_s(&s, " front_at_compose=0x"); sb_x8(&s, st.cmp_front);
    sb_s(&s, " front_at_sampled=0x"); sb_x8(&s, st.smp_front);
    sb_s(&s, " idx_at_sampled="); sb_d(&s, st.smp_idx);
    sb_s(&s, " front_moves="); sb_d(&s, st.front_moves);
    sb_s(&s, " dmg_front=0x"); sb_x8(&s, st.dmg_front);
    sb_s(&s, " dmg_idx="); sb_d(&s, st.dmg_idx);

    sb_s(&s, "\nprobe="); sb_d(&s, pr.pl_ok);
    if (pr.pl_ok) {
        sb_s(&s, " n="); sb_d(&s, pr.n);
        sb_s(&s, " flips="); sb_d(&s, pr.flips);
        sb_s(&s, " dAB="); sb_d(&s, pr.dAB);
        for (i = 0; i < 4u; i++) {
            sb_s(&s, "\nPL"); sb_d(&s, i);
            sb_s(&s, " out="); sb_d(&s, pr.pl_out[i]);
            sb_s(&s, " sel="); sb_d(&s, pr.pl_sel[i]);
            sb_s(&s, " addr=0x"); sb_x8(&s, pr.pl_addr[i]);
            sb_s(&s, " sq=0x"); sb_x8(&s, pr.pl_sq[i]);
            sb_s(&s, " w="); sb_d(&s, pr.pl_w[i]);
            sb_s(&s, " h="); sb_d(&s, pr.pl_h[i]);
        }
    }
    sb_s(&s, "\n");
    len = (u32)((sizeof log - 1u) - s.n);
    if (p_file_write(LOG_PATH, log, len) < 0) return;         /* swallow: PAYLOAD-RULES 5 */
}
static void log_entry(void) { log_emit(0u); }
static void log_final(void) { log_emit(1u); }

/* ===========================================================================
 * card config
 * ========================================================================= */
static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

static u32 key_match(const char *s, u32 i, const char *k)
{
    u32 n = 0;
    for (;;) {
        if (!k[n]) return n;
        if (c_upper((unsigned char)s[i + n]) != k[n]) return 0;
        n++;
    }
}

static u32 parse_u32(const char *s, u32 i, int *ok)
{
    u32 v = 0, any = 0, hex = 0;
    int d;
    while (s[i] == ' ' || s[i] == '\t') i++;
    if (s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X')) { hex = 1; i += 2; }
    for (;;) {
        int c = (unsigned char)s[i];
        d = -1;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (hex && c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (hex && c >= 'A' && c <= 'F') d = c - 'A' + 10;
        if (d < 0) break;
        v = v * (hex ? 16u : 10u) + (u32)d;
        any = 1; i++;
    }
    *ok = (int)any;
    return v;
}

static void cfg_default(void)
{
    cfg.hook = 1u; cfg.frames = DEF_FRAMES; cfg.hold_ms = DEF_HOLD_MS;
    cfg.settle_ms = DEF_SETTLE_MS; cfg.wait_ms = DEF_WAIT_MS; cfg.probe = 1u; cfg.draw = 1u; cfg.intact = 1u;
    cfg.keyaddr = 0u;                     /* KEYADDR=0 -> no key read at all (unchanged behaviour) */
    cfg.pattern = 0u; cfg.repair = 1u; cfg.inv = 1u; cfg.dmg = 1u; cfg.keys = 0u;
}

static u32 cfg_num(const char *buf, u32 i, u32 k, u32 lo, u32 hi, u32 *out)
{
    u32 j = i + k;
    int ok = 0;
    u32 v;
    while (buf[j] == ' ') j++;
    if (buf[j] == '=') j++;
    while (buf[j] == ' ') j++;
    v = parse_u32(buf, j, &ok);
    if (!ok || v < lo || v > hi) return 0;
    *out = v;
    return 1;
}

static int cfg_load(void)
{
    int n;
    u32 i, k;
    cfg_default();
    n = p_file_read(CFG_PATH, cfgbuf, (u32)sizeof cfgbuf - 1u);
    if (n <= 0) return 0;
    cfgbuf[n] = 0;
    i = 0;
    while (cfgbuf[i]) {
        while (cfgbuf[i] == ' ' || cfgbuf[i] == '\t') i++;
        if (cfgbuf[i] == '#' || cfgbuf[i] == '\r' || cfgbuf[i] == '\n' || cfgbuf[i] == 0) {
            while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
            if (cfgbuf[i]) i++;
            continue;
        }
        if ((k = key_match(cfgbuf, i, "HOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.hook)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "FRAMES")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, MAX_FRAMES, &cfg.frames)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.hold_ms)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.settle_ms)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "WAIT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.wait_ms)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "DRAW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.draw)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "KEYADDR")) != 0) {
            /* READ ONLY capture word; validated in key_setup() (top six bits + alignment) */
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.keyaddr)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "INTACT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.intact)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PATTERN")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 4u, &cfg.pattern)) cfg.keys++;   /* 0 checker, 1 solid, 3 ruler, 4 extent */
        } else if ((k = key_match(cfgbuf, i, "REPAIR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.repair)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "DMG")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.dmg)) cfg.keys++;    /* damage locator, read-only */
        } else if ((k = key_match(cfgbuf, i, "INV")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.inv)) cfg.keys++;
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return 1;
}

/* ===========================================================================
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * ========================================================================= */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];
    for (i = 0; i < dbytes % 4u; i++) ((u8 *)__data_start)[dbytes / 4u * 4u + i] = ((const u8 *)__data_load)[dbytes / 4u * 4u + i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    u32 verdict = V_REFUSE;
    u32 why, iw;
    rec_t r;
    (void)status;
    init_mem();
    st.magic = 0x484F4C44u;                                  /* "HOLD" */
    cfg_load();
    dly_tsk(cfg.settle_ms);

    /* The card payload runs from the card-mount callback, which is not ordered against display
     * init: the scan-out record may not exist yet when the settle expires.  Poll for it instead of
     * refusing on the first look -- one wasted flight is far more expensive than a few hundred ms of
     * polling.  Bounded by WAIT (default 10 s), and the total is logged as waited=. */
    { u32 waited = 0;
      while ((why = rec_load(RO_SCR_LCD, &r)) != 0 && waited < cfg.wait_ms) { dly_tsk(POLL_MS); waited += POLL_MS; }
      st.waited = waited; }
    if (why) {
        st.why = why;
        st.rec = r.rec;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
    st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;
    st.cmp_front = r.front;                   /* the buffer compose() is about to paint */

    /* 1) read-only probe: present rate, A/B difference, the four plane slots */
    if (cfg.probe) probe_run(&r);

    if (!cfg.hook) {                                          /* read-only flight */
        st.verdict = V_PROBEONLY;
        log_entry();
        return (int)V_PROBEONLY;
    }

    /* 2) arm the suppression, then draw the frame that will stay on the screen.
     *    Order matters: arm first, so a swap between "draw" and "arm" cannot put the
     *    firmware's old frame on the screen instead of ours. */
    iw = install();
    if (iw) {
        st.why = iw;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.t0 = p_ticks();
    st.last_ticks = st.t0;
    if (cfg.draw) {
        st.h_exp = compose(r.front, r.stride);                 /* F: the buffer being scanned */
        st.have_exp = 1u;
        st.composed = 1u;
    }
    verdict = V_HOOKED;
    st.verdict = V_HOOKED;
    log_entry();
    return (int)verdict;
}
