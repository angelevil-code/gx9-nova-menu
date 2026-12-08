/* ui.c -- ONE static NOVA menu page, built out of upstream NOVA's own page model and renderer.
 *
 * WHAT THIS IS (and what it is not)
 *   The "one page" closure of NOVA's UI: the real `page`/`item` structures of
 *   repo/developer/src/menu.h (filled exactly like repo/developer/src/pages.c) drawn by a ~230-line
 *   transcription of menu.c's draw_page()/prow()/preview_item() against the unchanged gfx.c API.
 *   menu.c itself (1420 lines) is NOT linked -- it pulls ui.c/can.c/feat.c/lutc.c/s9menu.c and 40+
 *   firmware words.  Everything shown is upstream NOVA data, cited per line below.
 *
 * WHERE EVERY NUMBER COMES FROM (paths under repo/developer/src/)
 *   page model   menu.h:8-24 (`item`, `page`), used exactly as pages.c:69-78/269-277 does
 *   page         pages.c:274  pg_disp = {"Interface", IC_MONITOR, it_disp, N(it_disp), 0}
 *   items        pages.c:227-233 (Language / Menu style / S9 menu guide line / Accent colour), same
 *                types, icons, choice lists, defaults and help texts
 *   layout       menu.c:28-40 (P_X 12, P_W 468, LIST_Y TOP_HIT+2 = 86, ROW_H 86, PV_X 492,
 *                PV_Y LIST_Y, PV_W 216, PV_H list_bot 438 - LIST_Y = 352), menu.c:917-965 (rows),
 *                menu.c:921-948 (preview card), ui.c:99-110 (hint row)
 *   colours      menu.c:17-18 theme T = {bg, rail, row, row_sel, text, dim, accent, accent_text,
 *                warn, ok, line}; only those tokens are used (no can.c ramp: it would add 14
 *                unresolved firmware addresses).  T.bg's alpha 246 is dropped because this page
 *                owns the whole raster (the camera needs no live view through it).
 *   text         gfx.c:157-226 (4-bit RLE glyphs, kerning, baseline API), fonts from assets.c
 *
 * CONTENT: the Interface page, 4 rows, row 0 selected.  Values are NOVA defaults (cfg is fixed):
 *   Language = English (cfg.lang 1), Menu style = NOVA, S9 menu guide line = ON, Accent colour =
 *   Lumix yellow.  This is a static screenshot of a real page, not a working menu.
 */
#include "menu.h"
#include "i18n.h"           /* tr(): upstream ui_wrap() translates before wrapping (ui.c:165) */

/* ---- theme: menu.c:17-18, field by field ---- */
#define U_BG       RGB(16, 16, 19)      /* T.bg     (alpha 246 -> opaque: the page owns the raster) */
#define U_RAIL     RGB(24, 24, 28)      /* T.rail  */
#define U_ROW      RGB(30, 30, 35)      /* T.row   */
#define U_ROW_SEL  RGB(48, 48, 56)      /* T.row_sel */
#define U_TEXT     RGB(242, 242, 245)   /* T.text  */
#define U_DIM      RGB(150, 150, 160)   /* T.dim   */
#define U_ACCENT   RGB(255, 196, 0)     /* T.accent */
#define U_LINE     RGB(58, 58, 66)      /* T.line  */

/* ---- layout: menu.c:28-40 ---- */
#define LIST_X   12
#define LIST_W   468
#define LIST_Y   86                     /* TOP_HIT(84) + 2 */
#define ROW_H    86
#define PV_X     492
#define PV_Y     86
#define PV_W     216
#define PV_H     352                    /* list_bot() 438 - LIST_Y */
#define HINTS_BASE 467                  /* ui.c:34 HINTS_Y 444 + ui.c:101 +23 */

#define PAGE_CLOCK "21:07"              /* ui.c:69 would read p_state_text(5); not ported */

/* novanav: SEL is runtime state now (novahold froze the screenshot at 0).  Upstream keeps the same
 * field per page (menu.c:72 `frame.sel`) and its pages read it live; this is that field, one page
 * deep.  Every drawing line below is unchanged -- only where SEL points changed. */
