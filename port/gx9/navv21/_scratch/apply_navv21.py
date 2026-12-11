#!/usr/bin/env python3
"""apply_navv21.py -- turn a fresh copy of port/gx9/navv20/ into port/gx9/navv21/'s sources.

WHY THIS EXISTS
  navv21 = navv20 + LUT strength.  The navv20 directory is owned by the navv20 task and may be
  re-synced (it was still being written when navv21 started), so every navv21 edit is expressed
  here as an anchored replacement and applied in one command:

      python port/gx9/navv21/_scratch/apply_navv21.py

  It is idempotent-by-refusal: if an anchor is missing or an edit is already applied it says which
  one, so a re-sync cannot silently produce a half-patched tree.  The result is plain readable
  source -- this script is a build-time helper, not part of the payload.

WHAT IT CHANGES (and nothing else)
  lut_hook.h    the strength API + two WHY codes
  lut_hook.c    the PURE card table is kept, the EFFECTIVE table is g_lut3d_pack[1]; parse_card,
                lut3d_init (card rung), lut3d_strength_set() and the getters
  nav_pages_v8.c/.h   five strength rungs; row 2 is "real" only when the engine may write
  navanav.c     the row's commit (reuse lut3d_menu_apply -- no new hook), the card save, the boot
                sync and five log fields
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = HERE.parent if HERE.name == "_scratch" else HERE

EDITS = []


def edit(path: str, old: str, new: str, label: str):
    EDITS.append((path, old, new, label))


# =============================================================================== lut_hook.h
edit("lut_hook.h",
     """#define LUT_WHY_SITE2       0x6Bu    /* the second (fixed-image) apply site is not what we analysed */""",
     """#define LUT_WHY_SITE2       0x6Bu    /* the second (fixed-image) apply site is not what we analysed */
#define LUT_WHY_RUNG        0x6Cu    /* navv21: a strength rung outside 0..4                        */""",
     "lut_hook.h: the rung error code")

edit("lut_hook.h",
     """void lut3d_menu_state(u32 *on, u32 *sel);""",
     """void lut3d_menu_state(u32 *on, u32 *sel);

/* ---- navv21: LUT STRENGTH --------------------------------------------------------------------
 * The GX9 firmware has no strength field (reports/upstream-port-2026-12-11.md 1.4/3: the whole
 * reason navv13 could only print " *").  A rung is therefore a TABLE, not a setting: the mix is
 * computed with upstream NOVA's own arithmetic (lut9.c = repo/developer/src/lutc.c, byte-exact) and
 * packed with the same lut3d_pack() the card table uses.  The result lands in g_lut3d_pack[1] --
 * the slot the relay and lut3d_menu_apply() already read -- so a strength change then uses the
 * EXISTING write path; no new hook, no new firmware address.
 *
 *   0..3 -> identity + (rung/4) x (card - identity)     (lut9_strength, 0/25/50/75 %)
 *   4    -> the card table itself, byte for byte        (100 %, exactly what navv20 writes)
 *
 * The default is rung 4, so a card that never stored a rung behaves like navv20.  The rung is read
 * from a:\\NOVAUI.CFG at lut3d_init() (lut_cfg.c) and written back by the menu. */
u32  lut3d_strength(void);             /* the rung in force, 0..4                              */
u32  lut3d_strength_pct(void);         /* ... in lutc.c's units, 0/25/50/75/100                */
u32  lut3d_strength_src(void);         /* 0 = built-in default (100%), 1 = read from the card   */
u32  lut3d_strength_sets(void);        /* how many times set() rebuilt the table               */
/* Rebuild the effective table for `rung` and return LUT_OK.  LUT_WHY_RUNG (outside 0..4),
 * LUT_WHY_NOCARD (no usable a:\\NOVALUT.BIN), LUT_WHY_INIT.  Does NOT write a section: the caller
 * uses lut3d_menu_apply() for that, exactly like the two rows above it. */
u32  lut3d_strength_set(u32 rung);
/* The table lut3d_menu_apply(sel) would write: sel 0 = identity, sel 1 = card at the current rung.
 * Exposed so the suite can judge the bytes without a firmware apply. */
const u16 *lut3d_pack_table(u32 sel);""",
     "lut_hook.h: the strength API")

