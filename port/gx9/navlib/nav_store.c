/* nav_store.c -- the implementation behind nav_store.h.  Build contract and evidence:
 * reports/nav-store.md; run the gate with `sh port/gx9/navlib/build_nav_store.sh`.
 *
 * THE ONE RULE THAT SHAPES THIS FILE
 *   p_file_write() opens with mode 1, which TRUNCATES (PAYLOAD-RULES rule 8).  So a save that wrote
 *   only our four lines would delete `LANG=zh`, `THEME=2` and every comment on the card -- the file
 *   would look fine and the UI would come back in the wrong language.  save() is therefore:
 *
 *       read the whole old file (<= 1 KiB)  ->  copy it line by line, SUBSTITUTING only our four
 *       keys, and append the ones that were missing  ->  write the whole result back in ONE
 *       p_file_write  ->  read it back and compare byte for byte.
 *
 *   The read-back is not paranoia: it is the only way "return 0" can mean "the card now holds these
 *   bytes" instead of "the call returned".  Upstream does the same thing in repo/developer/src/feat.c
 *   (write_verified) for its own CFG.
 *
 * PAYLOAD-RULES COMPLIANCE
 *   - no libc: no memcpy/memset/strlen.  The only undefined symbols of the ARM object are the four
 *     card calls (the build script asserts this with llvm-nm).
 *   - every loop is bounded by a constant or by an index that strictly advances through a buffer of
 *     known length; no `while (*s) *p++ = *s++` (rule 2: clang miscompiles that to a dead loop).
 *   - no heap, no firmware call other than the five in plat.h, no callback into the payload.
 *   - 2 KiB of .bss, ~0 stack: both file buffers are static on purpose, so a save cannot spend the
 *     payload's stack budget.  Consequence, documented in the header: not reentrant.
 *   - fail-closed: an unreadable/oversized file is never truncated "to fix it"; save() refuses (-1).
 */
#include "nav_store.h"

/* The five card calls come from NOVA's platform contract.  plat.h is exactly what plat_gx9.h
 * re-exports (plat_gx9.h includes it on line 35) and it carries no firmware addresses, so the same
 * .c compiles for the payload and for the host test -- which implements the same five prototypes
 * from the same header, i.e. the test cannot accidentally test a different signature.
 * Build with -DNAV_STORE_PLAT_GX9=1 to include the payload's full platform header instead; the
 * build script compiles this file both ways so a breakage on the payload side shows up here. */
#if defined(NAV_STORE_PLAT_GX9)
#include "plat_gx9.h"
#else
#include "plat.h"
#endif

#define NAV_BUF 1024u   /* read buffer AND write buffer; the whole file must fit -> the 1 KiB budget */

/* index -> key name, range, default.  This table is the ONLY owner of the ranges: get/set/save all
 * read it, so the file, the menu and the loader cannot drift apart. */
static const char *const     k_name[NAV_STORE_N] = { "LANG_IDX", "MENU_STYLE", "S9_GUIDE", "ACCENT" };
static const unsigned char   k_max [NAV_STORE_N] = { 19u, 1u, 1u, 3u };
static const unsigned char   k_def [NAV_STORE_N] = { 0u, 0u, 1u, 0u };

static unsigned char g_val[NAV_STORE_N];     /* what get() returns */
static unsigned char g_saved[NAV_STORE_N];   /* what the card holds; dirty == (g_val != g_saved) */
static unsigned char g_rd[NAV_BUF];          /* the old file  (static: see the header) */
static unsigned char g_wr[NAV_BUF];          /* the new file */
static int           g_ready;                /* defaults are installed from the start, load() or not */

volatile unsigned nav_store_stats[5];        /* loads, load_failures, saves, save_failures, bytes */

/* ---- tiny helpers (no libc anywhere) ---------------------------------------------- */

static unsigned char lo(unsigned char c)
{
    return (c >= 'A' && c <= 'Z') ? (unsigned char)(c + 32) : c;
}

/* the characters a key may be made of -- the same set the existing CFG uses */
static int keych(unsigned char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}

/* whole-key compare, ASCII case-insensitive, NO prefix match.  The whole-key rule is what keeps
 * `LANG=zh` safe from `LANG_IDX=`: "LANG" is 4 bytes, "LANG_IDX" is 8, they never compare equal. */
static int name_eq(const unsigned char *b, unsigned n, const char *nm)
{
    unsigned i;
    for (i = 0; i < n; i++) {
        if (!nm[i]) return 0;
        if (lo(b[i]) != lo((unsigned char)nm[i])) return 0;
    }
    return nm[i] == 0;
}

/* Defaults until load() has run: the module is usable (and safe) from the first instruction. */
static void ensure(void)
{
    unsigned i;
    if (g_ready) return;
    g_ready = 1;
    for (i = 0; i < NAV_STORE_N; i++) { g_val[i] = k_def[i]; g_saved[i] = k_def[i]; }
}

