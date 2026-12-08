/* nav_pages_v4.c -- content of the NOVA-GX9 navigation menu, as data.
 *
 * navv4 provenance: this file is port/gx9/navlib/nav_pages.c (navv3's page model) plus pages 4 and
 * 5, recorded in port/gx9/navv4/v4-edits.patch and checked byte for byte at build time.  The base
 * four pages, their strings, comments and value lists are unchanged.
 *
 * DATA ONLY: no firmware call, no camera setting, no payload.  Every string below is a copy of an
 * upstream English string; the comment on each table says where it is.  The strings must stay
 * byte-identical to upstream because the language pack translates them by FNV hash (i18n.c:30),
 * so a reworded string silently falls back to English.
 *
 * Sources, all under repo/developer/src/:
 *   pages.c              NOVA's own menu (the page/item tables; the Interface page already runs
 *                        on the GX9, see port/gx9/novanav/ui.c)
 *   menu.c               the renderer (only referenced: help is word-wrapped, menu.c:946)
 *   i18n.c:19-24         the Language row's English names (LANGS[].ename)
 *   natmenu_table.inc    generated model of the GX80 v1.2 camera menu: nm_s9_rows[] = English row
 *                        labels of the S9-style tabs, nm_values[] = English value labels
 * The file:line of every single string is listed in reports/nav-pages.md.
 */
#include "nav_pages_v4.h"

/* A help string longer than NAV_HELP_CAP is treated as "no help".  Default 256 keeps the upstream
 * paragraphs (longest one here is 146 bytes).  Build with -DNAV_HELP_CAP=40 to hold every string of
 * the module inside the 40-byte row budget: the long helps then simply return 0. */
#ifndef NAV_HELP_CAP
#define NAV_HELP_CAP 256
#endif

#define NA(a) ((int)(sizeof (a) / sizeof (a)[0]))

/* ================================================================== value lists */
/* 0: the Interface page (pages.c:226-242).  Page 0 is the page the GX9 already draws. */

/* i18n.c:19-24 LANGS[].ename, in table order -- the English names i18n_lang_name() falls back to
 * when the loaded font cannot draw the native name.  20 values, as in port/gx9/novanav/ui.c:65-71 */
static const char *const V_LANG[] = {
    "Auto (camera)", "English", "Italian", "German", "French", "Spanish", "Portuguese", "Dutch",
    "Swedish", "Danish", "Norwegian", "Finnish", "Polish", "Czech", "Hungarian", "Romanian",
    "Turkish", "Russian", "Ukrainian", "Greek"
};

static const char *const V_MSTYLE[] = { "NOVA", "Lumix S9" };                        /* pages.c:219 */
static const char *const V_ONOFF2[] = { "OFF", "ON" };                               /* pages.c:221 */
static const char *const V_THEMES[] = { "Lumix yellow", "Leica red", "Teal", "Mono" }; /* pages.c:216 */

/* 1: Image Quality -- natmenu_table.inc, the "Image Quality" sub-tab of the camera's Photo tab
 * (natmenu_table.inc:738 = name, rows 0..15 at :578-593), plus one NOVA row from pages.c:169. */

/* natmenu_table.inc:71-74, the value list of item "Aspect Ratio" (M:0x00c, :435) */
static const char *const V_ASPECT[] = { "4:3", "3:2", "16:9", "1:1" };

/* natmenu_table.inc:29-33, the value list of item "Quality" (M:0x003, :429).  Upstream also has
 * "3D FINE" and "3D STD." at :34-35 for the GX80's 3D mode; they are left out because a row of
 * this menu holds at most 6 values (see reports/nav-pages.md). */
static const char *const V_QUALITY[] = { "FINE", "STD.", "RAW+FINE", "RAW+STD.", "RAW" };

/* natmenu_table.inc:87-91, item "i.Dynamic" (M:0x019, :442) */
static const char *const V_IDYN[] = { "AUTO", "HIGH", "STANDARD", "LOW", "OFF" };

/* natmenu_table.inc:83-84, item "Long Shtr NR" (M:0x017, :440) */
static const char *const V_LSNR[] = { "ON", "OFF" };

/* pages.c:151 TEXT4 = the values of the NOVA row "Texture (video / live)" (pages.c:169) */
static const char *const V_TEXTURE[] = { "Off", "Low", "Standard", "High" };

/* 2: Exposure -- pages.c:271 is NOVA's own "Exposure" tab; the rows are camera rows. */

/* natmenu_table.inc:115-118, item "Exposure Mode" (M:0x024, :449) */
static const char *const V_EXPMODE[] = { "P", "A", "S", "M" };

