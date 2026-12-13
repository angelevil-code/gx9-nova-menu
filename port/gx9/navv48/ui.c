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

/* ===========================================================================
 * navv48 -- THE LUMINOL PAGE (864 x 480, three columns, accent focus)
 * =========================================================================
 * WHERE THIS COMES FROM (credit where it is due -- see reports/navv48-2026-12-13.md 8):
 *   The layout, the colour table, the three-level focus behaviour, the "L1 collapses to a 40 px bar
 *   while the list has the focus" rule and the wide-canvas technique in gfx_wide.c are FuchaZ's,
 *   documented in his docs/analysis/Luminol-UI-2026-12-13.md 8.1/8.2/8.3 and shipped in his patch
 *   out/fuchaz-1213/patches/0020-luminol-ui-wide-focus-2026-12-13.patch.  The CODE here is written
 *   against OUR page model (nav_pages_v8.c / pages_v11.c: nine pages + the camera page + the film
 *   grid), which his tree does not have -- every geometry number below was re-derived for the
 *   864 px canvas and our 52 px row against our own label/value API, not copied blind.
 *
 * THE THREE COLUMNS (his 8.3, mapped onto our 864 x 480 raster):
 *   header      60 px      "// nova" (accent slash + white word) + the accent LED
 *   L1 rail     180 px     page titles, F_LG (the CJK pack carries the page titles in F_LG),
 *                          7 rows of 52; COLLAPSES to 40 px bars while the row is in EDIT
 *   L2 rail     160 px     the selected page's row labels, F_ROW
 *   list        rest       label F_ROW + value F_MDB, 7 rows of 52, zebra, 4 px scrollbar
 *   footer      baseline 458, the four keycaps the operator can actually press
 *
 * FOCUS: this build keeps OUR interaction (navv46's key table), so the ONLY mode the page has is
 * EDIT.  The two visual states are:
 *   NAV    L1 rail 180: the current page accent-filled, the rest of the rail dim; L2 row #1F1F1F
 *          with a neutral rail; the selected list row carries the accent rail + accent text.
 *   EDIT   L1 rail COLLAPSED to 40 px bars; L2 row #1F1F1F with the ACCENT rail; the locked list
 *          row FULLY accent-filled; the footer becomes Value / Confirm / Cancel.
 * (His third column-focus state does not exist here because his key table is not ported -- see
 * reports/navv48-2026-12-13.md 2 for the user's instruction that settled this.)
 *
 * WHAT IS NOT HERE ANY MORE: the 216 px preview card of menu.c:921-948 and every absolute
 * coordinate of the 720-wide list (P_X 12 / P_W 468 / PV_X 492 ...).  Values are drawn on the row
 * (that is Luminol's point), so ui_draw_preview()/ui_preview_box() answer "nothing".
 */

/* ---- theme: the Luminol palette (his 8.3: pure black, #141414/#1F1F1F/#161616/#383838/#626262,
 * #A0A0A0).  U_ACCENT is not a constant: accent() reads the Accent colour row, exactly as navv3 B
 * did, so the whole page still recolours from page 0 row 3. ---- */
#define U_BG          RGB(0, 0, 0)        /* pure black: the page owns the whole raster */
#define U_RAIL        RGB(20, 20, 20)     /* #141414 */
#define U_ROW         RGB(20, 20, 20)     /* #141414: the L2/l1 "this one is the parent" fill */
#define U_ROW_SEL     RGB(31, 31, 31)     /* #1F1F1F: his "当前行 #1F1F1F" */
#define U_ZEBRA       RGB(22, 22, 22)     /* #161616: the odd list row */
#define U_LINE        RGB(56, 56, 56)     /* #383838 */
#define U_LINE_STRONG RGB(98, 98, 98)     /* #626262 */
#define U_TEXT        RGB(242, 242, 245)
#define U_DIM         RGB(160, 160, 160)  /* #A0A0A0 */
#define U_DARK        RGB(20, 16, 0)      /* text on an accent fill (pages.c acct[0]) */
#define U_OK          RGB(90, 200, 130)   /* the header's accent LED */
#define U_TRACK       RGB(30, 30, 30)
#define U_THUMB       RGB(120, 120, 120)

