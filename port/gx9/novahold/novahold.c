/* novahold.c -- the final form of the GX9 port: FREEZE the buffer exchange, then paint NOVA's
 * real `Interface` page into the frame that is frozen on the screen.
 *
 * = THE TWO PAYLOADS THIS MERGES (both were already verified separately) =
 *   out/GX9LDR_DISPHOLD.BIN (8,580 B, port/gx9/hookdraw/)   freeze the swap funnel 0x0480A442
 *       -> *idxp = current index + eglWaitClient() + return 1, so the scan-out address never
 *          changes; release = restore the 4 original bytes and let THIS exchange happen.
 *   out/GX9LDR_NOVAUI.BIN (173,412 B, port/gx9/nova_ui/)    upstream gfx.c + assets.c, unchanged,
 *       draw page `Interface` (pages.c:274) with the 4-bit RLE fonts; 720x480, pixel-exact
 *       against port/gx9/nova_ui/ui_oracle.py in unicorn.
 * This file is the join: no fork of either implementation, no edit to repo/, and the hook site,
 * stub, fail-closed ladder, band renderer and page code are the same code paths that were tested
 * there (the copies are asserted byte-identical by check_novahold.py).
 *
 * = THE ORDER (and why it is install -> render, never render -> install) =
 *   If we painted first, a real exchange between "paint" and "install" would move our frame to
 *   the back / put the firmware's frame on the screen, and the freeze would then preserve the
 *   FIRMWARE's frame. Arming first makes "front" stable, so the buffer we paint is the buffer
 *   being scanned (frame-hook.md 5.4 / hookdraw.c entry()).
 *
 *   One race the DISPHOLD entry has and this one does not: DISPHOLD reads the surface record,
 *   then runs a ~1 s PROBE, then arms, then paints the front pointer read BEFORE the probe. Any
 *   real exchange in that window leaves it painting the back buffer (the screen keeps showing
 *   the firmware's frame; the log would still say HOOKED). NOVAHOLD re-reads the record AFTER
 *   arming (step 5 below) and paints that front, so the paint target cannot be stale.
 *
 * = RENDER ONCE, NOT EVERY FRAME (see reports/nova-hold.md 2) =
 *   The page is static (the clock is a constant, there is no input), so re-rendering cannot show
 *   anything new; it can only repair third-party corruption of the frozen frame. On the camera a
 *   settings page costs about 25 ms/frame (repo/developer/docs/DESIGN.md:71,78); at 60 Hz the
 *   budget is 16.67 ms, so RERENDER=1 would put a 25 ms render inside EVERY swap call (the GUI
 *   task would spend 25 of every ~40 ms rendering the same pixels). Default RERENDER=0 = paint
 *   once. RERENDER=N (N>=1) paints again at every Nth suppressed exchange; N=60 is ~1 repair per
 *   second (25 ms of every 1000 ms, 2.5 % duty) and is a diagnostic, not a default. The cost is
 *   bounded and deliberate; see the RERENDER= test in test_novahold_unicorn.py.
 *
 * = RELEASE (no buf_copy) =
 *   When FRAMES/HOLD runs out we restore the funnel's 4 bytes and return 0, so THIS exchange runs
 *   for real: eglSwapBuffers + the driver submit + `*idxp = new index`. The buffer that comes to
 *   the screen is the firmware's own back buffer, which the GUI task kept drawing into while we
 *   held (the front never changed, so "back" never changed either). That is exactly DISPHOLD's
 *   verified release (reports/frame-hook.md 5.4, 8.1) -- no copy, no sleep, no window in which we
 *   write a buffer the GPU is about to scan. If the GUI was idle during the hold the frame it
 *   brings back is merely old (still the firmware's own picture); the next UI event repaints it.
 *   Copying 1.4 MB at release would be slower than the exchange and could race the GPU, and the
 *   firmware frame we would copy is by definition one we cannot name.
 *
 * = WRITES (RAM only) =
 *   4 bytes at the funnel 0x0480A442, 48 bytes at the loader slot's padding 0x03E9F098, 720x480
 *   pixels of ONE scan-out buffer (the record's front), our own .bss, and up to two card log
 *   writes (a:\NOVAHOLD.LOG, truncate-write, one at install + one at release). No flash, no UPD,
 *   no 0x70, nothing at/above 0x40000000. Power cycle restores everything.
 *
 * = FAIL-CLOSED =
 *   Nothing is patched until the funnel's 4 bytes, its neighbour, its literal, its only caller,
 *   the loader slot word and the 104 B of stub padding all match, and the B.W decodes back to the
 *   stub; after writing, both the stub and the site are read back. The record must name exactly
 *   the measured buffer pair, and the buffer we are about to overwrite must still look like
 *   pixels (2048-sample guard, the same one NOVAUI used on the camera). Any mismatch => not one
 *   byte written (or the site restored) + REFUSE log.
 */
