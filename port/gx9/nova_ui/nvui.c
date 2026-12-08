/* nvui.c -- NOVA's own display path on the GX9, now drawing a real menu page instead of test
 * patterns: the unchanged upstream renderer + the unchanged upstream font tables.
 *
 * WHAT IS PORTED, AND FROM WHERE (repo/developer/src/, unchanged)
 *   gfx.c      : gfx.c is compiled UNCHANGED (0 firmware addresses, 0 platform calls). The frame is
 *                produced with its own primitives exactly like NOVA's menu does it:
 *                  g_band(band, y0, 48)        gfx.c:13   -- point the renderer at one 720x48 band
 *                  g_fill/g_rrect/g_rframe     gfx.c:45/108/109
 *                  g_textb/g_textb_c/_r/_fit  gfx.c:182-226 -- 4-bit RLE glyphs + kerning
 *                  g_band_hash()               gfx.c:361  -- FNV-1a over the band, our frame fingerprint
 *                  g_present(o0, o1, stride, 0) gfx.c:362 -- 0xAARRGGBB -> the camera's 0xRRGGBBAA word
 *   assets.c   : compiled UNCHANGED; only the five fonts this page uses survive --gc-sections
 *                (F_XS, F_SM, F_ROW, F_MDB, F_LG) plus their 134,272 B 4-bit RLE glyph blob.
 *   ui.c       : NEW here -- one static NOVA page (top bar, 3 rows, highlight, preview card, hints)
 *                built from menu.c's layout/theme numbers and pages.c's "Overlays" rows. See ui.c.
 *   ui_i18n.c  : NEW here -- the two entry points gfx.c calls, English only: tr() identity and
 *                i18n_glyph() = 0. That is byte-for-byte i18n.c's behaviour with no NOVALANG.BIN
 *                (i18n.c:41 `if (!nents) return en`, i18n.c:57 packs are empty -> 0). Compiling the
 *                real i18n.c would drag in feat.h/natmenu.h and their firmware words for nothing.
 *   fw.c       : the render()/osd_flush() glue (fw.c:354-391) is re-expressed here in ~60 lines:
 *                one frame = SCR_H/BAND_H bands; after g_present() the CPU must dcache_clean() every
 *                row it wrote (fw.c:370) or the display DMA may read stale cache lines.
 *   disp.c     : NOT ported (14 firmware words, 9 of them RAM/REFUSE). This payload uses NOVA's
 *                *fallback* present path ("路 B", fw.c:381-391): write the scan-out buffer directly.
 *                The takeover path ("路 A") needs SCR_LCD -> surface record -> front buffer, and
 *                GX9 has no resolved equivalent of either (reports/nova-display-port.md 4).
 *
 * THE FRAMEBUFFER ADDRESS: MEASURED ON THE CAMERA, STILL FAIL-CLOSED
 *   The two GX9 scan-out buffers are not candidates any more:
 *     T137 (done)  a payload wrote 0x09DB0800 / 0x09A2C800 and the operator saw our own checkerboard;
 *     T138 (done)  out/GX9LDR_NOVADRAW.BIN ran on the camera with osd0=0x09A2C800 osd1=0x09DB0800
 *                  stride=5120 -> verdict=PRESENT wrote=1 passes=140 samples=2048 alpha_ok=1973,
 *                  and the screen showed the NOVA frame;
 *     reports/HANDOVER-2026-12-06.md 2 lists both under "key addresses (real-hardware measured)".
 *   (reports/nova-display-port.md 197 still says "not confirmed on hardware"; that text predates the
 *    camera run and is superseded by T137/T138 + HANDOVER 2.)
 *   They are this payload's defaults (OSD0_DEFAULT/OSD1_DEFAULT below), and the card file can still
 *   override them:
 *
 *     a:\NVADDR.TXT        (ASCII, one key=value per line, '#' starts a comment; same file as NVADRAW)
 *       OSD0=0x09A2C800    override the measured scan-out buffer, or OSD0=NONE = zero-write pass,
 *       OSD0=AUTO          or OSD0=AUTO: read the screen record for the buffer shown right now
 *       OSD1=0x09DB0800    optional second buffer (default 0x09DB0800; an explicit OSD0= turns the
 *                          default OSD1 off unless the file names one)
 *       STRIDE=5120        optional bytes per buffer row (default 5120 = 1280 px x 4, the GX80 value)
 *       HOLD=4000          optional ms to keep repainting (default 4000, hard cap NV_MAX_PASSES)
 *       PROBE=1            optional: read the resolved GX9 display sites to a:\NUIVIEW.LOG (read-only)
 *
 *   Before a single OSD byte is written, OSD0 is validated read-only (2048 samples): alpha byte in
 *   {0x00,0xFF} for >=90 %, not all-zero/all-ones, not uniform; if OSD1 is given it must also look
 *   like pixels and agree with OSD0 to within 1 % (the GX80 double-buffer picture property).
 *   Any failure => verdict=REFUSE, zero OSD bytes written. That guard is the same one min.c uses
 *   (port/gx9/nova_min/min.c), and it is re-tested in unicorn (test_nvdraw_unicorn.py).
 *
 * Contract (unchanged): card file a:\GX9LDR.BIN, "GXLD" + size at +4, code at 0x00A13008, Thumb,
 * r0 = loader_status (0x03E9F100). Entry returns to the loader. Writes: card log + (optionally) the
 * two OSD buffers. No flash, no code patch, no 0x70, nothing at/above 0x40000000.
 */
