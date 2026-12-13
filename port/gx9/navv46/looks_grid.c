/* looks_grid.c -- see looks_grid.h.  Freestanding: no libc, no heap, no float, no image decode,
 * no colour maths.  Every pixel is a rectangle or a glyph; every colour is a baked byte.
 */
#include "looks_grid.h"
#include "gfx.h"
#include "swatch_chart.h"        /* GENERATED: CARD[12][15][3] + CARD_NAME[12] */

static char g_name[LOOKS_N][LOOKS_NAME_CAP];   /* names from a:\NOVALU.TXT (override)      */
static char g_defname[LOOKS_N][8];             /* "LOOK 1".."LOOK 12", built at prepare    */
static u8  g_loaded;                           /* exactly one load attempt per boot        */
static u8  g_card_names;                       /* how many names the card actually supplied */

static u32 rgb8(u8 r, u8 g, u8 b)
{
    return 0xFF000000u | ((u32)r << 16) | ((u32)g << 8) | (u32)b;
}

static u8 dark(u8 v) { return (u8)(v >> 2); }  /* the steel caps: the body colour over four */

/* one UTF-8 name per line; '#' at the start of a line is a comment; blank lines skipped; a line
 * longer than NAME_CAP-1 bytes is SKIPPED (never truncated through the middle of a code point). */
static void parse_names(const u8 *b, int n)
{
    int i = 0, li = 0;
    while (i < n && li < LOOKS_N) {
        int s = i, e;
        while (i < n && b[i] != '\n') i++;
        e = i;
        if (i < n) i++;
        while (e > s && (b[e - 1] == '\r' || b[e - 1] == ' ' || b[e - 1] == '\t')) e--;
        while (s < e && (b[s] == ' ' || b[s] == '\t')) s++;
        if (s >= e || b[s] == '#') continue;            /* blank / comment: not a slot  */
        if (e - s > LOOKS_NAME_CAP - 1) {               /* too long: consumed, baked name */
            li++;
            continue;
        }
        {
            int k = 0, j;
            for (j = s; j < e; j++) g_name[li][k++] = (char)b[j];
            g_name[li][k] = 0;
        }
        li++;
    }
    g_card_names = (u8)li;
}

int looks_grid_prepare(void)
{
    u8 nbuf[256];
    int n, i;

    if (g_loaded) return (int)g_card_names;
    g_loaded = 1u;

    for (i = 0; i < LOOKS_N; i++) {             /* the last-resort label, used when neither the
                                                 * card nor the baked table names this index    */
        int v = i + 1;
        g_defname[i][0] = 'L'; g_defname[i][1] = 'O'; g_defname[i][2] = 'O';
        g_defname[i][3] = 'K'; g_defname[i][4] = ' ';
        if (v >= 10) {
            g_defname[i][5] = (char)('0' + v / 10);
            g_defname[i][6] = (char)('0' + v % 10);
            g_defname[i][7] = 0;
        } else {
            g_defname[i][5] = (char)('0' + v);
            g_defname[i][6] = 0;
        }
    }

    n = p_file_read(LOOKS_NAME_PATH, nbuf, (u32)sizeof nbuf - 1u);
    if (n > 0) parse_names(nbuf, n);
    return (int)g_card_names;
}

int looks_grid_card_names(void) { (void)looks_grid_prepare(); return (int)g_card_names; }

const char *looks_grid_name(int i)
{
    (void)looks_grid_prepare();
    if (i < 0 || i >= LOOKS_N) return "";
    if (g_name[i][0]) return g_name[i];         /* the card's own name                    */
    if (CARD_NAME[i][0]) return CARD_NAME[i];   /* the baked Chinese name                 */
    return g_defname[i];                        /* "LOOK n": never reached with this table */
}

const char *looks_grid_default_name(int i)
{
    (void)looks_grid_prepare();
    if (i < 0 || i >= LOOKS_N) return "";
    return g_defname[i];
}

int looks_grid_cell_x(int i)
{
    if (i < 0 || i >= LOOKS_N) return -1;
    return LOOKS_X + (i % LOOKS_COLS) * (LOOKS_CELL_W + LOOKS_GAP_X);
}

int looks_grid_cell_y(int i)
{
    if (i < 0 || i >= LOOKS_N) return -1;
    return LOOKS_Y + (i / LOOKS_COLS) * (LOOKS_CELL_H + LOOKS_GAP_Y);
}

int looks_grid_hit(int x, int y)
{
    int i;
    for (i = 0; i < LOOKS_N; i++) {
        int cx = looks_grid_cell_x(i), cy = looks_grid_cell_y(i);
        if (x >= cx && x < cx + LOOKS_CELL_W && y >= cy && y < cy + LOOKS_CELL_H) return i;
    }
    return -1;
}

