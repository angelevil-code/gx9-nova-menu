/* nav_pages_v8.c -- content of the NOVA-GX9 navigation menu, as data.
 *
 * navv8 provenance: port/gx9/navv6/nav_pages_v6.c plus the six user-visible UX fixes of
 * reports/ux-review-2026-12-09.md.  The page/row/value shape is navv6's, unchanged: 9 pages,
 * 47 rows, 147 values.  What changed is what the rows SAY:
 *
 *   H1  pages 1..8 are DISPLAY ONLY, and now the UI says so: every row of those pages carries a
 *       " *" preview mark on screen and a one-line help that says "Preview only: does not change
 *       the camera".  Page 0 keeps no mark -- its three record-only rows still persist a number in
 *       a:\\NOVAUI.CFG, which is a real effect, and its Accent colour row really recolours the page.
 *       The test derives the expected set from the code, not from this comment: nav_confirm_edit()
 *       commits only for page 0.
 *   H5  the long upstream feature paragraphs (Texture, Grain type, ...) are GONE from the preview
 *       rows.  They described what upstream NOVA does and sent the reviewer off to shoot a
 *       comparison of a feature this build does not run -- a true-upstream/false-here help text is
 *       the same defect as a false value.  A preview row now says only what it does.
 *   M6  "Off" (7 value lists) became "OFF", the spelling the pack already translates: navv5/6 drew
 *       "长曝光降噪 = 开" next to "质感 = Off" on one page because "OFF" had a zh entry and "Off"
 *       did not.  Same value count, same meaning, one spelling.
 *   L4  the third accent ("Teal") had no zh entry while the unused "Amber" did; the translation is
 *       added in lang_zh_v8.txt (the pack is rebuilt for this payload anyway).
 *
 * navv6 provenance (kept: still the baseline this file grew from): this file is
 * port/gx9/navv5/nav_pages_v4.c (navv5's page model: navlib's four pages + navv4's Video/Overlays)
 * with navv6's additions.  Every line that was in navv5's model and is not one of the two changes
 * below is byte-identical to it.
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
#include "nav_pages_v8.h"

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
static const char *const V_TEXTURE[] = { "OFF", "Low", "Standard", "High" };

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
static const char *const V_GATE[] = { "OFF", "4:3 24p" };

/* pages.c:179  static const char *const C24[] -- values of "4K 24p" (pages.c:190) */
static const char *const V_C24[] = { "OFF", "24.00p (crop)", "23.98p full width", "24.00p full width" };

/* 5: Overlays -- pages.c:273  static const page pg_over = {"Overlays", ...}; rows it_over[] at
 * pages.c:201-204.  Again the three value arrays are pages.c's own. */

/* pages.c:198  static const char *const GUIDES[] -- values of "Frame guide" (pages.c:202) */
static const char *const V_GUIDES[] = {
    "OFF", "2.39:1", "2:1", "1.85:1", "16:9", "4:3", "1:1", "4:5", "9:16"
};

/* pages.c:199  static const char *const DIM[] -- values of "Outside the frame" (pages.c:203) */
static const char *const V_DIM[] = { "OFF", "20%", "40%", "60%", "80%", "Black" };

/* pages.c:200  static const char *const SAFE[] -- values of "Safe area" (pages.c:204) */
static const char *const V_SAFE[] = { "OFF", "90% (action)", "80% (title)" };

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
static const char *const V_GRAINS[] = { "Film default", "OFF", "Low", "Standard", "High" };

/* pages.c:150  static const char *const GTYPE[] -- values of "Grain type" (pages.c:168) */
static const char *const V_GTYPE[] = { "Lumix", "Rough" };

/* ================================================================== rows */
/* label = nm_s9_rows[] English label (or the pages.c item label); help = what the row does HERE.
 *
 * navv6 copied upstream's help field verbatim (0 where upstream has none).  navv8 does not: every
 * row of a display-only page carries HELP_PREVIEW, because the upstream paragraphs describe a
 * feature this build does not run.  Page 0 keeps its three upstream helps untouched -- it is not a
 * preview page (see the `preview` field of nav_page_t). */
