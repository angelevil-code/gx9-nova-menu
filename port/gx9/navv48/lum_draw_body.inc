/* a 3-bar chevron: menu.c draws it with g_tri/g_line8 (menu.c:881); those pull in the whole
 * polygon filler, so here it is three opaque fills -- same 2 px stroke, no anti-aliasing. */
static void chev(int x, int cy, u32 c)
{
    g_fill(x, cy - 8, 2, 5, c);
    g_fill(x + 2, cy - 3, 2, 6, c);
    g_fill(x, cy + 3, 2, 5, c);
}

/* the value text of one item, exactly menu.c:901 value_text() for the types used here.
 * row-3 fix: 0x1A's 0x08 is a known "AUTO" state (p0_index == P0_IDX_AUTO), not an unknown "?" --
 * the raw code is still logged by page0_live.c, and 0x08 is NOT added to the row's choices. */
static const char *value_of(int row, const item *it)
{
    /* navv22: the "Exit NOVA" action row has no value list; draw the key that acts on it instead
     * of the "?" a value-less row would otherwise show.  Only the last page's last row matches. */
    if (v11_page_is_exit_row(ui_page, row)) return "SET";
    if (v11_page_is_camera(ui_page) && p0_index(row) == P0_IDX_AUTO) return "AUTO";
    if (it->type == IT_CHOICE && it->val && it->choices) {
        int v = *it->val;
        /* navv10: -1 = "the camera's value is not in this row's list" (or the row has no field at
         * all).  Draw "?" instead of clamping to the first entry: navv8 already called that clamp a
         * lie for a placeholder row, and on the camera page it would be a lie about the camera. */
        if (v < 0) return "?";
        if (v >= it->nch) v = 0;
        return it->choices[v];
    }
    return "";
}

/* ui.c:83-97 keycap width (unchanged: the same four caps are drawn, only their words changed). */
static int keycap_w(const char *k)
{
    int arrow = (k[0] == '<' || k[0] == '^' || k[0] == '>' || k[0] == 'v') && (!k[1] || k[1] == '>' || k[1] == 'v');
    if (arrow) return k[1] ? 34 : 22;
    return g_textb_w(&F_XS, k, 16) + 14;
}

/* ---- the footer legend (his 8.3: "<> Select  ^v Change  SET Set  Fn2 Back") -------------------
 * The words are the footer's own English catalogue keys; tr() translates them like every other
 * string on this page (the navv46 pack carries Back/Move/Apply; Select/Change/Set fall back to
 * English exactly as navv46's "Select/Page/Change/Exit" already did -- the pack is NOT regenerated
 * for this build, because the shipped card keeps its NOVALANG.BIN: reports/navv48-2026-12-13.md 7). */
static const char *const NAV_K[4] = { "<>", "^v", "SET", "Fn2" };
static const char *const NAV_L[4] = { "Select", "Change", "Set", "Back" };
static const char *const EDT_K[3] = { "^v", "SET", "Fn2" };
static const char *const EDT_L[3] = { "Value", "Confirm", "Cancel" };

/* navv39: the film page has its own three-key legend.  LEFT/RIGHT move the grid cursor on that page
 * (they do not change the column), so the words say Move, not Select. */
static const char *const FLM_K[3] = { "^v<>", "SET", "Fn2" };
static const char *const FLM_L[3] = { "Move", "Apply", "Back" };
static int hint_n(void)            { return (ui_page == FILM_PAGE) ? 3 : ((ui_edit_row >= 0) ? 3 : 4); }
static const char *hint_k(int i)   { return (ui_page == FILM_PAGE) ? FLM_K[i] : ((ui_edit_row >= 0) ? EDT_K[i] : NAV_K[i]); }
static const char *hint_l(int i)   { return (ui_page == FILM_PAGE) ? FLM_L[i] : ((ui_edit_row >= 0) ? EDT_L[i] : NAV_L[i]); }

static unsigned hint_width_sum(void)
{
    unsigned n = 0;
    int i, m = hint_n();
    for (i = 0; i < m; i++) {
        n += (unsigned)g_textb_w(&F_XS, hint_k(i), 16);
        n += (unsigned)g_textb_w(&F_SM, hint_l(i), 0);
    }
    return n;
}