/* ---- navv3 B: the accent is a TABLE, not a constant.  pages.c:254-255 theme_changed() ----
 *   static const u32 acc[]  = { RGB(255,196,0), RGB(226,36,44), RGB(40,200,190), RGB(236,236,240) };
 *   static const u32 acct[] = { RGB(20,16,0), RGB(255,255,255), RGB(0,24,22), RGB(16,16,18) };
 * acc[] is copied verbatim and indexed by the Accent colour row's value (4 values -> 4 colours, the
 * same four names the row lists: Lumix yellow / Leica red / Teal / Mono).  acct[0] is U_DARK above --
 * the colour the Luminol page prints ON an accent fill (his "深色竖条", pages.c acct[]). */
static const u32 ACC_RGB[4] = {
    RGB(255, 196, 0),       /* 0 Lumix yellow */
    RGB(226, 36, 44),       /* 1 Leica red    */
    RGB(40, 200, 190),      /* 2 Teal         */
    RGB(236, 236, 240),     /* 3 Mono         */
};
#define ACCENT_ROW 3            /* page 0 row 3 = "Accent colour" (pages.c:233) */

/* ---- layout: 864 x 480, his 8.3 numbers ---- */
#define UI_W          864                 /* the whole panel: gfx_wide.c compiled the renderer at 864 */
#define HDR_H         60
#define L1_W          180                 /* the expanded page rail */
#define L1_COLLAPSED  40                  /* ... and the bar it collapses to under list focus */
#define L2_W          160
#define LIST_PAD      10
#define LIST_Y        70                  /* first row's top: below the 60 px header */
#define ROW_H         52
#define VIS_ROWS      7
#define HINTS_BASE    458                 /* the keycap baseline (his footer spec) */
#define HINTS_Y0      440                 /* the strip's top; its rule line sits at 440 */
#define HINTS_H       (SCR_H - HINTS_Y0)  /* 40 */

/* the film page (page 6) keeps its own 720-wide 4x3 grid: the twelve cans are a two-dimensional
 * shelf, not a list, and navv39's geometry (looks_grid.h) is what the film suite pins.  It is drawn
 * on this 864 canvas with the page's own background, so there is no "strip" on its right either. */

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

/* ui.c:83-97 keycap width (unchanged: the same four caps are drawn, only their words changed). */
static int keycap_w(const char *k)
{
    int arrow = (k[0] == '<' || k[0] == '^' || k[0] == '>' || k[0] == 'v') && (!k[1] || k[1] == '>' || k[1] == 'v');
    if (arrow) return k[1] ? 34 : 22;
    return g_textb_w(&F_XS, k, 16) + 14;
}

/* ---- the footer legend (his 8.3: "<> Select  ^v Change  SET Set  Fn2 Back") -------------------
 * The words are the footer's own English catalogue keys; tr() translates them like every other
 * string on this page (the navv46 pack carries Back/Move/Apply; Select/Change/Set fall back to
 * English exactly as navv46's "Select/Page/Change/Exit" already did -- the pack is NOT regenerated
 * for this build, because the shipped card keeps its NOVALANG.BIN: reports/navv48-2026-12-13.md 7). */
static const char *const NAV_K[4] = { "<>", "^v", "SET", "Fn2" };
static const char *const NAV_L[4] = { "Select", "Change", "Set", "Back" };
static const char *const EDT_K[3] = { "^v", "SET", "Fn2" };
static const char *const EDT_L[3] = { "Value", "Confirm", "Cancel" };

/* navv39: the film page has its own three-key legend.  LEFT/RIGHT move the grid cursor on that page
 * (they do not change the column), so the words say Move, not Select. */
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

/* navv38: the status line's "Look off" badge.  One .bss flag, set by navanav.c before every draw;
 * the text is a constant so the width can be measured without a table lookup.  In the Luminol
 * footer it keeps its slot: right-aligned on the same baseline, out of the legend's way. */
#define LOOK_OFF_TEXT "Look off"
static int ui_look_off_on;                   /* .bss: the badge is on this frame */
void ui_look_off_set(int on) { ui_look_off_on = on ? 1 : 0; }
int  ui_look_off(void) { return ui_look_off_on; }