# =============================================================================== lut_hook.c
edit("lut_hook.c",
     """static u8  g_id_lut[LUT3D_NODES * 3];
static u8  g_file[LUT_FILE_LEN];""",
     """static u8  g_id_lut[LUT3D_NODES * 3];
static u8  g_file[LUT_FILE_LEN];

/* navv21: the strength rung.  g_lut3d_card_pack is the PURE card table (a:\\NOVALUT.BIN, hardware
 * order); g_lut3d_pack[1] is the EFFECTIVE table for the rung in force and is what the relay and
 * lut3d_menu_apply() read, so nothing below the menu has to know strength exists. */
static u16 g_lut3d_card_pack[LUT3D_PACKED_U16];
static u32 g_lut3d_card_serial;
static u8  g_lut3d_str = LUT_STR_DEFAULT;      /* rung; 4 = 100% = navv20's behaviour by default */
static u8  g_lut3d_str_src;                    /* 0 = default, 1 = read from a:\\NOVAUI.CFG      */
static u32 g_lut3d_str_sets;                   /* how many times set() rebuilt the table         */""",
     "lut_hook.c: the strength state")

edit("lut_hook.c",
     """static u32 parse_card(void)""",
     """/* navv21: rebuild the effective card table for the rung in force.  Called once after parse_card()
 * and on every strength change; it never touches a section. */
static void lut3d_str_refresh(void)
{
    if (!g_lut3d_card_ok) return;
    lut_str_build(g_lut3d_card_pack, (u32)g_lut3d_str, g_lut3d_card_serial,
                  g_lut3d_pack[1], &g_lut3d_serial[1]);
}

static u32 parse_card(void)""",
     "lut_hook.c: lut3d_str_refresh")

edit("lut_hook.c",
     """    for (i = 0; i < LUT3D_PACKED_U16; i++)
        g_lut3d_pack[1][i] = ro_u16(g_file + LUT_FILE_HDR + 2u * i);
    if (!lut3d_packed_valid(g_lut3d_pack[1])) return LUT_WHY_TABLE;
    g_lut3d_serial[1] = ro_u32(g_file + 24);
    return LUT_OK;""",
     """    for (i = 0; i < LUT3D_PACKED_U16; i++)
        g_lut3d_card_pack[i] = ro_u16(g_file + LUT_FILE_HDR + 2u * i);
    if (!lut3d_packed_valid(g_lut3d_card_pack)) return LUT_WHY_TABLE;
    g_lut3d_card_serial = ro_u32(g_file + 24);
    return LUT_OK;""",
     "lut_hook.c: parse_card keeps the PURE card table")

edit("lut_hook.c",
     """    g_lut3d_card_why = (u8)parse_card();
    g_lut3d_card_ok = (g_lut3d_card_why == LUT_OK) ? 1u : 0u;
    capture_orig();
    g_lut3d_ready = 1u;""",
     """    g_lut3d_card_why = (u8)parse_card();
    g_lut3d_card_ok = (g_lut3d_card_why == LUT_OK) ? 1u : 0u;
    g_lut3d_str = LUT_STR_DEFAULT;
    g_lut3d_str_src = 0u;
    /* navv21: the rung the operator left on the card.  Read only here (i.e. only when a LUT switch
     * asked for this module), so LUTHOOK=0 LUTPROBE=0 still opens no file at all. */
    {
        int r = lut_cfg_read_rung();
        if (r >= 0 && (u32)r < LUT_STR_STEPS) { g_lut3d_str = (u8)r; g_lut3d_str_src = 1u; }
    }
    lut3d_str_refresh();
    capture_orig();
    g_lut3d_ready = 1u;""",
     "lut_hook.c: lut3d_init reads the rung and prepares the table")

