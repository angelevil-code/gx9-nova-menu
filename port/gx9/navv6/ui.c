/* ui.c -- the NOVA menu page, driven by the navv4 page model (6 pages), with a live accent colour.
 *
 * WHAT THIS IS (and what it is not)
 *   navv2's "one page" closure (menu.h's real `page`/`item` structures drawn by a ~230-line
 *   transcription of menu.c's draw_page()/prow()/preview_item() against the unchanged gfx.c API),
 *   plus two changes, both driven by data:
 *
 *   1. THE PAGE MODEL IS navv4/nav_pages_v4.c (navlib/nav_pages.c + pages 4 Video and 5 Overlays).
 *      Page 0 is the Interface page that already runs on the GX9; pages 1..3 are Image Quality
 *      (5 rows) / Exposure (4) / Focus (4); navv4 adds Video (8 rows) and Overlays (3).  Every
 *      label, value list, value and help text is fetched through nav_page_*() at page-build time, so
 *      nav_pages_v4.c is the single source of the menu's content -- ui.c keeps no copy of it.
 *      Page 0's icons are the one field the data model does not carry: pages.c:227-233 defines them,
 *      so they are the four constants below, indexed by row.
 *
 *   2. THE ACCENT IS A SETTING (navv3 B).  Up to navv2 U_ACCENT was one written-down colour and the
 *      "Accent colour" row only changed the word it displayed.  Now the row picks one of the four
 *      accents pages.c:254-255 already defines (`theme_changed()`: acc[]/acct[]), so changing the
 *      row really recolours the page: the selected row's rail, its value and chevron, the card's
 *      icon and the card's highlighted list entry.  Nothing moves: same layout, same fonts, same
 *      glyphs.  acct[] is not linked because this page never prints on an accent fill -- see
 *      reports/navv3.md "what is not carried over".
 *
 * WHERE EVERY NUMBER COMES FROM (paths under repo/developer/src/)
 *   page model   menu.h:8-24 (`item`, `page`), used exactly as pages.c:69-78/269-277 does
 *   page data    port/gx9/navv4/nav_pages_v4.c (6 pages / 28 rows / 121 values = navlib/nav_pages.c
 *                + pages 4 Video and 5 Overlays), itself cited line by line to pages.c:185-204,
 *                pages.c:270,273 and natmenu_table.inc
 *   layout       menu.c:28-40 (P_X 12, P_W 468, LIST_Y TOP_HIT+2 = 86, ROW_H 86, PV_X 492,
 *                PV_Y LIST_Y, PV_W 216, PV_H list_bot 438 - LIST_Y = 352), menu.c:917-965 (rows),
 *                menu.c:921-948 (preview card), ui.c:99-110 (hint row)
 *   scrolling    menu.c:77-79/138-150 (`list_t`: a window of visible rows, `list_show()` keeps the
 *                selection inside it) and menu.c:958-968 (draw_list_rows clips to that window).
 *                The GX9 page shows 4 rows; page 1 has 5, so the model scrolls instead of shrinking
 *                a row or drawing one under the key hints.
 *   colours      menu.c:17-18 theme T = {bg, rail, row, row_sel, text, dim, accent, accent_text,
 *                warn, ok, line}; accent comes from pages.c:254-255, the other tokens are constants
 *                here because this page never restyles them.
 *   text         gfx.c:157-226 (4-bit RLE glyphs, kerning, baseline API), fonts from assets.c
 *
 * CONTENT: whatever nav_pages.c says.  Page 0's values are LIVE state (v_lang..v_accent), exactly as
 * before: navanav's SET/EDIT mode writes them and nav_store persists them.  Pages 1..3 keep their
 * own value slots, seeded from nav_page_row_current(), in .bss.
 */
#include "menu.h"
#include "i18n.h"           /* tr(): upstream ui_wrap() translates before wrapping (ui.c:165) */
#include "nav_pages_v6.h"   /* navv6: the page model (9 pages / 47 rows / 145 values)            */
#include "ui.h"             /* navv3: this file's own contract, so the compiler checks it       */