/* ---- THE ONE "FOCUS" THIS INTERACTION HAS IS EDIT -----------------------------------------
 * His three-level focus state machine is NOT ported: the user's instruction was "his menu logic is
 * wrong, take the look, keep ours" (reports/navv48-2026-12-13.md 2).  Our key table is navv46's --
 * UP/DOWN move the row, LEFT/RIGHT page, SET enters EDIT / confirms, BACK cancels or leaves -- and
 * the one mode it really has is EDIT.  That is what drives the visual states he described:
 *   NAV   L1 rail 180 px, the current page accent-filled; L2 row #1F1F1F + grey rail;
 *         the selected list row carries the accent rail and the accent text.
 *   EDIT  the L1 rail COLLAPSES to 40 px bars (the operator is in the value editor, the page rail
 *         is out of the way), the L2 row keeps its accent rail, and the locked list row is FULLY
 *         accent-filled -- his "列表焦点" look, on the state our interaction actually has.
 * ui_edit_row is the mirror navanav.c already keeps, so the renderer needs no new state at all. */
static int ui_l1_first;                       /* .bss: first visible row of the page rail */

static int lum_edit(void)   { return ui_edit_row >= 0; }
static int lum_l1w(void)    { return lum_edit() ? L1_COLLAPSED : L1_W; }
static int lum_l2x(void)    { return lum_l1w() + 1; }
static int lum_listx(void)  { return lum_l2x() + L2_W + 1 + LIST_PAD; }
static int lum_listw(void)  { return UI_W - LIST_PAD - 4 - LIST_PAD - lum_listx(); }

/* no runtime divisor in the image (PAYLOAD-RULES: no undefined helpers, and a `% n` would pull
 * __aeabi_idivmod in): a bounded subtraction loop, same answer, ~360 iterations worst case.
 *
 * The empty asm is NOT decoration: clang -O1 recognises the subtraction loop as an unsigned
 * division and emits a call to __aeabi_uidiv (measured: the first navv48 link failed on exactly
 * that symbol, referenced by out/ui.o:(lum_div)).  Keeping the running remainder in a register the
 * compiler must treat as clobbered breaks the idiom, so the object stays self-contained -- the same
 * property navv3..navv46's hand-written wraps were protecting. */
static int lum_div(int n, int d)
{
    int q = 0;
    if (d <= 0) return 0;
    for (;;) {
        int m = n - d;
        __asm__ volatile("" : "+r" (m));
        if (m < 0) break;
        n = m;
        q++;
    }
    return q;
}

/* the header: "//" in the accent, "nova" in white, and the accent LED at the right edge.
 * (His 8.3.  The page index "3/9" of navv8's top bar is NOT lost: the L1 rail itself now shows
 * which page is current, which is what that number was standing in for.) */
static void lum_header(void)
{
    int cx = UI_W - 30, cy = HDR_H / 2;
    g_fill(0, 0, UI_W, HDR_H, U_BG);
    g_textb(&F_LG, 18, 42, "//", accent(), 0);
    g_textb(&F_LG, 52, 42, "nova", U_TEXT, 0);
    g_rrect(cx - 8, cy - 8, 16, 16, 8, U_ROW_SEL);
    g_rrect(cx - 5, cy - 5, 10, 10, 5, U_OK);
    g_fill(0, HDR_H - 1, UI_W, 1, U_LINE);
}

/* the L1 page rail.  L1 focus: the current page is an accent FILL with a dark bar in it (his
 * "当前页 accent 填充 + 深色竖条").  L2/list focus: the fill dims to #1F1F1F and the bar carries the
 * accent instead, so the eye follows the column that owns the keys.  List focus collapses the rail
 * to 40 px bars -- the Luminol three-column silhouette. */
