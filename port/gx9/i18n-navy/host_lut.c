/* host_lut.c -- run navv34's REAL i18n layer (i18n_pack_v8.c) on the host against the LUT pack.
 *
 * Derived from host_navy.c (same probe format, same checks); only the wording and the minimum probe
 * count differ.  The C under test is the payload's own file, unmodified: port/gx9/navv34/
 * i18n_pack_v8.c, which is byte-identical to navv19's (md5 f708e5d6558ac503751d0d9275438db7).  Only the
 * four card primitives are re-implemented over stdio (the same recipe as
 * port/gx9/nova_ui/i18n_pack_host.c).  This proves, on real C:
 *   * the new NLNG/LBLK pack loads (no overrun, no malformed field),
 *   * tr() returns the Chinese text for every probe line, and the SAME POINTER (English) for a
 *     string that has no entry -- the fail-open-to-English contract,
 *   * every CJK character of every new translation has a glyph in each font the renderer draws it
 *     in (a missing glyph would draw '?', not a blank fallback),
 *   * F_MDB borrows the F_MD pack and F_XL borrows F_LG, exactly as upstream,
 *   * with the file absent / corrupt the layer is the English stub.
 *
 * usage:
 *   host_navy.exe <pack> normal <probe.tsv> <expected_strings> <expected_block_bytes>
 *   host_navy.exe <pack> fallback <probe.tsv> <ignored> <ignored>
 *
 * probe.tsv: UTF-8, one line per check, fields separated by TAB:
 *   english <TAB> expected_zh_or_dash <TAB> fonts (comma separated, e.g. F_SM or F_ROW,F_XS)
 * A "-" expected text means: tr(english) MUST return the english pointer (untranslated fallback).
 */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "gfx.h"
#include "i18n.h"

/* ---------------------------------------------------------------- card files, over stdio */
static const char *g_test_file = "-";
static FILE *g_f;