#include "plat_gx9.h"
#include "gfx.h"                 /* upstream renderer API (repo/developer/src/gfx.h)  */
#include "sites.h"               /* every firmware address + its evidence, copied      */
#include "ui.h"                  /* the one static page (ui.c, copied)                 */

/* clean+invalidate, ARM mode (even address): only to drop stale cache lines before READING a
 * buffer the GPU may have rewritten (the INTACT probe). Never in the paint path. */
static void (* const dc_clean_inv)(void *, u32) = (void (*)(void *, u32))FW_DCACHE_CLEAN_INV;

/* ---------------------------------------------------------------------------
 * geometry / card contract
 * ------------------------------------------------------------------------- */
#define BAND_H     48
#define BANDS      (SCR_H / BAND_H)                 /* 480/48 = 10 */
#define MAX_STRIDE 8192u
#define BYTES_PX   4u

/* ONE backslash after "a:" is what the firmware file system expects: every payload that has run
 * on the camera uses `a:\NAME.EXT` (payload_ramdump.c:51, min.c, nvui.c...). The DISPHOLD source
 * has `a:\\HOOKDRAW.CFG` -- two backslashes in the image -- which is why this payload does not
 * reuse that constant verbatim. */
#define CFG_PATH   "a:\\NOVAHOLD.CFG"
#define CFG_ALT    "a:\\HOOKDRAW.CFG"               /* fallback: the L1/L2 card still works */
#define LOG_PATH   "a:\\NOVAHOLD.LOG"

#define DEF_SETTLE_MS 3000u
#define DEF_FRAMES    300u                          /* suppressed exchanges before release */
#define DEF_HOLD_MS   15000u                        /* ... or this many ms, whichever first */
/* The panel's visible plane is 864x480 while NOVA's page is 720x480: measured on hardware
 * (PL0 w=864 h=480 in out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG, and the operator saw the page cover
 * about 80% of the screen).  ui.h:17 records the earlier decision to leave those 144 px alone, which
 * left a fragment of the firmware UI on the right edge.  PANELW=864 fills that strip with the page's
 * own background so the page reads as one surface; PANELW=0 restores the old behaviour. */