edit("lut_hook.c",
     """void lut3d_menu_state(u32 *on, u32 *sel) { *on = g_lut3d_on; *sel = g_lut3d_sel; }""",
     """void lut3d_menu_state(u32 *on, u32 *sel) { *on = g_lut3d_on; *sel = g_lut3d_sel; }

/* --------------------------------------------------------------------------- navv21: strength */
u32 lut3d_strength(void) { return (u32)g_lut3d_str; }
u32 lut3d_strength_pct(void) { return lut_str_pct((u32)g_lut3d_str); }
u32 lut3d_strength_src(void) { return (u32)g_lut3d_str_src; }
u32 lut3d_strength_sets(void) { return g_lut3d_str_sets; }

u32 lut3d_strength_set(u32 rung)
{
    if (!g_lut3d_ready) lut3d_init();
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    if (!lut_str_valid(rung)) return LUT_WHY_RUNG;
    if (!g_lut3d_card_ok) return LUT_WHY_NOCARD;       /* no card table: nothing to mix          */
    g_lut3d_str = (u8)rung;
    lut3d_str_refresh();
    g_lut3d_str_sets++;
    return LUT_OK;
}

const u16 *lut3d_pack_table(u32 sel)
{
    if (!g_lut3d_ready) lut3d_init();
    return g_lut3d_pack[sel ? 1u : 0u];
}""",
     "lut_hook.c: the strength entry points")

edit("lut_hook.c",
     """#include "lut_hook.h"
#include "lut3d_lite.h"
#include "smp_sync.h\"""",
     """#include "lut_hook.h"
#include "lut3d_lite.h"
#include "smp_sync.h"
#include "lut9.h"          /* navv21: upstream lutc.c arithmetic (byte-exact port)              */
#include "lut_str.h"       /* navv21: rung -> packed table (the mix rule)                        */
#include "lut_cfg.h"       /* navv21: the rung on the card (a:\\NOVAUI.CFG)                     */""",
     "lut_hook.c: includes")

# =============================================================================== nav_pages_v8.c
edit("nav_pages_v8.c",
     """static const char *const V_LUT_STR[] = { "100%", "75%", "50%", "25%" };""",
     """/* navv21: FIVE rungs, ascending, because the row is now a real control (README says why the
 * upstream 0..100 continuous parameter was cut down to these five). */
static const char *const V_LUT_STR[] = { "0%", "25%", "50%", "75%", "100%" };
/* navv21: 1 = the strength row has a real effect (LUTHOOK=1 and LUTPROBE=0).  navanav latches it
 * from the card config before the page is built; the default (0) keeps the row a preview, which is
 * the safe answer for a build that never calls the setter. */
static int g_lut_str_live;""",
     "nav_pages_v8.c: five rungs + the live flag")

edit("nav_pages_v8.c",
     """    { "LUT strength", HELP_PREVIEW, NA(V_LUT_STR), 0, V_LUT_STR },   /* marked " *" on screen */""",
     """    { "LUT strength", HELP_PREVIEW, NA(V_LUT_STR), 4, V_LUT_STR },   /* navv21: real when live */""",
     "nav_pages_v8.c: row 2 default is 100%")

edit("nav_pages_v8.c",
     """    /* navv13: the Looks page is mixed -- LUT On/Off and LUT select are real, LUT strength is the
     * one preview row (the engine has no strength knob yet).  One exception, in one place. */
    if (page == 6) return (row == 2) ? 1 : 0;""",
     """    /* navv13: the Looks page is mixed -- LUT On/Off and LUT select are real, LUT strength was the
     * one preview row.  navv21 makes row 2 real too, but ONLY when the engine may write the section
     * (LUTHOOK=1 and LUTPROBE=0): LUTHOOK=0 cannot keep a table applied and LUTPROBE=1 must not
     * write one, so both keep the " *".  One exception, in one place. */
    if (page == 6) return (row == 2) ? (g_lut_str_live ? 0 : 1) : 0;""",
     "nav_pages_v8.c: preview accessor follows the live flag")

edit("nav_pages_v8.c",
     """int nav_page_row_preview(int page, int row)""",
     """/* navv21: latch the strength row's liveness from the card config (navanav calls it once, after
 * cfg_load()).  Kept out of nav_page_row_preview() so the accessor stays a pure query. */
void nav_page_set_lut_live(int live)
{
    g_lut_str_live = live ? 1 : 0;
}

int nav_page_row_preview(int page, int row)""",
     "nav_pages_v8.c: the setter")