/* ---- theme: menu.c:17-18, field by field ---- */
#define U_BG       RGB(16, 16, 19)      /* T.bg     (alpha 246 -> opaque: the page owns the raster) */
#define U_RAIL     RGB(24, 24, 28)      /* T.rail  */
#define U_ROW      RGB(30, 30, 35)      /* T.row   */
#define U_ROW_SEL  RGB(48, 48, 56)      /* T.row_sel */
#define U_TEXT     RGB(242, 242, 245)   /* T.text  */
#define U_DIM      RGB(150, 150, 160)   /* T.dim   */
#define U_LINE     RGB(58, 58, 66)      /* T.line  */

/* ---- navv3 B: the accent is a TABLE, not a constant.  pages.c:254-255 theme_changed() ----
 *   static const u32 acc[]  = { RGB(255,196,0), RGB(226,36,44), RGB(40,200,190), RGB(236,236,240) };
 *   static const u32 acct[] = { RGB(20,16,0), RGB(255,255,255), RGB(0,24,22), RGB(16,16,18) };
 * acc[] is copied verbatim and indexed by the Accent colour row's value (4 values -> 4 colours, the
 * same four names the row lists: Lumix yellow / Leica red / Teal / Mono).  The old navv2 constant
 * U_ACCENT is acc[0], so an untouched card still draws exactly the same pixels. */
static const u32 ACC_RGB[4] = {
    RGB(255, 196, 0),       /* 0 Lumix yellow */
    RGB(226, 36, 44),       /* 1 Leica red    */
    RGB(40, 200, 190),      /* 2 Teal         */
    RGB(236, 236, 240),     /* 3 Mono         */
};
#define ACCENT_ROW 3            /* page 0 row 3 = "Accent colour" (pages.c:233) */

/* ---- layout: menu.c:28-40 ---- */
#define LIST_X   12
#define LIST_W   468
#define LIST_Y   86                     /* TOP_HIT(84) + 2 */
#define ROW_H    86
#define VIS_ROWS 4                      /* menu.c:138-150: the window of rows that fit (86..430) */
#define PV_X     492
#define PV_Y     86
#define PV_W     216
#define PV_H     352                    /* list_bot() 438 - LIST_Y */
#define HINTS_BASE 467                  /* ui.c:34 HINTS_Y 444 + ui.c:101 +23 */

#define PAGE_CLOCK "21:07"              /* ui.c:69 would read p_state_text(5); not ported */

/* novanav: SEL is runtime state now (novahold froze the screenshot at 0).  Upstream keeps the same
 * field per page (menu.c:72 `frame.sel`) and its pages read it live; this is that field. */
int ui_nav_sel;                          /* .bss: current row on the CURRENT page */
#define SEL ui_nav_sel

/* ---- the page-model state (navv3 A, navv4: 6 pages) ---------------------------------------------
 * PAGE 0's four values are the same non-static ints navv2 exposed: navanav's EDIT mode writes them,
 * nav_store persists them, check_navv4.py reads their .data defaults.  The other pages get their
 * own slots, seeded from nav_page_row_current() so the model, not this file, owns the start value.
 * ui_page is a word in .bss on purpose: the test reads the LIVE page straight out of RAM. */
#define UI_MAX_ROWS    8                /* Video (8) and Image Quality/Focus (6): 8 is the max */
#define UI_MAX_CHOICES 20               /* navv6: longest list is Frame guide (9 values)    */

int ui_page;                             /* .bss: 0 = Interface */
static int ui_first;                     /* .bss: first row of the visible window (scroll)   */
static int ui_sel_mem[NAV_MAX_PAGES];    /* .bss: each page remembers where the selection was */
static int ui_val_other[NAV_MAX_PAGES][UI_MAX_ROWS];
static int ui_ready;                     /* .bss: page_build() has run for ui_page          */

/* navv6: v_lang starts at 0, the model's current value for the read-only Language row (navv5 had 1,
 * the old 20-value list's "English").  The initializer must agree with nav_page_row_current(0, 0):
 * a value index outside the row's list would make the preview card's selected entry unreachable. */
int v_lang = 0, v_style = 0, v_guide = 1, v_accent = 0;   /* page 0, pages.c:227-233 defaults */