int ui_nav_sel;                          /* .bss: 0 = "Language" (the row novahold highlighted) */
#define SEL ui_nav_sel

/* ---- the page content: pages.c:226-242, one-for-one ---- */
/* navanav EDIT: the four values are LIVE state.  Upstream keeps them in ordinary ints too (pages.c
 * points every item->val at a config field) and menu.c:123-131 change() writes *item->val in place;
 * novahold simply froze the screenshot at these defaults.  Non-static on purpose: the value index a
 * row shows is then readable by name, exactly as ui_nav_sel is. */
int v_lang = 1, v_style = 0, v_guide = 1, v_accent = 0;

/* i18n.c:24-33 LANGS[].ename -- English names, because this payload has no NOVALANG.BIN glyph
 * packs (i18n.c loads them per language; non-ASCII names would fall back to '?' here). */
static const char *const LANGS[] = {
    "Auto (camera)", "English", "Italian", "German", "French", "Spanish", "Portuguese", "Dutch",
    "Swedish", "Danish", "Norwegian", "Finnish", "Polish", "Czech", "Hungarian", "Romanian",
    "Turkish", "Russian", "Ukrainian", "Greek",
};
static const char *const MSTYLE[] = { "NOVA", "Lumix S9" };                         /* pages.c:219 */
static const char *const ONOFF2[] = { "OFF", "ON" };                                /* pages.c:221 */
static const char *const THEMES[] = { "Lumix yellow", "Leica red", "Teal", "Mono" }; /* pages.c:216 */

#define N(a) ((int)(sizeof(a) / sizeof((a)[0])))

static item it_iface[] = {
    /* pages.c:227 */
    { "Language", IT_CHOICE, 0, IC_APPS, &v_lang, LANGS, N(LANGS), 0, 0, 0, 0, 0, 0,
      "Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English", 0 },
    /* pages.c:229 */
    { "Menu style", IT_CHOICE, 0, IC_APPS, &v_style, MSTYLE, N(MSTYLE), 0, 0, 0, 0, 0, 0,
      "Lumix S9: a short MENU press opens one S9-style menu for camera settings and NOVA; holding MENU still opens this NOVA menu", 0 },
    /* pages.c:230 */
    { "S9 menu guide line", IT_CHOICE, 0, IC_INFO, &v_guide, ONOFF2, N(ONOFF2), 0, 0, 0, 0, 0, 0,
      "Soft keys at the bottom of the S9 menu (off = exact S9 row pitch)", 0 },
    /* pages.c:233 */
    { "Accent colour", IT_CHOICE, 0, IC_PALETTE, &v_accent, THEMES, N(THEMES), 0, 0, 0, 0, 0, 0, 0, 0 },
};

static const page PG = { "Interface", IC_MONITOR, it_iface, N(it_iface), 0, 0 };    /* pages.c:274 */

int ui_selected_row(void) { return SEL; }
int ui_row_count(void) { return PG.n; }
const char *ui_title(void) { return PG.title; }

/* a 3-bar chevron: menu.c draws it with g_tri/g_line8 (menu.c:881); those pull in the whole
 * polygon filler, so here it is three opaque fills -- same 2 px stroke, no anti-aliasing. */
static void chev(int x, int cy, u32 c)
{
    g_fill(x, cy - 8, 2, 5, c);
    g_fill(x + 2, cy - 3, 2, 6, c);
    g_fill(x, cy + 3, 2, 5, c);
}