edit("nav_pages_v8.h",
     """int nav_page_row_preview(int page, int row);""",
     """int nav_page_row_preview(int page, int row);
/* navv21: 1 = the Looks page's "LUT strength" row has a real effect (LUTHOOK=1 and LUTPROBE=0).
 * Latched once from the card config; the default (never called) keeps the row a preview. */
void nav_page_set_lut_live(int live);""",
     "nav_pages_v8.h: the setter")

# =============================================================================== navanav.c
edit("navanav.c",
     """#include "lut_hook.h"          /* navv13: real-time 3D LUT (LUTPROBE=1 read-only / LUTHOOK=1)         */""",
     """#include "lut_hook.h"          /* navv13: real-time 3D LUT (LUTPROBE=1 read-only / LUTHOOK=1)         */
#include "lut_cfg.h"           /* navv21: the LUT strength rung on the card (a:\\NOVAUI.CFG)          */""",
     "navanav.c: include lut_cfg.h")

edit("navanav.c",
     """/* navv13: page 6 "Looks" is the LUT page now.  Rows 0/1 are REAL: a confirm calls the engine,
 * which writes flags/mode (and the packed table) into the live 3D-LUT sections; LUTHOOK=1's relay
 * keeps them applied on every firmware push.  Row 2 is the documented preview row. */
#define V13_LOOKS_PAGE 6
static int v13_looks_commit(int r)
{
    int on, sel;
    u32 rc;
    if (r < 0 || r > 2) return 1;
    if (r == 2) { nav_toast_show("Preview only"); return 1; }""",
     """/* navv13: page 6 "Looks" is the LUT page now.  Rows 0/1 are REAL: a confirm calls the engine,
 * which writes flags/mode (and the packed table) into the live 3D-LUT sections; LUTHOOK=1's relay
 * keeps them applied on every firmware push.  Row 2 is the documented preview row.
 *
 * navv21: row 2 is REAL when the engine may write.  It is a TABLE, not a setting: the rung rebuilds
 * g_lut3d_pack[1] through upstream NOVA's lutc.c arithmetic and the SAME lut3d_menu_apply() call
 * above writes it -- no new hook.  Four cases, all honest on screen:
 *   LUTHOOK=0            -> " *" preview, nothing written (the row says so BEFORE the press too)
 *   LUTPROBE=1           -> " *" preview, nothing written (that card must not write a section)
 *   no a:\\NOVALUT.BIN   -> refused, "No card LUT", the row goes back to the rung in force
 *   live                 -> rebuilt + written, and the rung is saved to a:\\NOVAUI.CFG */
#define V13_LOOKS_PAGE 6

/* 1 = the strength row may write (the same condition that removes its " *"). */
static int v21_lut_live(void)
{
    return (cfg.luthook != 0u && cfg.lutprobe == 0u) ? 1 : 0;
}

/* navv21: the Looks page must show the rung the engine is USING (it may come from the card), not
 * whatever index the page happened to be seeded with.  Called when the page is entered and after a
 * page flip; ui_value_set() addresses the page that is live, so it cannot be done at boot. */
static void v21_looks_sync(void)
{
    if (ui_page_index() != V13_LOOKS_PAGE) return;
    if (ui_row_count() < 3) return;
    (void)ui_value_set(2, (int)lut3d_strength());
}

/* navv21: the strength row's confirm.  Returns 1 = the row keeps the new value. */
static int v21_looks_strength(void)
{
    u32 rung = (u32)ui_value_get(2);
    u32 rc;
    if (!v21_lut_live()) {
        /* LUTHOOK=0 cannot keep a table applied; LUTPROBE=1 must not write one.  Say which. */
        nav_toast_show(cfg.lutprobe ? "Probe: display only" : "Preview only");
        return 1;
    }
    if (!lut3d_card_ok()) {
        ui_value_set(2, (int)lut3d_strength());
        nav_toast_show("No card LUT");
        return 0;
    }
    rc = lut3d_strength_set(rung);
    if (rc != LUT_OK) {
        ui_value_set(2, (int)lut3d_strength());
        nav_toast_show(rc == LUT_WHY_RUNG ? "Preview only" : "No card LUT");
        return 0;
    }
    /* the table is ready; apply it through the EXISTING path (no new hook, no new address) */
    rc = lut3d_menu_apply((u32)ui_value_get(0), (u32)ui_value_get(1));
    if (rc != LUT_OK) {
        ui_value_set(2, (int)lut3d_strength());
        nav_toast_show("No card LUT");
        return 0;
    }
    /* on-card persistence; a refusal only costs the save, never the picture or the value */
    if (lut_cfg_write_rung(rung) != 0) nav_toast_show("Strength not saved");
    return 1;
}

static int v13_looks_commit(int r)
{
    int on, sel;
    u32 rc;
    if (r < 0 || r > 2) return 1;
    if (r == 2) return v21_looks_strength();""",
     "navanav.c: the strength row's commit")

