/* nav_pages_v6.c -- content of the NOVA-GX9 navigation menu, as data.
 *
 * navv6 provenance: this file is port/gx9/navv5/nav_pages_v4.c (navv5's page model: navlib's four
 * pages + navv4's Video/Overlays) with navv6's additions.  Every line that was in navv5's model and
 * is not one of the two changes below is byte-identical to it.
 *
 *   CHANGE 1 -- MORE PAGES: 6 pages / 28 rows / 121 values -> 9 pages / 47 rows / 147 values.
 *     page 6 "Looks"      pages.c:269 pg_looks, rows pages.c:154-172
 *     page 7 "Operation"  natmenu_table.inc:749 subtab, rows :661,:663,:666,:667,:669
 *     page 8 "Audio"      natmenu_table.inc:745 subtab, rows :633,:635,:636
 *     plus one row each on Image Quality (:588), Exposure (pages.c:208) and Focus (:649,:650).
 *   CHANGE 2 -- THE LANGUAGE ROW: page 0 row 0 is read-only now.  navv5 offered the 20 upstream
 *     language names (i18n.c:19-24) while the card's NOVALANG.BIN carried one block (Chinese) and
 *     the payload picks the block by `LANG=` in NOVAUI.CFG, never by this row.  Choosing "French"
 *     therefore changed a persisted index and nothing on screen -- the user-reported defect.
 *     navv6 keeps the ONE language the pack can really draw and says so in the help text.
 *
 * DATA ONLY: no firmware call, no camera setting, no payload.  Every string below is a copy of an
 * upstream English string except the Language row's single value ("Chinese", documented in the
 * row's comment); the comment on each table says where it is.  The strings must stay byte-identical
 * to upstream because the language pack translates them by FNV hash (i18n.c:30), so a reworded
 * string silently falls back to English.
 *
 * Sources, all under repo/developer/src/:
 *   pages.c              NOVA's own menu (the page/item tables; the Interface page already runs
 *                        on the GX9, see port/gx9/novanav/ui.c)
 *   menu.c               the renderer (only referenced: help is word-wrapped, menu.c:946)
 *   i18n.c:19-24         the Language row's English names (LANGS[].ename) -- navv5's value list
 *   natmenu_table.inc    generated model of the GX80 v1.2 camera menu: nm_s9_rows[] = English row
 *                        labels of the S9-style tabs, nm_values[] = English value labels
 * per-string file:line is in the comments below and in README.md section 2.
 */
#include "nav_pages_v6.h"

/* A help string longer than NAV_HELP_CAP is treated as "no help".  Default 256 keeps the upstream
 * paragraphs (longest one here is 146 bytes).  Build with -DNAV_HELP_CAP=40 to hold every string of
 * the module inside the 40-byte row budget: the long helps then simply return 0. */
#ifndef NAV_HELP_CAP
#define NAV_HELP_CAP 256
#endif

#define NA(a) ((int)(sizeof (a) / sizeof (a)[0]))

/* ================================================================== value lists */
/* 0: the Interface page (pages.c:226-242).  Page 0 is the page the GX9 already draws. */

/* navv6 CHANGE 2: page 0 row 0 used to cycle through the 20 upstream language names
 * (i18n.c:19-24 LANGS[].ename, navv5's V_LANG).  None of them changed the screen: the payload
 * loads the language block from a:\NOVALANG.BIN (i18n_pack.c: `LANG=xx` in a:\NOVAUI.CFG, else the
 * first block), and this build's pack carries one block, zh.  The row is now a read-only display of
 * that one language, so the value cannot promise a switch the pack cannot perform.
 *
 * "Chinese" is the ONLY string in this file that is not an upstream copy: upstream i18n.c has no
 * English name for the zh block (its LANGS[] stops at Greek), while the port's pack declares
 * @code zh / @name 简体中文 (port/gx9/cjk/lang/zh.txt:13-14).  It is added to the pack catalogue and
 * translated to 简体中文, so the Chinese UI shows the pack's own native name.  Kept to one short
 * word on purpose: the preview card draws a value at F_LG 27 px in a 216 px card. */
static const char *const V_LANG1[] = { "Chinese" };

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

/* ================================================================== navv6 additions */
/* Everything below is new in navv6.  The value lists are copied byte for byte from the cited place;
 * a camera row has no English help text upstream (only a firmware string id), so its help is 0. */

/* natmenu_table.inc:169-170 -- values of item 31 "Vignetting Comp." (M:0x036 Shading Comp.,
 * nm_items:459).  Same two words, same order, as :303-306 below; kept as one list. */