static void lum_l1(void)
{
    int n = ui_page_count(), l1w = lum_l1w(), k;
    if (ui_page < ui_l1_first) ui_l1_first = ui_page;
    if (ui_page >= ui_l1_first + VIS_ROWS) ui_l1_first = ui_page - VIS_ROWS + 1;
    if (ui_l1_first < 0) ui_l1_first = 0;
    g_fill(0, HDR_H, UI_W, SCR_H - HDR_H, U_BG);            /* the rail's own ground */
    g_fill(l1w, HDR_H, 1, SCR_H - HDR_H, U_LINE);           /* the divider to L2 */
    if (lum_edit()) {                                       /* EDIT: bars only (40 px) */
        for (k = 0; k < VIS_ROWS; k++) {
            int p = ui_l1_first + k, y = LIST_Y + k * ROW_H;
            if (p >= n) break;
            g_fill(l1w / 2 - 2, y + 13, 4, ROW_H - 26, (p == ui_page) ? accent() : U_LINE_STRONG);
        }
        return;
    }
    for (k = 0; k < VIS_ROWS; k++) {
        int p = ui_l1_first + k, y = LIST_Y + k * ROW_H;
        const char *t;
        if (p >= n) break;
        t = v11_page_title(p);                              /* the model's title (tr() inside) */
        if (p == ui_page) {                                 /* our page is always the rail's */
            g_fill(10, y, l1w - 20, ROW_H, accent());       /* accent block: "this is where */
            g_fill(20, y + 13, 4, ROW_H - 26, U_DARK);      /* you are" (his L1-focus look) */
            g_textb_fit(&F_LG, 34, y + ROW_H / 2 + 8, t, U_DARK, 0, l1w - 44);
        } else {
            g_textb_fit(&F_LG, 34, y + ROW_H / 2 + 8, t, U_DIM, 0, l1w - 44);
        }
    }
}

/* the L2 row rail: the current page's row labels, scrolling with the list's own window
 * (ui_first/VIS_ROWS), so the two columns can never disagree about which row is where. */
static void lum_l2(void)
{
    int l2x = lum_l2x(), k;
    g_fill(l2x, HDR_H, L2_W + 1, SCR_H - HDR_H, U_BG);
    g_fill(l2x + L2_W, HDR_H, 1, SCR_H - HDR_H, U_LINE);
    for (k = 0; k < VIS_ROWS; k++) {
        int i = ui_first + k, y = LIST_Y + k * ROW_H;
        const item *it;
        if (i >= PG.n) break;
        it = &PG.items[i];
        if (i == SEL) {
            /* the selected row: #1F1F1F with the ACCENT rail when the list owns the keys (EDIT),
             * and the same fill with our neutral rail otherwise -- his two L2 states, mapped onto
             * our two states. */
            g_fill(l2x + 10, y, L2_W - 20, ROW_H, U_ROW_SEL);
            g_fill(l2x + 20, y + 13, 4, ROW_H - 26, lum_edit() ? accent() : U_LINE_STRONG);
            g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_TEXT, 0, L2_W - 44);
        } else {
            g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_DIM, 0, L2_W - 44);
        }
    }
}

/* the right list: zebra rows, label + value on one line (no preview card any more), a 4 px
 * scrollbar, and the accent rail / full fill that says where the focus and the edit are. */