edit("navanav.c",
     """static void nav_page_step(int delta)
{
    int changed, from = ui_page_index(), last = ui_page_count() - 1;
    if (nav_mode == MODE_EDIT) { st.pageblocked++; return; }
    changed = (delta < 0) ? ui_page_prev() : ui_page_next();
    if (!changed) return;""",
     """static void nav_page_step(int delta)
{
    int changed, from = ui_page_index(), last = ui_page_count() - 1;
    if (nav_mode == MODE_EDIT) { st.pageblocked++; return; }
    changed = (delta < 0) ? ui_page_prev() : ui_page_next();
    if (!changed) return;
    v21_looks_sync();                     /* navv21: show the rung the engine is using        */""",
     "navanav.c: sync the row when the Looks page is entered")

edit("navanav.c",
     """    if (cfg.lutprobe || cfg.luthook) lut3d_init();""",
     """    /* navv21: the strength row is a real control only when the engine may write the section. */
    nav_page_set_lut_live(v21_lut_live());
    if (cfg.lutprobe || cfg.luthook) lut3d_init();""",
     "navanav.c: latch the row's liveness at boot")

edit("navanav.c",
     """    if (cfg.page0 && cfg.page0 <= MAX_PAGE) (void)ui_set_page((int)cfg.page0);
    if (cfg.sel0 && cfg.sel0 < (u32)ui_row_count()) (void)ui_set_selected_row((int)cfg.sel0);""",
     """    if (cfg.page0 && cfg.page0 <= MAX_PAGE) (void)ui_set_page((int)cfg.page0);
    v21_looks_sync();                       /* navv21: PAGE=6 opens showing the stored rung     */
    if (cfg.sel0 && cfg.sel0 < (u32)ui_row_count()) (void)ui_set_selected_row((int)cfg.sel0);""",
     "navanav.c: the boot sync")

edit("navanav.c",
     """        sb_s(&s, " lutflags=0x"); sb_x2(&s, LUT3D_FLAGS_FULL);
        sb_s(&s, " lutmode="); sb_d(&s, LUT3D_MODE_CUSTOM);""",
     """        sb_s(&s, " lutflags=0x"); sb_x2(&s, LUT3D_FLAGS_FULL);
        sb_s(&s, " lutmode="); sb_d(&s, LUT3D_MODE_CUSTOM);
        /* navv21: the strength rung actually in force, where it came from, and whether the row is
         * a real control on this card (lutlive= follows LUTHOOK/LUTPROBE, not the stored rung). */
        sb_s(&s, " lutstr="); sb_d(&s, lut3d_strength());
        sb_s(&s, " lutstrp="); sb_d(&s, lut3d_strength_pct());
        sb_s(&s, " lutstrsrc="); sb_d(&s, lut3d_strength_src());
        sb_s(&s, " lutstrset="); sb_d(&s, lut3d_strength_sets());
        sb_s(&s, " lutcfgw="); sb_d(&s, lut_cfg_stats[2]);
        sb_s(&s, " lutlive="); sb_d(&s, (u32)v21_lut_live());""",
     "navanav.c: the log fields")

