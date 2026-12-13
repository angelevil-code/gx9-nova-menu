/* p23_page.c -- camera pages 2 and 3 as preview-only menu pages.  See p23_page.h for WHY.
 *
 * This file contains exactly ONE firmware call: the level-1 OPEN recipe
 *   G_BLOCK{page,item,value=0,level=1,table=page's row table} -> p_call(0x04270043)
 * and it contains no field address at all.  It cannot write a camera setting even if it wanted to:
 * there is no level-2 call and no p_poke of a mirror byte.
 *
 * The recipe is page 0's (navset's), in the same order, with the page number and row table that the
 * page registry gives for pages 2 and 3 (0x05EB3610 / 0x05EB3358, grade A).  G_BLOCK is saved and
 * restored byte-for-byte around the call, as in page0_live.c.
 */
#include "p23_page.h"
#include "p23_fields.h"

#define P23_GBLOCK    0x0613B0E0u
#define P23_GSAVE     0x2Cu
#define P23_DISPATCH  0x04270042u

static int p23_l1_on = 1;
static u32 p23_l1_n;

#define P23_EVN 8
#define P23_EVL 48
static char p23_ev[P23_EVN][P23_EVL];
static int p23_evn, p23_evw;

static int put_s(char *d, int n, int cap, const char *s)
{
    int i = 0;
    while (s[i] && n < cap - 1) { d[n++] = s[i++]; }
    d[n] = 0;
    return n;
}

static int put_dec(char *d, int n, int cap, u32 v)
{
    char t[12];
    int k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + (int)(v % 10u)); v /= 10u; }
    for (i = k; i > 0 && n < cap - 1; i--) d[n++] = t[i - 1];
    d[n] = 0;
    return n;
}

static int put_hex4(char *d, int n, int cap, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 12; sh >= 0 && n < cap - 1; sh -= 4) d[n++] = hx[(v >> sh) & 15u];
    d[n] = 0;
    return n;
}

static void ev_put_l1(int page, u32 id)
{
    char *d;
    int n;
    if (p23_evn < P23_EVN) p23_evn++;
    d = p23_ev[p23_evw];
    n = put_s(d, 0, P23_EVL, "p23l1 pg=");
    n = put_dec(d, n, P23_EVL, (u32)page);
    n = put_s(d, n, P23_EVL, " id=");
    n = put_hex4(d, n, P23_EVL, id);
    n = put_s(d, n, P23_EVL, " lv=1 rel=1 unver=1");
    d[n] = 0;
    p23_evw = (p23_evw + 1) % P23_EVN;
}

void p23_set_l1(int on) { p23_l1_on = on ? 1 : 0; }
int  p23_l1(void) { return p23_l1_on; }

static const p23_item *tab(int page, int *n)
{
    if (page == P23_MENU_P2) { *n = P2_N; return P2F; }
    if (page == P23_MENU_P3) { *n = P3_N; return P3F; }
    *n = 0;
    return 0;
}

int p23_rows(int page)
{
    int n;
    (void)tab(page, &n);
    return n;
}

const char *p23_title(int page)
{
    if (page == P23_MENU_P2) return "Camera2";
    if (page == P23_MENU_P3) return "Camera3";
    return 0;
}

const char *p23_label(int page, int row)
{
    int n;
    const p23_item *t = tab(page, &n);
    return (t && row >= 0 && row < n) ? t[row].label : 0;
}

u16 p23_id(int page, int row)
{
    int n;
    const p23_item *t = tab(page, &n);
    return (t && row >= 0 && row < n) ? t[row].id : 0u;
}

const char *p23_help(void) { return "SET opens the camera's own menu"; }

int p23_open(int page, int row)
{
    u8 save[P23_GSAVE];
    const p23_item *t;
    u32 table, i;
    int n;
    if (!p23_l1_on) return 0;
    t = tab(page, &n);
    if (!t || row < 0 || row >= n) return 0;
    table = (page == P23_MENU_P2) ? P2_ROW_TABLE : P3_ROW_TABLE;
    for (i = 0; i < P23_GSAVE; i++) save[i] = p_peek8(P23_GBLOCK + i);
    p_poke8 (P23_GBLOCK + 0x0u, (u8)(page == P23_MENU_P2 ? P2_PAGEID : P3_PAGEID));
    p_poke16(P23_GBLOCK + 0x2u, t[row].id);
    p_poke16(P23_GBLOCK + 0x4u, 0u);
    p_poke8 (P23_GBLOCK + 0xau, 1u);          /* level 1 = the firmware's open handler */
    p_poke32(P23_GBLOCK + 0xcu, table);
    (void)p_call(P23_DISPATCH | 1u, 0u, 0u, 0u, 0u);
    for (i = 0; i < P23_GSAVE; i++) p_poke8(P23_GBLOCK + i, save[i]);
    p23_l1_n++;
    ev_put_l1(page == P23_MENU_P2 ? P2_PAGEID : P3_PAGEID, t[row].id);
    return 1;
}

u32 p23_stat_l1(void) { return p23_l1_n; }

void p23_log_reset(void)
{
    p23_evn = 0;
    p23_evw = 0;
    p23_ev[0][0] = 0;
}

int p23_log_text(char *dst, int cap)
{
    int n = 0, i, k;
    if (!p23_evn) { if (cap > 0) dst[0] = 0; return 0; }
    for (i = 0; i < p23_evn; i++) {
        k = (p23_evw - p23_evn + i + P23_EVN * 2) % P23_EVN;
        n = put_s(dst, n, cap, "\n");
        n = put_s(dst, n, cap, p23_ev[k]);
    }
    return n;
}