static void lum_list(void)
{
    int lx = lum_listx(), lw = lum_listw(), k;
    g_fill(lx, HDR_H, UI_W - lx, SCR_H - HDR_H, U_BG);
    for (k = 0; k < VIS_ROWS; k++) {
        int i = ui_first + k, y = LIST_Y + k * ROW_H;
        const item *it;
        int sel, edit, chevron, full;
        u32 lcol, vcol, acc;
        if (i >= PG.n) break;
        it = &PG.items[i];
        sel = (i == SEL);
        edit = (sel && ui_edit_row == i);
        full = edit;                                    /* EDIT: the locked row is fully accent */
        acc = accent();
        if ((k & 1) != 0) g_fill(lx, y, lw, ROW_H, U_ZEBRA);
        if (full) {
            g_fill(lx, y, lw, ROW_H, acc);
            g_fill(lx + 10, y + 13, 4, ROW_H - 26, U_DARK);
        } else if (sel) {
            g_fill(lx + 10, y + 13, 4, ROW_H - 26, acc);    /* the accent rail */
        }
        lcol = full ? U_DARK : (sel ? acc : U_TEXT);
        vcol = full ? U_DARK : (sel ? acc : (it->val ? U_TEXT : U_DIM));
        chevron = (it->type == IT_CHOICE && it->choices && it->nch > 1);
        {
            int w = g_textb_fit(&F_ROW, lx + 24, y + ROW_H / 2 + 8, it->label, lcol, 0,
                                lw - 48 - (chevron ? 18 : 0));
            /* navv8 H1: a display-only row keeps its " *" mark (the model decides which rows) */
            if (row_preview(i))
                g_textb(&F_ROW, lx + 24 + w + 6, y + ROW_H / 2 + 8, "*", lcol, 0);
        }
        if (it->type == IT_CHOICE && it->choices) {
            int xr = lx + lw - 24 - (chevron ? 18 : 0);
            const char *vt = value_of(i, it);
            /* navv18: a camera row whose write the whitelist refuses keeps its " *" after the value */
            if (value_locked(i)) {
                int sw = g_textb_w(&F_MDB, "*", 0);
                g_textb_r(&F_MDB, xr - sw - 4, y + ROW_H / 2 + 8, vt, vcol, 0);
                g_textb(&F_MDB, xr - sw, y + ROW_H / 2 + 8, "*", vcol, 0);
            } else {
                g_textb_r(&F_MDB, xr, y + ROW_H / 2 + 8, vt, vcol, 0);
            }
        }
        if (chevron) chev(lx + lw - 16, y + ROW_H / 2, sel ? acc : U_DIM);
    }
    /* the scrollbar: 4 px, right edge, thumb proportional to the window (his 8.3 "7 行可见") */
    g_fill(UI_W - 14, LIST_Y, 4, VIS_ROWS * ROW_H, U_TRACK);
    if (PG.n > VIS_ROWS) {
        int inner = VIS_ROWS * ROW_H - 4;
        int th = lum_div(inner * VIS_ROWS, PG.n);
        int ty;
        if (th < 28) th = 28;
        if (PG.n > 1) ty = LIST_Y + 2 + lum_div((inner - th) * SEL, PG.n - 1);
        else ty = LIST_Y + 2;
        g_fill(UI_W - 14, ty, 4, th, U_THUMB);
    } else {
        g_fill(UI_W - 14, LIST_Y, 4, VIS_ROWS * ROW_H, U_LINE);
    }
}

/* the footer: the keycaps the operator can press RIGHT NOW (navv8's design, kept), plus the
 * navv38 "Look off" badge on the right of the same baseline.  A toast replaces the legend. */
static void lum_hints(void)
{
    int x = lum_listx();
    g_fill(0, HINTS_Y0, UI_W, HINTS_H, U_BG);                /* the strip is ours: no stale glyphs */
    g_fill(x, HINTS_Y0, UI_W - x, 1, U_LINE);                /* his rule line above the keycaps */
    if (ui_toast_s) {
        g_textb_cfit(&F_SM, x + (UI_W - x) / 2, HINTS_BASE - 1, ui_toast_s, accent(), 0,
                     UI_W - x - 32);
    } else {
        int need = 0, gap = 18, i, m = hint_n(), badgew;
        for (i = 0; i < m; i++) need += keycap_w(hint_k(i)) + 8 + g_textb_w(&F_SM, hint_l(i), 0);
        badgew = ui_look_off_on ? (g_textb_w(&F_SM, LOOK_OFF_TEXT, 0) + 18) : 0;
        if (x + need + gap * (m - 1) + badgew > UI_W - 10) gap = 8;
        for (i = 0; i < m; i++) {
            int w = keycap_w(hint_k(i));
            g_rframe(x, HINTS_BASE - 15, w, 20, 6, 1, U_LINE);
            g_textb(&F_XS, x + 7, HINTS_BASE - 1, hint_k(i), U_DIM, 16);
            x += w + 8;
            x += g_textb(&F_SM, x, HINTS_BASE - 1, hint_l(i), U_DIM, 0);
            x += gap;
        }
        if (ui_look_off_on)
            g_textb_r(&F_SM, UI_W - 22, HINTS_BASE - 1, LOOK_OFF_TEXT, accent(), 0);
    }
}