# =============================================================================== forward decls
# lut3d_str_refresh() is used by lut3d_init() and defined with the helpers below it, so it needs a
# prototype next to the state block (the payload is compiled with -Wimplicit-function-declaration
# as an error).
edit("lut_hook.c",
     """static u32 g_lut3d_str_sets;                   /* how many times set() rebuilt the table         */""",
     """static u32 g_lut3d_str_sets;                   /* how many times set() rebuilt the table         */

static void lut3d_str_refresh(void);""",
     "lut_hook.c: prototype for lut3d_str_refresh")

# nav_page_step() (before the LOOKS block) calls v21_looks_sync(), which is defined next to the
# Looks commit handler further down.
edit("navanav.c",
     """static void nav_page_step(int delta)
{""",
     """static void v21_looks_sync(void);        /* navv21: defined with the Looks commit handler   */

static void nav_page_step(int delta)
{""",
     "navanav.c: prototype for v21_looks_sync")

edit("navanav.c",
     '#include "ui.h"\n#include "nav_store_v4.h"',
     '#include "ui.h"\n'
     '#include "nav_pages_v8.h"    /* navv21: nav_page_set_lut_live() (the Looks strength row) */\n'
     '#include "nav_store_v4.h"',
     "navanav.c: include nav_pages_v8.h")

# =============================================================================== lut3d_lite: unpack
edit("lut3d_lite.c",
     """void lut3d_node_ijk(u32 n, u32 *iy, u32 *icb, u32 *icr)""",
     """/* navv21: the INVERSE of lut3d_pack().  Same permutation, same loops, written the other way
 * round: it walks the hardware order and fills the (iy,icb,icr) table, so the node order has ONE
 * definition in this file and the strength module cannot invent a second one.  Round-trip
 * (unpack(pack(x)) == x) is asserted by test_navv21_str.py on random tables. */
void lut3d_unpack(u8 *lut, const u16 *packed)
{
    u32 n = 0, d, g, i, j, k;
    for (d = 0; d < 8; d++) {
        u32 pb = d & 1, pc = (d >> 1) & 1, pa = (d >> 2) & 1;
        for (g = 0; g < 8; g++) {
            u32 want = grp_order[g];
            for (i = pa; i <= 8; i += 2)
                for (k = pc; k <= 8; k += 2)
                    for (j = pb; j <= 8; j += 2) {
                        u32 m = ((i == 8) << 2) | ((j == 8) << 1) | (k == 8);
                        u8 *e;
                        if (m != want) continue;
                        e = lut + ((i * 9 + k) * 9 + j) * 3;
                        e[0] = (u8)(packed[2 * n] & 63);                    /* a = Y  */
                        e[1] = (u8)((packed[2 * n + 1] >> 6) & 63);         /* c = Cb */
                        e[2] = (u8)(packed[2 * n + 1] & 63);                /* b = Cr */
                        n++;
                    }
        }
    }
}

void lut3d_node_ijk(u32 n, u32 *iy, u32 *icb, u32 *icr)""",
     "lut3d_lite.c: lut3d_unpack")

edit("lut3d_lite.h",
     """/* The (iy, icb, icr) of hardware node n (0..728), by replaying the same eight sub-lattices.""",
     """/* navv21: the inverse of lut3d_pack() -- hardware order back into the 729x3 (iy,icb,icr) table.
 * Same permutation as lut3d_pack(), written from the same loops; unpack(pack(x)) == x. */
void lut3d_unpack(u8 *lut, const u16 *packed);

/* The (iy, icb, icr) of hardware node n (0..728), by replaying the same eight sub-lattices.""",
     "lut3d_lite.h: lut3d_unpack")


def main() -> int:
    bad = 0
    done = 0
    for path, old, new, label in EDITS:
        p = D / path
        if not p.exists():
            print("MISSING FILE:", path, "for", label)
            bad += 1
            continue
        s = p.read_text(encoding="utf-8")
        if new in s:
            print("already applied:", label)
            done += 1
            continue
        if old not in s:
            print("ANCHOR NOT FOUND:", label, "in", path)
            bad += 1
            continue
        if s.count(old) != 1:
            print("ANCHOR NOT UNIQUE (%d):" % s.count(old), label, "in", path)
            bad += 1
            continue
        p.write_text(s.replace(old, new, 1), encoding="utf-8")
        print("applied:", label)
        done += 1
    print("\n%d edits applied, %d problems" % (done, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
