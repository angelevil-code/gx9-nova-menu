/* ui.c -- the NOVA menu page, driven by the navv8 page model (9 pages), with a live accent colour.
 *
 * NAVV8 = NAVV6 + WHAT THE SCREEN SAYS ABOUT ITSELF.
 *   navv6's page was accurate in what it DREW and silent about what it MEANT: a row that cannot
 *   change the camera looked exactly like one that can, and the SET key produced no visible event at
 *   all.  reports/ux-review-2026-12-09.md called the first defect H1 (24 of 28 rows) and the second
 *   H3 (the one users had already hit).  This file now draws three new things, all driven by state
 *   that already existed:
 *
 *   H1  a display-only row shows " *" after its label and its card caption; the row's help says
 *       "Preview only: does not change the camera".  Which rows those are is the MODEL's answer
 *       (nav_pages_v8.c nav_page_row_preview: nav_confirm_edit() commits only page 0), never a
 *       second list here.
 *   H3  the locked EDIT row gets a 2 px accent frame, a 3 -> 5 px rail and a ">" cursor, and the
 *       hint row switches from the NAV words to the EDIT words.
 *   M1/M2/M3/L1
 *       the hint row lost the fake "DISP Peek" keycap, "<> Select" (LEFT/RIGHT page, they never
 *       selected) became "<> Page", and the top-right slot stopped printing the literal "21:07" --
 *       the camera's clock was never read -- and prints the page position instead.  A key that hits
 *       a boundary, or a page that wraps, now says so in the hint row for a moment (nav_toast).
 *
 * WHAT THIS IS (and what it is not)
 *   navv2's "one page" closure (menu.h's real `page`/`item` structures drawn by a ~230-line
 *   transcription of menu.c's draw_page()/prow()/preview_item() against the unchanged gfx.c API),
 *   plus two changes, both driven by data:
 *
 *   1. THE PAGE MODEL IS nav_pages_v8.c (navlib/nav_pages.c + pages 4 Video and 5 Overlays +
 *      navv6's three pages + navv8's marks).  Page 0 is the Interface page that already runs on the
 *      GX9; every label, value list, value, help text and preview flag is fetched through
 *      nav_page_*() at page-build time, so the model is the single source of the menu's content --
 *      ui.c keeps no copy of it.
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
#include "nav_pages_v8.h"   /* navv6: the page model (9 pages / 47 rows / 147 values)            */
#include "ui.h"             /* navv3: this file's own contract, so the compiler checks it       */
/* navv10: the camera's page 0 is appended as ONE more page when REAL=1.  page0_page.c is a thin
 * dispatcher in front of nav_pages_v8.c (whose nine pages stay byte-identical to navv9's), and
 * page0_live.c owns the live read/commit of that page's 24 field rows.  In REAL=0 both are inert:
 * v11_page_count() is 9 and every accessor is nav_page_*()'s answer. */
#include "pages_v11.h"      /* navv11: navv10's 10 pages + camera page 9 + preview pages 2/3 */
#include "page0_live.h"
#include "page9_live.h"
/* navv39: the Looks page is a grid of film cards.  This module owns the swatch/name data and the
 * cell pixels; the page model here still owns the selection (ui_nav_sel) and the hints. */
#include "looks_grid.h"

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
/* navv8: the hint row's own rectangle.  ui.c:34 HINTS_Y was 444; the keycap frame starts at
 * HINTS_BASE-15 = 452 and the tallest glyph baseline is HINTS_BASE-1 = 466, so 444..480 covers the
 * whole strip with room for descenders.  It sits inside band 9 (432..480) and nothing else does,
 * which is what makes "repaint the hint row" a one-band, one-rectangle operation. */
#define HINTS_Y0   444
#define HINTS_H    (SCR_H - HINTS_Y0)    /* 36 */


/* novanav: SEL is runtime state now (novahold froze the screenshot at 0).  Upstream keeps the same
 * field per page (menu.c:72 `frame.sel`) and its pages read it live; this is that field. */
int ui_nav_sel;                          /* .bss: current row on the CURRENT page */
#define SEL ui_nav_sel