typedef struct {
    const char *label;
    const char *help;
    int n;              /* values */
    int cur;            /* index into v[] the row shows now */
    const char *const *v;
} nav_row;

/* navv8 H1/H5 -- the one help line a DISPLAY-ONLY row carries.
 *
 * WHY THIS STRING AND NOT THE UPSTREAM PARAGRAPH.  reports/ux-review-2026-12-09.md H5: the Texture
 * row's help ("less noise reduction, more detail ... judge it on the file") is true of upstream NOVA
 * and false here -- selecting Off/Low/Standard/High only writes this menu's .bss, so the reviewer
 * who follows that advice shoots a comparison and finds nothing.  A help text that is true upstream
 * and false in this build is the same defect as a value that is not the camera's.  So a preview row
 * says only what it does.
 *
 * WHY SO SHORT.  ui.c preview() draws the help at F_SM inside PV_W-28 = 188 px, and for a 2-value
 * row the available height is (PV_Y+PV_H-34-hy)/22 = 2 lines, i.e. roughly 44 characters before
 * wrap_c()'s last line is cut.  The review measured the old paragraph being cut to
 * "…more detail, s"; this string fits two lines whole.  Keep it under ~44 characters.
 *
 * WHY IT MUST CONTAIN "Preview only".  The phrase is the contract: test_navv8_ux.py asserts it for
 * every row of pages 1..8 and asserts it is ABSENT for page 0, and the Chinese pack translates this
 * exact English key (FNV-1a) to a line containing 仅预览. */
#define HELP_PREVIEW "Preview only: does not change the camera"

/* page 0: pages.c:226-242, one-for-one with port/gx9/novanav/ui.c:72-90 for the first four rows.
 * cur = the real defaults of the page model: navv8's Language row is still read-only, so its current
 * value is 0 (the only value); the other three keep navv6's defaults (v_style = 0, v_guide = 1,
 * v_accent = 0).
 *
 * PAGE 0 CARRIES NO PREVIEW MARK (navv8 H1, and the product decision behind it).  Three of its four
 * rows persist a number in a:\\NOVAUI.CFG on confirm -- a real, if modest, effect -- and the fourth
 * (Accent colour) recolours the page immediately.  Marking them "preview only" would be a NEW lie in
 * the opposite direction, so they keep the help text navv6 shipped. */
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
 * every row: the camera keeps the real value, this model does not read it yet.
 *
 * navv8: `cur = 0` is exactly why every row here is a preview.  navv6 showed "4:3" / "FINE" as if it
 * were the camera's current setting; it is the first entry of a list the model never reads from the
 * camera.  The mark says so on screen instead of leaving it to a reviewer to notice. */
static const nav_row R_IQ[] = {
    { "Aspect Ratio", HELP_PREVIEW, NA(V_ASPECT), 0, V_ASPECT },      /* natmenu_table.inc:580 */
    { "Picture Quality", HELP_PREVIEW, NA(V_QUALITY), 0, V_QUALITY }, /* natmenu_table.inc:581 */
    { "i.Dynamic Range", HELP_PREVIEW, NA(V_IDYN), 0, V_IDYN },       /* natmenu_table.inc:585 */
    { "Long Shtr NR", HELP_PREVIEW, NA(V_LSNR), 0, V_LSNR },          /* natmenu_table.inc:587 */
    /* navv6: natmenu_table.inc:588 row, values :169-170 (same Image Quality sub-tab, :738) */
    { "Vignetting Comp.", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },
    /* navv6 kept pages.c:169's paragraph here (review H5).  It is the one help of pages 1..5 that
     * told the operator to check the result on the file -- advice this build cannot honour. */
    { "Texture (video / live)", HELP_PREVIEW, NA(V_TEXTURE), 0, V_TEXTURE },
};

/* page 2 */
static const nav_row R_EXPO[] = {
    { "Exposure Mode", HELP_PREVIEW, NA(V_EXPMODE), 0, V_EXPMODE },     /* natmenu_table.inc:616 */
    { "Metering Mode", HELP_PREVIEW, NA(V_METERING), 0, V_METERING },   /* natmenu_table.inc:579 */
    { "Shutter Type", HELP_PREVIEW, NA(V_SHUTTER), 0, V_SHUTTER },      /* natmenu_table.inc:602 */
    { "Bracketing", HELP_PREVIEW, NA(V_BRACKET), 0, V_BRACKET },        /* natmenu_table.inc:600 */
    /* navv6: NOVA's own Exposure tab row, pages.c:208 (help pages.c:208).  Appended at the end so
     * navv5's row indices 0..3 keep their meaning. */
    { "Exposure comp. in M", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },
};