/* Two branches per axis (no runtime modulo -- 12 is not a power of two, so the wrap is written out).
 * The selection can never leave 0..11: the page always has exactly twelve cards. */
int looks_grid_move(int sel, int dx, int dy)
{
    if (sel < 0 || sel >= LOOKS_N) sel = 0;
    if (dx) {
        sel += (dx > 0) ? 1 : -1;
        if (sel < 0) sel = LOOKS_N - 1;
        if (sel >= LOOKS_N) sel = 0;
    }
    if (dy) {
        sel += (dy > 0) ? LOOKS_COLS : -LOOKS_COLS;
        if (sel < 0) sel += LOOKS_N;
        if (sel >= LOOKS_N) sel -= LOOKS_N;
    }
    return sel;
}

void looks_grid_draw_cell(int i, int sel, const looks_grid_theme *t)
{
    int x, y, cx, cy, k;
    const u8 *body;
    u32 cap, label;
    char nm[LOOKS_NAME_CAP + 1];

    (void)looks_grid_prepare();
    x = looks_grid_cell_x(i);
    y = looks_grid_cell_y(i);
    if (x < 0 || !t) return;

    /* 1. the cell surface first: this is what makes "repaint one cell" equal "that cell of a full
     *    page draw" (the same rule ui.c row() follows). */
    g_fill(x, y, LOOKS_CELL_W, LOOKS_CELL_H, t->bg);

    /* 2. the can.  Body colour = the look's mid grey patch (index 11): its own overall cast. */
    body = CARD[i][11];
    cx = x + LOOKS_CAN_X;
    cy = y + LOOKS_CAN_Y;
    cap = rgb8(dark(body[0]), dark(body[1]), dark(body[2]));
    label = rgb8(228, 224, 214);
    g_rrect(cx, cy, LOOKS_CAN_W, LOOKS_CAN_H, 6, rgb8(body[0], body[1], body[2]));

    /* 3. the steel caps (top and bottom), slightly inset so the body's radius still shows. */
    g_rrect(cx, cy, LOOKS_CAN_W, LOOKS_CAP_H, 3, cap);
    g_rrect(cx, cy + LOOKS_CAN_H - LOOKS_CAP_H, LOOKS_CAN_W, LOOKS_CAP_H, 3, cap);

    /* 4. the label band: a light strip with three of the look's own patches on it
     *    (patch 0..2 = skin / sky / foliage: a warm, a cool and a green, always in that order, so
     *    two looks can be compared column by column). */
    g_fill(cx, cy + LOOKS_BAND_Y, LOOKS_CAN_W, LOOKS_BAND_H, label);
    for (k = 0; k < 3; k++)
        g_fill(cx + 7 + k * 14, cy + LOOKS_BAND_Y + 3, 10, 8,
               rgb8(CARD[i][k][0], CARD[i][k][1], CARD[i][k][2]));

    /* 5. the cylinder highlight: a translucent white bar down the left of the body. */
    g_fill(cx + 5, cy + LOOKS_CAP_H + 2, 4, LOOKS_CAN_H - 2 * LOOKS_CAP_H - 4,
           RGBA(255, 255, 255, 70));

    /* 6. the frame: 2 px amber outside the can when selected, 1 px line otherwise. */
    if (i == sel) g_rframe(cx - 3, cy - 3, LOOKS_CAN_W + 6, LOOKS_CAN_H + 6, 8, 2, t->accent);
    else g_rframe(cx, cy, LOOKS_CAN_W, LOOKS_CAN_H, 6, 1, t->line);

    /* 7. the name: centred under the can, cut with an ellipsis rather than allowed to leave the
     *    cell.  Selected = amber (the accent), unselected = dim, exactly like the row list. */
    {
        const char *src = looks_grid_name(i);
        int n = 0;
        while (src[n] && n < LOOKS_NAME_CAP) { nm[n] = src[n]; n++; }
        nm[n] = 0;
    }
    g_textb_cfit(&F_XS, x + LOOKS_CELL_W / 2, y + LOOKS_NAME_BASE, nm,
                 (i == sel) ? t->accent : t->dim, 0, LOOKS_CELL_W - 16);
}

void looks_grid_draw(int sel, const looks_grid_theme *t)
{
    int i;
    if (!t) return;
    for (i = 0; i < LOOKS_N; i++) looks_grid_draw_cell(i, sel, t);
}

unsigned looks_grid_text_width_sum(void)
{
    unsigned n = 0;
    int i;
    for (i = 0; i < LOOKS_N; i++) n += (unsigned)g_textb_w(&F_XS, looks_grid_name(i), 0);
    return n;
}
