/* i18n_pack_v8.c -- navv8's copy of port/gx9/nova_ui/i18n_pack.c (the REAL i18n behind gfx.c for
 * the GX9 payload build).
 *
 * WHY IT IS A COPY: navv8's expanded menu adds translated labels, so its zh block is 68,116 B --
 * over the 64 KiB LANG_MAX of the shared file.  The shared file is an input of the navv4/navv5
 * builds and their NOVALANG.BIN sha256 is pinned, so it must not change; navv8 owns this copy and
 * raises ONLY the ceiling (64 -> 128 KiB).  Everything else -- overlay asm, card contract,
 * fail-closed rules -- is the shared file byte for byte; build_navv8.sh prints the shared sha256 and
 * check_navv8.py asserts the two files differ in exactly that one line.
 *
 * Original header follows -- byte for byte, from its opening comment on.
 */
/* i18n_pack.c -- the REAL i18n behind gfx.c, for the GX9 payload build.
 *
 * ui_i18n.c is the English-only stub (tr() identity, i18n_glyph() -> 0).  That is correct while no
 * language file is on the card, and it stays the default build.  This file is the other half: it reads
 * NOVALANG.BIN from the card and answers exactly the two entry points gfx.c calls, so every string the
 * renderer draws goes through tr() with no change to ui.c / gfx.c:
 *
 *     gfx.c:157 text16()      -- tr(s) once, then draws the glyphs raw
 *     gfx.c:166               -- i18n_glyph(f, cp, &blob) for a code point the built-in font lacks
 *
 * Ported from repo/developer/src/i18n.c (the upstream reference) with three deliberate differences:
 *
 *   1. NO feat.h / natmenu.h.  Upstream i18n.c needs cfg.lang and the camera's language byte
 *      (nm_language()); the payload has no NOVA.CFG and no natmenu, so the language is chosen
 *      explicitly: `LANG=xx` in a:\NOVAUI.CFG, else the FIRST block in the file.  (A one-language
 *      file like out/cjk/NOVALANG.BIN therefore needs no cfg at all.)
 *   2. NO dynamic arena.  Upstream loads the block into the free RAM between _end and 0x0090a800,
 *      sized at run time.  Here the buffer is a fixed 64 KiB .bss array -- deterministic, checkable
 *      at link time, and it is what the build's static checks can bound.  A block that does not fit
 *      is REJECTED (English stays), never truncated.
 *   3. Nothing is loaded at library-init time.  i18n_pack_load() is called explicitly from the
 *      payload entry, so a failure is a logged verdict, not a surprise during rendering.
 *
 * FAIL-CLOSED CONTRACT:  any problem (no file, bad magic, no such block, block too big, malformed
 * pack) leaves nents == 0 and every pack n == 0 -- i.e. exactly the stub's behaviour: English text,
 * '?' for a letter that has no glyph.  It never half-loads and it never reads out of bounds.
 *
 * PAYLOAD-RULES compliance: only reads the card; validates every offset/length before use; no loop
 * whose bound comes from an untrusted field without a clamp; bounded work per call (binary searches).
 */
#include "gfx.h"
#include "i18n.h"

#define LANG_PATH   "a:\\NOVALANG.BIN"
#define CFG_PATH    "a:\\NOVAUI.CFG"
#define LANG_MAX    (128u * 1024u)       /* navv8: .bss; navv8's zh block is 68,116 B, over the shared 64 KiB */
#define DIRENT      44u                  /* mklang.py: code[4] + u32 off + u32 size + name[32] */
#define MAX_LANGS   64u

static u8 langbuf[LANG_MAX] __attribute__((aligned(4)));

typedef struct { u32 id, off; } ent_t;
typedef struct { u32 n, blob; const u16 *cp; const glyph *g; const u8 *data; } pack_t;

static const ent_t *ents;
static u32 nents;
static const char *pool;
static pack_t packs[I18N_NFONTS];
static u32 block_bytes;                  /* bytes of the block actually loaded (evidence for the log) */
static int  loaded_code0, loaded_code1;  /* the block's 2-char code, for the log */

volatile u32 i18n_stats[6];              /* loads, failures, strings, buffer bytes, block bytes, lookups */

static u32 rd32(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24; }
static u32 rd16(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8; }

