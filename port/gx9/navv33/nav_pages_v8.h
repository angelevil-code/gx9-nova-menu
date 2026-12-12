/* nav_pages_v8.h -- the page model of the NOVA-GX9 navigation menu, navv6: one title, N rows, each
 * row a label, an ordered list of values, a current value and (where upstream has one) a help text.
 *
 * DATA ONLY.  Nothing here calls the firmware, touches a camera setting, writes a payload or
 * replaces navanav: this file is a pure description of menu content.
 *
 * navv8 provenance: navv6's model + the UX fixes of reports/ux-review-2026-12-09.md
 * (the shape is unchanged: 9 pages / 47 rows / 147 values).  navv6 provenance: this is navv5's model (port/gx9/navv5/nav_pages_v4.c/h, itself navlib's 4-page
 * model + navv4's Video/Overlays) with two changes, both listed in README.md:
 *   1. the model grew from 6 pages / 28 rows to 9 pages / 47 rows: three new pages (Looks,
 *      Operation, Audio) and four rows added to the existing Image Quality / Exposure / Focus
 *      pages, every one of them cited to repo/developer/src/pages.c or natmenu_table.inc;
 *   2. page 0 row 0 "Language" is now a READ-ONLY display of the one language this build's pack
 *      carries (Chinese): one value instead of the 20 upstream names, plus a help text that says
 *      so.  Selecting a language the pack does not contain was the misleading UI navv6 fixes.
 *
 * Where the strings come from (all paths under repo/developer/src/, read-only copy of upstream):
 *   page model        pages.c:269-277   (the `page` table of NOVA's own tabs)
 *   Interface rows    pages.c:226-242,274;  values pages.c:216,219,221;  i18n.c:19-24
 *   camera rows       natmenu_table.inc  (generated from the GX80 v1.2 firmware: nm_s9_rows =
 *                     English row labels, nm_values = English value labels)
 *   page titles       natmenu_table.inc:738 (Image Quality), :749 (Operation), :745 (Audio)
 *                     pages.c:271,272,274,269 ("Exposure", "Focus", "Interface", "Looks")
 * The exact file:line of every string is in the comments of nav_pages_v6.c.  Strings are ASCII and
 * the language pack looks them up by FNV hash, so they are byte-for-byte the upstream text -- do not
 * "improve" the wording without changing the pack.  The one deliberate exception is the value of
 * the Language row ("Chinese"), a product string navv6 adds because upstream i18n.c has no name for
 * the zh block this build's pack carries; see README.md section 3.
 *
 * Every function is bounds-safe: a page/row/value index outside the model returns 0 (NULL) for
 * a string, 0 for a count and -1 for the current-value index.  No function asserts or traps.
 */
#ifndef NAV_PAGES_V8_H
#define NAV_PAGES_V8_H

#define NAV_MAX_PAGES 9          /* navv6: Interface / Image Quality / Exposure / Focus / Video /
                                    Overlays / Looks / Operation / Audio */

typedef struct { const char *title; int rows; } nav_page_info;

int nav_page_count(void);                       /* 9: page 0 = Interface, then 8 content pages     */
const char *nav_page_title(int page);
int nav_page_rows(int page);
const char *nav_page_row_label(int page, int row);
int nav_page_row_choices(int page, int row);    /* number of values the row cycles through         */
const char *nav_page_row_value(int page, int row, int idx);
const char *nav_page_row_help(int page, int row);   /* 0 when upstream has no English help text    */

/* navv8 H1 -- the "is this row only a preview?" fact, in ONE place.
 *
 * 1 = display only: confirming a value on this row changes the menu's own .bss and nothing else --
 *     no camera setting, no card write.  The UI draws the row's label with a trailing " *" and gives
 *     the row HELP_PREVIEW ("Preview only: does not change the camera").
 * 0 = the row has a real effect (page 0's four settings: three persist a number in a:\\\\NOVAUI.CFG,
 *     Accent colour recolours the page), or the index is out of range.
 *
 * Derived from behaviour, not from intent: navanav.c nav_confirm_edit() commits to the store only
 * when ui_page_index() == 0.  It is a page-level flag today because that gate is page-level. */
int nav_page_row_preview(int page, int row);
/* navv21: 1 = the Looks page's "LUT strength" row has a real effect (LUTHOOK=1 and LUTPROBE=0).
 * navv32: the "LUT slot" row follows the same latch (no engine = nothing a switch could change).
 * Latched once from the card config; the default (never called) keeps the rows a preview. */
void nav_page_set_lut_live(int live);

/* ---- additive helpers: not part of the fixed 8-call contract above ------------------------- */
/* title/row count of a page in one call (0 when page is out of range); used to build the page
 * list without calling nav_page_title()/nav_page_rows() twice per page */
const nav_page_info *nav_page_get(int page);
/* index of the value the row currently shows, 0..nav_page_row_choices()-1, -1 when out of range.
 * Page 0 holds the real defaults (the Language row is read-only: its only value is the one the
 * pack carries); the content pages hold 0 (first value) until a camera-state read is wired. */
int nav_page_row_current(int page, int row);
const char *nav_page_row_current_value(int page, int row);      /* 0 when out of range */
int nav_page_value_index(int page, int row, const char *value); /* -1 when not in the list */

#endif /* NAV_PAGES_V8_H */
