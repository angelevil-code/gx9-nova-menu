/* lut_cfg.c -- see lut_cfg.h.  The file-rewrite idiom is nav_store.c's (port/gx9/navlib), reduced to
 * one key: read everything, substitute only our line, append it when missing, write once, read back.
 * No libc, no heap, every loop bounded by a constant or by an index that advances through a buffer
 * of known length.
 */
#include "lut_cfg.h"

#define LUT_N 5u                       /* rungs 0..4 (0/25/50/75/100 percent)                  */

static u8 g_rd[LUT_CFG_BUF];           /* the file as it is on the card                        */
static u8 g_wr[LUT_CFG_BUF];           /* the file we are about to write                       */
static u8 g_rb[LUT_CFG_BUF];           /* the read-back                                        */

volatile unsigned lut_cfg_stats[4];    /* loads, load_failures, saves, save_failures           */

/* p_file_read's negative codes (plat_gx9.c): -2 = no such file, -3 = read error.  The difference
 * matters HERE: "no file" is a fresh card we may create, "read error" is a file we must not touch. */
#define PF_NOFILE (-2)

/* ---- tiny helpers (no libc anywhere) ------------------------------------------------------ */
static u8 lo(u8 c) { return (c >= 'A' && c <= 'Z') ? (u8)(c + 32) : c; }

static int keych(u8 c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}

/* whole-key compare, ASCII case-insensitive, NO prefix match ("LANG" never equals "LANG_IDX") */
static int name_eq(const u8 *b, unsigned n, const char *nm)
{
    unsigned i;
    for (i = 0; i < n; i++) {
        if (!nm[i]) return 0;
        if (lo(b[i]) != lo((u8)nm[i])) return 0;
    }
    return nm[i] == 0;
}

/* decimal 0..4, trailing blanks/CR allowed; anything else is rejected */
static int parse_rung(const u8 *b, unsigned s, unsigned e, unsigned *out)
{
    unsigned v = 0, nd = 0, i;
    while (e > s && (b[e - 1u] == ' ' || b[e - 1u] == '\t' || b[e - 1u] == '\r')) e--;
    while (s < e && (b[s] == ' ' || b[s] == '\t')) s++;
    if (s >= e) return 0;
    for (i = s; i < e; i++) {
        if (b[i] < '0' || b[i] > '9') return 0;
        if (nd >= 3u) return 0;
        v = v * 10u + (unsigned)(b[i] - '0');
        nd++;
    }
    if (nd == 0u || v >= LUT_N) return 0;
    *out = v;
    return 1;
}

/* Identify one line [s,e): 1 = it is our key, value spans [*vs,*ve); 0 = not ours (copy verbatim).
 * Never more than 16 key bytes are examined. */
static int line_key(const u8 *b, unsigned s, unsigned e, unsigned *vs, unsigned *ve)
{
    unsigned i = s, k, j;
    while (i < e && (b[i] == ' ' || b[i] == '\t')) i++;
    if (i >= e || b[i] == '#') return 0;
    k = i;
    for (j = 0; j < 16u && k < e && keych(b[k]); j++, k++) { }
    if (k == i) return 0;
    j = k;
    while (j < e && (b[j] == ' ' || b[j] == '\t')) j++;
    if (j >= e || b[j] != '=') return 0;
    j++;
    while (j < e && (b[j] == ' ' || b[j] == '\t')) j++;
    *vs = j;
    *ve = e;
    return name_eq(b + i, k - i, LUT_CFG_KEY);
}

/* read the whole file: >= 0 length, PF_NOFILE when absent, -1 unusable (error / larger than buf) */
static int read_file(void)
{
    int n = p_file_read(LUT_CFG_PATH, g_rd, LUT_CFG_BUF);
    if (n == PF_NOFILE) return PF_NOFILE;
    if (n < 0) return -1;
    if ((unsigned)n >= LUT_CFG_BUF) return -1;     /* could be larger: never treat as complete */
    return n;
}

/* ---- read ------------------------------------------------------------------------------- */
int lut_cfg_read_rung(void)
{
    unsigned s, e, vs, ve, v;
    int n = read_file();
    lut_cfg_stats[0]++;
    if (n < 0) { lut_cfg_stats[1]++; return -1; }
    s = 0;
    while (s < (unsigned)n) {
        e = s;
        while (e < (unsigned)n && g_rd[e] != '\n') e++;
        if (line_key(g_rd, s, e, &vs, &ve) && parse_rung(g_rd, vs, ve, &v)) return (int)v;
        s = e + 1u;
    }
    return -1;                       /* absent or unusable: the caller keeps its default */
}

/* ---- write ------------------------------------------------------------------------------ */
static int put(unsigned *at, u8 c)
{
    if (*at >= LUT_CFG_BUF) return 0;
    g_wr[(*at)++] = c;
    return 1;
}

static int put_key(unsigned *at, unsigned rung)
{
    static const char *k = LUT_CFG_KEY;
    unsigned i;
    for (i = 0; k[i]; i++) if (!put(at, (u8)k[i])) return 0;
    if (!put(at, '=')) return 0;
    if (!put(at, (u8)('0' + rung))) return 0;
    return put(at, '\n');
}

int lut_cfg_write_rung(unsigned rung)
{
    unsigned s, e, vs, ve, at = 0, replaced = 0;
    int n;

    if (rung >= LUT_N) return -1;                    /* never invent a rung we would reject     */
    n = read_file();
    if (n < 0 && n != PF_NOFILE) return -1;          /* unreadable/oversized: do not touch it    */
    if (n < 0) n = 0;                                /* fresh card: create the file below        */

    s = 0;
    while (s < (unsigned)n) {
        unsigned k;
        e = s;
        while (e < (unsigned)n && g_rd[e] != '\n') e++;
        if (!replaced && line_key(g_rd, s, e, &vs, &ve)) {
            /* rewrite the whole line so the reader's spelling is stable even if the card held
             * "lutstr = 3"; everything else in the file is copied byte for byte. */
            (void)vs; (void)ve;
            if (!put_key(&at, rung)) return -1;
            replaced = 1;
        } else {
            for (k = s; k < e; k++) if (!put(&at, g_rd[k])) return -1;
            if (e < (unsigned)n) { if (!put(&at, '\n')) return -1; }
        }
        s = e + 1u;
    }
    if (!replaced) {
        if (at && g_wr[at - 1u] != '\n') { if (!put(&at, '\n')) return -1; }
        if (!put_key(&at, rung)) return -1;
    }

    if (p_file_write(LUT_CFG_PATH, g_wr, at) != (int)at) { lut_cfg_stats[3]++; return -1; }
    if (p_file_read(LUT_CFG_PATH, g_rb, LUT_CFG_BUF) != (int)at) { lut_cfg_stats[3]++; return -1; }
    for (s = 0; s < at; s++) if (g_rb[s] != g_wr[s]) { lut_cfg_stats[3]++; return -1; }
    lut_cfg_stats[2]++;
    return 0;
}