/* page 3 */
static const nav_row R_FOCUS[] = {
    { "Focus Mode", HELP_PREVIEW, NA(V_FOCUSMODE), 0, V_FOCUSMODE },       /* natmenu_table.inc:594 */
    { "AF/AE Lock", HELP_PREVIEW, NA(V_AFELOCK), 0, V_AFELOCK },           /* natmenu_table.inc:648 */
    { "Focus/Shutter Priority", HELP_PREVIEW, NA(V_FSPRIO), 0, V_FSPRIO }, /* natmenu_table.inc:647 */
    { "Pinpoint AF Setting", HELP_PREVIEW, NA(V_PINPOINT), 0, V_PINPOINT },/* natmenu_table.inc:654 */
    /* navv6: the two rows that follow AF/AE Lock in the camera's Focus/Shutter sub-tab
     * (natmenu_table.inc:748); values :305-306 (item 83) and :303-304 (item 82). */
    { "AF/AE Lock Hold", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },    /* :649 */
    { "AF+MF", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },              /* :650 */
};

/* page 4: NOVA's Video tab (pages.c:270), rows in upstream order.  Touches no camera state: this
 * model is the menu, not the feature -- selecting a value only changes what the row shows until a
 * camera-state writer is wired (same rule as pages 1..3). */
static const nav_row R_VIDEO[] = {
    { "Remove 29:59 limit", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },      /* pages.c:186 */
    { "Hidden quality", HELP_PREVIEW, NA(V_VQN), 0, V_VQN },                /* pages.c:187 */
    { "4K bitrate (experimental)", HELP_PREVIEW, NA(V_BR4K), 0, V_BR4K },   /* pages.c:188 */
    { "Open gate", HELP_PREVIEW, NA(V_GATE), 0, V_GATE },                   /* pages.c:189 */
    { "4K 24p", HELP_PREVIEW, NA(V_C24), 0, V_C24 },                        /* pages.c:190 */
    { "Ultraviolet", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },             /* pages.c:191 */
    { "Synchro Scan", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },            /* pages.c:193 */
    { "Auto level control off", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },  /* pages.c:196 */
};

/* page 5: NOVA's Overlays tab (pages.c:273), rows in upstream order. */
static const nav_row R_OVER[] = {
    { "Frame guide", HELP_PREVIEW, NA(V_GUIDES), 0, V_GUIDES },             /* pages.c:202 */
    { "Outside the frame", HELP_PREVIEW, NA(V_DIM), 0, V_DIM },             /* pages.c:203 */
    { "Safe area", HELP_PREVIEW, NA(V_SAFE), 0, V_SAFE },                   /* pages.c:204 */
};

/* ================================================================== navv6 pages 6-8 */
/* The three new pages are upstream tabs/sub-tabs, not invented groupings:
 *   Looks      pages.c:269  pg_looks = {"Looks", ...}      rows it_looks[]  pages.c:152-173
 *   Operation  natmenu_table.inc:749 subtab "Operation"  rows 83..89 of nm_s9_rows[]
 *   Audio      natmenu_table.inc:745 subtab "Audio"      rows 55..58 of nm_s9_rows[]
 * A camera page title/row is the exact English string of natmenu_table.inc (the generated model of
 * the GX80 v1.2 menu), so the pack translates it by the same FNV hash as everything else.
 *
 * navv8 judged these three by BEHAVIOUR, not by origin: their rows are NOVA features (grain, LUTs,
 * film WB) which this payload has no writer for -- a confirm lands in ui.c's .bss and is gone after
 * the hold.  That is the same "display only" as pages 1..5, so they carry the same mark and the same
 * help.  (The review's H1 suggested exactly this check: "if 6-8 are display-only too, mark them"). */