/* navv38: the status line's "Look off" badge.  One .bss flag, set by navanav.c before every draw;
 * the text is a constant so the width can be measured without a table lookup.  In the Luminol
 * footer it keeps its slot: right-aligned on the same baseline, out of the legend's way. */
#define LOOK_OFF_TEXT "Look off"
static int ui_look_off_on;                   /* .bss: the badge is on this frame */
void ui_look_off_set(int on) { ui_look_off_on = on ? 1 : 0; }
int  ui_look_off(void) { return ui_look_off_on; }

/* ---- navv48 focus mirror (-1 = the film page, which has no columns) ------------------------- */
static int ui_focus_zone;                    /* 0 = L1, 1 = L2, 2 = list   */
void ui_set_focus(int f) { if (f < 0) f = 0; if (f > 2) f = 2; ui_focus_zone = f; }
int ui_focus(void) { return ui_focus_zone; }

/* ---- the page's column geometry, recomputed from the focus EVERY draw -----------------------
 * (his 8.2: the L1 rail collapses to 40 px while the list is focused, so l2x/listx move with it) */
static int ui_l1_first;                       /* .bss: first visible row of the page rail */

static int lum_l1w(void)    { return (ui_focus_zone == 2) ? L1_COLLAPSED : L1_W; }
static int lum_l2x(void)    { return lum_l1w() + 1; }
static int lum_listx(void)  { return lum_l2x() + L2_W + 1 + LIST_PAD; }
static int lum_listw(void)  { return UI_W - LIST_PAD - 4 - LIST_PAD - lum_listx(); }

/* no runtime divisor in the image (PAYLOAD-RULES: no undefined helpers, and a `% n` would pull
 * __aeabi_idivmod in): a bounded subtraction loop, same answer, ~360 iterations worst case. */
static int lum_div(int n, int d)
{
    int q = 0;
    if (d <= 0) return 0;
    while (n >= d) { n -= d; q++; }
    return q;
}

/* the header: "//" in the accent, "nova" in white, and the accent LED at the right edge.
 * (His 8.3.  The page index "3/9" of navv8's top bar is NOT lost: the L1 rail itself now shows
 * which page is current, which is what that number was standing in for.) */
static void lum_header(void)
{
    int cx = UI_W - 30, cy = HDR_H / 2;
    g_fill(0, 0, UI_W, HDR_H, U_BG);
    g_textb(&F_LG, 18, 42, "//", accent(), 0);
    g_textb(&F_LG, 52, 42, "nova", U_TEXT, 0);
    g_rrect(cx - 8, cy - 8, 16, 16, 8, U_ROW_SEL);
    g_rrect(cx - 5, cy - 5, 10, 10, 5, U_OK);
    g_fill(0, HDR_H - 1, UI_W, 1, U_LINE);
}

/* the L1 page rail.  L1 focus: the current page is an accent FILL with a dark bar in it (his
 * "当前页 accent 填充 + 深色竖条").  L2/list focus: the fill dims to #1F1F1F and the bar carries the
 * accent instead, so the eye follows the column that owns the keys.  List focus collapses the rail
 * to 40 px bars -- the Luminol three-column silhouette. */
static void lum_l1(void)
{
    int n = ui_page_count(), l1w = lum_l1w(), k;
    if (ui_page < ui_l1_first) ui_l1_first = ui_page;
    if (ui_page >= ui_l1_first + VIS_ROWS) ui_l1_first = ui_page - VIS_ROWS + 1;
    if (ui_l1_first < 0) ui_l1_first = 0;
    g_fill(0, HDR_H, UI_W, SCR_H - HDR_H, U_BG);            /* the rail's own ground */
    g_fill(l1w, HDR_H, 1, SCR_H - HDR_H, U_LINE);           /* the divider to L2 */
    if (ui_focus_zone == 2) {                               /* list focus: bars only */
        for (k = 0; k < VIS_ROWS; k++) {
            int p = ui_l1_first + k, y = LIST_Y + k * ROW_H;
            if (p >= n) break;
            g_fill(l1w / 2 - 2, y + 13, 4, ROW_H - 26, (p == ui_page) ? accent() : U_LINE_STRONG);
        }
        return;
    }
    for (k = 0; k < VIS_ROWS; k++) {
        int p = ui_l1_first + k, y = LIST_Y + k * ROW_H;
        const char *t;
        if (p >= n) break;
        t = v11_page_title(p);                              /* the model's title (tr() inside) */
        if (p == ui_page) {
            if (ui_focus_zone == 0) {
                g_fill(10, y, l1w - 20, ROW_H, accent());
                g_fill(20, y + 13, 4, ROW_H - 26, U_DARK);
                g_textb_fit(&F_LG, 34, y + ROW_H / 2 + 8, t, U_DARK, 0, l1w - 44);
            } else {
                g_fill(10, y, l1w - 20, ROW_H, U_ROW_SEL);
                g_fill(20, y + 13, 4, ROW_H - 26, accent());
                g_textb_fit(&F_LG, 34, y + ROW_H / 2 + 8, t, U_TEXT, 0, l1w - 44);
            }
        } else {
            g_textb_fit(&F_LG, 34, y + ROW_H / 2 + 8, t, U_DIM, 0, l1w - 44);
        }
    }
}

