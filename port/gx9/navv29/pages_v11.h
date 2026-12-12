/* pages_v11.h -- navv11's page model: navv10's 10 pages (navv9's 9 + camera page 0) plus
 * camera page 9 (real) and camera pages 2/3 (preview-only), when REAL=1.
 *
 *   index  title      what it is
 *   0..8   navv9      Interface / Image Quality / Exposure / Focus / Video / Overlays / Looks /
 *                     Operation / Audio -- nav_pages_v8.c, untouched
 *   9      Camera     camera page 0, live, navv10's machine (page0_page.c, untouched)
 *   10     Camera 9   camera page 9, live (page9_live.c); P9REAL=0 makes it read-only
 *   11     Camera 2   camera page 2, PREVIEW ONLY (p23_page.c): "*" on every row, SET = level 1
 *   12     Camera 3   camera page 3, PREVIEW ONLY (same)
 *
 * REAL=0 removes pages 9..12 completely: v11_page_count() is nav_page_count() (9) and every
 * accessor is nav_page_*()'s answer -- the same construction navv10 used, so REAL=0 is still
 * navv10/navv9 byte for byte.
 *
 * The dispatcher calls v10_page_*() for pages 0..9 and answers 10..12 itself.  That is deliberate:
 * page 0's module stays byte-identical to navv10's, so a page-0 regression cannot hide in navv11.
 */
#ifndef PAGES_V11_H
#define PAGES_V11_H

int v11_page_count(void);                       /* 9 (REAL=0) / 13 (REAL=1)                    */
const char *v11_page_title(int page);
int v11_page_rows(int page);
const char *v11_page_row_label(int page, int row);
int v11_page_row_choices(int page, int row);
const char *v11_page_row_value(int page, int row, int idx);
const char *v11_page_row_help(int page, int row);
int v11_page_row_preview(int page, int row);
int v11_page_row_current(int page, int row);
/* navv18: 1 = this camera row has a value list but its item is not on the measured write
 * whitelist -> ui.c draws " *" after the value and SET->confirm refuses without a dispatcher call.
 * 0 for whitelisted rows, rows without a value case, and every non-camera page. */
int v11_page_row_value_locked(int page, int row);

/* navv22: the "Exit NOVA" row -- the LAST row of the LAST page (REAL=0: Audio, REAL=1: Camera3).
 * 1 = this (page,row) is that action row; navanav.c's SET handler turns it into the release path,
 * and ui.c draws its label/help from these same accessors.  0 for every other (page,row), so a
 * flight that never opens the last page is navv19's. */
int v11_page_is_exit_row(int page, int row);

/* navv29: the "Snapshot" action row -- the LAST row of page 0, present only when the card spelled
 * LUTINSTR=1.  SET appends one ph=before/ph=after block to a:\NAVINSTR.LOG (nav_instr.c); the row
 * has no value list, so navanav.c turns SET into an action before EDIT can claim it.  With
 * LUTINSTR=0 this is 0 for every (page,row) and page 0 keeps navv26's four rows. */
int v11_page_is_snapshot_row(int page, int row);

int v11_page_is_camera(int page);               /* page 9 = camera page 0 (REAL=1)             */
int v11_page_is_p9(int page);                   /* page 10 = camera page 9 (REAL=1)            */
int v11_page_is_p23(int page);                  /* page 11/12 = camera pages 2/3 (REAL=1)      */
int v11_page_is_live(int page);                 /* page 9 or 10: the page has live field slots  */

void v11_page_before_build(int page);           /* refresh the live read before drawing         */

#endif /* PAGES_V11_H */