static item ui_items[UI_MAX_ROWS];                       /* .bss: the current page, built      */
static const char *ui_choices[UI_MAX_ROWS][UI_MAX_CHOICES];
static page PG;                                          /* .bss: title/items/n of the page    */

/* page 0's row icons: pages.c:227-233.  nav_pages.c is data only, so the one page whose icons
 * upstream defines keeps them here; the camera pages (1..3) have no upstream icon and draw none. */
static const i16 IFACE_ICON[4] = { IC_APPS, IC_APPS, IC_INFO, IC_PALETTE };

/* ===========================================================================
 * the page model: nav_pages.c -> the `item` array the renderer already understands
 * ========================================================================= */
static int *value_slot(int p, int r)
{
    if (p == 0) {                                   /* the four navv2 values, unchanged */
        if (r == 0) return &v_lang;
        if (r == 1) return &v_style;
        if (r == 2) return &v_guide;
        if (r == 3) return &v_accent;
    }
    if (p < 0 || p >= NAV_MAX_PAGES || r < 0 || r >= UI_MAX_ROWS) return 0;
    return &ui_val_other[p][r];
}

static void model_init(void)
{
    int p, r;
    for (p = 0; p < NAV_MAX_PAGES; p++)
        for (r = 0; r < UI_MAX_ROWS; r++)
            ui_val_other[p][r] = nav_page_row_current(p, r);
}

/* build PG/ui_items/ui_choices for ui_page.  Every string is a nav_pages.c pointer: tr() then keys
 * the language pack by FNV over the upstream English text, which is why ui.c must not copy them. */
static void page_build(void)
{
    int r, k, n = nav_page_rows(ui_page);
    if (n > UI_MAX_ROWS) n = UI_MAX_ROWS;
    PG.title = nav_page_title(ui_page);
    PG.icon = 0;
    PG.items = ui_items;
    PG.n = n;
    PG.side = 0;
    PG.sub = 0;
    for (r = 0; r < n; r++) {
        int nch = nav_page_row_choices(ui_page, r);
        if (nch > UI_MAX_CHOICES) nch = UI_MAX_CHOICES;
        if (nch < 0) nch = 0;
        for (k = 0; k < nch; k++) ui_choices[r][k] = nav_page_row_value(ui_page, r, k);
        ui_items[r].label = nav_page_row_label(ui_page, r);
        ui_items[r].type = IT_CHOICE;
        ui_items[r].flags = 0;
        ui_items[r].icon = (ui_page == 0 && r < 4) ? IFACE_ICON[r] : (i16)-1;
        ui_items[r].val = value_slot(ui_page, r);
        ui_items[r].choices = ui_choices[r];
        ui_items[r].nch = nch;
        ui_items[r].min = 0;
        ui_items[r].max = 0;
        ui_items[r].step = 0;
        ui_items[r].unit = 0;
        ui_items[r].changed = 0;
        ui_items[r].sub = 0;
        ui_items[r].help = nav_page_row_help(ui_page, r);
        ui_items[r].info = 0;
    }
}

/* keep SEL inside [ui_first, ui_first+VIS_ROWS): menu.c:146-149 list_show() (without the glide) */
static void window_sync(void)
{
    int n = PG.n, maxf = n - VIS_ROWS;
    if (maxf < 0) maxf = 0;
    if (ui_first > maxf) ui_first = maxf;
    if (ui_first < 0) ui_first = 0;
    if (SEL < ui_first) ui_first = SEL;
    if (SEL >= ui_first + VIS_ROWS) ui_first = SEL - VIS_ROWS + 1;
    if (ui_first > maxf) ui_first = maxf;
    if (ui_first < 0) ui_first = 0;
}

void ui_init(void)
{
    if (ui_ready) return;
    ui_ready = 1;
    model_init();
    page_build();
    window_sync();
}

static void ensure(void) { if (!ui_ready) ui_init(); }

int ui_selected_row(void) { return SEL; }
int ui_row_count(void) { ensure(); return PG.n; }
const char *ui_title(void) { ensure(); return PG.title; }

