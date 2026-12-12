/* pages_v11.c -- the navv11 page dispatcher.  See pages_v11.h for the map.
 *
 * Page 0's module (page0_page.c) is called, not copied: pages 0..9 are exactly navv10's answers.
 * Pages 10..12 are answered from page9_fields.h / page9_live.c and p23_fields.h / p23_page.c.
 */
#include "pages_v11.h"
#include "page0_page.h"
#include "page0_live.h"
#include "page9_live.h"
#include "p23_page.h"
#include "nav_pages_v8.h"
#include "whitelist.h"
#include "pstyle.h"             /* navv27: the "Restore style" row */

#define P9_TITLE "Camera9"

/* ===========================================================================
 * navv22: THE EXIT ROW -- "Exit NOVA", the LAST row of the LAST page
 * =========================================================================
 * Why a wrapper and not a new page: the user asked for one row on the last page, and a new page
 * would move every page number the top bar prints (ui.c page_index_text) and every PAGE= the card
 * contract documents.  This wrapper is a pure projection on top of the REAL= switch:
 *
 *   REAL=0  last page = 8  Audio      -> rows n..n+1, row n is the exit row
 *   REAL=1  last page = 12 Camera3    -> rows 21..22, row 21 is the exit row
 *
 * Every other page and every other row answers exactly navv19's accessor, so a flight that never
 * opens the last page draws the same pixels as navv19 and a flight that never sets foot on the
 * exit row logs the same bytes (test_navv22_equiv.py).  The row has no value list: SET on it is
 * an ACTION, handled by navanav.c before nav_enter_edit() can call it a read-only row. */
#define V22_EXIT_LABEL "Exit NOVA"
#define V22_EXIT_HELP  "SET: restore the camera and stop NOVA"
/* navv27: "Restore style" -- the reverse direction of PSTYLE_SET.  It is the row right AFTER the
 * exit row of the last page, and it exists only in a flight that may really write (PSTYLE_SET=1
 * with REAL=1 and SUBMIT_GUARD=1, latched by pst_init()).  With PSTYLE_SET=0 the row count, every
 * label and every value answer are navv26's -- that is the equivalence suite's E-group. */
#define V27_RESTORE_LABEL "Restore style"
#define V27_RESTORE_HELP  "SET: put the original Photo Style back"

/* the page's own row count, WITHOUT the +1 (used by both the counter and the row predicate) */
static int v22_base_rows(int page)
{
    if (v11_page_is_p9(page)) return P9_N;
    if (v11_page_is_p23(page)) return p23_rows(page);
    return v10_page_rows(page);
}

int v11_page_is_exit_row(int page, int row)
{
    int last = v11_page_count() - 1;
    if (page != last || row < 0) return 0;
    return row == v22_base_rows(page) ? 1 : 0;
}

int v11_page_is_restore_row(int page, int row)
{
    int last = v11_page_count() - 1;
    if (!pst_on()) return 0;                  /* PSTYLE_SET=0: the row does not exist          */
    if (page != last || row < 0) return 0;
    return row == v22_base_rows(page) + 1 ? 1 : 0;   /* immediately after "Exit NOVA"        */
}

/* Help lines for page 9: the same three sentences page 0 uses, plus the isolation sentence. */
#define P9_H_REAL  "Live camera value. SET writes it and reads back"
#define P9_H_UNK   "Not in this row's list: read-only"
#define P9_H_GATE  "No list here: SET opens the camera's menu"
#define P9_H_NONE  "No value here: SET opens the camera's menu"
#define P9_H_OFF   "P9REAL=0: page 9 is read-only"

int v11_page_is_camera(int page) { return v10_page_is_camera(page); }
int v11_page_is_p9(int page)     { return (p0_real() && page == P9_MENU_PAGE) ? 1 : 0; }
int v11_page_is_p23(int page)
{
    return (p0_real() && (page == P23_MENU_P2 || page == P23_MENU_P3)) ? 1 : 0;
}
int v11_page_is_live(int page)   { return (v11_page_is_camera(page) || v11_page_is_p9(page)) ? 1 : 0; }

int v11_page_count(void)
{
    int n = v10_page_count();               /* 9, or 10 with the camera page */
    return p0_real() ? n + 3 : n;           /* + camera page 9 + camera pages 2 and 3 */
}

void v11_page_before_build(int page)
{
    if (v11_page_is_p9(page)) { p9_refresh(); return; }
    v10_page_before_build(page);
}