/* Identify one line [s,e) of a CFG file (e points at the '\n' or at the end).
 *   >= 0 : one of our keys, its value spans [*vs,*ve)
 *   -1   : not ours -- comment, blank line, LANG=zh, THEME=2, lutbase.NAME=..., binary junk.
 *          Those are copied verbatim; we cannot tell "another module's key" from a damaged line, and
 *          deleting what we do not understand is the one thing this module must never do.
 * Bounded: at most 16 key bytes are examined, then it answers -1. */
static int line_key(const unsigned char *b, unsigned s, unsigned e, unsigned *vs, unsigned *ve)
{
    unsigned i = s, k, j, n;

    while (i < e && (b[i] == ' ' || b[i] == '\t')) i++;
    if (i >= e || b[i] == '#') return -1;
    k = i;
    for (j = 0; j < 16u && k < e && keych(b[k]); j++, k++) { }
    if (k == i) return -1;
    j = k;
    while (j < e && (b[j] == ' ' || b[j] == '\t')) j++;
    if (j >= e || b[j] != '=') return -1;
    j++;
    while (j < e && (b[j] == ' ' || b[j] == '\t')) j++;
    *vs = j;
    *ve = e;
    for (n = 0; n < NAV_STORE_N; n++)
        if (name_eq(b + i, k - i, k_name[n])) return (int)n;
    return -1;
}

/* decimal -> value.  Fail-closed: anything that is not a plain small number (empty, '-1', "abc",
 * "3.5", more than 5 digits) is REJECTED, and a rejected value means "keep the default". */
static int parse_u(const unsigned char *b, unsigned s, unsigned e, unsigned *out)
{
    unsigned v = 0, nd = 0, i;

    while (e > s && (b[e - 1u] == ' ' || b[e - 1u] == '\t' || b[e - 1u] == '\r')) e--;
    while (s < e && (b[s] == ' ' || b[s] == '\t')) s++;
    if (s >= e) return 0;
    for (i = s; i < e; i++) {
        if (b[i] < '0' || b[i] > '9') return 0;
        if (nd >= 5u) return 0;
        v = v * 10u + (unsigned)(b[i] - '0');
        nd++;
    }
    if (nd == 0u || v > 255u) return 0;          /* fits the byte we keep */
    *out = v;
    return 1;
}

/* ---- the card, read once into a bounded buffer ------------------------------------ */
/* 1 = read (n bytes, 0 allowed), 0 = no such file, -1 = larger than the buffer, -2 = read error.
 * The difference matters: "no file" is a fresh card (safe to create), while "-1/-2" is a file we
 * could not hold or could not trust -- save() must refuse to touch it. */
static int read_card(unsigned char *b, unsigned cap, unsigned *on)
{
    unsigned total = 0, guard;
    int k;

    *on = 0;
    if (p_fopen(NAV_STORE_PATH)) return 0;
    for (guard = 0; guard < 8u; guard++) {       /* bounded: each pass fills or ends the stream */
        if (total >= cap) break;
        k = p_fread(b + total, cap - total);
        if (k < 0) { p_fclose(); return -2; }    /* firmware error (0x8000xxxx): never guess */
        if (k == 0) break;                       /* end of file */
        total += (unsigned)k;
    }
    if (total >= cap) {                          /* buffer full -- is there a byte more? */
        unsigned char probe;
        if (p_fread(&probe, 1u) > 0) { p_fclose(); return -1; }
    }
    p_fclose();
    *on = total;
    return 1;
}

/* ---- "NAME=<value>\n" ------------------------------------------------------------ */
/* Bounded: every name is < 12 bytes, every stored value is <= 19 (2 digits), so at most 16 bytes
 * are written -- and the caller's remaining space is checked before the first one. */
static int put_kv(unsigned char *b, unsigned *o, unsigned k, unsigned v)
{
    unsigned i;

    if (k >= NAV_STORE_N) return -1;
    if (v > (unsigned)k_max[k]) return -1;       /* never write a value we would not read back */
    if (v > 99u) return -1;                      /* the format is at most two digits: refuse, never truncate */
    if (*o + 16u > NAV_BUF) return -1;
    for (i = 0; i < 12u; i++) {
        char c = k_name[k][i];
        if (!c) break;
        b[(*o)++] = (unsigned char)c;
    }
    if (i >= 12u) return -1;                     /* no key name that long: refuse rather than truncate */
    b[(*o)++] = '=';
    if (v >= 10u) b[(*o)++] = (unsigned char)('0' + (v / 10u) % 10u);
    b[(*o)++] = (unsigned char)('0' + v % 10u);
    b[(*o)++] = '\n';
    return 0;
}

