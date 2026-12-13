/* page0_page.c -- the camera's page 0 as the menu's page 9 (real mode only), plus its help texts.
 *
 * Every accessor is a two-branch dispatcher: a page of navv9's model goes to nav_page_*() unchanged,
 * the camera page is answered from page0_fields.h + page0_live.c.  Nothing here duplicates a value
 * or a label: the labels come from the generated table, the current value from the live read, and
 * the display list from the row's own sub value table.
 *
 * THE THREE ROW CATEGORIES (P0_CAT in page0_fields.h derives them; this file only words them):
 *   REAL  a field we read live AND can commit (22 rows).  Refreshed when the page is built; SET
 *         enters EDIT, confirming commits at level 2 and verifies by read-back.
 *   GATE  a field exists but the row's sub table is 0 (0x02 Picture Size, 0x7C 4K PHOTO), so the
 *         firmware's level-2 gate 0x0413F8BE rejects the item and the handler returns "success"
 *         without writing.  Read live (the raw value is logged), displayed as "?" because there is
 *         no list to map it to, read-only, and SET opens the camera's own screen at level 1.
 *   NONE  no value field at all (6 level-2 no-ops + 2 action rows).  Drawn with the " *" mark (the
 *         navv8 language for "no live value of ours here"), read-only, SET opens the camera's screen.
 */
#include "page0_page.h"
#include "page0_live.h"
#include "nav_pages_v8.h"
#include "whitelist.h"

/* the camera page's own row count: the row table is 32 rows + a 0xFFFF terminator (A evidence) */
#define P0_ROWS 32

#define P0_TITLE "Camera"

/* Help lines.  Kept short on purpose: ui.c draws them at F_SM inside PV_W-28 = 188 px, and the
 * review that produced navv8's HELP_PREVIEW measured ~44 characters before the last line is cut. */
#define P0_H_REAL  "Live camera value. SET writes it and reads back"
#define P0_H_UNK   "Not in this row's list: read-only"
#define P0_H_GATE  "No list here: SET opens the camera's menu"
#define P0_H_NONE  "No value here: SET opens the camera's menu"
/* row 0x1A on a factory card holds 0x08, which is not in its own value table but IS a known state
 * ("AUTO", reports/row3-fix-2026-12-09.md).  It is editable: SET picks one of the row's codes. */
#define P0_H_AUTO  "AUTO (not set). SET picks a limit"

int v10_page_is_camera(int page)
{
    return (p0_real() && page == P0_MENU_PAGE) ? 1 : 0;
}

int v10_page_count(void)
{
    int n = nav_page_count();
    return p0_real() ? n + 1 : n;
}

void v10_page_before_build(int page)
{
    if (v10_page_is_camera(page)) p0_refresh();
}

const char *v10_page_title(int page)
{
    if (v10_page_is_camera(page)) return P0_TITLE;
    return nav_page_title(page);
}

int v10_page_rows(int page)
{
    if (v10_page_is_camera(page)) return P0_ROWS;
    return nav_page_rows(page);
}

const char *v10_page_row_label(int page, int row)
{
    if (v10_page_is_camera(page))
        return (row >= 0 && row < P0_ROWS) ? P0F[row].label : 0;
    return nav_page_row_label(page, row);
}

int v10_page_row_choices(int page, int row)
{
    if (v10_page_is_camera(page))
        return (row >= 0 && row < P0_ROWS) ? p0_choices(row) : 0;
    return nav_page_row_choices(page, row);
}

const char *v10_page_row_value(int page, int row, int idx)
{
    if (v10_page_is_camera(page))
        return (row >= 0 && row < P0_ROWS) ? p0_choice(row, idx) : 0;
    return nav_page_row_value(page, row, idx);
}

const char *v10_page_row_help(int page, int row)
{
    if (v10_page_is_camera(page)) {
        if (row < 0 || row >= P0_ROWS) return 0;
        if (P0_CAT(row) == P0_CAT_NONE) return P0_H_NONE;
        if (P0_CAT(row) == P0_CAT_GATE) return P0_H_GATE;
        /* navv18: a row with a value list that SET->confirm will refuse says WHY (blacklist /
         * waitbench / unproven / strict / preview), before the AUTO and unknown-value cases:
         * "this write is not opened" is the fact the operator needs. */
        if (p0_row_value_locked(row)) return wl_help(wl_class((int)WL_PAGE0, P0F[row].id));
        /* 0x1A on a factory card: 0x08 is displayed as AUTO (a known state), and the row stays
         * editable because SET can pick one of its eight codes (row-3 fix). */
        if (p0_index(row) == P0_IDX_AUTO) return P0_H_AUTO;
        /* a REAL row whose live value is not in its own table (other than the AUTO case above) is
         * read-only: say why instead of offering an edit that would be refused */
        return (p0_index(row) < 0) ? P0_H_UNK : P0_H_REAL;
    }
    return nav_page_row_help(page, row);
}

int v10_page_row_preview(int page, int row)
{
    if (v10_page_is_camera(page)) {
        if (row < 0 || row >= P0_ROWS) return 0;
        return (P0_CAT(row) == P0_CAT_NONE) ? 1 : 0;
    }
    return nav_page_row_preview(page, row);
}

int v10_page_row_current(int page, int row)
{
    if (v10_page_is_camera(page))
        return (row >= 0 && row < P0_ROWS) ? p0_index(row) : -1;
    return nav_page_row_current(page, row);
}
