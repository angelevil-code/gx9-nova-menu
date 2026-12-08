/* i18n_pack_host.c -- run the REAL payload i18n on the host and assert it against the actual card file.
 *
 * Why a host build: the parsing in i18n_pack.c (NLNG directory -> LBLK block -> id table / texts / glyph
 * packs) is the part that can be wrong in a way a link-time gate cannot see.  The project already tests
 * payload C on the host this way (min_host.c, plane_host.c), and the C is identical to what the ARM
 * build compiles -- only the four card primitives are re-implemented over stdio here.
 *
 * Build + run:  python port/gx9/nova_ui/test_i18n_pack.py
 *
 * Expected strings are read out of port/gx9/cjk/lang/zh.txt, so this test never hardcodes a translation
 * (a hardcoded one would keep passing after the translation changed).
 */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "gfx.h"
#include "i18n.h"

/* ---------------------------------------------------------------- card files, over stdio */
/* The card path is fixed in the payload; here the test swaps the local file instead of using env vars
 * (MinGW has no setenv). */
static const char *g_test_file = "out/cjk/NOVALANG.BIN";
static FILE *g_f;

int p_fopen(const char *path)
{
    (void)path;
    g_f = fopen(g_test_file, "rb");
    return g_f ? 0 : -1;                       /* the payload's convention: 0 = opened */
}
int p_fread(void *dst, u32 len) { return g_f ? (int)fread(dst, 1, len, g_f) : -1; }
void p_fclose(void) { if (g_f) { fclose(g_f); g_f = 0; } }
int p_fseek(u32 off) { return g_f ? fseek(g_f, (long)off, SEEK_SET) : -1; }

int p_file_read(const char *path, void *dst, u32 max)
{
    FILE *f = fopen(path, "rb");               /* the cfg path is a plain local name here */
    if (!f) return -1;
    int n = (int)fread(dst, 1, max, f);
    fclose(f);
    return n;
}

/* ---------------------------------------------------------------- the eight fonts */
/* i18n_pack.c only compares the `g` pointer of each font, so distinct dummies are enough. */
static glyph gbuf[8][2];
const font F_XS  = { gbuf[0] }, F_SM = { gbuf[1] }, F_MD  = { gbuf[2] }, F_MDB = { gbuf[3] },
           F_LG  = { gbuf[4] }, F_ROW = { gbuf[5] }, F_XL = { gbuf[6] }, F_S9L = { gbuf[7] };

/* small read-outs that i18n_pack.c exports; declared here to avoid growing i18n.h for a test */
int i18n_pack_load(void);
u32 i18n_pack_strings(void);
u32 i18n_pack_bytes(void);

/* ---------------------------------------------------------------- helpers */
static int fails;
static void ck(int ok, const char *what, const char *detail)
{
    printf("  %s %s%s%s\n", ok ? "[PASS]" : "[FAIL]", what, detail && *detail ? "  (" : "", detail && *detail ? detail : "");
    if (detail && *detail) printf("%s\n", ok ? "" : "");
    if (!ok) fails++;
}

/* expected translation for an English line, read from zh.txt (the file the pack was built from) */
static int want(const char *en, char *out, size_t n)
{
    FILE *f = fopen("port/gx9/cjk/lang/zh.txt", "rb");
    if (!f) return 0;
    char line[4096]; int have_en = 0;
    out[0] = 0;
    while (fgets(line, sizeof line, f)) {
        size_t L = strlen(line);
        while (L && (line[L - 1] == '\n' || line[L - 1] == '\r')) line[--L] = 0;
        if (!*line || line[0] == '#') continue;
        if (strncmp(line, "= ", 2) == 0 || strncmp(line, "=? ", 3) == 0) {
            if (have_en) { snprintf(out, n, "%s", line + (line[0] == '=' && line[1] == '?' ? 3 : 2)); break; }
        } else if (line[0] != '@') { have_en = strcmp(line, en) == 0; }
    }
    fclose(f);
    return out[0] != 0;
}