/* natmenu_table.inc:68-70, item "Metering Mode" (M:0x00a, :434) */
static const char *const V_METERING[] = { "Multiple", "Center Weighted", "Spot" };

/* natmenu_table.inc:178-180, item "Shutter Type" (M:0x03b, :462) */
static const char *const V_SHUTTER[] = { "AUTO", "MSHTR", "ESHTR" };

/* natmenu_table.inc:208-212, item "Bracket" (M:0x084, :479) */
static const char *const V_BRACKET[] = { "+/-", "F", "FOCUS", "WB", "OFF" };

/* 3: Focus -- pages.c:272 is NOVA's own "Focus" tab.  The rows are the camera's
 * Custom > Focus/Shutter settings (s9place.inc:8 places NOVA items in that sub-tab). */

/* natmenu_table.inc:152-155, item "Focus Mode" (M:0x030, :456) */
static const char *const V_FOCUSMODE[] = { "AFS", "AFF", "AFC", "MF" };

/* natmenu_table.inc:311-314, item "AF/AE Lock" (M:0x0de, :514) */
static const char *const V_AFELOCK[] = { "AE LOCK", "AF LOCK", "AF/AE LOCK", "AF-ON" };

/* natmenu_table.inc:307-308, item "Focus/Release Priority" (M:0x0d7, :512) */
static const char *const V_FSPRIO[] = { "FOCUS", "RELEASE" };

/* natmenu_table.inc:363-365, item "Pinpoint AF Time" (M:0x107, :539) */
static const char *const V_PINPOINT[] = { "LONG", "MID", "SHORT" };

/* ================================================================== navv4 pages 4-5 */
/* Both pages are NOVA's own upstream tabs, not camera natmenu rows: the `page` table at
 * pages.c:269-277 defines them, and their item arrays are plain string literals, so every label and
 * every value below can be cited to the exact line of pages.c.  They are IT_CHOICE / IT_TOGGLE
 * rows upstream; a toggle is represented by pages.c:221's ONOFF2 list, exactly the list the base
 * file already uses for the S9 menu guide line row. */

/* 4: Video -- pages.c:270  static const page pg_video = {"Video", ...}; rows it_video[] at
 * pages.c:185-197.  Value lists are pages.c's own arrays, byte for byte. */

/* pages.c:178  static const char *const VQN[] -- the value list of "Hidden quality" (pages.c:187) */
static const char *const V_VQN[] = {
    "Camera menu", "FHD 60p 200M ALL-I", "FHD 30p 200M ALL-I", "FHD 24p 200M ALL-I",
    "FHD 60p 100M", "FHD 30p 100M", "FHD 24p 100M", "FHD 60p 50M", "FHD 30p 50M"
};

/* pages.c:174  static const char *const BR4K[] -- values of "4K bitrate (experimental)" (:188) */
static const char *const V_BR4K[] = { "Camera (100)", "125 Mbps", "150 Mbps", "200 Mbps" };

/* pages.c:175  static const char *const GATE[] -- values of "Open gate" (pages.c:189) */
static const char *const V_GATE[] = { "Off", "4:3 24p" };

/* pages.c:179  static const char *const C24[] -- values of "4K 24p" (pages.c:190) */
static const char *const V_C24[] = { "Off", "24.00p (crop)", "23.98p full width", "24.00p full width" };

/* 5: Overlays -- pages.c:273  static const page pg_over = {"Overlays", ...}; rows it_over[] at
 * pages.c:201-204.  Again the three value arrays are pages.c's own. */

/* pages.c:198  static const char *const GUIDES[] -- values of "Frame guide" (pages.c:202) */
static const char *const V_GUIDES[] = {
    "Off", "2.39:1", "2:1", "1.85:1", "16:9", "4:3", "1:1", "4:5", "9:16"
};

/* pages.c:199  static const char *const DIM[] -- values of "Outside the frame" (pages.c:203) */
static const char *const V_DIM[] = { "Off", "20%", "40%", "60%", "80%", "Black" };

/* pages.c:200  static const char *const SAFE[] -- values of "Safe area" (pages.c:204) */
static const char *const V_SAFE[] = { "Off", "90% (action)", "80% (title)" };

/* ================================================================== rows */
/* label = nm_s9_rows[] English label (or the pages.c item label); help = the pages.c help field,
 * 0 where upstream has none -- the camera rows carry only a firmware string id (help_sid in
 * natmenu_table.inc), there is no English help text for them to copy. */
typedef struct {
    const char *label;
    const char *help;
    int n;              /* values */
    int cur;            /* index into v[] the row shows now */
    const char *const *v;
} nav_row;