/* ---- the page-model state (navv3 A, navv4: 6 pages) ---------------------------------------------
 * PAGE 0's four values are the same non-static ints navv2 exposed: navanav's EDIT mode writes them,
 * nav_store persists them, check_navv4.py reads their .data defaults.  The other pages get their
 * own slots, seeded from nav_page_row_current() so the model, not this file, owns the start value.
 * ui_page is a word in .bss on purpose: the test reads the LIVE page straight out of RAM. */
#define UI_MAX_PAGES   13               /* navv9's 9 + camera 0 (9) + camera 9 (10) + 2/3   */
#define UI_MAX_ROWS    32               /* navv10: the camera page has 32 rows (was 8)      */
#define UI_MAX_CHOICES 32               /* navv10: item 0x90 has 32 values (was 20)         */

int ui_page;                             /* .bss: 0 = Interface */
static int ui_first;                     /* .bss: first row of the visible window (scroll)   */
static int ui_sel_mem[UI_MAX_PAGES];     /* .bss: each page remembers where the selection was */
static int ui_val_other[UI_MAX_PAGES][UI_MAX_ROWS];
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

/* ---- navv8 M3: the fake clock is gone ---------------------------------------------------------
 * Upstream ui.c:315 draws `p_state_text(5)` -- the camera's clock -- into the top-right slot.  The
 * port never read that, so navv4/5/6 hard-coded the literal "21:07" there instead (ui.c:85/313),
 * a string that is always wrong in exactly the place a photographer looks for the time.
 * reports/ux-review-2026-12-09.md M3: "do not let fake data occupy real data's slot".
 *
 * The payload does own one real, always-correct number: which page of how many this is.  It goes in
 * that slot ("3/9"), which also answers the review's L3 -- the page count existed in the model but
 * nowhere on screen, so a wrap from page 9 back to page 1 read as "it reset itself". */
static void ui_put_u(char *b, int v, int *n)   /* 0..99, no leading zero */
{
    if (v >= 10) b[(*n)++] = (char)('0' + (v / 10) % 10);  /* /10 by a constant: clang's magic
                                                            * multiply, so no __aeabi_idiv in the
                                                            * image (PAYLOAD-RULES: no undefined
                                                            * helpers) */
    b[(*n)++] = (char)('0' + v % 10);
}

static void page_index_text(char *b)           /* b must hold 8 bytes; "3/9" */
{
    int n = 0;
    ui_put_u(b, ui_page + 1, &n);
    b[n++] = '/';
    ui_put_u(b, v11_page_count(), &n);
    b[n] = 0;
}

/* ---- navv8 H1/H3: the two pieces of state this file now draws differently ---------------------
 * ui_edit_row  the row SET locked, -1 in NAV.  navanav.c owns the key state (nav_mode); this mirror
 *              exists because the ROW must change appearance the moment the mode does, and because
 *              a row drawn alone must stay byte-identical to that row inside ui_draw_page() -- both
 *              read the same field.
 * ui_toast_s   a transient message for the hint row ("First page", "Last row", ...).  navanav.c owns
 *              the countdown; ui.c owns the words.  NULL = draw the normal key legend. */
static int ui_edit_row = -1;
static const char *ui_toast_s;

void ui_edit_begin(int row)  { ui_edit_row = row; }
void ui_edit_end(void)       { ui_edit_row = -1; }
int  ui_edit_row_get(void)   { return ui_edit_row; }
void ui_toast(const char *s) { ui_toast_s = s; }
void ui_toast_end(void)      { ui_toast_s = 0; }
__attribute__((used)) const char *ui_toast_get(void) { return ui_toast_s; }

/* navv8 H1: is this row display-only?  The model decides (nav_pages_v8.c `preview`), this file only
 * draws the answer. */
static int row_preview(int i) { return v11_page_row_preview(ui_page, i); }

/* navv18: does this row's VALUE need the preview mark?  The model decides (pages_v11.c): a camera
 * row whose item is not on the measured write whitelist answers 1, and SET->confirm on it refuses
 * without a firmware call.  Whitelisted rows answer 0; pages 2/3 and the nine navv9 pages answer 0
 * too (pages 2/3 already carry the label mark, and they have no value list). */