void ui_draw_page(void)
{
    ensure();
    g_fill(0, 0, UI_W, SCR_H, U_BG);                         /* the WHOLE 864 px canvas */
    lum_header();
    if (ui_page == FILM_PAGE) {
        /* the film shelf: its own 4x3 geometry (looks_grid.h), on the 864 canvas */
        looks_grid_theme t = film_theme();
        looks_grid_draw(SEL, &t);
        lum_hints();
        return;
    }
    lum_l1();
    lum_l2();
    lum_list();
    lum_hints();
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
    /* navv48: the notice is composed at the panel's own width (864), like every other page. */
    g_fill(0, 0, UI_W, SCR_H, U_BG);
    g_fill(0, 0, UI_W, 6, acc);                                   /* the same accent rail colour */
    g_rframe(56, 150, UI_W - 112, 180, 18, 2, ok ? RGB(90, 200, 130) : RGB(236, 170, 60));
    g_textb_c(&F_LG, UI_W / 2, 186, line1, U_TEXT, 0);
    g_textb_c(&F_MDB, UI_W / 2, 240, line2,
              ok ? RGB(110, 225, 150) : RGB(255, 190, 70), 0);
    g_textb_c(&F_SM, UI_W / 2, 300,
              "The camera has the screen back. Power off, or keep shooting.",
              U_DIM, 0);
    g_textb_c(&F_XS, UI_W / 2, 392, "NOVA 22", U_DIM, 48);
}

/* navv8 H3/L1: the hint row on its own.  A mode change and a toast change nothing else on the page,
 * so navanav.c repaints exactly this rectangle (ui_hints_box) out of one composed band.  Same
 * contract as ui_draw_row()/ui_draw_preview(): the standalone draw is what the full page draws. */
void ui_draw_hints(void) { ensure(); lum_hints(); }

/* the footer strip's rectangle.  In the Luminol page the footer is the only element below the last
 * list row, so repainting exactly this strip is still "draw the footer alone". */
void ui_hints_box(int *x, int *y, int *w, int *h)
{
    if (x) *x = 0;
    if (y) *y = HINTS_Y0;
    if (w) *w = UI_W;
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

/* navv48: THE ROW IS NO LONGER AN INDEPENDENT RECTANGLE.  In the three-column page a selection
 * move also repaints the L2 rail's highlight, the L1 rail (whose WIDTH follows the focus) and the
 * footer, so "draw row i alone" is the whole page.  ui_row_box() therefore answers the whole page
 * and navanav.c's repaint path presents exactly that -- the property navv8 relied on ("a repaint is
 * pixel-identical to a full composition") survives, at the cost of a full recomposition per move
 * (measured: see reports/navv48-2026-12-13.md 6). */
void ui_draw_row(int i)
{
    (void)i;
    ensure();
    ui_draw_page();
}

/* the pixel rectangle ui_draw_row(i) writes.  It is the WHOLE PAGE now (see ui_draw_row above):
 * the three columns are coupled, so a row cannot be repainted on its own without knowing which
 * column has the focus and how wide the L1 rail currently is.  The hand-off is honest -- the caller
 * presents exactly what was drawn. */
void ui_row_box(int i, int *x, int *y, int *w, int *h)
{
    (void)i;
    ensure();
    if (x) *x = 0;
    if (y) *y = 0;
    if (w) *w = UI_W;
    if (h) *h = SCR_H;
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

/* navv48: there is NO preview card any more -- Luminol puts the value on the row itself, which is
 * what the 216 px card of menu.c:921-948 was standing in for.  The API stays (navanav.c calls it
 * from its repaint paths) and does nothing, and its rectangle is empty, so a caller that "presents
 * the preview" writes no pixel. */
void ui_draw_preview(void)
{
    ensure();
}

/* the exact pixel rectangle preview() writes: the card only (menu.c:921-948 PV_X/PV_Y/PV_W/PV_H) */
void ui_preview_box(int *x, int *y, int *w, int *h)
{
    if (x) *x = 0;
    if (y) *y = 0;
    if (w) *w = 0;
    if (h) *h = 0;
}
