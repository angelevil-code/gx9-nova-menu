/* test_nav_pages.c -- host test for the navigation page model (nav_pages.c).
 *
 * Checks the contract the integration relies on:
 *   - nav_page_count() >= 3, and page 0 is "Interface"
 *   - every page has rows > 0, every row has > 1 value, every value is a non-empty string
 *   - every string the module returns is printable ASCII and at most 40 bytes
 *     (in a -DNAV_HELP_CAP=40 build that includes the help strings)
 *   - the new pages 1..3 keep 3..5 rows of 2..6 values
 *   - current value / value index helpers agree with the value list
 *   - out-of-range arguments return 0 / -1 and never crash
 * and prints the page x row x value table plus the byte budget of the strings (the language pack
 * is keyed by FNV over the English text, so every distinct string costs len + 1 bytes).
 *
 * Exit status: 0 = all checks passed, 1 = at least one failure (each printed with its context).
 */
#include <stdio.h>
#include <string.h>

#include "nav_pages.h"

#ifndef NAV_HELP_CAP
#define NAV_HELP_CAP 256
#endif

#define ROW_MAX      40     /* byte budget of a title / label / value (one menu row) */
#define NEW_ROWS_MIN 3      /* content rule of the new pages (0 = Interface keeps its 4) */
#define NEW_ROWS_MAX 5
#define NEW_CHOICES_MIN 2
#define NEW_CHOICES_MAX 6

static int failures;

/* ---- byte accounting ---------------------------------------------------------------- */
#define SET_N 4096
static const char *set[SET_N];
static unsigned set_h[SET_N];
static int distinct, distinct_bytes;

static int slen(const char *s) { int n = 0; if (!s) return 0; while (s[n]) n++; return n; }

static unsigned fnv(const char *s)
{
    unsigned h = 0x811c9dc5u;
    while (*s) h = (h ^ (unsigned char)*s++) * 0x01000193u;
    return h;
}

/* the language pack holds every distinct English string once: returns len + 1 when it is new */
static int remember(const char *s)
{
    unsigned h = fnv(s);
    unsigned i = h % SET_N;
    for (;;) {
        if (!set[i]) {
            set[i] = s; set_h[i] = h;
            distinct++; distinct_bytes += slen(s) + 1;
            return slen(s) + 1;
        }
        if (set_h[i] == h && strcmp(set[i], s) == 0) return 0;   /* already counted */
        i = (i + 1) % SET_N;
    }
}

static int max_row_str;                 /* longest title / label / value seen */
static int max_help_str;                /* longest help text seen */

static int page_occ[NAV_MAX_PAGES];     /* bytes of all occurrences, per page */
static int page_dist[NAV_MAX_PAGES];    /* bytes of the strings first seen on that page */
static int naive_bytes;                 /* every occurrence, duplicates counted each time */

static void count_str(int page, const char *s)
{
    int n;
    if (!s) return;
    n = slen(s) + 1;
    naive_bytes += n;
    if (page >= 0 && page < NAV_MAX_PAGES) {
        int fresh = remember(s);
        page_occ[page] += n;
        if (fresh) page_dist[page] += fresh;
    } else {
        remember(s);
    }
}

static void fail(const char *what, int a, int b, const char *s)
{
    failures++;
    if (s) printf("FAIL: %s (page %d, row %d): \"%s\"\n", what, a, b, s);
    else   printf("FAIL: %s (page %d, row %d)\n", what, a, b);
}

/* printable ASCII, 0x20..0x7e only (no tab, no CR, no UTF-8) */
static int ascii_printable(const char *s)
{
    const unsigned char *p = (const unsigned char *)s;
    while (*p) { if (*p < 0x20 || *p > 0x7e) return 0; p++; }
    return 1;
}

