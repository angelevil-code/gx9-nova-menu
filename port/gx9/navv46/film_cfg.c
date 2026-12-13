/* film_cfg.c -- see film_cfg.h.  The file-rewrite idiom is nav_store.c's / lut_cfg.c's: read the
 * whole file, substitute only our keys, append the missing ones, write once, read back and compare.
 * No libc, no heap; every loop is bounded by a constant or by a buffer index that advances.
 */
#include "film_cfg.h"

static u8 g_rd[FILM_CFG_BUF];
static u8 g_wr[FILM_CFG_BUF];
static u8 g_rb[FILM_CFG_BUF];

volatile unsigned film_cfg_stats[4];

#define PF_NOFILE (-2)

static u8 lo(u8 c) { return (c >= 'A' && c <= 'Z') ? (u8)(c + 32) : c; }

static int keych(u8 c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
}

static int name_eq(const u8 *b, unsigned n, const char *nm)
{
    unsigned i;
    for (i = 0; i < n; i++) {
        if (!nm[i]) return 0;
        if (lo(b[i]) != lo((u8)nm[i])) return 0;
    }
    return nm[i] == 0;
}

/* identify one line: -1 not ours, 0 = LOOK, 1 = LUTSTR; value spans [*vs,*ve) */
static int line_key(const u8 *b, unsigned s, unsigned e, unsigned *vs, unsigned *ve)
{
    unsigned i = s, k, j;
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
    if (name_eq(b + i, k - i, FILM_LOOK_KEY)) return 0;
    if (name_eq(b + i, k - i, "LUTSTR")) return 1;
    return -1;
}

/* decimal 0..11, trailing blanks/CR allowed; anything else is rejected */
static int parse_look(const u8 *b, unsigned s, unsigned e, unsigned *out)
{
    unsigned v = 0, nd = 0, i;
    while (e > s && (b[e - 1u] == ' ' || b[e - 1u] == '\t' || b[e - 1u] == '\r')) e--;
    while (s < e && (b[s] == ' ' || b[s] == '\t')) s++;
    if (s >= e) return 0;
    for (i = s; i < e; i++) {
        if (b[i] < '0' || b[i] > '9') return 0;
        if (nd >= 2u) return 0;                       /* at most two digits: 0..11 */
        v = v * 10u + (unsigned)(b[i] - '0');
        nd++;
    }
    if (!nd || v >= FILM_LOOKS) return 0;
    *out = v;
    return 1;
}

static int read_file(void)
{
    int n = p_file_read(FILM_CFG_PATH, g_rd, FILM_CFG_BUF);
    if (n == PF_NOFILE) return PF_NOFILE;
    if (n < 0) return -1;
    if ((unsigned)n >= FILM_CFG_BUF) return -1;
    return n;
}

int film_cfg_read_look(void)
{
    unsigned s, e, vs, ve, v;
    int n = read_file();
    film_cfg_stats[0]++;
    if (n < 0) { film_cfg_stats[1]++; return -1; }
    s = 0;
    while (s < (unsigned)n) {
        e = s;
        while (e < (unsigned)n && g_rd[e] != '\n') e++;
        if (line_key(g_rd, s, e, &vs, &ve) == 0 && parse_look(g_rd, vs, ve, &v)) return (int)v;
        s = e + 1u;
    }
    return -1;
}

static int put(unsigned *at, u8 c)
{
    if (*at >= FILM_CFG_BUF) return 0;
    g_wr[(*at)++] = c;
    return 1;
}

static int put_key(unsigned *at, const char *k, unsigned v)
{
    unsigned i;
    for (i = 0; k[i]; i++) if (!put(at, (u8)k[i])) return 0;
    if (!put(at, '=')) return 0;
    if (v >= 10u) {                       /* 10 and 11 are two digits: LUTSEL is 0..11 */
        if (!put(at, (u8)('0' + v / 10u))) return 0;
    }
    if (!put(at, (u8)('0' + v % 10u))) return 0;
    return put(at, '\n');
}

int film_cfg_write_look(unsigned look)
{
    unsigned s, e, vs, ve, at = 0;
    int n, seen_look = 0, seen_rung = 0;

    if (look >= FILM_LOOKS) return -1;
    n = read_file();
    if (n < 0 && n != PF_NOFILE) return -1;          /* unreadable/oversized: never truncate it */
    if (n < 0) n = 0;

    s = 0;
    while (s < (unsigned)n) {
        unsigned k;
        e = s;
        while (e < (unsigned)n && g_rd[e] != '\n') e++;
        {
            int which = line_key(g_rd, s, e, &vs, &ve);
            if (which == 0 && !seen_look) {
                if (!put_key(&at, FILM_LOOK_KEY, look)) return -1;
                seen_look = 1;
            } else if (which == 1 && !seen_rung) {
                if (!put_key(&at, "LUTSTR", FILM_RUNG)) return -1;
                seen_rung = 1;
            } else {
                for (k = s; k < e; k++) if (!put(&at, g_rd[k])) return -1;
                if (e < (unsigned)n) { if (!put(&at, '\n')) return -1; }
            }
            (void)vs; (void)ve;
        }
        s = e + 1u;
    }
    if (!seen_look) {
        if (at && g_wr[at - 1u] != '\n') { if (!put(&at, '\n')) return -1; }
        if (!put_key(&at, FILM_LOOK_KEY, look)) return -1;
    }
    if (!seen_rung) {
        if (at && g_wr[at - 1u] != '\n') { if (!put(&at, '\n')) return -1; }
        if (!put_key(&at, "LUTSTR", FILM_RUNG)) return -1;
    }

    if (p_file_write(FILM_CFG_PATH, g_wr, at) != (int)at) { film_cfg_stats[3]++; return -1; }
    if (p_file_read(FILM_CFG_PATH, g_rb, FILM_CFG_BUF) != (int)at) { film_cfg_stats[3]++; return -1; }
    for (s = 0; s < at; s++) if (g_rb[s] != g_wr[s]) { film_cfg_stats[3]++; return -1; }
    film_cfg_stats[2]++;
    return 0;
}