/* ui.c:161-179 ui_wrap(), transcribed (centre = 1): y = first baseline, returns lines used. */
static int wrap_c(const font *f, const char *s, int x, int y, int w, int lh, u32 c, int maxlines)
{
    char line[96]; int n = 0, lines = 0;
    s = tr(s);                          /* ui.c:165: wrap the translation, not the English */
    while (*s && lines < maxlines) {
        const char *e = s; while (*e && *e != ' ') e++;
        char t[96]; int k = 0;
        for (int i = 0; i < n; i++) t[k++] = line[i];
        if (n) t[k++] = ' ';
        for (int i = 0; i < (int)(e - s) && k < 94; i++) t[k++] = s[i];
        t[k] = 0;
        if (n && g_textb_w(f, t, 0) > w) {
            line[n] = 0;
            if (lines == maxlines - 1) {
                for (int i = 0; i < k && i < 94; i++) line[i] = t[i];
                line[k] = 0;
                g_textb_cfit(f, x + w / 2, y + lines * lh, line, c, 0, w);
                return lines + 1;
            }
            g_textb_c(f, x + w / 2, y + lines * lh, line, c, 0);
            lines++; n = 0; continue;
        }
        for (int i = 0; i < k; i++) line[i] = t[i];
        n = k; s = *e ? e + 1 : e;
    }
    if (n && lines < maxlines) { line[n] = 0; g_textb_cfit(f, x + w / 2, y + lines * lh, line, c, 0, w); lines++; }
    return lines;
}

/* ui.c:180-185 ui_caption(): upper case, F_XS, letter spacing reduced until it fits. */
static void caption(int cx, int y, const char *s, int maxw)
{
    char b[64]; g_upper(b, s, sizeof b);
    int tr = 48; while (tr > 0 && g_textb_w(&F_XS, b, tr) > maxw) tr -= 8;
    g_textb_cfit(&F_XS, cx, y, b, U_DIM, tr, maxw);
}

/* ui.c:62-81 + ui.c:273-305 top bar, reduced to what this page shows (no pill, no battery, no
 * close button, no touch targets).  ui_wordmark() is skipped: it uses g_line8/g_convex. */
static void top_bar(void)
{
    int x = 24;
    int w = g_textb(&F_XS, x, 30, "NOVA", U_DIM, 40);
    int x2 = x + w + 12;
    g_fill(x2, 20, 1, 16, U_LINE);
    g_textb_fit(&F_LG, x2 + 25, 42, PG.title, U_TEXT, 0, 424 - (x2 + 25));
    g_textb_r(&F_MDB, 696, 25, PAGE_CLOCK, U_TEXT, 0);
}

/* the value text of one item, exactly menu.c:901 value_text() for the types used here */
static const char *value_of(const item *it)
{
    if (it->type == IT_CHOICE && it->val && it->choices) {
        int v = *it->val; if (v < 0 || v >= it->nch) v = 0;
        return it->choices[v];
    }
    return "";
}

/* menu.c:895-920 prow(): label F_ROW at baseline cy+8, value F_MDB right aligned + chevron. */
static void row(int i)
{
    const item *it = &PG.items[i];
    int y = LIST_Y + i * ROW_H, cy = y + ROW_H / 2, base = cy + 8;
    g_fill(LIST_X, y, LIST_W, ROW_H, U_BG);  /* novanav: a row is also drawn on its own (see ui_draw_row) */
    if (i) g_fill(LIST_X + 20, y, LIST_W - 40, 1, U_LINE);
    if (i == SEL) {
        g_rrect(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, U_ROW_SEL);       /* ui.c:118 */
        g_rrect(LIST_X, y + 12, 3, ROW_H - 24, 1, U_ACCENT);
    }
    g_textb(&F_ROW, LIST_X + 20, base, it->label, (i == SEL) ? U_TEXT : U_DIM, 0);
    g_textb_r(&F_MDB, LIST_X + LIST_W - 34, base, value_of(it),
              (i == SEL) ? U_ACCENT : U_DIM, 0);                         /* menu.c:912 */
    chev(LIST_X + LIST_W - 20, cy, (i == SEL) ? U_ACCENT : U_DIM);
}

