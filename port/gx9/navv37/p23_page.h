/* p23_page.h -- camera pages 2 and 3 as PREVIEW-ONLY menu pages (navv11's honest downgrade).
 *
 * WHY PREVIEW-ONLY (reports/page-map-others-2026-12-09.md sections 4, 5, 8.2, grade A)
 *   Page 2's level-2 handler 0x0426D514 covers only 8 of the page's 32 rows; the other 24 fall into
 *   its default branch 0x0426D5D4 -> 0x0426D81C, which refreshes the UI and returns WITHOUT writing
 *   any setting.  Page 3's handler 0x0426CD8E covers 5 of 21 rows; the other 16 pop and return.
 *   Separately, 21 of page 2's rows and 11 of page 3's rows have sub==0, which the gate rejects
 *   before any case body.  There is therefore NO commit path this payload may use, and navv11 does
 *   not pretend otherwise:
 *
 *     * every row is drawn with the navv8 " *" preview mark and the value "?" -- no field is read;
 *     * nothing here ever writes a field (this module has no field address and no write code);
 *     * SET sends the firmware's level-1 OPEN handler for the row when P23L1=1 (the default), then
 *       the caller hands the display back to the camera so the operator sees the camera's own menu.
 *       P23L1=0 makes SET a toast only -- not a single firmware call.
 *
 * The labels are the generated table's (GX80 same-id names where they exist, otherwise
 * "Item 0xNNNN"); page 3 ids are outside the GX80 shared id space, so page 3 is all "Item 0xNNNN"
 * by construction -- the analysis did not find names and this payload does not invent them.
 */
#ifndef P23_PAGE_H
#define P23_PAGE_H

#include "plat_gx9.h"

#define P23_MENU_P2 11
#define P23_MENU_P3 12
#define P23_LOG_CAP 400          /* >= 8 events x 48 chars + NUL, same bound as P0/P9's ring */

/* P23L1=0/1 (CFG): 1 = SET calls the camera's level-1 open handler (default), 0 = toast only.
 * Either way nothing is written: there is no level-2 call on these pages. */
void p23_set_l1(int on);
int  p23_l1(void);

int         p23_rows(int page);                 /* 32 / 21, 0 for any other page            */
const char *p23_title(int page);                /* "Camera 2" / "Camera 3", 0 otherwise      */
const char *p23_label(int page, int row);
u16         p23_id(int page, int row);          /* the level-1 recipe's item                 */
const char *p23_help(void);                     /* one help line for every row               */

/* level-1 open of `row` on camera page 2 or 3.  Returns 1 when a call was issued, 0 otherwise. */
int  p23_open(int page, int row);
u32  p23_stat_l1(void);

void p23_log_reset(void);
int  p23_log_text(char *dst, int cap);          /* the p23l1 ring, oldest first              */

#endif /* P23_PAGE_H */