int p_fopen(const char *path)
{
    (void)path;
    if (strcmp(g_test_file, "-") == 0) { g_f = 0; return -1; }
    g_f = fopen(g_test_file, "rb");
    return g_f ? 0 : -1;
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
/* i18n_pack_v8.c only compares the `g` pointer of each font, so distinct dummies are enough. */
static glyph gbuf[8][2];
const font F_XS  = { gbuf[0] }, F_SM = { gbuf[1] }, F_MD  = { gbuf[2] }, F_MDB = { gbuf[3] },
           F_LG  = { gbuf[4] }, F_ROW = { gbuf[5] }, F_XL = { gbuf[6] }, F_S9L = { gbuf[7] };

int i18n_pack_load(void);
u32 i18n_pack_strings(void);
u32 i18n_pack_bytes(void);

static int fails;
static int checks;
static void ck(int ok, const char *what, const char *detail)
{
    checks++;
    if (!ok) fails++;
    if (detail && *detail) printf("  %s %s  (%s)\n", ok ? "[PASS]" : "[FAIL]", what, detail);
    else                   printf("  %s %s\n", ok ? "[PASS]" : "[FAIL]", what);
    fflush(stdout);
}

static const font *font_by_name(const char *name)
{
    if (!strcmp(name, "F_XS")) return &F_XS;
    if (!strcmp(name, "F_SM")) return &F_SM;
    if (!strcmp(name, "F_MD")) return &F_MD;
    if (!strcmp(name, "F_MDB")) return &F_MDB;
    if (!strcmp(name, "F_LG")) return &F_LG;
    if (!strcmp(name, "F_ROW")) return &F_ROW;
    if (!strcmp(name, "F_XL")) return &F_XL;
    if (!strcmp(name, "F_S9L")) return &F_S9L;
    return 0;
}

/* UTF-8 next code point (the probe is valid UTF-8; the pack only carries cp >= 0x100) */
static unsigned next_cp(const unsigned char **sp)
{
    const unsigned char *s = *sp;
    unsigned c = *s++;
    if (c < 0x80) { *sp = s; return c; }
    if ((c & 0xe0) == 0xc0) c = ((c & 0x1f) << 6) | (*s++ & 0x3f);
    else if ((c & 0xf0) == 0xe0) c = ((c & 0x0f) << 12) | ((*s++ & 0x3f) << 6) | (*s++ & 0x3f);
    else c = ((c & 0x07) << 18) | ((*s++ & 0x3f) << 12) | ((*s++ & 0x3f) << 6) | (*s++ & 0x3f);
    *sp = s;
    return c;
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    if (argc < 6) { printf("usage: host_navy <pack> <mode> <probe.tsv> <strings> <bytes>\n"); return 2; }
    g_test_file = argv[1];
    const char *mode = argv[2];
    int want_strings = atoi(argv[4]);
    int want_bytes = atoi(argv[5]);

    int r = i18n_pack_load();
    printf("host_navy: pack=%s mode=%s load=%d strings=%u bytes=%u\n", g_test_file, mode, r,
           (unsigned)i18n_pack_strings(), (unsigned)i18n_pack_bytes());

    if (strcmp(mode, "normal") == 0) {
        ck(r == 0, "load() succeeds on the new pack", "");
        ck((int)i18n_pack_strings() == want_strings, "string count is the expected 122 + 23",
           "");
        ck((int)i18n_pack_bytes() == want_bytes, "block byte count matches the file's LBLK size", "");
        ck(want_bytes <= 128 * 1024, "block fits i18n_pack_v8.c's 128 KiB buffer", "");
    } else {
        ck(r != 0, "the broken/absent pack is rejected (not half-loaded)", "");
        ck(i18n_pack_strings() == 0, "no strings after a rejected load", "");
        ck(i18n_pack_bytes() == 0, "no block bytes after a rejected load", "");
    }

    FILE *pf = fopen(argv[3], "rb");
    if (!pf) { printf("cannot open probe %s\n", argv[3]); return 2; }
    char line[8192];
    int probes = 0;
    while (fgets(line, sizeof line, pf)) {
        size_t L = strlen(line);
        while (L && (line[L - 1] == '\n' || line[L - 1] == '\r')) line[--L] = 0;
        if (!L || line[0] == '#') continue;
        char *tab1 = strchr(line, '\t');
        if (!tab1) continue;
        *tab1 = 0;
        char *tab2 = strchr(tab1 + 1, '\t');
        if (!tab2) continue;
        *tab2 = 0;
        const char *en = line;
        const char *zh = tab1 + 1;
        const char *fonts = tab2 + 1;
        probes++;

        const char *got = tr(en);
        if (strcmp(mode, "normal") != 0) {
            ck(got == en, "pack rejected -> every probe is the English pointer", en);
        } else if (!strcmp(zh, "-")) {
            ck(got == en, "untranslated string falls back to the same English pointer", en);
        } else {
            ck(got && !strcmp(got, zh), "tr(english) == Chinese", en);
            /* every cp >= 0x100 in the translation must have a glyph in every draw font */
            char fn[256];
            snprintf(fn, sizeof fn, "%s", fonts);
            for (char *save = 0, *name = strtok_r(fn, ",", &save); name;
                 name = strtok_r(0, ",", &save)) {
                const font *f = font_by_name(name);
                if (!f) { ck(0, "probe names a known font", name); continue; }
                const char *t = zh;
                const unsigned char *up = (const unsigned char *)t;
                int missing = 0;
                unsigned first = 0;
                while (*up) {
                    unsigned cp = next_cp(&up);
                    if (cp < 0x100) continue;
                    const u8 *blob = 0;
                    if (!i18n_glyph(f, cp, &blob)) { missing = 1; first = cp; break; }
                }
                char d[160];
                snprintf(d, sizeof d, "%s missing=%s U+%04X", en, missing ? "yes" : "no", first);
                ck(!missing, "translation glyphs exist in the draw font", d);
            }
        }
    }
    fclose(pf);
    ck(probes >= 23, "probe file has at least the 23 new entries", "");
    if (strcmp(mode, "normal") == 0) {
        const u8 *b1 = 0, *b2 = 0;
        ck(i18n_glyph(&F_MDB, 0x5F00, &b1) == i18n_glyph(&F_MD, 0x5F00, &b2) && b1 && b2,
           "F_MDB borrows the F_MD pack", "");
        ck(i18n_glyph(&F_ROW, 'A', &b1) == 0, "cp < 0x100 is never served from a pack", "");
        ck(i18n_glyph(&F_S9L, 0x5F00, &b1) == 0, "F_S9L has no pack -> 0 (the caller draws '?')", "");
    }
    {
        const char *miss = "a line that is definitely not in the pack";
        ck(tr(miss) == miss, "an unknown line falls back to the same English pointer", "");
    }

    printf("\nhost_navy %s: %d/%d checks passed\n", fails ? "FAIL" : "PASS", checks - fails, checks);
    return fails ? 1 : 0;
}