#define DEF_PANELW    864u    /* ON: the probe flight (2026-12-06) proved the panel shows the
                              * 864x480 plane 1:1 with no scaling -- the magenta frame at buffer x=864
                              * sits exactly on the screen edge, and filling 0..863 did NOT shrink
                              * anything (flight 4's shrink was a camera state, not the fill). */
#define U_BG_OSD      0x101013FFu   /* RGB(16,16,19) (ui.c:31 U_BG) through g_present's (c<<8)|a */
#define DEF_WAIT_MS   10000u   /* bounded wait for the scan-out record after the settle */
#define POLL_MS       250u
#define DEF_REPAIR     1u                       /* re-compose when the frozen frame is damaged */
#define DEF_RERENDER  0u                            /* 0 = paint once (see the header)     */
#define MAX_FRAMES    6000u
#define MAX_HOLD_MS   60000u
#define MAX_RERENDER  6000u
#define PROBE_N       60u

#define SAMPLES       2048u
#define ALPHA_PCT     90u

#define C_MAGENTA RGB(0xFF, 0x00, 0xFF)

#define V_REFUSE    0u
#define V_HOOKED    1u
#define V_PROBEONLY 2u

/* why codes: 0x1x = the frame/record we were given, 0x2x = the mechanism we were going to install.
 * 0x11-0x15 and 0x21-0x28 are DISPHOLD's (same meaning); 0x16 is NOVAUI's pixel guard. */
#define WHY_SCR     0x11u     /* not one of the two screen entries                     */
#define WHY_REC     0x12u     /* S is not a plausible pointer                          */
#define WHY_GEOM    0x13u     /* w/h/stride/index/buffers inconsistent                 */
#define WHY_PAIR    0x14u     /* the pair is not the measured {0x09DB0800,0x09A2C800}   */
#define WHY_RANGE   0x15u     /* outside the RAM window / would touch 0x40000000       */
#define WHY_PIX     0x16u     /* the front buffer does not look like pixels (guard)     */
#define WHY_FUNNEL  0x21u     /* the funnel, its literal or its neighbour changed      */
#define WHY_SLOT    0x22u     /* the loader slot or the 104 B stub padding is not ours */
#define WHY_SITE    0x23u     /* the hook site's own bytes changed                     */
#define WHY_BLOB    0x24u     /* the embedded stub blob is not the shape we expect     */
#define WHY_ENC     0x25u     /* the B.W could not be encoded / decoded back           */
#define WHY_READBK  0x26u     /* stub read-back mismatch                               */
#define WHY_VERIFY  0x27u     /* site read-back mismatch (original restored)           */
#define WHY_THUMB   0x28u     /* a firmware entry would be called even (ARM state)     */

extern const u8 stub_h_blob[], stub_h_blob_end[];
#define STUB_H_HOOK_OFF   0x24u
#define STUB_H_SITE_OFF   0x28u
#define STUB_H_CONT_OFF   0x2Cu

#define THUMB(fn) (((u32)(void *)(fn)) | 1u)

/* ---------------------------------------------------------------------------
 * state (one copy of what NOVAUI kept in its cfg_t and DISPHOLD in hstate)
 * ------------------------------------------------------------------------- */
typedef struct {
    u32 magic;
    u32 frames;                  /* exchanges routed through the hook            */
    u32 suppressed;              /* exchanges turned into a no-op                */
    u32 skipped;                 /* exchanges the hook let through (bad record)  */
    u32 eglw;                    /* eglWaitClient calls                          */
    u32 rerenders;               /* full page re-renders inside the hook         */
    u32 rr;                      /* suppressions left until the next re-render   */
    u32 intact_n, intact_ok;     /* frozen frame still ours on the sample grid   */
    u32 repairs;                 /* damaged samples re-composed instead of logged */
    u32 cleaned;                 /* previous flight's stub cleaned off the padding */
    u32 waited;                  /* ms spent polling for the scan-out record */
    u32 idxflip;                 /* times the record's front index differed from the latched one */
    u32 hb[BANDS];               /* g_band_hash of each composed band (log)       */
    u32 hb_osd[BANDS];           /* hash of what we actually left in the framebuffer */
    u32 rep_bands;               /* bands re-composed (band-level repair)          */
    u32 t0, done, logged_entry, logged_final;
    u32 patched, orig, stub_len;
    u32 rec, surf, idx, stride, w, h, front, back;
    u32 h_exp, composed, h_band;
    u32 why, verdict;
} hstate;

typedef struct {
    u32 hook, frames, hold_ms, settle_ms, wait_ms, panel_w, probe, draw, intact, pattern, inv, rerender, repair, keys, file;
} cfg_t;

static hstate st;
static cfg_t cfg;
static u32 band_buf[SCR_W * BAND_H];     /* 138,240 B: NOVA's ONE band buffer (fw.c:353) */
static char cfgbuf[512];

/* read-only probe of the resolved display sites (NOVAUI's list; all reads) */
typedef struct { const char *name; u32 addr; } site;
static const site SITES[] = {
    { "SWAP",   0x0480A442u },   /* swap funnel (disp.c:11)                                     */
    { "VISSITE",0x0406C368u },   /* bl -> visibility applier (disp.c:15)                        */
    { "VISFN",  0x0407F9AAu },   /* applier body (disp.c:14)                                    */
    { "LOCKA",  0x0406C278u },   /* lock13 acquire (disp.c:23)                                  */
    { "LOCKR",  0x0406C6D6u },   /* lock13 release (disp.c:24)                                  */
    { "EGLW",   0x047F83AEu },   /* egl_wait_client (disp.c:27)                                 */
    { "PLANE",  0x0405F850u },   /* plane_set_source (disp.c:22)                                */
    { "DCACHE", 0x0432688Cu },   /* dcache_clean (ARM mode)                                     */
    { "UITASK", 0x03F6D5B4u },   /* UI task recv site (native.c:40)                             */
};
#define NSITES ((int)(sizeof SITES / sizeof SITES[0]))

/* ===========================================================================
 * helpers (index loops only: PAYLOAD-RULES 2)
 * ========================================================================= */
static void mem_copy(u8 *d, const u8 *s, u32 n) { u32 i; for (i = 0; i < n; i++) d[i] = s[i]; }
static u32 ro_u32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }

