#!/usr/bin/env python3
"""apply_v13_lut_edits.py -- re-apply navv13's LUT hunks to a fresh copy of navv12's sources.

navv13 is "navv12 + the real-time 3D LUT".  While navv12 was still being frozen this repository
kept the navv13 copy in sync with a scripted patch instead of hand-editing twice.  The script is
idempotent-by-refusal: every anchor must occur exactly once BEFORE it is replaced, and a file that
already contains the navv13 marker is reported and left alone.

usage: python port/gx9/navv13/apply_v13_lut_edits.py
exit 0 = both files now carry the navv13 hunks (or already did).
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def patch(path: Path, edits: list[tuple[str, str, str]]):
    s = path.read_text(encoding="utf-8")
    for name, old, new in edits:
        if old not in s:
            if new in s:
                print(f"  = {path.name}: '{name}' already applied")
                continue
            raise SystemExit(f"{path.name}: anchor '{name}' not found -- navv12 moved; update the patch")
        if s.count(old) != 1:
            raise SystemExit(f"{path.name}: anchor '{name}' appears {s.count(old)} times, want 1")
        s = s.replace(old, new)
        print(f"  + {path.name}: {name}")
    path.write_text(s, encoding="utf-8")


PAGES = [
    ("lut value lists + rows", '''static const nav_row R_LOOKS[] = {
    { "Cinelike D / V in Photo Style", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },      /* pages.c:154 */
    { "L.Monochrome D in Photo Style", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },      /* pages.c:155 */
    { "Grain (photos)", HELP_PREVIEW, NA(V_GRAINS), 0, V_GRAINS },                     /* pages.c:167 */
    { "Grain type", HELP_PREVIEW, NA(V_GTYPE), 0, V_GTYPE },                           /* pages.c:168 */
    { "Film WB", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },                            /* pages.c:161 */
    { "Look colour", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },                        /* pages.c:171 */
    { "Apply instantly", HELP_PREVIEW, NA(V_ONOFF2), 0, V_ONOFF2 },                    /* pages.c:172 */
};''', '''/* navv13: the Looks page is now the LUT page.  Three rows:
 *   LUT On/Off      real: lut3d_menu_apply() writes flags 0x07/mode 7 (On) or flags 0/mode 0 (Off)
 *                   into the live 3D-LUT section; with LUTHOOK=1 the hook keeps it applied.
 *   LUT select      real: built-in identity table vs a:\\NOVALUT.BIN (32 B header + 729 packed nodes)
 *   LUT strength    PREVIEW only (marked " *"): the engine has no strength knob yet.
 * The strings are new product strings, not upstream copies, so a zh pack without them falls back to
 * English (the build keeps navv10/11/12's pack byte-identical). */
static const char *const V_LUT_ONOFF[] = { "OFF", "ON" };
static const char *const V_LUT_SEL[] = { "Identity", "Card file" };
static const char *const V_LUT_STR[] = { "100%", "75%", "50%", "25%" };

/* page 6: Looks -- navv13 replaces navv6's seven display-only rows with the real LUT controls. */
static const nav_row R_LOOKS[] = {
    { "LUT On/Off",   0, NA(V_LUT_ONOFF), 0, V_LUT_ONOFF },
    { "LUT select",   0, NA(V_LUT_SEL),   0, V_LUT_SEL },
    { "LUT strength", HELP_PREVIEW, NA(V_LUT_STR), 0, V_LUT_STR },   /* marked " *" on screen */
};'''),
    ("page preview flag", '''    /* navv6: pages.c:269  pg_looks = {"Looks", ...} */
    { "Looks", NA(R_LOOKS), R_LOOKS, 1 },''', '''    /* navv13: Looks is the LUT page: rows 0/1 have a real effect, row 2 is a preview. */
    { "Looks", NA(R_LOOKS), R_LOOKS, 0 },'''),
    ("INFO row count", '''    { "Video", 8 }, { "Overlays", 3 }, { "Looks", 7 }, { "Operation", 5 }, { "Audio", 3 },''',
     '''    { "Video", 8 }, { "Overlays", 3 }, { "Looks", 3 }, { "Operation", 5 }, { "Audio", 3 },'''),
    ("preview accessor", '''int nav_page_row_preview(int page, int row)
{
    const nav_page_t *pg = page_at(page);
    if (!pg || row < 0 || row >= pg->n) return 0;
    return pg->preview;
}''', '''int nav_page_row_preview(int page, int row)
{
    const nav_page_t *pg = page_at(page);
    if (!pg || row < 0 || row >= pg->n) return 0;
    /* navv13: the Looks page is mixed -- LUT On/Off and LUT select are real, LUT strength is the
     * one preview row (the engine has no strength knob yet).  One exception, in one place. */
    if (page == 6) return (row == 2) ? 1 : 0;
    return pg->preview;
}'''),
]

NAV = [
    ("includes", '''#include "ui_queue.h"          /* navv12: run a job in the camera's UI task (UIHOOK/UIQ/UITEST)      */
#include "../common/payload_verify.h"  /* navv6: the GX9S trailer self-check (kit/payload_seal.py)      */''',
     '''#include "ui_queue.h"          /* navv12: run a job in the camera's UI task (UIHOOK/UIQ/UITEST)      */
#include "lut3d_lite.h"        /* navv13: the section constants/flags the log names                   */
#include "lut_hook.h"          /* navv13: real-time 3D LUT (LUTPROBE=1 read-only / LUTHOOK=1)         */
#include "../common/payload_verify.h"  /* navv6: the GX9S trailer self-check (kit/payload_seal.py)      */'''),
    ("cfg fields", '''    u32 uihook;
    u32 uiq;
    u32 uitest;
} cfg_t;''', '''    u32 uihook;
    u32 uiq;
    u32 uitest;
    /* navv13: LUTPROBE=1 is the READ-ONLY probe (logs the four known 3D-LUT sections and writes
     * nothing); LUTHOOK=1 installs the single-BL hook at 0x0403F31E.  BOTH DEFAULT TO 0: with both
     * 0 no card file is read, no section is touched and no log field is added -> navv12. */
    u32 lutprobe;
    u32 luthook;
} cfg_t;'''),
    ("cfg defaults", '''    cfg.uihook = 0u;
    cfg.uiq = 0u;
    cfg.uitest = 0u;
}''', '''    cfg.uihook = 0u;
    cfg.uiq = 0u;
    cfg.uitest = 0u;
    cfg.lutprobe = 0u;
    cfg.luthook = 0u;
}'''),
    ("cfg parser", '''        } else if ((k = key_match(cfgbuf, i, "UITEST")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uitest)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SEL")) != 0) {''', '''        } else if ((k = key_match(cfgbuf, i, "UITEST")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uitest)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTPROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lutprobe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTHOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.luthook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SEL")) != 0) {'''),
    ("entry init", '''    cfg_load();
    /* navv10: REAL= (default 1) decides whether the camera's page 0 is part of the model.''',
     '''    cfg_load();
    /* navv13: prepare the LUT tables (identity + optional a:\\NOVALUT.BIN) and capture the known
     * slots' original section words.  Only when a LUT switch is on: with LUTPROBE=0 LUTHOOK=0 no
     * card file is opened, no slot is read and this flight stays navv12's. */
    if (cfg.lutprobe || cfg.luthook) lut3d_init();
    /* navv10: REAL= (default 1) decides whether the camera's page 0 is part of the model.'''),
    ("install block", '''        st.muteq = mute_key2_readback_ok();
        st.mute = mute_key2_installed() ? 2u : mw;
    }
''', '''        st.muteq = mute_key2_readback_ok();
        st.mute = mute_key2_installed() ? 2u : mw;
    }

    /* navv13: the real-time LUT hook.  Installed AFTER the swap/OSD/key hooks, because it is the
     * newest patch and every refusal below this point must give it back.  A refusal is not fatal
     * (the menu still works, the LUT section simply keeps the camera's own value) and leaves no
     * site bytes changed -- lut3d_hook_install() is fail-closed. */
    if (cfg.luthook) (void)lut3d_hook_install();
'''),
    ("release: budget", '''        mute_release();
        st.mutel = mute_released_ok();
        osd_off_disarm(1);
        nav_persist();
        unhook();
        log_final();''', '''        mute_release();
        st.mutel = mute_released_ok();
        osd_off_disarm(1);
        (void)lut3d_hook_release();
        nav_persist();
        unhook();
        log_final();'''),
    ("release: BACK", '''                    mute_release();                      /* navv5: key site back FIRST */
                    st.mutel = mute_released_ok();
                    osd_off_disarm(1);
                    nav_persist();
                    unhook();
                    log_final();''', '''                    mute_release();                      /* navv5: key site back FIRST */
                    st.mutel = mute_released_ok();
                    osd_off_disarm(1);
                    (void)lut3d_hook_release();
                    nav_persist();
                    unhook();
                    log_final();'''),
    ("release: record", '''            mute_release();                               /* navv5: put the key site back FIRST */
            st.mutel = mute_released_ok();
            osd_off_disarm(1);                                /* restore the OSD plane first */
            unhook();        /* fail closed: give the site back; the trampoline STAYS (P0-1) */''',
     '''            mute_release();                               /* navv5: put the key site back FIRST */
            st.mutel = mute_released_ok();
            osd_off_disarm(1);                                /* restore the OSD plane first */
            (void)lut3d_hook_release();
            unhook();        /* fail closed: give the site back; the trampoline STAYS (P0-1) */'''),
    ("release: pixels", '''                mute_release();                           /* navv5: put the key site back FIRST */
                st.mutel = mute_released_ok();
                osd_off_disarm(1);                            /* restore the OSD plane first */
                unhook();             /* fail closed; the trampoline STAYS (P0-1) */''',
     '''                mute_release();                           /* navv5: put the key site back FIRST */
                st.mutel = mute_released_ok();
                osd_off_disarm(1);                            /* restore the OSD plane first */
                (void)lut3d_hook_release();
                unhook();             /* fail closed; the trampoline STAYS (P0-1) */'''),
    ("slot adoption", '''    if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) {
        if (!mute_key2_slot_matches()) return 0;
    }
    off += 8u;
    for (; off < STUB_SLOT_LEN; off++) if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) return 0;''',
     '''    if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) {
        if (!mute_key2_slot_matches()) return 0;
    }
    off += 8u;
    /* navv13: LUTHOOK's 8-byte trampoline sits at +84..+91.  Accept a leftover one (it is adopted
     * and refreshed by lut3d_hook_install, never wiped) so a previous LUTHOOK flight cannot make
     * this install refuse the SWAP slot. */
    if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) {
        if (!lut_hook_slot_matches()) return 0;
    }
    off += LUT_STUB_LEN;
    for (; off < STUB_SLOT_LEN; off++) if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) return 0;'''),
    ("log helper", '''static void log_emit(u32 final)
{''', '''/* navv13 LUTPROBE: one section as one token: valid,unit,flags,value,mode,sig0,sig1,serial */
static void lut_log_one(sbuf *s, const char *tag, u32 kind, u32 idx)
{
    lut_probe_t p;
    lut3d_probe(kind, idx, &p);
    sb_s(s, " "); sb_s(s, tag); sb_s(s, "=");
    sb_d(s, p.valid); sb_s(s, ","); sb_d(s, p.unit);
    sb_s(s, ","); sb_d(s, p.flags); sb_s(s, ","); sb_d(s, p.value);
    sb_s(s, ","); sb_d(s, p.mode);
    sb_s(s, ",0x"); sb_x8(s, p.sig0); sb_s(s, ",0x"); sb_x8(s, p.sig1);
    sb_s(s, ",0x"); sb_x8(s, p.serial);
}

static void log_emit(u32 final)
{'''),
    ("log block", '''    sb_s(&s, " mutel="); sb_d(&s, st.mutel);
    /* navv7 MUTEKEY=2: the effective mask and the filter's live counters''',
     '''    sb_s(&s, " mutel="); sb_d(&s, st.mutel);
    /* navv13 LUT: emitted only when the card asked for the engine or the probe, so LUTHOOK=0
     * LUTPROBE=0 prints exactly navv12's log (that equality is a test, not a claim).  lutst= is the
     * last install verdict (0 = armed, 0x6x = a fail-closed refusal), lutrel= the release verdict
     * (0 / 0x7x), lutf=/lutr= the relay's entry/write counters while the hook was installed. */
    if (cfg.lutprobe || cfg.luthook) {
        u32 lon, lsel;
        lut3d_menu_state(&lon, &lsel);
        sb_s(&s, "\\nlutprobe="); sb_d(&s, cfg.lutprobe);
        sb_s(&s, " luthook="); sb_d(&s, cfg.luthook);
        sb_s(&s, " lutst=");
        if (lut3d_hook_why() == 0u) sb_d(&s, lut3d_hook_active() ? 1u : 0u);
        else { sb_s(&s, "0x"); sb_x2(&s, lut3d_hook_why()); }
        sb_s(&s, " luton="); sb_d(&s, lon);
        sb_s(&s, " lutsel="); sb_d(&s, lsel);
        sb_s(&s, " lutcard="); sb_d(&s, lut3d_card_ok());
        if (!lut3d_card_ok()) { sb_s(&s, " lutcardwhy=0x"); sb_x2(&s, lut3d_card_reason()); }
        sb_s(&s, " lutw="); sb_d(&s, lut3d_menu_writes());
        sb_s(&s, " lutf="); sb_d(&s, lut3d_relay_frames());
        sb_s(&s, " lutr="); sb_d(&s, lut3d_relay_writes());
        sb_s(&s, " lutrel="); sb_rel(&s, lut3d_hook_rel());
        sb_s(&s, " lutflags=0x"); sb_x2(&s, LUT3D_FLAGS_FULL);
        sb_s(&s, " lutmode="); sb_d(&s, LUT3D_MODE_CUSTOM);
        if (cfg.lutprobe) {
            lut_log_one(&s, "lutk0i0", 0u, 0u);
            lut_log_one(&s, "lutk0i1", 0u, 1u);
            lut_log_one(&s, "lutk1i0", 1u, 0u);
            lut_log_one(&s, "lutk1i1", 1u, 1u);
        }
    }
    /* navv7 MUTEKEY=2: the effective mask and the filter's live counters'''),
    ("menu helper", '''static void nav_confirm_edit(void)
{''', '''/* navv13: page 6 "Looks" is the LUT page now.  Rows 0/1 are REAL: a confirm calls the engine,
 * which writes flags/mode (and the packed table) into the live 3D-LUT sections; LUTHOOK=1's relay
 * keeps them applied on every firmware push.  Row 2 is the documented preview row. */
#define V13_LOOKS_PAGE 6
static int v13_looks_commit(int r)
{
    int on, sel;
    u32 rc;
    if (r < 0 || r > 2) return 1;
    if (r == 2) { nav_toast_show("Preview only"); return 1; }
    on = ui_value_get(0);
    sel = ui_value_get(1);
    rc = lut3d_menu_apply((u32)on, (u32)sel);
    if (rc == LUT_WHY_NOCARD) {
        /* the card has no a:\\NOVALUT.BIN: do not leave the row claiming a table that is not there */
        ui_value_set(1, 0);
        nav_toast_show("No card LUT");
        return 0;
    }
    if (rc != LUT_OK) { nav_toast_show("LUT not applied"); return 0; }
    return 1;
}

static void nav_confirm_edit(void)
{'''),
    ("menu branch", '''    } else if (ui_page_index() == 0 && r >= 0 && (u32)r < NAV_STORE_N) {
        nav_store_commit((unsigned)r, (unsigned)ui_value_get(r));
    }''', '''    } else if (ui_page_index() == V13_LOOKS_PAGE) {
        /* navv13: the LUT rows are real; a failed apply puts the row back to the value at SET so
         * the screen never claims a state the engine refused. */
        int ok = v13_looks_commit(r);
        with_card = 1;
        if (!ok && r >= 0) ui_value_set(r, nav_edit_orig);
    } else if (ui_page_index() == 0 && r >= 0 && (u32)r < NAV_STORE_N) {
        nav_store_commit((unsigned)r, (unsigned)ui_value_get(r));
    }'''),
]


def main() -> int:
    print("apply_v13_lut_edits.py: nav_pages_v8.c")
    patch(HERE / "nav_pages_v8.c", PAGES)
    print("apply_v13_lut_edits.py: navanav.c")
    patch(HERE / "navanav.c", NAV)
    print("PASS -- navv13 LUT hunks applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
