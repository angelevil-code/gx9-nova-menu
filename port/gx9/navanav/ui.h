/* ui.h -- ONE static NOVA menu page, built out of upstream NOVA's page model and the unchanged
 * upstream renderer (repo/developer/src/gfx.c + assets.c).
 *
 * This is the "text + one menu page" minimum closure of NOVA's UI: the real `page`/`item` structs
 * of repo/developer/src/menu.h filled like repo/developer/src/pages.c (the Interface page), drawn
 * with the public gfx.h API.  It does NOT include menu.c / disp.c / hud.c / i18n.c.
 *
 * Where everything comes from (paths under repo/developer/src/):
 *   page model  menu.h:6-15
 *   content     pages.c:226-242,274  (Interface: Language / Menu style / S9 menu guide line / Accent colour)
 *   layout      menu.c:28-40,895-983
 *   colours     menu.c:17-18
 *   fonts       assets.c (Barlow OFL + Material Symbols Apache-2.0, 4-bit RLE)
 *   text        gfx.c:157-226
 *
 * The page owns the whole 720x480 raster (opaque background), so it can be presented over any
 * live-view buffer; g_present() converts it to the camera's 0xRRGGBBAA word.  The right 144 px of
 * the 864-wide panel are deliberately not touched (firmware content stays there).
 */
#pragma once

#include "gfx.h"

/* Draw the page in absolute screen coordinates. Safe to call once per band: gfx.c clips every
 * primitive to the band (g_band), exactly like menu.c's menu_draw(). */
void ui_draw_page(void);

/* Sum of the advance widths of every string the page draws (gfx.c:g_text_w), used by the unicorn
 * test as a per-string / per-glyph measurement oracle. Independent of the band loop. */
unsigned ui_text_width_sum(void);

/* Which row is highlighted (0-based), the row count and the page title, for the log line. */
int ui_selected_row(void);
int ui_row_count(void);
const char *ui_title(void);

/* ---- novanav: row-level drawing (the interaction layer repaints two rows, never the page) ----
 * ui_nav_sel is novahold's frozen SEL made live: 0 = "Language", ui_row_count()-1 = last row.
 * ui_draw_row(i) fills the row's own rectangle with the page background first, so a row drawn on
 * its own is byte-identical to that row of a full ui_draw_page() -- that is what makes a two-row
 * repaint indistinguishable from a page repaint.  ui_row_box(i) is the exact pixel rect it writes. */
extern int ui_nav_sel;
void ui_set_selected_row(int i);                            /* ignored outside 0..n-1 */
void ui_draw_row(int i);
void ui_row_box(int i, int *x, int *y, int *w, int *h);

/* ---- navanav EDIT: the value interface the SET/EDIT mode drives --------------------------------
 * Upstream's page model keeps every value in *item->val (menu.h:8) and menu.c:123-131 change()
 * cycles it; these three calls are that arithmetic, addressed by row, plus the one drawing call a
 * value change needs.  ui_draw_preview() is the page's own preview() -- a value change repaints the
 * preview card as well as the row, because the card shows the item's value list (ui.c:182-203). */
int ui_value_count(int i);                  /* 0 = the row has no value list */
int ui_value_get(int i);                    /* the index the row shows */
int ui_value_set(int i, int v);             /* store a valid index; -1 = refused (not clamped) */
void ui_draw_preview(void);
void ui_preview_box(int *x, int *y, int *w, int *h);