static int enc_bw(u32 at, u32 to, u8 out[4])
{
    /* Thumb-2 B.W T4; identical to hookdraw.c (the encoding the project decodes elsewhere). */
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
    if (imm & (1u << 24)) imm -= (1u << 25);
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

/* 2048-sample guard on the buffer we are about to repaint: OSD word 0xRRGGBBAA, alpha in
 * {0,0xFF} for >= 90 %, not blank, not one constant. Same guard NOVAUI used on the camera. */
static u32 front_looks_like_pixels(u32 base, u32 stride)
{
    u32 extent = (u32)(SCR_H - 1u) * stride + SCR_W * BYTES_PX;
    u32 step = (extent / SAMPLES) & ~3u;
    u32 first, i, alpha_ok = 0, zero = 0, ones = 0, uniform = 0;
    if (step == 0u) step = 4u;
    first = p_peek32(base);
    for (i = 0; i < SAMPLES; i++) {
        u32 v = p_peek32(base + i * step);
        u32 alpha = v & 0xFFu;
        if (alpha == 0u || alpha == 0xFFu) alpha_ok++;
        if (v == 0u) zero++;
        if (v == 0xFFFFFFFFu) ones++;
        if (v == first) uniform++;
    }
    if (zero == SAMPLES || ones == SAMPLES) return WHY_PIX;
    if (alpha_ok * 100u < SAMPLES * ALPHA_PCT) return WHY_PIX;
    if (uniform == SAMPLES) return WHY_PIX;
    return 0;
}

/* ===========================================================================
 * 8x8 fingerprint of the frozen frame (band 0), so "is it still ours?" is a
 * measurement, not a hope (DISPHOLD's INTACT).
 * ========================================================================= */
#define SURV_ROWS 8
#define SURV_COLS 8
static const u16 surv_row[SURV_ROWS] = { 0, 6, 12, 18, 24, 30, 36, 42 };
static const u16 surv_col[SURV_COLS] = { 0, 90, 180, 270, 360, 450, 540, 630 };


/* the old sparse sampler was replaced by hash_fb_band(): band-by-band hashing tells us WHICH band
 * the firmware touched, so repair only re-composes that band instead of the whole page. */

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

/* ===========================================================================
 * the frozen frame: NOVA's page, band by band, exactly how fw.c:render() drives gfx.c
 * ========================================================================= */
static void scene(void)
{
    if (cfg.pattern == 1u) {                       /* diagnostic: "is this buffer ours?" */
        g_fill(0, 0, SCR_W, SCR_H, C_MAGENTA);
        return;
    }
    ui_draw_page();                               /* the real Interface page (ui.c)      */
}

/* Hash of the band AS IT SITS IN THE FRAMEBUFFER (OSD words, plus our background fill past SCR_W).
 * Hashing the stored bytes instead of predicting g_present's conversion keeps repair exact: we compare
 * like with like, and any write by someone else -- OSD overlay or a different plane -- changes it. */
static u32 hash_fb_band(u32 base, u32 stride, u32 band)
{
    u32 y, x, h = 0x811C9DC5u;
    /* The firmware/GPU may have written these lines: drop stale CPU lines before reading, exactly as
     * upstream's buf_copy() does with DC_CLEAN_INV.  Without this the "is our frame intact?" answer can
     * be a stale-cache artefact instead of the truth. */
    plat_dcache_clean_inv((void *)(base + band * BAND_H * stride), BAND_H * stride);
    for (y = 0; y < BAND_H; y++) {
        const u32 *row = (const u32 *)(base + (band * BAND_H + y) * stride);
        for (x = 0; x < cfg.panel_w; x++) h = (h ^ row[x]) * 0x01000193u + (h >> 15);
    }
    return h;
}

/* Compose and present ONE band, then remember what its bytes look like.  Band-level repair exists
 * because the damage we measured on hardware (intact=28/29) is small: re-composing the whole page
 * costs ~10x more than re-composing the band that was touched, so we can afford to sample more often. */
static u32 compose_band(u32 base, u32 stride, u32 band)
{
    u32 y0 = band * BAND_H, span;
    g_band(band_buf, (int)y0, BAND_H);
    scene();
    st.hb[band] = g_band_hash();              /* NOVA's own per-band FNV */
    if (band == 0) { st.h_band = st.hb[0]; hash_band0(); }
    g_present((u32 *)base, 0, (int)stride, 0);
        /* the page is SCR_W wide, the plane wider: fill the remaining columns with the page
         * background so the right edge is ours rather than a stale firmware fragment */
        if (cfg.panel_w > SCR_W) {
            for (u32 y = 0; y < BAND_H; y++) {
                u32 *row = (u32 *)(base + (y0 + y) * stride);
                for (u32 x = SCR_W; x < cfg.panel_w; x++) row[x] = U_BG_OSD;
            }
        }
    span = (u32)(BAND_H - 1) * stride + (cfg.panel_w > SCR_W ? cfg.panel_w : SCR_W) * BYTES_PX;
    span = (span + 31u) & ~31u;
    plat_flush((void *)(base + y0 * stride), span);
    st.hb_osd[band] = hash_fb_band(base, stride, band);
    return st.hb_osd[band];
}

static u32 compose(u32 base, u32 stride)
{
    u32 band, h0 = 0;
    for (band = 0; band < BANDS; band++)
        if (compose_band(base, stride, band) && band == 0) h0 = st.hb[0];
    return h0;
}

/* ===========================================================================
 * the hook: suppress the exchange, or let it happen
 * ========================================================================= */
static void log_entry(void);
static void log_final(void);

/* give the borrowed padding back exactly as we found it: after a failure that happened AFTER the
 * stub was copied in, a second run without a power cycle must see 0xFF again (install asserts it). */
/* Does the padding still hold OUR stub from a previous flight?
 * Never wipe on release: the hook executes THROUGH those bytes.  Clean the leftover on the NEXT
 * install instead, and only when the padding is verifiably our own blob -- the same fix that
 * reports/hw-flight-2.md records for DISPHOLD, where the camera's power-off was measured to leave
 * this RAM in place and the following flight was refused with WHY_SLOT. */
static int slot_is_our_stub(void)
{
    const u8 *blob = stub_h_blob;
    u32 blen = (u32)(stub_h_blob_end - stub_h_blob);
    u32 i;
    for (i = 0; i < blen; i++) {
        if (i >= (u32)STUB_H_HOOK_OFF && i < (u32)STUB_H_HOOK_OFF + 4u) continue;
        if (p_peek8(STUB_SLOT + i) != blob[i]) return 0;
    }
    for (; i < STUB_SLOT_LEN; i++) if (p_peek8(STUB_SLOT + i) != STUB_SLOT_FILL) return 0;
    return 1;
}

static void wipe_stub(void)
{
    u32 i;
    for (i = 0; i < STUB_SLOT_LEN; i++) p_poke8(STUB_SLOT + i, STUB_SLOT_FILL);
    dcache_clean((void *)STUB_SLOT, STUB_SLOT_LEN);
    icache_invalidate_all();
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
 * Bounded work: record reads + *idxp write + one eglWaitClient + optional fingerprint sample.
 * No file I/O except the single final log, no sleeping, no allocation, and (unless the operator
 * asked for RERENDER=N) no pixel writes. */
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
    if (st.frames == 1u) {                                  /* first call: latch identity */
        st.rec = r.rec; st.surf = r.surf; st.w = r.w; st.h = r.h;
    }
    /* The whole point of freezing is that this index never moves: the firmware believes it swapped,
     * but *idxp is written back with the same value.  Count any deviation instead of silently
     * overwriting it -- that makes "did the freeze hold?" a number in the card log rather than an
     * inference from the last frame's value.  (st.frames == 1 latches it, so the first call is not a
     * flip.) */
    if (st.frames > 1u && r.idx != st.idx) st.idxflip++;
    st.idx = r.idx; st.stride = r.stride; st.front = r.front; st.back = r.back;

    /* release: budget exhausted -> restore the funnel and let THIS exchange happen for real */
    if (st.frames > cfg.frames || (cfg.hold_ms && (p_ticks() - st.t0) >= cfg.hold_ms)) {
        unhook();
        log_final();
        return 0u;
    }

    /* is the frozen frame still ours? (8 cache-line drops + 64 reads, every 8th exchange) */
    if (cfg.intact && st.composed && (st.frames & 7u) == 0u) {
        u32 b, bad = 0;
        st.intact_n++;
        for (b = 0; b < BANDS; b++) {
            if (hash_fb_band(r.front, r.stride, b) == st.hb_osd[b]) continue;
            bad++;
            if (cfg.repair) compose_band(r.front, r.stride, b);   /* only the band that was touched */
        }
        st.rep_bands += bad;
        /* Someone else wrote into the frame we froze (the firmware's OSD/UI task, or a plane that is
         * not ours).  REPAIR=1 re-composes ONLY the bands that changed, on the sample tick -- cheaper
         * than the whole page, so the corruption is on screen for less time.
         * intact_ok still counts only the samples found wholly intact, so the log keeps telling the
         * truth about how often the frame is violated; rep_bands says how wide the damage was. */
        if (!bad) st.intact_ok++;
        else if (cfg.repair) st.repairs++;
    }

    /* optional repair (RERENDER=N): re-paint the same page every Nth suppressed exchange.
     * A countdown instead of `suppressed % N`: a runtime modulo pulls in __aeabi_uidivmod. */
    if (cfg.rerender && st.composed) {
        st.rr--;
        if (st.rr == 0u) {
            st.h_exp = compose(r.front, r.stride);
            st.rerenders++;
            st.rr = cfg.rerender;
        }
    }

    *idxp = (u32)r.idx;                                     /* "the exchange happened": same index */
    ((u32 (*)(void))(EGL_WAIT_CLIENT | 1u))();                /* drain the GPU queue (Thumb bit, rule 9) */
    st.eglw++;
    st.suppressed++;
    return 1u;
}

/* ===========================================================================
 * read-only mechanism probe (before anything is patched)
 * ========================================================================= */
typedef struct {
    u32 n, flips, dAB, pl_ok, init_idx;
    u32 pl_out[4], pl_sel[4], pl_addr[4], pl_sq[4], pl_w[4], pl_h[4];
    u32 site_w[NSITES * 2];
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
    for (i = 0; i < NSITES; i++) {
        pr.site_w[2 * i] = p_peek32(SITES[i].addr);
        pr.site_w[2 * i + 1] = p_peek32(SITES[i].addr + 4u);
    }
    pr.pl_ok = 1u;
    for (k = 0; k < PROBE_N; k++) {                          /* present rate, index only */
        u32 idx = p_peek16(r->rec + 0x0Eu);
        if (idx != pr.init_idx) { pr.flips++; pr.init_idx = idx; }
        pr.n++;
        dly_tsk(16);
    }
}

/* ===========================================================================
 * install (fail-closed, in the order the checks have to happen) -- DISPHOLD's ladder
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

    /* (c0) a previous flight may have left OUR stub here (the camera's power-off does not clear this
     *      RAM).  Clean it up, but only when it is verifiably our own bytes. */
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
        wipe_stub();                       /* the site is back; the inert stub must not block a retry */
        return WHY_VERIFY;
    }
    return 0;
}