/* the L2 row rail: the current page's row labels, scrolling with the list's own window
 * (ui_first/VIS_ROWS), so the two columns can never disagree about which row is where. */
static void lum_l2(void)
{
    int l2x = lum_l2x(), k;
    g_fill(l2x, HDR_H, L2_W + 1, SCR_H - HDR_H, U_BG);
    g_fill(l2x + L2_W, HDR_H, 1, SCR_H - HDR_H, U_LINE);
    for (k = 0; k < VIS_ROWS; k++) {
        int i = ui_first + k, y = LIST_Y + k * ROW_H;
        const item *it;
        if (i >= PG.n) break;
        it = &PG.items[i];
        if (i == SEL) {
            if (ui_focus_zone == 1) {
                g_fill(l2x + 10, y, L2_W - 20, ROW_H, accent());
                g_fill(l2x + 20, y + 13, 4, ROW_H - 26, U_DARK);
                g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_DARK, 0, L2_W - 44);
            } else if (ui_focus_zone == 2) {
                g_fill(l2x + 10, y, L2_W - 20, ROW_H, U_ROW_SEL);
                g_fill(l2x + 20, y + 13, 4, ROW_H - 26, accent());
                g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_TEXT, 0, L2_W - 44);
            } else {
                g_fill(l2x + 10, y, L2_W - 20, ROW_H, U_ROW_SEL);
                g_fill(l2x + 20, y + 13, 4, ROW_H - 26, U_LINE_STRONG);
                g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_TEXT, 0, L2_W - 44);
            }
        } else {
            g_textb_fit(&F_ROW, l2x + 34, y + ROW_H / 2 + 8, it->label, U_DIM, 0, L2_W - 44);
        }
    }
}

/* the right list: zebra rows, label + value on one line (no preview card any more), a 4 px
 * scrollbar, and the accent rail / full fill that says where the focus and the edit are. */