/* page 0: pages.c:226-242, one-for-one with port/gx9/novanav/ui.c:72-90.
 * cur = the real defaults of ui.c:60 (v_lang = 1, v_style = 0, v_guide = 1, v_accent = 0). */
static const nav_row R_IFACE[] = {
    /* pages.c:227 */
    { "Language", "Auto follows the camera's language. Translations come from NOVALANG.BIN on the card; without it NOVA stays in English",
      NA(V_LANG), 1, V_LANG },
    /* pages.c:229 */
    { "Menu style", "Lumix S9: a short MENU press opens one S9-style menu for camera settings and NOVA; holding MENU still opens this NOVA menu",
      NA(V_MSTYLE), 0, V_MSTYLE },
    /* pages.c:230 */
    { "S9 menu guide line", "Soft keys at the bottom of the S9 menu (off = exact S9 row pitch)",
      NA(V_ONOFF2), 1, V_ONOFF2 },
    /* pages.c:233 (upstream help = 0) */
    { "Accent colour", 0, NA(V_THEMES), 0, V_THEMES },
};

/* page 1: the camera's Image Quality rows + NOVA's noise/texture row.  cur = 0 (first value) for
 * every row: the camera keeps the real value, this model does not read it yet. */
static const nav_row R_IQ[] = {
    { "Aspect Ratio", 0, NA(V_ASPECT), 0, V_ASPECT },        /* natmenu_table.inc:580 */
    { "Picture Quality", 0, NA(V_QUALITY), 0, V_QUALITY },   /* natmenu_table.inc:581 */
    { "i.Dynamic Range", 0, NA(V_IDYN), 0, V_IDYN },         /* natmenu_table.inc:585 */
    { "Long Shtr NR", 0, NA(V_LSNR), 0, V_LSNR },            /* natmenu_table.inc:587 */
    { "Texture (video / live)",                            /* pages.c:169 */
      "Not film grain: less noise reduction, more detail, so the sensor's own noise shows (stronger at high ISO). Subtle on the LCD: judge it on the file",
      NA(V_TEXTURE), 0, V_TEXTURE },
};

/* page 2 */
static const nav_row R_EXPO[] = {
    { "Exposure Mode", 0, NA(V_EXPMODE), 0, V_EXPMODE },     /* natmenu_table.inc:616 */
    { "Metering Mode", 0, NA(V_METERING), 0, V_METERING },   /* natmenu_table.inc:579 */
    { "Shutter Type", 0, NA(V_SHUTTER), 0, V_SHUTTER },      /* natmenu_table.inc:602 */
    { "Bracketing", 0, NA(V_BRACKET), 0, V_BRACKET },        /* natmenu_table.inc:600 */
};

/* page 3 */
static const nav_row R_FOCUS[] = {
    { "Focus Mode", 0, NA(V_FOCUSMODE), 0, V_FOCUSMODE },          /* natmenu_table.inc:594 */
    { "AF/AE Lock", 0, NA(V_AFELOCK), 0, V_AFELOCK },              /* natmenu_table.inc:648 */
    { "Focus/Shutter Priority", 0, NA(V_FSPRIO), 0, V_FSPRIO },    /* natmenu_table.inc:647 */
    { "Pinpoint AF Setting", 0, NA(V_PINPOINT), 0, V_PINPOINT },   /* natmenu_table.inc:654 */
};

/* page 4: NOVA's Video tab (pages.c:270), rows in upstream order.  Touches no camera state: this
 * model is the menu, not the feature -- selecting a value only changes what the row shows until a
 * camera-state writer is wired (same rule as pages 1..3). */
static const nav_row R_VIDEO[] = {
    { "Remove 29:59 limit", 0, NA(V_ONOFF2), 0, V_ONOFF2 },        /* pages.c:186 (toggle; values :221) */
    { "Hidden quality", 0, NA(V_VQN), 0, V_VQN },                  /* pages.c:187; values pages.c:178 */
    { "4K bitrate (experimental)", 0, NA(V_BR4K), 0, V_BR4K },     /* pages.c:188; values pages.c:174 */
    { "Open gate", 0, NA(V_GATE), 0, V_GATE },                     /* pages.c:189; values pages.c:175 */
    { "4K 24p", 0, NA(V_C24), 0, V_C24 },                          /* pages.c:190; values pages.c:179 */
    { "Ultraviolet", 0, NA(V_ONOFF2), 0, V_ONOFF2 },               /* pages.c:191 (toggle; values :221) */
    { "Synchro Scan", 0, NA(V_ONOFF2), 0, V_ONOFF2 },              /* pages.c:193 (toggle; values :221) */
    { "Auto level control off", 0, NA(V_ONOFF2), 0, V_ONOFF2 },    /* pages.c:196 (toggle; values :221) */
};