static const char *const V_ONOFF_CO[] = { "ON", "OFF" };

/* natmenu_table.inc:370-371 -- values of item 115 "Q.MENU Settings" (M:0x110 Q.MENU, :543) */
static const char *const V_QMENU[] = { "P", "C" };

/* natmenu_table.inc:353-354 -- values of item 105 "Touch Scroll" (M:0x0fd Touch Scroll, :533) */
static const char *const V_TOUCHSCROLL[] = { "H", "L" };

/* natmenu_table.inc:200-202 -- values of item 48 "Wind Noise Canceller" (M:0x07f, :476) */
static const char *const V_WINDNC[] = { "HIGH", "STANDARD", "OFF" };

/* natmenu_table.inc:108-112 -- values of item 19 "Wind Cut" (M:0x022 Wind Cut, :447) */
static const char *const V_WINDCUT[] = { "AUTO", "HIGH", "STANDARD", "LOW", "OFF" };

/* pages.c:149  static const char *const GRAINS[] -- values of "Grain (photos)" (pages.c:167) */
static const char *const V_GRAINS[] = { "Film default", "Off", "Low", "Standard", "High" };

/* pages.c:150  static const char *const GTYPE[] -- values of "Grain type" (pages.c:168) */
static const char *const V_GTYPE[] = { "Lumix", "Rough" };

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

/* page 0: pages.c:226-242, one-for-one with port/gx9/novanav/ui.c:72-90 for the first four rows.
 * cur = the real defaults of the page model: navv6's Language row is read-only, so its current
 * value is 0 (the only value); the other three keep navv5's defaults (v_style = 0, v_guide = 1,
 * v_accent = 0). */
static const nav_row R_IFACE[] = {
    /* navv6 CHANGE 2 (pages.c:227): READ-ONLY.  The value list holds the one language the card's
     * pack carries; the help says both why and what a real switch would need.  navv5 offered 20
     * names here and none of them reloaded the pack -- see the header comment. */
    { "Language", "Read-only. This build's pack carries Chinese (Simplified) only; another language needs its own NOVALANG.BIN block",
      NA(V_LANG1), 0, V_LANG1 },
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
    /* navv6: natmenu_table.inc:588 row, values :169-170 (same Image Quality sub-tab, :738) */
    { "Vignetting Comp.", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },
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
    /* navv6: NOVA's own Exposure tab row, pages.c:208 (help pages.c:208).  Appended at the end so
     * navv5's row indices 0..3 keep their meaning. */
    { "Exposure comp. in M",
      "Lets the camera's own exposure compensation work in M (useful with Auto ISO)",
      NA(V_ONOFF2), 0, V_ONOFF2 },
};