static void lum_list(void)
{
    int lx = lum_listx(), lw = lum_listw(), k;
    g_fill(lx, HDR_H, UI_W - lx, SCR_H - HDR_H, U_BG);
    for (k = 0; k < VIS_ROWS; k++) {
        int i = ui_first + k, y = LIST_Y + k * ROW_H;
        const item *it;
        int sel, edit, chevron, full;
        u32 lcol, vcol, acc;
        if (i >= PG.n) break;
        it = &PG.items[i];
        sel = (i == SEL);
        edit = (sel && ui_edit_row == i);
        full = edit || (sel && ui_focus_zone == 2);
        acc = accent();
        if ((k & 1) != 0) g_fill(lx, y, lw, ROW_H, U_ZEBRA);
        if (full) {
            g_fill(lx, y, lw, ROW_H, acc);
            g_fill(lx + 10, y + 13, 4, ROW_H - 26, U_DARK);
        } else if (sel) {
            g_fill(lx + 10, y + 13, 4, ROW_H - 26, acc);    /* the accent rail */
        }
        lcol = full ? U_DARK : (sel ? acc : U_TEXT);
        vcol = full ? U_DARK : (sel ? acc : (it->val ? U_TEXT : U_DIM));
        chevron = (it->type == IT_CHOICE && it->choices && it->nch > 1);
        {
            int w = g_textb_fit(&F_ROW, lx + 24, y + ROW_H / 2 + 8, it->label, lcol, 0,
                                lw - 48 - (chevron ? 18 : 0));
            /* navv8 H1: a display-only row keeps its " *" mark (the model decides which rows) */
            if (row_preview(i))
                g_textb(&F_ROW, lx + 24 + w + 6, y + ROW_H / 2 + 8, "*", lcol, 0);
        }
        if (it->type == IT_CHOICE && it->choices) {
            int xr = lx + lw - 24 - (chevron ? 18 : 0);
            const char *vt = value_of(i, it);
            /* navv18: a camera row whose write the whitelist refuses keeps its " *" after the value */
            if (value_locked(i)) {
                int sw = g_textb_w(&F_MDB, "*", 0);
                g_textb_r(&F_MDB, xr - sw - 4, y + ROW_H / 2 + 8, vt, vcol, 0);
                g_textb(&F_MDB, xr - sw, y + ROW_H / 2 + 8, "*", vcol, 0);
            } else {
                g_textb_r(&F_MDB, xr, y + ROW_H / 2 + 8, vt, vcol, 0);
            }
        }
        if (chevron) chev(lx + lw - 16, y + ROW_H / 2, sel ? acc : U_DIM);
    }
    /* the scrollbar: 4 px, right edge, thumb proportional to the window (his 8.3 "7 行可见") */
    g_fill(UI_W - 14, LIST_Y, 4, VIS_ROWS * ROW_H, U_TRACK);
    if (PG.n > VIS_ROWS) {
        int inner = VIS_ROWS * ROW_H - 4;
        int th = lum_div(inner * VIS_ROWS, PG.n);
        int ty;
        if (th < 28) th = 28;
        if (PG.n > 1) ty = LIST_Y + 2 + lum_div((inner - th) * SEL, PG.n - 1);
        else ty = LIST_Y + 2;
        g_fill(UI_W - 14, ty, 4, th, U_THUMB);
    } else {
        g_fill(UI_W - 14, LIST_Y, 4, VIS_ROWS * ROW_H, U_LINE);
    }
}

/* the footer: the keycaps the operator can press RIGHT NOW (navv8's design, kept), plus the
 * navv38 "Look off" badge on the right of the same baseline.  A toast replaces the legend. */
static void lum_hints(void)
{
    int x = lum_listx();
    g_fill(0, HINTS_Y0, UI_W, HINTS_H, U_BG);                /* the strip is ours: no stale glyphs */
    g_fill(x, HINTS_Y0, UI_W - x, 1, U_LINE);                /* his rule line above the keycaps */
    if (ui_toast_s) {
        g_textb_cfit(&F_SM, x + (UI_W - x) / 2, HINTS_BASE - 1, ui_toast_s, accent(), 0,
                     UI_W - x - 32);
    } else {
        int need = 0, gap = 18, i, m = hint_n(), badgew;
        for (i = 0; i < m; i++) need += keycap_w(hint_k(i)) + 8 + g_textb_w(&F_SM, hint_l(i), 0);
        badgew = ui_look_off_on ? (g_textb_w(&F_SM, LOOK_OFF_TEXT, 0) + 18) : 0;
        if (x + need + gap * (m - 1) + badgew > UI_W - 10) gap = 8;
        for (i = 0; i < m; i++) {
            int w = keycap_w(hint_k(i));
            g_rframe(x, HINTS_BASE - 15, w, 20, 6, 1, U_LINE);
            g_textb(&F_XS, x + 7, HINTS_BASE - 1, hint_k(i), U_DIM, 16);
            x += w + 8;
            x += g_textb(&F_SM, x, HINTS_BASE - 1, hint_l(i), U_DIM, 0);
            x += gap;
        }
        if (ui_look_off_on)
            g_textb_r(&F_SM, UI_W - 22, HINTS_BASE - 1, LOOK_OFF_TEXT, accent(), 0);
    }
}

void ui_draw_page(void)
{
    ensure();
    g_fill(0, 0, UI_W, SCR_H, U_BG);                         /* the WHOLE 864 px canvas */
    lum_header();
    if (ui_page == FILM_PAGE) {
        /* the film shelf: its own 4x3 geometry (looks_grid.h), on the 864 canvas */
        looks_grid_theme t = film_theme();
        looks_grid_draw(SEL, &t);
        lum_hints();
        return;
    }
    lum_l1();
    lum_l2();
    lum_list();
    lum_hints();
}
