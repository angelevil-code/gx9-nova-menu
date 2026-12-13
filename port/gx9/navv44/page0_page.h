/* page0_page.h -- the camera's page 0 as ONE extra menu page of the navv9 model.
 *
 * navv9's model is 9 pages / 47 rows / 147 values (nav_pages_v8.c).  navv10 appends page 9: the
 * camera's own page 0, all 32 rows in the camera's order, with its 24 field rows read live and its
 * 22 committable rows writable through the firmware (see page0_live.c).  The nine navv9 pages are
 * IDENTICAL -- not "rewritten to make room": this module is a thin dispatcher in front of
 * nav_page_*(), so nav_pages_v8.c/h stay byte-identical to navv9's and a test can pin their hashes.
 *
 * WHY APPEND AND NOT REPLACE PAGE 0: page 0 of navv9 is the Interface page, whose four rows are the
 * settings nav_store_v4.c persists in a:\NOVAUI.CFG.  Replacing it would move every page index the
 * log, the CFG knobs (PAGE=/SEL=/VALn) and five navv8 suites depend on, and would cost the operator
 * the Accent colour row.  Appending keeps every existing index meaning what it meant.
 *
 * REAL=0 (CFG) makes this page disappear completely: v10_page_count() returns 9 and every accessor
 * delegates to nav_page_*() for every page, so the model, the pixels and the log are navv9's.
 */
#ifndef PAGE0_PAGE_H
#define PAGE0_PAGE_H

/* The nine navv9 accessors, with the camera page added when real mode is on.  Signatures and
 * out-of-range behaviour are nav_pages_v8.h's, so ui.c only changes the callee name. */
int v10_page_count(void);                       /* 9, or 10 in real mode                       */
const char *v10_page_title(int page);
int v10_page_rows(int page);
const char *v10_page_row_label(int page, int row);
int v10_page_row_choices(int page, int row);
const char *v10_page_row_value(int page, int row, int idx);
const char *v10_page_row_help(int page, int row);   /* 0 when the row has no help text */
int v10_page_row_preview(int page, int row);        /* 1 = drawn with the " *" mark */
int v10_page_row_current(int page, int row);        /* -1 = the camera's value is unknown */

/* 1 when `page` is the camera page (and real mode is on) */
int v10_page_is_camera(int page);

/* Called by ui.c page_build() before it reads the model of `page`: refreshes the live read of the
 * camera page (a no-op for every other page and in REAL=0).  This is the "read before drawing"
 * point -- the values a page is built with are the ones it paints. */
void v10_page_before_build(int page);

#endif /* PAGE0_PAGE_H */