/* page 3 */
static const nav_row R_FOCUS[] = {
    { "Focus Mode", 0, NA(V_FOCUSMODE), 0, V_FOCUSMODE },          /* natmenu_table.inc:594 */
    { "AF/AE Lock", 0, NA(V_AFELOCK), 0, V_AFELOCK },              /* natmenu_table.inc:648 */
    { "Focus/Shutter Priority", 0, NA(V_FSPRIO), 0, V_FSPRIO },    /* natmenu_table.inc:647 */
    { "Pinpoint AF Setting", 0, NA(V_PINPOINT), 0, V_PINPOINT },   /* natmenu_table.inc:654 */
    /* navv6: the two rows that follow AF/AE Lock in the camera's Focus/Shutter sub-tab
     * (natmenu_table.inc:748); values :305-306 (item 83) and :303-304 (item 82). */
    { "AF/AE Lock Hold", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },      /* :649 */
    { "AF+MF", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },                /* :650 */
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

/* ================================================================== navv6 pages 6-8 */
/* The three new pages are upstream tabs/sub-tabs, not invented groupings:
 *   Looks      pages.c:269  pg_looks = {"Looks", ...}      rows it_looks[]  pages.c:152-173
 *   Operation  natmenu_table.inc:749 subtab "Operation"  rows 83..89 of nm_s9_rows[]
 *   Audio      natmenu_table.inc:745 subtab "Audio"      rows 55..58 of nm_s9_rows[]
 * A camera page title/row is the exact English string of natmenu_table.inc (the generated model of
 * the GX80 v1.2 menu), so the pack translates it by the same FNV hash as everything else. */

/* page 6: NOVA's Looks tab (pages.c:269), rows in upstream order, helps from the same lines. */
static const nav_row R_LOOKS[] = {
    /* pages.c:154 (IT_TOGGLE; values pages.c:221) */
    { "Cinelike D / V in Photo Style",
      "The firmware's hidden styles 8 and 9 in the camera's own menu",
      NA(V_ONOFF2), 0, V_ONOFF2 },
    /* pages.c:155 (IT_TOGGLE; values pages.c:221) */
    { "L.Monochrome D in Photo Style",
      "The camera's L.Monochrome gets Panasonic's L.Monochrome D curve; its name stays L.Monochrome",
      NA(V_ONOFF2), 0, V_ONOFF2 },
    /* pages.c:167 (IT_CHOICE; values pages.c:149 GRAINS) */
    { "Grain (photos)",
      "JPEG photos only (RAW untouched), through the camera's Rough Monochrome grain stage; type Lumix replaces its output by NOVA's Lumix grain. Try single shots first: long bursts may drop it; Exif may say Rough Monochrome",
      NA(V_GRAINS), 0, V_GRAINS },
    /* pages.c:168 (IT_CHOICE; values pages.c:150 GTYPE) */
    { "Grain type",
      "Lumix: Panasonic's Grain Effect computed by NOVA (fine, mid-tone grain, luma only), adds ~0.7-1.1 s per JPEG (estimate). Bursts and shots under 1.5 s apart get Rough instead. Not yet tried on the camera",
      NA(V_GTYPE), 0, V_GTYPE },
    /* pages.c:161 (IT_TOGGLE; values pages.c:221) */
    { "Film WB",
      "Apply each film's characteristic white balance shift (warmth / tint) before the LUT so Auto WB does not cancel it",
      NA(V_ONOFF2), 0, V_ONOFF2 },
    /* pages.c:171 (IT_TOGGLE; values pages.c:221) */
    { "Look colour",
      "Also apply the look's colour response, not only its tone",
      NA(V_ONOFF2), 0, V_ONOFF2 },
    /* pages.c:172 (IT_TOGGLE; values pages.c:221) */
    { "Apply instantly",
      "Write tone and saturation into every frame (image-engine hook)",
      NA(V_ONOFF2), 0, V_ONOFF2 },
};

/* page 7: the camera's Custom > Operation sub-tab (natmenu_table.inc:749, rows 83..89).  Five of
 * its seven rows have a plain 2-value list; Touch Settings (:662) and Fn Button Set (:664) open a
 * native screen and have no list, so they are not representable here. */
static const nav_row R_OPERATION[] = {
    { "Q.MENU Settings", 0, NA(V_QMENU), 0, V_QMENU },                 /* :661; values :370-371 */
    { "Touch Scroll", 0, NA(V_TOUCHSCROLL), 0, V_TOUCHSCROLL },        /* :663; values :353-354 */
    { "Video Button", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },              /* :666; values :345-346 */
    { "Menu Guide", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },                /* :667; values :366-367 */
    { "Constant Preview", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },          /* :669; values :355-356 */
};

/* page 8: the camera's Video > Audio sub-tab (natmenu_table.inc:745, rows 55..58).  "Sound Rec
 * Level Adj." (:634) has 19 values, over this menu's 6-value row budget, so it is left out. */
static const nav_row R_AUDIO[] = {
    { "Sound Rec Level Disp.", 0, NA(V_ONOFF_CO), 0, V_ONOFF_CO },     /* :633; values :121-122 */
    { "Wind Noise Canceller", 0, NA(V_WINDNC), 0, V_WINDNC },          /* :635; values :200-202 */
    { "Wind Cut", 0, NA(V_WINDCUT), 0, V_WINDCUT },                    /* :636; values :108-112 */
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
    /* navv6: pages.c:269  pg_looks = {"Looks", ...} */
    { "Looks", NA(R_LOOKS), R_LOOKS },
    /* navv6: natmenu_table.inc:749 subtab "Operation" (camera Custom tab) */
    { "Operation", NA(R_OPERATION), R_OPERATION },
    /* navv6: natmenu_table.inc:745 subtab "Audio" (camera Video tab) */
    { "Audio", NA(R_AUDIO), R_AUDIO },
};

/* same order as PAGES[]; test_nav_pages.c checks that rows match */
static const nav_page_info INFO[] = {
    { "Interface", 4 }, { "Image Quality", 6 }, { "Exposure", 5 }, { "Focus", 6 },
    { "Video", 8 }, { "Overlays", 3 }, { "Looks", 7 }, { "Operation", 5 }, { "Audio", 3 },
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