static int value_locked(int i) { return v11_page_row_value_locked(ui_page, i); }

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
    /* navv10: the camera page's values are the CAMERA's, read at page build and re-read after every
     * commit, so its slot array belongs to page0_live.c (p0_slot) and not to this file's .bss.
     * navv11: camera page 9 owns its own slot array (p9_slot), same reason. */
    if (v11_page_is_camera(p)) return p0_slot(r);
    if (v11_page_is_p9(p)) return p9_slot(r);
    if (p < 0 || p >= UI_MAX_PAGES || r < 0 || r >= UI_MAX_ROWS) return 0;
    return &ui_val_other[p][r];
}

static void model_init(void)
{
    int p, r;
    for (p = 0; p < NAV_MAX_PAGES; p++)
        for (r = 0; r < UI_MAX_ROWS; r++)
            ui_val_other[p][r] = nav_page_row_current(p, r);
    /* navv10: the camera page (page 9) is NOT seeded here -- its values are the camera's, read by
     * v11_page_before_build()/p0_refresh() every time the page is built.
     * navv11: the live camera pages are not seeded either (value_slot() bypasses this array for
     * them); camera pages 2/3 ask the model, which answers -1 ("?") for every row.  Going through
     * v11_page_row_current() instead of a hard-coded -1 keeps the one definition of "no value". */
    for (p = NAV_MAX_PAGES; p < UI_MAX_PAGES; p++)
        for (r = 0; r < UI_MAX_ROWS; r++)
            ui_val_other[p][r] = v11_page_row_current(p, r);
}

static u32 accent(void);               /* defined below; the film theme uses the live accent */

/* navv39: page 6 is the film grid.  Eight rows in the page model, one per look, with no value
 * list: the cell IS the value.  looks_grid_prepare() is called HERE (and only here) so a flight
 * that never opens this page opens neither NOVASW.BIN nor NOVALU.TXT -- the property the navv36
 * equivalence suite relies on. */
#define FILM_PAGE 6

static void page_build_film(void)
{
    int r;
    (void)looks_grid_prepare();
    PG.title = "Film";
    PG.icon = 0;
    PG.items = ui_items;
    PG.n = LOOKS_N;
    PG.side = 0;
    PG.sub = 0;
    for (r = 0; r < LOOKS_N; r++) {
        ui_items[r].label = looks_grid_name(r);   /* static storage owned by looks_grid.c */
        ui_items[r].type = IT_CHOICE;
        ui_items[r].flags = 0;
        ui_items[r].icon = (i16)-1;
        ui_items[r].val = 0;
        ui_items[r].choices = 0;
        ui_items[r].nch = 0;
        ui_items[r].min = 0;
        ui_items[r].max = 0;
        ui_items[r].step = 0;
        ui_items[r].unit = 0;
        ui_items[r].changed = 0;
        ui_items[r].sub = 0;
        ui_items[r].help = 0;
        ui_items[r].info = 0;
    }
}

/* the grid's colours: the page's own theme tokens, so the film page cannot drift from the rest of
 * the menu.  The accent is live (the Accent colour row). */
static looks_grid_theme film_theme(void)
{
    looks_grid_theme t;
    t.bg = U_BG; t.row = U_ROW; t.line = U_LINE;
    t.text = U_TEXT; t.dim = U_DIM; t.accent = accent();
    return t;
}

/* build PG/ui_items/ui_choices for ui_page.  Every string is a nav_pages.c pointer: tr() then keys
 * the language pack by FNV over the upstream English text, which is why ui.c must not copy them. */