/* menu.c:921-948 preview_item() for the selected row. */
static void preview(void)
{
    const item *it = &PG.items[SEL];
    int cx = PV_X + PV_W / 2;
    /* navanav: the card is also drawn on its own (ui_draw_preview) into a band buffer whose other
     * pixels are a previous band's leftovers.  Filling the card's rectangle with the page background
     * first makes the result identical to the same card inside a full ui_draw_page() -- the rrect
     * itself only paints its rounded shape, so its four corners would otherwise keep stale pixels. */
    g_fill(PV_X, PV_Y, PV_W, PV_H, U_BG);
    g_rrect(PV_X, PV_Y, PV_W, PV_H, 16, U_ROW);                          /* menu.c:979 C_CARD */
    if (it->icon >= 0) g_icon(icons_M, it->icon, cx - 14, PV_Y + 44, U_ACCENT);   /* menu.c:927 */
    g_textb_c(&F_LG, cx, PV_Y + 112, value_of(it), U_TEXT, 0);           /* menu.c:930 */
    int hy = PV_Y + 146;                                                 /* menu.c:931 */
    int cur = it->val ? *it->val : 0;
    if (it->type == IT_CHOICE && it->choices) {                          /* menu.c:932-935 */
        int first = cur - 2; if (it->nch > 5 && first > it->nch - 5) first = it->nch - 5;
        if (first < 0) first = 0;
        for (int k = 0; k < 5 && first + k < it->nch; k++)
            g_textb_cfit(&F_SM, cx, hy + k * 22, it->choices[first + k],
                         (first + k == cur) ? U_ACCENT : U_DIM, 0, PV_W - 28);
        hy += 5 * 22 + 8;
    }
    int lines = (PV_Y + PV_H - 34 - hy) / 22; if (lines > 6) lines = 6;  /* menu.c:945 */
    if (lines > 0 && it->help) wrap_c(&F_SM, it->help, PV_X + 14, hy + 6, PV_W - 28, 22, U_DIM, lines);
    caption(cx, PV_Y + PV_H - 14, it->label, PV_W - 16);                 /* menu.c:947 */
}

/* ui.c:83-97 keycap width, ui.c:99-110 hint row. */
static int keycap_w(const char *k)
{
    int arrow = (k[0] == '<' || k[0] == '^' || k[0] == '>' || k[0] == 'v') && (!k[1] || k[1] == '>' || k[1] == 'v');
    if (arrow) return k[1] ? 34 : 22;
    return g_textb_w(&F_XS, k, 16) + 14;
}

static void hints(void)
{
    static const char *const K[5] = { "<>", "^v", "SET", "Fn2", "DISP" };
    static const char *const L[5] = { "Select", "Change", "Set", "Back", "Peek" };   /* menu.c:983 */
    int need = 0;
    for (int i = 0; i < 5; i++) need += keycap_w(K[i]) + 8 + g_textb_w(&F_SM, L[i], 0);
    int gap = 22, room = SCR_W - 48 - need;
    if (room < gap * 4) gap = room / 4;
    if (gap < 8) gap = 8;
    int x = 24;
    for (int i = 0; i < 5; i++) {
        int w = keycap_w(K[i]);
        g_rframe(x, HINTS_BASE - 15, w, 20, 6, 1, U_LINE);                /* ui.c:87 */
        g_textb(&F_XS, x + 7, HINTS_BASE - 1, K[i], U_DIM, 16);          /* ui.c:95 */
        x += w + 8;
        x += g_textb(&F_SM, x, HINTS_BASE - 1, L[i], U_DIM, 0);          /* ui.c:107 */
        x += gap;
    }
}

void ui_draw_page(void)
{
    g_fill(0, 0, SCR_W, SCR_H, U_BG);
    top_bar();
    for (int i = 0; i < PG.n; i++) row(i);
    preview();
    hints();
}

/* Every string of the page, once, for the width oracle (gfx.c g_text_w: glyph advances + kerning).
 * The unicorn test recomputes this sum from the decoded upstream font tables: an independent
 * per-glyph measurement of the same five fonts the frame is drawn with. */