static u32 fnv(const char *s)
{
    u32 h = 0x811c9dc5u;
    while (*s) h = (h ^ (u8)*s++) * 0x01000193u;
    return h;
}

/* unload(): back to the stub behaviour.  gen_no is bumped so any caller cache notices. */
static void unload(void)
{
    nents = 0; ents = 0; pool = 0; block_bytes = 0; loaded_code0 = loaded_code1 = 0;
    for (int i = 0; i < I18N_NFONTS; i++) { packs[i].n = 0; packs[i].cp = 0; packs[i].g = 0; packs[i].data = 0; }
}

static int g_lang_forced = -1;           /* 0 = not parsed, 1 = parsed no LANG=, 2 = parsed with a code */
static char g_want[3];
static char g_got[3];                    /* the block that actually got loaded */
static int  g_tried;                     /* lazy-load latch: exactly one attempt per boot */

/* a:\NOVAUI.CFG, one KEY=VALUE per line, '#' comments.  Only LANG is understood (bounded scan). */
static void parse_cfg(void)
{
    char buf[256];
    int n = p_file_read(CFG_PATH, buf, (u32)sizeof buf - 1u);
    g_lang_forced = 1; g_want[0] = g_want[1] = g_want[2] = 0;
    if (n <= 0) return;
    buf[n] = 0;
    for (int i = 0; i + 5 < n; i++) {
        if (buf[i] == 'L' && buf[i + 1] == 'A' && buf[i + 2] == 'N' && buf[i + 3] == 'G') {
            int j = i + 4;
            while (j < n && (buf[j] == ' ' || buf[j] == '\t')) j++;
            if (j < n && buf[j] == '=') j++; else continue;
            while (j < n && (buf[j] == ' ' || buf[j] == '\t')) j++;
            if (j + 1 < n) { g_want[0] = buf[j]; g_want[1] = buf[j + 1]; g_lang_forced = 2; }
            return;
        }
    }
}

/* return 0 on success; negative codes are for the log (-1 no file, -2 bad magic, -3 no such block,
 * -4 block too big / outside what we read, -5 malformed).
 *
 * The whole file is read once into the 64 KiB buffer and the block is parsed in place -- no fs_seek.
 * That is deliberate: p_fseek goes through the firmware's fs_seek, the least-exercised of the four
 * entries (it is not even emulated by the unicorn harnesses), and reading the file is one bounded
 * operation whose size we already cap.  Consequence, and it is the intended one: a card file larger
 * than LANG_MAX is REJECTED (English stays) rather than partially read. */
int i18n_pack_load(void)
{
    u32 off = 0, size = 0, n, got;
    const u8 *d;
    int r = -2;

    unload();
    if (g_lang_forced == 0 || g_lang_forced == -1) parse_cfg();

    if (p_fopen(LANG_PATH)) { i18n_stats[1]++; return -1; }
    got = (u32)p_fread(langbuf, LANG_MAX);
    p_fclose();
    if (got < 16) { i18n_stats[1]++; return r; }

    if (langbuf[0] == 'N' && langbuf[1] == 'L' && langbuf[2] == 'N' && langbuf[3] == 'G') {
        n = rd16(langbuf + 6);
        for (u32 i = 0; i < n && i < MAX_LANGS; i++) {
            u32 e = 8u + i * DIRENT;
            if (e + DIRENT > got) break;
            d = langbuf + e;
            /* LANG=xx picks that block; otherwise the FIRST block wins (a one-language file needs no cfg) */
            if (g_lang_forced == 2) {
                if (d[0] == (u8)g_want[0] && d[1] == (u8)g_want[1]) {
                    off = rd32(d + 4); size = rd32(d + 8);
                    g_got[0] = (char)d[0]; g_got[1] = (char)d[1]; break;
                }
            } else if (!off) {
                off = rd32(d + 4); size = rd32(d + 8);
                g_got[0] = (char)d[0]; g_got[1] = (char)d[1];
            }
        }
        if (!off) r = -3;
        else if (size < 16 || size > LANG_MAX || off > got || size > got - off) r = -4;
        else {
            const u8 *A = langbuf + off;
            if (A[0] == 'L' && A[1] == 'B' && A[2] == 'L' && A[3] == 'K') {
                u32 ns = rd32(A + 4), np = rd32(A + 8), sb = rd32(A + 12);
                const u8 *q = A + 16;
                if (ns && ns * 8u <= size - 16u) {
                    const u8 *text = q + ns * 8u;
                    if ((u32)(text - A) + ((sb + 3u) & ~3u) <= size) {
                        const u8 *q2 = text + ((sb + 3u) & ~3u);
                        int ok = 1;
                        for (u32 i = 0; i < np && i < I18N_NFONTS && ok; i++) {
                            if ((u32)(q2 - A) + 8u > size) { ok = 0; break; }
                            pack_t *p = &packs[i];
                            p->n = rd32(q2); p->blob = rd32(q2 + 4); q2 += 8;
                            if (p->n) {
                                if ((u32)(q2 - A) + ((p->n * 2u + 3u) & ~3u) + p->n * (u32)sizeof(glyph) > size) { ok = 0; break; }
                                p->cp = (const u16 *)q2; q2 += (p->n * 2u + 3u) & ~3u;
                                p->g = (const glyph *)q2; q2 += p->n * (u32)sizeof(glyph);
                                p->data = q2;
                                if ((u32)(q2 - A) + ((p->blob + 3u) & ~3u) > size) { ok = 0; break; }
                                q2 += (p->blob + 3u) & ~3u;
                            }
                        }
                        if (ok) {
                            ents = (const ent_t *)(A + 16);
                            nents = ns; pool = (const char *)text; block_bytes = size; r = 0;
                        } else r = -5;
                    } else r = -5;
                } else r = -5;
            } else r = -5;
        }
    }
    if (r == 0) { i18n_stats[0]++; i18n_stats[2] = nents; i18n_stats[4] = block_bytes; i18n_stats[3] = got; }
    else        { i18n_stats[1]++; unload(); }
    return r;
}