/* ===========================================================================
 * logging (two truncate-writes max: one from entry, one from the release;
 * PAYLOAD-RULES 8 -- each write replaces the old content)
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
    static char log[2300];
    sbuf s;
    u32 len, i;
    if (final) { if (st.logged_final) return; st.logged_final = 1u; }
    else { if (st.logged_entry) return; st.logged_entry = 1u; }

    s.p = log; s.n = (u32)sizeof log - 1u;
    sb_s(&s, "NOVA-GX9 NOVAHOLD v1 gxld=0x"); sb_x8(&s, p_peek32(0x00A13000u + 4u));
    sb_s(&s, " when="); sb_s(&s, final ? "final" : "install");
    sb_s(&s, " verdict=");
    if (st.verdict == V_HOOKED) { sb_s(&s, st.done ? "HOOKED-THEN-RELEASED" : "HOOKED"); }
    else if (st.verdict == V_PROBEONLY) { sb_s(&s, "PROBEONLY"); }
    else { sb_s(&s, "REFUSE"); }
    sb_s(&s, " why=0x"); sb_x8(&s, st.why);
    sb_s(&s, " cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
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
    sb_s(&s, " mfb=0x"); sb_x8(&s, MEASURED_FB[0]); sb_s(&s, "/0x"); sb_x8(&s, MEASURED_FB[1]);

    sb_s(&s, "\nframes="); sb_d(&s, st.frames);
    sb_s(&s, " suppressed="); sb_d(&s, st.suppressed);
    sb_s(&s, " passed="); sb_d(&s, st.frames - st.suppressed);
    sb_s(&s, " skip="); sb_d(&s, st.skipped);
    sb_s(&s, " eglw="); sb_d(&s, st.eglw);
    sb_s(&s, " rerenders="); sb_d(&s, st.rerenders);
    sb_s(&s, " intact="); sb_d(&s, st.intact_ok); sb_s(&s, "/"); sb_d(&s, st.intact_n);
    sb_s(&s, " repairs="); sb_d(&s, st.repairs);
    sb_s(&s, " rep_bands="); sb_d(&s, st.rep_bands);
    sb_s(&s, " composed="); sb_d(&s, st.composed);
    sb_s(&s, " panelw="); sb_d(&s, cfg.panel_w);
    sb_s(&s, " waited="); sb_d(&s, st.waited);
    sb_s(&s, " held_ms="); sb_d(&s, (st.t0 ? (p_ticks() - st.t0) : 0u));
    sb_s(&s, " band0=0x"); sb_x8(&s, st.h_band);

    sb_s(&s, "\nui="); sb_s(&s, ui_title());
    sb_s(&s, " rows="); sb_d(&s, (u32)ui_row_count());
    sb_s(&s, " sel="); sb_d(&s, (u32)ui_selected_row());
    sb_s(&s, " tw="); sb_d(&s, ui_text_width_sum());

    sb_s(&s, "\nbands="); sb_d(&s, BANDS);
    for (i = 0; i < BANDS; i++) { sb_s(&s, " h"); sb_d(&s, i); sb_s(&s, "="); sb_x8(&s, st.hb[i]); }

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
        for (i = 0; i < (u32)NSITES; i++) {
            sb_s(&s, "\nP "); sb_s(&s, SITES[i].name);
            sb_s(&s, "=0x"); sb_x8(&s, pr.site_w[2 * i]);
            sb_s(&s, ",0x"); sb_x8(&s, pr.site_w[2 * i + 1]);
        }
    }
    sb_s(&s, "\n");
    len = (u32)((sizeof log - 1u) - s.n);
    if (p_file_write(LOG_PATH, log, len) < 0) return;         /* swallow: PAYLOAD-RULES 5 */
}
static void log_entry(void) { log_emit(0u); }
static void log_final(void) { log_emit(1u); }