int main(void)
{
    char exp[512];

    printf("i18n_pack host test -- card file %s\n", g_test_file);

    /* ---------------- 1. load ---------------- */
    int r = i18n_pack_load();
    ck(r == 0, "load() succeeds on the real pack", "");
    printf("        strings=%u bytes=%u\n", (unsigned)i18n_pack_strings(), (unsigned)i18n_pack_bytes());
    ck(i18n_pack_strings() > 0, "block holds strings", "");
    ck(i18n_pack_bytes() > 16 && i18n_pack_bytes() <= 64u * 1024u, "block fits the 64 KiB buffer", "");

    /* ---------------- 2. tr() ---------------- */
    const char *p = tr("Language");
    ck(want("Language", exp, sizeof exp), "zh.txt has an expected value for \"Language\"", "");
    ck(p && strcmp(p, exp) == 0, "tr(\"Language\") returns the translation", p ? p : "(null)");
    p = tr("Menu style");
    ck(want("Menu style", exp, sizeof exp) && p && strcmp(p, exp) == 0, "tr(\"Menu style\")", p ? p : "(null)");
    p = tr("Accent colour");
    ck(want("Accent colour", exp, sizeof exp) && p && strcmp(p, exp) == 0, "tr(\"Accent colour\")", p ? p : "(null)");

    /* unknown string must come back unchanged (numbers, film names, a changed English line) */
    const char *miss = "a line that is definitely not in the pack";
    ck(tr(miss) == miss, "an unknown string is returned unchanged (pointer identity)", "");
    ck(tr("") == (const char *)"" || tr("")[0] == 0, "empty string is safe", "");

    /* ---------------- 3. i18n_glyph(): only the packed fonts, only >= 0x100 ---------------- */
    unsigned cp = 0x8BED;                       /* 语, present in "Language" */
    const u8 *blob = NULL;
    const glyph *g = i18n_glyph(&F_ROW, cp, &blob);
    ck(g != 0 && blob != 0, "F_ROW has a glyph for U+8BED (语)", g ? "" : "no pack");
    if (g) {
        char d[128];
        snprintf(d, sizeof d, "w=%u h=%u adv16=%u off=%u", g->w, g->h, g->adv16, g->off);
        ck(g->w >= 8 && g->w <= 40 && g->h >= 8 && g->h <= 40, "glyph box is a sane CJK size", d);
        ck(g->adv16 >= 16 * 8 && g->adv16 <= 16 * 40, "advance is sane for a full-width glyph", d);
    }
    /* F_MDB has no pack of its own: upstream's rule borrows F_MD's.  Probe it with a character the
     * F_MD pack actually carries: mklang.py's @font packs each string into the fonts that DRAW it
     * (reports/cjk-perfont.md), and a row LABEL like 语言 goes to F_ROW/F_XS only -- so U+8BED above
     * is the wrong probe here and U+5F00 ("开", a VALUE, drawn in F_MDB) is the right one. */
    ck(i18n_glyph(&F_MDB, 0x5F00, &blob) == (const glyph *)0 ? 0 : 1, "F_MDB borrows the F_MD pack", "");
    /* a font the *file* has no pack for must return 0, not a wild pointer.  Which fonts those are
     * depends on how mklang.py was configured when the pack was built (it is the block that decides),
     * so the assertion is expressed against a font the current pack does not cover: F_S9L is the one
     * font the GX9 build still leaves out (this page never draws it). */
    ck(i18n_glyph(&F_S9L, cp, &blob) == 0, "F_S9L has no pack -> returns 0 (falls back to '?')", "");
    /* ...and the fonts the pack DOES cover must answer (this is what caught the stale test when the
     * pack grew from 2 glyph packs to 4, and again when F_SM was enabled for the help lines). */
    ck(i18n_glyph(&F_SM, cp, &blob) != 0, "F_SM is covered when the pack carries it", "");
    ck(i18n_glyph(&F_XS, cp, &blob) != 0, "F_XS is covered when the pack carries it", "");
    /* ASCII never comes from a pack */
    ck(i18n_glyph(&F_ROW, 'A', &blob) == 0, "cp < 0x100 is not served from a pack", "");

    /* ---------------- 4. without the file = exactly the English stub ---------------- */
    g_test_file = "out/cjk/__no_such_file__.bin";
    r = i18n_pack_load();
    ck(r == -1, "missing file -> load() returns -1", "");
    ck(i18n_pack_strings() == 0, "missing file -> no strings", "");
    const char *lang = "Language";
    ck(tr(lang) == lang, "missing file -> tr() is the identity (English)", "");
    ck(i18n_glyph(&F_ROW, cp, &blob) == 0, "missing file -> no glyphs", "");

    printf("\n%s (%d failure%s)\n", fails ? "FAIL" : "PASS", fails, fails == 1 ? "" : "s");
    return fails ? 1 : 0;
}