/* the two entry points gfx.c calls ------------------------------------------------------------ */

/* Lazy: the first text primitive loads the file.  One attempt per boot, so a missing file costs one
 * failed fopen and never a retry storm.  This is why ui.c / gfx.c need no change at all. */
static void ensure(void) { if (!g_tried) { g_tried = 1; (void)i18n_pack_load(); } }

const char *tr(const char *en)
{
    if (!en || !*en) return en;
    ensure();
    if (!nents) return en;
    u32 h = fnv(en), lo = 0, hi = nents;
    i18n_stats[5]++;
    while (lo < hi) {
        u32 m = (lo + hi) >> 1, v = ents[m].id;
        if (v == h) { const char *s = pool + ents[m].off; return s; }
        if (v < h) lo = m + 1; else hi = m;
    }
    return en;
}

/* Pack i extends FONTS[i] (mklang.py order: F_XS F_SM F_MD F_MDB F_LG F_ROW F_XL F_S9L).  The two
 * fallbacks are upstream's, and they matter for the RAM budget: mklang.py deliberately leaves the
 * F_MDB and F_XL packs empty and lets them borrow F_MD / F_LG. */
static const glyph *font_key(int i)
{
    static const font *const F[I18N_NFONTS] = { &F_XS, &F_SM, &F_MD, &F_MDB, &F_LG, &F_ROW, &F_XL, &F_S9L };
    return F[i]->g;
}

const glyph *i18n_glyph(const font *f, unsigned cp, const u8 **blob)
{
    if (cp < 0x100 || !f) return 0;
    if (f->g == F_XL.g && !packs[6].n) f = &F_LG;
    if (f->g == F_MDB.g && !packs[3].n) f = &F_MD;
    for (int i = 0; i < I18N_NFONTS; i++) {
        const pack_t *p = &packs[i];
        if (!p->n || font_key(i) != f->g) continue;
        u32 lo = 0, hi = p->n;
        while (lo < hi) {
            u32 m = (lo + hi) >> 1;
            if (p->cp[m] == cp) { *blob = p->data; return &p->g[m]; }
            if (p->cp[m] < cp) lo = m + 1; else hi = m;
        }
        return 0;
    }
    return 0;
}

/* small read-outs for the card log (bounded work, no allocation) */
u32 i18n_pack_strings(void) { return nents; }
u32 i18n_pack_bytes(void) { return block_bytes; }
int i18n_pack_code0(void) { return loaded_code0; }
int i18n_pack_code1(void) { return loaded_code1; }