const char *v11_page_title(int page)
{
    if (v11_page_is_p9(page)) return P9_TITLE;
    if (v11_page_is_p23(page)) return p23_title(page);
    return v10_page_title(page);
}

int v11_page_rows(int page)
{
    int n = v22_base_rows(page);
    /* navv22: one extra row on the last page of whatever model REAL selects */
    if (page == v11_page_count() - 1) n++;
    /* navv27: and one more for "Restore style" when the Photo Style control is armed.  With
     * PSTYLE_SET=0 this line is never taken, so the count stays navv26's. */
    if (pst_on() && page == v11_page_count() - 1) n++;
    return n;
}

const char *v11_page_row_label(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return V22_EXIT_LABEL;
    if (v11_page_is_restore_row(page, row)) return V27_RESTORE_LABEL;
    if (v11_page_is_p9(page)) return (row >= 0 && row < P9_N) ? P9F[row].label : 0;
    if (v11_page_is_p23(page)) return p23_label(page, row);
    return v10_page_row_label(page, row);
}

int v11_page_row_choices(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return 0;   /* an ACTION row: SET exits, it has no list */
    if (v11_page_is_restore_row(page, row)) return 0;/* an ACTION row: SET restores, no list   */
    if (v11_page_is_p9(page)) return (row >= 0 && row < P9_N) ? p9_choices(row) : 0;
    if (v11_page_is_p23(page)) return 0;    /* preview: no value list at all */
    return v10_page_row_choices(page, row);
}

const char *v11_page_row_value(int page, int row, int idx)
{
    if (v11_page_is_exit_row(page, row)) return 0;
    if (v11_page_is_restore_row(page, row)) return 0;
    if (v11_page_is_p9(page)) return (row >= 0 && row < P9_N) ? p9_choice(row, idx) : 0;
    if (v11_page_is_p23(page)) return 0;
    return v10_page_row_value(page, row, idx);
}

const char *v11_page_row_help(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return V22_EXIT_HELP;
    if (v11_page_is_restore_row(page, row)) return V27_RESTORE_HELP;
    if (v11_page_is_p9(page)) {
        if (row < 0 || row >= P9_N) return 0;
        if (!p9_real()) return P9_H_OFF;
        if (P9_CAT(row) == P9_CAT_NONE) return P9_H_NONE;
        if (P9_CAT(row) == P9_CAT_GATE) return P9_H_GATE;
        /* navv18: a row with a value list that SET->confirm will refuse says WHY, before the
         * "unknown value" text (the refusal is the more useful fact). */
        if (p9_row_value_locked(row)) return wl_help(wl_class((int)WL_PAGE9, P9F[row].id));
        return (p9_index(row) < 0) ? P9_H_UNK : P9_H_REAL;
    }
    if (v11_page_is_p23(page)) return p23_help();
    return v10_page_row_help(page, row);
}

int v11_page_row_preview(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return 0;   /* not a camera preview: no " *" mark */
    if (v11_page_is_restore_row(page, row)) return 0;
    if (v11_page_is_p9(page)) {
        if (row < 0 || row >= P9_N) return 0;
        if (!p9_real()) return 1;           /* isolated: every row is marked and read-only */
        return (P9_CAT(row) == P9_CAT_NONE) ? 1 : 0;
    }
    if (v11_page_is_p23(page)) return 1;    /* every camera row on pages 2/3 is preview-only */
    return v10_page_row_preview(page, row);
}

int v11_page_row_current(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return -1;  /* no value: ui.c draws "?" and SET acts */
    if (v11_page_is_restore_row(page, row)) return -1;
    if (v11_page_is_p9(page)) {
        if (row < 0 || row >= P9_N) return -1;
        return p9_real() ? p9_index(row) : -1;
    }
    if (v11_page_is_p23(page)) return -1;   /* "?" -- no field is read */
    return v10_page_row_current(page, row);
}

/* navv18: the value-preview mark.  Only the two live camera pages can answer 1; pages 2/3 are
 * already "page-preview" rows (marked after the label, no value list) and the nine navv9 pages
 * are not camera settings.  With REAL=0 neither page exists, so no pixel changes. */
int v11_page_row_value_locked(int page, int row)
{
    if (v11_page_is_exit_row(page, row)) return 0;   /* no value list for the whitelist to judge */
    if (v11_page_is_restore_row(page, row)) return 0;
    if (v11_page_is_camera(page)) return p0_row_value_locked(row);
    if (v11_page_is_p9(page)) return p9_row_value_locked(row);
    return 0;
}