/* ===========================================================================
 * card config (8.3 name; '#' starts a comment; keys are case-insensitive)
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
    cfg.settle_ms = DEF_SETTLE_MS; cfg.panel_w = DEF_PANELW; cfg.wait_ms = DEF_WAIT_MS; cfg.probe = 1u; cfg.draw = 1u; cfg.intact = 1u;
    cfg.pattern = 0u; cfg.inv = 1u; cfg.rerender = DEF_RERENDER; cfg.repair = DEF_REPAIR; cfg.keys = 0u; cfg.file = 0u;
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

static int cfg_parse(int n)
{
    u32 i, k;
    int got = 0;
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
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.hook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "FRAMES")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, MAX_FRAMES, &cfg.frames)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.hold_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.settle_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "WAIT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.wait_ms)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PANELW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 2048u, &cfg.panel_w)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "DRAW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.draw)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INTACT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.intact)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PATTERN")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.pattern)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INV")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.inv)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "REPAIR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.repair)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "RERENDER")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_RERENDER, &cfg.rerender)) { cfg.keys++; got = 1; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return got;
}

static void cfg_load(void)
{
    int n;
    cfg_default();
    n = p_file_read(CFG_PATH, cfgbuf, (u32)sizeof cfgbuf - 1u);
    if (n > 0) { cfg.file = 1u; cfg_parse(n); return; }
    n = p_file_read(CFG_ALT, cfgbuf, (u32)sizeof cfgbuf - 1u);
    if (n > 0) { cfg.file = 2u; cfg_parse(n); }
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
    u32 why, iw, pix;
    rec_t r;
    (void)status;
    init_mem();
    st.magic = 0x4E564844u;                                  /* "NVHD" */
    cfg_load();
    dly_tsk(cfg.settle_ms);                                  /* let the firmware bring UI/scan-out up */

    /* The payload runs from the card-mount callback, which is not ordered against display init, so
     * the scan-out record may not exist yet when the settle expires.  Poll for it instead of
     * refusing on the first look: a wasted flight costs minutes, this costs a few hundred ms.
     * Bounded by WAIT (default 10 s); the total is logged as waited=. */
    { u32 w = 0;
      while ((why = rec_load(RO_SCR_LCD, &r)) != 0 && w < cfg.wait_ms) { dly_tsk(POLL_MS); w += POLL_MS; }
      st.waited = w; }

    /* 1) the frame we are going to freeze (read-only) */
    if (why) {
        st.why = why; st.rec = r.rec;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
    st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;

    /* 2) read-only probe: present rate, A/B difference, plane slots, the nine sites */
    if (cfg.probe) probe_run(&r);

    if (!cfg.hook) {                                          /* read-only flight (no patch, no paint) */
        st.verdict = V_PROBEONLY;
        log_entry();
        return (int)V_PROBEONLY;
    }

    /* 3) arm the suppression BEFORE painting (see the header: order matters).
     *    t0 is taken BEFORE the patch: between the funnel's last store and the next line,
     *    another task may already be in hook_swap; with t0 == 0 that call would read
     *    `ticks - 0 >= HOLD` and release immediately. */
    st.t0 = p_ticks();
    iw = install();
    if (iw) {
        st.why = iw;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.rr = cfg.rerender;
    st.verdict = V_HOOKED;                                    /* any concurrent release log is right */

    /* 4) the record may have changed while we settled/probed/armed: re-read it now that the
     *    exchange is frozen, so the buffer we paint is the buffer being scanned. */
    if (!st.done) {
        why = rec_load(RO_SCR_LCD, &r);
        if (why) {
            unhook();                                         /* fail closed: give the site back */
            wipe_stub();
            st.why = why;
            st.verdict = V_REFUSE;
            log_entry();
            return (int)V_REFUSE;
        }
        st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
        st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;

        /* 5) paint the frozen frame once (unless the operator asked for DRAW=0) */
        if (cfg.draw) {
            pix = front_looks_like_pixels(r.front, r.stride);
            if (pix) {
                unhook();
                wipe_stub();
                st.why = pix;
                st.verdict = V_REFUSE;
                log_entry();
                return (int)V_REFUSE;
            }
            st.h_exp = compose(r.front, r.stride);
            st.composed = 1u;
        }
    }

    if (!st.done) log_entry();                                /* keep a release log if we lost the race */
    return (int)V_HOOKED;
}