#include "plat_gx9.h"
#include "gfx.h"                       /* repo/developer/src/gfx.h -- NOVA's renderer API */
#include "ui.h"                        /* this payload's one page (ui.c) */

/* ---------------------------------------------------------------------------
 * geometry: NOVA's design raster, NOT a GX9 measurement
 * ------------------------------------------------------------------------- */
#define BAND_H      48
#define BANDS       (SCR_H / BAND_H)                  /* 480 / 48 = 10 */
#define DEF_STRIDE  5120u                             /* 1280 px * 4: GX80 OSD_STRIDE (disp.c:31) */
#define MAX_STRIDE  8192u
#define FRAME_MAX   0x384000u                         /* 1280x720x4, the GX80 buffer size */

#define NV_PAYLOAD_BASE 0x00A13000u                   /* out/gx9_memplan.json layout.payload_base */
#define CFG_PATH    "a:\\NVADDR.TXT"
#define LOG_PATH    "a:\\NUIVIEW.LOG"

#define DEF_SETTLE_MS 3000u                           /* let the firmware bring UI/scan-out up */
#define DEF_HOLD_MS   4000u
#define FRAME_MS      33u
#define MAX_PASSES    600u

#define SAMPLES       2048u
#define ALPHA_PCT     90u
#define DIFF_PERMILLE 10u

/* ---------------------------------------------------------------------------
 * resolved GX9 display sites this payload can READ (never patched)
 * GX80 address -> GX9 address: out/gx9_port/gx9_addrmap_final.tsv, reports/nova-minimal.md 3.2
 * ------------------------------------------------------------------------- */
typedef struct { const char *name; u32 addr; } site;
static const site SITES[] = {
    { "SWAP",   0x0480A442u },   /* GX80 0x964408  swap funnel (postboot1, high)          disp.c:11 */
    { "VISSITE",0x0406C368u },   /* GX80 0x2b583c  bl -> visibility applier (high)        disp.c:15 */
    { "VISFN",  0x0407F9AAu },   /* GX80 0x1b83a2  applier body (high, map)              disp.c:14 */
    { "LOCKA",  0x0406C278u },   /* GX80 0x2b5781  lock13 acquire (high)                 disp.c:23 */
    { "LOCKR",  0x0406C6D6u },   /* GX80 0x2b5b21  lock13 release (high)                 disp.c:24 */
    { "EGLW",   0x047F83AEu },   /* GX80 0x98b31e  egl_wait_client (gx9.h)               disp.c:27 */
    { "PLANE",  0x0405F850u },   /* GX80 0x0d027a  plane_set_source (high, map)           disp.c:22 */
    { "DCACHE", 0x0432688Cu },   /* GX80 0x43413c  dcache_clean, ARM mode (high)          disp.c:28 */
    { "UITASK", 0x03F6D5B4u },   /* GX80 0x0a355c  UI task recv site (high)               native.c:40 */
};
#define NSITES ((int)(sizeof SITES / sizeof SITES[0]))