/* ---- the page interface the payload's NAV layer drives ---------------------------------------- */
int ui_page_count(void) { return nav_page_count(); }
int ui_page_index(void) { return ui_page; }

/* Switch to page p.  A page change replaces title, rows, values and card at once, so the caller
 * must recompose (the payload calls compose()); nothing here draws.  The selection is kept per
 * page (menu.c:72 keeps frame.sel per screen), clamped to the new row count. */
int ui_set_page(int p)
{
    int n = nav_page_count();
    if (n <= 0 || p < 0 || p >= n || p == ui_page) return 0;
    ensure();
    ui_sel_mem[ui_page] = SEL;
    ui_page = p;
    page_build();
    SEL = ui_sel_mem[p];
    if (SEL < 0) SEL = 0;
    if (SEL >= PG.n) SEL = PG.n > 0 ? PG.n - 1 : 0;
    ui_first = 0;
    window_sync();
    return 1;
}

/* wrap by two branches, exactly like nav_edit_step() does for the value lists: a runtime `% n`
 * would pull __aeabi_idivmod into the image (PAYLOAD-RULES: no undefined helpers) */
int ui_page_next(void)
{
    int n = nav_page_count(), p = ui_page + 1;
    if (n <= 0) return 0;
    if (p >= n) p = 0;
    return ui_set_page(p);
}

int ui_page_prev(void)
{
    int n = nav_page_count(), p = ui_page - 1;
    if (n <= 0) return 0;
    if (p < 0) p = n - 1;
    return ui_set_page(p);
}

/* The accent in force.  Page 0 there reads the Accent colour row -- literally ui_value_get(3), the
 * call navv3 B asks for.  On pages 1..5 row 3 is a content row, so the lookup stays pinned to the
 * page that owns the setting; otherwise JPEG quality would recolour the menu. */
int ui_accent_index(void)
{
    int v;
    ensure();
    v = (ui_page == 0) ? ui_value_get(ACCENT_ROW) : v_accent;
    if (v < 0 || v > 3) v = 0;
    return v;
}

static u32 accent(void) { return ACC_RGB[ui_accent_index()]; }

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

/* menu.c:895-920 prow(): label F_ROW at baseline cy+8, value F_MDB right aligned + chevron.
 * navv3: `i` is the ROW of the page, `slot` its position in the visible window (menu.c's
 * row_y(i) - scroll, menu.c:145-150).  With page 0's four rows on screen slot == i, so the pixels
 * are the navv1 screenshot's. */
static void row(int i)
{
    const item *it = &PG.items[i];
    int slot = i - ui_first;
    int y = LIST_Y + slot * ROW_H, cy = y + ROW_H / 2, base = cy + 8;
    u32 acc = accent();
    g_fill(LIST_X, y, LIST_W, ROW_H, U_BG);  /* a row is also drawn on its own (see ui_draw_row) */
    if (slot) g_fill(LIST_X + 20, y, LIST_W - 40, 1, U_LINE);
    if (i == SEL) {
        g_rrect(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, U_ROW_SEL);       /* ui.c:118 */
        g_rrect(LIST_X, y + 12, 3, ROW_H - 24, 1, acc);                 /* navv3 B: the rail */
    }
    g_textb(&F_ROW, LIST_X + 20, base, it->label, (i == SEL) ? U_TEXT : U_DIM, 0);
    g_textb_r(&F_MDB, LIST_X + LIST_W - 34, base, value_of(it),
              (i == SEL) ? acc : U_DIM, 0);                             /* menu.c:912 */
    chev(LIST_X + LIST_W - 20, cy, (i == SEL) ? acc : U_DIM);
}

