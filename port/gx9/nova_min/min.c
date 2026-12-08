/* min.c -- NOVA-GX9 L1 "min draw": paint a magenta band on the live-view OSD.
 *
 * Contract (reports/nova-minimal.md 6.2, reports/min-draw.md):
 *   card file a:\GX9LDR.BIN, first 4 bytes "GXLD", size word at +4, code at
 *   0x00A13008 (the loader calls base+8, Thumb, r0 = loader_status).
 *
 * Runtime order (every step is fail-closed):
 *   1. dly_tsk(3000)              let the firmware bring the UI / scan-out up
 *   2. validate OSD0 and OSD0+0x384000 by reading only
 *        - not all 0x00000000 / 0xFFFFFFFF
 *        - alpha byte of the 0xRRGGBBAA words is 0x00 or 0xFF for >= 90 %
 *        - the two buffers agree to within 1 % (double buffering the same UI)
 *   3. if validation fails: NOT ONE OSD BYTE IS WRITTEN, only a:\NOVAMIN.LOG
 *   4. paint 48 rows of magenta in both buffers, dcache_clean each span
 *   5. repeat for a bounded time (MIN_HOLD_MS) so the band is actually visible
 *   6. write a:\NOVAMIN.LOG and return to the loader
 *
 * Writes: only the two OSD buffers and our card log. No flash, no code patch,
 * no 0x40000000, no 0x70. Everything else is read-only RAM.
 *
 * Build with -DMIN_HOST to compile the same logic against the host shim
 * (selftest.c): the shim maps the 32-bit address space so every store can be
 * checked to stay inside the two buffers.
 */

#ifdef MIN_HOST
#include "min_host.h"
#else
#include "gx9.h"
/* The device port layer: 32-bit addresses straight to memory / the kernel. */
#define RD32(a)          (*(volatile const u32 *)(a))
#define WR32(a, v)       (*(volatile u32 *)(a) = (v))
#define MIN_SLEEP(ms)    dly_tsk(ms)
#define MIN_FLUSH(a, n)  dcache_clean((void *)(a), (n))
#define MIN_FS_OPEN(f, p, m, a) fs_open((f), (p), (m), (a))
#define MIN_FS_WRITE(f, b, n)   fs_write((f), (b), (n))
#define MIN_FS_CLOSE(f)         fs_close(f)
#endif

#include "osd_gx9.h"

/* ---------------------------------------------------------------------------
 * compile-time proof that the band cannot leave a buffer
 * ------------------------------------------------------------------------- */
_Static_assert(OSD_W * 4u <= OSD_STRIDE, "one visible row does not fit in the stride");
_Static_assert(OSD_FRAME == 0x384000u, "framebuffer size drifted from 1280x720x4");
_Static_assert(BOX_ROWS > 0u && BOX_ROWS <= OSD_H, "band rows outside the visible raster");
_Static_assert(BOX_SPAN <= OSD_FRAME, "band extent exceeds one framebuffer");
_Static_assert((OSD0_BASE & 3u) == 0u, "OSD0_BASE is not 4-byte aligned");
_Static_assert(OSD0_BASE >= 0x04000000u, "OSD0_BASE is not in the GX9 RAM window (a GX80 address?)");
_Static_assert(OSD0_BASE < 0x40000000u, "OSD0_BASE must stay below the forbidden 0x40000000");
_Static_assert(OSD1_BASE == OSD0_BASE + OSD_FRAME, "OSD1_BASE is not OSD0_BASE + one framebuffer");
_Static_assert(OSD1_BASE + OSD_FRAME <= 0x40000000u, "the two buffers cross 0x40000000");

/* ---------------------------------------------------------------------------
 * the write ranges are data, so the artefact check can verify them without
 * re-deriving the geometry from the source
 * ------------------------------------------------------------------------- */
typedef struct { u32 base; u32 span; u32 bytes; } write_range;
static const write_range WRITE_MAP[2] = {
    { OSD0_BASE, BOX_SPAN, BOX_BYTES },
    { OSD1_BASE, BOX_SPAN, BOX_BYTES },
};

#define WHY_OK     0u
#define WHY_ALIGN  1u   /* OSD0/OSD1 not word aligned                       */
#define WHY_RANGE  2u   /* outside the GX9 RAM window / crosses 0x40000000  */
#define WHY_GEOM   3u   /* OSD1 is not OSD0 + one framebuffer               */
#define WHY_BLANK  4u   /* blank / all 0x00 / all 0xFF / not pixel-like     */
#define WHY_DIFF   5u   /* OSD0 and OSD1 do not hold the same picture       */

#define SAMP 2048u

typedef struct {
    u32 samples, alpha_ok, zero, ones, uniform, diff;
} probe_t;

/* Read-only heuristic: does this address pair really look like the two OSD
 * buffers the LCD is scanning out right now? */