static void page_build(void)
{
    int r, k, n;
    /* navv10: read the camera page's fields BEFORE any of its strings/values are fetched, so the
     * page is built with the camera's current state and not with what it held last time. */
    v11_page_before_build(ui_page);
    if (ui_page == FILM_PAGE) { page_build_film(); return; }
    n = v11_page_rows(ui_page);
    if (n > UI_MAX_ROWS) n = UI_MAX_ROWS;
    PG.title = v11_page_title(ui_page);
    PG.icon = 0;
    PG.items = ui_items;
    PG.n = n;
    PG.side = 0;
    PG.sub = 0;
    for (r = 0; r < n; r++) {
        int nch = v11_page_row_choices(ui_page, r);
        if (nch > UI_MAX_CHOICES) nch = UI_MAX_CHOICES;
        if (nch < 0) nch = 0;
        for (k = 0; k < nch; k++) ui_choices[r][k] = v11_page_row_value(ui_page, r, k);
        ui_items[r].label = v11_page_row_label(ui_page, r);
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
        ui_items[r].help = v11_page_row_help(ui_page, r);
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
int ui_page_count(void) { return v11_page_count(); }
int ui_page_index(void) { return ui_page; }

/* Switch to page p.  A page change replaces title, rows, values and card at once, so the caller
 * must recompose (the payload calls compose()); nothing here draws.  The selection is kept per
 * page (menu.c:72 keeps frame.sel per screen), clamped to the new row count. */
int ui_set_page(int p)
{
    int n = v11_page_count();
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
    int n = v11_page_count(), p = ui_page + 1;
    if (n <= 0) return 0;
    if (p >= n) p = 0;
    return ui_set_page(p);
}

int ui_page_prev(void)
{
    int n = v11_page_count(), p = ui_page - 1;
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

/* ui.c:180-185 ui_caption(): upper case, F_XS, letter spacing reduced until it fits.
 * navv8 H1: `mark` appends " *" when the row is display-only, so the caption under the preview card
 * says the same thing the row line does (the card is what a user reads when deciding).
 *
 * THE TRANSLATION HAPPENS FIRST, THEN THE MARK.  g_upper() translates what it is given, and the
 * pack's key is the FNV of the ENGLISH LABEL -- "Aspect Ratio *" is not a key, so appending the mark
 * before the lookup silently falls back to English and a Chinese menu shows "ASPECT RATIO *". */
static void caption(int cx, int y, const char *s, int maxw, int mark)
{
    char b[64], u[64]; int n = 0, i;
    const char *t = tr(s);
    for (i = 0; t[i] && i < 60; i++) b[n++] = t[i];
    if (mark && n < 62) { b[n++] = ' '; b[n++] = '*'; }
    b[n] = 0;
    g_upper(u, b, sizeof u);          /* tr() on an already-translated string is a no-op */
    int tr2 = 48; while (tr2 > 0 && g_textb_w(&F_XS, u, tr2) > maxw) tr2 -= 8;
    g_textb_cfit(&F_XS, cx, y, u, U_DIM, tr2, maxw);
}

/* ui.c:62-81 + ui.c:273-305 top bar, reduced to what this page shows (no pill, no battery, no
 * close button, no touch targets).  ui_wordmark() is skipped: it uses g_line8/g_convex.
 *
 * navv8 M3: the right-hand slot used to print the literal "21:07" (navv4/5/6 ui.c:313).  It now
 * prints the page position, the only number at the top of this page that is guaranteed true. */
static void top_bar(void)
{
    char idx[8];
    int x = 24;
    int w = g_textb(&F_XS, x, 30, "NOVA", U_DIM, 40);
    int x2 = x + w + 12;
    g_fill(x2, 20, 1, 16, U_LINE);
    g_textb_fit(&F_LG, x2 + 25, 42, PG.title, U_TEXT, 0, 424 - (x2 + 25));
    page_index_text(idx);
    g_textb_r(&F_MDB, 696, 25, idx, U_TEXT, 0);
}

/* the value text of one item, exactly menu.c:901 value_text() for the types used here.
 * row-3 fix: 0x1A's 0x08 is a known "AUTO" state (p0_index == P0_IDX_AUTO), not an unknown "?" --
 * the raw code is still logged by page0_live.c, and 0x08 is NOT added to the row's choices. */
static const char *value_of(int row, const item *it)
{
    /* navv22: the "Exit NOVA" action row has no value list; draw the key that acts on it instead
     * of the "?" a value-less row would otherwise show.  Only the last page's last row matches. */
    if (v11_page_is_exit_row(ui_page, row)) return "SET";
    if (v11_page_is_camera(ui_page) && p0_index(row) == P0_IDX_AUTO) return "AUTO";
    if (it->type == IT_CHOICE && it->val && it->choices) {
        int v = *it->val;
        /* navv10: -1 = "the camera's value is not in this row's list" (or the row has no field at
         * all).  Draw "?" instead of clamping to the first entry: navv8 already called that clamp a
         * lie for a placeholder row, and on the camera page it would be a lie about the camera. */
        if (v < 0) return "?";
        if (v >= it->nch) v = 0;
        return it->choices[v];
    }
    return "";
}

/* menu.c:895-920 prow(): label F_ROW at baseline cy+8, value F_MDB right aligned + chevron.
 * navv3: `i` is the ROW of the page, `slot` its position in the visible window (menu.c's
 * row_y(i) - scroll, menu.c:145-150).  With page 0's four rows on screen slot == i, so the pixels
 * are the navv1 screenshot's.
 *
 * navv8 adds two marks to this function and nothing else:
 *   H1  a display-only row gets " *" after its label (the model says which rows; see row_preview()).
 *       The asterisk is a separate g_textb() at the label's own advance + 6 px, NOT part of the
 *       label string -- the pack keys translations by the FNV of the English label, so a label that
 *       grew a "*" would silently stop being translated.
 *   H3  the locked EDIT row gets a 2 px accent frame, its rail thickens 3 -> 5 px and a chevron
 *       cursor appears at its left.  That is what makes "SET" a visible event: navv4/5/6 painted
 *       NOTHING on entering the mode (their test asserted the zero), which is the "I pressed it and
 *       nothing happened" complaint. */
static void row(int i)
{
    const item *it = &PG.items[i];
    int slot = i - ui_first;
    int y = LIST_Y + slot * ROW_H, cy = y + ROW_H / 2, base = cy + 8;
    int edit = (i == ui_edit_row);
    u32 acc = accent();
    g_fill(LIST_X, y, LIST_W, ROW_H, U_BG);  /* a row is also drawn on its own (see ui_draw_row) */
    if (slot) g_fill(LIST_X + 20, y, LIST_W - 40, 1, U_LINE);
    if (i == SEL) {
        g_rrect(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, U_ROW_SEL);       /* ui.c:118 */
        g_rrect(LIST_X, y + 12, 3, ROW_H - 24, 1, acc);                 /* navv3 B: the rail */
    }
    if (edit) {
        g_rframe(LIST_X, y + 2, LIST_W, ROW_H - 4, 12, 2, acc);         /* navv8 H3: the state frame  */
        g_rrect(LIST_X, y + 10, 5, ROW_H - 20, 2, acc);                 /* ... the rail, 3 -> 5 px    */
        chev(LIST_X + 8, cy, acc);                                      /* ... and the ">" cursor     */
    }
    {
        int w = g_textb(&F_ROW, LIST_X + 20, base, it->label, (i == SEL) ? U_TEXT : U_DIM, 0);
        if (row_preview(i))                                             /* navv8 H1: the " *" mark     */
            g_textb(&F_ROW, LIST_X + 20 + w + 6, base, "*",
                    (i == SEL) ? U_TEXT : U_DIM, 0);
    }
    {
        int xr = LIST_X + LIST_W - 34;                                  /* menu.c:912 */
        u32 vc = (i == SEL) ? acc : U_DIM;
        const char *vt = value_of(i, it);
        /* navv18: " *" after the value of a camera row whose write the whitelist refuses.  The
         * star is drawn to the right of a right-aligned value, so the value moves left by the
         * star's own advance; a whitelisted row takes the original one-call path and its pixels
         * are exactly navv17's. */
        if (value_locked(i)) {
            int sw = g_textb_w(&F_MDB, "*", 0);
            g_textb_r(&F_MDB, xr - sw - 4, base, vt, vc, 0);
            g_textb(&F_MDB, xr - sw, base, "*", vc, 0);
        } else {
            g_textb_r(&F_MDB, xr, base, vt, vc, 0);
        }
    }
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
    g_textb_c(&F_LG, cx, PV_Y + 112, value_of(SEL, it), U_TEXT, 0);           /* menu.c:930 */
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
    caption(cx, PV_Y + PV_H - 14, it->label, PV_W - 16, row_preview(SEL));  /* menu.c:947 */
}

/* ui.c:83-97 keycap width, ui.c:99-110 hint row. */
static int keycap_w(const char *k)
{
    int arrow = (k[0] == '<' || k[0] == '^' || k[0] == '>' || k[0] == 'v') && (!k[1] || k[1] == '>' || k[1] == 'v');
    if (arrow) return k[1] ? 34 : 22;
    return g_textb_w(&F_XS, k, 16) + 14;
}

/* ---- navv8 M1/M2: the hint row now says what the keys DO, and only the keys that do it ----------
 * WHAT WAS WRONG (reports/ux-review-2026-12-09.md M1, M2).  The row was one fixed legend, identical
 * in NAV and in EDIT:
 *
 *     <> Select   ^v Change   SET Set   Fn2 Back   DISP Peek
 *
 *   * "<> Select" was wrong: LEFT/RIGHT page the list, in NAV, and are ignored in EDIT.  The word
 *     "Select" belonged to UP/DOWN.
 *   * "^v Change" was only true in EDIT.  In NAV the same keys move the selection.
 *   * "DISP Peek" was a FAKE KEY: DISP is decoded nowhere (nav_key() has no branch for it) and no
 *     card sets KEY_DISP.  A keycap for a key that cannot work is the purest form of the defect this
 *     release removes, so it is deleted rather than implemented (the review's other option).
 *   * One legend for two modes is why "which mode am I in?" had no on-screen answer at all.
 *
 * NAV / EDIT now carry their own words.  Both sets are English source strings (the pack's FNV
 * keys) so navv8's zh pack translates them: 选择 / 翻页 / 修改 / 退出, 改值 / 确认 / 取消. */
static const char *const NAV_K[4] = { "^v", "<>", "SET", "Fn2" };
static const char *const NAV_L[4] = { "Select", "Page", "Change", "Exit" };
static const char *const EDT_K[3] = { "^v", "SET", "Fn2" };
static const char *const EDT_L[3] = { "Value", "Confirm", "Cancel" };

/* navv39: the film grid has its own three-key legend.  LEFT/RIGHT move the cursor on this page
 * (they do not flip it), so the words say Move, not Page. */
static const char *const FLM_K[3] = { "^v<>", "SET", "Fn2" };
static const char *const FLM_L[3] = { "Move", "Apply", "Back" };
static int hint_n(void)            { return (ui_page == FILM_PAGE) ? 3 : ((ui_edit_row >= 0) ? 3 : 4); }
static const char *hint_k(int i)   { return (ui_page == FILM_PAGE) ? FLM_K[i] : ((ui_edit_row >= 0) ? EDT_K[i] : NAV_K[i]); }
static const char *hint_l(int i)   { return (ui_page == FILM_PAGE) ? FLM_L[i] : ((ui_edit_row >= 0) ? EDT_L[i] : NAV_L[i]); }

static unsigned hint_width_sum(void)
{
    unsigned n = 0;
    int i, m = hint_n();
    for (i = 0; i < m; i++) {
        n += (unsigned)g_textb_w(&F_XS, hint_k(i), 16);
        n += (unsigned)g_textb_w(&F_SM, hint_l(i), 0);
    }
    return n;
}

/* navv8 L1: a toast replaces the legend for the few frames it lives.  It is the visible answer to a
 * key that otherwise does nothing at all -- "at the first row" used to be a silent `return`, and a
 * page that wraps from 9 to 1 looked like the menu had reset itself. */

/* navv38: the status line's "Look off" badge.  One .bss flag, set by navanav.c before every draw;
 * the text is a constant so the width can be measured without a table lookup. */
#define LOOK_OFF_TEXT "Look off"
static int ui_look_off_on;                   /* .bss: the badge is on this frame */
void ui_look_off_set(int on) { ui_look_off_on = on ? 1 : 0; }
int  ui_look_off(void) { return ui_look_off_on; }

static void hints(void)
{
    /* navv8: fill the strip first.  row() and preview() do the same for their own rectangles, and
     * it is what makes "draw the hint row alone" equal "draw the whole page": without it a toast
     * would be painted OVER the legend instead of replacing it, and a full-page draw would leave a
     * toast's glyphs under the legend.  (gfx's primitives CLAMP a rectangle to the band instead of
     * rejecting it, so leaving the fill out is not a no-op -- it is stale text.) */
    g_fill(0, HINTS_Y0, SCR_W, HINTS_H, U_BG);
    if (ui_toast_s) {
        g_textb_cfit(&F_SM, SCR_W / 2, HINTS_BASE - 1, ui_toast_s, accent(), 0, SCR_W - 96);
        return;
    }
    {
        int need = 0, m = hint_n(), i;
        int gap, x = 24;
        /* navv38: the badge takes its width OUT of the legend's room, so the two never overlap and
         * "draw the row alone" still equals "draw the whole page" (the property the repaint
         * contract is built on). */
        int badgew = ui_look_off_on ? (g_textb_w(&F_SM, LOOK_OFF_TEXT, 0) + 18) : 0;
        for (i = 0; i < m; i++) need += keycap_w(hint_k(i)) + 8 + g_textb_w(&F_SM, hint_l(i), 0);
        gap = 22;
        {   int room = SCR_W - 48 - need - badgew;
            /* No runtime divisor here.  `gap = room / (m - 1)` would pull __aeabi_idiv into the
             * image (PAYLOAD-RULES: no undefined helpers) -- and so would the "obvious" fix of a
             * ternary between two constant divisions, which clang merges into ONE variable-divisor
             * division (measured: it still emitted __aeabi_idiv).  m is 3 or 4, so: a shift for the
             * halving and a constant divisor for the third. */
            if (room < gap * (m - 1)) gap = (m == 3) ? (room >> 1) : (room / 3);
        }
        if (gap < 8) gap = 8;
        for (i = 0; i < m; i++) {
            int w = keycap_w(hint_k(i));
            g_rframe(x, HINTS_BASE - 15, w, 20, 6, 1, U_LINE);            /* ui.c:87 */
            g_textb(&F_XS, x + 7, HINTS_BASE - 1, hint_k(i), U_DIM, 16);  /* ui.c:95 */
            x += w + 8;
            x += g_textb(&F_SM, x, HINTS_BASE - 1, hint_l(i), U_DIM, 0);  /* ui.c:107 */
            x += gap;
        }
    }
    /* navv38: navv8's hint row is the status line.  When the look is off it says so, in the accent
     * colour, right-aligned where the legend cannot reach. */
    if (ui_look_off_on)
        g_textb_r(&F_SM, SCR_W - 22, HINTS_BASE - 1, LOOK_OFF_TEXT, accent(), 0);
}

void ui_draw_page(void)
{
    ensure();
    g_fill(0, 0, SCR_W, SCR_H, U_BG);
    top_bar();
    if (ui_page == FILM_PAGE) {
        looks_grid_theme t = film_theme();
        looks_grid_draw(SEL, &t);
        hints();
        return;
    }
    for (int i = ui_first; i < PG.n && i < ui_first + VIS_ROWS; i++) row(i);
    preview();
    hints();
}

/* navv22: the exit notice.  A page of its own, not a menu page: the menu model is about settings,
 * and after the release the model is no longer allowed to influence a single pixel.  Drawn in
 * absolute coordinates so navanav.c can present it band by band exactly like ui_draw_page().
 * Strings are NOT translated through tr(): they are the release's own report words and they must be
 * readable even if the card's language pack is missing (an English ASCII fallback is what every
 * unknown pack string already draws). */
void ui_draw_exit_notice(const char *line1, const char *line2, int ok)
{
    u32 acc = accent();
    g_fill(0, 0, SCR_W, SCR_H, U_BG);
    g_fill(0, 0, SCR_W, 6, acc);                                  /* the same accent rail colour */
    g_rframe(56, 150, SCR_W - 112, 180, 18, 2, ok ? RGB(90, 200, 130) : RGB(236, 170, 60));
    g_textb_c(&F_LG, SCR_W / 2, 186, line1, U_TEXT, 0);
    g_textb_c(&F_MDB, SCR_W / 2, 240, line2,
              ok ? RGB(110, 225, 150) : RGB(255, 190, 70), 0);
    g_textb_c(&F_SM, SCR_W / 2, 300,
              "The camera has the screen back. Power off, or keep shooting.",
              U_DIM, 0);
    g_textb_c(&F_XS, SCR_W / 2, 392, "NOVA 22", U_DIM, 48);
}

/* navv8 H3/L1: the hint row on its own.  A mode change and a toast change nothing else on the page,
 * so navanav.c repaints exactly this rectangle (ui_hints_box) out of one composed band.  Same
 * contract as ui_draw_row()/ui_draw_preview(): the standalone draw is what the full page draws. */
void ui_draw_hints(void) { ensure(); hints(); }

void ui_hints_box(int *x, int *y, int *w, int *h)
{
    if (x) *x = 0;
    if (y) *y = HINTS_Y0;
    if (w) *w = SCR_W;
    if (h) *h = HINTS_H;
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
/* page 0 only.  navv8 removed the fake clock ("21:07") and the five-word legend from this table:
 * the page position is computed at draw time and the legend depends on the MODE, so both are summed
 * live (chrome_width_sum / hint_width_sum) instead of being frozen as page-0 literals. */
static const twitem TW[] = {
    { &F_LG,  "Interface" },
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
};
#define NTW ((int)(sizeof TW / sizeof TW[0]))

/* the chrome EVERY page draws: the NOVA wordmark, the page position, and the hint row in force.
 * (The page TITLE is not chrome -- page 0 keeps it in TW[], pages 1..8 add it in page_width_sum.) */
static unsigned chrome_width_sum(void)
{
    char idx[8];
    page_index_text(idx);
    return (unsigned)g_text_w(&F_XS, "NOVA")
         + (unsigned)g_text_w(&F_MDB, idx)
         + (ui_toast_s ? (unsigned)g_text_w(&F_SM, ui_toast_s) : hint_width_sum());
}

/* pages 1..8: every row's label (+ its " *" mark), value, help and the card's list window */
static unsigned page_width_sum(void)
{
    unsigned n = 0;
    int i, k;
    n += (unsigned)g_text_w(&F_LG, PG.title);
    n += chrome_width_sum();
    if (ui_page == FILM_PAGE) { n += looks_grid_text_width_sum(); return n; }
    for (i = 0; i < PG.n; i++) {
        const item *it = &PG.items[i];
        n += (unsigned)g_text_w(&F_ROW, it->label);
        if (row_preview(i)) n += (unsigned)g_text_w(&F_ROW, "*");   /* navv8 H1 mark */
        n += (unsigned)g_text_w(&F_MDB, value_of(i, it));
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
    return n;
}

unsigned ui_text_width_sum(void)
{
    unsigned n = 0;
    ensure();
    if (ui_page != 0) return page_width_sum();
    for (int i = 0; i < NTW; i++) n += (unsigned)g_text_w(TW[i].f, TW[i].s);
    n += chrome_width_sum();     /* navv8: page position + the mode's hint row (both were literals) */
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
    if (ui_page == FILM_PAGE) {
        looks_grid_theme t;
        if (i < 0 || i >= PG.n) return;
        t = film_theme();
        looks_grid_draw_cell(i, SEL, &t);
        return;
    }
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
    if (ui_page == FILM_PAGE) {
        if (x) *x = looks_grid_cell_x(i);
        if (y) *y = looks_grid_cell_y(i);
        if (w) *w = (i >= 0 && i < PG.n) ? LOOKS_CELL_W : 0;
        if (h) *h = (i >= 0 && i < PG.n) ? LOOKS_CELL_H : 0;
        return;
    }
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
    {
        const item *it = &PG.items[i];
        /* navv10: on the camera page a row whose live value is not in its own table has NO editable
         * list -- that is the fail-safe half of the read.  Row-3 fix: 0x1A's 0x08 is the one known
         * exception (P0_IDX_AUTO): the state is known and the eight codes are all still selectable. */
        if (v11_page_is_camera(ui_page) && p0_index(i) < 0 && p0_index(i) != P0_IDX_AUTO) return 0;
        /* navv11: camera page 9 follows the same rule (0x0008 has a field but no table). */
        if (v11_page_is_p9(ui_page) && p9_index(i) < 0) return 0;
        return (it->type == IT_CHOICE && it->choices) ? it->nch : 0;
    }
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

void ui_draw_preview(void)
{
    ensure();
    if (ui_page == FILM_PAGE) return;      /* the grid has no preview card */
    preview();
}

/* the exact pixel rectangle preview() writes: the card only (menu.c:921-948 PV_X/PV_Y/PV_W/PV_H) */
void ui_preview_box(int *x, int *y, int *w, int *h)
{
    if (ui_page == FILM_PAGE) {            /* no card: an empty rectangle */
        if (x) *x = 0;
        if (y) *y = 0;
        if (w) *w = 0;
        if (h) *h = 0;
        return;
    }
    if (x) *x = PV_X;
    if (y) *y = PV_Y;
    if (w) *w = PV_W;
    if (h) *h = PV_H;
}