/* menu.c:921-948 preview_item() for the selected row. */
static void preview(void)
{
    const item *it = &PG.items[SEL];
    int cx = PV_X + PV_W / 2;
    u32 acc = accent();
    /* the card is also drawn on its own (ui_draw_preview) into a band buffer whose other pixels are
     * a previous band's leftovers.  Filling the card's rectangle with the page background first
     * makes the result identical to the same card inside a full ui_draw_page(). */
    g_fill(PV_X, PV_Y, PV_W, PV_H, U_BG);
    g_rrect(PV_X, PV_Y, PV_W, PV_H, 16, U_ROW);                          /* menu.c:979 C_CARD */
    if (it->icon >= 0) g_icon(icons_M, it->icon, cx - 14, PV_Y + 44, acc);   /* menu.c:927 */
    g_textb_c(&F_LG, cx, PV_Y + 112, value_of(it), U_TEXT, 0);           /* menu.c:930 */
    int hy = PV_Y + 146;                                                 /* menu.c:931 */
    int cur = it->val ? *it->val : 0;
    if (it->type == IT_CHOICE && it->choices) {                          /* menu.c:932-935 */
        int first = cur - 2; if (it->nch > 5 && first > it->nch - 5) first = it->nch - 5;
        if (first < 0) first = 0;
        for (int k = 0; k < 5 && first + k < it->nch; k++)
            g_textb_cfit(&F_SM, cx, hy + k * 22, it->choices[first + k],
                         (first + k == cur) ? acc : U_DIM, 0, PV_W - 28);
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
    ensure();
    g_fill(0, 0, SCR_W, SCR_H, U_BG);
    top_bar();
    for (int i = ui_first; i < PG.n && i < ui_first + VIS_ROWS; i++) row(i);
    preview();
    hints();
}

/* Every string of the page, once, for the width oracle (gfx.c g_text_w: glyph advances + kerning).
 * The unicorn test recomputes this sum from the decoded upstream font tables: an independent
 * per-glyph measurement of the same five fonts the frame is drawn with.
 *
 * PAGE 0 IS THE MODEL'S PAGE 0: navv6 changed row 0 (Language) from the 20-value upstream list to
 * the single language this build's pack carries, so the list below -- not navv1's -- is what the
 * page draws.  It is still an explicit list, so the width oracle stays an independent measurement
 * rather than a call into the model it is checking.  Pages 1..8 have no such history, so their sum
 * is computed from the model itself. */
typedef struct { const font *f; const char *s; } twitem;
static const twitem TW[] = {
    { &F_LG,  "Interface" },
    { &F_XS,  "NOVA" },
    { &F_MDB, PAGE_CLOCK },
    { &F_ROW, "Language" },
    { &F_ROW, "Menu style" },
    { &F_ROW, "S9 menu guide line" },
    { &F_ROW, "Accent colour" },
    { &F_MDB, "Chinese" },
    { &F_MDB, "NOVA" },
    { &F_MDB, "ON" },
    { &F_MDB, "Lumix yellow" },
    { &F_LG,  "Chinese" },
    { &F_SM,  "Chinese" },
    { &F_SM,  "Read-only. This build's pack carries Chinese (Simplified) only; another language needs its own NOVALANG.BIN block" },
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

/* pages 1..5: title + every row's label/value/help + the card's list window + the hint row */
static unsigned page_width_sum(void)
{
    static const char *const K[5] = { "<>", "^v", "SET", "Fn2", "DISP" };
    static const char *const L[5] = { "Select", "Change", "Set", "Back", "Peek" };
    unsigned n = 0;
    int i, k;
    n += (unsigned)g_text_w(&F_LG, PG.title);
    n += (unsigned)g_text_w(&F_XS, "NOVA");
    n += (unsigned)g_text_w(&F_MDB, PAGE_CLOCK);
    for (i = 0; i < PG.n; i++) {
        const item *it = &PG.items[i];
        n += (unsigned)g_text_w(&F_ROW, it->label);
        n += (unsigned)g_text_w(&F_MDB, value_of(it));
        if (it->help) n += (unsigned)g_text_w(&F_SM, it->help);
        if (it->type == IT_CHOICE && it->val && it->choices) {
            int cur = *it->val, first;
            if (cur < 0 || cur >= it->nch) cur = 0;
            first = cur - 2;
            if (it->nch > 5 && first > it->nch - 5) first = it->nch - 5;
            if (first < 0) first = 0;
            for (k = 0; k < 5 && first + k < it->nch; k++)
                n += (unsigned)g_text_w(&F_SM, it->choices[first + k]);
        }
    }
    for (i = 0; i < 5; i++) {
        n += (unsigned)g_textb_w(&F_XS, K[i], 16);
        n += (unsigned)g_textb_w(&F_SM, L[i], 0);
    }
    return n;
}

unsigned ui_text_width_sum(void)
{
    unsigned n = 0;
    ensure();
    if (ui_page != 0) return page_width_sum();
    for (int i = 0; i < NTW; i++) n += (unsigned)g_text_w(TW[i].f, TW[i].s);
    return n;
}

/* ---- novanav: the row-level interface the interaction layer uses ------------------------------
 * The framework must never repaint the page for a selection move.  row(i) is the same function the
 * page uses, so a row redrawn on its own is pixel-identical to that row in a full composition --
 * ui_nav_redraw() relies on exactly that.  navv3 adds ONE return value: 1 when the move scrolled
 * the visible window (page 1 has 5 rows), because then every row changed screen position and the
 * caller must recompose the page instead of repainting two rectangles. */
int ui_set_selected_row(int i)
{
    int was;
    ensure();
    if (i < 0 || i >= PG.n) return 0;
    was = ui_first;
    SEL = i;
    window_sync();
    return ui_first != was;
}

void ui_draw_row(int i)
{
    int slot;
    ensure();
    slot = i - ui_first;
    if (i < 0 || i >= PG.n || slot < 0 || slot >= VIS_ROWS) return;
    row(i);
}

/* the exact pixel rectangle ui_draw_row(i) writes (no other row, no preview card, no hint row);
 * a row outside the visible window has no rectangle (w = h = 0) */
void ui_row_box(int i, int *x, int *y, int *w, int *h)
{
    int slot;
    ensure();
    slot = i - ui_first;
    if (x) *x = LIST_X;
    if (y) *y = LIST_Y + slot * ROW_H;
    if (w) *w = (slot >= 0 && slot < VIS_ROWS) ? LIST_W : 0;
    if (h) *h = (slot >= 0 && slot < VIS_ROWS) ? ROW_H : 0;
}

/* ---- navanav EDIT: the value and preview interface the SET/EDIT mode drives --------------------
 * Upstream's page model keeps every value in *item->val (menu.h:8) and menu.c:123-131 change()
 * cycles it with `(*val + d + nch) % nch` -- a wrap, not a clamp.  These are that arithmetic,
 * addressed by ROW OF THE CURRENT PAGE, plus the one drawing call a value change needs: a value
 * change also repaints the preview card, because the card shows the item's value list.
 */
int ui_value_count(int i)
{
    ensure();
    if (i < 0 || i >= PG.n) return 0;
    const item *it = &PG.items[i];
    return (it->type == IT_CHOICE && it->choices) ? it->nch : 0;
}

int ui_value_get(int i)
{
    int n, v;
    ensure();
    n = ui_value_count(i);
    if (n <= 0 || !PG.items[i].val) return 0;
    v = *PG.items[i].val;
    if (v < 0 || v >= n) v = 0;                         /* menu.c:119 clampi(*val, 0, nch-1) */
    return v;
}

int ui_value_set(int i, int v)
{
    int n;
    ensure();
    n = ui_value_count(i);
    if (n <= 0 || !PG.items[i].val) return -1;
    /* The wrap itself is the caller's (navanav's nav_edit_step does menu.c:127's (v + d + nch) with
     * a two-branch wrap, so no runtime division -- and no __aeabi_uidivmod -- enters the image).
     * Here an out-of-range index is REFUSED rather than clamped: a caller bug must not fake a value
     * a row would then show. */
    if (v < 0 || v >= n) return -1;
    *PG.items[i].val = v;
    return v;
}

void ui_draw_preview(void) { ensure(); preview(); }

/* the exact pixel rectangle preview() writes: the card only (menu.c:921-948 PV_X/PV_Y/PV_W/PV_H) */
void ui_preview_box(int *x, int *y, int *w, int *h)
{
    if (x) *x = PV_X;
    if (y) *y = PV_Y;
    if (w) *w = PV_W;
    if (h) *h = PV_H;
}