/* ---------------------------------------------------------------------------
 * card configuration
 * ------------------------------------------------------------------------- */
typedef struct {
    u32 have_osd0, osd0;
    u32 have_osd1, osd1;
    u32 stride;
    u32 hold_ms;
    u32 settle_ms;
    u32 probe;
    u32 auto_plane;                 /* OSD0=AUTO: read the firmware's own Gfx-plane table */
    u32 keys;                       /* how many keys were understood */
} cfg_t;

/* ---------------------------------------------------------------------------
 * the firmware's own memoized Gfx-plane configuration (read-only)
 * address evidence: reports/plane-present.md 2.5 -- the real GX9 function 0x0405F850 loads the
 * literal 0x0405FAB8 (= 0x05F8D7D0) and memcpy()s its 0x44-byte config to slot 0 (+0xC0);
 * executing that function body in unicorn showed the write landing at 0x05F8D890.
 * Field meaning in the same place: +0x04 out, +0x08 sel (6 = graphics plane), +0x0C source
 * address (bit 28 = bus handle), +0x14 stride in 64-byte units, +0x18 hSize, +0x1C vSize.
 * This is the GX9 stand-in for NOVA's SHADOW_D (disp.c:35, "register shadow: UI-plane source
 * address"): NOVA reads it to learn where the scan-out points; on the GX9 the same knowledge
 * lives in the firmware's plane table.  Nothing is written here except the pixels themselves,
 * and only after every field AND the pixels at that address validate.
 * ------------------------------------------------------------------------- */
#define PLANE_TAB   0x05F8D890u

#define WHY_ALIGN 1u
#define WHY_RANGE 2u
#define WHY_GEOM  3u
#define WHY_BLANK 4u
#define WHY_DIFF  5u
#define WHY_TAB   6u

/* ---------------------------------------------------------------------------
 * GX9 screen table + surface record (reports/surface-hunt.md 2.1/2.2, 2026-12-06)
 *   SCR_LCD  0x07F98248   (+0x2C -> surface record; SCR_TV at +0x38 = 0x07F98280)
 *   record   +0x08 u16 width  +0x0A u16 height  +0x0C u16 stride
 *            +0x0E u16 front index  +0x10 u32 buffer A  +0x14 u32 buffer B
 *                        (bit 28 of A/B = bus handle, mask it like disp.c:108 does)
 * This is exactly NOVA's rec_of()/front_of() (disp.c:104-114) and fw.c:359 osd_front(),
 * transcribed onto the GX9 record layout -- i.e. the *faithful* path A address source,
 * without installing any hook.  Candidates, not map rows: every field is re-checked here
 * (w/h/stride/index/alignment) and the pixels are validated before one byte is written.
 * ------------------------------------------------------------------------- */
#define SCR_LCD     0x07F98248u
#define SCR_REC     (SCR_LCD + 0x2Cu)

typedef struct { u32 rec, front, back, stride, w, h, idx, why; } rec_t;

static u32 rec_front(rec_t *r)
{
    u32 s = p_peek32(SCR_REC);
    r->rec = s; r->why = 0;
    r->front = 0; r->back = 0; r->stride = 0; r->w = 0; r->h = 0; r->idx = 0;
    if (s < 0x04000000u || s >= 0x40000000u || (s & 3u)) return (r->why = WHY_TAB);
    r->w = p_peek16(s + 0x08u);
    r->h = p_peek16(s + 0x0Au);
    r->stride = p_peek16(s + 0x0Cu);
    r->idx = p_peek16(s + 0x0Eu);
    u32 a = p_peek32(s + 0x10u), b = p_peek32(s + 0x14u);
    if (r->w < SCR_W || r->w > 2048u) return (r->why = WHY_TAB);
    if (r->h < SCR_H || r->h > 1200u) return (r->why = WHY_TAB);
    if (r->stride != r->w * 4u || r->stride < SCR_W * 4u) return (r->why = WHY_TAB);
    if (r->idx > 1u) return (r->why = WHY_TAB);
    if ((a & 3u) || (b & 3u) || a == b) return (r->why = WHY_GEOM);
    r->front = ((r->idx == 1u) ? a : b) & ~0x10000000u;   /* disp.c:114 front_of() */
    r->back  = ((r->idx == 1u) ? b : a) & ~0x10000000u;
    if (r->front < 0x04000000u || r->back < 0x04000000u) return (r->why = WHY_TAB);
    return 0;
}

