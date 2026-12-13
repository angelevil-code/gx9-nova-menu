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
 *                          7 rows of 52; COLLAPSES to 40 px bars while ui_focus_zone == LIST
 *   L2 rail     160 px     the selected page's row labels, F_ROW
 *   list        rest       label F_ROW + value F_MDB, 7 rows of 52, zebra, 4 px scrollbar
 *   footer      baseline 458, the four keycaps the operator can actually press
 *
 * FOCUS (ui_focus_zone, set by navanav.c's nav_focus through ui_set_focus()):
 *   L1          L1 current page accent-filled; L2 parent row #1F1F1F; list selection = accent rail
 *   L2          L1 current page #1F1F1F + accent rail; L2 selected row accent-filled; list rail
 *   LIST        L1 collapsed to 40 px bars; L2 parent row #1F1F1F + accent rail; the selected list
 *               row is FULLY accent-filled
 *   EDIT        the locked row is fully accent (LIST's fill) and the footer becomes
 *               Value / Confirm / Cancel.  ui_edit_row is the mirror navanav.c already keeps.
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
