/* ui.h -- the NOVA menu page, built out of upstream NOVA's page model and the unchanged upstream
 * renderer (repo/developer/src/gfx.c + assets.c).
 *
 * This is the "menu page" closure of NOVA's UI: the real `page`/`item` structs of
 * repo/developer/src/menu.h filled from the data model in port/gx9/navlib/nav_pages.c (page 0 =
 * the Interface page the GX9 already runs, then Image Quality / Exposure / Focus), drawn with the
 * public gfx.h API.  It does NOT include menu.c / disp.c / hud.c / i18n.c.
 *
 * Where everything comes from (paths under repo/developer/src/):
 *   page model  menu.h:6-15
 *   content     port/gx9/navlib/nav_pages.c (cites pages.c:226-242,274 and natmenu_table.inc)
 *   layout      menu.c:28-40,895-983
 *   colours     menu.c:17-18, accents pages.c:254-255
 *   fonts       assets.c (Barlow OFL + Material Symbols Apache-2.0, 4-bit RLE)
 *   text        gfx.c:157-226
 *
 * The page owns the whole 720x480 raster (opaque background), so it can be presented over any
 * live-view buffer; g_present() converts it to the camera's 0xRRGGBBAA word.  The right 144 px of
 * the 864-wide panel are deliberately not touched by the page (firmware content stays there; the
 * payload fills that strip with the page background, see navanav.c).
 */
#pragma once

#include "gfx.h"

/* Draw the page in absolute screen coordinates. Safe to call once per band: gfx.c clips every
 * primitive to the band (g_band), exactly like menu.c's menu_draw(). */
void ui_draw_page(void);


/* Sum of the advance widths of every string the page draws (gfx.c:g_text_w), used by the unicorn
 * test as a per-string / per-glyph measurement oracle. Independent of the band loop.
 * Page 0 sums the page's own list (navv6 changed row 0 to the pack's one language); pages 1..8
 * sum their own model. */
unsigned ui_text_width_sum(void);

/* Which row is highlighted (0-based), the row count and the page title, for the log line. */
int ui_selected_row(void);
int ui_row_count(void);
const char *ui_title(void);

/* ---- navv3 A / navv4 / navv6: the page model (navv6/nav_pages_v8.c) ---------------------------
 * Nine pages, 47 rows, 147 values (navv5's six plus Looks, Operation, Audio and four rows on the
 * existing pages).  ui_init() builds page 0 once (entry calls it before anything reads a value);
 * ui_set_page()/ui_page_next()/ui_page_prev() REPLACE title, rows and card at once, so the caller
 * must recompose the page (a page flip is not a row repaint).  The selection is kept per page.
 * ui_page_index() returns the LIVE page (0..8). */
void ui_init(void);
int ui_page_count(void);                    /* 9: nav_pages_v8.c (Interface, ..., Looks, Operation, Audio) */
int ui_page_index(void);                    /* current page, 0..ui_page_count()-1 */
int ui_set_page(int p);                     /* 1 = the page changed (caller recomposes) */
int ui_page_next(void);                     /* wraps: the last page's next is page 0 */
int ui_page_prev(void);

/* The accent colour in force, as pages.c:254-255 defines the four of them.  On page 0 it is the
 * value of the Accent colour row (ui_value_get(3)); on pages 1..5 that row is a content row, so the
 * setting stays pinned to the page that owns it and the menu keeps its colour across pages. */
int ui_accent_index(void);                  /* 0..3, the value in force */

/* ---- novanav: row-level drawing (the interaction layer repaints two rows, never the page) ----
 * ui_nav_sel is novahold's frozen SEL made live: 0 = the first row, ui_row_count()-1 = last row.
 * ui_draw_row(i) fills the row's own rectangle with the page background first, so a row drawn on
 * its own is byte-identical to that row of a full ui_draw_page() -- that is what makes a two-row
 * repaint indistinguishable from a page repaint.  ui_row_box(i) is the exact pixel rect it writes
 * (w = h = 0 for a row outside the visible window; page 1 has 5 rows and the window shows 4). */
extern int ui_nav_sel;
int ui_set_selected_row(int i);             /* 1 = the list window scrolled (recompose instead) */
void ui_draw_row(int i);
void ui_row_box(int i, int *x, int *y, int *w, int *h);

/* ---- navanav EDIT: the value interface the SET/EDIT mode drives --------------------------------
 * Upstream's page model keeps every value in *item->val (menu.h:8) and menu.c:123-131 change()
 * cycles it; these three calls are that arithmetic, addressed by ROW OF THE CURRENT PAGE, plus the
 * one drawing call a value change needs.  ui_draw_preview() is the page's own preview() -- a value
 * change repaints the preview card as well as the row, because the card shows the item's value list. */
int ui_value_count(int i);                  /* 0 = the row has no value list */
int ui_value_get(int i);                    /* the index the row shows */
int ui_value_set(int i, int v);             /* store a valid index; -1 = refused (not clamped) */
void ui_draw_preview(void);
void ui_preview_box(int *x, int *y, int *w, int *h);

/* ---- navv8 H3: the EDIT state is now VISIBLE, and the hint row is repaintable on its own --------
 * navv4..navv6 asserted that entering EDIT "wrote not one framebuffer byte".  That was the measured
 * cause of the field report ("I pressed SET and nothing happened"), and reports/ux-review-2026-12-09.md
 * H3 ranks it the defect users already hit.  navv8 reverses it: the locked row is drawn with a 2 px
 * accent frame, a 3 -> 5 px rail and a ">" cursor, and the hint row swaps its word set
 * (NAV: +/- Select / <> Page / SET Change / Fn2 Exit, EDIT: +/- Value / SET Confirm / Fn2 Cancel).
 *
 * ui_edit_begin(row)/ui_edit_end() are the mode mirror: navanav.c owns the key state (nav_mode) and
 * calls these so that row() -- which is also what a single-row repaint calls -- knows the mode.
 * ui_draw_hints()/ui_hints_box() are the third standalone draw, next to ui_draw_row/ui_draw_preview:
 * the box is the exact rectangle a hint repaint writes (y 444..480, inside band 9 only). */
void ui_edit_begin(int row);
void ui_edit_end(void);
int  ui_edit_row_get(void);                /* the locked row, -1 in NAV */
void ui_toast(const char *s);              /* navv8 L1: a transient message instead of the legend */
void ui_toast_end(void);
/* navv38: the status line's "Look off" badge (defect 4: a 0 % look used to be a silent dead end).
 * navanav.c owns the ENGINE knowledge (the rung in force and the section's mode) and pushes the
 * verdict here before every draw; ui.c only lays the badge out, right-aligned on the hint row, so
 * "the row says the look is off" is drawn by the same function that draws the legend. */
void ui_look_off_set(int on);
int  ui_look_off(void);
const char *ui_toast_get(void);            /* 0 = draw the normal legend */
void ui_draw_hints(void);
void ui_hints_box(int *x, int *y, int *w, int *h);

/* ---- navv22: the one screen the payload draws on its way OUT -----------------------------------
 * Full 720x480 notice ("NOVA removed. Camera restored.") with a result line
 * ("Restored: OK" / "Restored: CHECK (...)").  Safe to call once per band like ui_draw_page():
 * gfx.c clips to the band, so navanav.c's compose_notice() drives it band by band exactly like
 * compose_band() drives ui_draw_page().  `ok` only selects the result colour; the strings are the
 * caller's (navanav.c owns the truth, ui.c owns the pixels). */
void ui_draw_exit_notice(const char *line1, const char *line2, int ok);