/* old file -> new file.  0 and *on set, or -1 when it does not fit (nothing written yet, so the
 * caller can refuse cleanly).  Every non-our line is copied byte for byte, including '\r' of a CRLF
 * file; a last line that had no newline gets one so the file stays well formed and our appended keys
 * can never be glued onto the previous line. */
static int build(unsigned char *out, unsigned *on, const unsigned char *old, unsigned nold)
{
    unsigned o = 0, i = 0, guard, seen = 0, k;

    for (guard = 0; i < nold && guard < NAV_BUF; guard++) {
        unsigned s = i, e = i, vs, ve, need, t;
        int r;

        while (e < nold && old[e] != '\n') e++;
        r = line_key(old, s, e, &vs, &ve);
        if (r >= 0) {
            unsigned idx = (unsigned)r;
            if (!(seen & (1u << idx))) {         /* first occurrence wins, duplicates are merged */
                seen |= 1u << idx;
                if (put_kv(out, &o, idx, (unsigned)g_val[idx])) return -1;
            }
        } else {
            need = e - s;
            if (o + need + 1u > NAV_BUF) return -1;
            for (t = s; t < e; t++) out[o++] = old[t];
            out[o++] = '\n';
        }
        i = (e < nold) ? e + 1u : nold;
    }
    for (k = 0; k < NAV_STORE_N; k++)            /* four at most: the ones the file did not have */
        if (!(seen & (1u << k)))
            if (put_kv(out, &o, k, (unsigned)g_val[k])) return -1;
    *on = o;
    return 0;
}

/* ---- the five entry points -------------------------------------------------------- */

void nav_store_load(void)
{
    unsigned n = 0, i, guard, seen = 0;

    ensure();
    for (i = 0; i < NAV_STORE_N; i++) { g_val[i] = k_def[i]; g_saved[i] = k_def[i]; }
    nav_store_stats[0]++;
    if (read_card(g_rd, NAV_BUF, &n) != 1) { nav_store_stats[1]++; return; }   /* defaults stand */

    for (i = 0, guard = 0; i < n && guard < NAV_BUF; guard++) {
        unsigned s = i, e = i, vs, ve;
        int r;

        while (e < n && g_rd[e] != '\n') e++;
        r = line_key(g_rd, s, e, &vs, &ve);
        if (r >= 0) {
            unsigned idx = (unsigned)r, v;
            if (!(seen & (1u << idx))) {         /* same rule as save(): first occurrence wins */
                seen |= 1u << idx;
                /* out of range / unparsable -> this item keeps its default (a damaged key never
                 * takes the whole file down: ACCENT=9 must not lose a valid LANG_IDX=5) */
                if (parse_u(g_rd, vs, ve, &v) && v <= (unsigned)k_max[idx]) {
                    g_val[idx]   = (unsigned char)v;
                    g_saved[idx] = (unsigned char)v;
                }
            }
        }
        i = (e < n) ? e + 1u : n;
    }
}

unsigned nav_store_get(unsigned idx)
{
    ensure();
    return (idx < NAV_STORE_N) ? (unsigned)g_val[idx] : 0u;
}

void nav_store_set(unsigned idx, unsigned v)
{
    ensure();
    if (idx >= NAV_STORE_N) return;              /* out of range: no effect, no dirty bit */
    if (v > (unsigned)k_max[idx]) return;        /* fail-closed: the table owns the range, not the menu */
    g_val[idx] = (unsigned char)v;
}

int nav_store_dirty(void)
{
    unsigned i;

    ensure();
    for (i = 0; i < NAV_STORE_N; i++)
        if (g_val[i] != g_saved[i]) return 1;
    return 0;
}

int nav_store_save(void)
{
    unsigned nold = 0, nn = 0, i;
    int r;

    ensure();
    r = read_card(g_rd, NAV_BUF, &nold);
    if (r < 0) { nav_store_stats[3]++; return -1; }          /* oversized/unreadable: refuse, keep it */
    if (build(g_wr, &nn, (r == 1) ? g_rd : 0, (r == 1) ? nold : 0)) { nav_store_stats[3]++; return -1; }
    if (nn == 0u || nn > NAV_BUF) { nav_store_stats[3]++; return -1; }
    if (p_file_write(NAV_STORE_PATH, g_wr, nn) != (int)nn) { nav_store_stats[3]++; return -1; }
    nav_store_stats[4] += nn;
    /* read back: 0 now means "the card holds exactly these bytes", not "the call returned" */
    if (read_card(g_rd, NAV_BUF, &nold) != 1 || nold != nn) { nav_store_stats[3]++; return -1; }
    for (i = 0; i < nn; i++)
        if (g_rd[i] != g_wr[i]) { nav_store_stats[3]++; return -1; }
    for (i = 0; i < NAV_STORE_N; i++) g_saved[i] = g_val[i];  /* only here do the two become equal */
    nav_store_stats[2]++;
    return 0;
}