/* every string must be non-empty, printable ASCII and inside its budget */
static void check_str(const char *what, int page, int row, const char *s, int max)
{
    if (!s) { fail(what, page, row, "(null)"); return; }
    if (!*s) { fail(what, page, row, "(empty)"); return; }
    if (!ascii_printable(s)) { fail(what, page, row, s); printf("      -> not printable ASCII\n"); return; }
    if (slen(s) > max) {
        failures++;
        printf("FAIL: %s (page %d, row %d) is %d bytes, limit %d: \"%s\"\n",
               what, page, row, slen(s), max, s);
    }
    if (slen(s) > (max == ROW_MAX ? max_row_str : max_help_str))
        *(max == ROW_MAX ? &max_row_str : &max_help_str) = slen(s);
}

int main(void)
{
    int pages, p, r, c, i;
    int n_titles = 0, n_labels = 0, n_values = 0, n_helps = 0;

    printf("== nav pages: model check ==\n");
    pages = nav_page_count();
    printf("pages = %d (NAV_MAX_PAGES = %d, required >= 3)\n\n", pages, NAV_MAX_PAGES);

    if (pages < 3) fail("nav_page_count()", -1, -1, 0);
    if (pages > NAV_MAX_PAGES) fail("nav_page_count() > NAV_MAX_PAGES", pages, NAV_MAX_PAGES, 0);

    if (!nav_page_title(0) || strcmp(nav_page_title(0), "Interface") != 0)
        fail("page 0 must be \"Interface\"", 0, 0, nav_page_title(0));

    for (p = 0; p < pages; p++) {
        const char *title = nav_page_title(p);
        int rows = nav_page_rows(p);
        const nav_page_info *info = nav_page_get(p);

        n_titles++;
        check_str("page title", p, -1, title, ROW_MAX);
        if (!title) title = "?";
        count_str(p, title);

        if (rows <= 0) { fail("rows > 0", p, rows, 0); continue; }
        if (p > 0 && (rows < NEW_ROWS_MIN || rows > NEW_ROWS_MAX)) {
            failures++;
            printf("FAIL: new page %d has %d rows, rule is %d..%d\n", p, rows, NEW_ROWS_MIN, NEW_ROWS_MAX);
        }
        if (info && (info->rows != rows || !info->title || strcmp(info->title, title) != 0))
            fail("nav_page_get() disagrees with title/rows", p, rows, 0);

        printf("page %d  \"%s\"  %d rows\n", p, title, rows);

        for (r = 0; r < rows; r++) {
            const char *label = nav_page_row_label(p, r);
            const char *help = nav_page_row_help(p, r);
            int choices = nav_page_row_choices(p, r);
            int cur = nav_page_row_current(p, r);
            const char *curv = nav_page_row_current_value(p, r);

            n_labels++;
            check_str("row label", p, r, label, ROW_MAX);
            if (!label) label = "?";
            count_str(p, label);

            if (choices <= 1) fail("choices > 1", p, r, label);
            if (p > 0 && (choices < NEW_CHOICES_MIN || choices > NEW_CHOICES_MAX)) {
                failures++;
                printf("FAIL: new page %d row %d has %d values, rule is %d..%d\n",
                       p, r, choices, NEW_CHOICES_MIN, NEW_CHOICES_MAX);
            }

            printf("  row %d  \"%s\"  ", r, label);
            for (c = 0; c < choices; c++) {
                const char *v = nav_page_row_value(p, r, c);
                n_values++;
                check_str("value", p, r, v, ROW_MAX);
                if (!v) v = "?";
                count_str(p, v);
                printf("%s%s%s%s", c == 0 ? "" : " | ", c == cur ? "[" : "", v, c == cur ? "]" : "");
                /* duplicate values inside one row would make the choice list ambiguous */
                for (i = 0; i < c; i++)
                    if (strcmp(nav_page_row_value(p, r, i), v) == 0) fail("duplicate value", p, r, v);
            }
            printf("\n");

            if (cur < 0 || cur >= choices) fail("current index in range", p, r, label);
            else if (!curv || strcmp(curv, nav_page_row_value(p, r, cur)) != 0)
                fail("current value matches list", p, r, label);
            if (!curv) fail("current value is a string", p, r, label);

            if (nav_page_value_index(p, r, nav_page_row_value(p, r, choices - 1)) != choices - 1)
                fail("nav_page_value_index() finds the last value", p, r, label);
            if (nav_page_value_index(p, r, "*** not in the list ***") != -1)
                fail("nav_page_value_index() rejects an unknown value", p, r, label);

            if (help) {
                n_helps++;
                check_str("help text", p, r, help, NAV_HELP_CAP);
                count_str(p, help);
                printf("         help (%d bytes): \"%s\"\n", slen(help), help);
            } else {
                printf("         help: (none for this row)\n");
            }
        }
        printf("\n");
    }

    /* ---- out-of-range arguments: documented to return 0 / -1, never to trap ---- */
    printf("== bounds ==\n");
    if (nav_page_title(-1) || nav_page_title(pages) || nav_page_title(99))
        fail("title() out of range must be 0", -1, -1, 0);
    if (nav_page_rows(-1) || nav_page_rows(pages) || nav_page_rows(99))
        fail("rows() out of range must be 0", -1, -1, 0);
    if (nav_page_row_label(0, -1) || nav_page_row_label(0, nav_page_rows(0)) || nav_page_row_label(99, 0))
        fail("label() out of range must be 0", 0, -1, 0);
    if (nav_page_row_choices(0, -1) || nav_page_row_choices(0, nav_page_rows(0)) || nav_page_row_choices(99, 0))
        fail("choices() out of range must be 0", 0, -1, 0);
    if (nav_page_row_value(0, 0, -1) || nav_page_row_value(0, 0, nav_page_row_choices(0, 0)) ||
        nav_page_row_value(99, 0, 0) || nav_page_row_value(0, 99, 0))
        fail("value() out of range must be 0", 0, 0, 0);
    if (nav_page_row_help(99, 0) || nav_page_row_help(0, 99) || nav_page_row_help(-1, -1))
        fail("help() out of range must be 0", 0, 0, 0);
    if (nav_page_row_current(99, 0) != -1 || nav_page_row_current(0, 99) != -1)
        fail("current() out of range must be -1", 0, 0, 0);
    if (nav_page_get(-1) || nav_page_get(pages))
        fail("nav_page_get() out of range must be 0", -1, -1, 0);
    if (!nav_page_get(0) || nav_page_get(0)->rows != nav_page_rows(0))
        fail("nav_page_get(0)", 0, 0, 0);
    printf("out-of-range arguments return 0 / -1 as documented\n\n");

    /* ---- byte budget (the language pack holds every distinct English string once) ---- */
    printf("== byte budget ==\n");
    printf("strings: %d titles, %d labels, %d values, %d help texts\n",
           n_titles, n_labels, n_values, n_helps);
    printf("distinct strings: %d, %d bytes including the NUL of each (len + 1)\n",
           distinct, distinct_bytes);
    printf("every occurrence: %d bytes including NUL (a repeated string is counted each time)\n",
           naive_bytes);
    for (p = 0; p < pages && p < NAV_MAX_PAGES; p++)
        printf("  page %d \"%s\": %d bytes distinct, %d bytes of occurrences\n",
               p, nav_page_title(p), page_dist[p], page_occ[p]);
    {
        int d = 0, o = 0;
        for (p = 1; p < pages && p < NAV_MAX_PAGES; p++) { d += page_dist[p]; o += page_occ[p]; }
        printf("new pages (1..%d): %d bytes distinct, %d bytes of occurrences\n", pages - 1, d, o);
    }
    printf("longest title/label/value: %d bytes (limit %d)\n", max_row_str, ROW_MAX);
    printf("longest help text: %d bytes (cap %d)\n", max_help_str, NAV_HELP_CAP);

#if NAV_HELP_CAP <= ROW_MAX
    /* strict build: no string of the module may exceed the row budget */
    if (max_help_str > ROW_MAX) fail("strict build: help text over the row budget", -1, -1, 0);
    printf("strict build: every string of the module is <= %d bytes\n", ROW_MAX);
#endif

    printf("\n== result: %s (%d failure%s) ==\n",
           failures ? "FAILED" : "ok", failures, failures == 1 ? "" : "s");
    return failures ? 1 : 0;
}