static u32 validate(u32 osd0, u32 osd1, probe_t *p)
{
    p->samples = SAMP; p->alpha_ok = 0; p->zero = 0;
    p->ones = 0; p->uniform = 0; p->diff = 0;
    if ((osd0 & 3u) || (osd1 & 3u)) return WHY_ALIGN;
    if (osd0 < 0x04000000u || osd0 + 2u * OSD_FRAME > 0x40000000u) return WHY_RANGE;
    if (osd1 != osd0 + OSD_FRAME) return WHY_GEOM;

    const u32 step = (OSD_FRAME / SAMP) & ~3u;   /* 1800 B = 450 words */
    const u32 first = RD32(osd0);
    for (u32 i = 0; i < SAMP; i++) {
        u32 a = RD32(osd0 + i * step);
        u32 b = RD32(osd1 + i * step);
        u32 alpha = a & 0xFFu;                   /* OSD word is 0xRRGGBBAA */
        if (alpha == 0u || alpha == 0xFFu) p->alpha_ok++;
        if (a == 0u) p->zero++;
        if (a == 0xFFFFFFFFu) p->ones++;
        if (a == first) p->uniform++;
        if (a != b) p->diff++;
    }
    if (p->zero == SAMP || p->ones == SAMP) return WHY_BLANK;
    if (p->alpha_ok * 100u < SAMP * MIN_ALPHA_PCT) return WHY_BLANK;
    if (p->uniform == SAMP) return WHY_BLANK;
    if (p->diff * 1000u > SAMP * MIN_DIFF_PERMILLE) return WHY_DIFF;
    return WHY_OK;
}

static void paint(u32 base)
{
    for (u32 y = 0; y < BOX_ROWS; y++) {
        u32 row = base + y * OSD_STRIDE;
        for (u32 x = 0; x < OSD_W; x++) WR32(row + x * 4u, OSD_WORD_MAGENTA);
    }
}

/* ---------------------------------------------------------------------------
 * a:\NOVAMIN.LOG -- tiny integer formatter, no libc. Every fs error is
 * swallowed: a failed log must never block or retry.
 * ------------------------------------------------------------------------- */
#define LOG_PATH "a:\\NOVAMIN.LOG"

typedef struct { char *p; u32 n; } sbuf;

static void sb_str(sbuf *s, const char *z)
{
    while (*z && s->n) { *s->p++ = *z++; s->n--; }
}
static void sb_dec(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    while (k && s->n) { *s->p++ = t[--k]; s->n--; }
}
static void sb_hex(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    sb_str(s, "0x");
    for (int sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; *s->p++ = hx[(v >> sh) & 15u]; s->n--; }
}
static void sb_kv(sbuf *s, const char *k, u32 v, const char *tail)
{
    sb_str(s, k); sb_dec(s, v); sb_str(s, tail);
}

static void write_log(u32 ok, u32 why, const probe_t *p, u32 frames, u32 status)
{
    char buf[640];
    sbuf s = { buf, sizeof buf };
    fs_file f;

    sb_str(&s, "NOVA-GX9 min-draw L1\n");
    sb_str(&s, ok ? "verdict=OK\n" : "verdict=REFUSE\n");
    sb_str(&s, "why="); sb_hex(&s, why); sb_str(&s, "\n");
    sb_str(&s, "osd0="); sb_hex(&s, OSD0_BASE); sb_str(&s, "\n");
    sb_str(&s, "osd1="); sb_hex(&s, OSD1_BASE); sb_str(&s, "\n");
    sb_str(&s, "frame="); sb_hex(&s, OSD_FRAME);
    sb_str(&s, " span="); sb_hex(&s, BOX_SPAN);
    sb_str(&s, " bytes="); sb_hex(&s, BOX_BYTES); sb_str(&s, "\n");
    sb_kv(&s, "samples=", p->samples, "");
    sb_kv(&s, " alpha_ok=", p->alpha_ok, "");
    sb_kv(&s, " zero=", p->zero, "");
    sb_kv(&s, " ones=", p->ones, "");
    sb_kv(&s, " uniform=", p->uniform, "");
    sb_kv(&s, " diff=", p->diff, "\n");
    sb_kv(&s, "frames=", frames, "\n");
    sb_str(&s, "status="); sb_hex(&s, status); sb_str(&s, "\n");

    if (MIN_FS_OPEN(&f, LOG_PATH, 1, 1) != 0) return;   /* 1,1 = write/create */
    (void)MIN_FS_WRITE(&f, buf, (u32)(s.p - buf));
    (void)MIN_FS_CLOSE(&f);
}

/* ---------------------------------------------------------------------------
 * entry -- the loader calls 0x00A13008 (Thumb) with r0 = loader_status.
 * Returns to the loader; never loops forever.
 * ------------------------------------------------------------------------- */
__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    probe_t p;                            /* validate() initialises every field */
    u32 why;

    MIN_SLEEP(3000);                       /* let the UI and scan-out come up */

    why = validate(OSD0_BASE, OSD1_BASE, &p);
    if (why != WHY_OK) {
        write_log(0, why, &p, 0, status);  /* zero OSD bytes were written */
        return (int)why;
    }

    u32 frames = 0, t = 0;
    do {
        for (u32 i = 0; i < 2u; i++) {
            paint(WRITE_MAP[i].base);
            MIN_FLUSH(WRITE_MAP[i].base, WRITE_MAP[i].span);   /* CPU -> DMA visible */
        }
        frames++;
        MIN_SLEEP(MIN_FRAME_MS);
        t += MIN_FRAME_MS;
    } while (t < MIN_HOLD_MS);

    write_log(1, WHY_OK, &p, frames, status);
    return 0;
}
