/* test_nav_store.c -- the host test for nav_store.c.  No payload, no camera, no unicorn: the five
 * card calls from plat.h are implemented here against a directory that stands in for the card, and
 * every assertion is about BYTES ON DISK (or about the API answering what the header promises).
 *
 *   sh port/gx9/navlib/build_nav_store.sh          <- the one command, compiles this and runs it
 *
 * "a:\NOVAUI.CFG" maps to <$NAV_CARD>/NOVAUI.CFG (default out/card).  Every card call also records
 * the exact path string it was given, so a wrong file name fails HERE (8.3 check included) instead of
 * on the camera.  The shim mirrors plat_gx9.c on purpose: one open read stream at a time, p_fopen
 * closes any stream still open, p_file_write truncates (mode 1) -- the bug this module exists to not
 * have.
 *
 * Covered (the list the task asked for, plus the three things that make a save trustworthy):
 *   T1 empty card -> defaults 0/0/1/0, save writes exactly the four lines
 *   T2 a file with LANG=zh + a UTF-8 comment -> those lines survive byte for byte
 *   T3 out-of-range values -> that item falls back to its default, the good keys in the same file stay
 *   T4 truncated / binary garbage / oversized file -> no crash, defaults, and save refuses what it
 *      could not hold (an unreadable file is not ours to truncate)
 *   T5 two saves in a row -> identical bytes (idempotent)
 *   T6 set/get/dirty semantics incl. indices and values out of range
 *   T7 a failed save (write error, and a card that lies about the write) -> -1, memory untouched,
 *      dirty stays 1, the file is not silently half-written
 *   T8 the card contract: exactly a:\NOVAUI.CFG, 8.3, one read per load, two per save
 *   T9 200 pseudo-random files (fixed seed) -> no crash, values always in range, every successful
 *      save round-trips through load()
 *   T10 the integration shape: an existing CFG with LANG=zh, two values changed, file still readable
 */
#include "nav_store.h"
#include "plat.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <direct.h>
#define mk1(p) _mkdir(p)
#else
#include <sys/stat.h>
#define mk1(p) mkdir((p), 0777)
#endif

static const char *g_root = "out/card";
static FILE *g_in;                  /* the one open read stream (plat.h: one at a time) */
static char  g_last_path[64];       /* the path string of the last card call, as the module gave it */
static int   g_calls;               /* card calls, any kind */
static int   g_calls_bad_path;      /* card calls whose path was not exactly NAV_STORE_PATH */
static int   g_opens;               /* p_fopen calls (evidence for "1 read per load, 2 per save") */
static int   g_write_mode;          /* 0 normal, 1 fail, 2 "successful" write that keeps n-1 bytes */

/* ---- the card, as far as the module is concerned ---------------------------------- */

static int card_path(const char *p, char *out, unsigned cap)
{
    unsigned i, b = 0, n = 0;
    char tmp[64];

    for (i = 0; i + 1u < sizeof tmp && p[i]; i++) tmp[i] = p[i];
    tmp[i] = 0;
    for (i = 0; i + 1u < sizeof g_last_path && tmp[i]; i++) g_last_path[i] = tmp[i];
    g_last_path[i] = 0;
    g_calls++;
    if (strcmp(g_last_path, NAV_STORE_PATH) != 0) g_calls_bad_path++;

    for (i = 0; p[i]; i++)
        if (p[i] == '\\' || p[i] == '/') b = i + 1u;      /* basename: the card root replaces a: */
    for (i = 0; g_root[i] && n + 1u < cap; i++) out[n++] = g_root[i];
    if (n + 1u < cap) out[n++] = '/';
    for (i = b; p[i] && n + 1u < cap; i++) out[n++] = p[i];
    out[n] = 0;
    return (int)n;
}

int p_fopen(const char *path)
{
    char f[512];
    if (g_in) { fclose(g_in); g_in = 0; }                 /* plat_gx9.c:65-70 does exactly this */
    card_path(path, f, (unsigned)sizeof f);
    g_opens++;
    g_in = fopen(f, "rb");
    return g_in ? 0 : -1;
}
int p_fread(void *dst, unsigned len)
{
    if (!g_in) return -1;
    return (int)fread(dst, 1u, (size_t)len, g_in);
}
void p_fclose(void) { if (g_in) { fclose(g_in); g_in = 0; } }

