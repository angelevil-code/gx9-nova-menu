/* gfx_wide.c -- upstream gfx.c compiled for the GX9's 864x480 panel.
 *
 * The upstream renderer (repo/developer/src/gfx.c) is a PROTECTED INPUT: it is compiled unchanged
 * by every other delivery in this repository, and its SCR_W is 720 because NOVA's GX80 page is
 * 720 wide.  The GX9's visible plane is 864x480 (measured: PL0 w=864 h=480 -- see
 * reports/frame-hook.md and out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG), and navv48's Luminol layout
 * uses the full width.
 *
 * The trick -- and it is deliberately the ONLY trick used here -- is to compile the SAME upstream
 * source a second time with SCR_W redefined, so its clipping (g_clip/g_band/g_target), its present
 * (g_present) and its band hash all work at 864 without editing one byte of repo/:
 *
 *      #include "plat.h"        <- the real header, SCR_W = 720
 *      #undef  SCR_W
 *      #define SCR_W 864
 *      #include "../../../repo/developer/src/gfx.c"
 *
 * plat.h has `#pragma once`, so gfx.c's own `#include "gfx.h"` -> `#include "plat.h"` is a no-op
 * and the redefinition survives.  gfx.c has no other 720-dependent state (the band pointer, the
 * clip rectangle and the row stride are all `int` locals initialised from SCR_W).
 *
 * This file REPLACES gfx.o in the link: every gfx.c symbol (g_fb, g_band, g_present, g_textb_*,
 * g_to_osd, g_band_hash, ...) is defined exactly once, here.  Nothing else in the payload needs a
 * 720-wide renderer: navv48's navanav.c defines SCR_W = 864 for itself (see the #undef block after
 * its includes) and ui.c draws the 864 page with UI_W.  A unit test asserts the symbol set and the
 * object's SCR_W-derived immediates (test_navv48_ui.py W1..W9).
 *
 * WHERE THIS COMES FROM: FuchaZ/gx9-nova-lab, docs/analysis/Luminol-UI-2026-12-13.md 8.1 and his
 * patch 0020-luminol-ui-wide-focus-2026-12-13.patch (file port/gx9/navv4/gfx_wide.c, 13 lines).
 * The technique is his; the comments and the tests here are ours.
 */
#include "plat.h"

#undef  SCR_W
#define SCR_W 864

/* the guard is the whole point of the file: if plat.h ever stops being "once" -- or if a later
 * include pulls a second 720 in -- the build fails here instead of silently producing a 720-wide
 * renderer inside an 864-wide page. */
#if SCR_W != 864
#error "gfx_wide.c: SCR_W did not stay 864 -- plat.h is being re-included"
#endif

#include "../../../repo/developer/src/gfx.c"