typedef struct { const font *f; const char *s; } twitem;
static const twitem TW[] = {
    { &F_LG,  "Interface" },
    { &F_XS,  "NOVA" },
    { &F_MDB, PAGE_CLOCK },
    { &F_ROW, "Language" },
    { &F_ROW, "Menu style" },
    { &F_ROW, "S9 menu guide line" },
    { &F_ROW, "Accent colour" },
    { &F_MDB, "English" },
    { &F_MDB, "NOVA" },
    { &F_MDB, "ON" },
    { &F_MDB, "Lumix yellow" },
    { &F_LG,  "English" },
    { &F_SM,  "Auto (camera)" },
    { &F_SM,  "English" },
    { &F_SM,  "Italian" },
    { &F_SM,  "German" },
    { &F_SM,  "French" },
    { &F_SM,  "Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English" },
    { &F_XS,  "LANGUAGE" },
    { &F_XS,  "<>" },
    { &F_XS,  "^v" },
    { &F_XS,  "SET" },
    { &F_XS,  "Fn2" },
    { &F_XS,  "DISP" },
    { &F_SM,  "Select" },
    { &F_SM,  "Change" },
    { &F_SM,  "Set" },
    { &F_SM,  "Back" },
    { &F_SM,  "Peek" },
};
#define NTW ((int)(sizeof TW / sizeof TW[0]))

unsigned ui_text_width_sum(void)
{
    unsigned n = 0;
    for (int i = 0; i < NTW; i++) n += (unsigned)g_text_w(TW[i].f, TW[i].s);
    return n;
}

/* ---- novanav: the row-level interface the interaction layer uses ------------------------------
 * The framework must never repaint the page for a selection move (menu.c re-draws its whole list
 * band by band; here two adjacent rows are 5 bands of a 10-band page, and the swap hook cannot afford the
 * full page every press).  row(i) is the same function the page uses, so a row redrawn on its own
 * is pixel-identical to that row in a full composition -- ui_nav_redraw() relies on exactly that.
 */
void ui_set_selected_row(int i) { if (i >= 0 && i < PG.n) SEL = i; }

void ui_draw_row(int i) { if (i >= 0 && i < PG.n) row(i); }

/* the exact pixel rectangle ui_draw_row(i) writes (no other row, no preview card, no hint row) */
void ui_row_box(int i, int *x, int *y, int *w, int *h)
{
    if (x) *x = LIST_X;
    if (y) *y = LIST_Y + i * ROW_H;
    if (w) *w = LIST_W;
    if (h) *h = ROW_H;
}

/* ---- navanav EDIT: the value and preview interface the SET/EDIT mode drives --------------------
 * Upstream's page model keeps every value in *item->val (menu.h:8) and menu.c:123-131 change()
 * cycles it with `(*val + d + nch) % nch` -- a wrap, not a clamp.  These are that arithmetic,
 * addressed by row, plus the one drawing call a value change needs: a value change also repaints
 * the preview card, because the card shows the item's value list and the list window follows the
 * index (ui.c:182-203).  No layout, colour or text line is touched.
 */
int ui_value_count(int i)
{
    if (i < 0 || i >= PG.n) return 0;
    const item *it = &PG.items[i];
    return (it->type == IT_CHOICE && it->choices) ? it->nch : 0;
}

int ui_value_get(int i)
{
    int n = ui_value_count(i), v;
    if (n <= 0 || !PG.items[i].val) return 0;
    v = *PG.items[i].val;
    if (v < 0 || v >= n) v = 0;                         /* menu.c:119 clampi(*val, 0, nch-1) */
    return v;
}

int ui_value_set(int i, int v)
{
    int n = ui_value_count(i);
    if (n <= 0 || !PG.items[i].val) return -1;
    /* The wrap itself is the caller's (navanav's nav_edit_step does menu.c:127's (v + d + nch) with
     * a two-branch wrap, so no runtime division -- and no __aeabi_uidivmod -- enters the image).
     * Here an out-of-range index is REFUSED rather than clamped: a caller bug must not fake a value
     * a row would then show. */
    if (v < 0 || v >= n) return -1;
    *PG.items[i].val = v;
    return v;
}

void ui_draw_preview(void) { preview(); }

/* the exact pixel rectangle preview() writes: the card only (menu.c:921-948 PV_X/PV_Y/PV_W/PV_H) */
void ui_preview_box(int *x, int *y, int *w, int *h)
{
    if (x) *x = PV_X;
    if (y) *y = PV_Y;
    if (w) *w = PV_W;
    if (h) *h = PV_H;
}