int p_file_read(const char *path, void *dst, unsigned max)
{
    char f[512];
    FILE *o;
    size_t n;
    card_path(path, f, (unsigned)sizeof f);
    o = fopen(f, "rb");
    if (!o) return -1;
    n = fread(dst, 1u, (size_t)max, o);
    fclose(o);
    return (int)n;
}

int p_file_write(const char *path, const void *src, unsigned len)
{
    char f[512];
    FILE *o;

    if (g_write_mode == 1) { card_path(path, f, (unsigned)sizeof f); return -1; }   /* card full */
    card_path(path, f, (unsigned)sizeof f);
    o = fopen(f, "wb");                                  /* mode 1 == truncate (PAYLOAD-RULES 8) */
    if (!o) return -1;
    if (g_write_mode == 2) {                              /* the lie the read-back exists to catch */
        unsigned n = len ? len - 1u : 0u;
        if (n) fwrite(src, 1u, (size_t)n, o);
        fclose(o);
        return (int)len;
    }
    if (fwrite(src, 1u, (size_t)len, o) != (size_t)len) { fclose(o); return -1; }
    fclose(o);
    return (int)len;
}

/* ---- direct card access for the test itself (bypasses the module) ------------------ */

static void card_put(const void *p, unsigned n)
{
    char f[512];
    FILE *o;
    card_path(NAV_STORE_PATH, f, (unsigned)sizeof f);
    o = fopen(f, "wb");
    if (!o) { printf("card_put: cannot open %s\n", f); exit(2); }
    if (n) fwrite(p, 1u, (size_t)n, o);
    fclose(o);
}
static void card_rm(void)
{
    char f[512];
    card_path(NAV_STORE_PATH, f, (unsigned)sizeof f);
    remove(f);
}
static unsigned card_read(unsigned char *b, unsigned cap)
{
    char f[512];
    FILE *o;
    size_t n;
    card_path(NAV_STORE_PATH, f, (unsigned)sizeof f);
    o = fopen(f, "rb");
    if (!o) return 0xffffffffu;                           /* "no file", distinct from 0 bytes */
    n = fread(b, 1u, (size_t)cap, o);
    fclose(o);
    return (unsigned)n;
}
static void card_dir(void)
{
    char p[512];
    unsigned i, n = 0;

    for (i = 0; g_root[i] && n + 1u < sizeof p; i++) p[n++] = g_root[i];
    p[n] = 0;
    for (i = 1; i < n; i++)
        if (p[i] == '/' || p[i] == '\\') { p[i] = 0; mk1(p); p[i] = '/'; }
    mk1(p);
}

/* ---- assertions ------------------------------------------------------------------ */

static int g_pass, g_fail;

static void ck(int ok, const char *what, int line)
{
    if (ok) { g_pass++; printf("  [PASS] %s\n", what); }
    else    { g_fail++; printf("  [FAIL] %s   (line %d)\n", what, line); }
}
#define CK(c, what) ck((c) ? 1 : 0, (what), __LINE__)

static int eq(const unsigned char *b, unsigned n, const char *s)
{
    unsigned i, m = 0;
    while (s[m]) m++;
    if (n != m) return 0;
    for (i = 0; i < n; i++) if (b[i] != (unsigned char)s[i]) return 0;
    return 1;
}
static int has(const unsigned char *b, unsigned n, const char *s)
{
    unsigned i, j, m = 0;
    while (s[m]) m++;
    if (m == 0u || m > n) return 0;
    for (i = 0; i + m <= n; i++) {
        for (j = 0; j < m; j++) if (b[i + j] != (unsigned char)s[j]) break;
        if (j == m) return 1;
    }
    return 0;
}

static unsigned char B1[4096], B2[4096];

/* ---- T1 .. T8 -------------------------------------------------------------------- */