/* page 5: NOVA's Overlays tab (pages.c:273), rows in upstream order. */
static const nav_row R_OVER[] = {
    { "Frame guide", 0, NA(V_GUIDES), 0, V_GUIDES },               /* pages.c:202; values pages.c:198 */
    { "Outside the frame", 0, NA(V_DIM), 0, V_DIM },               /* pages.c:203; values pages.c:199 */
    { "Safe area", 0, NA(V_SAFE), 0, V_SAFE },                     /* pages.c:204; values pages.c:200 */
};

/* ================================================================== pages */
typedef struct { const char *title; int n; const nav_row *rows; } nav_page_t;

static const nav_page_t PAGES[] = {
    /* pages.c:274  pg_disp = {"Interface", ...} */
    { "Interface", NA(R_IFACE), R_IFACE },
    /* natmenu_table.inc:738 {"Image Quality", 0, 16}: the camera's Photo > Image Quality sub-tab */
    { "Image Quality", NA(R_IQ), R_IQ },
    /* pages.c:271  pg_expo = {"Exposure", ...} */
    { "Exposure", NA(R_EXPO), R_EXPO },
    /* pages.c:272  pg_focus = {"Focus", ...} */
    { "Focus", NA(R_FOCUS), R_FOCUS },
    /* navv4: pages.c:270  pg_video = {"Video", ...} */
    { "Video", NA(R_VIDEO), R_VIDEO },
    /* navv4: pages.c:273  pg_over = {"Overlays", ...} */
    { "Overlays", NA(R_OVER), R_OVER },
};

/* same order as PAGES[]; test_nav_pages.c checks that rows match */
static const nav_page_info INFO[] = {
    { "Interface", 4 }, { "Image Quality", 5 }, { "Exposure", 4 }, { "Focus", 4 },
    { "Video", 8 }, { "Overlays", 3 },
};

#define NPAGES ((int)(sizeof PAGES / sizeof PAGES[0]))

/* ================================================================== accessors */
int nav_page_count(void) { return NPAGES; }

static const nav_page_t *page_at(int p) { return (p >= 0 && p < NPAGES) ? &PAGES[p] : 0; }
static const nav_row *row_at(int p, int r)
{
    const nav_page_t *pg = page_at(p);
    return (pg && r >= 0 && r < pg->n) ? &pg->rows[r] : 0;
}

const char *nav_page_title(int page)
{
    const nav_page_t *pg = page_at(page);
    return pg ? pg->title : 0;
}

int nav_page_rows(int page)
{
    const nav_page_t *pg = page_at(page);
    return pg ? pg->n : 0;
}

const char *nav_page_row_label(int page, int row)
{
    const nav_row *rw = row_at(page, row);
    return rw ? rw->label : 0;
}

int nav_page_row_choices(int page, int row)
{
    const nav_row *rw = row_at(page, row);
    return rw ? rw->n : 0;
}

const char *nav_page_row_value(int page, int row, int idx)
{
    const nav_row *rw = row_at(page, row);
    return (rw && idx >= 0 && idx < rw->n) ? rw->v[idx] : 0;
}

static int slen(const char *s)                  /* local: this file also has to compile freestanding */
{
    int n = 0;
    if (!s) return 0;
    while (s[n]) n++;
    return n;
}

const char *nav_page_row_help(int page, int row)
{
    const nav_row *rw = row_at(page, row);
    if (!rw || !rw->help) return 0;
    return (slen(rw->help) <= NAV_HELP_CAP) ? rw->help : 0;
}

/* ---- additive helpers ---- */
const nav_page_info *nav_page_get(int page)
{
    return (page >= 0 && page < NPAGES) ? &INFO[page] : 0;
}

int nav_page_row_current(int page, int row)
{
    const nav_row *rw = row_at(page, row);
    return rw ? rw->cur : -1;
}

const char *nav_page_row_current_value(int page, int row)
{
    const nav_row *rw = row_at(page, row);
    return (rw && rw->cur >= 0 && rw->cur < rw->n) ? rw->v[rw->cur] : 0;
}

int nav_page_value_index(int page, int row, const char *value)
{
    const nav_row *rw = row_at(page, row);
    int i;
    if (!rw || !value) return -1;
    for (i = 0; i < rw->n; i++) {
        const char *a = rw->v[i], *b = value;
        while (*a && *a == *b) { a++; b++; }
        if (*a == 0 && *b == 0) return i;
    }
    return -1;
}