static char cfgbuf[512];

static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

/* case-insensitive compare of a key at s[i..] against k, returns length matched or 0 */
static u32 key_match(const char *s, u32 i, const char *k)
{
    u32 n = 0;
    while (k[n]) {
        if (c_upper((unsigned char)s[i + n]) != k[n]) return 0;
        n++;
    }
    return n;
}

static u32 parse_u32(const char *s, u32 i, int *ok)
{
    u32 v = 0, any = 0, hex = 0;
    while (s[i] == ' ' || s[i] == '\t') i++;
    if (s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X')) { hex = 1; i += 2; }
    for (;;) {
        int c = (unsigned char)s[i], d = -1;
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

/* The two buffers, measured on the GX9 (T137/T138, HANDOVER-2026-12-06 2). Fail-closed anyway:
 * validate() samples both before any write, and a:\NVADDR.TXT can override or disable them. */
#define OSD0_DEFAULT 0x09A2C800u
#define OSD1_DEFAULT 0x09DB0800u

static void cfg_default(cfg_t *c)
{
    c->have_osd0 = 1; c->osd0 = OSD0_DEFAULT;
    c->have_osd1 = 1; c->osd1 = OSD1_DEFAULT;
    c->stride = DEF_STRIDE; c->hold_ms = DEF_HOLD_MS; c->settle_ms = DEF_SETTLE_MS;
    c->probe = 0; c->auto_plane = 0; c->keys = 0;
}

/* 1 = file was read (keys may still be 0), 0 = no config file / unreadable */
static int cfg_load(cfg_t *c)
{
    cfg_default(c);
    int n = p_file_read(CFG_PATH, cfgbuf, (u32)sizeof cfgbuf - 1u);
    if (n <= 0) return 0;
    cfgbuf[n] = 0;
    u32 i = 0;
    while (cfgbuf[i]) {
        while (cfgbuf[i] == ' ' || cfgbuf[i] == '\t') i++;
        if (cfgbuf[i] == '#' || cfgbuf[i] == '\r' || cfgbuf[i] == '\n' || cfgbuf[i] == 0) {
            while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
            if (cfgbuf[i]) i++;
            continue;
        }
        u32 k;
        int ok = 0;
        if ((k = key_match(cfgbuf, i, "OSD0")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            while (cfgbuf[j] == ' ') j++;
            if (key_match(cfgbuf, j, "NONE") != 0) { c->have_osd0 = 0; c->have_osd1 = 0; c->keys++; }
            else if (key_match(cfgbuf, j, "AUTO") != 0) { c->auto_plane = 1; c->have_osd0 = 1; c->have_osd1 = 0; c->keys++; }
            else {
                u32 v = parse_u32(cfgbuf, j, &ok);
                /* an explicit address is not the measured pair: write it alone unless OSD1= follows */
                if (ok) { c->osd0 = v; c->have_osd0 = 1; c->have_osd1 = 0; c->keys++; }
            }
        } else if ((k = key_match(cfgbuf, i, "OSD1")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            u32 v = parse_u32(cfgbuf, j, &ok);
            if (ok) { c->osd1 = v; c->have_osd1 = 1; c->keys++; }
        } else if ((k = key_match(cfgbuf, i, "STRIDE")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            u32 v = parse_u32(cfgbuf, j, &ok);
            if (ok && v >= SCR_W * 4u && v <= MAX_STRIDE && (v & 3u) == 0u) { c->stride = v; c->keys++; }
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            u32 v = parse_u32(cfgbuf, j, &ok);
            if (ok && v <= 60000u) { c->hold_ms = v; c->keys++; }
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            u32 v = parse_u32(cfgbuf, j, &ok);
            if (ok && v <= 60000u) { c->settle_ms = v; c->keys++; }
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0 && (cfgbuf[i + k] == '=' || cfgbuf[i + k] == ' ')) {
            u32 j = i + k; while (cfgbuf[j] == ' ') j++; if (cfgbuf[j] == '=') j++;
            u32 v = parse_u32(cfgbuf, j, &ok);
            if (ok) { c->probe = v ? 1u : 0u; c->keys++; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return 1;
}

/* ---------------------------------------------------------------------------
 * renderer: one band of one frame, exactly the way fw.c:render() drives gfx.c
 * ------------------------------------------------------------------------- */
static u32 band_buf[SCR_W * BAND_H];                  /* 138,240 B: NOVA's band buffer (fw.c:353) */

static void scene(void)                                /* absolute coordinates; gfx clips to the band */
{
    /* one static NOVA menu page: ui.c draws it with the upstream gfx.c primitives only
     * (g_fill / g_rrect / g_rframe / g_textb* / g_icon) and the upstream fonts in assets.c.
     * There is no menu state, no input, no cfg: the page is a fixed demonstration. */
    ui_draw_page();
}

static void render_band(u32 y0)
{
    g_band(band_buf, (int)y0, BAND_H);
    scene();
}

/* present one band: NOVA's g_present() + fw.c:370 osd_flush() */
static void present_band(u32 osd0, u32 osd1, u32 stride, u32 y0)
{
    g_present((u32 *)osd0, osd1 ? (u32 *)osd1 : 0, (int)stride, 0);
    u32 span = (u32)(BAND_H - 1) * stride + SCR_W * 4u;
    span = (span + 31u) & ~31u;                        /* dcache_clean: keep whole cache lines */
    plat_flush((void *)(osd0 + y0 * stride), span);
    if (osd1) plat_flush((void *)(osd1 + y0 * stride), span);
}

/* ---------------------------------------------------------------------------
 * read-only validation of a candidate scan-out buffer
 * ------------------------------------------------------------------------- */
typedef struct { u32 samples, alpha_ok, zero, ones, uniform, diff; } probe_t;

static u32 buf_looks_like_pixels(u32 base, u32 stride, probe_t *p)
{
    u32 extent = (u32)(SCR_H - 1) * stride + SCR_W * 4u;
    u32 step = (extent / SAMPLES) & ~3u;
    if (step == 0u) step = 4u;
    u32 first = p_peek32(base);
    p->samples = SAMPLES; p->alpha_ok = 0; p->zero = 0; p->ones = 0; p->uniform = 0;
    for (u32 i = 0; i < SAMPLES; i++) {
        u32 a = p_peek32(base + i * step);
        u32 alpha = a & 0xFFu;                        /* OSD word 0xRRGGBBAA */
        if (alpha == 0u || alpha == 0xFFu) p->alpha_ok++;
        if (a == 0u) p->zero++;
        if (a == 0xFFFFFFFFu) p->ones++;
        if (a == first) p->uniform++;
    }
    if (p->zero == SAMPLES || p->ones == SAMPLES) return 4u;                 /* blank */
    if (p->alpha_ok * 100u < SAMPLES * ALPHA_PCT) return 4u;                 /* not pixel-like */
    if (p->uniform == SAMPLES) return 4u;                                    /* one constant */
    return 0;
}

/* Read the firmware's Gfx-plane table and accept it only if every field is self-consistent and
 * the pixels at the address it names look like an OSD surface. Nothing is written here. */
typedef struct { u32 out, sel, addr, sq, hs, vs, stride, why; } tab_t;

static u32 plane_auto(tab_t *t)
{
    t->out = p_peek32(PLANE_TAB + 0x04u);
    t->sel = p_peek32(PLANE_TAB + 0x08u);
    t->addr = p_peek32(PLANE_TAB + 0x0Cu);
    t->sq = p_peek32(PLANE_TAB + 0x14u);
    t->hs = p_peek32(PLANE_TAB + 0x18u);
    t->vs = p_peek32(PLANE_TAB + 0x1Cu);
    t->stride = t->sq * 64u;
    t->why = 0;
    if (t->out > 1u) return (t->why = WHY_TAB);
    if (t->sel != 6u) return (t->why = WHY_TAB);                  /* 6 = graphics/UI plane */
    if (t->sq < 8u || t->sq > (MAX_STRIDE / 64u)) return (t->why = WHY_TAB);
    if (t->hs < 64u || t->hs > 4096u) return (t->why = WHY_TAB);
    if (t->vs < SCR_H || t->vs > 4096u) return (t->why = WHY_TAB); /* we need 480 rows */
    if (t->stride < SCR_W * 4u) return (t->why = WHY_TAB);
    u32 cpu = t->addr & ~0x10000000u;                              /* bit 28 = bus handle (disp.c:108) */
    if (cpu < 0x04000000u || (cpu & 3u)) return (t->why = WHY_TAB);
    if (cpu + (u32)(SCR_H - 1u) * t->stride + SCR_W * 4u >= 0x40000000u) return (t->why = WHY_RANGE);
    return 0;
}

static u32 validate(u32 osd0, u32 osd1, u32 have1, u32 stride, probe_t *p0, probe_t *p1)
{
    if ((osd0 & 3u) || (have1 && (osd1 & 3u))) return WHY_ALIGN;
    u32 extent = (u32)(SCR_H - 1) * stride + SCR_W * 4u;
    if (osd0 < 0x04000000u) return WHY_RANGE;                                 /* below the RAM window */
    if (osd0 + extent >= 0x40000000u) return WHY_RANGE;                       /* never touch 0x40000000 */
    if (have1) {
        if (osd1 <= osd0) return WHY_GEOM;
        if (osd1 + extent >= 0x40000000u) return WHY_RANGE;
        if (stride == 0u) return WHY_GEOM;
    }
    u32 w = buf_looks_like_pixels(osd0, stride, p0);
    if (w) return w;
    if (have1) {
        w = buf_looks_like_pixels(osd1, stride, p1);
        if (w) return w;
        if (p0->samples) {                                                    /* same picture? */
            u32 step = (((u32)(SCR_H - 1) * stride + SCR_W * 4u) / SAMPLES) & ~3u;
            if (step == 0u) step = 4u;
            u32 d = 0;
            for (u32 i = 0; i < SAMPLES; i++) if (p_peek32(osd0 + i * step) != p_peek32(osd1 + i * step)) d++;
            p0->diff = d;
            if (d * 1000u > SAMPLES * DIFF_PERMILLE) return WHY_DIFF;
        }
    }
    return 0;
}

/* ---------------------------------------------------------------------------
 * logging (single truncate-write, never fatal, never retried: PAYLOAD-RULES 5/8)
 * ------------------------------------------------------------------------- */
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
    for (int sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--; }
}

static void write_log(const char *data, u32 len)
{
    if (p_file_write(LOG_PATH, data, len) < 0) return;    /* failed card log: swallow, no retry */
}

/* ---------------------------------------------------------------------------
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * ------------------------------------------------------------------------- */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    /* the linker symbols are byte addresses (declared as u8[] so the difference is a byte count,
     * not an element count: nova_entry does the same with u8 pointers) */
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];      /* .data: LMA -> VMA (no-op when equal) */
    for (i = 0; i < dbytes % 4u; i++) ((u8 *)__data_start)[dbytes / 4u * 4u + i] = ((const u8 *)__data_load)[dbytes / 4u * 4u + i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    init_mem();
    (void)status;

    cfg_t cfg;
    int card = cfg_load(&cfg);
    /* PROBE=1 is a read-only mode by contract (same as NVADRAW): it must never paint, so it also
     * drops the default OSD0/OSD1 that cfg_default() now provides. */
    if (cfg.probe) { cfg.have_osd0 = 0; cfg.have_osd1 = 0; }
    dly_tsk(cfg.settle_ms);                              /* let the firmware bring UI/scan-out up */

    /* 0) optional read-only probe of the resolved GX9 display sites + the firmware plane table */
    u32 pv[NSITES * 2];
    u32 pt[6];
    int i;
    for (i = 0; i < NSITES * 2; i++) pv[i] = 0xEEEEEEEEu;
    for (i = 0; i < 6; i++) pt[i] = 0xEEEEEEEEu;
    if (cfg.probe) {
        for (i = 0; i < NSITES; i++) { pv[2 * i] = p_peek32(SITES[i].addr); pv[2 * i + 1] = p_peek32(SITES[i].addr + 4u); }
        pt[0] = p_peek32(PLANE_TAB + 0x04u); pt[1] = p_peek32(PLANE_TAB + 0x08u);
        pt[2] = p_peek32(PLANE_TAB + 0x0Cu); pt[3] = p_peek32(PLANE_TAB + 0x14u);
        pt[4] = p_peek32(PLANE_TAB + 0x18u); pt[5] = p_peek32(PLANE_TAB + 0x1Cu);
    }

    /* 1) NOVA renders one full frame, band by band; every band is hashed */
    u32 h[BANDS];
    for (i = 0; i < BANDS; i++) { render_band((u32)i * BAND_H); h[i] = g_band_hash(); }

    /* 2) decide: present only against a validated, operator-measured address */
    probe_t p0, p1;
    p0.samples = 0; p0.alpha_ok = 0; p0.zero = 0; p0.ones = 0; p0.uniform = 0; p0.diff = 0;
    p1 = p0;
    u32 verdict = 0;                                     /* 0 render-only, 1 present, 2 refuse */
    u32 why = 0;
    u32 writes_possible = 0;
    tab_t tab;
    rec_t rec;
    tab.out = 0; tab.sel = 0; tab.addr = 0; tab.sq = 0; tab.hs = 0; tab.vs = 0; tab.stride = 0; tab.why = 0;
    rec.rec = 0; rec.front = 0; rec.back = 0; rec.stride = 0; rec.w = 0; rec.h = 0; rec.idx = 0; rec.why = 0;
    if (cfg.have_osd0) {
        if (cfg.auto_plane) {
            /* OSD0=AUTO: prefer the screen record (it names the buffer that is on screen right now),
             * fall back to the firmware's plane table (it names the source it programmed). */
            why = rec_front(&rec);
            if (!why) {
                cfg.osd0 = rec.front;
                cfg.stride = rec.stride;
                if (buf_looks_like_pixels(rec.back, rec.stride, &p1) == 0u) {
                    cfg.osd1 = rec.back; cfg.have_osd1 = 1;   /* both buffers: survives a flip (path B) */
                }
                why = validate(cfg.osd0, 0, 0, cfg.stride, &p0, &p1);
            } else {
                u32 why_rec = why;
                why = plane_auto(&tab);
                if (!why) {
                    cfg.osd0 = tab.addr & ~0x10000000u;
                    cfg.stride = tab.stride;
                    why = validate(cfg.osd0, 0, 0, cfg.stride, &p0, &p1);
                }
                if (why) why = why_rec;                        /* report the record's reason (more specific) */
            }
        } else {
            why = validate(cfg.osd0, cfg.osd1, cfg.have_osd1, cfg.stride, &p0, &p1);
        }
        if (why) verdict = 2; else { verdict = 1; writes_possible = 1; }
    }

    /* 3) present loop: repaint + g_present + dcache flush, bounded in time */
    u32 passes = 0;
    if (verdict == 1) {
        u32 t0 = p_ticks();
        do {
            for (i = 0; i < BANDS; i++) {
                render_band((u32)i * BAND_H);
                present_band(cfg.osd0, cfg.have_osd1 ? cfg.osd1 : 0, cfg.stride, (u32)i * BAND_H);
            }
            passes++;
            dly_tsk(FRAME_MS);
        } while ((p_ticks() - t0) < cfg.hold_ms && passes < MAX_PASSES);
    }

    /* 4) one log line set (truncate-write semantics) */
    {
        static char log[1088];
        sbuf s; s.p = log; s.n = (u32)sizeof log - 1u;
        sb_s(&s, "NOVA-GX9 NUIVIEW v1 (upstream gfx.c+assets.c, GXLD 0x");
        sb_x8(&s, p_peek32(NV_PAYLOAD_BASE + 4u));
        sb_s(&s, (verdict == 1) ? ")\nverdict=PRESENT\n" : (verdict == 2) ? ")\nverdict=REFUSE\n" : ")\nverdict=RENDERONLY\n");
        sb_s(&s, "why=0x"); sb_x8(&s, why);
        sb_s(&s, "\ncfg="); sb_d(&s, card ? 1u : 0u);
        sb_s(&s, " keys="); sb_d(&s, cfg.keys);
        sb_s(&s, " settle="); sb_d(&s, cfg.settle_ms);
        sb_s(&s, "\nosd0=0x"); sb_x8(&s, cfg.osd0);
        sb_s(&s, " osd1=0x"); sb_x8(&s, cfg.have_osd1 ? cfg.osd1 : 0u);
        sb_s(&s, " stride="); sb_d(&s, cfg.stride);
        sb_s(&s, " hold="); sb_d(&s, cfg.hold_ms);
        sb_s(&s, " auto="); sb_d(&s, cfg.auto_plane);
        sb_s(&s, " rec=0x"); sb_x8(&s, rec.rec);
        sb_s(&s, " idx="); sb_d(&s, rec.idx);
        sb_s(&s, " why_rec=0x"); sb_x8(&s, rec.why);
        sb_s(&s, "\nbands="); sb_d(&s, BANDS);
        for (i = 0; i < BANDS; i++) { sb_s(&s, " h"); sb_d(&s, (u32)i); sb_s(&s, "="); sb_x8(&s, h[i]); }
        sb_s(&s, "\nui="); sb_s(&s, ui_title());
        sb_s(&s, " rows="); sb_d(&s, (u32)ui_row_count());
        sb_s(&s, " sel="); sb_d(&s, (u32)ui_selected_row());
        sb_s(&s, " tw="); sb_d(&s, ui_text_width_sum());
        sb_s(&s, "\nsamples="); sb_d(&s, p0.samples);
        sb_s(&s, " alpha_ok="); sb_d(&s, p0.alpha_ok);
        sb_s(&s, " zero="); sb_d(&s, p0.zero);
        sb_s(&s, " ones="); sb_d(&s, p0.ones);
        sb_s(&s, " uniform="); sb_d(&s, p0.uniform);
        sb_s(&s, " diff="); sb_d(&s, p0.diff);
        sb_s(&s, "\npasses="); sb_d(&s, passes);
        sb_s(&s, " wrote="); sb_d(&s, writes_possible);
        sb_s(&s, " band_bytes="); sb_d(&s, (u32)sizeof band_buf);
        sb_s(&s, " ticks="); sb_d(&s, p_ticks());
        sb_s(&s, "\n");
        if (cfg.probe) {
            for (i = 0; i < NSITES; i++) {
                sb_s(&s, "P "); sb_s(&s, SITES[i].name);
                sb_s(&s, "=0x"); sb_x8(&s, pv[2 * i]);
                sb_s(&s, ",0x"); sb_x8(&s, pv[2 * i + 1]);
                sb_s(&s, "\n");
            }
        } else {
            sb_s(&s, "P none (PROBE=0)\n");
        }
        if (cfg.probe) {
            sb_s(&s, "T PLANE=0x"); sb_x8(&s, PLANE_TAB);
            sb_s(&s, " out=0x"); sb_x8(&s, pt[0]);
            sb_s(&s, " sel=0x"); sb_x8(&s, pt[1]);
            sb_s(&s, " addr=0x"); sb_x8(&s, pt[2]);
            sb_s(&s, " sq=0x"); sb_x8(&s, pt[3]);
            sb_s(&s, " hs=0x"); sb_x8(&s, pt[4]);
            sb_s(&s, " vs=0x"); sb_x8(&s, pt[5]);
            sb_s(&s, "\n");
        } else if (cfg.auto_plane) {
            sb_s(&s, "T PLANE=0x"); sb_x8(&s, PLANE_TAB);
            sb_s(&s, " sel=0x"); sb_x8(&s, tab.sel);
            sb_s(&s, " addr=0x"); sb_x8(&s, tab.addr);
            sb_s(&s, " stride=0x"); sb_x8(&s, tab.stride);
            sb_s(&s, " why=0x"); sb_x8(&s, tab.why);
            sb_s(&s, "\n");
        }
        u32 len = (u32)((sizeof log - 1u) - s.n);
        write_log(log, len);
        return (int)verdict;
    }
}