static void t1_empty_card(void)
{
    unsigned n;

    printf("T1  empty card (a:\\NOVAUI.CFG does not exist)\n");
    card_rm();
    nav_store_load();
    CK(nav_store_get(0) == 0u && nav_store_get(1) == 0u &&
       nav_store_get(2) == 1u && nav_store_get(3) == 0u, "T1 missing file -> defaults 0/0/1/0");
    CK(nav_store_dirty() == 0, "T1 a load with no file is not an unsaved change");
    CK(nav_store_save() == 0, "T1 save on an empty card succeeds");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(eq(B1, n, "LANG_IDX=0\nMENU_STYLE=0\nS9_GUIDE=1\nACCENT=0\n"),
       "T1 the file now holds exactly the four keys, one per line");
    CK(nav_store_dirty() == 0, "T1 a successful save clears dirty");
    nav_store_load();
    CK(nav_store_get(2) == 1u && nav_store_get(0) == 0u, "T1 reload reads the saved values back");
}

static void t2_preserve_other_lines(void)
{
    static const char *old = "LANG=zh\n# \xe6\xb3\xa8\xe9\x87\x8a\xef\xbc\x9a\xe5\x88\xab\xe7\x9a\x84\xe6\xa8\xa1\xe5\x9d\x97\xe7\x9a\x84\xe8\xa1\x8c\nTHEME=2\n\nACCENT=2\n";
    static const char *want = "LANG=zh\n# \xe6\xb3\xa8\xe9\x87\x8a\xef\xbc\x9a\xe5\x88\xab\xe7\x9a\x84\xe6\xa8\xa1\xe5\x9d\x97\xe7\x9a\x84\xe8\xa1\x8c\nTHEME=2\n\nACCENT=2\nLANG_IDX=7\nMENU_STYLE=0\nS9_GUIDE=1\n";
    unsigned n;

    printf("T2  existing file with LANG=zh, a UTF-8 comment and a blank line\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    CK(nav_store_get(3) == 2u, "T2 ACCENT=2 is read from the file");
    CK(nav_store_get(0) == 0u && nav_store_get(1) == 0u && nav_store_get(2) == 1u,
       "T2 the keys that are absent keep their defaults");
    nav_store_set(0, 7);
    CK(nav_store_dirty() == 1, "T2 set() marks the store dirty");
    CK(nav_store_save() == 0, "T2 save succeeds");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(has(B1, n, "LANG=zh\n"), "T2 LANG=zh survives, unchanged");
    CK(has(B1, n, "# \xe6\xb3\xa8\xe9\x87\x8a\xef\xbc\x9a"), "T2 the UTF-8 comment survives");
    CK(has(B1, n, "THEME=2\n"), "T2 an unrelated key survives");
    CK(eq(B1, n, want), "T2 the whole file is exactly: old lines verbatim + our four lines");
    nav_store_load();
    CK(nav_store_get(0) == 7u && nav_store_get(3) == 2u && nav_store_get(2) == 1u,
       "T2 a reload sees both the new value and the untouched ones");
}

static void t3_out_of_range(void)
{
    static const char *old = "LANG_IDX=99\nACCENT=9\nMENU_STYLE=1\nS9_GUIDE=1\n";
    static const char *want = "LANG_IDX=0\nACCENT=0\nMENU_STYLE=1\nS9_GUIDE=1\n";
    static const char *odd = "ACCENT=\nLANG_IDX=abc\nMENU_STYLE= 1 \n";
    unsigned n;

    printf("T3  values out of range / not a number\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    CK(nav_store_get(0) == 0u, "T3 LANG_IDX=99 is outside 0..19 -> default 0");
    CK(nav_store_get(3) == 0u, "T3 ACCENT=9 is outside 0..3 -> default 0");
    CK(nav_store_get(1) == 1u && nav_store_get(2) == 1u,
       "T3 the valid keys in the same file are still honoured (per-key fail-closed, not whole-file)");
    CK(nav_store_save() == 0, "T3 save rewrites the two bad lines");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(eq(B1, n, want), "T3 the file is repaired in place (same order, valid values)");

    card_put(odd, (unsigned)strlen(odd));
    nav_store_load();
    CK(nav_store_get(3) == 0u && nav_store_get(0) == 0u && nav_store_get(1) == 1u,
       "T3 empty / non-numeric values -> default; surrounding spaces are accepted");
}

static void t4_damaged(void)
{
    static const unsigned char junk[] = { 0x00, 0xff, 0xfe, 0x01, 'A', 'C', 'C', 'E', 'N', 'T', 0x00,
                                          '\n', '#', 'x', '\n', 0x00, 0x7f };
    static const char *whole = "LANG_IDX=1\nACCENT=2\nMENU_STYLE=1\n";
    unsigned char big[2100];
    unsigned n, i;

    printf("T4  truncated / binary garbage / oversized\n");
    card_put(whole, (unsigned)strlen(whole) - 6u);         /* the last line is cut mid-key, no newline */
    nav_store_load();
    CK(nav_store_get(0) == 1u && nav_store_get(3) == 2u && nav_store_get(1) == 0u,
       "T4 a file cut off mid-line does not crash: the complete keys are used, the cut one defaults");
    CK(nav_store_save() == 0, "T4 save repairs the truncated file");
    nav_store_load();
    CK(nav_store_get(0) == 1u && nav_store_get(3) == 2u && nav_store_get(1) == 0u,
       "T4 the repaired file reads back the same values");

    card_put(junk, (unsigned)sizeof junk);
    nav_store_load();
    CK(nav_store_get(0) == 0u && nav_store_get(1) == 0u &&
       nav_store_get(2) == 1u && nav_store_get(3) == 0u, "T4 binary garbage -> defaults, no crash");
    CK(nav_store_save() == 0, "T4 save on a garbage file still succeeds");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(has(B1, n, "LANG_IDX=0\n") && has(B1, n, "ACCENT=0\n"),
       "T4 the four canonical lines are in the file");
    nav_store_load();
    CK(nav_store_get(0) == 0u && nav_store_get(2) == 1u, "T4 the file round-trips after the repair");

    for (i = 0; i < (unsigned)sizeof big; i++) big[i] = (unsigned char)('x');   /* 2100 B, no newline */
    card_put(big, (unsigned)sizeof big);
    nav_store_load();
    CK(nav_store_get(2) == 1u, "T4 a 2 KiB file -> defaults, no crash");
    CK(nav_store_save() == -1, "T4 save refuses a file it cannot hold (never truncates it)");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(n == (unsigned)sizeof big, "T4 the oversized file is untouched");

    card_put(big, 1023u);                                 /* fits the read buffer, not the rewrite */
    nav_store_load();
    CK(nav_store_save() == -1, "T4 a 1023 B file (fits the read, not the rewrite) -> save -1");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(n == 1023u, "T4 ... and that file is untouched too");
}

static void t5_idempotent(void)
{
    static const char *old = "LANG=zh\nACCENT=1\n";
    unsigned n1, n2;

    printf("T5  two saves in a row\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    nav_store_set(2, 0);
    CK(nav_store_save() == 0, "T5 first save succeeds");
    n1 = card_read(B1, (unsigned)sizeof B1);
    CK(nav_store_save() == 0, "T5 second save succeeds");
    n2 = card_read(B2, (unsigned)sizeof B2);
    CK(n1 == n2 && n1 != 0xffffffffu && memcmp(B1, B2, n1) == 0,
       "T5 the second save produces byte-identical content (idempotent)");
}

static void t6_set_get_dirty(void)
{
    static const char *old = "ACCENT=2\n";

    printf("T6  get/set/dirty semantics and the range table\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    CK(nav_store_dirty() == 0, "T6 a fresh load is not dirty");
    nav_store_set(1, 1);
    CK(nav_store_get(1) == 1u && nav_store_dirty() == 1, "T6 set() changes the value and marks dirty");
    nav_store_set(1, 0);
    CK(nav_store_dirty() == 0, "T6 setting a value back to the saved one clears dirty");
    nav_store_set(3, 4);
    CK(nav_store_get(3) == 2u && nav_store_dirty() == 0,
       "T6 a value above the range is ignored, not clamped");
    nav_store_set(9, 1);
    CK(nav_store_dirty() == 0, "T6 an index above NAV_STORE_N is ignored");
    nav_store_set(0, 19);
    CK(nav_store_get(0) == 19u && nav_store_dirty() == 1, "T6 the top of the range is accepted");
    CK(nav_store_get(99) == 0u, "T6 get() out of range answers 0, it does not read out of bounds");
    CK(nav_store_dirty() != 0, "T6 get() does not touch dirty");
    nav_store_set(0, 20);
    CK(nav_store_get(0) == 19u, "T6 LANG_IDX=20 is refused (max is 19)");
    CK(nav_store_save() == 0, "T6 save succeeds");
    nav_store_load();
    CK(nav_store_get(0) == 19u && nav_store_get(3) == 2u, "T6 the saved values come back");
}

static void t7_save_failure(void)
{
    static const char *old = "LANG_IDX=3\n";
    static const char *old_want = "LANG_IDX=3\n";
    unsigned n;

    printf("T7  a save that fails must not change anything\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    nav_store_set(2, 0);
    CK(nav_store_dirty() == 1, "T7 dirty before the failed save");
    g_write_mode = 1;                                     /* the card refuses the write */
    CK(nav_store_save() == -1, "T7 a write error -> save returns -1");
    CK(nav_store_get(2) == 0u && nav_store_get(0) == 3u, "T7 the in-memory values are unchanged");
    CK(nav_store_dirty() == 1, "T7 dirty is still 1 (the change is still unsaved)");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(eq(B1, n, old_want), "T7 the card file is unchanged");

    g_write_mode = 2;                                     /* the card claims success, keeps n-1 bytes */
    CK(nav_store_save() == -1, "T7 a write that the read-back does not match -> -1");
    CK(nav_store_dirty() == 1, "T7 ... and dirty stays 1");

    g_write_mode = 0;
    CK(nav_store_save() == 0, "T7 the retry after the failure succeeds");
    CK(nav_store_dirty() == 0, "T7 ... and clears dirty");
    nav_store_load();
    CK(nav_store_get(0) == 3u && nav_store_get(2) == 0u, "T7 the retried save kept every value");
}

/* T9: 200 files of pseudo-random bytes from a FIXED seed -- deterministic, so a failure here is
 * reproducible.  The invariant is not "it looks right" but: the values are always inside the range
 * table, save() only ever answers 0 or -1, and a successful save round-trips through load(). */
static unsigned g_seed = 12345u;
static unsigned rnd(void)
{
    g_seed = g_seed * 1103515245u + 12345u;
    return (g_seed >> 16) & 0x7fffu;
}

static void t9_fuzz(void)
{
    static const char *alphabet = "LANG_IDX=MENU_STYLE=S9_GUIDE=ACCENT=0123456789\n# ";
    unsigned char f[1200];
    unsigned it, i, k, ok = 0, refused = 0, bad = 0, n;

    printf("T9  200 pseudo-random files (fixed seed)\n");
    for (it = 0; it < 200u; it++) {
        int saved;
        n = rnd() % 1200u;
        for (i = 0; i < n; i++) {
            unsigned r = rnd() & 3u;
            if (r == 0u)      f[i] = (unsigned char)(rnd() & 0xffu);
            else if (r == 1u) f[i] = (unsigned char)'\n';
            else if (r == 2u) f[i] = (unsigned char)('A' + (rnd() % 26u));
            else              f[i] = (unsigned char)alphabet[rnd() % 49u];
        }
        card_put(f, n);
        nav_store_load();
        for (k = 0; k < NAV_STORE_N; k++)
            if (nav_store_get(k) > nav_store_max(k)) bad++;
        saved = nav_store_save();
        if (saved == 0) {
            unsigned want[NAV_STORE_N];
            for (k = 0; k < NAV_STORE_N; k++) want[k] = nav_store_get(k);
            nav_store_load();
            for (k = 0; k < NAV_STORE_N; k++)
                if (nav_store_get(k) != want[k]) bad++;
            ok++;
        } else if (saved == -1) {
            refused++;
        } else {
            bad++;
        }
    }
    CK(ok + refused == 200u, "T9 every save answered 0 or -1, never anything else");
    CK(bad == 0, "T9 no crash, every value in range, every successful save round-trips");
    printf("      %u saved+round-tripped, %u refused (file too big to rewrite)\n", ok, refused);
}

static int is_83(const char *s)
{
    unsigned i, a = 0, b = 0, dot = 0, n = 0;
    while (s[n]) n++;
    for (i = 0; i < n; i++) {
        char c = s[i];
        if (c == '.') { if (dot) return 0; dot = 1; continue; }
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_')) return 0;
        if (dot) b++; else a++;
    }
    return dot == 1 && a >= 1u && a <= 8u && b >= 1u && b <= 3u && n <= 12u;
}

static void t8_card_contract(void)
{
    int before;

    printf("T8  the card contract (path, 8.3 name, how many reads)\n");
    card_put("ACCENT=1\n", 9u);
    g_opens = 0;
    nav_store_load();
    CK(g_opens == 1, "T8 load() opens the file exactly once");
    g_opens = 0;
    CK(nav_store_save() == 0, "T8 save succeeds");
    CK(g_opens == 2, "T8 save() reads twice: the old file, then the read-back");
    CK(g_calls_bad_path == 0, "T8 every card call used exactly \"a:\\\\NOVAUI.CFG\"");
    CK(strcmp(NAV_STORE_PATH, "a:\\NOVAUI.CFG") == 0, "T8 NAV_STORE_PATH is a:\\NOVAUI.CFG");
    CK(is_83("NOVAUI.CFG"), "T8 NOVAUI.CFG is a legal 8.3 name (6+3, upper case)");
    before = g_calls;
    nav_store_get(0);
    nav_store_dirty();
    CK(g_calls == before, "T8 get()/dirty() do not touch the card");
}

/* T10: the end-to-end shape the menu integration will use -- an existing CFG with LANG=zh stays,
 * two values change, and the file a user would open on the card is readable. */
static void t10_demo_card(void)
{
    static const char *old =
        "LANG=zh\n# NOVA UI settings: the four keys below are written by nav_store.c\n";
    unsigned n;

    printf("T10 the card as a user sees it (LANG=zh kept, two values changed)\n");
    card_put(old, (unsigned)strlen(old));
    nav_store_load();
    nav_store_set(NAV_STORE_LANG, 3);                 /* e.g. the 4th language */
    nav_store_set(NAV_STORE_ACCENT, 2);
    CK(nav_store_save() == 0, "T10 save succeeds");
    n = card_read(B1, (unsigned)sizeof B1);
    CK(has(B1, n, "LANG=zh\n") && has(B1, n, "LANG_IDX=3\n") && has(B1, n, "ACCENT=2\n"),
       "T10 LANG=zh, LANG_IDX=3 and ACCENT=2 are all in the same file");
    nav_store_load();
    CK(nav_store_get(0) == 3u && nav_store_get(3) == 2u, "T10 the two changed values read back");
    printf("      --- a:\\NOVAUI.CFG ---\n");
    fwrite(B1, 1u, (size_t)n, stdout);
    printf("      --------------------\n");
}

int main(void)
{
    const char *env = getenv("NAV_CARD");
    if (env && *env) g_root = env;
    card_dir();
    printf("test_nav_store: card root = %s\n\n", g_root);

    t1_empty_card();
    t2_preserve_other_lines();
    t3_out_of_range();
    t4_damaged();
    t5_idempotent();
    t6_set_get_dirty();
    t7_save_failure();
    t8_card_contract();
    t9_fuzz();
    t10_demo_card();

    printf("\n%d assertions, %d failed\n", g_pass + g_fail, g_fail);
    if (g_fail) { printf("[FAIL] nav_store: %d of %d assertions failed\n", g_fail, g_pass + g_fail); return 1; }
    printf("[PASS] nav_store: %d/%d assertions\n", g_pass, g_pass);
    return 0;
}