/* navv13: the Looks page is now the LUT page.  Three rows:
 *   LUT On/Off      real: lut3d_menu_apply() writes flags 0x07/mode 7 (On) or flags 0/mode 0 (Off)
 *                   into the live 3D-LUT section; with LUTHOOK=1 the hook keeps it applied.
 *   LUT select      real: built-in identity table vs a:\NOVALUT.BIN (32 B header + 729 packed nodes)
 *   LUT strength    PREVIEW only (marked " *"): the engine has no strength knob yet.
 * The strings are new product strings, not upstream copies, so a zh pack without them falls back to
 * English (the build keeps navv10/11/12's pack byte-identical). */
static const char *const V_LUT_ONOFF[] = { "OFF", "ON" };
static const char *const V_LUT_SEL[] = { "Identity", "Card file" };
/* navv21: FIVE rungs, ascending, because the row is now a real control (README says why the
 * upstream 0..100 continuous parameter was cut down to these five). */
static const char *const V_LUT_STR[] = { "0%", "25%", "50%", "75%", "100%" };
/* navv32: the eight LUT slots.  The value is the slot NUMBER (the same number the CFG key and the
 * log use), spelled "Slot n" so the preview card cannot be mistaken for a strength percentage. */
static const char *const V_LUT_SLOT[] = { "Slot 0", "Slot 1", "Slot 2", "Slot 3",
                                          "Slot 4", "Slot 5", "Slot 6", "Slot 7" };
/* navv21: 1 = the strength row has a real effect (LUTHOOK=1 and LUTPROBE=0).  navanav latches it
 * from the card config before the page is built; the default (0) keeps the row a preview, which is
 * the safe answer for a build that never calls the setter.  navv32 reuses the same latch for the
 * slot row: with no engine there is nothing a switch could change on screen. */
static int g_lut_str_live;

/* page 6: Looks -- navv13 replaces navv6's seven display-only rows with the real LUT controls;
 * navv32 appends the multi-LUT slot row. */
static const nav_row R_LOOKS[] = {
    { "LUT On/Off",   0, NA(V_LUT_ONOFF), 0, V_LUT_ONOFF },
    { "LUT select",   0, NA(V_LUT_SEL),   0, V_LUT_SEL },
    { "LUT strength", HELP_PREVIEW, NA(V_LUT_STR), 4, V_LUT_STR },   /* navv21: real when live */
    { "LUT slot",     0, NA(V_LUT_SLOT), 0, V_LUT_SLOT },            /* navv32 */
};

/* page 7: the camera's Custom > Operation sub-tab (natmenu_table.inc:749, rows 83..89).  Five of
 * its seven rows have a plain 2-value list; Touch Settings (:662) and Fn Button Set (:664) open a
 * native screen and have no list, so they are not representable here. */
static const nav_row R_OPERATION[] = {
    { "Q.MENU Settings", HELP_PREVIEW, NA(V_QMENU), 0, V_QMENU },              /* :661; values :370-371 */
    { "Touch Scroll", HELP_PREVIEW, NA(V_TOUCHSCROLL), 0, V_TOUCHSCROLL },     /* :663; values :353-354 */
    { "Video Button", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },           /* :666; values :345-346 */
    { "Menu Guide", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },             /* :667; values :366-367 */
    { "Constant Preview", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },       /* :669; values :355-356 */
};

/* page 8: the camera's Video > Audio sub-tab (natmenu_table.inc:745, rows 55..58).  "Sound Rec
 * Level Adj." (:634) has 19 values, over this menu's 6-value row budget, so it is left out. */
static const nav_row R_AUDIO[] = {
    { "Sound Rec Level Disp.", HELP_PREVIEW, NA(V_ONOFF_CO), 0, V_ONOFF_CO },  /* :633; values :121-122 */
    { "Wind Noise Canceller", HELP_PREVIEW, NA(V_WINDNC), 0, V_WINDNC },       /* :635; values :200-202 */
    { "Wind Cut", HELP_PREVIEW, NA(V_WINDCUT), 0, V_WINDCUT },                 /* :636; values :108-112 */
};

