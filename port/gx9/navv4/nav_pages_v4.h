/* nav_pages_v4.h -- the page model of the NOVA-GX9 navigation menu: one title, N rows, each row a
 * label, an ordered list of values, a current value and (where upstream has one) a help text.
 *
 * DATA ONLY.  Nothing here calls the firmware, touches a camera setting, writes a payload or
 * replaces novanav/novahold: this file is a pure description of menu content.  Page 0 is the
 * Interface page that already runs on the GX9 (port/gx9/novanav/ui.c); pages 1..3 are navv3's
 * Image Quality, Exposure and Focus; navv4 adds page 4 Video and page 5 Overlays from
 * repo/developer/src/pages.c (see nav_pages_v4.c for the file:line of every string).
 *
 * Where the strings come from (all paths under repo/developer/src/, read-only copy of upstream):
 *   page model        pages.c:269-294   (the `page` table of NOVA's own tabs)
 *   Interface rows    pages.c:226-242,274;  values pages.c:216,219,221;  i18n.c:19-24
 *   camera rows       natmenu_table.inc  (generated from the GX80 v1.2 firmware: nm_s9_rows =
 *                     English row labels, nm_values = English value labels)
 *   page titles       natmenu_table.inc:738 ("Image Quality" sub-tab of the camera menu)
 *                     pages.c:271,272 ("Exposure", "Focus" tabs)
 * The exact file:line of every string is in reports/nav-pages.md and in the comments of
 * nav_pages.c.  Strings are ASCII and the language pack looks them up by FNV hash, so they are
 * byte-for-byte the upstream text -- do not "improve" the wording without changing the pack.
 *
 * Every function is bounds-safe: a page/row/value index outside the model returns 0 (NULL) for
 * a string, 0 for a count and -1 for the current-value index.  No function asserts or traps.
 */
#ifndef NAV_PAGES_H
#define NAV_PAGES_H

#define NAV_MAX_PAGES 6          /* navv4: Interface / Image Quality / Exposure / Focus / Video / Overlays */

typedef struct { const char *title; int rows; } nav_page_info;

int nav_page_count(void);                       /* 6: page 0 = Interface, then 5 content pages     */
const char *nav_page_title(int page);
int nav_page_rows(int page);
const char *nav_page_row_label(int page, int row);
int nav_page_row_choices(int page, int row);    /* number of values the row cycles through         */
const char *nav_page_row_value(int page, int row, int idx);
const char *nav_page_row_help(int page, int row);   /* 0 when upstream has no English help text    */

/* ---- additive helpers: not part of the fixed 8-call contract above ------------------------- */
/* title/row count of a page in one call (0 when page is out of range); used to build the page
 * list without calling nav_page_title()/nav_page_rows() twice per page */
const nav_page_info *nav_page_get(int page);
/* index of the value the row currently shows, 0..nav_page_row_choices()-1, -1 when out of range.
 * Page 0 holds the real defaults (port/gx9/novanav/ui.c:60); the content pages hold 0 (first
 * value) until the camera-state read is wired -- see reports/nav-pages.md "integration". */
int nav_page_row_current(int page, int row);
const char *nav_page_row_current_value(int page, int row);      /* 0 when out of range */
int nav_page_value_index(int page, int row, const char *value); /* -1 when not in the list */

#endif /* NAV_PAGES_H */