/* ================================================================== pages */
/* navv8: `preview` (the fourth field) is the fact the UI now states on screen.
 *
 *   0  a confirmed value leaves this menu (nav_store_commit -> a:\\NOVAUI.CFG) or changes a pixel
 *      immediately (the Accent colour row).  Only page 0 qualifies.
 *   1  DISPLAY ONLY.  navanav.c nav_confirm_edit() calls nav_store_commit() only when
 *      ui_page_index() == 0, and nothing on pages 1..8 has a camera-state writer at all: the value
 *      lives in ui.c's ui_val_other[][] .bss and is gone when the hold ends.
 *
 * It is a PAGE-level flag because the behaviour is page-level: the one gate in nav_confirm_edit()
 * is the page index.  nav_page_row_preview() is the per-row accessor, so a future mixed page costs
 * one function change, not eight table edits. */
typedef struct { const char *title; int n; const nav_row *rows; int preview; } nav_page_t;

static const nav_page_t PAGES[] = {
    /* pages.c:274  pg_disp = {"Interface", ...} -- the only page whose confirms reach the card */
    { "Interface", NA(R_IFACE), R_IFACE, 0 },
    /* natmenu_table.inc:738 {"Image Quality", 0, 16}: the camera's Photo > Image Quality sub-tab */
    { "Image Quality", NA(R_IQ), R_IQ, 1 },
    /* pages.c:271  pg_expo = {"Exposure", ...} */
    { "Exposure", NA(R_EXPO), R_EXPO, 1 },
    /* pages.c:272  pg_focus = {"Focus", ...} */
    { "Focus", NA(R_FOCUS), R_FOCUS, 1 },
    /* navv4: pages.c:270  pg_video = {"Video", ...} */
    { "Video", NA(R_VIDEO), R_VIDEO, 1 },
    /* navv4: pages.c:273  pg_over = {"Overlays", ...} */
    { "Overlays", NA(R_OVER), R_OVER, 1 },
    /* navv13: Looks is the LUT page: rows 0/1 have a real effect, row 2 is a preview. */
    { "Looks", NA(R_LOOKS), R_LOOKS, 0 },
    /* navv6: natmenu_table.inc:749 subtab "Operation" (camera Custom tab) */
    { "Operation", NA(R_OPERATION), R_OPERATION, 1 },
    /* navv6: natmenu_table.inc:745 subtab "Audio" (camera Video tab) */
    { "Audio", NA(R_AUDIO), R_AUDIO, 1 },
};

/* same order as PAGES[]; test_nav_pages.c checks that rows match */
static const nav_page_info INFO[] = {
    { "Interface", 4 }, { "Image Quality", 6 }, { "Exposure", 5 }, { "Focus", 6 },
    { "Video", 8 }, { "Overlays", 3 }, { "Looks", 4 }, { "Operation", 5 }, { "Audio", 3 },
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

/* navv8 H1: is this row a display-only preview?  1 = yes (the row is drawn with the " *" mark and
 * carries HELP_PREVIEW), 0 = the row has a real effect (only page 0's four settings), 0 also for an
 * out-of-range index so a caller bug reads as "no claim" rather than "preview". */
/* navv21: latch the strength row's liveness from the card config (navanav calls it once, after
 * cfg_load()).  Kept out of nav_page_row_preview() so the accessor stays a pure query. */
void nav_page_set_lut_live(int live)
{
    g_lut_str_live = live ? 1 : 0;
}

int nav_page_row_preview(int page, int row)
{
    const nav_page_t *pg = page_at(page);
    if (!pg || row < 0 || row >= pg->n) return 0;
    /* navv13: the Looks page is mixed -- LUT On/Off and LUT select are real, LUT strength was the
     * one preview row.  navv21 makes row 2 real too, but ONLY when the engine may write the section
     * (LUTHOOK=1 and LUTPROBE=0): LUTHOOK=0 cannot keep a table applied and LUTPROBE=1 must not
     * write one, so both keep the " *".  One exception, in one place.  navv32's slot row is judged
     * by the same fact: without an engine a slot switch changes no pixel. */
    if (page == 6) return (row == 2 || row == 3) ? (g_lut_str_live ? 0 : 1) : 0;
    return pg->preview;
}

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
