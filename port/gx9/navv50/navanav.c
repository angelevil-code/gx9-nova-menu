/* navanav.c -- novanav.c (novahold's frozen page made interactive) plus the EDIT mode: SET locks
 * the selected row and UP/DOWN cycle that row's value, SET confirms, BACK cancels; a value change
 * repaints the row AND the preview card (the card shows the value list), while a selection move
 * still repaints only the two rows.  Provenance: this file is port/gx9/novanav/novanav.c plus the
 * EDIT section (search "EDIT mode"), and everything else -- the freeze, the stub, the fail-closed
 * install ladder, the band renderer, the page, the log, the card contract, the key poll -- is that
 * payload's code, unchanged.  With KEYADDR absent (or 0) the interaction section is not entered at
 * all: no load, no branch into it, pixel-identical output (novahold's own three suites prove it).
 * check_navv4.py rebuilds this file from navv3/navanav.c by applying v4-edits.patch and compares
 * bytes, so "navv3 + the four navv4 changes, nothing else" is a hash, not a promise.
 *
 * navv47 = navv46 + THE BOOT GUARD (this build keeps it unchanged; see nova_boot_guard()).
 * navv49 = navv46 + THE RAM BOOT-ATTEMPT FUSE (unchanged here; see fuse.c / fuse.h).
 * navv50 = navv47 + navv49, MERGED.  The two branches were cut from navv46 independently, so this
 * file is the union of their navanav.c changes and nothing else.  The four ordering rules live in
 * entry()'s source order, not in this comment:
 *   1 THE FUSE GATE IS FIRST.  fuse_boot() and the `return V_FUSE` are the first behavioural
 *     action of the boot -- before nova_boot_guard(), before ui_init(), before cfg_load() reads a
 *     card file and before any write/task/patch.  A fused boot therefore returns with the guard
 *     never called: zero site writes, zero tasks, zero dly_tsk, no paint, no install.
 *   2 THE BOOT GUARD RUNS BEFORE install() AND BEFORE cfg_load().  It repairs the previous
 *     flight's residue before this flight decides anything.
 *   3 THE CLAIM IS AFTER THE GUARD.  fuse_claim() (fail++) sits immediately before install(),
 *     i.e. after the guard has finished AND after the guard's refusal has already returned.  A
 *     flight the guard refuses is never charged (it never reaches the claim), and fuse_abort()
 *     still rolls back an install() that refuses for its own reasons.
 *   4 A FUSED BOOT NEVER RUNS THE GUARD and never writes a site: the gate returns above it.  Only
 *     the operator's two documented recovery paths (a:\NOVAFUSE.OK / Fn2+SET) let a boot continue
 *     past the gate -- and that boot then runs the guard normally (the residue repair the recovery
 *     exists for).
 * Everything neither branch touched is navv46's code, byte for byte; on a clean card the merged
 * flight still prints navv46's log line exactly, because neither the fuse fields nor the guard
 * fields print when nothing happened.
 *
 * navv3 added two things on top of navv2, both data-driven and both OFF or inert by default, so
 * navv2's behaviour -- and every test that pins it -- is the default:
 *   A. PAGES.  ui.c's page model now comes from the navlib page model (4 pages / 17 rows / 76
 *      values).  KEY_PREV / KEY_NEXT are CFG bit masks that flip the page; both default to 0
 *      because the GX9's LEFT/RIGHT masks have NOT been measured (only UP/DOWN/SET/MENU and Fn2
 *      have), and a mask guessed into the key word would fire on whichever key happened to share
 *      the bit.  With both 0 the payload never calls ui_page_next(): it is navv2, bit for bit.
 *      A flip is a WHOLE page (title, rows, card), so it recomposes -- never a two-row repaint.
 *   B. ACCENT.  The Accent colour row now selects one of pages.c:254-255's four accents (ui.c),
 *      so the row really recolours the page instead of only changing the word it shows.
 *
 * navv4 (this directory) = navv3 + four documented changes, recorded in v4-edits.patch and
 * verified by check_navv4.py (base + patch == this file, byte for byte):
 *   C. PAGE KEYS ARE NAV-ONLY.  nav_page_step() now really has the mode gate v3's comment promised:
 *      KEY_PREV/KEY_NEXT in EDIT change nothing and are counted in pageblocked=.  Leaving the page
 *      in EDIT would hide the locked row, and on this body the same direction keys do both jobs.
 *   D. FIRST-LOAD STORE SEMANTICS.  On a card without a:\NOVAUI.CFG the page shows ui.c's defaults
 *      (Language=0 since navv6) while the store's defaults are 0.  v3 wrote LANG_IDX=0 on the first save even
 *      though the operator saw 1.  navv4 adopts the page's values as the store baseline at load
 *      (no dirty bit) and a SET confirm commits them; an untouched card still writes no file, a
 *      SET->SET confirm writes the four values the page shows.  See nav_store_v4.h.
 *   E. MENU CONTENT.  ui.c's model is navv4/nav_pages_v4.c: navv3's 4 pages / 17 rows / 76 values
 *      plus pages 4 Video (8 rows) and 5 Overlays (3) from pages.c:185-204,270,273 -- 6 pages /
 *      28 rows / 121 values.  The base four pages are not forked: the build applies a stored patch
 *      to navlib/nav_pages.c.
 *   F. OSDOFF (CFG, default 0).  OSDOFF=1 patches the display visibility applier (0x0407F9AA) via a
 *      28-byte trampoline after the swap stub and clears v[8] for the LCD output only, which turns
 *      the camera's OSD plane (AF grid / four arrows) off while our frozen frame stays up.  v[7]
 *      (our UI plane), v[1..3] and v[9] are never touched.  Arming forces one real builder pass to
 *      capture the firmware's own 11-word record, then replays it through the patched entry; the
 *      release path replays it back and restores the applier.  OSDOFF=0 installs nothing.
 *      Evidence: reports/osd-deep-2026-12-08.md, navv4/osd_off.c, test_navv4_osdoff.py.
 *   G. MUTEKEY (CFG, default 0) -- navv5.  MUTEKEY=1 overwrites the ENTRY of the camera's
 *      key-record publisher (0x041B4EE4) with `movs r0,#1 ; bx lr`, so the firmware's key path stops
 *      freezing the display for ~600 ms around every press (measured 23.4-24.3 fps idle vs
 *      1.66-11.85 fps while a key is handled; the same patch on hardware took FuchaZ's build from
 *      6.19 to 19.62 fps).  It requires KEYADDR=0x062191A8 -- we must still see the keys ourselves
 *      -- writes exactly those 4 bytes, and every way out of the hold puts them back first.  With
 *      MUTEKEY=0 the site is never even read: navv4, bit for bit.
 *      Evidence: reports/swallow-study-2026-12-09.md, navv5/mute_key.h, test_navv5_mutekey.py.
 *
 * navv6 (this directory) = navv5 + the two product changes of nav_pages_v6.c, recorded in
 * v6-edits.patch and verified by check_navv6.py (navv5/navanav.c + patch == this file, byte for byte).
 * navv17 REMOVES navv15/navv16's crash fuse.  The persistent counter is gone; the only cross-boot
 * state left is the ordinary NOVAHOLD.LOG, which no decision reads.  Recovery is the card operation
 * in the card text (delete/rename GX9LDR.BIN) plus the pure-RAM first-frame deadline in hook_swap.
 *
 * navv5 here is the P0-FIXED navv5 of 2026-12-09 (trampoline never wiped, hook_swap's done gate,
 * the three-state install, the read-back restore and rel=/sitew=/osdsite=/osdrel=), so navv6
 * carries the same fixes; build_navv6.sh runs test_navv4_hooksafe.py H1-H7 against this binary.
 *   H. MORE MENU PAGES.  The model grew from 6 pages / 28 rows to 9 pages / 47 rows (Looks,
 *      Operation, Audio + one row each on Image Quality, Exposure and Focus).  The interaction layer
 *      is unchanged: MAX_PAGE follows the model (0..8), the page list and the CFG PAGE= knob are the
 *      same code paths navv4/navv5 use.  No new key, no new CFG key, no new firmware access.
 *   I. LANGUAGE ROW IS READ-ONLY.  Row 0 of page 0 has ONE value now (the language the card's pack
 *      carries), and SET on it does NOT enter EDIT: nav_enter_edit() refuses a row with fewer than
 *      two values.  navv5's 20-name list let the operator pick a language that the pack could not
 *      draw and the in-page switch never reloaded the block, so the screen did not change.  The
 *      value/help in nav_pages_v6.c say what the pack really contains.  Everything else on page 0
 *      (Menu style, S9 guide, Accent) is unchanged and still persists through nav_store.
 *
 * navv7 (this directory) = navv6 + TWO improvements taken from a third-party, hardware-verified
 * DC-GX9 v1.5 (fw 0x0151) report (https://github.com/FuchaZ/gx9-firmware-lab/issues/1).  Both were
 * re-derived byte by byte from OUR out/gx9_dec/03_program.bin before they were implemented here;
 * neither has been run on the camera by this project (README.md "limits").
 *   J. SMP CODE PUBLISH (P0).  Every instruction-byte write -- swap stub, funnel, OSDOFF stub and
 *      applier, MUTEKEY site -- now goes through smp_sync.c: IRQ_LOCK(0x04326468) ... stores ...
 *      DCCMVAC + DSB + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL + DSB/ISB ... IRQ_RESTORE
 *      (0x041B1C30).  navv6 called the firmware helper 0x043269A0, whose last operation is ICIALLU,
 *      LOCAL to the calling core; on a Cortex-A7 SMP part the other core could keep executing the
 *      old B.W.  The ACTLR is read once and logged (actlr=/smpbit=), CFG SMPSYNC=0 keeps the old
 *      local-only path as a documented escape hatch, and the log prints smpsync=/smplock=/smplocal=.
 *   K. MUTEKEY=2, THE SELECTIVE KEY FILTER.  CFG MUTEKEY is now 0 (off, default) / 1 (navv5's full
 *      publisher mute) / 2 (navv7: the 0x041B5C2C `bl 0x041B5150` is redirected to an 8-byte thunk
 *      at 0x03E9F0E4 that calls the firmware's key-record builder, clears MUTE_MASK's bits in the
 *      0x062191F8 record and resumes at 0x041B5C30).  MUTE_MASK defaults to the six keys the menu
 *      decodes (UP/DOWN/PREV/NEXT/SET/BACK); the shutter, AE-LOCK (KEY_AFAE) and power bits are not
 *      in that default, so those keys keep reaching the firmware while the menu keys do not.  It
 *      keeps the KEYADDR gate of mode 1 (mute=0x47) and refuses an empty mask (0x48).  With
 *      MUTEKEY=0/1 the site is never read, the thunk is never written, and the flight is navv6
 *      (test_navv7_equiv.py compares frames, shadow block and every log field).
 *
 * WHY TWO MODES (and not upstream's left/right change):
 *   menu.c:569 changes an item with LEFT/RIGHT while UP/DOWN move the list, i.e. upstream needs two
 *   axis pairs.  The GX9 payload has ONE measured direction pair (UP=0x08, DOWN=0x10) plus MENU/SET
 *   (0x1000) and Fn2 (0x80), so the same two keys have to do both jobs.  SET latches which job they
 *   do: NAV moves the selection, EDIT cycles the locked row's value.  BACK in EDIT cancels (the
 *   value at SET is restored) and never releases the hold, so an operator cannot fall out of the
 *   menu while cancelling; only a BACK in NAV runs novahold's release path.
 *
 * WHAT AN EDIT COSTS (measured by the test, reported in the log):
 *   one value step recomposes the bands the edited row and the preview card cross and presents
 *   exactly two rectangles (row: 12..480; card: 492..708).  It never touches the other rows, the
 *   top bar, the hint row, the rail (x < 12) or the panel strip (x >= 720).
 */
/* novanav.c -- NOVAHOLD's frozen page, made INTERACTIVE: one key word per suppressed exchange,
 * decoded through card-configurable bit masks, moves the selection and repaints exactly the two
 * rows a move touches.  Provenance: this file is port/gx9/novahold/novahold.c plus the interaction
 * section (search "INTERACTION"), and everything else -- the freeze, the stub, the fail-closed
 * install ladder, the band renderer, the page, the log, the card contract -- is that payload's code,
 * unchanged.  With KEYADDR absent (or 0) the interaction section is not even entered: no load, no
 * branch into it, pixel-identical output.  That is asserted by running novahold's own three test
 * suites against this binary (build_novanav.sh step 7).
 *
 * = WHAT THIS ADDS (and what it deliberately does not) =
 *   1  KEY POLL   CFG KEYADDR=0x....  Each suppressed exchange executes exactly ONE
 *                 p_peek32(KEYADDR) (hook_swap, the only call site) and compares it with the word
 *                 latched at install.  Unchanged => one compare and nothing else: no compose, no
 *                 present, no cache work.  The default KEYADDR is the MEASURED word 0x062191A8, so an
 *                 empty card is already interactive; KEYADDR=0 in the CFG is the off switch and does
 *                 not even execute that load.
 *   2  DECODE     CFG KEY_UP / KEY_DOWN / KEY_SET / KEY_BACK (/ KEY_AFAE) are bit masks.  Only 0->1
 *                 edges are events (a held key does not repeat; a release is not an event), and only
 *                 bits in the current masks count.  The defaults are the MEASURED GX9 values of
 *                 2026-12-07 (see the DEF_KEY* block below): the card works out of the box, and
 *                 every value can still be overridden key by key from the card.
 *   3  MOVE       UP/DOWN move `sel` (0..3, clamped at the ends) and repaint ONLY the old and the
 *                 new row: the rectangle ui_row_box() names, band by band, with a rectangular
 *                 present that copies gfx.c:362 g_present's OSD conversion but no pixel outside the
 *                 two rows.  The right-hand preview card is NOT repainted (it is outside the two
 *                 rows by construction) -- see reports/novanav.md 6 for why and what it costs.
 *   4  EXIT       KEY_BACK releases the hold through the SAME path the FRAMES/HOLD budget uses
 *                 (unhook() + log_final() + return 0 = this exchange runs for real), so the freeze
 *                 ends exactly as novahold's does.  HOLD= still releases on its own.
 *   5  LOG        keys= (decoded events), sel= (live selection), keyaddr=, plus keybad= / keyreads=
 *                 / redraws= / navbands= / fullsel= so a card log is evidence, not a claim.
 *
 * = FAIL-CLOSED (unchanged from novahold, plus one new check) =
 *   The key address is validated before the first load: 0x04000000 <= KEYADDR < 0x40000000 and
 *   word-aligned.  Anything else is switched off (keybad=1, keyaddr=0) instead of being read -- a
 *   fault inside the swap hook would kill the GUI task, which is worse than a dead key.  A key
 *   address that IS in the RAM window but unmapped cannot be checked here: the operator supplies it
 *   after locating it, and reports/novanav.md 5 says so.
 *
 * = (novahold, unchanged) THE ORDER (install -> render, never render -> install) =
 *   If we painted first, a real exchange between "paint" and "install" would move our frame to
 *   the back / put the firmware's frame on the screen, and the freeze would then preserve the
 *   FIRMWARE's frame. Arming first makes "front" stable, so the buffer we paint is the buffer
 *   being scanned (frame-hook.md 5.4 / hookdraw.c entry()).
 *
 *   One race the DISPHOLD entry has and this one does not: DISPHOLD reads the surface record,
 *   then runs a ~1 s PROBE, then arms, then paints the front pointer read BEFORE the probe. Any
 *   real exchange in that window leaves it painting the back buffer (the screen keeps showing
 *   the firmware's frame; the log would still say HOOKED). NOVAHOLD re-reads the record AFTER
 *   arming (step 5 below) and paints that front, so the paint target cannot be stale.
 *
 * = (novahold, unchanged) RELEASE (no buf_copy) =
 *   When FRAMES/HOLD runs out -- or KEY_BACK is pressed -- we restore the funnel's 4 bytes and
 *   return 0, so THIS exchange runs for real: eglSwapBuffers + the driver submit + `*idxp = new
 *   index`. The buffer that comes to the screen is the firmware's own back buffer, which the GUI
 *   task kept drawing into while we held (the front never changed, so "back" never changed
 *   either). That is exactly DISPHOLD's verified release (reports/frame-hook.md 5.4, 8.1) -- no
 *   copy, no sleep, no window in which we write a buffer the GPU is about to scan.
 *
 * = (novahold, unchanged) WRITES (RAM only) =
 *   4 bytes at the funnel 0x0480A442, 48 bytes at the loader slot's padding 0x03E9F098, 720x480
 *   pixels of ONE scan-out buffer (the record's front) -- plus, on a selection move, the two rows
 *   it repaints (a 468x86 px rectangle each, inside that same front buffer) -- our own .bss, and
 *   up to two card log writes (a:\\NOVAHOLD.LOG, truncate-write, one at install + one at release).
 *   No flash, no UPD, no 0x70, nothing at/above 0x40000000. Power cycle restores everything.
 *
 * = (novahold, unchanged) FAIL-CLOSED install ladder =
 *   Nothing is patched until the funnel's 4 bytes, its neighbour, its literal, its only caller,
 *   the loader slot word and the 104 B of stub padding all match, and the B.W decodes back to the
 *   stub; after writing, both the stub and the site are read back. The record must name exactly
 *   the measured buffer pair, and the buffer we are about to overwrite must still look like
 *   pixels (2048-sample guard, the same one NOVAUI used on the camera). Any mismatch => not one
 *   byte written (or the site restored) + REFUSE log.
 */
#include "plat_gx9.h"
#include "fuse.h"                /* navv49: the RAM boot-attempt fuse (out-of-load-window)     */
#include "gfx.h"                 /* upstream renderer API (repo/developer/src/gfx.h)  */
#include "sites.h"               /* every firmware address + its evidence, copied      */
#include "ui.h"
#include "nav_pages_v8.h"    /* navv21: nav_page_set_lut_live() (the Looks strength row) */
#include "nav_store_v4.h"       /* navv4: navlib/nav_store.c + adopt/commit (a:\NOVAUI.CFG)          */
#include "osd_off.h"            /* navv4: camera OSD plane switch (CFG OSDOFF=0/1)                    */
#include "mute_key.h"           /* navv5: key-publisher mute (CFG MUTEKEY=1)                          */
#include "mute_key2.h"          /* navv7: selective key filter (CFG MUTEKEY=2 + MUTE_MASK)            */
#include "smp_sync.h"           /* navv7: IRQ-locked, broadcast-published code writes                 */
#include "page0_live.h"        /* navv10: the camera's page 0 -- live read + level-2 commit          */
#include "page9_live.h"        /* navv11: the camera's page 9 -- same machine, page-9 table           */
#include "p23_page.h"          /* navv11: camera pages 2/3 -- preview only, level-1 open              */
#include "pages_v11.h"         /* navv11: navv10's 10 pages + camera 9 + preview pages 2/3            */
#include "ui_queue.h"          /* navv12: run a job in the camera's UI task (UIHOOK/UIQ/UITEST)      */
#include "lut3d_lite.h"        /* navv13: the section constants/flags the log names                   */
#include "eep_audit.h"        /* navv14 P0-1: the 664 B side-write audit around every call        */
#include "whitelist.h"
#include "submit_guard.h"      /* navv23: SUBMIT_GUARD / GUARD_MEASURE / GUARD_WIN          */        /* navv18: the measured write whitelist (reports/sidebar-whitelist) */
#include "cardgate.h"          /* navv17: the ONE read-only card gate left (SAFE; no crash fuse)      */
#include "idgate.h"            /* navv15: the pre-install identity gate (IDGATE=0/1)                  */
#include "lut_hook.h"          /* navv13: real-time 3D LUT (LUTPROBE=1 read-only / LUTHOOK=1)         */
#include "lut_cfg.h"           /* navv21: the LUT strength rung on the card (a:\NOVAUI.CFG)          */
#include "looks_grid.h"        /* navv39: the film grid (8 cards, look index arithmetic)              */
#include "film_cfg.h"          /* navv39: LOOK=n in a:\NOVAUI.CFG                                     */
#include "../common/payload_verify.h"  /* navv6: the GX9S trailer self-check (kit/payload_seal.py)      */

/* clean+invalidate, ARM mode (even address): only to drop stale cache lines before READING a
 * buffer the GPU may have rewritten (the INTACT probe). Never in the paint path. */
static void (* const dc_clean_inv)(void *, u32) = (void (*)(void *, u32))FW_DCACHE_CLEAN_INV;

/* ---------------------------------------------------------------------------
 * geometry / card contract
 * ------------------------------------------------------------------------- */
#define BAND_H     48
#define BANDS      (SCR_H / BAND_H)                 /* 480/48 = 10 */
#define MAX_STRIDE 8192u
#define BYTES_PX   4u

/* ONE backslash after "a:" is what the firmware file system expects: every payload that has run
 * on the camera uses `a:\NAME.EXT` (payload_ramdump.c:51, min.c, nvui.c...). The DISPHOLD source
 * has `a:\\HOOKDRAW.CFG` -- two backslashes in the image -- which is why this payload does not
 * reuse that constant verbatim. */
#define CFG_PATH   "a:\\NOVAHOLD.CFG"               /* the card contract of novahold, unchanged */
#define CFG_ALT    "a:\\HOOKDRAW.CFG"               /* fallback: the L1/L2 card still works */
#define LOG_PATH   "a:\\NOVAHOLD.LOG"               /* same name on purpose: novahold's own suites
                                                     * read it, and running them against THIS
                                                     * binary is the KEYADDR=0 regression gate. */
#define LOADER_CARD "a:\\GX9LDR.BIN"                /* navv22: the second probe path of the
                                                     * card-gone watchdog (the one file every card
                                                     * that can boot this payload must carry). */

/* ===========================================================================
 * navv22: EXIT -- one release path, three new triggers, a trustworthy report
 * =========================================================================
 * The user's requirement (verbatim): "一旦我们不用 nova 的时候，我们得能回到相机的标准状态."
 *
 * The release itself was already in navv19 -- but only as three copies of the same sequence inside
 * hook_swap/entry (first-frame deadline, FRAMES/HOLD budget, Fn2) and with no way back when the
 * menu was stuck or the card was pulled.  navv22 puts the sequence in ONE function,
 * nova_release_run(), and gives it four callers:
 *
 *   EXIT_FN2    KEY_BACK in NAV.  navv19's behaviour, byte for byte: no notice, and the log keeps
 *               navv19's fields (a navv18/navv19 suite that presses BACK still compares equal).
 *   EXIT_MENU   SET on the "Exit NOVA" row (last row of the last page).  Full report + notice.
 *   EXIT_CARD   the card-gone watchdog: two consecutive failed opens of NOVAHOLD.CFG/GX9LDR.BIN
 *               two seconds apart.  Full report + notice, `cardgone=1`.
 *   EXIT_HARD   KEY_BACK + KEY_AFAE held together for >= EXIT_HARD_MS, independent of the menu
 *               (a hung menu cannot swallow it: the key word is read per exchange, and the
 *               watchdog task reads it too).  Full report + notice.
 *
 * THE ONE PHYSICAL CONSTRAINT (why the funnel is restored LAST):
 *   "restore everything, paint the notice, hold it ~2 s, then stop taking the screen over" cannot
 *   be reordered: the funnel site IS the takeover.  If it were restored before the notice, the
 *   camera's next exchange would overwrite the notice immediately.  So the release restores every
 *   other site first, paints the notice, keeps the funnel for EXIT_HOLD_MS, and restores the
 *   funnel last -- that restore is the moment the camera gets the screen back.  After it, st.done
 *   makes any stale B.W pass through and no key can re-take the screen; only a reboot/reinsert
 *   loads the payload again.  This ordering is asserted by test_navv22_exit.py.
 *
 * NO FILE I/O IN THE RELEASE PATH: nova_release_run()/nova_release_finish() write only RAM (the
 * notice goes into the frozen front buffer) and firmware code sites.  The log write stays in the
 * per-exchange service (hook_swap) / watchdog task, outside the release function -- the same split
 * navv19 uses for its final log, now enforced by a static check.
 *
 * UNINSTALL=1 (the fourth card): no hook, no paint, no takeover.  entry() restores any site this
 * project can still recognise as its own, puts the OSD plane and the two LUT sections into their
 * standard state, writes one log line and returns.  It is the "I want the camera factory-standard
 * again" card.
 * ========================================================================= */
#define EXIT_NONE   0u
#define EXIT_FN2    1u
#define EXIT_MENU   2u
#define EXIT_CARD   3u
#define EXIT_HARD   4u
#define EXIT_HOLD_MS 2000u       /* the on-screen confirmation, "about 2 seconds"               */
#define EXIT_HARD_MS 2000u       /* BACK+AFAE held together before the hard exit fires        */
#define EXIT_WD_TICK_MS   250u   /* watchdog task period when AWAY=0 (no file I/O on most ticks) */
#define EXIT_WD_TICK_MS_AWAY 10u /* navv36: the SAME task's period on an AWAY flight, so its own */
                                 /* per-tick key sample is a 100 Hz fallback (see AWAY_WD_TICK_MS) */
#define EXIT_WD_PROBE_MS 2000u   /* card probe every 2 s: "every N seconds"                   */
#define EXIT_WD_FAILS       2u   /* consecutive failures = the card is gone (debounced)       */
#define EXIT_WD_GRACE_MS  500u   /* a stalled hook hands the finish to the watchdog after this*/
#define EXIT_REP_MAX        8u   /* tracked sites: swap / OSD / OSD plane / mute / UI / LUT    */

/* ===========================================================================
 * navv28: AWAY -- the LUT pass-through mode (the project's original goal)
 * =========================================================================
 * WHY IT EXISTS.  Every payload up to navv26 holds the screen for the whole flight: hook_swap()
 * writes *idxp back with the index the firmware believes it swapped, so the camera's next frame is
 * never presented and our composed page stays up (reports/hw-flight-2026-12-06.md L1
 * idxflips=0).  The 3D LUT, meanwhile, lives in a display-chain section that our relay rewrites on
 * every firmware apply.  The consequence is a product hole, measured in
 * reports/lut-jpeg-test-2026-12-12.md: the operator NEVER SEES the LUT while the card is in,
 * because the frame the firmware drew is exactly the frame we froze.
 *
 * WHAT AWAY CHANGES.  With AWAY=1 the flight keeps every hook it needs and stops taking the
 * screen:
 *   - the swap site stays patched (it is how Fn2 reaches us, and a hook that returns 0 is the
 *     proven pass-through: the trampoline replays the two displaced instructions and the funnel
 *     continues -- the same path the release already uses for ever);
 *   - hook_swap() returns 0 on every exchange in the pass state: NO suppression, NO index
 *     rewrite, NO eglWaitClient, NO composition, NO frozen frame -- the camera's own live frame is
 *     what the LCD scans, so the LUT the firmware applies is finally visible;
 *   - the LUT engine is armed ONCE at install (LUTHOOK=1 + a validated a:\\NOVALUT.BIN), so the
 *     section is written flags=0x07 / value=0 / mode=7 with the card's 729 nodes before the first
 *     exchange, and the relay keeps it applied on every firmware push;
 *   - the OSD plane is deliberately NOT patched (OSDOFF is skipped: osdskip=1).  Nothing needs to
 *     be hidden, and "does the LUT still work with the OSD plane untouched?" is one of the two
 *     questions this delivery exists to answer on hardware.
 *
 * THE MENU.  A pass-through card must still be able to show its menu.  Fn2 (AWAYKEY) is a TAP
 * TOGGLE handled by a small state machine that reads the same key word the menu always read.
 *
 * NAVV31 -- WHY THE TAP HAD TO BE REBUILT.  navv28 decided the toggle on the RELEASE sample: the
 * menu entry needed TWO samples (one with the toggle bit set, one with it clear) and nothing at all
 * happened on the press.  On the card that made Fn2 look dead, for two independent reasons, both
 * reproduced against the RELEASED navv28 BIN by test_navv31_rootcause.py:
 *   1. the composition that IS the menu entry called the INSTALL-TIME pixel heuristic
 *      (front_looks_like_pixels(), written for pix_guard() to refuse a blank scan-out before the
 *      first paint).  In pass-through the buffer the panel scans is the camera's LIVE FRAME and the
 *      heuristic can refuse it -> away_try_menu() returned 0 -> the tap was swallowed without a
 *      trace.  It is now MEASURED (awaypix=) and never obeyed: rec_load() already validated the
 *      pointer pair, and the operator asked for the screen with a key press.
 *   2. the action needed the RELEASE sample, so a tap whose release sample was missed did nothing,
 *      and if the press was seen while the release was missed, away_hold stayed latched and the
 *      NEXT press was read as a 2 s hold -- navv28's first-version bug (release on the tap).
 * The detector is therefore built on the PRESS EDGE and on the MASKED BIT:
 *   pass --press-->  menu : one record read + the composition (BOTH scan-out buffers, AWAYBOTH=1)
 *   menu --press-->  pass : a state latch; the next exchange is let through and the camera paints
 *   either state, bit held >= EXIT_HARD_MS : EXIT_HARD, the ONE release path, with navv22's
 *                          "Restored: OK" notice (the pass state takes the screen for it first)
 * The bit is judged as a BIT (kw & away_key), never as a whole-word compare; the release only
 * re-arms the detector, so no release sample is needed to switch.  AWAYDB= adds samples to the
 * debounce on cards whose key word bounces (default 0: the first sample decides, because a press
 * that must be seen twice is exactly the fragility being removed).  A tap is a state change, not
 * per-frame work: no site is rewritten on a switch.
 * In PASS the summary is now rewritten every LOG_PERIOD_FRAMES exchanges (AWAYLOG=1) and every
 * state change leaves a one-line a:\\NAVAWAY.LOG beacon -- navv28 wrote nothing here, which is why
 * "Fn2 did nothing" and "the hook never ran" produced the same when=install card.
 *
 * NAVV34 -- WHY THE PASS FLIGHT SAMPLES THE KEY WORD FASTER THAN A FRAME.  The card log of
 * 2026-12-12 (navv31 BIN, GX9 card "LUT 柯达2383") read `suppressed=0 passed=200 keys=0` while the
 * operator pressed Fn2 twice and the CAMERA's own menu came up both times.  Two separate facts were
 * established against that exact BIN (reports/navv34-2026-12-12.md 2):
 *   1. THE PASS BRANCH DOES POLL -- once per exchange, the `p_peek32(cfg.keyaddr)` below.  Counting
 *      the loads of 0x062191A8 in unicorn gives exactly one per passed exchange (20 exchanges =>
 *      20 loads), so "the hook never read the key" is false for navv31 (and for navv28).
 *   2. `keys=` IS NOT THE POLL COUNTER.  keys= is st.keyev, and navv31 never incremented it on the
 *      AWAY path: a tap produced awaytap=+1 while keys= stayed 0.  `keys=0` therefore could not
 *      distinguish "the word never carried the press" from "the press was decoded and acted on".
 * And suppressed= was EXACTLY 0, so the menu never held the screen for even one exchange: the
 * detector never produced a tap, i.e. the once-per-exchange sample never saw the toggle bit.  In
 * PASS the camera's own UI task is LIVE (that is the mode) and it consumes the same key-scan word,
 * so a press shorter than one exchange (~43 ms on that card: 200 exchanges / 8.6 s) can be gone by
 * the time the swap hook samples it.  In the MENU state the camera's swap is suppressed, the same
 * press lasts many of our samples -- which is the asymmetry between navv26's `keys=66` and this
 * card's `keys=0`.
 * THE FIX (navv34, three parts, every one of them inert with AWAY=0):
 *   - a FAST SAMPLER task (KEYPOLL= ms, default 5, 0 = off) loads the one word every KEYPOLL ms and
 *     latches the press edge.  It reads MEMORY ONLY: no file, no pixel, no composition, no
 *     eglWaitClient -- the render callback's "zero file I/O" rule is untouched, and the sampler
 *     never decodes, never paints and never releases;
 *   - the hook stays the ONE place that decides: its per-exchange sample is merged with the sampler's
 *     latched edge (one synthetic HIGH sample), so the existing PRESS-EDGE detector fires exactly
 *     one tap although it was the sampler, not the swap, that saw the press.  The release is still
 *     the next exchange's real sample, so "tap in / tap out" and the 2 s hold are unchanged;
 *   - keys= now counts the press edges the detector decodes on the AWAY path (pass AND menu), so a
 *     pass flight's `keys=` grows with the operator's presses -- the counter finally answers the
 *     question it was read for.  awaykp=/awaypoll=/awayhit=/awayedge=/awayfed=/awaykw= make the
 *     next card decisive: awayhit=0 means the word never carried the bit (wrong or consumed word:
 *     awaykw= prints the words it DID see, so AWAYKEY= can be set from evidence), awayhit>0 with
 *     awaytap>0 means the fix works.
 *
 * WHAT DOES NOT CHANGE.  With AWAY=0 (the default) not one branch below is taken: the log, the
 * framebuffer, the firmware patch words, the CPU stores and the card files are navv26's, and
 * test_navv28_equiv.py compares them against the released navv26 BIN in nine scenarios.  AWAY
 * also IGNORES the FRAMES/HOLD budget and the first-frame deadline: a pass-through card is meant
 * to stay in pass-through (the explicit exits are Fn2-hold, the Exit NOVA row, the card-gone
 * watchdog and UNINSTALL), and a 300-exchange budget would silently turn the LUT off after five
 * seconds.
 * ========================================================================= */
#define AWAY_ACT_NONE      0u
#define AWAY_ACT_TAP       1u      /* navv31: a confirmed PRESS edge -- the menu toggles      */
#define AWAY_ACT_EXIT      3u      /* navv31: the press reached EXIT_HARD_MS -- the release  */
#define AWAY_DOT_WORD      0xFF00FFFFu   /* magenta, opaque: OSD word 0xRRGGBBAA, alpha low byte */

/* navv31: how many EXTRA agreeing samples a level needs before the detector believes it.  0 -- the
 * default -- means the FIRST sample decides: a press must never need a second sample, which is the
 * property navv28's two-sample protocol lacked.  AWAYDB=1..8 is the debounce a bouncing card can
 * ask for.  AWAY_MENU_MS bounds a refused composition's retry (per exchange, never a sleep).
 * AWAYBOTH paints BOTH scan-out buffers (which one the panel scans is not readable from here).
 * AWAYLOG=1 keeps the pass-mode summary and the a:\\NAVAWAY.LOG beacon (the watchdog writes it). */
#define AWAY_DB_MAX     8u
#define AWAY_MENU_MS    3000u
#define AWAY_BCN_PATH   "a:\\NAVAWAY.LOG"
#define AWAY_BCN_LEN    192u

/* navv34: the fast key sampler.  AWAY_KP_MS is the default period (KEYPOLL= overrides it, 0 = no
 * sampler at all); AWAY_KP_MAX_MS bounds the CFG value because a very long period is just the swap
 * poll again.  AWAY_KW_RING is how many DISTINCT nonzero key words the sampler remembers for the log
 * -- a diagnostic, so a card whose AWAYKEY mask is wrong can be fixed from the next card instead of
 * from a guess.
 *
 * navv37 -- THE PRIORITY IS THE BUG.  navv34/36 created this task (and the watchdog) with
 * itskpri 210/200.  The 2026-12-12 20:07 card proved what that costs:
 *     awaykptask=235 awaykpset=1 awayktcb=4 awayktlive=0 awayktask=0 awaywdpoll=0
 * -- acre_tsk() returned a legal id, the TCB at table[234] carried 'THRD', OUR entry and OUR
 * priority (awayktcb=4 is the PASS value, not a failure), and yet neither the sampler NOR the
 * watchdog ever executed a single loop iteration in a 52 s flight.  The kernel accepted the
 * T_CTSK (its check is 1..511) and the scheduler never ran it, so the usable range is smaller
 * than the API's.  The counter-evidence is upstream's own GX9 card loader, which creates ITS
 * long-lived background task -- one that provably does SD I/O on this camera -- with
 * itskpri 120 (out/muyky-audit/src/poc/gx9_ldr.c:1563-1573) and does its work BEFORE the
 * delay.  navv37 therefore uses 120 (sampler) and 125 (watchdog): both inside the range a
 * hardware-proven task uses, and both still far below the camera's UI task. */
#define AWAY_KP_MS      5u
#define AWAY_KP_MAX_MS  50u
#define AWAY_KW_RING    4u
#define AWAY_KP_PRIO    120
/* navv37: the watchdog's priority.  Same argument as AWAY_KP_PRIO: navv22..36 used 200, which
 * the same 2026-12-12 card shows was never scheduled (awaywdpoll=0 -- the tick's sample is
 * unconditional, so the only way it can be 0 is that nova_wd_tick() never ran). */
#define EXIT_WD_PRIO    125u

/* navv36: THE FALLBACK, AND WHY IT IS NOT GATED ON acre_tsk()'s RETURN ANY MORE.
 *
 * The 2026-12-12 18:29 card (navv34 BIN, reports/navv36-2026-12-12.md 2) came back with
 *   awaykptask=1 awaypoll=0 awayhit=0 awayedge=0 awayfed=0
 * over a 16.6 s flight in which the hook itself ran 401 times.  So acre_tsk() did NOT report a
 * failure -- it returned a positive task id -- and yet not ONE sample was ever taken: the task the
 * kernel acknowledged provably never executed its loop.  navv34's fallback was gated on
 * `!st.away_kptask`, i.e. on acre_tsk() having RETURNED <= 0, so that flight had no sampler at all.
 *
 * navv36 therefore stops believing the return value:
 *   - the WATCHDOG task samples on EVERY tick, unconditionally, whenever AWAY=1 (one volatile load);
 *   - the watchdog's period is AWAY_WD_TICK_MS (10 ms) for an AWAY flight instead of the 250 ms the
 *     card probe wants.  The probe, the grace timers and the beacon all keep their own rate limits,
 *     so the only thing that changes is how often the key word is read;
 *   - the sampler task keeps its 5 ms period, but its liveness is MEASURED (awayktlive=), and the
 *     TCB the id points at is CHECKED (awayktcb=) instead of trusted.  With AWAY=0 none of this
 *     runs and the watchdog period stays exactly 250 ms, which is what keeps an AWAY=0 flight
 *     byte-identical to navv34 (test_navv36_equiv.py).
 *
 * AWAY_KP_LIVE_MS: a sampler task that has not beaten for longer than this is reported dead.  It is
 * far longer than the 5 ms period (so a normal flight is never called dead) and far shorter than the
 * 16.6 s flight that exposed the bug (so the next card cannot be ambiguous). */
#define AWAY_WD_TICK_MS   10u
#define AWAY_KP_LIVE_MS  250u

/* navv38: how long a pending Fn2 tap may wait for the swap hook before the WATCHDOG closes the menu
 * on its own (defect 2).  It has to be far longer than one exchange (25-40 ms on the camera, and the
 * 5 ms sampler normally hands the latch over on the very next frame) and far shorter than the 2 s
 * hold, so "short press does not come back" can never be confused with "hold exits": 150 ms is four
 * frames at 25 ms and 30 sampler ticks. */
#define AWAY_MENU_STALL_MS 150u

/* navv42 DEFECT A -- THE OTHER HALF OF "ONE PRESS = ONE EVENT".
 *
 * navv34..40 sample the key word from a TASK every KEYPOLL ms, but `away_kp_note()` only ever looks
 * at the Fn2 TOGGLE bit: every other key (UP/DOWN/LEFT/RIGHT/SET) is decoded from the hook's own
 * ONE load per exchange.  That is a sampling loop with a 25-40 ms period, so
 *   * a tap shorter than one exchange has BOTH its press and its release between two samples and
 *     produces NO event at all -- the operator presses again, and again (report A: "when the page
 *     is one short, one press does not bring it up; I have to press several times");
 *   * and even a tap that straddles a sample only becomes an edge if the PREVIOUS sample happened
 *     to see the key up.
 * The sampler already reads the word 5-8x more often than the hook, so it now also remembers what
 * it saw: `away_kp_keys` is the OR of every non-toggle bit sampled since the hook last looked, and
 * the hook feeds it into the SAME edge decoder as a synthetic high sample.  One press = exactly one
 * edge; the follower release comes from the next real sample (0), so the next press is a new edge.
 *
 * AWAY_REP_DELAY_MS / AWAY_REP_MS are the "hold = keep paging" half: after 400 ms on the key the
 * direction keys repeat every 150 ms (report A: "if I hold LEFT I expect it to keep turning"), so
 * a tap is still one step and a hold is a run.  Only PREV/NEXT/UP/DOWN repeat -- never Fn2 (the
 * toggle, whose 2 s hold is the release), never SET (a repeat would re-apply/confirm) and never
 * BACK (whose 2 s hold is the same release). */
#define AWAY_REP_DELAY_MS   400u
#define AWAY_REP_MS         90u

/* navv42 (defect A, the other half): A 32-DEEP PRESS QUEUE, not a latch.
 *
 * The single latch `away_kp_press` could hold ONE press.  Two taps between two exchanges were one
 * event -- and on a card whose exchange takes ~180 ms (the 22:35 log measured 84 exchanges in
 * 15.455 s) that is the field report "I have to press several times to turn one page".  Upstream
 * NOVA solves the same problem with a small SPSC ring of press bitmaps (fw.c L197-245); this is the
 * same shape:
 *   producer   the 5 ms sampler (or the watchdog tick when KEYPOLL=0 -- exactly ONE producer in
 *              either configuration): compares the masked word with the PREVIOUS SCAN and pushes a
 *              bitmap on a 0->1 edge only.  `prev` is updated on EVERY scan, unconditionally, and no
 *              release is ever synthesised: a level that is already high is not an event, and the
 *              release is only what lets the next press be a 0->1.
 *   consumer   hook_swap, ONE pop per exchange.  A popped bitmap IS an edge event by construction,
 *              so the menu hands it straight to nav_key() and does not run it through the level
 *              detector again (that would have needed a synthetic release between two queued
 *              presses -- exactly what the upstream rule forbids).
 * A full ring drops the NEWEST press and counts it (awayqdrop=), so a flood costs events, never
 * corruption: head/tail are monotonic and the full test is on the entry count. */
#define AWAY_KPQ_N          32u                  /* power of two: the ring is indexed with & */

/* navv42 DEFECTS B/C: how long the menu waits for its own OSD transition before it is painted
 * anyway.  One frame is 25-40 ms and the tick is 10 ms, so 40 ms covers "the tick ran but was a
 * little late" and still lets a watchdog that is wedged (the 2026-12-12 card had awaywdpoll=0 for a
 * whole flight) cost the operator one frame instead of the menu. */
#define AWAY_OSDWAIT_MS     200u

/* navv42: the resident filter's self-heal budget.  The camera can rebuild its OSD plane at any time
 * (a mode change, a key, a menu of its own); while we hold the screen that rebuild puts the focus box
 * back.  The watchdog tick therefore RE-ASSERTS the off state, at most once per AWAY_OSD_FIX_MS so a
 * camera that fights us cannot turn the tick into a busy loop. */
#define AWAY_OSD_FIX_MS     100u
#define AWAY_OSD_RETRY_MAX  5u      /* consecutive failed transitions before the latch is dropped */

/* navv36: the kernel objects the TCB check reads.  Both are constants of the running firmware
 * (out/gx9_dec/03_program.bin, base 0x03E80000):
 *   0x03FC28E8  = the task-pointer table (acre_tsk's first-NULL search, and the table the create
 *                 writes back); its runtime value is 0x062107F4  (image word, read at runtime)
 *   TCB(id)     = table[id-1], and TCB+0x00 = 'THRD', TCB+0xD8 = the task entry, TCB+0xDC = pri.
 * The offsets come from the firmware's own TCB initialiser 0x03FC2A24 (ghidra gx9_b3e8), which is
 * also where GX80's upstream task_alive() reads 0xd8/4.  Every read is range-checked first: a garbage
 * id must never turn into a wild load. */
#define AWAY_TSK_TBL_PTR  0x03FC28E8u
#define AWAY_TCB_MAGIC    0x54485244u        /* 'THRD' -- the word the kernel writes at TCB+0 */
#define AWAY_TCB_OFF_FN   0xD8u              /* T_CTSK.task, copied verbatim by 0x03FC2A24    */
#define AWAY_TCB_OFF_PRI  0xDCu              /* T_CTSK.itskpri                               */
#define AWAY_RAM_LO       0x05000000u        /* the RAM window the key page also lives in    */
#define AWAY_RAM_HI       0x09000000u
#define AWAY_KP_SRC_TASK  1u                 /* the latch was raised by the sampler task      */
#define AWAY_KP_SRC_WD    2u                 /* ... by the watchdog's own per-tick sample     */

/* ===========================================================================
 * navv37: DEFECT 2 -- "the first boot after inserting the card does nothing, the second works".
 * ===========================================================================
 * The 2026-12-12 flights could not answer it because NOVAHOLD.LOG is opened write/TRUNCATE
 * (plat_gx9.c p_file_write: fs_open(mode 1,1)), so every boot overwrote the previous one -- and
 * the boot that FAILED is the one whose log matters.  Three things change here, all of them on
 * AWAY flights only (an AWAY=0 flight must stay navv36's byte for byte):
 *
 *   1 ROTATION.  Four slots, named NOVAHOLD.LOG / NOVAHOL1.LOG / NOVAHOL2.LOG / NOVAHOL3.LOG
 *     (8.3, no subdirectory -- PAYLOAD-RULES 6).  Slot 0 keeps the historical name so every
 *     existing log reader (and the operator's habit) still finds a log there.  A boot picks
 *     slot (boot#-1) % 4 from a small counter file a:\\NOVABOOT.DAT, so three consecutive boots
 *     leave three files and the FAILING boot is not overwritten by the one after it.
 *   2 boot#N.  Every line starts with "boot#<N> t_entry=<ms>", so the files are self-describing
 *     even after the slots wrap, and the entry time is preserved into the later (final) line.
 *   3 THE EARLIEST BEACON.  boot_beacon_write() already ran right after cfg_load(); it now runs
 *     there on the ROTATED path, so a boot that dies before install leaves a one-line file that
 *     proves entry() ran -- the "did it not run at all, or run and have no effect" split.
 *
 * The counter read/write is 8 bytes and swallows every error: a card that cannot keep it simply
 * restarts at slot 0 (boot#1) -- never a refusal, never a silent lie (the log says the number it
 * used).  AWAY=0 never opens either file.
 * ========================================================================= */
#define LOG_SLOTS        4u
#define BOOT_PATH        "a:\\NOVABOOT.DAT"
#define BOOT_MAGIC0      'N'
#define BOOT_MAGIC1      'B'
#define BOOT_MAGIC2      'T'
#define BOOT_MAGIC3      '1'
/* navv43 P1-2: THE UPSTREAM CARD-INSERT SILENCE.  fw.c:102 (CARD_SETTLE_MS = 4000) forbids NOVA
 * file access for FOUR SECONDS after a card insert, because the camera is still remounting.  Our
 * payload runs from the mount callback and reads at once; its retry windows totalled 600 ms (CFG)
 * and 1000 ms (LUT) -- which is why a first boot that lost the race fell back to the DEFAULTS and
 * did nothing visible (the "first boot no LUT" report).  navv43 keeps the fast path untouched (a
 * card that is ready is read exactly as before, so AWAY=0 stays navv42's byte for byte) and, only
 * when the first read has ALREADY failed, waits out the upstream 4 s gate before the retries. */
#define CARD_SETTLE_MS   4000u       /* fw.c:102: no NOVA file access for 4 s after insert      */
#define CFG_RETRY        3u          /* navv37: extra CFG reads before the defaults (defect 2) */
#define CFG_RETRY_MS     200u
#define LUT_RETRY        10u         /* navv37: extra a:\\NOVALUT.BIN reads (defect 2)          */
#define LUT_RETRY_MS     100u

#define V_UNINSTALL 3u

#define DEF_SETTLE_MS 3000u
#define DEF_FRAMES    300u                          /* suppressed exchanges before release */
/* navv19: the summary section of NOVAHOLD.LOG is rewritten every this many suppressed exchanges,
 * whether or not Fn2 is pressed.  A pure frame-count throttle in this file; it is NOT derived from
 * the NAVW10/NAVW11 event rings. */
#define LOG_PERIOD_FRAMES 200u
#define DEF_HOLD_MS   15000u                        /* ... or this many ms, whichever first */
/* navv17: the pure-RAM self-unload deadline.  If the FIRST display callback arrives this long
 * after install(), the payload restores every site and never takes the screen over.  This is a
 * late-frame guard, not a cross-boot fuse: it survives nothing (no battery, no reset, no hang). */
#define FIRST_FRAME_DEADLINE_MS 30000u
/* The panel's visible plane is 864x480 while NOVA's page is 720x480: measured on hardware
 * (PL0 w=864 h=480 in out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG, and the operator saw the page cover
 * about 80% of the screen).  ui.h:17 records the earlier decision to leave those 144 px alone, which
 * left a fragment of the firmware UI on the right edge.  PANELW=864 fills that strip with the page's
 * own background so the page reads as one surface; PANELW=0 restores the old behaviour. */
#define DEF_PANELW    864u    /* ON: the probe flight (2026-12-06) proved the panel shows the
                              * 864x480 plane 1:1 with no scaling -- the magenta frame at buffer x=864
                              * sits exactly on the screen edge, and filling 0..863 did NOT shrink
                              * anything (flight 4's shrink was a camera state, not the fill). */
#define U_BG_OSD      0x101013FFu   /* RGB(16,16,19) (ui.c:31 U_BG) through g_present's (c<<8)|a */
#define DEF_WAIT_MS   10000u   /* bounded wait for the scan-out record after the settle */
#define POLL_MS       250u
#define DEF_REPAIR     1u                       /* re-compose when the frozen frame is damaged */
#define DEF_RERENDER  0u                            /* 0 = paint once (see the header)     */
#define MAX_FRAMES    6000u
#define MAX_HOLD_MS   60000u
#define MAX_RERENDER  6000u
#define PROBE_N       60u

/* navv41 (defect 1): "it kicks me out to the firmware page after ~15 s".
 *
 * The 2026-12-12 hardware log says held_ms=15455 -- that is DEF_HOLD_MS (15000) plus the polling
 * granularity, i.e. the FRAMES/HOLD budget released the frozen page.  It only fired because AWAY=1
 * had been dropped by the CFG truncation (defect 0): an AWAY flight deliberately has NO budget.
 * Two independent fixes, so the two causes cannot line up again:
 *   1. the budget stays OFF on an AWAY flight (navv28 behaviour, unchanged);
 *   2. a card can now ask for a long hold: HOLDMAX= is the CEILING for HOLD= (default 30 min),
 *      replacing the hard MAX_HOLD_MS=60000 cap that made "HOLD=1800000" silently invalid.
 * HOLD_CEIL_MS is a sanity bound for the parser (24 h), not a policy. */
#define DEF_HOLDMAX_MS 1800000u                  /* 30 min: HOLDMAX= default              */
#define HOLD_CEIL_MS   86400000u                 /* 24 h:   the parser's outer bound        */

/* ---- the interaction contract (novanav) ----
 * KEYADDR=0 (explicit) means "no key word exists": the poll is behind `if (cfg.keyaddr)`, so not one
 * load is executed and the payload is novahold.  A configured address must be a word in the RAM
 * window; anything else is switched off (KEYBAD) instead of read, because a fault inside the swap
 * hook takes the GUI task down.  SEL= picks the row the page is COMPOSED with (0 = Language, the
 * novahold screenshot); it also gives the tests a full-page oracle for a partially repainted row.
 * No address-shaped guard constants here on purpose: key_setup() tests the top six address bits, so
 * neither 0x04000000 nor 0x40000000 (a project red line) exists in the image as a constant. */
#define MAX_KEYADDR   0xFFFFFFFFu
#define MAX_SEL       31u      /* navv10: the camera page has 32 rows (SEL= is a knob) */

/* ---- EDIT mode (navanav) ----
 * Two modes, one key word.  NAV is novanav's selection move; SET latches the selected row and EDIT
 * cycles its value with menu.c:123-131 change()'s arithmetic (a wrap, not a clamp: `% nch`).
 * SET confirms, BACK cancels (the value read at SET is restored and repainted), and only a BACK in
 * NAV releases the hold.  Mask 0 is still "this key does not exist", so a card can ship SET-less.
 * The state is file-scope (not inside hstate) on purpose: the test reads nav_mode / nav_edit_row
 * straight out of RAM, i.e. the live mode, not the log snapshot taken at install/release. */
#define MODE_NAV      0
#define MODE_EDIT     1
int nav_mode;                                /* 0 = NAV, 1 = EDIT                                  */
int nav_edit_row;                            /* the row SET locked; -1 outside EDIT                */
/* navv38: the two one-shot requests the menu produces here and the swap hook consumes:
 *   nav_back_want  SET saved a strength/percentage row with AUTOBACK=1 -> leave the menu (defect 3)
 *   nav_confirm_bad the commit refused (a toast said why), so AUTOBACK must NOT fire and steal it
 *   nav_abandons   EDIT sessions the menu left without painting (Fn2 = Back = cancel-and-leave)   */
static int nav_back_want;
static int nav_confirm_bad;
static int nav_abandons;
int nav_edits;                               /* UP/DOWN steps in EDIT that changed a value          */
int nav_fullval;                             /* value index of the last FULL page composition      */
static int nav_edit_orig;                    /* the value at SET, restored by BACK (cancel)          */
static int nav_editbands;                    /* bands those value repaints recomposed (log)          */
/* navv8: the mode is VISIBLE now, so its repaints are a third path with their own counters, and the
 * hint row carries a short-lived message.  All declared here because compose() -- which resets them
 * -- is far above the code that sets them. */
static int nav_toast_left;                   /* frames left of the hint-row toast (0 = none)          */
static int nav_wrap_hinted;                  /* the "list wraps" notice was shown in this EDIT session */
#define TOAST_FRAMES 24                      /* ~1 s: the release paths already assume 24 fps         */
static u32 nav_seal_rc;                      /* navv6: payload_verify() verdict (0 = sealed, 1 = old format) */
/* navv10: 10 pages in REAL=1 (navv9's 9 + the camera page), 9 in REAL=0.  navv11: 13 pages in
 * REAL=1 (navv10's 10 + camera page 9 + preview camera pages 2/3), 9 in REAL=0.  The CFG range
 * stays the maximum so PAGE=10..12 is accepted with REAL=0 and refused by ui_set_page() instead of
 * by the parser. */
#define MAX_PAGE      12u

/* ---- the measured key word (2026-12-07, eight hardware dumps) ----
 * 0x062191A8 is the first word of the firmware's key-scan structure.  It read 0 in five idle dumps;
 * holding UP gave 0x08, DOWN 0x10, MENU/SET 0x1000 and AE-LOCK 0x400, and only +0x00/+0x01 of the
 * 0x50 bytes around it moved -> one clean "currently held" mask word, not a counter or a queue.
 *   [O] KEYADDR 0x062191A8, KEY_UP/DOWN/SET/AFAE measured.
 *   [D] KEY_BACK 0x80 = upstream GX80's K_FN2 (repo/developer/src/plat.h:45) -- NOT measured on the
 *       GX9; it is a default the card can override, and the log prints the value actually in force.
 * READ ONLY: this word is the firmware's key state.  Writing it would fake a key press; nothing in
 * this payload writes it, and test_novanav_keys.py K9 hooks memory WRITES for the whole session and
 * asserts zero.
 * Holding a key keeps the bit set, so "the word changed" fires on press and release only: no repeat.
 * If a later round wants press-and-hold scrolling it has to time it here with p_ticks() (reports/
 * novanav.md 6.5 names the exact insertion point) -- the firmware gives no key-repeat event. */
#define DEF_KEYADDR   0x062191A8u
#define DEF_KEY_UP    0x00000008u
#define DEF_KEY_DOWN  0x00000010u
#define DEF_KEY_SET   0x00001000u
#define DEF_KEY_BACK  0x00000080u
#define DEF_KEY_AFAE  0x00000400u

#define SAMPLES       2048u
#define ALPHA_PCT     90u

#define C_MAGENTA RGB(0xFF, 0x00, 0xFF)

#define V_REFUSE    0u
#define V_HOOKED    1u
#define V_PROBEONLY 2u
/* navv49: the fused boot.  Deliberately its own value, not a REFUSE: a refusal means "this card
 * asked for something and the gate said no", while this means "the card has proved it cannot run
 * without resetting the camera, so this boot installs nothing at all".  loader_status.ret carries
 * it, and the card root carries a:\\NOVAFUSE.TXT. */
#define V_FUSE      4u

/* why codes: 0x1x = the frame/record we were given, 0x2x = the mechanism we were going to install.
 * 0x11-0x15 and 0x21-0x28 are DISPHOLD's (same meaning); 0x16 is NOVAUI's pixel guard. */
#define WHY_SCR     0x11u     /* not one of the two screen entries                     */
#define WHY_REC     0x12u     /* S is not a plausible pointer                          */
#define WHY_GEOM    0x13u     /* w/h/stride/index/buffers inconsistent                 */
#define WHY_PAIR    0x14u     /* the pair is not the measured {0x09DB0800,0x09A2C800}   */
#define WHY_RANGE   0x15u     /* outside the RAM window / would touch 0x40000000       */
#define WHY_PIX     0x16u     /* the front buffer does not look like pixels (guard)     */
#define WHY_FUNNEL  0x21u     /* the funnel, its literal or its neighbour changed      */
#define WHY_SLOT    0x22u     /* the loader slot or the 104 B stub padding is not ours */
#define WHY_SITE    0x23u     /* the hook site's own bytes changed                     */
#define WHY_BLOB    0x24u     /* the embedded stub blob is not the shape we expect     */
#define WHY_ENC     0x25u     /* the B.W could not be encoded / decoded back           */
#define WHY_READBK  0x26u     /* stub read-back mismatch                               */
#define WHY_VERIFY  0x27u     /* site read-back mismatch (original restored)           */
#define WHY_THUMB   0x28u     /* a firmware entry would be called even (ARM state)     */
#define WHY_GUARD_SITE  0x2Au /* navv47: a guarded site holds a word that is NOT ours  */
#define WHY_GUARD_RB    0x2Bu /* navv47: the guard's restore did not read back         */
/* navv41 (defect 0): the CFG on the card was LONGER than the read buffer, so its tail was not
 * applied.  The 2026-12-12 flight is what "not applied" cost: AWAY=1 fell off the end and the LUT
 * never lit.  A clipped card is now REFUSED instead of half-run -- the failure is loud, and the
 * log prints cfglen=/cfgmax= so the operator can size the file.  (0x29 is outside the retired
 * fuse range on purpose: the 0x3x codes stay unused so a grep can still prove no fuse survives.) */
#define WHY_CFGCLIP 0x29u     /* NOVAHOLD.CFG filled the read buffer: tail NOT applied  */
/* navv17: 0x3x = the two pre-install gates that SURVIVED the fuse removal.  The numbers are the
 * navv15 ones on purpose (0x32 SAFE, 0x33..0x36 IDGATE); 0x31 and 0x37..0x3C were the fuse and are
 * deliberately not defined any more, so a source grep can prove no fuse refusal survives.
 * `refuse=` names the gate: "-" / safefile / idgate.  There is no "fuse" spelling. */
#define WHY_SAFEFILE  0x32u   /* A:\GX9SAFE.TXT is on the card                               */
#define WHY_IDG_FW    IDG_WHY_FW      /* 0x33: the firmware version word is not 0x0151/0x0154  */
#define WHY_IDG_STR   IDG_WHY_STR     /* 0x34: "DC-GX9" is not at 0x03F1C020                   */
#define WHY_IDG_SITE  IDG_WHY_SITE    /* 0x35: a site this flight will patch is not its original */
#define WHY_IDG_HOOK  IDG_WHY_LOADER  /* 0x36: 0x0407D030 is neither known word                */

/* rel= codes: the verdict of the release-path restore.  The 4 original bytes are written, cache-
 * synced and READ BACK; a mismatch is reported instead of hidden, and the trampoline is never
 * wiped by it (see unhook()). */
#define REL_OK       0x00u    /* original bytes back and read back                       */
#define REL_READBK   0x41u    /* the write-back did not read back as FUNNEL_ORIG         */
#define REL_NOTOURS  0x42u    /* the site did not hold OUR patch word: not touched       */
#define REL_NONE     0x43u    /* nothing was patched: nothing to put back                */

extern const u8 stub_h_blob[], stub_h_blob_end[];
#define STUB_H_HOOK_OFF   0x24u
#define STUB_H_SITE_OFF   0x28u
#define STUB_H_CONT_OFF   0x2Cu

#define THUMB(fn) (((u32)(void *)(fn)) | 1u)

/* ---------------------------------------------------------------------------
 * state (one copy of what NOVAUI kept in its cfg_t and DISPHOLD in hstate)
 * ------------------------------------------------------------------------- */
typedef struct {
    u32 magic;
    u32 frames;                  /* exchanges routed through the hook            */
    u32 suppressed;              /* exchanges turned into a no-op                */
    u32 skipped;                 /* exchanges the hook let through (bad record)  */
    u32 eglw;                    /* eglWaitClient calls                          */
    u32 rerenders;               /* full page re-renders inside the hook         */
    u32 rr;                      /* suppressions left until the next re-render   */
    u32 intact_n, intact_ok;     /* frozen frame still ours on the sample grid   */
    u32 repairs;                 /* damaged samples re-composed instead of logged */
    u32 cleaned;                 /* previous flight's stub RECYCLED in place (never wiped)      */
    u32 sitew;                   /* the funnel word read at install (log sitew=)                 */
    /* navv47 BOOT GUARD (nova_boot_guard()):
     * guard= 0 = every guarded site held its analysed original (nothing was written);
     *        1 = a previous flight's patch was found on >= 1 sites and put back;
     *        2 = a site held a word that is NOT ours: the flight is refused, zero bytes written.
     * stale= how many sites were really restored and read back; gwhy= WHY_GUARD_* (0 when the
     * guard is clean), gsite=/gsitew= the site that stopped a refusal and the word it held. */
    u32 guard, stale, gwhy, gsite, gsitew;
    u32 rel;                     /* release restore verdict (log rel=: 0 / 0x4x)                 */
    u32 waited;                  /* ms spent polling for the scan-out record */
    u32 idxflip;                 /* times the record's front index differed from the latched one */
    u32 hb[BANDS];               /* g_band_hash of each composed band (log)       */
    u32 hb_osd[BANDS];           /* hash of what we actually left in the framebuffer */
    u32 rep_bands;               /* bands re-composed (band-level repair)          */
    u32 keyword;                 /* last key word read (latched at install, then per exchange) */
    u32 keyev;                   /* decoded key events (press edges that hit a configured mask)  */
    u32 keyreads;                /* p_peek32(KEYADDR) calls made by the per-exchange poll        */
    u32 redraws;                 /* two-row repaints (a move that actually changed the selection)*/
    u32 navbands;                /* bands recomposed by those repaints                            */
    u32 fullsel;                 /* sel of the last FULL page composition (log: fullsel=)         */
    /* navv3: the page model.  A page flip and a list-window scroll both change EVERY row, so both
     * recompose and are counted apart from the two-row repaint -- the log has to be able to say
     * which of the three paths a key press took. */
    u32 pagesw;                  /* page flips (KEY_PREV / KEY_NEXT)                              */
    u32 scrolls;                 /* selection moves that scrolled the visible window              */
    u32 fullpage;                /* page of the last FULL page composition (log: fullpage=)       */
    /* navv4 defect A: a page key decoded in EDIT is deliberately ignored (the locked row must stay
     * on screen).  Counted apart from keyev so the log can show "the key was seen and blocked",
     * not "the key was never decoded" -- the regression asserts this number. */
    u32 pageblocked;             /* page-key presses ignored because the mode is EDIT             */
    /* navv8: the EDIT mode is visible, so entering/leaving it and the hint-row toasts are their own
     * repaint paths.  The log distinguishes them from a value step (nav_editbands) so a regression
     * can say WHICH path a key press took, not merely that pixels moved. */
    u32 modebands;               /* bands recomposed by a MODE change (row frame + hint words)    */
    u32 hintbands;               /* bands recomposed by a hint-row repaint (toast on / toast off)  */
    u32 toasts;                  /* hint-row toasts shown ("First page", "Read-only row", ...)     */
    /* navv4 OSDOFF: requested (CFG), actually armed at install, and the last install code.  The
     * "armed" bit is sticky for the log so osdoff=1 still names what the flight asked for after
     * the release path has already disarmed it; osdarm= is the live state. */
    u32 osdreq;                  /* CFG OSDOFF (0/1)                                            */
    u32 osdoff;                  /* 1 = osd_off_install() succeeded                            */
    u32 osdarm;                  /* 1 = the filter is armed right now                          */
    u32 osdst;                   /* last OSD_* status code (0 = ok)                            */
    /* navv5 MUTEKEY: the card's request, the outcome (0 = never patched / 1 = patched / 0x4x =
     * refusal code), the site's own 4 bytes as read, the read-back verdict and whether the release
     * put the original bytes back.  mute= is sticky for the flight (it names what was installed);
     * mutel= is what the release achieved. */
    u32 mutereq;                 /* CFG MUTEKEY (0/1/2)                                        */
    u32 mute;                    /* 0 / 1 / 2 / MUTE_WHY_* (log mute=)                         */
    u32 mutest;                  /* the site's original 4 bytes (log mutest=)                  */
    u32 muteq;                   /* 1 = the patched word read back (log muteq=)               */
    u32 mutel;                   /* 1 = release restored the original bytes (log mutel=)       */
    u32 mutemask;                /* navv7: the bits MUTEKEY=2 swallows (log mutemask=)         */
    /* navv7 IMPROVEMENT 1: the SMP sync evidence.  smpcfg= is what the card asked for, actlr= is
     * the ACTLR word read at entry (Cortex-A7 bit 6 = SMP), smpbit= that bit, and the three
     * counters are live from smp_sync.c: smpsync= broadcast publishes, smplock= IRQ_LOCK/IRQ_RESTORE
     * pairs, smplocal= publishes that took the SMPSYNC=0 local-only fallback. */
    u32 smpcfg;                  /* CFG SMPSYNC (0/1)                                          */
    u32 actlr;                   /* ACTLR as read at entry                                      */
    u32 smpbit;                  /* (ACTLR >> 6) & 1: 1 = the A7 is in SMP mode                */
    u32 t0, done, logged_entry, logged_final;
    u32 logper;                  /* navv19: frames until the next periodic summary rewrite        */
    /* navv17: armed = install() succeeded; late = the RAM first-frame deadline fired and every
     * site was restored without ever suppressing an exchange. */
    u32 armed, late;
    u32 patched, orig, stub_len;
    u32 rec, surf, idx, stride, w, h, front, back;
    u32 h_exp, composed, h_band;
    u32 why, verdict;
    /* navv12: the UI-task hook's install verdict (0 = not requested, 1 = armed, 0x5x = refused).
     * uirecv/uijobs/uiwk/uiwo/uitest/uiself are read live from ui_queue.c when the log is built. */
    u32 uihook;
    /* ---- navv22: EXIT ------------------------------------------------------------------------
     * req        a trigger asked for the release (EXIT_*), consumed by nova_exit_service()
     * req_t      tick the request was latched (the watchdog's stalled-hook grace)
     * exiting    1 = the notice is up and the funnel is still ours; 2 = finished
     * released   1 = every site is back, the funnel included; the hook is pass-through for ever
     * exit_reason which trigger (EXIT_*) -- names the log line and whether a notice is painted
     * exit_due   tick the ~2 s notice ends and the funnel is restored
     * rn/rbad/rok the read-back report: tracked sites, mismatches, verdict
     * cardgone   1 = the watchdog decided the card is gone
     * wdfail     consecutive failed card probes (0..2)
     * wdtask     acre_tsk() id, 0 = not created; wdreq = the card spelled EXITWATCH
     * wdnext     tick of the next card probe
     * cardprobe  navv46: card probes really performed (log cardprobe=, AWAY block).  On an AWAY
     *            flight this MUST stay 0: the tick opens no file there, which is the root-cause fix
     *            of reports/navv46-2026-12-13.md.  AWAY=0 keeps the probe and does not print it.
     * wdruns     watchdog ticks (log wdruns=)
     * hard_since tick BACK+AFAE were first seen held together (0 = not held)                    */
    u32 exit_req, exit_req_t, exiting, released, exit_reason, exit_due;
    u32 rn, rbad, rok, cardgone, wdfail, wdtask, wdreq, wdnext, wdruns, cardprobe;
    u32 hard_since, hardheld;   /* the combo latch; 0 ms was a valid tick, so a flag */
    u32 lutinst;                 /* 1 = this flight installed the LUT hook (report scope)       */
    u32 last_hook;               /* p_ticks() of the last hook_swap entry (watchdog grace)      */
    /* ---- navv28: AWAY (LUT pass-through) ----------------------------------------------------
     * away      1 = the flight is ARMED in pass-through (cfg.away && the hook installed).  Set
     *           once, after install(); nothing clears it (a release ends the flight).
     * away_menu 1 = the operator tapped Fn2 and the menu holds the screen (navv26 behaviour).
     *           This is the ONE bit the toggle changes besides the counters.
     * away_key  the toggle mask, latched at install (cfg.awaykey, or key_back & ~key_afae).
     * away_hold/away_held/away_idle  the tap-vs-hold state machine: a key held from BEFORE install
     *           is never an event (away_idle waits for the first idle word); the action happens on
     *           RELEASE, so a tap (menu toggle) and a hold >= EXIT_HARD_MS (exit) never collide.
     * apass=    exchanges really let through; asupp= exchanges the MENU suppressed; the sum is
     *           frames=, which makes "AWAY suppresses nothing" a number, not a promise.
     * away_lut/away_lutw  the one auto-arm: 1 = the Looks page's On/Card state was applied at
     *           install (the section is written then), and the LUT_OK / 0x6x verdict.  A card
     *           without a validated a:\\NOVALUT.BIN leaves both 0 and writes no section byte.
     * away_dotn the AWAYDOT marker paints (2x2 pixels in the buffer the next swap scans).        */
    /* navv31: the detector's state, deliberately separated from the release path.
     * away_raw   the MASKED level of the last sample (0/1): the only thing compared, bit-wise
     * away_cnt   consecutive samples that agree with away_raw (the debounce counter)
     * away_lvl   the debounced level; it flips only after away_cnt reaches st.away_db
     * away_arm   1 = the next press edge is an event (cleared by the press, set by the release)
     * away_hold  1 = a press is down and its hold timer runs (the hold/exit decision lives here)
     * away_press_t  p_ticks() of the press that opened the window
     * away_fn2ms    the last press's measured duration (log awayfn2=)
     * away_tap/away_seen  taps decoded / press edges seen.  A press seen while away_arm==0 is
     *            counted in away_seen and never acted on -- that is "held at install".
     * away_pix   the pixel heuristic's verdict on the tap's buffer (0 = it would have passed).
     *            MEASURED, never obeyed: see away_try_menu().
     * away_db    AWAYDB latched at install;  away_bcn 1 = a beacon line is pending
     * away_both  taps that painted BOTH scan-out buffers (AWAYBOTH=1)
     * away_pass/away_supp  frames let through / frames the MENU suppressed (apass=/asupp=) */
    u32 away, away_menu, away_key;
    u32 away_raw, away_cnt, away_lvl, away_arm, away_hold, away_press_t, away_fn2ms;
    u32 away_sw, away_pass, away_supp, away_ent, away_ex, away_bad, away_tap, away_seen;
    u32 away_lut, away_lutw, away_lutsrc, away_dotn, osdskip, away_pix, away_db, away_bcn, away_both;
    /* navv43 P0-4 -- THE FILM SET REQUEST.  THE SWAP HOOK MAY NOT TOUCH THE CARD.
     *
     * On navv42 a SET on the film page did everything in hook_swap(): p_fopen()/p_fread() of
     * a:\NOVALU<n>.BIN (2 948 B), the section write, then film_cfg_write_look() -> read
     * a:\NOVAUI.CFG + p_file_write() + read-back -- all inside the display exchange callback, with
     * no timeout and no task.  The operator has already had one freeze of exactly that shape
     * (frozen picture, write lamp on, battery out: 2026-12-12 20:15, ledger T338).  navv43 splits
     * it: the hook LATCHES this request (three stores), the watchdog task does the I/O, and every
     * card call has a 200 ms budget.
     *
     *   filmwant   1 = a SET is waiting for nova_wd_tick()
     *   filmlook   the grid cell the cursor was on when SET was pressed (pending_look)
     *   filmcfg    1 = also persist LOOK=/LUTSTR= to a:\NOVAUI.CFG once the table switched
     *   filmpend   requests latched by the hook            (log filmpend=)
     *   filmapply  requests that switched the table        (log filmapply=)
     *   filmcfg_n  CFG rewrites that succeeded             (log filmcfg=)
     *   filmread_ms last read's measured duration          (log filmread_ms=)
     *   filmto     requests that hit the 200 ms budget     (log filmto=)
     *   lutrt      1 = the last read failed or timed out and the ORIGINAL table was kept (lutrt=) */
    u32 filmwant, filmlook, filmcfg, filmpend, filmapply, filmcfg_n, filmread_ms, filmto, lutrt;
    u32 away_want, away_due;       /* a tap asked for the menu; retried per exchange, never slept */
    /* navv34: THE FAST SAMPLER'S STATE.
     * away_kp_press  1 = a press edge a sampler saw and the hook has not consumed yet
     * away_kp_lvl    the sampler's own raw level (its edge detector: 0 -> 1 latches, 1 -> 0 re-arms)
     * away_kp_polls/away_kp_hits/away_kp_edges  samples taken / that saw the toggle bit / edges
     * away_kp_fed    latches the hook turned into a synthetic sample (log awayfed=)
     * away_kw[]      the last AWAY_KW_RING DISTINCT nonzero words (log awaykw=): the evidence a
     *                wrong AWAYKEY mask is corrected from;  away_kw_n  how many slots are used
     * away_kptask    acre_tsk() id of the sampler task; 0 = not created (AWAY=0, KEYPOLL=0, or the
     *                kernel refused -- in that last case nova_wd_tick() samples instead)
     *
     * navv36: THE SAME SAMPLER, BUT WITHOUT TRUSTING acre_tsk().
     * away_kp_rc      the RAW signed acre_tsk() return (log awaykptask=), never masked to a bit:
     *                 the card of 2026-12-12 printed 1 and still had no sampler, so the number is
     *                 kept as evidence instead of being collapsed into "created"
     * away_kp_taskpoll  samples taken BY the sampler task -- its heartbeat, and the only counter the
     *                 watchdog task cannot move (awaypoll= is both producers)
     * away_kp_last    p_ticks() of that heartbeat; away_kp_live = it is younger than AWAY_KP_LIVE_MS
     * away_kp_tcb     0 = no id / 1 = not in the task table / 2 = table entry is not a TCB /
     *                 3 = TCB is a task but not OURS (entry/priority differ) / 4 = the kernel's own
     *                 record of this flight's sampler task, verified field by field
     * away_kp_wd      samples taken by the watchdog tick (log awaywdpoll=)
     * away_kp_src     which producer raised the pending latch (AWAY_KP_SRC_*), so the log can say
     *                 whether the tap that opened the menu came from the task or the fallback
     * away_kp_wdfed   latches the WD produced and the hook consumed (log awaywdfed=) */
    u32 away_kp_press, away_kp_lvl, away_kp_polls, away_kp_hits, away_kp_edges, away_kp_fed;
    u32 away_kw[AWAY_KW_RING], away_kw_n, away_kptask;
    u32 away_kp_rc, away_kp_taskpoll, away_kp_last, away_kp_tcb, away_kp_wd, away_kp_src, away_kp_wdfed;
    u32 away_kp_live;
    u32 away_kp_at;                /* navv38: p_ticks() of the pending latch (the stall detector) */
    /* navv42 (defect A): the 32-deep PRESS QUEUE and the hold-repeat state.
     *   away_kpq       the ring of press BITMAPS (one element per 0->1 edge of the non-toggle keys)
     *   away_kpq_head  producer cursor; away_kpq_tail consumer cursor (monotonic, & (N-1))
     *   away_kpq_prev  the masked level of the PREVIOUS scan -- updated on every scan, which is what
     *                  makes "already down" not an event and a queued press a single edge
     *   away_kpq_push/drop/pop  edges queued / dropped (ring full) / delivered to nav_key()
     *   away_rep_bits  the direction keys held on the previous exchange (0 = nothing held)
     *   away_rep_t     p_ticks() of the first exchange that saw THIS press
     *   away_rep_last  p_ticks() of the last repeat emitted
     *   away_rep_n     repeats emitted (log awayrep=) */
    u32 away_kpq[AWAY_KPQ_N];
    u32 away_kpq_head, away_kpq_tail, away_kpq_prev, away_kpq_push, away_kpq_drop, away_kpq_pop;
    u32 away_rep_bits, away_rep_t, away_rep_last, away_rep_n;

    /* navv38: THE FOUR MENU/OVERLAY FACTS THIS DELIVERY EXISTS FOR.
     *   osdmenu  1 = OSDMENU=1 AND osd_off_install_menu() succeeded: the camera's visibility applier
     *            is patched in MENU-SCOPED mode, so the OSD planes are hidden only while OUR menu
     *            holds the screen.  0 (AWAY=0, OSDMENU=0, or any refusal) = that whole path is never
     *            touched, which is what keeps an AWAY=0 flight navv36's byte for byte.
     *   osdwant  1 = the menu holds the screen and wants the camera's OSD planes out of the way
     *   osdon    1 = the planes are forced off right now (what this flight actually achieved)
     *   osdpending  1 = a transition is queued for the watchdog task (one attempt, never a retry storm)
     *   osdsw    hide/show transitions the watchdog completed (log osdsw=)
     *   osdms    the last osd_off_menu_hide()/show() status (log osdms=; 0 = OSD_OK)
     *   osdfail  transitions that did NOT verify (log osdfail=)
     *   awayclose menu -> live-view transitions of any kind (log awayclose=)
     *   awaywdc  ... of which the WATCHDOG completed because the swap hook could not consume the tap
     *            (the camera stopped swapping while our menu was up: defect 2's hardware shape)
     *   awayedit Fn2 taps that arrived while our menu was in EDIT (log awayedit=)
     *   lookoff  1 = the look is off right now (the status line's "Look off" badge was drawn)     */
    u32 osdmenu, osdwant, osdon, osdpending, osdsw, osdms, osdfail;
    /* navv42 (defects B/C): WHEN the request was raised and whether it was already serviced.
     *   osdgen     bumped by every nav_menu_open()/nav_menu_close(); the tick compares it after the
     *              one attempt, so a request that arrived WHILE the transition was running is served
     *              on the next tick instead of being lost -- and a transition that FAILED is not
     *              retried for ever (the generation did not move: navv38's no-storm rule).
     *   away_opent p_ticks() of the open request: the presentation gate's deadline
     *   away_osdwait  exchanges we did NOT paint because the transition was still queued (log) */
    u32 osdgen, away_opent, away_osdwait;
    /* navv42: osdretry = consecutive failed transitions (bounded, never a storm);
     * osdlate = the page was painted although the plane was still on (the bound expired);
     * osdfix = times the resident filter re-asserted the off state; osdfix_t = its rate limit. */
    u32 osdretry, osdlate, osdfix, osdfix_t;
    /* navv43 P1-3: exponential heal backoff 1 -> 2 -> 4 -> 8 ticks (capped at 8).  A flicker is
     * caught within one tick; a camera that keeps rebuilding its OSD cannot make us hammer the
     * applier every tick.  osdfix_back is the shift in force (0..3). */
    u32 osdfix_back;
    /* navv43 P1-2: how many ms the first-boot card settle actually waited (log cardsettle_ms=). */
    u32 cardsettle_ms;
    u32 awayclose, awaywdc, awayedit, lookoff;
    /* navv37 (defect 1): the WATCHDOG task's own creation record.  navv36 could not answer "was
     * the fallback task even created?" -- the log only had awaywdpoll=0, and that is equally
     * consistent with "never created" and "created but the tick never ran".  These three fields
     * split the two: wd_rc = the RAW signed acre_tsk() return, wd_tcb = the same 0..4 TCB verdict
     * the sampler gets (verified against nova_wd_task/EXIT_WD_PRIO), wdruns = the number of
     * nova_wd_tick() calls -- the tick counter itself, which the AWAY=0 log has always documented
     * ("log wdruns=") and never printed. */
    u32 wd_rc, wd_tcb;
    /* navv45: 1 = nova_wd_task()'s body was entered at least once (log wdboot=, AWAY block only).
     * navv45 sleeps before the first tick, so wdruns=0 alone would again mean two things; this
     * field separates "never scheduled" from "scheduled, slep, never woken". */
    u32 wd_booted;
    /* navv37 (defect 2): LUTPRE outcome -- 0 = not asked/not done, 1 = the early section write
     * succeeded, 2 = the early write failed (no section byte changed), 3 = it was rolled back
     * because the engine hook did not install (the section is back in its standard off state). */
    u32 lutpre;
} hstate;

typedef struct {
    u32 hook, frames, hold_ms, settle_ms, wait_ms, panel_w, probe, draw, intact, pattern, inv, rerender, repair, keys, file;
    /* novanav: the key word, its five masks, and the row the page starts on */
    u32 keyaddr, key_up, key_down, key_set, key_back, key_afae, sel0, keybad;
    /* navanav: the four start values (the analogue of SEL=, and the full-page oracle knob) */
    u32 val0, val1, val2, val3;
    /* navv3: the page keys (0 = off, because the GX9's left/right masks are not measured) and the
     * page the payload opens on (the full-page oracle knob PAGE=, like SEL= and VALn) */
    u32 key_prev, key_next, page0;
    /* navv4: OSDOFF=1 clears the camera OSD plane (AF grid/arrows) on the LCD output while our
     * frame stays up; 0 is the default and installs nothing, so the v3 display path is untouched. */
    u32 osdoff;
    /* navv5: MUTEKEY=1 overwrites ONE 4-byte function entry (0x041B4EE4) with `movs r0,#1; bx lr`,
     * so the camera's key path stops freezing the display on every press; 0 is the default and
     * touches nothing at all (not even a read), so navv4's flight is the flight this ships.
     * navv7: MUTEKEY=2 is the SELECTIVE filter (mute_key2.c): the 0x041B5C2C BL is redirected to a
     * thunk that clears just MUTE_MASK's bits in the 0x062191F8 key record before it is published. */
    u32 mutekey;
    u32 mutemask;                /* navv7: MUTEKEY=2's bit mask (only read when mutemask_set)   */
    u32 mutemask_set;            /* 1 = MUTE_MASK= was spelled in the CFG                        */
    u32 smpsync;                 /* navv7: SMPSYNC= (1 = broadcast publish, the default)         */
    /* navv38: the three knobs of this delivery.  All three are no-ops for an AWAY=0 flight.
     *   AUTOBACK=1  (default) SET that SAVES a strength/percentage row also leaves the menu, so the
     *               operator is back on the live view with the picture he just chose.
     *   OSDMENU=1   (default) an AWAY flight patches the camera's visibility applier in MENU-SCOPED
     *               mode: the camera's OSD planes are forced off while our menu holds the screen and
     *               put back from the camera's own state when it goes away (defect 1: the AF frame
     *               was painted ON TOP of our page, because the OSD plane is composited above the
     *               plane we compose into, and navv28..36 deliberately left it alone).
     *   LOOKBADGE=1 (default) the status line says "Look off" while the look is off (rung 0 or the
     *               section's mode 0), so a 0 % picture is never a silent dead end (defect 4). */
    u32 autoback, osdmenu, lookbadge;
    /* navv42: OSDV9=0/1 (default 0) -- whether the hide also clears v[9] (+0x20C bit0,
     * the camera's second OSD plane).  v[8] (+0x1CC) is the plane the AF box/arrows are named on and
     * is never optional; v[9] is a second, weaker field, so it gets its own switch: a body that
     * shows an artefact with the second plane cleared can turn that one bit off and keep the fix. */
    u32 osdv9;
    /* navv42: OSDV8=0/1 (default 1) -- whether the filter forces v[8] (+0x1CC bit0, OSD plane A, the
     * one the focus grid is drawn on) to 0.  Default ON: this is the field our own A-level evidence
     * names (reports/osd-deep-2026-12-08.md L90/92).  0 leaves the plane alone, i.e. the switch that
     * turns the whole suppression off without touching the patch. */
    u32 osdv8;
    /* navv10: REAL=1 makes the camera's page 0 a real menu page (live read + level-2 commit).
     * REAL=0 is the fallback switch: every navv10 entry point returns without a load or a store, the
     * page is not in the model, and no log field is added -- i.e. navv9, byte for byte.  P0L1= says
     * what SET does on a row navv10 cannot write: 0 = only say so, 1 = open the camera's own screen
     * AND hand the display back to the camera (default), 2 = open it but keep holding the frame. */
    u32 real;
    u32 p0l1;
    /* navv14 row-3 fix: L1A2STEP=0/1 (default 0).  1 = the ISO-limit two-step recipe: write the
     * always-legal 0x2B into mirror+0x3A87 first, then submit the requested limit.  It exists
     * because 0x1A's setter only stores when current >= requested (a monotonic gate the firmware
     * bytes prove); the default keeps the honest one-shot path. */
    u32 l1a2step;
    /* navv18: WHITELIST_STRICT=0/1 (default 0) selects the two honest counting modes of the
     * write whitelist.  0 = 13 rows (page 0's six + page 9's seven); 1 = 12, because page 9's
     * 0x0022 write-back also syncs a 1-byte eep/mirror divergence that pre-dates the commit,
     * so the two 664 B blocks are not byte-identical.  See whitelist.h. */
    u32 wlstrict;
    /* navv23: SUBMIT_GUARD=0/1 -- 0 (default) is navv19 byte for byte: p0_call()/p9_call() do not
     * snapshot, diff, log a guard field or store a byte.  1 wraps every level-2 commit in the
     * read-modify-write guard (submit_guard.h): snapshot -> submit -> read back -> mask diff ->
     * roll back out-of-mask bytes -> confirm, and the page says "Rolled back".
     * GUARD_WIN=0/1 (default 1): 1 audits the settings mirror window (0x06137C90+0x4740), which
     * CONTAINS the 0x0613B518 664 B block, plus the eep block; 0 audits only the two 664 B blocks
     * (the task's literal reading -- it is measurably blind to 0x000A's 3 side bytes at 0x061381FA).
     * GUARD_MEASURE=0/1 (default 0): the per-row measurement round; needs SUBMIT_GUARD=1 too. */
    u32 guard;
    u32 gwin;
    u32 gmeasure;
    /* navv25: PSTYLE_PROBE=0/1 (default 0) asks the firmware to re-run its Photo-Style / derived
     * menu refresh through the REAL level-2 path: two identical submits of an item that has no
     * field row (PSTYLE_ITEM, default 0x001F, value PSTYLE_VALUE, default 0).  It needs REAL=1 AND
     * SUBMIT_GUARD=1 (latched in entry()): the two submits are guarded with an EMPTY mask and any
     * setting-region byte they change is rolled back and fails the probe.  PSTYLE_PROBE=0 is
     * navv23 byte for byte (no fourth region, no extra log field, no a:\NAVPS.LOG). */
    u32 psprobe;
    u32 psitem;
    u32 psvalue;
    /* navv11: P9REAL=0/1 isolates camera page 9 (default 1).  P9L1 is page 0's P0L1 for page 9:
     * 0 = toast only, 1 = level-1 call + hand the screen back (default), 2 = call but keep frozen.
     * P23L1=0/1: pages 2/3 are preview-only either way; 1 (default) sends SET to the camera's own
     * level-1 open handler, 0 makes SET a toast without a single firmware call. */
    u32 p9real;
    u32 p9l1;
    u32 p23l1;
    /* navv12: UIHOOK=0/1 installs the UI task's recv hook (0x03F6D5B4 -> relay -> nv_ui_recv),
     * UIQ=0/1 makes the page 0/9 level-2 commits run as jobs in that task, UITEST=0/1 queues one
     * no-op job and waits 300 ms.  ALL THREE DEFAULT TO 0: with them 0 the flight is navv11 --
     * no site read, no wake tick, no new log field (test_navv12_equiv.py). */
    u32 uihook;
    u32 uiq;
    u32 uitest;
    /* navv13: LUTPROBE=1 is the READ-ONLY probe (logs the four known 3D-LUT sections and writes
     * nothing); LUTHOOK=1 installs the single-BL hook at 0x0403F31E.  BOTH DEFAULT TO 0: with both
     * 0 no card file is read, no section is touched and no log field is added -> navv12. */
    u32 lutprobe;
    u32 luthook;
    /* navv26: LUTSTR=0..4 is the strength rung ON THE CARD (navv21 kept it only in a:\NOVAUI.CFG,
     * where the default is 4 = the card table byte for byte).  0 = identity, i.e. "strength not
     * enabled"; lutstr_set=1 when the key was spelled, so a card that never says LUTSTR keeps
     * navv21's rule (NOVAUI.CFG, default 4) and a LUTHOOK=0 card touches nothing at all. */
    u32 lutstr;
    u32 lutstr_set;
    /* navv17: FUSE is RETIRED (reports/navv17-decision.md).  The key is still parsed so an old
     * navv15/navv16 card does not look unknown, but 0 is the default and 1 only adds
     * "fuse=retired" to the log: this payload never opens, reads, writes or removes a fuse file.
     * SAFE=1 refuses when A:\GX9SAFE.TXT exists; IDGATE=1 asserts the firmware identity before
     * the first hook byte.  Both are pure reads and cannot create the state they test.
     * With all three 0 the flight is navv14, byte for byte (test_navv17_equiv.py). */
    u32 fuse;
    u32 safe;
    u32 idgate;
    /* navv22: EXITWATCH=0/1 (default 1) starts the card-gone watchdog task; UNINSTALL=1 makes this
     * flight a pure "restore and leave" card (no hook, no paint, no takeover).  exitwatch_set=1 when
     * the key was spelled, so the log only gains a wd= field on cards that asked for it -- a navv19
     * card without the key keeps navv19's exact log. */
    u32 exitwatch;
    u32 exitwatch_set;
    u32 uninstall;
    /* navv28: AWAY=0/1 (default 0).  1 = the LUT pass-through mode above: hooks installed, LUT
     * armed, NO suppression and NO composition -- the camera's own frame (with the LUT applied by
     * the firmware) is what the operator sees.  AWAYKEY is the Fn2 toggle mask (0 = derive:
     * key_back & ~key_afae, so an AF/AE press alone can never open the menu).  AWAYDOT=1 paints a
     * 2x2 magenta marker in the top-right corner of every passed frame -- a lab tracer, default 0
     * because the whole point of the mode is an uncontaminated picture.  With AWAY=0 every one of
     * these paths is dead and the flight is navv26's, byte for byte. */
    u32 away;
    u32 awaykey;
    u32 awaydot;
    /* navv31: AWAYDB=0..8 extra confirming samples (0 = the first sample decides), AWAYBOTH=1
     * paints the menu into BOTH scan-out buffers, AWAYLOG=1 keeps the pass-mode summary and the
     * a:\NAVAWAY.LOG beacon.  All three are inert unless AWAY=1. */
    u32 awaydb, awayboth, awaylog;
    /* navv34: KEYPOLL= ms between two fast key samples (0 = off; default AWAY_KP_MS).  It creates
     * the sampler task only when AWAY=1, and it is the ONE knob that turns the fix off -- which is
     * what the A/B control in test_navv34_kp.py uses. */
    u32 keypoll;
    /* navv37 (defect 2): LUTPRE=0/1 (default 0).  1 = write the card's LUT section ONCE before the
     * SETTLE wait as well as at install.  The first boot after a card insert is the one where the
     * display pipeline is not ordered against the payload; writing the table early is a second
     * chance that costs one 2.9 KiB section write and can only help.  Fail-closed: only reached
     * when AWAY=1, the card table validated AND the engine hook installed later (see entry()).
     * cfgretry/ lutretry/ are the number of extra reads the defect-2 retries actually used, so the
     * next card can say whether the first-boot case was a file-read race. */
    u32 lutpre;
    u32 cfgretry;
    u32 lutretry;
    /* navv43 = navv42's truncation flag + navv41's liveness knobs, in ONE field set (the two
     * versions each grew their own; this build keeps ONE name per fact so no test can read a fact
     * that is not printed).
     *
     *   cfg.trunc       1 = the CFG file was LONGER than CFGBUF_SZ, i.e. its tail was NOT parsed.
     *                   Printed as cfgtrunc=1 (and never when 0, so a card that fits keeps
     *                   navv42's exact summary line).  navv41 also REFUSES to install on it
     *                   (why=0x29 cfgclip): half a card is not a configuration.
     *   cfg.len         bytes actually read (cfglen=, printed only with the alarm).
     *   cfg.holdmax     HOLDMAX= (ms): the ceiling for HOLD= (default 1800000 = 30 min).
     *   cfg.holdmax_set 1 = the card spelled HOLDMAX= (only then is it echoed at AWAY=0).
     *   cfg.lutarm      LUTARM=1: arm the LUT engine at install even when AWAY=0 (default 0, so an
     *                   AWAY=0 card stays navv42's byte for byte).  The navv41/navv43 card spells
     *                   it as the second, independent way to "be lit". */
    u32 trunc;
    u32 len;
    u32 holdmax;
    u32 holdmax_set;
    u32 lutarm;
} cfg_t;

static hstate st;
static cfg_t cfg;
/* navv49: this boot's fuse plan (fuse_boot() fills it before anything else; see fuse.h).  It is
 * plain .bss -- the RECORD itself is not here, it is at FUSE_RAM_ADDR, outside the payload image. */
static fuse_boot_t g_fuse;
static u32 band_buf[SCR_W * BAND_H];     /* 138,240 B: NOVA's ONE band buffer (fw.c:353) */
/* navv43: 2048 bytes, not 512.  navv40's delivery card's NOVAHOLD.CFG was 616 B; the old buffer
 * cut it at byte 511 and silently lost AWAY/LUTPRE/OSDMENU/AUTOBACK/KEYPOLL/SAFE/IDGATE -- the
 * 2026-12-12 "the LUT is off" accident.  2048 leaves 3x headroom over the biggest card we ship and
 * costs 1.5 KiB of .bss.  A card that STILL does not fit is REFUSED (why=0x29 cfgclip), not
 * half-run: cfg.trunc is latched and printed as cfgtrunc=1 with cfglen=/cfgmax=. */
#define CFGBUF_SZ 2048
static char cfgbuf[CFGBUF_SZ];

/* navv22: the read-back report.  One entry per site the release actually tracked; `want` is the
 * ANALYSED original (or, for the OSD plane / LUT mode, the value the standard state requires) and
 * `got` is what the site reads AFTER the restore.  The log prints `site=<addr>:<want>/<got>` and
 * sets restore=FAIL on the first mismatch -- it never edits `got` to make the report green. */
typedef struct { u32 addr, want, got; } exit_site;
static exit_site rep[EXIT_REP_MAX];
static u32 rep_n;
static u32 rep_osd_want, rep_osd_got;    /* the camera OSD plane control bit (1 = visible)     */
static u32 rep_lut_want, rep_lut_got;    /* 3D-LUT section mode (kind 1 slot 0)                 */
/* navv22: the watchdog task's own stack.  It does the one thing the render callback must not:
 * file I/O.  acre_tsk (0x03FC2820) is the kernel API upstream NOVA itself uses (repo/developer/src/
 * fw.c:607-609) with a static stack; 4 KiB is enough for p_fopen()/p_fclose() and a few words. */
static u8 wd_stack[4096] __attribute__((aligned(8)));
static T_CTSK wd_ct;
static void nova_wd_task(u32 exinf);
/* navv34: the fast key sampler's stack.  One p_peek32(), a few counters and dly_tsk() -- no file,
 * no pixel, no other kernel call -- so 1 KiB is generous (the watchdog's 4 KiB exists only for
 * p_fopen()/p_fclose()).  The sample function is forward-declared because the watchdog task calls it
 * when the kernel refused to create the sampler task. */
static u8 kp_stack[1024] __attribute__((aligned(8)));
static T_CTSK kp_ct;
static void away_kp_task(u32 exinf);
static void away_kp_sample(u32 src);
static void away_kp_note(u32 kw, u32 src);
static u32  away_kp_tcb_state(u32 id);

/* read-only probe of the resolved display sites (NOVAUI's list; all reads) */
typedef struct { const char *name; u32 addr; } site;
static const site SITES[] = {
    { "SWAP",   0x0480A442u },   /* swap funnel (disp.c:11)                                     */
    { "VISSITE",0x0406C368u },   /* bl -> visibility applier (disp.c:15)                        */
    { "VISFN",  0x0407F9AAu },   /* applier body (disp.c:14)                                    */
    { "LOCKA",  0x0406C278u },   /* lock13 acquire (disp.c:23)                                  */
    { "LOCKR",  0x0406C6D6u },   /* lock13 release (disp.c:24)                                  */
    { "EGLW",   0x047F83AEu },   /* egl_wait_client (disp.c:27)                                 */
    { "PLANE",  0x0405F850u },   /* plane_set_source (disp.c:22)                                */
    { "DCACHE", 0x0432688Cu },   /* dcache_clean (ARM mode)                                     */
    { "UITASK", 0x03F6D5B4u },   /* UI task recv site (native.c:40)                             */
};
#define NSITES ((int)(sizeof SITES / sizeof SITES[0]))

/* ===========================================================================
 * helpers (index loops only: PAYLOAD-RULES 2)
 * ========================================================================= */
static u32 ro_u32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }

static int enc_bw(u32 at, u32 to, u8 out[4])
{
    /* Thumb-2 B.W T4; identical to hookdraw.c (the encoding the project decodes elsewhere). */
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o;
    u16 h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    h1 = (u16)(0xF000u | (((o >> 24) & 1u) << 10) | ((o >> 12) & 0x3FFu));
    h2 = (u16)(0x9000u
               | (((~(((o >> 23) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 13)
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}

/* navv19: the exact B.W word install() writes at FUNNEL.  idgate.c's check 4 accepts the site's
 * original OR this word, so a flight that did not exit cleanly is ADOPTED instead of refused with
 * why=0x35 (the real camera's battery-pull bug).  Pure arithmetic, no memory access. */
static u32 nav_swap_patch(void)
{
    u8 bw[4];
    if (enc_bw(FUNNEL, STUB_SLOT, bw)) return 0u;
    return ro_u32(bw);
}

static u32 dec_bw(const u8 *p, u32 at)
{
    u16 h1 = (u16)((u16)p[0] | ((u16)p[1] << 8));
    u16 h2 = (u16)((u16)p[2] | ((u16)p[3] << 8));
    u32 s, i1, i2, j1, j2, imm;
    if ((h1 & 0xF800u) != 0xF000u) return 0xFFFFFFFFu;
    if ((h2 & 0xD000u) != 0x9000u) return 0xFFFFFFFFu;
    s = (h1 >> 10) & 1u;
    j1 = (h2 >> 13) & 1u;
    j2 = (h2 >> 11) & 1u;
    i1 = 1u - (j1 ^ s);
    i2 = 1u - (j2 ^ s);
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((u32)(h1 & 0x3FFu)) << 12) | (((u32)(h2 & 0x7FFu)) << 1);
    if (imm & (1u << 24)) imm -= (1u << 25);
    return (at + 4u + imm) & 0xFFFFFFFFu;
}

/* ===========================================================================
 * navv47: THE BOOT GUARD -- put a previous flight's patch sites back BEFORE anything else
 * =========================================================================
 * THE MECHANISM IT DEFENDS AGAINST (one sentence): the GX9's soft power-off does not clear RAM, so
 * a flight that was interrupted while a site was patched leaves OUR 4 bytes at a firmware address
 * that the NEXT boot executes BEFORE this payload reaches install(); the B.W still points into the
 * trampoline window we own, but that window holds either a previous image's literal or the
 * loader's 0xFF padding, so the firmware jumps, faults and resets -- and every reset leaves the
 * same bytes in place.  That is a boot loop, and it is exactly the failure our 2026-12-13 10:15
 * card shows on this camera (when=install written, then black + reset every ~2 s, later log files
 * empty).  The same mechanism -- the previous flight's hook moving the display path before the new
 * payload re-enters -- is the third party's 2026-12-13 02:10 conclusion on this same model
 * (out/fuchaz-1213/PROGRESS.md 30, their patch 0017, single-variable control: OSDOFF=0 -> 4/4 no
 * white screen, unpatched -> 1/1 white).
 *
 * WHY A GUARD AND NOT "JUST DO NOT PATCH OSD": their control only LOOKS like "do not patch" --
 * turning a switch off cannot clean a site that a PREVIOUS flight already patched.  The residue is
 * in RAM, not in the card.  So the fix has to run at the earliest possible moment of the new boot
 * and put the bytes back.
 *
 * THE SEVEN SITES this image can write (each one's patch is reachable from a card switch, and each
 * one's original word is the analysed firmware instruction):
 *   0 FUNNEL        0x0480A442  swap funnel            B.W -> STUB_SLOT            always installed
 *   1 OSD_APPLIER   0x0407F9AA  visibility applier     B.W -> STUB_SLOT+48         OSDOFF=1/OSDMENU=1
 *   2 MUTE_SITE     0x041B4EE4  key-record publisher   movs r0,#1; bx lr (no branch) MUTEKEY=1
 *   3 MUTE2_SITE    0x041B5C2C  the key task's BL      B.W -> STUB_SLOT+76         MUTEKEY=2
 *   4 LUT_SITE      0x0403F31E  3D-LUT apply A         BL  -> STUB_SLOT+84         LUTHOOK=1
 *   5 LUT_SITE2     0x0403F7B6  3D-LUT apply B         B.W -> STUB_SLOT+84         LUTHOOK=1
 *   6 UI_RECV_SITE  0x03F6D5B4  camera UI task recv    BL  -> UI_RELAY_ADDR        UIHOOK=1
 * (The nine `site=` entries of the probe log are a superset: the guard only ever judges sites this
 *  payload can WRITE.  A site we never patch must not be able to refuse a flight.)
 *
 * THE THREE-WAY VERDICT, per site (the policy the task spells, implemented literally):
 *   ORIGINAL                 the analysed original word                      -> clean, no write
 *   OURS                     our exact patch word for that site, OR a Thumb  -> leftover: write
 *                            B.W/BL whose target lands inside a window this      the original 4
 *                            project owns (see guard_window())                    bytes, read back
 *   ANYTHING ELSE            somebody else's patch / a corrupted site       -> REFUSE (guard=2)
 *
 * WHY THE SECOND LIMB ("target inside our window") AND NOT JUST THE EXACT WORD: a camera in the
 * field may have run an OLDER navv (the 10:15 card was navv45; navv41/43/44 are also on the bench),
 * and their patch words are not necessarily this build's.  What does not change is WHERE our code
 * lives: the 104 B of loader-stub padding at STUB_SLOT (sites.h 2) and the 12 B of all-FF program
 * padding at UI_RELAY_ADDR (ui_queue.h:48) are windows nothing else on this camera writes.  A
 * branch into either is ours by construction, whatever build wrote it -- so an older flight's
 * residue is repaired instead of being refused (which would leave the camera dead until the
 * battery comes out, the exact bug idgate's navv19 fix addressed for the same reason).
 *
 * WHY A REFUSAL WRITES ZERO BYTES: phase 1 classifies every site and stores nothing; phase 2 runs
 * only when phase 1 found no foreign word.  "Never over somebody else's bytes" is therefore a
 * property of the code layout, not a promise -- and the test plants a third value and asserts the
 * whole-space store audit is empty.
 *
 * THE TRAMPOLINES ARE NEVER WIPED (the P0 rule of reports/hook-safety-2026-12-09.md G2.12/G4.9):
 * the guard restores the four SITE bytes only.  Another core may still be executing the old B.W,
 * and a core that lands on 0xFF faults -- which is the very failure being repaired.
 *
 * NO CARD I/O, DELIBERATELY: this function reads and stores firmware words only.  It is called
 * from entry() before cfg_load() (the card's first read) and long before log_entry() (the card's
 * first write); the gate asserts the source order, that the first fs_* call of the flight happens
 * after the guard's last store, and that no fs_* return address ever lies inside this function.
 * ========================================================================= */
#define GUARD_CLEAN   0u
#define GUARD_FIXED   1u
#define GUARD_REFUSE  2u
#define GUARD_N       7u

/* the site address of guarded site i (see the table above) */
static u32 guard_site(u32 i)
{
    switch (i) {
    case 0: return FUNNEL;
    case 1: return OSD_APPLIER_ADDR;
    case 2: return MUTE_SITE;
    case 3: return MUTE2_SITE;
    case 4: return LUT_SITE;
    case 5: return LUT_SITE2;
    default: return UI_RECV_SITE;
    }
}

/* the analysed ORIGINAL word of guarded site i.  Every one is the constant its own module already
 * uses (sites.h, mute_key.h, mute_key2.h, lut_hook.h, ui_queue.h); the OSD applier's prologue is
 * not in osd_off.h, so it is asked from osd_off.c's own getter instead of being repeated here --
 * one source of truth per site, and no literal that can drift. */
static u32 guard_orig(u32 i)
{
    switch (i) {
    case 0: return FUNNEL_ORIG;
    case 1: return osd_off_applier_orig();
    case 2: return MUTE_SITE_ORIG;
    case 3: return MUTE2_ORIG;
    case 4: return LUT_SITE_ORIG;
    case 5: return LUT_SITE2_ORIG;
    default: return UI_RECV_ORIG;
    }
}

/* the exact word THIS image writes at guarded site i, or 0 when the encoder refuses (0 never
 * widens the check -- guard_class() then relies on the window rule alone). */
static u32 guard_patch(u32 i)
{
    u8 b[4];
    switch (i) {
    case 0: return nav_swap_patch();                 /* B.W  FUNNEL      -> STUB_SLOT        */
    case 1:                                          /* B.W  OSD_APPLIER -> STUB_SLOT_OSD    */
        if (enc_bw(OSD_APPLIER_ADDR, STUB_SLOT_OSD, b)) return 0u;
        return ro_u32(b);
    case 2: return MUTE_PATCH;                       /* inline `movs r0,#1 ; bx lr`          */
    case 3: return mute_key2_patch();                /* B.W  MUTE2_SITE  -> STUB_SLOT_THUNK  */
    case 4: {                                        /* BL   LUT_SITE    -> LUT_STUB         */
        u32 w = 0u;
        (void)lut3d_site_word(&w);
        return w;
    }
    case 5:                                          /* B.W  LUT_SITE2   -> LUT_STUB         */
        if (enc_bw(LUT_SITE2, LUT_STUB, b)) return 0u;
        return ro_u32(b);
    default: return ui_recv_patch();                 /* BL   UI_RECV_SITE -> UI_RELAY_ADDR   */
    }
}

/* 1 = the address is inside a window this project owns and nothing else on this camera writes:
 *   [STUB_SLOT, STUB_SLOT_END)      104 B of loader-stub padding (sites.h 2: swap / OSD / MUTE2 /
 *                                   LUT trampolines live at fixed offsets in it)
 *   [UI_RELAY_ADDR, +12)            12 B of all-FF program padding (ui_queue.h:48)
 * A branch target inside either one is one of OUR patches, from this build or an older one. */
static u32 guard_window(u32 t)
{
    if (t >= STUB_SLOT && t < STUB_SLOT_END) return 1u;
    if (t >= UI_RELAY_ADDR && t < UI_RELAY_ADDR + 12u) return 1u;
    return 0u;
}

/* Thumb-2 BL decoder: the same T4 immediate as enc_bw()/dec_bw(), second halfword base 0xD000.
 * Needed for the three sites patched with a BL (LUT A/B and the UI recv site); dec_bw() rejects
 * them on purpose (its mask accepts only the 0x9 second halfword), so the two never overlap. */
static u32 dec_bl(const u8 *p, u32 at)
{
    u16 h1 = (u16)((u16)p[0] | ((u16)p[1] << 8));
    u16 h2 = (u16)((u16)p[2] | ((u16)p[3] << 8));
    u32 s, i1, i2, j1, j2, imm;
    if ((h1 & 0xF800u) != 0xF000u) return 0xFFFFFFFFu;
    if ((h2 & 0xD000u) != 0xD000u) return 0xFFFFFFFFu;
    s = (h1 >> 10) & 1u;
    j1 = (h2 >> 13) & 1u;
    j2 = (h2 >> 11) & 1u;
    i1 = 1u - (j1 ^ s);
    i2 = 1u - (j2 ^ s);
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((u32)(h1 & 0x3FFu)) << 12) | (((u32)(h2 & 0x7FFu)) << 1);
    if (imm & (1u << 24)) imm -= (1u << 25);
    return (at + 4u + imm) & 0xFFFFFFFFu;
}

/* 0 = the analysed original, 1 = OURS (restore it), 2 = somebody else's (refuse, touch nothing). */
static u32 guard_class(u32 site, u32 orig, u32 patch)
{
    u8 w[4];
    u32 cur = p_peek32(site), t;
    if (cur == orig) return 0u;
    if (patch != 0u && cur == patch) return 1u;
    w[0] = (u8)cur; w[1] = (u8)(cur >> 8); w[2] = (u8)(cur >> 16); w[3] = (u8)(cur >> 24);
    t = dec_bw(w, site);
    if (t != 0xFFFFFFFFu && guard_window(t)) return 1u;
    t = dec_bl(w, site);
    if (t != 0xFFFFFFFFu && guard_window(t)) return 1u;
    return 2u;
}

/* put the analysed original back and READ IT BACK (one retry -- the same shape as every other
 * restore in this payload).  1 = the site now really reads orig. */
static u32 guard_put(u32 site, u32 orig)
{
    u8 o[4];
    o[0] = (u8)orig; o[1] = (u8)(orig >> 8); o[2] = (u8)(orig >> 16); o[3] = (u8)(orig >> 24);
    gx9_code_write(site, o, 4u);                 /* IRQ-locked stores + SMP publish (smp_sync.c) */
    if (p_peek32(site) == orig) return 1u;
    gx9_code_write(site, o, 4u);
    return (p_peek32(site) == orig) ? 1u : 0u;
}

/* THE GUARD ITSELF.  Called from entry() before cfg_load() and before any other action; writes
 * only firmware site words, opens no file, allocates nothing (28 B of stack for the verdicts). */
static void nova_boot_guard(void)
{
    u32 cls[GUARD_N];
    u32 i, site, orig, patch, c;
    st.guard = GUARD_CLEAN;
    st.stale = 0u;
    st.gwhy = 0u;
    st.gsite = 0u;
    st.gsitew = 0u;

    /* PHASE 1 -- classify every site.  NO STORE HAPPENS HERE, so a refusal below is known to have
     * written not one byte (the "never over somebody else's bytes" property). */
    for (i = 0; i < GUARD_N; i++) {
        site = guard_site(i);
        orig = guard_orig(i);
        patch = guard_patch(i);
        c = guard_class(site, orig, patch);
        cls[i] = c;
        if (c != 2u) continue;
        st.guard = GUARD_REFUSE;                 /* somebody else's patch: refuse the flight */
        st.gwhy = WHY_GUARD_SITE;
        st.gsite = site;
        st.gsitew = p_peek32(site);
        return;
    }

    /* PHASE 2 -- put back every site phase 1 proved is OURS, and verify each write. */
    for (i = 0; i < GUARD_N; i++) {
        if (cls[i] != 1u) continue;
        site = guard_site(i);
        if (!guard_put(site, guard_orig(i))) {
            st.guard = GUARD_REFUSE;             /* the write did not land whole: refuse */
            st.gwhy = WHY_GUARD_RB;
            st.gsite = site;
            st.gsitew = p_peek32(site);
            return;
        }
        st.stale++;
    }
    if (st.stale) st.guard = GUARD_FIXED;
}

/* ===========================================================================
 * surface record (reports/surface-hunt.md 2.1) -- READ ONLY
 * ========================================================================= */
typedef struct { u32 scr, rec, surf, w, h, stride, idx, front, back, why; } rec_t;

static u32 rec_load(u32 scr, rec_t *r)
{
    u32 s, a, b, pa, pb, span;
    r->scr = scr; r->rec = 0; r->surf = 0; r->w = 0; r->h = 0; r->stride = 0; r->idx = 0;
    r->front = 0; r->back = 0; r->why = 0;
    if (scr != RO_SCR_LCD && scr != RO_SCR_TV) return (r->why = WHY_SCR);
    s = p_peek32(scr + SCR_REC_OFF);
    r->rec = s;
    if (s < 0x04000000u || s >= 0x40000000u || (s & 3u)) return (r->why = WHY_REC);
    r->surf = p_peek32(s + 0x04u);
    r->w = p_peek16(s + 0x08u);
    r->h = p_peek16(s + 0x0Au);
    r->stride = p_peek16(s + 0x0Cu);
    r->idx = p_peek16(s + 0x0Eu);
    a = p_peek32(s + 0x10u);
    b = p_peek32(s + 0x14u);
    if (r->w < SCR_W || r->w > 2048u) return (r->why = WHY_GEOM);
    if (r->h < SCR_H || r->h > 1200u) return (r->why = WHY_GEOM);
    if (r->stride < SCR_W * BYTES_PX || r->stride > MAX_STRIDE || (r->stride & 3u)) return (r->why = WHY_GEOM);
    if (r->stride != r->w * BYTES_PX) return (r->why = WHY_GEOM);
    if (r->idx > 1u) return (r->why = WHY_GEOM);
    if ((a & 3u) || (b & 3u) || a == b) return (r->why = WHY_GEOM);
    pa = a & ~BUS_BIT; pb = b & ~BUS_BIT;
    if ((pa == pb) || (pa & 3u) || (pb & 3u)) return (r->why = WHY_GEOM);
    if (!((pa == FB_A && pb == FB_B) || (pa == FB_B && pb == FB_A))) return (r->why = WHY_PAIR);
    span = (u32)(SCR_H - 1u) * r->stride + SCR_W * BYTES_PX;
    if (pa < 0x04000000u || pb < 0x04000000u) return (r->why = WHY_RANGE);
    if (pa + span >= 0x40000000u || pb + span >= 0x40000000u) return (r->why = WHY_RANGE);
    r->front = (r->idx == 1u) ? pa : pb;      /* disp.c:114 front_of()          */
    r->back  = (r->idx == 1u) ? pb : pa;
    return 0;
}

/* which screen entry owns this EGLSurface? (the funnel's caller does exactly [rec+4]) */
static u32 rec_find(u32 surface, rec_t *r)
{
    u32 why = rec_load(RO_SCR_LCD, r);
    if (!why && r->surf == surface) return 0;
    why = rec_load(RO_SCR_TV, r);
    if (!why && r->surf == surface) return 0;
    return (why ? why : WHY_SCR);
}

/* 2048-sample guard on the buffer we are about to repaint: OSD word 0xRRGGBBAA, alpha in
 * {0,0xFF} for >= 90 %, not blank, not one constant. Same guard NOVAUI used on the camera. */
/* navv14 P1 (red team): the guard's counters are printed when it REFUSES, so a clean flight still
 * writes exactly navv13's log.  zero/ones/alpha_ok/uniform are the last attempt's; tries= is how
 * many 200 ms attempts it took. */
static u32 pix_zero, pix_ones, pix_alpha, pix_uniform, pix_tries;

static u32 front_looks_like_pixels(u32 base, u32 stride)
{
    u32 extent = (u32)(SCR_H - 1u) * stride + SCR_W * BYTES_PX;
    u32 step = (extent / SAMPLES) & ~3u;
    u32 first, i, alpha_ok = 0, zero = 0, ones = 0, uniform = 0;
    if (step == 0u) step = 4u;
    first = p_peek32(base);
    for (i = 0; i < SAMPLES; i++) {
        u32 v = p_peek32(base + i * step);
        u32 alpha = v & 0xFFu;
        if (alpha == 0u || alpha == 0xFFu) alpha_ok++;
        if (v == 0u) zero++;
        if (v == 0xFFFFFFFFu) ones++;
        if (v == first) uniform++;
    }
    pix_zero = zero; pix_ones = ones; pix_alpha = alpha_ok; pix_uniform = uniform;
    if (zero == SAMPLES || ones == SAMPLES) return WHY_PIX;
    if (alpha_ok * 100u < SAMPLES * ALPHA_PCT) return WHY_PIX;
    if (uniform == SAMPLES) return WHY_PIX;
    return 0;
}

/* navv14 P1 (red team): ONE sample is not evidence -- the scan-out can still be coming up when the
 * payload paints.  Retry every PIX_RETRY_MS (200 ms) for PIX_RETRY_MAX_MS (15 s) before refusing;
 * a real "this buffer is blank" verdict therefore costs 15 s, which is the point: it is a refusal
 * that ends the flight, not a hint. */
#define PIX_RETRY_MS     200u
#define PIX_RETRY_MAX_MS 15000u

static u32 pix_guard(u32 base, u32 stride)
{
    u32 waited = 0u, why;
    pix_tries = 0u;
    for (;;) {
        why = front_looks_like_pixels(base, stride);
        pix_tries++;
        if (!why) return 0u;
        if (waited >= PIX_RETRY_MAX_MS) return why;
        dly_tsk(PIX_RETRY_MS);
        waited += PIX_RETRY_MS;
    }
}

/* ===========================================================================
 * 8x8 fingerprint of the frozen frame (band 0), so "is it still ours?" is a
 * measurement, not a hope (DISPHOLD's INTACT).
 * ========================================================================= */
#define SURV_ROWS 8
#define SURV_COLS 8
static const u16 surv_row[SURV_ROWS] = { 0, 6, 12, 18, 24, 30, 36, 42 };
static const u16 surv_col[SURV_COLS] = { 0, 90, 180, 270, 360, 450, 540, 630 };


/* the old sparse sampler was replaced by hash_fb_band(): band-by-band hashing tells us WHICH band
 * the firmware touched, so repair only re-composes that band instead of the whole page. */

/* the same grid over the rendered band, converted exactly like gfx.c:368 g_present */
static u32 hash_band0(void)
{
    u32 h = 0x811C9DC5u, i, j;
    for (i = 0; i < SURV_ROWS; i++)
        for (j = 0; j < SURV_COLS; j++) {
            u32 c = band_buf[(u32)surv_row[i] * SCR_W + (u32)surv_col[j]];
            u32 a = c >> 24;
            u32 v = a ? ((c << 8) | a) : 0u;
            h = (h ^ v) * 0x01000193u + (h >> 15);
        }
    return h;
}

/* ===========================================================================
 * the frozen frame: NOVA's page, band by band, exactly how fw.c:render() drives gfx.c
 * ========================================================================= */
static void scene(void)
{
    if (cfg.pattern == 1u) {                       /* diagnostic: "is this buffer ours?" */
        g_fill(0, 0, SCR_W, SCR_H, C_MAGENTA);
        return;
    }
    ui_draw_page();                               /* the real Interface page (ui.c)      */
}

/* Hash of the band AS IT SITS IN THE FRAMEBUFFER (OSD words, plus our background fill past SCR_W).
 * Hashing the stored bytes instead of predicting g_present's conversion keeps repair exact: we compare
 * like with like, and any write by someone else -- OSD overlay or a different plane -- changes it. */
static u32 hash_fb_band(u32 base, u32 stride, u32 band)
{
    u32 y, x, h = 0x811C9DC5u;
    /* The firmware/GPU may have written these lines: drop stale CPU lines before reading, exactly as
     * upstream's buf_copy() does with DC_CLEAN_INV.  Without this the "is our frame intact?" answer can
     * be a stale-cache artefact instead of the truth. */
    plat_dcache_clean_inv((void *)(base + band * BAND_H * stride), BAND_H * stride);
    for (y = 0; y < BAND_H; y++) {
        const u32 *row = (const u32 *)(base + (band * BAND_H + y) * stride);
        for (x = 0; x < cfg.panel_w; x++) h = (h ^ row[x]) * 0x01000193u + (h >> 15);
    }
    return h;
}

/* ===========================================================================
 * navv38 DEFECT 4: "Look off"
 *
 * The look is off in exactly two honest ways: the strength rung is 0 (the mix is the identity, i.e.
 * the card's table at 0 % -- what the operator sees as "the picture went back to normal"), or the
 * 3D-LUT section the relay writes carries mode 0 (the Looks page's On row is OFF).  Both are read
 * from the LIVE state, not from the page model, so the badge cannot claim something the engine is
 * not doing.  AWAY=0 and LOOKBADGE=0 answer 0 without reading anything, which is what keeps an
 * AWAY=0 flight navv36's byte for byte -- the badge is a NEW pixel, and a new pixel on a protected
 * flight is exactly what the equivalence suite would catch.
 * ========================================================================= */
static u32 nav_look_off(void)
{
    if (!cfg.away || !cfg.lookbadge) return 0u;
    if (!cfg.luthook || cfg.lutprobe) return 0u;          /* not our engine: no look to lose */
    if (lut3d_section_mode(1u) == 0u) return 1u;
    return (lut3d_strength() == 0u) ? 1u : 0u;
}

/* Push the badge verdict into the page model before ANY draw, so a repaint (a row, the hint row, the
 * whole page) can never disagree with a full composition.  Two reads and one store. */
static void nav_sync_status(void)
{
    st.lookoff = nav_look_off();           /* log lookoff=: what the status line actually drew */
    ui_look_off_set((int)st.lookoff);
}

/* Compose and present ONE band, then remember what its bytes look like.  Band-level repair exists
 * because the damage we measured on hardware (intact=28/29) is small: re-composing the whole page
 * costs ~10x more than re-composing the band that was touched, so we can afford to sample more often. */
static u32 compose_band(u32 base, u32 stride, u32 band)
{
    u32 y0 = band * BAND_H, span;
    g_band(band_buf, (int)y0, BAND_H);
    scene();
    st.hb[band] = g_band_hash();              /* NOVA's own per-band FNV */
    if (band == 0) { st.h_band = st.hb[0]; hash_band0(); }
    g_present((u32 *)base, 0, (int)stride, 0);
        /* the page is SCR_W wide, the plane wider: fill the remaining columns with the page
         * background so the right edge is ours rather than a stale firmware fragment */
        if (cfg.panel_w > SCR_W) {
            for (u32 y = 0; y < BAND_H; y++) {
                u32 *row = (u32 *)(base + (y0 + y) * stride);
                for (u32 x = SCR_W; x < cfg.panel_w; x++) row[x] = U_BG_OSD;
            }
        }
    span = (u32)(BAND_H - 1) * stride + (cfg.panel_w > SCR_W ? cfg.panel_w : SCR_W) * BYTES_PX;
    span = (span + 31u) & ~31u;
    plat_flush((void *)(base + y0 * stride), span);
    st.hb_osd[band] = hash_fb_band(base, stride, band);
    return st.hb_osd[band];
}

static u32 compose(u32 base, u32 stride)
{
    u32 band, h0 = 0;
    /* navv38: the status line's badge follows the LIVE engine state, and a full composition is the
     * one moment we know the whole page is about to be drawn. */
    nav_sync_status();
    /* navv8: a full composition redraws the hint row from scratch, so a toast that was on screen for
     * a previous page must not survive into this one. */
    ui_toast_end();
    nav_toast_left = 0;
    st.fullsel = (u32)ui_selected_row();          /* which sel bands=/band0= belong to (log) */
    st.fullpage = (u32)ui_page_index();           /* ... and which page (navv3 A, log fullpage=) */
    nav_fullval = ui_value_get(ui_selected_row());/* ... and which value they belong to (log) */
    for (band = 0; band < BANDS; band++)
        if (compose_band(base, stride, band) && band == 0) h0 = st.hb[0];
    return h0;
}

/* ===========================================================================
 * INTERACTION (novanav): one key word, two rows, no full-page repaint
 *
 * The present below is gfx.c:362 g_present's OSD conversion (c<<8|a, alpha 0 -> 0) restricted to
 * one rectangle.  It exists because g_present always writes the full 720 columns of every band row
 * and the interaction layer must not rewrite a single pixel outside the rows it repaints -- that
 * "no other byte changed" property is asserted byte-for-byte in test_novanav_keys.py K3.
 * ========================================================================= */
static void present_rect(u32 base, u32 stride, int x0, int x1, int y0, int y1, int band_y0)
{
    int y, x;
    u32 span;
    for (y = y0; y < y1; y++) {
        const u32 *s = band_buf + (u32)(y - band_y0) * SCR_W;
        u32 *d = (u32 *)(base + (u32)y * stride);
        for (x = x0; x < x1; x++) {
            u32 c = s[x], a = c >> 24;
            d[x] = a ? ((c << 8) | a) : 0u;
        }
    }
    /* one clean over the rows we touched: the same "flush everything I wrote" contract as
     * compose_band(), starting at a row boundary so the span stays 32 B aligned. */
    span = (u32)(y1 - y0 - 1) * stride + (u32)x1 * BYTES_PX;
    plat_flush((void *)(base + (u32)y0 * stride), (span + 31u) & ~31u);
}

/* navv8: defined below, but nav_move()/nav_page_step() come first and both use them. */
static void nav_toast_show(const char *msg);
static void nav_redraw_mode(int r, int with_card);

/* Repaint rows `ra` and `rb` and nothing else.  Each band that the two rows cross is composed
 * again from the SAME page code (ui_draw_row -> row(), which now fills its own rectangle first),
 * and only the row rectangle is presented.  A row drawn alone is therefore byte-identical to that
 * row in a full ui_draw_page(): the test compares the result with a full composition, pixel for
 * pixel.  Cost: the 5 of the page's 10 bands that the two rows cross, 2 rows each, no preview card,
 * no top bar, no hint row. */
static void nav_redraw_rows(int ra, int rb)
{
    int ax, ay, aw, ah, bx, by, bw2, bh2, y0, y1, b;
    ui_row_box(ra, &ax, &ay, &aw, &ah);
    ui_row_box(rb, &bx, &by, &bw2, &bh2);
    (void)bw2;                                              /* every row has the same x/w */
    y0 = ay < by ? ay : by;
    y1 = (ay + ah) > (by + bh2) ? (ay + ah) : (by + bh2);
    st.redraws++;
    for (b = 0; b < BANDS; b++) {
        int dy = (int)b * BAND_H;
        int lo = y0 > dy ? y0 : dy;
        int hi = y1 < dy + BAND_H ? y1 : dy + BAND_H;
        if (hi <= lo) continue;
        g_band(band_buf, dy, BAND_H);
        ui_draw_row(ra);
        ui_draw_row(rb);
        present_rect(st.front, st.stride, ax, ax + aw, lo, hi, dy);
        /* the INTACT probe hashes whole bands: without this, our own repaint would read as
         * third-party damage on the next sample tick and trigger a needless band repair. */
        if (cfg.intact) st.hb_osd[b] = hash_fb_band(st.front, st.stride, (u32)b);
        st.navbands++;
    }
}

/* one UP/DOWN step: clamp at the ends (menu.c's list_move() wraps; a 4-row page reads better
 * clamped, and a clamped move writes nothing at all -- no redraw for a no-op key).
 * navv3: on a page with more rows than the window shows (page 1 has 5), a move that leaves the
 * window shifts EVERY row's screen position, so ui_set_selected_row() reports the scroll and the
 * page is recomposed instead of two rows being repainted. */
static void nav_move(int delta)
{
    int old = ui_selected_row(), nw = old + delta, n = ui_row_count(), scrolled;
    /* navv8 L1: the clamp itself is unchanged (a 4-row window reads better clamped than wrapping),
     * but the `return` no longer leaves the screen untouched -- the hint row says why nothing moved.
     * navv4/5/6: "↓ 到底 / ↑ 到顶（NAV）: 没有（直接 return，不重绘）" -- review section 2. */
    if (nw < 0) { nav_toast_show("First row"); return; }
    if (nw >= n) { nav_toast_show("Last row"); return; }
    if (nw == old) return;
    scrolled = ui_set_selected_row(nw);
    /* navv10: on the camera page, name the row we are now showing, with the value the last read saw.
     * It is the log line a reader needs to check "that row really displays the camera's value". */
    if (v11_page_is_camera(ui_page_index())) p0_note_row(nw);
    else if (v11_page_is_p9(ui_page_index())) p9_note_row(nw);
    if (!st.composed) return;
    if (scrolled) {
        st.scrolls++;
        st.h_exp = compose(st.front, st.stride);
    } else {
        nav_redraw_rows(old, nw);
    }
}

/* one page step (KEY_PREV / KEY_NEXT, navv3 A).  NAV ONLY (navv4 defect A): in EDIT a row is
 * locked, and leaving the page would hide the row the operator is editing -- worse, the value step
 * keys are the same physical direction keys on this body, so a flip in EDIT is a lost edit.  The
 * gate lives HERE, at the one call site both page keys share, so every caller is covered; a press
 * that hits it is counted in pageblocked= (the log shows the key was seen and deliberately ignored).
 * A flip replaces title, rows and card at once, so it is a full recompose -- the two-row path cannot
 * express it.  ui_page_next()/prev() wrap, and both return 0 when the page did not change (a
 * one-page model never repaints). */
static void v21_looks_sync(void);        /* navv21: defined with the Looks commit handler   */

static void nav_page_step(int delta)
{
    int changed, from = ui_page_index(), last = ui_page_count() - 1;
    if (nav_mode == MODE_EDIT) { st.pageblocked++; return; }
    changed = (delta < 0) ? ui_page_prev() : ui_page_next();
    if (!changed) return;
    v21_looks_sync();                     /* navv21: show the rung the engine is using        */
    st.pagesw++;
    if (st.composed) st.h_exp = compose(st.front, st.stride);
    if (v11_page_is_camera(ui_page_index())) p0_note_row(ui_selected_row());
    else if (v11_page_is_p9(ui_page_index())) p9_note_row(ui_selected_row());
    /* navv8 L1/L3: ui_page_next()/prev() WRAP.  navv6 flipped from page 9 to page 1 with no page
     * number anywhere on screen, so the review called it "用户会以为卡住了 / 重置了".  The top bar now
     * carries "9/9", and the wrap itself is named for a moment.  Set AFTER compose(), which clears
     * any toast (a full recompose repaints the hint row from scratch). */
    if ((delta < 0 && from == 0) || (delta > 0 && from == last))
        nav_toast_show(delta < 0 ? "Last page" : "First page");
}

/* ---- EDIT mode (navanav) ---------------------------------------------------------------------
 * navv8 reverses navv4..navv6's design decision here.
 *
 * WHAT NAVV6 DID: "Entering EDIT paints nothing (the page does not change when the mode does -- the
 * operator sees the first value step, and the log records mode=)".  navv4's suite turned that into
 * an assertion ("entering EDIT wrote not one framebuffer byte"), so it could not regress.
 *
 * WHY IT IS WRONG: it is a measured description of the field report.  The operator presses SET, the
 * screen is byte-identical, so they press again -- and that second SET is a CONFIRM, which also
 * paints nothing, leaving them in NAV.  The next DOWN then moves the selection instead of the value.
 * reports/ux-review-2026-12-09.md H3.  Three consecutive no-ops on one key.
 *
 * WHAT NAVV8 DOES: a mode change repaints exactly two rectangles -- the locked row and the hint row
 * -- and both now differ between the modes:
 *     the row   "just selected" (rail 3 px, no frame) vs "locked for editing" (2 px frame, rail 5 px,
 *               a ">" cursor); ui.c row() draws the difference from ui_edit_begin()'s mirror.
 *     the hints "Select / Page / Change / Exit" vs "Value / Confirm / Cancel"; ui.c hints() reads the
 *               same mirror.
 * Nothing else is written, so the "a repaint is pixel-identical to a whole page" property survives:
 * the pixel test compares the result against a full composition in the same mode. */

/* navv8 L1: the hint row as its own repaint target.  One band (9) contains it and nothing else. */
static void nav_redraw_hints(void)
{
    int hx, hy, hw, hh, b;
    nav_sync_status();                       /* navv38: the badge is part of this row */
    ui_hints_box(&hx, &hy, &hw, &hh);
    for (b = 0; b < BANDS; b++) {
        int dy = (int)b * BAND_H;
        int lo = hy > dy ? hy : dy;
        int hi = (hy + hh) < (dy + BAND_H) ? (hy + hh) : (dy + BAND_H);
        if (hi <= lo) continue;
        g_band(band_buf, dy, BAND_H);
        ui_draw_hints();
        present_rect(st.front, st.stride, hx, hx + hw, lo, hi, dy);
        if (cfg.intact) st.hb_osd[b] = hash_fb_band(st.front, st.stride, (u32)b);
        st.hintbands++;
    }
}

/* navv8 L1: say why a key did nothing.  The message is an English catalogue key, translated at draw
 * time like every other string, and it lives for TOAST_FRAMES suppressed exchanges -- so it clears
 * itself without the operator having to press anything. */
static void nav_toast_show(const char *msg)
{
    ui_toast(msg);
    nav_toast_left = TOAST_FRAMES;
    st.toasts++;
    if (st.composed) nav_redraw_hints();
}

static void nav_toast_tick(void)
{
    if (!nav_toast_left) return;
    if (--nav_toast_left) return;
    ui_toast_end();
    if (st.composed) nav_redraw_hints();
}

/* The two rectangles a MODE change writes.  `with_card` adds the preview card for the one caller
 * that also puts a value back (BACK in EDIT).  Same band loop as nav_redraw_edit(): compose once per
 * band, present only the rectangles this call owns. */
static void nav_redraw_mode(int r, int with_card)
{
    int ax, ay, aw, ah, hx, hy, hw, hh, px, py, pw, ph, b;
    nav_sync_status();                       /* navv38: this repaint owns the hint row too */
    ui_row_box(r, &ax, &ay, &aw, &ah);
    ui_hints_box(&hx, &hy, &hw, &hh);
    if (with_card) ui_preview_box(&px, &py, &pw, &ph);
    else { px = py = 0; pw = ph = 0; }
    for (b = 0; b < BANDS; b++) {
        int dy = (int)b * BAND_H;
        int rlo = ay > dy ? ay : dy;
        int rhi = (ay + ah) < (dy + BAND_H) ? (ay + ah) : (dy + BAND_H);
        int hlo = hy > dy ? hy : dy;
        int hhi = (hy + hh) < (dy + BAND_H) ? (hy + hh) : (dy + BAND_H);
        int plo = py > dy ? py : dy;
        int phi = (py + ph) < (dy + BAND_H) ? (py + ph) : (dy + BAND_H);
        if (rhi <= rlo && hhi <= hlo && phi <= plo) continue;
        g_band(band_buf, dy, BAND_H);
        /* ONLY the elements that really cross this band.  gfx.c's g_fill/g_rrect/g_text CLAMP a
         * rectangle to the band instead of rejecting it, so drawing row(1) into the band that holds
         * the hint row would paint a clamped copy of the row ON TOP of the hint strip -- the pixels
         * exist in band_buf and this function then presents that very rectangle.  (Measured: it put
         * 12,213 px of U_ROW_SEL in the hint band and made "confirm without editing" differ from the
         * NAV frame by 15,296 px.) */
        if (rhi > rlo) ui_draw_row(r);
        if (with_card && phi > plo) ui_draw_preview();
        if (hhi > hlo) ui_draw_hints();
        if (rhi > rlo) present_rect(st.front, st.stride, ax, ax + aw, rlo, rhi, dy);
        if (phi > plo) present_rect(st.front, st.stride, px, px + pw, plo, phi, dy);
        if (hhi > hlo) present_rect(st.front, st.stride, hx, hx + hw, hlo, hhi, dy);
        if (cfg.intact) st.hb_osd[b] = hash_fb_band(st.front, st.stride, (u32)b);
        st.modebands++;
    }
}

/* Repaint the edited row AND the preview card, and not one pixel more.
 * A value change moves the big value text, the highlight inside the 5-item list window and (for a
 * long list) the window itself, all inside the card (ui.c:182-203), so the card must follow; the row
 * shows the short value text (ui.c:177).  Both rectangles are presented separately: the 12 px gap
 * between them (480..492) and everything else in the band is never written.  hb_osd is refreshed for
 * every band we touch, otherwise the INTACT sampler would call our own repaint third-party damage. */
static void nav_redraw_edit(int r)
{
    int ax, ay, aw, ah, px, py, pw, ph, b;
    nav_sync_status();                       /* navv38: a value step may switch the look off */
    ui_row_box(r, &ax, &ay, &aw, &ah);
    ui_preview_box(&px, &py, &pw, &ph);
    for (b = 0; b < BANDS; b++) {
        int dy = (int)b * BAND_H;
        int rlo = ay > dy ? ay : dy;
        int rhi = (ay + ah) < dy + BAND_H ? (ay + ah) : dy + BAND_H;
        int plo = py > dy ? py : dy;
        int phi = (py + ph) < dy + BAND_H ? (py + ph) : dy + BAND_H;
        if (rhi <= rlo && phi <= plo) continue;
        g_band(band_buf, dy, BAND_H);
        ui_draw_row(r);                       /* same order as ui_draw_page(): rows, then the card */
        ui_draw_preview();
        if (rhi > rlo) present_rect(st.front, st.stride, ax, ax + aw, rlo, rhi, dy);
        if (phi > plo) present_rect(st.front, st.stride, px, px + pw, plo, phi, dy);
        if (cfg.intact) st.hb_osd[b] = hash_fb_band(st.front, st.stride, (u32)b);
        nav_editbands++;
    }
}

/* one value step: menu.c:127's `(*val + d + nch) % nch`, written as a wrap so no runtime division
 * (and therefore no __aeabi_uidivmod) is linked in.  A row with no value list, or a step that lands
 * on the same index, writes nothing and repaints nothing -- same rule as a clamped nav_move(). */
static void nav_edit_step(int delta)
{
    int n = ui_value_count(nav_edit_row), old, nw, wrapped = 0;
    if (n <= 1) return;
    old = ui_value_get(nav_edit_row);
    nw = old + delta;
    if (nw < 0) { nw = n - 1; wrapped = 1; } else if (nw >= n) { nw = 0; wrapped = 1; }
    if (nw == old) return;
    ui_value_set(nav_edit_row, nw);
    nav_edits++;
    if (st.composed) nav_redraw_edit(nav_edit_row);
    /* navv8 L2: the list joins end to end (that is menu.c:127's arithmetic), and it used to do so
     * silently -- on Language in navv5, UP from the first entry jumped to "Greek" with no
     * explanation.  Said ONCE per EDIT session: a 2-value row would otherwise flash the hint row at
     * every second press, which is noise rather than feedback. */
    if (wrapped && !nav_wrap_hinted) { nav_wrap_hinted = 1; nav_toast_show("List wraps"); }
}

static void nav_enter_edit(void)
{
    int r;
    if (nav_mode == MODE_EDIT) return;
    r = ui_selected_row();
    /* navv6 I: a row with fewer than two values has nothing to cycle (the Language row is the one
     * such row: the pack carries one language).  SET then enters no EDIT, confirms nothing and
     * writes no store -- so the row really is a read-only display, not a one-item editor.
     * navv8: it now SAYS so.  "SET did nothing at all" was the second half of the same complaint. */
    if (ui_value_count(r) < 2) { nav_toast_show("Read-only row"); return; }
    nav_edit_row = r;
    nav_edit_orig = ui_value_get(r);
    nav_wrap_hinted = 0;
    nav_mode = MODE_EDIT;
    ui_edit_begin(r);
    /* navv8 H3: the line navv4..navv6 did not have.  Without it SET is invisible, and the operator's
     * second press becomes a CONFIRM they did not intend. */
    if (st.composed) nav_redraw_mode(r, 0);
}

/* v2: write the four settings back to a:\NOVAUI.CFG before the hold ends.  One call, no retry:
 * nav_store_save_v4() is fail-closed (it writes nothing on any error) so a card trouble must not
 * keep the display frozen -- the values stay dirty in memory and the next open tries again.
 * navv4 defect B: "pending" is dirty OR the one forced save a SET confirm arms on a card that had
 * no NOVAUI.CFG, so an untouched empty card still writes nothing while SET->SET still does. */
static void nav_persist(void)
{
    if (nav_store_pending()) (void)nav_store_save_v4();
}

/* navv13: page 6 "Looks" is the LUT page now.  Rows 0/1 are REAL: a confirm calls the engine,
 * which writes flags/mode (and the packed table) into the live 3D-LUT sections; LUTHOOK=1's relay
 * keeps them applied on every firmware push.  Row 2 is the documented preview row.
 *
 * navv21: row 2 is REAL when the engine may write.  It is a TABLE, not a setting: the rung rebuilds
 * g_lut3d_pack[1] through upstream NOVA's lutc.c arithmetic and the SAME lut3d_menu_apply() call
 * above writes it -- no new hook.  Four cases, all honest on screen:
 *   LUTHOOK=0            -> " *" preview, nothing written (the row says so BEFORE the press too)
 *   LUTPROBE=1           -> " *" preview, nothing written (that card must not write a section)
 *   no a:\NOVALUT.BIN   -> refused, "No card LUT", the row goes back to the rung in force
 *   live                 -> rebuilt + written, and the rung is saved to a:\NOVAUI.CFG */
#define V13_LOOKS_PAGE 6
/* navv38: the Looks page's strength row -- the one "percentage" row in the model, i.e. the row whose
 * SET means "this is the look I want, and I am done" (AUTOBACK's trigger). */
#define V21_STR_ROW    2

/* 1 = the strength row may write (the same condition that removes its " *"). */
static int v21_lut_live(void)
{
    return (cfg.luthook != 0u && cfg.lutprobe == 0u) ? 1 : 0;
}

/* navv21: the Looks page must show the rung the engine is USING (it may come from the card), not
 * whatever index the page happened to be seeded with.  Called when the page is entered and after a
 * page flip; ui_value_set() addresses the page that is live, so it cannot be done at boot. */
static int g_film_look = -2;              /* -2 = not read yet, -1 = no LOOK= on the card */

/* the look the card says was applied last time (LOOK= in a:\\NOVAUI.CFG), read at most once per
 * boot.  Read only when the film page is entered, so a flight that never opens page 6 opens no
 * NOVAUI.CFG -- part of the navv36-equivalence property. */
static int film_look_get(void)
{
    if (g_film_look == -2) g_film_look = film_cfg_read_look();
    return g_film_look;
}

/* navv39: the Looks page is the film grid now.  Entering it highlights the look the card remembers
 * (LOOK=), so a reboot lands the cursor where the operator left it.  No value row exists any more:
 * the old LUT On/Off, LUT select and LUT strength rows are replaced by the eight cards, and SET
 * applies the highlighted card through lut3d_look_apply() (rung 100%, written by film_cfg). */
static void v21_looks_sync(void)
{
    int lk;
    if (ui_page_index() != V13_LOOKS_PAGE) return;
    if (ui_row_count() != LOOKS_N) return;
    lk = film_look_get();
    if (lk >= 0 && lk < ui_row_count()) (void)ui_set_selected_row(lk);
}

/* one grid step: LEFT/RIGHT walk the row-major order, UP/DOWN swap rows (looks_grid_move owns the
 * arithmetic).  A grid move changes two cells and the hint row but not the title, so it is still a
 * full compose: the page has no scrolling window and 8 cards cost one band loop, and a full compose
 * is what makes the result byte-identical to a fresh page draw (the tests compare exactly that). */
static void film_step(int dx, int dy)
{
    int cur = ui_selected_row();
    int nw = looks_grid_move(cur, dx, dy);
    if (nw == cur) return;
    (void)ui_set_selected_row(nw);
    if (st.composed) st.h_exp = compose(st.front, st.stride);
}

/* SET on the film page: apply the highlighted card.  The apply goes through lut_hook.c's
 * lut3d_look_apply() (file -> validated table -> the existing section write path); the persistence
 * goes through film_cfg.c (LOOK=n + LUTSTR=4 in one verified rewrite).  A failed look file changes
 * neither the section nor the CFG -- the hint row says what happened. */
#define FILM_IO_TIMEOUT_MS 200u    /* navv43 P0-4: the budget for ONE card call */
/* SET on the film page, SWAP-HOOK SIDE.  navv43 P0-4: NOTHING HERE TOUCHES THE CARD.  This used to
 * be the whole apply (read 2 948 B + write NOVAUI.CFG + read-back inside the display exchange
 * callback).  Now it is a request latch -- three payload stores -- and the watchdog task does the
 * file I/O (film_io_service).  The cursor position is captured HERE because by the time the task
 * runs the operator may already have moved it. */
static void film_apply(void)
{
    int look = ui_selected_row();
    if (look < 0 || look >= LOOKS_N) return;
    st.filmlook = (u32)look;
    st.filmcfg = 1u;
    st.filmwant = 1u;
    st.filmpend++;
    st.away_bcn = 1u;                  /* the card must be able to see that a SET was requested */
}

/* THE OTHER HALF: the film SET's card I/O, run by nova_wd_tick() -- a TASK context, never the
 * display callback.  Two budgets, one per card call, and a failure is a NO-OP:
 *
 *   read    lut3d_look_load()  (p_fopen/p_fread of a:\\NOVALU<n>.BIN)  -> >200 ms: filmto++, lutrt=1,
 *           the ORIGINAL table stays live (load() has not touched card_ok/serial/the sections).
 *   commit  lut3d_look_commit() -- no file at all, so it cannot block on the card.
 *   write   film_cfg_write_look() (read + write + read-back of a:\\NOVAUI.CFG) -> >200 ms: filmto++.
 *           A FAILED SWITCH NEVER WRITES THE CFG ("only after the table switched").
 *
 * A hung fs_* call can still block this task, but it can no longer block the picture: hook_swap()
 * is a different task and now does zero file I/O on the film path (asserted by test_navv43_io.py
 * with an I/O counter on the exchange). */
static void film_io_service(void)
{
    u32 t0, dt, rc;
    int look;
    if (!st.filmwant) return;
    look = (int)st.filmlook;
    st.filmwant = 0u;
    if (look < 0 || look >= LOOKS_N) { st.lutrt = 1u; return; }
    t0 = p_ticks();
    rc = lut3d_look_load((u32)look);
    dt = p_ticks() - t0;
    st.filmread_ms = dt;
    if (dt > FILM_IO_TIMEOUT_MS) {
        st.filmto++;
        st.lutrt = 1u;                 /* the budget is gone: the OLD table stays on the glass */
        return;
    }
    if (rc != LUT_OK) { st.lutrt = 1u; return; }       /* bad/missing file: nothing changes */
    rc = lut3d_look_commit();
    if (rc != LUT_OK) { st.lutrt = 1u; return; }
    g_film_look = look;                /* the grid remembers where it is on the next entry */
    st.filmapply++;
    if (!st.filmcfg) return;
    t0 = p_ticks();
    rc = (film_cfg_write_look((unsigned)look) == 0) ? 1u : 0u;
    dt = p_ticks() - t0;
    if (dt > FILM_IO_TIMEOUT_MS) { st.filmto++; return; }
    if (rc) st.filmcfg_n++;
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
    if (r == 2) return v21_looks_strength();
    on = ui_value_get(0);
    sel = ui_value_get(1);
    rc = lut3d_menu_apply((u32)on, (u32)sel);
    if (rc == LUT_WHY_NOCARD) {
        /* the card has no a:\NOVALUT.BIN: do not leave the row claiming a table that is not there */
        ui_value_set(1, 0);
        nav_toast_show("No card LUT");
        return 0;
    }
    if (rc != LUT_OK) { nav_toast_show("LUT not applied"); return 0; }
    return 1;
}

static void nav_confirm_edit(void)
{
    /* navv3 A: only page 0's four rows are the persistent settings (nav_store owns LANG_IDX /
     * MENU_STYLE / S9_GUIDE / ACCENT).  Pages 1..8 are content rows; writing row 2 of Image Quality
     * into S9_GUIDE would silently corrupt a setting, so a confirm there is memory-only.  THAT
     * `ui_page_index() == 0` is the whole definition of "preview page" the UI now reports through
     * nav_page_row_preview(); if a camera-state writer is ever wired, this is the one place to
     * change and every " *" on screen follows.
     * navv4 defect B: nav_store_commit() also arms the one forced save on a file-less card, so
     * confirming the row the operator is looking at writes exactly what the page shows. */
    int r, with_card = 0;
    if (nav_mode != MODE_EDIT) return;
    nav_confirm_bad = 0;                    /* navv38: AUTOBACK reads it after this returns */
    r = nav_edit_row;
    if (v11_page_is_camera(ui_page_index())) {
        /* navv10: this is the one place a value leaves the menu and reaches the CAMERA.  p0_commit()
         * writes the value into G_BLOCK, calls the firmware's own level-2 handler and reads the field
         * back; when that read-back does not match, the row is left showing what the camera really
         * holds (p0_commit re-mapped it) and the hint row says "Not applied".  The card is repainted
         * too, because its big value text and its list highlight both follow the row. */
        int idx = (r >= 0) ? ui_value_get(r) : -1;
        int ok = (idx >= 0) ? p0_commit(r, idx) : 0;
        with_card = 1;
        /* navv14 P0-1: the firmware may have re-pumped the settings block (whether the row we
         * asked for verified or not).  Only a power cycle restores the RAM mirror, so say it. */
        if (p0_cross() > 0) nav_toast_show("Other rows changed: reboot");
        else if (ok) nav_toast_show("Wrote OK");
        else {
            /* navv14 row-3 fix: 0x1A's monotonic gate is a DESIGNED no-op on a factory card
             * (current 0x08 is numerically below every legal code), not a failed write.  Say what
             * unlocks it instead of "Not applied"; the log line already carries why=monotonic. */
            if (p0_last_why() == P0_WHY_MONOTONIC)
                nav_toast_show("Clear ISO limit first");
            else if (p0_last_why() == P0_WHY_NOTWL)
                /* navv18: the row is not on the measured write whitelist.  The message differs
                 * by class: a SIDEBAR row really does change other settings if written. */
                nav_toast_show(wl_toast((int)p0_last_class()));
            else if (p0_last_why() == P0_WHY_SIDEBAR)
                nav_toast_show("Side write: rolled back");
            else if (p0_last_why() == P0_WHY_GUARD)
                /* navv23: the guard wrote the out-of-mask bytes back from its snapshot.  Say
                 * which of the two happened -- a failed write-back is NOT a success. */
                nav_toast_show(p0_guard_rb() == SG_RB_FAIL ? "Rollback failed" : "Rolled back");
            else
                nav_toast_show(idx < 0 ? "Read-only row" : "Not applied");
        }
    } else if (v11_page_is_p9(ui_page_index())) {
        /* navv11: camera page 9 goes through the SAME protocol with page9_live.c's table:
         * G_BLOCK{page 9,item,value,level 2,table 0x05EB23C0} -> the firmware's own commit
         * (0x0426E066, shared with page 0) -> read the field back.  The fail-safe is p0_commit's:
         * a refused/failed write leaves the row showing the camera's real value. */
        int idx = (r >= 0) ? ui_value_get(r) : -1;
        int ok = (idx >= 0) ? p9_commit(r, idx) : 0;
        with_card = 1;
        if (p9_cross() > 0) nav_toast_show("Other rows changed: reboot");
        else if (ok) nav_toast_show("Wrote OK");
        else {
            if (p9_last_why() == P9_WHY_NOTWL) nav_toast_show(wl_toast((int)p9_last_class()));
            else if (p9_last_why() == P9_WHY_SIDEBAR) nav_toast_show("Side write: rolled back");
            else if (p9_last_why() == P9_WHY_GUARD)
                nav_toast_show(p9_guard_rb() == SG_RB_FAIL ? "Rollback failed" : "Rolled back");
            else nav_toast_show(idx < 0 ? "Read-only row" : "Not applied");
        }
    } else if (ui_page_index() == V13_LOOKS_PAGE) {
        /* navv13: the LUT rows are real; a failed apply puts the row back to the value at SET so
         * the screen never claims a state the engine refused.  navv38: a REFUSAL also disarms
         * AUTOBACK -- leaving the menu right after "No card LUT" would hide the only explanation
         * the operator gets. */
        int ok = v13_looks_commit(r);
        with_card = 1;
        if (!ok && r >= 0) { ui_value_set(r, nav_edit_orig); nav_confirm_bad = 1; }
    } else if (ui_page_index() == 0 && r >= 0 && (u32)r < NAV_STORE_N) {
        nav_store_commit((unsigned)r, (unsigned)ui_value_get(r));
    }
    nav_mode = MODE_NAV;
    nav_edit_row = -1;
    ui_edit_end();
    if (r >= 0 && st.composed) nav_redraw_mode(r, with_card);  /* navv8 H3: leaving EDIT is visible */
}

static void nav_cancel_edit(void)
{
    int r = nav_edit_row, changed;
    if (nav_mode != MODE_EDIT) return;
    nav_mode = MODE_NAV;
    nav_edit_row = -1;
    ui_edit_end();
    changed = (r >= 0) && (ui_value_get(r) != nav_edit_orig);
    if (changed) ui_value_set(r, nav_edit_orig);
    /* navv8: the mode always changes here, so the repaint is unconditional; `changed` only decides
     * whether the preview card must follow (it shows the value we may have just put back). */
    if (r >= 0 && st.composed) nav_redraw_mode(r, changed);
}

/* navv38 DEFECT 2's other half: LEAVE the menu for the camera's live view.
 *
 * The card's report was "a short Fn2 does not come back, a long hold uninstalls".  Two payload
 * facts produce that on hardware:
 *   1. the OLD tap handler latched away_menu = 0 and left nav_mode = EDIT behind, so the screen
 *      came back with a row still locked for editing (and the next open came up in EDIT);
 *   2. a tap can only be turned into a state change by the swap hook, and after a SET the camera
 *      can stop swapping while our menu is up -- the latch then sits pending for ever, the hook
 *      never consumes it, and the ONLY path left is the watchdog's stalled-hook grace, which is
 *      the release ("long press uninstalls").
 * So the way out is ONE helper used by every path (the Fn2 tap, AUTOBACK and the watchdog), and it
 * drops the edit WITHOUT painting: the page is going off the screen, a repaint is pixels for
 * nobody.  The value goes back to what SET locked it on -- "Fn2 = Back = Cancel", the contract the
 * hint row has shown since navv8 (EDT_L[2] = "Cancel"). */

/* leave EDIT without painting, putting the value back (a cancel with no pixels) */
static void nav_edit_abandon(void)
{
    int r = nav_edit_row;
    if (nav_mode == MODE_EDIT && r >= 0) {
        if (ui_value_get(r) != nav_edit_orig) {
            (void)ui_value_set(r, nav_edit_orig);
            nav_abandons++;
        }
    }
    nav_mode = MODE_NAV;
    nav_edit_row = -1;
    ui_edit_end();
}

/* navv42 DEFECTS B/C -- THE OPEN MOMENT MOVED, AND IT IS NOW ONE FUNCTION.
 *
 * navv38 raised the OSD request at the END of the open path (after the composition had already been
 * painted), so the camera's OSD plane -- the focus/selection box and the four arrows -- was drawn ON
 * TOP of our very first page, and only a LATER watchdog tick took it away.  On the delivery card of
 * 2026-12-12 that tick never came at all (see the CFG truncation note: OSDMENU was one of the keys
 * dropped, so this whole path was never installed) and the box sat on the menu until the operator
 * pressed something and the CAMERA moved its own OSD.
 *
 * So the open moment is now a function of its own -- the mirror image of nav_menu_close() -- and it
 * does two things in ONE place:
 *   1. the state latch (who owns the screen), and
 *   2. the OSD request, raised HERE, i.e. on the tap exchange, BEFORE the page exists.
 * The request is still only SERVICED by the watchdog task (one firmware call under lock 0x13; the
 * display callback makes none, navv38's M2 contract), but the tick now services it FIRST -- before
 * the card probe's file I/O, before its own key sample and before the beacon -- and the hook does not
 * paint the page while the request is still queued (away_osd_wait()).  The result is an invariant
 * rather than a race: NO frame of ours is ever presented while an OSD plane is still on.
 * The wait is bounded by AWAY_OSDWAIT_MS, so a watchdog that never runs can delay the menu by one
 * frame but can never stop it from opening. */
/* navv42: 1 = the page must NOT be painted on this exchange, because the OSD transition that takes
 * the camera's focus box off the screen is still queued for the watchdog.  Bounded by
 * AWAY_OSDWAIT_MS; counts the exchanges it held back (log osdwait=) so "how often did the watchdog
 * make us wait?" is a number and not a guess. */
static u32 away_osd_wait(void)
{
    /* Nothing is installed: navv40's behaviour, paint on the tap exchange. */
    if (!st.osdoff && !st.osdmenu) return 0u;
    /* THE PLANE IS VERIFIED OFF (same field the log prints): this is the state the first page must be
     * born in, so paint now.  osd_off_plane_visible() is one shadow-word read -- no firmware call. */
    if (!osd_off_plane_visible()) return 0u;
    /* Still on and the bound has expired: paint anyway (a wedged task may delay the menu, never stop
     * it) and SAY SO in the log. */
    if ((int)(p_ticks() - st.away_opent) >= (int)AWAY_OSDWAIT_MS) {
        if (!st.osdlate) st.osdlate = 1u;
        st.away_osdwait++;
        return 0u;
    }
    st.away_osdwait++;
    return 1u;
}

/* navv42: raise (or drop) the menu's OSD request.  This is the piece the TAP owns: the page is not
 * painted yet, but the transition is already queued, so the watchdog can start on it while the hook
 * is still deciding.  Idempotent: a request already queued, or already satisfied, is left alone, so
 * nav_menu_open() can call it again when the page really goes up without causing a second pass. */
static void nav_osd_request(u32 want)
{
    if (!st.osdmenu) return;                 /* no menu-scoped filter: nothing to drive */
    want = want ? 1u : 0u;
    if (st.osdwant == want && (st.osdpending || st.osdon == want)) return;
    st.osdwant = want;
    st.osdpending = 1u;
    st.osdgen++;
    st.osdfix_back = 0u;             /* navv43 P1-3: a new ticket heals on the next tick again */                             /* the tick compares the generation after its pass */
    st.away_opent = p_ticks();
}

static void nav_menu_open(void)
{
    st.away_menu = 1u;
    st.away_ent++;
    nav_osd_request(1u);
}

/* the ONE way out of the menu, back to the camera's live view.  A STATE LATCH: no composition, no
 * restore, and not one byte of the LUT hook or its section is touched -- "the menu is temporary,
 * the LUT is not" (navv31).  Returns 0 when there was no menu to leave. */
static u32 nav_menu_close(void)
{
    if (!st.away_menu) return 0u;
    nav_edit_abandon();
    st.away_menu = 0u;
    st.away_ex++;
    st.away_sw++;                  /* navv31: the screen changed hands */
    st.away_pass++;                /* frames++ already happened above this block */
    st.away_bcn = 1u;
    st.awayclose++;                /* navv38: how often the way out was taken (log awayclose=) */
    st.osdwant = 0u;               /* and the watchdog puts the camera's OSD planes back */
    /* navv42 (defect B/C, the exit half): DISARM ON THIS EXCHANGE.  osd_off_menu_disarm() is ONE
     * payload store -- no lock, no firmware call -- so the M2 contract ("the swap hook makes no
     * firmware call") still holds, and from this instant the camera's own visibility builder passes
     * its records through untouched: the camera's NEXT pass puts the focus box back from the
     * camera's own state, i.e. on the same frame it gets the screen back.  The queued show() below
     * is the backstop for a camera that stops rebuilding while our page is up (the file's own
     * stalled-hook case), and because it is serviced at the TOP of the tick it is one tick away. */
    osd_off_menu_disarm();
    nav_osd_request(0u);           /* one attempt, queued for the task -- never from the hook */
    return 1u;
}
/* one direction step: the mode decides what the same physical key does.
 * navv39: on the film page UP/DOWN move the grid cursor (row swap), not the list -- the page has
 * no list any more.  LEFT/RIGHT are routed in nav_key() because they are the page-flip keys. */
static void nav_step(int delta)
{
    if (ui_page_index() == V13_LOOKS_PAGE) { film_step(0, delta); return; }
    if (nav_mode == MODE_EDIT) nav_edit_step(delta);
    else nav_move(delta);
}

/* Decode the press edges that hit a configured mask.  Returns 1 when the hold must be released
 * (KEY_BACK in NAV) -- the caller then runs novahold's own release path.  A mask of 0 is never an
 * event, so a card can switch one key off without touching the others.  Order is novanav's: BACK
 * first (the only release), then the page keys, then UP/DOWN, then SET, then AF/AE (counted,
 * unused).  BACK in EDIT is a cancel, not a release: the operator asked to undo, not to leave the
 * menu.  navv3: KEY_PREV/KEY_NEXT are decoded exactly like the others, but both default to 0.
 * navv4 defect A: nav_page_step() now really does ignore them in EDIT (the v3 comment claimed it
 * without a gate); the ignored presses are counted in pageblocked= and change neither the page nor
 * the locked row. */
static u32 nav_key(u32 press)
{
    /* navv39: while the film grid is on screen, LEFT/RIGHT move the cursor instead of flipping the
     * page (the requirement's "^v<> move").  Every other page keeps navv3's page-flip behaviour, so
     * this is one page gate, not a change to the navigation model. */
    int film = (ui_page_index() == V13_LOOKS_PAGE) ? 1 : 0;
    if (cfg.key_back && (press & cfg.key_back)) {
        st.keyev++;
        if (nav_mode == MODE_EDIT) { nav_cancel_edit(); return 0u; }
        return 1u;
    }
    if (cfg.key_prev && (press & cfg.key_prev)) {
        st.keyev++;
        if (film) film_step(-1, 0); else nav_page_step(-1);
    }
    if (cfg.key_next && (press & cfg.key_next)) {
        st.keyev++;
        if (film) film_step(1, 0); else nav_page_step(1);
    }
    if (cfg.key_up && (press & cfg.key_up)) { st.keyev++; nav_step(-1); }
    if (cfg.key_down && (press & cfg.key_down)) { st.keyev++; nav_step(1); }
    if (cfg.key_set && (press & cfg.key_set)) {
        st.keyev++;
        if (film && nav_mode == MODE_NAV) { film_apply(); }
        else if (nav_mode == MODE_EDIT) {
            /* navv38 DEFECT 3 ("SET does not come back"): a row that carries a STRENGTH/PERCENTAGE
             * value is FINISHED when SET saves it -- the operator picked 50 %, saw the picture
             * follow and wants the live view back.  The one such row in the model is the Looks
             * page's strength row (V13_LOOKS_PAGE / V21_STR_ROW).  The request is a flag the swap
             * hook consumes, because only the hook owns "who has the screen"; a refused commit
             * (nav_confirm_bad) leaves the menu up so the reason can be read. */
            int was_page = ui_page_index(), was_row = nav_edit_row;
            nav_confirm_edit();
            if (cfg.away && cfg.autoback && !nav_confirm_bad &&
                was_page == V13_LOOKS_PAGE && was_row == V21_STR_ROW) {
                nav_back_want = 1;
            }
        } else if (v11_page_is_exit_row(ui_page_index(), ui_selected_row())) {
            /* navv22: the "Exit NOVA" action row.  SET is not an EDIT here: it asks for the ONE
             * release path, which paints the notice, holds it ~2 s and restores the funnel --
             * after that this menu can never take the screen again.  Return 1 = "release". */
            st.exit_req = EXIT_MENU;
            return 1u;
        } else if (v11_page_is_camera(ui_page_index()) &&
                   p0_needs_native(ui_selected_row())) {
            /* navv10: this row's item has no committable value here -- either its sub table is 0, so
             * the firmware's level-2 gate 0x0413F8BE would reject the item and the handler would
             * return "success" without writing (the silent no-op the analysis found on 9 of the 32
             * rows), or the row has no value field at all (6 no-ops + 2 action rows).  The honest
             * action is the firmware's OWN screen: level 1 = the open handler 0x0426F412.
             * P0L1=1 (default) also RELEASES the hold, because the screen we just asked the camera to
             * open is the camera's, and our frozen frame would cover it. */
            int nr = ui_selected_row();
            if (cfg.p0l1 == 0u) {
                nav_toast_show("Use the camera's own menu");
            } else {
                (void)p0_open(nr);
                if (cfg.p0l1 == 1u) return 1u;   /* hand the display back (novahold's release path) */
                nav_toast_show("Camera menu opened");
            }
        } else if (v11_page_is_p9(ui_page_index()) &&
                   p9_needs_native(ui_selected_row())) {
            /* navv11: page 9's rows that cannot be committed here (four sub==0 rows and the rows
             * with no field) get the camera's own screen, exactly like page 0's.  P9L1=0/1/2 has
             * P0L1's meaning; a live row (REAL) enters EDIT through the branch above instead. */
            int nr = ui_selected_row();
            if (cfg.p9l1 == 0u) {
                nav_toast_show("Use the camera's own menu");
            } else if (!p9_open(nr)) {
                /* P9REAL=0 (or a row that is not native after all): no call was made, and the
                 * hold must NOT be released -- the operator stays in the menu. */
                nav_toast_show(p9_real() ? "Use the camera's own menu" : "Read-only row");
            } else if (cfg.p9l1 == 1u) {
                return 1u;                       /* hand the display back */
            } else {
                nav_toast_show("Camera menu opened");
            }
        } else if (v11_page_is_p23(ui_page_index())) {
            /* navv11: camera pages 2/3 are PREVIEW ONLY -- there is no level-2 commit path (the
             * analysis found 24/32 and 16/21 rows land in the handler's default branch and write
             * nothing).  SET opens the camera's own level-1 screen when P23L1=1 and hands the
             * display over; P23L1=0 says so and makes no call.  Nothing here writes a field. */
            int pg = ui_page_index(), nr = ui_selected_row();
            if (cfg.p23l1 == 0u || !p23_open(pg, nr)) {
                nav_toast_show("Use the camera's own menu");
            } else {
                return 1u;                       /* level 1 opened the camera's screen */
            }
        } else {
            nav_enter_edit();
        }
    }
    if (cfg.key_afae && (press & cfg.key_afae)) { st.keyev++; }   /* AF/AE: counted, unused */
    return 0u;
}

/* validate KEYADDR once, before the first load, and latch the idle word so a key that was already
 * held when the payload installed is not decoded as a press. */
static void key_setup(void)
{
    u32 t6;
    if (!cfg.keyaddr) return;
    /* The key word must be a word in 0x04000000..0x3FFFFFFF: the top six address bits are 1..15
     * and bits 1:0 are clear.  Expressed on the top bits so that neither 0x04000000 nor
     * 0x40000000 (a project red line that must never appear in the image) is a constant here. */
    t6 = cfg.keyaddr >> 26;
    if (!t6 || t6 >= 16u || (cfg.keyaddr & 3u)) {
        cfg.keybad = 1u;                                     /* fail closed: read nothing at all */
        cfg.keyaddr = 0u;
        return;
    }
    st.keyword = p_peek32(cfg.keyaddr);
}

/* ===========================================================================
 * the hook: suppress the exchange, or let it happen
 * ========================================================================= */
static void log_entry(void);
static void log_final(void);
static void log_periodic(void);
/* navv17: refuse= is spelled by this helper; log_emit() is above the gates, so it needs a
 * forward declaration.  There is no fuse helper to declare -- the module is gone. */
static const char *refuse_name(u32 w);

/* Does the padding still hold OUR stub from a previous flight?
 * The trampoline is NEVER wiped -- not on release, not after a failed install, not when a later
 * flight finds a leftover one.  The firmware's cache helper only runs ICIALLU (the CALLING core),
 * and this payload cannot stop the other cores; a core still holding the old B.W in its I-cache
 * must find executable bytes here or it faults on 0xFF.  install() therefore ADOPTS a leftover
 * stub and rewrites it IN PLACE: the blob is byte-identical except the one hook literal, so the
 * slot never stops being executable.  (reports/hook-safety-2026-12-09.md G2.12/G4.9; DISPHOLD
 * already measured that the camera's power-off leaves this RAM in place.) */
static int slot_is_our_stub(void)
{
    const u8 *blob = stub_h_blob;
    u32 blen = (u32)(stub_h_blob_end - stub_h_blob);
    u32 i, off;
    for (i = 0; i < blen; i++) {
        if (i >= (u32)STUB_H_HOOK_OFF && i < (u32)STUB_H_HOOK_OFF + 4u) continue;
        if (p_peek8(STUB_SLOT + i) != blob[i]) return 0;
    }
    off = blen;
    /* navv4: a previous OSDOFF=1 flight may have left the 28-byte visibility trampoline right
     * after the swap stub.  Recognise it (hook literal excluded) so this install can ADOPT it
     * without wiping anything another core may still execute; anything else there is not ours. */
    if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) {
        if (!osd_off_slot_matches()) return 0;
    }
    off += 28u;
    /* navv7: MUTEKEY=2's 8-byte thunk sits at the fixed offset 76 (0x03E9F0E4), right after the
     * OSDOFF trampoline.  A previous MUTEKEY=2 flight may have left it; it is adopted (rewritten
     * in place with THIS image's handler literal), never wiped -- same P0 rule as the other two. */
    if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) {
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
    for (; off < STUB_SLOT_LEN; off++) if (p_peek8(STUB_SLOT + off) != STUB_SLOT_FILL) return 0;
    return 1;
}

/* put the original funnel bytes back, but only when the site still holds OUR patch word.
 * 0 = restored and read back, 0x41 = read-back mismatch, 0x42 = not our word (not touched),
 * 0x43 = nothing was patched.  The trampoline is deliberately NOT touched (P0-1/P0-3). */
static u32 restore_site(u32 patched)
{
    u8 orig[4];
    u32 ok;
    if (!patched) return REL_NONE;
    if (p_peek32(FUNNEL) != patched) return REL_NOTOURS;    /* never write over somebody else */
    orig[0] = (u8)(FUNNEL_ORIG); orig[1] = (u8)(FUNNEL_ORIG >> 8);
    orig[2] = (u8)(FUNNEL_ORIG >> 16); orig[3] = (u8)(FUNNEL_ORIG >> 24);
    gx9_code_write(FUNNEL, orig, 4u);                       /* IRQ-locked + SMP broadcast (navv7) */
    ok = (p_peek32(FUNNEL) == FUNNEL_ORIG) ? 1u : 0u;
    if (!ok) {                                              /* one retry, like osd_off's restore */
        gx9_code_write(FUNNEL, orig, 4u);
        ok = (p_peek32(FUNNEL) == FUNNEL_ORIG) ? 1u : 0u;
    }
    return ok ? REL_OK : REL_READBK;
}

/* navv7: MUTEKEY is now a three-way switch (0 = off, 1 = the full mute of mute_key.c, 2 = the
 * selective filter of mute_key2.c).  Every way out of the hold goes through mute_release() FIRST,
 * before the OSD plane and the funnel are touched: the key site is firmware code we overwrote. */
static void mute_release(void)
{
    if (cfg.mutekey == 2u) (void)mute_key2_release();
    else if (cfg.mutekey == 1u) (void)mute_key_release();
}
static u32 mute_released_ok(void)
{
    if (cfg.mutekey == 2u) return mute_key2_released_ok();
    if (cfg.mutekey == 1u) return mute_key_released_ok();
    return 0u;
}
/* MUTEKEY=2's default mask: the six keys the menu itself decodes.  KEY_AFAE (AF/AE lock) is
 * deliberately absent, and so are the shutter / power bits we have never decoded. */
static u32 mute_mask_effective(void)
{
    if (cfg.mutemask_set) return cfg.mutemask;
    return cfg.key_up | cfg.key_down | cfg.key_prev | cfg.key_next | cfg.key_set | cfg.key_back;
}

/* ===========================================================================
 * navv22: THE ONE RELEASE PATH (see the navv22 block at the top of the file)
 *
 * nova_release_run(reason, notice, hold):
 *   1. restores the key publisher, the OSD applier + plane, the LUT hook + sections and the UI
 *      recv site, then the funnel -- but the funnel is deferred by `hold` ms so the notice stays up;
 *   2. reads every tracked site back (4 bytes), plus the OSD plane bit and the LUT mode, and sets
 *      restore=ok/FAIL from the READ VALUES (never from what it meant to write);
 *   3. paints the notice into the frozen front buffer when `notice` is set (RAM only);
 *   4. writes nothing to the card: the caller's loop writes the log afterwards.
 * Idempotent: once st.released is set, every later call returns without a store.  The function is
 * the same one for Fn2 / the menu row / the watchdog / the hard keys -- a static check counts the
 * call sites and forbids a second copy of the sequence.
 * ========================================================================= */
static u32 rep_osd_tracked, rep_lut_tracked;

static void rep_add(u32 addr, u32 want)
{
    if (rep_n >= EXIT_REP_MAX) return;
    rep[rep_n].addr = addr;
    rep[rep_n].want = want;
    rep[rep_n].got = p_peek32(addr);
    rep_n++;
}

static void rep_refresh(void)
{
    u32 i;
    for (i = 0; i < rep_n; i++) rep[i].got = p_peek32(rep[i].addr);
    if (rep_osd_tracked) rep_osd_got = osd_off_plane_visible();
    if (rep_lut_tracked) rep_lut_got = lut3d_section_mode(1u);
}

static void rep_score(void)
{
    u32 i, bad = 0;
    for (i = 0; i < rep_n; i++) if (rep[i].got != rep[i].want) bad++;
    if (rep_osd_tracked && rep_osd_got != rep_osd_want) bad++;
    if (rep_lut_tracked && rep_lut_got != rep_lut_want) bad++;
    st.rn = rep_n;
    st.rbad = bad;
    st.rok = (bad == 0u && (st.rel == REL_OK || st.rel == REL_NONE)) ? 1u : 0u;
}

/* how many tracked facts are NOT standard yet -- used to choose the notice's OK/CHECK line before
 * the funnel has been restored.  The funnel's got==want is deferred, so if the site still holds our
 * patch word we trust restore_site()'s read-back-and-retry (and the log carries the real verdict). */
static u32 rep_prelim_bad(void)
{
    u32 i, bad = 0;
    for (i = 0; i < rep_n; i++) {
        if (rep[i].addr == FUNNEL) continue;
        if (rep[i].got != rep[i].want) bad++;
    }
    if (rep_osd_tracked && rep_osd_got != rep_osd_want) bad++;
    if (rep_lut_tracked && rep_lut_got != rep_lut_want) bad++;
    if (p_peek32(FUNNEL) != st.patched && p_peek32(FUNNEL) != FUNNEL_ORIG) bad++;
    return bad;
}

/* Compose + present the 720x480 notice to the frozen front, band by band, exactly the way
 * compose_band() presents the menu page.  Pure RAM / framebuffer work: no card, no firmware site. */
static void notice_paint(u32 bad)
{
    char l2[40];
    u32 b, n = 0;
    if (!st.composed || !st.front || !st.stride) return;      /* DRAW=0: the host frame stays theirs */
    {
        const char *p = "Restored: CHECK";
        u32 i;
        if (!bad) p = "Restored: OK";
        for (i = 0; p[i] && n < 30u; i++) l2[n++] = p[i];
        if (bad) {
            char d[12]; u32 k = 0;
            if (bad >= 10u) d[k++] = (char)('0' + (bad / 10u) % 10u);   /* /10 by a constant */
            d[k++] = (char)('0' + bad % 10u);
            l2[n++] = ' '; l2[n++] = '(';
            for (i = 0; i < k; i++) l2[n++] = d[i];
            l2[n++] = ')';
        }
        l2[n] = 0;
    }
    for (b = 0; b < BANDS; b++) {
        u32 y0 = b * BAND_H, span, y, x;
        g_band(band_buf, (int)y0, BAND_H);
        ui_draw_exit_notice("NOVA removed. Camera restored.", l2, bad ? 0 : 1);
        g_present((u32 *)st.front, 0, (int)st.stride, 0);
        if (cfg.panel_w > SCR_W) {
            for (y = 0; y < BAND_H; y++) {
                u32 *row = (u32 *)(st.front + (y0 + y) * st.stride);
                for (x = SCR_W; x < cfg.panel_w; x++) row[x] = U_BG_OSD;
            }
        }
        span = (u32)(BAND_H - 1u) * st.stride +
               (cfg.panel_w > SCR_W ? cfg.panel_w : SCR_W) * BYTES_PX;
        span = (span + 31u) & ~31u;
        plat_flush((void *)(st.front + y0 * st.stride), span);
        if (cfg.intact) st.hb_osd[b] = hash_fb_band(st.front, st.stride, b);
    }
    st.rerenders++;                                          /* a full composition happened */
}

static void nova_release_finish(void)
{
    if (st.released) return;
    st.rel = restore_site(st.patched);                        /* the funnel: the takeover itself */
    rep_refresh();
    rep_score();
    /* navv49: A COMPLETE RELEASE PROVES THE FLIGHT.  Every site was put back and read back (st.rel
     * says whether that succeeded), so the boot did not merely avoid a reset -- it left the camera
     * in the state it found it.  This is the "normal exit" clear of the contract: a deliberate Fn2
     * / Exit-NOVA / UNINSTALL release resets the counter immediately (RAM only, one record write).
     * A release that CRASHES before this line leaves the claim charged, which is the point. */
    if (st.rel == REL_OK) (void)fuse_proven();
    st.done = 1u;
    st.released = 1u;
    st.exiting = 2u;
}

static void nova_release_run(u32 reason, u32 notice, u32 hold)
{
    if (st.released) return;
    if (!st.exiting) {
        st.exit_reason = reason;
        rep_n = 0;
        rep_osd_tracked = rep_lut_tracked = 0;
        rep_osd_want = rep_osd_got = 0;
        rep_lut_want = rep_lut_got = 0;
        if (st.patched) rep_add(FUNNEL, FUNNEL_ORIG);         /* got filled at finish */

        /* firmware code first: the key publisher is the least reversible site, then the OSD
         * applier/plane, then the LUT hook + its sections.  This is navv19's order. */
        mute_release();
        st.mutel = mute_released_ok();
        if (st.mute == 1u) rep_add(MUTE_SITE, MUTE_SITE_ORIG);
        else if (st.mute == 2u) rep_add(MUTE2_SITE, MUTE2_ORIG);

        if (st.osdoff || st.osdmenu) {
            /* navv38: the MENU-SCOPED patch is put back the same way -- disarm first (the filter
             * passes records through again), which replays the captured records so the OSD plane is
             * on again, then the applier's original 4 bytes.  The disarm leaves the trampoline in
             * place on purpose (P0-1). */
            osd_off_disarm(1);
            rep_add(OSD_APPLIER_ADDR, osd_off_applier_orig());
            rep_osd_tracked = 1u;
            rep_osd_want = 1u;                                /* plane enabled = standard */
            rep_osd_got = osd_off_plane_visible();
        }
        (void)lut3d_hook_release();
        if (st.lutinst) {
            rep_add(LUT_SITE, LUT_SITE_ORIG);
            rep_lut_tracked = 1u;
            rep_lut_want = lut3d_orig_mode(1u);               /* the mode captured at init */
            rep_lut_got = lut3d_section_mode(1u);
        }
        ui_release();
        if (st.uihook == 1u) rep_add(UI_RECV_SITE, UI_RECV_ORIG);

        rep_refresh();
        st.exiting = 1u;
        st.exit_due = p_ticks() + hold;
        if (notice && hold) notice_paint(rep_prelim_bad());
        if (!hold) nova_release_finish();
        return;
    }
    if (!hold) nova_release_finish();
}

/* Per-exchange service: consumes st.exit_req, keeps the notice frame up for EXIT_HOLD_MS, restores the
 * funnel at the deadline.  Returns 0 = normal hook processing, 1 = suppress this exchange (the
 * notice is up), 2 = released (the caller must let the exchange happen for real). */
static u32 nova_exit_service(void)
{
    if (st.released) return 2u;
    if (st.exiting == 1u) {
        if ((int)(p_ticks() - st.exit_due) >= 0) {
            nova_release_run(st.exit_reason, 1u, 0u);
            log_final();
            return 2u;
        }
        return 1u;
    }
    if (st.exit_req) {
        u32 r = st.exit_req;
        st.exit_req = 0u;
        st.exit_req_t = 0u;
        nav_persist();                    /* the SET-EDIT settings: caller, not the release */
        nova_release_run(r, (r == EXIT_FN2) ? 0u : 1u, (r == EXIT_FN2) ? 0u : EXIT_HOLD_MS);
        if (st.released) { log_final(); return 2u; }
        return 1u;
    }
    return 0u;
}

/* ===========================================================================
 * navv28 AWAY: the toggle state machine, the menu entry, the marker
 * ========================================================================= */

/* 1 = the flight is in the PASS state right now: AWAY armed, the menu is not holding the screen.
 * This is the predicate every pass-through branch below is gated on, and with AWAY=0 it is a
 * constant 0 -- that is what keeps a navv26 card's code path untouched. */
static u32 away_pass_state(void)
{
    return (cfg.away && st.away && !st.away_menu && !st.released) ? 1u : 0u;
}

/* The mask the Fn2 tap has to set.  Derived from the two measured masks so the default card needs
 * no new key: the hardware cards spell KEY_BACK=0x480 (Fn2 sets the AF/AE bit as well) and
 * KEY_AFAE=0x400, while a shutter/AE-LOCK press sets 0x400 only -- so the AF/AE bit is removed
 * and a half-press can never open the menu.  A card that spells AWAYKEY uses exactly that word. */
static u32 away_toggle_mask(void)
{
    u32 m;
    if (cfg.awaykey) return cfg.awaykey;              /* the card named the word */
    m = cfg.key_back & ~cfg.key_afae;
    return m ? m : cfg.key_back;
}

/* ONE key word in, one action out.  It never loads the key word itself (the callers keep the
 * "exactly one p_peek32 per exchange" invariant) and never patches a site: the only state it can
 * change is away_menu (through the caller) and, through AWAY_ACT_EXIT, the one release request.
 *
 * NAVV31: THE PRESS IS THE EVENT, AND IT IS JUDGED ON THE BIT.
 *   on = (kw & st.away_key) != 0                      a BIT test, never a whole-word compare
 *   a CHANGE of `on` restarts the debounce; the level flips only after AWAYDB agreeing samples
 *   0 -> 1 (debounced) : the event, when the detector is armed  (AWAY_ACT_TAP)
 *   1 -> 0 (debounced) : nothing but "re-arm" -- the release can never be a trigger
 *   held >= EXIT_HARD_MS : EXIT, decided on the LEVEL, so a missed sample cannot lose it and a
 *                          release cannot cause it (AWAY_ACT_EXIT)
 * navv28 acted on the release and needed both samples; that is what made Fn2 dead on the card
 * (reports/navv31-2026-12-12.md 2).  A key that was already down when the payload installed is
 * still not an event: away_arm starts 0 and the first release arms it. */
static u32 away_key_act(u32 kw)
{
    u32 now = p_ticks();
    u32 on = ((kw & st.away_key) != 0u) ? 1u : 0u;
    if (on != st.away_raw) {              /* the level changed: the debounce restarts */
        st.away_raw = on;
        st.away_cnt = 0u;
    } else if (st.away_cnt < st.away_db) {
        st.away_cnt++;
    }
    /* the debounced level flips only when the samples agree long enough (AWAYDB=0: immediately) */
    if (st.away_lvl != st.away_raw && st.away_cnt >= st.away_db) {
        st.away_lvl = st.away_raw;
        if (st.away_lvl) {
            st.away_seen++;
            if (st.away_arm) {
                st.away_arm = 0u;
                st.away_hold = 1u;
                st.away_press_t = now;
                st.away_tap++;
                return AWAY_ACT_TAP;
            }
        } else {
            st.away_hold = 0u;            /* the hold window closes */
            st.away_arm = 1u;             /* the NEXT press is a new event */
            st.away_fn2ms = (u32)(now - st.away_press_t);
        }
    }
    /* the hold timer runs on the LEVEL, never on an edge: it cannot be lost by a missed sample,
     * and a release cannot make the payload vanish (only a real 2 s hold can). */
    if (st.away_hold && (int)(now - st.away_press_t) >= (int)EXIT_HARD_MS) {
        st.away_fn2ms = (u32)(now - st.away_press_t);
        st.away_hold = 0u;
        st.away_arm = 0u;
        return AWAY_ACT_EXIT;
    }
    return AWAY_ACT_NONE;
}

/* Take the screen for the menu: ONE record read + ONE full composition of every band (two when
 * AWAYBOTH=1).  THE HOOK MUST NOT BLOCK: no pix_guard() (it sleeps up to 15 s -- fatal in the
 * display callback), so a failed record read only means "not this exchange"; the want flag keeps
 * the request alive and the next exchange retries until AWAY_MENU_MS has passed.
 *
 * NAVV31: the install-time pixel heuristic is RECORDED, NOT OBEYED.  front_looks_like_pixels()
 * answers "is this a sane target at INSTALL time?" -- pix_guard() uses it to refuse a blank or
 * garbage scan-out before the first paint, and it accepts only buffers whose alpha byte is
 * 0x00/0xFF at 90 % of its samples.  In PASS-THROUGH the buffer the panel scans is the camera's
 * LIVE FRAME, so the heuristic can refuse the one buffer the menu must be painted into -- and
 * navv28 then swallowed the tap in silence (awaybad=).  The operator asked for the screen with a
 * key press, and rec_load() has already validated the pair (FB_A/FB_B, in range, exact stride), so
 * the composition is memory-safe whatever the sample says.  The verdict stays in away_pix=.
 *
 * AWAYBOTH=1 (default): paint BOTH buffers of the pair.  Which one the panel scans is the one
 * thing this code cannot read, and one page per TAP (not per frame) is cheap next to a menu that
 * does not appear.  Returns 1 when the frame is ours. */
static u32 away_try_menu(void)
{
    rec_t r;
    u32 why;
    why = rec_load(RO_SCR_LCD, &r);
    if (why) { st.away_pix = why; return 0u; }
    st.away_pix = front_looks_like_pixels(r.front, r.stride);    /* measured, not obeyed */
    st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
    st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;
    st.h_exp = compose(r.front, r.stride);
    if (cfg.awayboth && r.back && r.back != r.front) {
        st.away_both++;
        (void)compose(r.back, r.stride);   /* the other buffer of the pair: same page, same bytes */
        st.front = r.front;                /* the record's front stays the one we report */
    }
    st.composed = 1u;
    st.rr = cfg.rerender;
    return 1u;
}

/* navv31: EXIT_HARD must paint navv22's notice, so it needs a frame to paint into.  In the MENU the
 * frame is already ours; in PASS the panel is showing the camera's live frame, so take it once
 * (one composition) and let nova_exit_service() run the SAME release with the notice and the
 * EXIT_HOLD_MS hold.  Returns 0 when the record cannot be read -- the caller then releases without
 * a notice, exactly navv28's behaviour, which is the safe fallback. */
static u32 away_take_for_exit(void)
{
    if (st.away_menu) return 1u;
    if (!away_try_menu()) return 0u;
    /* navv42: the same open moment as the menu's -- "Restored: OK" is our page too, so the camera's
     * OSD planes must not be drawn over it either.  The release path's disarm puts them back. */
    nav_menu_open();
    return 1u;
}

/* navv31: the exit notice goes into both buffers for the same reason the menu does: which one the
 * panel scans is not readable from here, and "Restored: OK" is the ONLY confirmation the operator
 * gets that the payload is gone.  navv22's notice_paint() paints st.front; this paints the other
 * half of the pair with the same code and puts st.front back. */
static void away_notice_both(void)
{
    u32 f;
    if (!cfg.awayboth || !st.back || st.back == st.front || !st.composed) return;
    f = st.front;
    st.front = st.back;
    notice_paint(rep_prelim_bad());
    st.front = f;
}


/* AWAYDOT: a 2x2 magenta marker in the top-right corner of the buffer the NEXT swap scans.
 * It is a lab tracer, not a UI: it is painted into the BACK buffer, which the funnel's real swap
 * makes visible for exactly the frames the camera does not redraw -- so on hardware it can blink
 * instead of standing still.  OFF by default; the point of the mode is an uncontaminated picture.
 * Four integer stores, inside the guard-validated buffer, no cache operation, no call. */
static void away_dot_paint(void)
{
    u32 off, y;
    volatile u32 *row;
    if (!st.back || st.stride < SCR_W * BYTES_PX || st.h < 2u) return;
    off = (SCR_W - 4u) * BYTES_PX;
    for (y = 0; y < 2u; y++) {
        row = (volatile u32 *)(void *)(st.back + (u32)y * st.stride + off);
        row[0] = AWAY_DOT_WORD;
        row[1] = AWAY_DOT_WORD;
    }
    st.away_dotn++;
}

/* the suppress tail the notice uses: *idxp is written with the SAME index (the "swap" the firmware
 * believes it performed) and the GPU queue is drained, exactly like hook_swap's normal suppress. */
static u32 nova_suppress(u32 *idxp)
{
    /* navv28: in pass-through there is nothing to hold.  The AWAY branch of hook_swap returns
     * before this, so reaching it with away && !menu means a caller skipped the state machine --
     * and the honest answer there is "no" (the exchange runs for real). */
    if (away_pass_state()) return 0u;
    if (idxp) *idxp = st.idx;
    ((u32 (*)(void))(EGL_WAIT_CLIENT | 1u))();
    st.eglw++;
    st.suppressed++;
    st.frames++;
    if (cfg.away) st.away_supp++;      /* navv28: the MENU's suppresses, counted apart (asupp=) */
    return 1u;
}

/* ===========================================================================
 * navv22: the card-gone watchdog -- a DEDICATED task, because the one thing this needs is file I/O
 * and the hard rule is that the UI task and the render callback do none.  acre_tsk is the kernel
 * API upstream NOVA uses for exactly this (repo/developer/src/fw.c:607-609).  The task only reads
 * the two card files and sets flags; the release itself (firmware code, framebuffer) runs in the
 * per-exchange service, and the watchdog finishes it only when that service has stalled.
 * ========================================================================= */
static u32 nova_card_present(void)
{
    if (p_fopen(CFG_PATH) == 0) { p_fclose(); return 1u; }
    if (p_fopen(LOADER_CARD) == 0) { p_fclose(); return 1u; }
    return 0u;
}

static void away_beacon_write(void);
static u32 task_tcb_state(u32 id, u32 want_fn, u32 want_pri);
__attribute__((noinline, used)) void nova_wd_tick(void)
{
    u32 now = p_ticks();
    u32 stalled;
    u32 kww = 0u, kwwok = 0u;
    st.wdruns++;
    if (st.released) return;
    /* navv42 DEFECTS B/C: THE OSD TRANSITION IS THE FIRST THING THIS TICK DOES.
     *
     * navv38 put it here, but AFTER the card probe (two p_fopen()s on the SD card), the hard-exit
     * check, this tick's key sample and the stalled-hook close -- so the transition a menu entry
     * asked for could sit behind an unbounded file-system call, and the page was already on the
     * glass by the time the focus box went away.  osd_off_menu_hide()/show() are one firmware call
     * under lock 0x13 each (the visibility builder re-applied through the patched applier), which is
     * exactly why they run on THIS task and never in the display callback -- but they are now the
     * first statement of the tick, ahead of every I/O and every other decision, so the ticket a
     * menu entry takes is paid at the tick's ENTRY, not at its end.
     *
     * ONE attempt per request (osdpending): a refusal is logged (osdms=/osdfail=) and never retried
     * in a storm.  osdgen is the request's generation: a hook that asked for the OPPOSITE transition
     * while this one was running leaves the request OPEN for the next tick, while a transition that
     * simply FAILED does not move it and is therefore not retried (navv38's no-storm rule). */
    if (st.osdmenu && st.osdpending) {
        u32 want = st.osdwant ? 1u : 0u;
        u32 gen = st.osdgen;
        u32 rc = want ? osd_off_menu_hide() : osd_off_menu_show();
        st.osdms = rc;
        if (rc == OSD_OK) {
            st.osdon = want;
            st.osdsw = osd_off_menu_switches();
        } else {
            st.osdfail++;
        }
        st.away_bcn = 1u;                      /* the card must be able to read what happened */
        if (rc == OSD_OK) {
            st.osdretry = 0u;
            st.osdpending = (st.osdgen != gen) ? 1u : 0u;
        } else if (++st.osdretry <= AWAY_OSD_RETRY_MAX) {
            /* navv42: A REFUSAL IS NOT THE END OF THE TRANSITION.  navv38 cleared the latch on the
             * first failure, so one unlucky pass left the planes on for the whole menu.  Retry on
             * the next tick, bounded, so a truly impossible transition still stops. */
            st.osdpending = 1u;
        } else {
            st.osdpending = (st.osdgen != gen) ? 1u : 0u;
        }
    }
    /* navv42: THE FILTER IS RESIDENT, SO IT HEALS.  While we own the screen the camera may rebuild
     * its OSD plane from its own state at any time (mode change, its own key handling); the patched
     * applier only sees the record when the builder runs, and the applier is the thing that zeroes
     * v[8].  Re-assert at most once per AWAY_OSD_FIX_MS, and count it (osdfix=) -- a number the next
     * card can compare against the operator's "the box flickered" report. */
    if ((st.osdoff || st.osdon) && !st.released && osd_off_plane_visible() &&
        (int)(now - st.osdfix_t) >= 0) {
        /* navv43 P1-3: 1, 2, 4, 8 ticks between re-assertions (capped at 8).  The first flicker is
         * repaired on the very next tick; a camera that keeps rebuilding settles into one applier
         * pass per 8 ticks instead of one per tick.  A refusal tightens the backoff again. */
        st.osdfix_t = now + (EXIT_WD_TICK_MS_AWAY << st.osdfix_back);
        if (osd_off_plane_fix() == OSD_OK) {
            st.osdfix++;
            if (st.osdfix_back < 3u) st.osdfix_back++;
        } else if (st.osdfix_back) {
            st.osdfix_back--;
        }
    }
    /* navv36: an AWAY flight reads the key word ONCE per tick here and shares it between the
     * fallback sample and the hard-exit check below -- one load per tick, which is the whole cost
     * of the 10 ms sampler.  AWAY=0 does not take this branch at all (navv34's tick unchanged). */
    if (cfg.away && cfg.keyaddr) { kww = p_peek32(cfg.keyaddr); kwwok = 1u; }
    stalled = (st.last_hook == 0u) || ((int)(now - st.last_hook) > 1000);
    /* navv46 ROOT-CAUSE FIX -- AN AWAY FLIGHT NEVER OPENS A FILE FROM THIS TASK.
     *
     * reports/navv46-2026-12-13.md §2: this probe is the ONLY file I/O the payload performs from a
     * task other than the one that owns the flight.  On navv45's card (2026-12-13) the numbers say
     * it ran INSIDE entry()'s own log write: wdruns=1 (the tick was entered) + awayktlive=0 (it
     * never reached the liveness line 2911, i.e. it stopped in this probe) + awayktask=4 (the key
     * sampler beat four times meanwhile, so real time passed).  p_fopen()/p_fclose() share ONE
     * static stream (plat_gx9.c:91-101) and the firmware's fs_* layer is not reentrant, so a second
     * task opening a file while the first is inside p_file_write() is exactly the defect class that
     * killed navv44 (there: the mount worker's lock 0x19; here: our own log).
     *
     * The tick keeps every other duty (OSD transition, hard exit, key fallback, film service, the
     * beacon, the stalled-hook grace).  What is dropped is only the card-presence probe, whose one
     * purpose was "the operator pulled the card" -- an AWAY flight still exits by Fn2, Exit NOVA and
     * UNINSTALL, and AWAY=0 flights (where this task has been hardware-proven since navv22 at 250 ms
     * and never ticks inside a log write) keep the probe unchanged, byte for byte.
     * cardprobe= in the AWAY block makes "this task opened no file" a number on the next card. */
    if (!cfg.away && (st.wdnext == 0u || (int)(now - st.wdnext) >= 0)) {
        st.wdnext = now + EXIT_WD_PROBE_MS;
        st.cardprobe++;
        if (nova_card_present()) {
            st.wdfail = 0u;
        } else {
            if (st.wdfail < EXIT_WD_FAILS) st.wdfail++;
            if (st.wdfail >= EXIT_WD_FAILS) {
                st.cardgone = 1u;
                if (!st.exit_req && !st.exiting) { st.exit_req = EXIT_CARD; st.exit_req_t = now; }
            }
        }
    }
    /* (b) hard exit fallback: the same key word the hook reads, so a hung menu/UI task cannot
     * swallow BACK+AFAE.  Reading three words per tick is the whole cost. */
    if (cfg.keyaddr && cfg.key_back && cfg.key_afae && !st.exiting) {
        u32 kw = kwwok ? kww : p_peek32(cfg.keyaddr);
        if ((kw & cfg.key_back) && (kw & cfg.key_afae)) {
            if (!st.hardheld) { st.hardheld = 1u; st.hard_since = now; }
            else if ((int)(now - st.hard_since) >= (int)EXIT_HARD_MS && !st.exit_req) {
                st.exit_req = EXIT_HARD;
                st.exit_req_t = now;
            }
        } else {
            st.hardheld = 0u;
            st.hard_since = 0u;
        }
    }
    /* navv31: the AWAY beacon.  The hook only raises away_bcn (it runs in the display callback and
     * must not do file I/O); THIS task writes the one-line a:\\NAVAWAY.LOG, truncating it, so the
     * card always holds the LAST AWAY event even if the operator pulls the card right after the
     * key press.  AWAYLOG=0 turns it off (no open, no write, no key). */
    /* navv36: THE FALLBACK IS UNCONDITIONAL.  navv34 sampled here only when acre_tsk() had returned
     * <= 0, and the card of 2026-12-12 proved that assumption wrong: acre_tsk() returned a positive
     * task id (awaykptask=1) and the task never ran a single iteration (awaypoll=0 over 16.6 s),
     * so the fallback was skipped exactly when it was needed.  This task is measured live (it writes
     * the beacon), so it is the one sampling point that does not depend on the kernel's answer.
     * ONE volatile load per tick; the tick is 10 ms on an AWAY flight (see nova_wd_task). */
    if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);
    /* navv38 DEFECT 2, THE HALF THE HOOK CANNOT DO.  A tap is only turned into a state change by
     * hook_swap(), because the menu state lives there -- but after a SET the camera can stop
     * swapping while our menu is up.  The latch then stays pending for ever, the hook never
     * consumes it, the operator's short Fn2 looks dead, and the only path left is the stalled-hook
     * grace below, i.e. the release ("a long hold uninstalls").  So a pending tap older than
     * AWAY_MENU_STALL_MS closes the menu from HERE.  State latch only: no pixel, no composition,
     * no restore -- and the OSD block right below puts the camera's planes back on the same tick. */
    if (cfg.away && st.away && st.away_menu && st.away_kp_press && st.away_kp_at &&
        (int)(now - st.away_kp_at) >= (int)AWAY_MENU_STALL_MS) {
        st.away_kp_press = 0u;
        st.away_kp_src = 0u;
        st.awaywdc++;                          /* log awaywdc=: the way out the TASK had to take */
        (void)nav_menu_close();
        st.away_bcn = 1u;
    }
    /* navv36: liveness of the sampler task, measured instead of assumed.  A task that the kernel
     * created but never scheduled (the observed failure) has away_kp_taskpoll == 0 forever; one that
     * ran and died stops refreshing away_kp_last.  Either way awayktlive= says so. */
    if (cfg.away) {
        st.away_kp_live = (st.away_kp_taskpoll &&
                           (int)(now - st.away_kp_last) <= (int)AWAY_KP_LIVE_MS) ? 1u : 0u;
    }
    /* navv43 P0-4: THE FILM SET'S CARD I/O, in THIS task.  Placed after every safety decision
     * (OSD transition, hard exit, card-gone, stalled-hook close) so a slow card can delay nothing
     * but itself, and before the beacon so the card it just wrote is behind the line that says it
     * did.  One request per tick; the hook can only ever latch one. */
    if (st.filmwant && !st.exiting && !st.released) film_io_service();
    if (st.away_bcn && cfg.away && cfg.awaylog && !st.released) {
        st.away_bcn = 0u;
        away_beacon_write();
    }
    /* (c) stalled-hook grace: no exchange for > 1 s means the notice can never advance and the
     * funnel would stay patched for ever.  Finish the release from here -- no notice (there is no
     * frame context to paint into that anyone is scanning), but the camera gets its code back. */
    if (!st.exiting && st.exit_req && stalled && st.exit_req_t &&
        (int)(now - st.exit_req_t) >= (int)EXIT_WD_GRACE_MS) {
        u32 r = st.exit_req;
        st.exit_req = 0u;
        nova_release_run(r, 0u, 0u);
        log_final();
    } else if (st.exiting == 1u && stalled && (int)(now - st.exit_due) >= 0) {
        nova_release_run(st.exit_reason, 1u, 0u);
        log_final();
    }
}

static void nova_wd_task(u32 exinf)
{
    (void)exinf;
    for (;;) {
        /* navv36: the tick is 10 ms on an AWAY flight and 250 ms otherwise.  The card probe, the
         * stalled-hook grace and the beacon are all rate-limited by their own deadlines, so the only
         * thing the faster tick changes is how often the key word is read.
         *
         * navv37 (defect 1): WORK BEFORE THE SLEEP on an AWAY flight.  navv34..36 called dly_tsk()
         * FIRST, so a task that is scheduled but never woken by the timer leaves ZERO evidence and
         * ZERO samples -- the 2026-12-12 card's awaywdpoll=0 is exactly that shape.  Doing the tick
         * first makes one scheduling enough to (a) take a sample and (b) move wdruns=, so the next
         * card can tell "never scheduled" from "scheduled, then stuck in dly_tsk".  AWAY=0 keeps
         * navv36's order exactly (the equivalence suite pins the 250 ms path).
         *
         * navv45: YIELD BEFORE THE WORK on an AWAY flight.  navv37 proved the task IS scheduled
         * (125) -- and reports/crashhunt-2026-12-13.md turned that into the crash: acre_tsk() at
         * 0xa1363c preempts entry() three instructions before log_entry() at 0xa13648, and the tick
         * the task runs first (nova_wd_tick -> nova_card_present -> p_fopen "a:\NOVAHOLD.CFG" and
         * "a:\GX9LDR.BIN") happens while entry() is still inside the mount worker that holds lock
         * 0x19 (lock@0x0407CF88, our call@0x0407D030, unlock@0x0407D15A) -> loader3 reset, no
         * when=install.  dly_tsk() is the one yield that hands the CPU back to that worker, so the
         * first tick now happens a full period after acre_tsk() returned, i.e. after unlock.
         * wdboot= keeps navv37's diagnosis: 1 = the task body was entered, 0 = never scheduled. */
        if (cfg.away) st.wd_booted = 1u;
        dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);
        if (cfg.away) nova_wd_tick();
        if (!cfg.away) nova_wd_tick();
    }
}

static void nova_wd_start(void)
{
    int id;
    if (!cfg.exitwatch) return;
    wd_ct.tskatr = TA_ACT;
    wd_ct.exinf = 0u;
    wd_ct.task = nova_wd_task;
    /* navv37 (defect 1): on an AWAY flight the watchdog is created at 125 -- the range a
     * hardware-proven task uses; 200 was accepted by acre_tsk() and never scheduled on the
     * 2026-12-12 card (awaywdpoll=0).  An AWAY=0 flight keeps 200, so its T_CTSK (and therefore
     * its whole flight) stays navv36's byte for byte: that is requirement 1, and the equivalence
     * suite asserts the field. */
    wd_ct.itskpri = cfg.away ? EXIT_WD_PRIO : 200u;
    wd_ct.stksz = (u32)sizeof wd_stack;
    wd_ct.stk = wd_stack;
    id = acre_tsk(&wd_ct);
    st.wd_rc = (u32)id;                  /* navv37: the RAW signed return (log wdrc=)            */
    st.wdtask = (id > 0) ? (u32)id : 0u;
    /* navv37: the watchdog's TCB verdict is an AWAY-flight field (it is printed in the away=
     * block).  Computing it on an AWAY=0 flight would read the kernel's task table -- memory an
     * older-machine test harness does not map, and a read navv36 never made.  Gated, exactly like
     * the loop order and the priority. */
    if (cfg.away) st.wd_tcb = task_tcb_state(st.wdtask, (u32)(void (*)(u32))nova_wd_task,
                                             EXIT_WD_PRIO);
    st.wdreq = cfg.exitwatch_set;
}


/* ===========================================================================
 * navv34: the fast key sampler -- a TASK, because the swap hook only runs once per frame
 * ========================================================================= */

/* ONE sample of the firmware's key word.  This is the whole cost of the fix: one volatile load, one
 * mask test, and -- only when the word holds a NEW nonzero value -- one compare per remembered word.
 * It writes nothing but our own counters; it opens no file, touches no pixel and no patched site, and
 * it never decides anything: tap / hold / exit all stay in hook_swap(), where the display state
 * machine lives.
 *
 * navv36: called from BOTH places, unconditionally, and the caller says which one it is (`src`).
 * The two producers share ONE level (`away_kp_lvl`), so whichever samples first latches the press and
 * the other sees the level already high: a press is one edge, never two, and the hook turns it into
 * exactly one tap whether the task or the watchdog found it. */
static void away_kp_note(u32 kw, u32 src)
{
    u32 on, i;
    st.away_kp_polls++;
    if (src == AWAY_KP_SRC_WD) st.away_kp_wd++;
    on = ((kw & st.away_key) != 0u) ? 1u : 0u;
    if (on) {
        st.away_kp_hits++;
        /* navv38: A LATCH IS ONLY A LATCH IF THE DETECTOR DOES NOT ALREADY KNOW THE KEY IS DOWN.
         * navv34/36 latched every 0->1 edge of the sampler's OWN level, so a sample taken while a
         * press the hook had ALREADY decoded was still holding (the watchdog ticks every 10 ms, a
         * frame is 25-40 ms) raised a SECOND latch.  The hook then fed the detector a synthetic high
         * on the next exchange -- which is usually the RELEASE -- so the release was swallowed and
         * the level stayed high: the operator's next tap produced no edge and "Fn2 does not come
         * back" (reports/navv38-2026-12-12.md 3.2).  A latch is only needed when the hook has NOT
         * seen the press: the detector's level is still 0, or the hook has gone quiet (the camera
         * stopped swapping) and could not have seen it. */
        if (!st.away_kp_lvl &&
            (!st.away_lvl ||
             (int)(p_ticks() - st.last_hook) > (int)AWAY_MENU_STALL_MS)) {
            st.away_kp_lvl = 1u;
            st.away_kp_edges++;
            st.away_kp_press = 1u;              /* consumed by hook_swap(), never acted on here */
            st.away_kp_src = src;               /* which producer the hook must credit */
            st.away_kp_at = p_ticks();          /* navv38: when -- the stalled-hook watchdog */
        }
    } else {
        st.away_kp_lvl = 0u;
    }
    /* navv42 (defect A): THE OTHER KEYS, AS A QUEUE OF EDGES.  The Fn2 latch above answers "did the
     * toggle go down?"; this answers "which other key went down since the last scan, and how many
     * times?".  It is masked with the SAME bits the hook's edge decoder throws away (the toggle, the
     * whole BACK mask and AF/AE), so the two halves can never see each other's keys.
     * EXACTLY ONE PRODUCER: the sampler task when there is one, the watchdog tick only when KEYPOLL=0
     * (no task exists) -- so head is written from one context and the ring needs no lock. */
    {
        u32 oth = kw & ~(st.away_key | cfg.key_back | cfg.key_afae);
        u32 on = oth ? 1u : 0u;
        /* navv42 (red-team P0-2): EXACTLY ONE PRODUCER, BUT NEVER A DEAD ONE.  The sampler task is
         * the producer while it is ALIVE; a task the kernel accepted and never scheduled (the
         * 2026-12-12 shape: awaykptask=1, awaypoll=0) must not silence the fallback too, or two 20 ms
         * taps cost nothing and the queue is simply never fed.  "Alive" is measured, not assumed:
         * the sampler's own heartbeat (away_kp_last, written before its sample) must be younger than
         * AWAY_KP_LIVE_MS.  While it is, the watchdog is a reader only -- so head is still written
         * from one context; once it goes stale the watchdog becomes the producer. */
        if ((src == AWAY_KP_SRC_TASK) ||
            ((int)(p_ticks() - st.away_kp_last) > (int)AWAY_KP_LIVE_MS)) {
            if (on && !st.away_kpq_prev) {        /* 0 -> 1 ONLY: a held key is not an event */
                u32 n = (st.away_kpq_head + 1u) & (AWAY_KPQ_N - 1u);
                if (n != st.away_kpq_tail) {
                    st.away_kpq[st.away_kpq_head] = oth;
                    st.away_kpq_head = n;
                    st.away_kpq_push++;
                } else {
                    st.away_kpq_drop++;           /* full: the newest press is the one to lose */
                }
            }
            st.away_kpq_prev = on;                /* UNCONDITIONAL, every scan (the edge's memory) */
        }
    }
    /* the diagnostic ring: the last DISTINCT nonzero words, so a card whose AWAYKEY mask is wrong
     * still shows WHICH bits the press really sets (log awaykw=).  Once the ring is full it stops
     * recording on purpose: the FIRST distinct values are what identify the press, and a shift would
     * cost more than the four words are worth. */
    if (kw && st.away_kw_n < AWAY_KW_RING) {
        for (i = 0; i < st.away_kw_n; i++) if (st.away_kw[i] == kw) return;
        st.away_kw[st.away_kw_n++] = kw;
    }
}

/* ONE sample = ONE volatile load, then away_kp_note().  This is the task's whole body, and the
 * watchdog's per-tick fallback when it has not already read the word for its own hard-exit check. */
static void away_kp_sample(u32 src)
{
    if (!cfg.keyaddr || !st.away || st.released) return;
    away_kp_note(p_peek32(cfg.keyaddr), src);
}

static void away_kp_task(u32 exinf)
{
    (void)exinf;
    for (;;) {
        /* navv36: the heartbeat is written BEFORE the sample, on every iteration, so "the task ran
         * at all" is answerable even on a card where the sample itself could not be taken.  It is
         * the one counter the watchdog task never moves, i.e. the liveness proof.
         *
         * navv37 (defect 1): and it now runs BEFORE the sleep.  navv34..36 slept first, so a task
         * that was scheduled once and never woken printed awayktask=0 / awayktlive=0 -- the exact
         * 2026-12-12 signature -- and the sampler could not be distinguished from a task that never
         * ran.  With the work first, one scheduling = one heartbeat + one sample. */
        st.away_kp_taskpoll++;
        st.away_kp_last = p_ticks();
        away_kp_sample(AWAY_KP_SRC_TASK);
        dly_tsk(cfg.keypoll ? cfg.keypoll : AWAY_KP_MS);
    }
}

/* navv36: WHAT THE KERNEL REALLY DID WITH THE id acre_tsk() RETURNED.
 * acre_tsk() returned a positive id on the 2026-12-12 card and no task ever ran, so the return value
 * alone cannot be trusted.  The kernel's own record can: acre_tsk() stores the TCB pointer in the
 * task table at 0x03FC28E8[id-1] and the TCB carries 'THRD' at +0, our entry at +0xD8 and our
 * priority at +0xDC (the firmware's TCB initialiser at 0x03FC2A24 copies exactly those fields).
 * Every address is range-checked before it is read, and the function only READS.
 *   0 = no id (AWAY=0 / KEYPOLL=0 / acre_tsk refused)
 *   1 = the table has no entry for this id                    -> the "created" task is a phantom
 *   2 = the entry is not inside RAM / not a TCB ('THRD')      -> phantom or foreign object
 *   3 = a TCB, but the entry/priority are not this task       -> somebody else's slot
 *   4 = the kernel's record of THIS flight's sampler          -> really created */
static u32 task_tcb_state(u32 id, u32 want_fn, u32 want_pri)
{
    u32 tbl, tcb, fn, pri;
    if (!id || id > 512u) return 0u;
    tbl = p_peek32(AWAY_TSK_TBL_PTR);
    if (tbl < AWAY_RAM_LO || tbl >= AWAY_RAM_HI) return 1u;
    tcb = p_peek32(tbl + (id - 1u) * 4u);
    if (!tcb) return 1u;
    if (tcb < AWAY_RAM_LO || tcb >= AWAY_RAM_HI) return 2u;
    if (p_peek32(tcb) != AWAY_TCB_MAGIC) return 2u;
    fn = p_peek32(tcb + AWAY_TCB_OFF_FN);
    pri = p_peek32(tcb + AWAY_TCB_OFF_PRI);
    if (fn != want_fn || pri != want_pri) return 3u;
    return 4u;
}

/* navv36's sampler verdict, unchanged in meaning; navv37 reuses the SAME three-field check for the
 * watchdog task (below), which is what makes "was the fallback task really created?" answerable. */
static u32 away_kp_tcb_state(u32 id)
{
    return task_tcb_state(id, (u32)(void (*)(u32))away_kp_task, AWAY_KP_PRIO);
}

/* Start the sampler.  Reached only by a flight that really installed (V_HOOKED) and only when the
 * card asked for the pass-through: with AWAY=0 nothing is created, so a menu card's task table, its
 * timing and its log stay navv34's.  KEYPOLL=0 is the explicit off switch.
 *
 * navv36: the RAW signed return is kept (log awaykptask=) and the TCB it points at is verified
 * (log awayktcb=).  Neither changes what the flight does -- the watchdog samples on its own tick
 * whether this task exists, was starved or lies -- they only make the next card answerable. */
static void away_kp_start(void)
{
    int id;
    if (!cfg.away || !cfg.keypoll || !cfg.keyaddr) return;
    kp_ct.tskatr = TA_ACT;
    kp_ct.exinf = 0u;
    kp_ct.task = away_kp_task;
    kp_ct.itskpri = AWAY_KP_PRIO;
    kp_ct.stksz = (u32)sizeof kp_stack;
    kp_ct.stk = kp_stack;
    id = acre_tsk(&kp_ct);
    st.away_kp_rc = (u32)id;                  /* RAW, signed: see hstate */
    st.away_kptask = (id > 0) ? (u32)id : 0u;
    st.away_kp_tcb = away_kp_tcb_state(st.away_kptask);
}

/* navv36: the hook's side of the latch.  ONE place consumes it, so "the latch was fed exactly once"
 * is structural rather than repeated in the two branches that call it.  Returns the toggle bits to
 * OR into the word the DETECTOR judges (0 = nothing pending), and credits the producer: awayfed=
 * counts every latch, awaywdfed= only the ones the WATCHDOG's fallback raised -- which is what tells
 * the next card apart ("the fix works through the task" vs "through the fallback" vs "neither"). */
static u32 away_kp_take(void)
{
    u32 src;
    if (!st.away_kp_press) return 0u;
    src = st.away_kp_src;
    st.away_kp_press = 0u;
    st.away_kp_src = 0u;
    st.away_kp_fed++;
    if (src == AWAY_KP_SRC_WD) st.away_kp_wdfed++;
    return st.away_key;
}

/* navv42 (defect A): ONE queued press per call -- the consumer side of the ring.  The bitmap that
 * comes back IS an edge event (the producer only queues 0->1), so the menu hands it to nav_key()
 * directly.  0 = the ring is empty, which is the normal case several frames in a row. */
static u32 away_kp_pop(void)
{
    u32 m;
    if (st.away_kpq_tail == st.away_kpq_head) return 0u;
    m = st.away_kpq[st.away_kpq_tail];
    st.away_kpq_tail = (st.away_kpq_tail + 1u) & (AWAY_KPQ_N - 1u);
    st.away_kpq_pop++;
    return m;
}

/* navv42: drop everything the producer queued -- used by the PASS state, where the direction keys
 * mean nothing, so a press made while walking to the menu cannot fire a page step inside it. */
static void away_kp_drain(void)
{
    while (away_kp_pop()) { }
}

/* returns 1 = suppress the exchange, 0 = let the funnel run.
 * Bounded work: record reads + *idxp write + one eglWaitClient + optional fingerprint sample.
 * No file I/O except the final log and one summary rewrite every LOG_PERIOD_FRAMES suppressed
 * exchanges (navv19); no sleeping, no allocation, and (unless the operator asked for RERENDER=N)
 * no pixel writes. */
u32 hook_swap(u32 surface, u32 *idxp)
{
    rec_t r;
    u32 why;
    /* navv22: the exit service runs BEFORE every other gate.  released -> pass through for ever;
     * notice hold -> keep the frame (the camera gets its screen back when the funnel is restored
     * at the deadline); request -> start the ONE release path here (file I/O stays in the caller,
     * i.e. this loop's log_final after the release, never inside nova_release_run). */
    st.last_hook = p_ticks();
    /* navv49: THE PROOF TICK.  One call per exchange, RAM only: while this flight is unproven it
     * compares the exchange count and the elapsed time against the record's claim; once both
     * thresholds are reached it clears the counter and never does anything again.  Two global loads
     * and one compare on the steady path -- no card access, no firmware access, no lock.  It sits
     * BEFORE every branch of hook_swap (AWAY pass, menu, release, budget) so a flight proves itself
     * whichever branch it lives in. */
    fuse_tick(st.armed, st.frames, st.last_hook);
    /* navv28 AWAY: the pass-through state -- the whole point of the mode.
     *
     * NOTHING is held here: no index rewrite, no eglWaitClient, no composition, no frozen frame.
     * The firmware's own exchange runs, so the LCD scans the camera's live frame -- the one the
     * display chain draws through the LUT section our relay keeps writing -- which is what no
     * payload up to navv26 could ever show (reports/lut-jpeg-test-2026-12-12.md 0).
     *
     * The exit paths are preserved: an EXIT_* request (Fn2 hold / Exit NOVA row / pulling the card)
     * is consumed here and runs nova_release_run() with NO notice and NO hold -- there is no frozen
     * frame to paint into, and the camera already has the screen. */
    if (away_pass_state()) {
        if (st.released) return 0u;
        if (st.exit_req) {                        /* a request made elsewhere (watchdog/card) */
            u32 rq = st.exit_req;
            st.exit_req = 0u;
            st.exit_req_t = 0u;
            nav_persist();
            nova_release_run(rq, 0u, 0u);
            log_final();
            return 0u;
        }
        if (cfg.keyaddr) {
            u32 kw = p_peek32(cfg.keyaddr);
            u32 kd = kw;                     /* navv34: the word the DETECTOR judges */
            u32 act, seen0;
            st.keyreads++;
            st.keyword = kw;
            /* navv34: THE SAMPLER'S EDGE.  The fast task may have seen the press between two
             * exchanges -- in PASS the camera's own UI consumes the same key-scan word, so a short
             * press can be gone by the time this sample happens.  Offer it to the detector as ONE
             * high sample: the detector acts on the level change, so this is exactly one tap, and
             * the next exchange's real word (bit clear) is the release that re-arms it.  The raw
             * word still goes into st.keyword: nothing else in this branch sees the synthetic bit. */
            /* navv36: one helper consumes the latch and credits its producer (awayfed= / awaywdfed=). */
            kd |= away_kp_take();
            /* navv42: PASS does not decode the other keys (they mean nothing to the camera's live
             * view), but a queued press must not survive into the menu: drain the ring here so the
             * first menu exchange cannot fire a page step the operator made while walking to it. */
            away_kp_drain();
            seen0 = st.away_seen;
            act = away_key_act(kd);
            /* navv34: keys= counts the press edges the detector decodes on the AWAY path too.  A
             * press in a pass flight IS a key event; before this the counter stayed 0 however often
             * Fn2 was pressed, which is what made the card log unreadable (reports/navv34 2). */
            if (st.away_seen != seen0) st.keyev++;
            /* navv31: THE PRESS IS THE EVENT.  A tap asks for the menu on the press sample; a 2 s
             * hold asks for the one release path (with navv22's notice, which needs the screen
             * first).  Neither needs the release sample, so a missed release can neither lose the
             * tap nor turn the next press into an exit. */
            if (act == AWAY_ACT_TAP) {
                st.away_want = 1u;               /* one composition, retried per exchange */
                st.away_due = p_ticks() + AWAY_MENU_MS;
                st.away_bcn = 1u;                /* the beacon records the press itself */
                /* navv42 (defects B/C): TWO-PHASE OPEN, phase 1.  The hook latches the want and
                 * QUEUES the OSD transition; it paints nothing.  The gate below (away_osd_wait)
                 * then holds the page back until the watchdog has run the one pass that takes the
                 * camera's focus box off the glass -- so phase 2, the first painted frame, is
                 * already clean.  navv38 queued the same transition AFTER the page was up. */
                nav_osd_request(1u);
            }
            if (st.away_want) {                  /* the tap's composition, ONE try per exchange */
                /* navv42 (defects B/C): AND NOT ONE PIXEL OF THE PAGE UNTIL THE OSD IS OFF.
                 * The camera's OSD plane is composited ABOVE the plane we draw into, so a page
                 * painted before the transition lands is a page with the focus box on it -- which
                 * is exactly what the operator reported.  While the request raised by
                 * nav_menu_open() is still queued (the watchdog has not run its one pass yet) this
                 * exchange is LEFT TO THE CAMERA: nothing is composed, nothing is suppressed, and
                 * the operator keeps seeing the camera's own live view for that frame.  The wait is
                 * bounded by AWAY_OSDWAIT_MS, so a starved watchdog costs one frame, never the menu. */
                if (away_osd_wait()) {
                    st.away_bcn = 1u;
                    return 0u;                   /* the camera's frame, with the camera's OSD */
                }
                if (away_try_menu()) {
                    st.away_want = 0u;
                    st.away_sw++;                /* navv31: the screen changed hands */
                    st.away_bcn = 1u;
                    nav_menu_open();             /* the ONE open moment (state + OSD request) */
                    return nova_suppress(idxp);  /* THIS exchange is the one the menu holds */
                }
                if ((int)(p_ticks() - st.away_due) >= 0) {
                    st.away_want = 0u;           /* the record never settled: stay in pass */
                    st.away_bad++;
                    st.away_bcn = 1u;
                }
            }
            if (act == AWAY_ACT_EXIT) {
                if (!st.exit_req) st.exit_req = EXIT_HARD;
                st.away_bcn = 1u;
                if (!away_take_for_exit()) {
                    /* no frame to paint the notice into: navv28's no-notice release, the safe path */
                    u32 rq = st.exit_req;
                    st.exit_req = 0u;
                    st.exit_req_t = 0u;
                    nav_persist();
                    nova_release_run(rq, 0u, 0u);
                    log_final();
                    return 0u;
                }
            }
            if (st.exit_req) {                   /* the notice is up (or starting): hold it */
                u32 svc2 = nova_exit_service();
                if (svc2 == 1u) { away_notice_both(); return nova_suppress(idxp); }
                if (svc2 == 2u) return 0u;
            }
        }
        if (cfg.awaydot) away_dot_paint();
        st.away_pass++;
        st.frames++;
        /* navv31: the PASS branch is the only place a flight can sit for minutes, and navv28 never
         * wrote a log here (log_periodic() is below this return), so "Fn2 did nothing" and "the
         * hook never ran" produced the same when=install card.  AWAYLOG=1 (default) rewrites the
         * summary every LOG_PERIOD_FRAMES exchanges -- the same throttle the menu already uses. */
        if (cfg.awaylog && --st.logper == 0u) {
            st.logper = LOG_PERIOD_FRAMES;
            log_periodic();
        }
        return 0u;
    }
    {
        u32 svc = nova_exit_service();
        if (svc == 2u) return 0u;
        if (svc == 1u) return nova_suppress(idxp);
    }
    /* P0: once the hold is released, a stale B.W (another core's I-cache, or a restore that did
     * not land) must be HARMLESS.  Returning 0 makes the trampoline replay the two displaced
     * instructions and continue in the funnel, so the exchange really happens -- and it cannot
     * leak into this flight's counters or suppress an exchange for ever. */
    if (st.done) return 0u;
    /* navv17 FIRST-FRAME DEADLINE -- pure RAM, zero card I/O.
     * If the FIRST exchange arrives 30 s or more after install(), never take the screen over:
     * restore the key site, the OSD plane, the LUT site and the funnel, then let THIS exchange run
     * for real.  It cannot fire while the CPU is hung or after a reset (nothing in RAM survives
     * those); the manual card recovery is the documented first-line remedy for that case.
     * navv28: an AWAY flight never takes the screen over, so this self-unload has nothing to
     * protect and is skipped -- otherwise a slow first exchange would silently kill the LUT. */
    if (st.armed && st.frames == 0u && !cfg.away &&
        (p_ticks() - st.t0) >= FIRST_FRAME_DEADLINE_MS) {
        st.late = 1u;
        nova_release_run(EXIT_NONE, 0u, 0u);   /* navv22: the one release path */
        log_final();
        return 0u;
    }
    st.frames++;
    /* navv19: PERIODIC SUMMARY -- independent of Fn2 and of the NAVW10 ring.  Every
     * LOG_PERIOD_FRAMES suppressed exchanges rewrite NOVAHOLD.LOG with when=final, so a user who
     * simply switches the camera off still gets a final report (the real camera's NOVAHOLD.LOG had
     * only when=install after a power-off).  log_periodic() does not set logged_final, so the real
     * release still writes its own, later section. */
    if (st.logper && --st.logper == 0u) {
        st.logper = LOG_PERIOD_FRAMES;
        log_periodic();
    }
    /* navv23 GUARD_MEASURE: ONE round, on the second suppressed exchange of a flight that really
     * installed (or of a probe-only flight); a REFUSE flight must not write a setting.  It is
     * synchronous on purpose: it is an explicit bench measurement, every commit in it is guarded,
     * and its result is a:\\NAVGUARD.LOG.  GUARD_MEASURE without SUBMIT_GUARD is latched OFF in
     * entry(), so the round can never run without the guard. */
    if (cfg.gmeasure && cfg.real && !sg_measure_done() && st.frames >= 2u
        && (st.verdict == V_HOOKED || st.verdict == V_PROBEONLY)) {
        (void)sg_measure_round();
    }
    /* navv25 PSTYLE_PROBE: ONE probe, at the second suppressed exchange, only in a flight that
     * really installed (or a probe-only flight).  It is synchronous on purpose (two submits with a
     * read-back between them), runs only when sg_set_menu() latched the fourth region on, and its
     * result is a:\\NAVPS.LOG plus the REAL=1 summary's psprobe= fields.  The screen says
     * "PS probe: ok" or "PS probe: no effect"; the log says the same in words. */
    if (sg_menu_on() && cfg.real && !ps_probe_done() && st.frames >= 2u
        && st.verdict == V_HOOKED) {
        (void)ps_probe_run((u16)cfg.psitem, (u16)cfg.psvalue);
        if (cfg.draw) nav_toast_show(ps_ok() ? "PS probe: ok" : "PS probe: no effect");
    }
    why = rec_find(surface, &r);
    if (why || !idxp) {
        st.skipped++;
        st.why = why ? why : WHY_SCR;
        return 0u;                                          /* let the firmware swap normally */
    }
    if (st.frames == 1u) {                                  /* first call: latch identity */
        st.rec = r.rec; st.surf = r.surf; st.w = r.w; st.h = r.h;
    }
    /* The whole point of freezing is that this index never moves: the firmware believes it swapped,
     * but *idxp is written back with the same value.  Count any deviation instead of silently
     * overwriting it -- that makes "did the freeze hold?" a number in the card log rather than an
     * inference from the last frame's value.  (st.frames == 1 latches it, so the first call is not a
     * flip.) */
    if (st.frames > 1u && r.idx != st.idx) st.idxflip++;
    st.idx = r.idx; st.stride = r.stride; st.front = r.front; st.back = r.back;

    /* release: budget exhausted -> restore the funnel and let THIS exchange happen for real.
     * navv4: disarm the OSD filter BEFORE the log so the log's osd0= is the restored shadow word.
     * navv5: the key-publisher patch goes back FIRST (it is firmware code we overwrote), then the
     * OSD plane, then the funnel.
     * navv28: an AWAY flight has no budget.  FRAMES/HOLD default to 300 exchanges / 15 s, which on
     * a pass-through card would switch the LUT off after five seconds of live view -- the opposite
     * of what the card is for.  Its exits are explicit (Fn2 hold, Exit NOVA, the card-gone
     * watchdog, UNINSTALL); AWAY=0 keeps the budget exactly as navv26 has it. */
    if (!cfg.away && (st.frames > cfg.frames ||
                      (cfg.hold_ms && (p_ticks() - st.t0) >= cfg.hold_ms))) {
        nav_persist();                          /* caller-side card write (navv19 order) */
        nova_release_run(EXIT_NONE, 0u, 0u);    /* navv22: budget = one release path */
        log_final();
        return 0u;
    }

    /* ---- INTERACTION: exactly ONE p_peek32(KEYADDR) per suppressed exchange -----------------
     * Not reached at all when KEYADDR=0: no load, no compare, no pixel -- novahold, bit for bit.
     * Only a CHANGE of the word is decoded, and only a 0->1 edge acts, so a held key does not repeat
     * and releasing a key is not an event.  A change with no masked bit costs one compare. */
    if (cfg.keyaddr) {
        u32 kw = p_peek32(cfg.keyaddr);
        u32 hard = 0u;
        st.keyreads++;

        /* navv28 AWAY, MENU state: the toggle owns the AWAYKEY bits, so Fn2 means "back to the
         * live view" here (a tap) or "exit" (held >= EXIT_HARD_MS) instead of navv26's "release
         * immediately".  That substitution is deliberate and is stated in the README: on an AWAY
         * card the menu is a temporary view, not the product.  Every OTHER key keeps its navv26
         * meaning -- including SET on the Exit NOVA row, P0L1/P9L1/P23L1's "hand the display back"
         * and the budget-free exit paths -- because they are decoded from a word with the toggle
         * bits cleared. */
        if (cfg.away) {
            u32 kd = kw, act, seen0, ed;
            /* navv42: `ed` is the word the OTHER-KEY edge decoder judges -- this exchange's own
             * sample OR the sampler's remembered word (see away_kp_take_keys).  st.keyword keeps
             * that judged word, never the raw one, so "what did the decoder last see?" has one
             * answer. */
            /* navv34: the same latch consumption in the MENU state -- a press the sampler saw while
             * the menu holds the screen must not be lost on a slow exchange either -- and keys=
             * counts it. */
            /* navv36: one helper consumes the latch and credits its producer (awayfed= / awaywdfed=). */
            kd |= away_kp_take();
            seen0 = st.away_seen;
            act = away_key_act(kd);
            if (st.away_seen != seen0) st.keyev++;
            /* navv31: the same press-edge detector.  In the MENU a tap goes back to pass-through
             * (a state latch -- nothing is recomposed and nothing is restored: the LUT hook and its
             * section are untouched, which is exactly what "the menu is temporary" means), and a
             * 2 s hold asks for the one release path. */
            if (act == AWAY_ACT_TAP) {
                /* navv38 DEFECT 2: ONE tap leaves the menu from ANY state -- including EDIT, which
                 * the old code left latched (nav_mode stayed MODE_EDIT, the row stayed locked and
                 * the next open came back in EDIT).  nav_menu_close() is the single way out. */
                if (nav_mode == MODE_EDIT) st.awayedit++;
                (void)nav_menu_close();
                return 0u;                       /* the camera gets the screen back on THIS one */
            }
            if (act == AWAY_ACT_EXIT) {
                if (!st.exit_req) st.exit_req = EXIT_HARD;
                st.away_bcn = 1u;
            }
            if (st.exit_req) {
                u32 svc = nova_exit_service();
                if (svc == 1u) return nova_suppress(idxp);
                if (svc == 2u) return 0u;
            }
            /* navv42 (defect A): ONE QUEUED PRESS PER EXCHANGE.  A bitmap that comes back from the
             * ring is already an edge (the producer compares with the previous scan), so it goes
             * straight to nav_key() and the level detector below is SKIPPED for this exchange: the
             * same physical press must never be counted twice.  When the ring is empty (the normal
             * case, and the only case on a KEYPOLL=0 card) the raw-word edge decode runs exactly as
             * navv40 had it, and st.keyword is updated on every exchange either way. */
            ed = kw;
            {
                u32 q = away_kp_pop();
                if (q) {
                    u32 svc;
                    if (nav_key(q)) {
                        if (!st.exit_req) st.exit_req = EXIT_FN2;
                        svc = nova_exit_service();
                        if (svc == 1u) return nova_suppress(idxp);
                        if (svc == 2u) return 0u;
                    }
                    if (nav_back_want) {
                        nav_back_want = 0;
                        (void)nav_menu_close();
                        return 0u;
                    }
                } else if (ed != st.keyword) {
                /* The window must not see the toggle bits, the rest of the BACK mask, or the
                 * AF/AE bit:
                 *   - the toggle bits belong to the tap/hold machine above;
                 *   - on the hardware cards KEY_BACK is 0x480, i.e. it CONTAINS the AF/AE bit
                 *     (Fn2 sets both; reports/lut-jpeg-test 0 rule 3), so `press & key_back` is
                 *     true for a bare AF/AE bit.  Leaving it in would make the FIRST Fn2 tap
                 *     release the whole payload instead of opening the menu.  navv26 never hits
                 *     this because it does not split a press from its release; AWAY does.
                 * So on an AWAY card navv26's "single BACK = release" is replaced by
                 * "tap = menu, hold = exit" -- which is the documented product rule (README 2.3),
                 * not an accident of masking. */
                u32 press = (ed & ~(st.away_key | cfg.key_back | cfg.key_afae)) & ~st.keyword;
                st.keyword = ed;
                if (press && nav_key(press)) {
                    if (!st.exit_req) st.exit_req = EXIT_FN2;
                    {
                        u32 svc = nova_exit_service();
                        if (svc == 1u) return nova_suppress(idxp);
                    }
                    return 0u;
                }
                /* navv38 DEFECT 3: SET just SAVED the strength/percentage row and AUTOBACK is on.
                 * nav_key() could not close the menu itself -- only this function owns "who has
                 * the screen" -- so it raised a flag and we take the same way out as the Fn2 tap:
                 * the camera gets the very next exchange, with the look the operator just chose. */
                    if (nav_back_want) {
                        nav_back_want = 0;
                        (void)nav_menu_close();
                        return 0u;
                    }
                }
            }
            st.keyword = ed;                 /* the decoder's memory, updated on EVERY exchange */
            /* navv42 (defect A): HOLD = KEEP PAGING.  A tap is one step (the edge above); a press
             * that is STILL down on the next exchange starts a repeat timer, and after
             * AWAY_REP_DELAY_MS the direction keys repeat every AWAY_REP_MS.  Only PREV/NEXT/UP/DOWN
             * are in the mask: Fn2's 2 s hold is the release, SET must not re-fire, BACK must not
             * re-arm a release.  nav_key() is handed the same `rep` word a real press would carry,
             * so the film grid's cursor, the list scroll and the page flip all repeat through the
             * one decoder (no second key path to keep in step). */
            {
                u32 held = kw & ~(st.away_key | cfg.key_back | cfg.key_afae);
                u32 rep = held & (cfg.key_prev | cfg.key_next | cfg.key_up | cfg.key_down);
                u32 now = p_ticks();
                if (!rep) {
                    st.away_rep_bits = 0u;
                } else if (rep != st.away_rep_bits) {
                    st.away_rep_bits = rep;
                    st.away_rep_t = now;
                    st.away_rep_last = now;
                } else if ((int)(now - st.away_rep_t) >= (int)AWAY_REP_DELAY_MS &&
                           (int)(now - st.away_rep_last) >= (int)AWAY_REP_MS) {
                    st.away_rep_last = now;
                    st.away_rep_n++;
                    if (nav_key(rep)) {
                        if (!st.exit_req) st.exit_req = EXIT_FN2;
                    }
                }
            }
            if (st.exit_req) {
                u32 svc = nova_exit_service();
                if (svc == 1u) return nova_suppress(idxp);
                if (svc == 2u) return 0u;
            }
        } else {
        /* navv22 HARD EXIT: BACK+AFAE held TOGETHER for EXIT_HARD_MS.  This is checked on every
         * exchange, not only on an edge, because the combination has to reach 2 s while both bits
         * stay set.  While it is held, nav_key() must NOT see BACK: its normal Fn2 path would
         * release immediately and the 2 s combination could never fire.  A single BACK (AFAE not
         * held) still runs navv19's Fn2 path; a single AFAE is merely counted by nav_key. */
        if (cfg.key_back && cfg.key_afae &&
            (kw & cfg.key_back) && (kw & cfg.key_afae)) {
            hard = 1u;
            if (!st.hardheld) { st.hardheld = 1u; st.hard_since = p_ticks(); }
            if ((int)(p_ticks() - st.hard_since) >= (int)EXIT_HARD_MS) {
                st.exit_req = EXIT_HARD;
            }
        } else {
            st.hardheld = 0u;
            st.hard_since = 0u;
        }

        if (kw != st.keyword) {
            u32 press = kw & ~st.keyword;
            st.keyword = kw;
            if (press) {
                if (hard) {
                    st.keyev++;                          /* seen, deliberately not acted on yet */
                } else if (nav_key(press)) {            /* BACK in NAV / the Exit NOVA row */
                    if (!st.exit_req) st.exit_req = EXIT_FN2;
                    {
                        u32 svc = nova_exit_service();
                        if (svc == 1u) return nova_suppress(idxp);   /* notice / menu exit holds */
                    }
                    return 0u;                               /* released: this exchange runs */
                }
            }
        }
        /* the 2 s combination reached its deadline on a held word (no new edge) */
        if (st.exit_req) {
            u32 svc = nova_exit_service();
            if (svc == 1u) return nova_suppress(idxp);
            if (svc == 2u) return 0u;
        }
        }
    }

    /* navv8 L1: the hint-row toast is a few frames long, ticked here because this is the only place
     * that runs once per suppressed exchange.  Expiring it repaints the hint row (nothing else). */
    if (nav_toast_left) nav_toast_tick();

    /* is the frozen frame still ours? (8 cache-line drops + 64 reads, every 8th exchange) */
    if (cfg.intact && st.composed && (st.frames & 7u) == 0u) {
        u32 b, bad = 0;
        st.intact_n++;
        for (b = 0; b < BANDS; b++) {
            if (hash_fb_band(r.front, r.stride, b) == st.hb_osd[b]) continue;
            bad++;
            if (cfg.repair) compose_band(r.front, r.stride, b);   /* only the band that was touched */
        }
        st.rep_bands += bad;
        /* Someone else wrote into the frame we froze (the firmware's OSD/UI task, or a plane that is
         * not ours).  REPAIR=1 re-composes ONLY the bands that changed, on the sample tick -- cheaper
         * than the whole page, so the corruption is on screen for less time.
         * intact_ok still counts only the samples found wholly intact, so the log keeps telling the
         * truth about how often the frame is violated; rep_bands says how wide the damage was. */
        if (!bad) st.intact_ok++;
        else if (cfg.repair) st.repairs++;
    }

    /* optional repair (RERENDER=N): re-paint the same page every Nth suppressed exchange.
     * A countdown instead of `suppressed % N`: a runtime modulo pulls in __aeabi_uidivmod. */
    if (cfg.rerender && st.composed) {
        st.rr--;
        if (st.rr == 0u) {
            st.h_exp = compose(r.front, r.stride);
            st.rerenders++;
            st.rr = cfg.rerender;
        }
    }

    *idxp = (u32)r.idx;                                     /* "the exchange happened": same index */
    ((u32 (*)(void))(EGL_WAIT_CLIENT | 1u))();                /* drain the GPU queue (Thumb bit, rule 9) */
    st.eglw++;
    st.suppressed++;
    if (cfg.away) st.away_supp++;      /* navv28: the MENU's suppresses, counted apart (asupp=) */
    return 1u;
}

/* ===========================================================================
 * read-only mechanism probe (before anything is patched)
 * ========================================================================= */
typedef struct {
    u32 n, flips, dAB, pl_ok, init_idx;
    u32 pl_out[4], pl_sel[4], pl_addr[4], pl_sq[4], pl_w[4], pl_h[4];
    u32 site_w[NSITES * 2];
} probe_t;
static probe_t pr;

static void plane_read(void)
{
    u32 i;
    for (i = 0; i < 4u; i++) {
        u32 slot = RO_PLANE_TAB + i * PLANE_SLOT;
        pr.pl_out[i]  = p_peek32(slot + 0x04u);
        pr.pl_sel[i]  = p_peek32(slot + 0x08u);
        pr.pl_addr[i] = p_peek32(slot + 0x0Cu);
        pr.pl_sq[i]   = p_peek32(slot + 0x14u);
        pr.pl_w[i]    = p_peek32(slot + 0x18u);
        pr.pl_h[i]    = p_peek32(slot + 0x1Cu);
    }
}

static void probe_run(const rec_t *r)
{
    u32 i, j, k, a, b;
    pr.n = 0; pr.flips = 0; pr.dAB = 0; pr.init_idx = r->idx;
    for (i = 0; i < SURV_ROWS; i++) {
        if (cfg.inv) {
            dc_clean_inv((void *)(r->front + (u32)surv_row[i] * r->stride), SCR_W * BYTES_PX);
            dc_clean_inv((void *)(r->back + (u32)surv_row[i] * r->stride), SCR_W * BYTES_PX);
        }
        for (j = 0; j < SURV_COLS; j++) {
            a = p_peek32(r->front + (u32)surv_row[i] * r->stride + (u32)surv_col[j] * 4u);
            b = p_peek32(r->back + (u32)surv_row[i] * r->stride + (u32)surv_col[j] * 4u);
            if (a != b) pr.dAB++;
        }
    }
    plane_read();
    for (i = 0; i < NSITES; i++) {
        pr.site_w[2 * i] = p_peek32(SITES[i].addr);
        pr.site_w[2 * i + 1] = p_peek32(SITES[i].addr + 4u);
    }
    pr.pl_ok = 1u;
    for (k = 0; k < PROBE_N; k++) {                          /* present rate, index only */
        u32 idx = p_peek16(r->rec + 0x0Eu);
        if (idx != pr.init_idx) { pr.flips++; pr.init_idx = idx; }
        pr.n++;
        dly_tsk(16);
    }
}

/* ===========================================================================
 * install (fail-closed, in the order the checks have to happen) -- DISPHOLD's ladder
 * ========================================================================= */
static u32 install(void)
{
    u32 blen = (u32)(stub_h_blob_end - stub_h_blob);
    u32 hook_val = THUMB(hook_swap);
    u8 bw[4];
    u8 tmp[STUB_SLOT_LEN];
    u32 i, site, patch;
    st.stub_len = blen;
    if (!(hook_val & 1u)) return WHY_THUMB;                     /* PAYLOAD-RULES 9 */

    /* (a) the funnel we are riding on must be the one we analysed.  Its own 4 bytes are judged
     *     three ways in (d); the neighbours and the literal are independent of the patch. */
    site = p_peek32(FUNNEL);
    st.sitew = site;
    if (p_peek16(FUNNEL_PREV) != 0xE8BDu) return WHY_FUNNEL;
    if (p_peek32(FUNNEL_LIT_ADDR) != FUNNEL_LIT_VALUE) return WHY_FUNNEL;   /* hard-coded address */
    if (p_peek16(CHK_INDEXWRITE) != CHK_INDEXWRITE2) return WHY_FUNNEL;     /* its only caller  */

    /* (b) the loader-hook slot must still be our 1.53 stub (first 8 bytes of out/loader_gx9.bin) */
    if (p_peek32(LOADER_SLOT) != LOADER_SLOT_W0) return WHY_SLOT;

    /* (c) encode the B.W and prove it decodes back to the stub before it is written */
    if (enc_bw(FUNNEL, STUB_SLOT, bw)) return WHY_ENC;
    if (dec_bw(bw, FUNNEL) != STUB_SLOT) return WHY_ENC;
    patch = (u32)bw[0] | ((u32)bw[1] << 8) | ((u32)bw[2] << 16) | ((u32)bw[3] << 24);

    /* (d) the site three ways (P0-2):
     *     ORIG      -> normal install;
     *     OUR_PATCH -> ADOPT it.  A previous flight (or a release whose write-back did not land)
     *                  left OUR B.W here; refusing would strand the site patched for ever, so this
     *                  install takes the hook over and the stub below gets THIS payload's literal;
     *     OTHER     -> refuse and log the word (sitew=).  Never write over it. */
    st.orig = FUNNEL_ORIG;
    st.patched = 0u;
    if (site == FUNNEL_ORIG) {
        /* normal */
    } else if (site == patch) {
        st.patched = patch;
    } else {
        /* novahold's published code for "the funnel's own bytes are not what we analysed" is
         * 0x21; the exact word we saw goes into the log as sitew=. */
        return WHY_FUNNEL;
    }

    /* (e) the 104 B of padding: untouched 0xFF, or verifiably a trampoline WE wrote before.  It is
     *     never wiped -- see slot_is_our_stub(): another core may still be executing the old B.W. */
    if (p_peek8(STUB_SLOT) != (u8)STUB_SLOT_FILL) {
        if (!slot_is_our_stub()) {
            st.rel = restore_site(patch);           /* repair a site aimed at unusable bytes */
            return WHY_SLOT;
        }
        st.cleaned = 1u;                            /* recycled in place (log cleaned=) */
    }

    /* (f) the stub blob is the shape the offsets above claim */
    if (blen > STUB_SLOT_LEN || STUB_H_HOOK_OFF + 4u > blen || STUB_H_SITE_OFF + 4u > blen
        || STUB_H_CONT_OFF + 4u > blen
        || ro_u32(stub_h_blob + STUB_H_HOOK_OFF) != 0u
        || ro_u32(stub_h_blob + STUB_H_SITE_OFF) != FUNNEL_LIT_ADDR
        || ro_u32(stub_h_blob + STUB_H_CONT_OFF) != ((FUNNEL_CONT) | 1u)) {
        if (st.patched) st.rel = restore_site(st.patched);
        return WHY_BLOB;
    }

    /* (g) write the stub with its hook literal filled in, then read the whole thing back.  A
     *     recycled slot differs ONLY in that literal, so the code being executed never changes. */
    for (i = 0; i < blen; i++) tmp[i] = stub_h_blob[i];
    tmp[STUB_H_HOOK_OFF + 0u] = (u8)(hook_val);
    tmp[STUB_H_HOOK_OFF + 1u] = (u8)(hook_val >> 8);
    tmp[STUB_H_HOOK_OFF + 2u] = (u8)(hook_val >> 16);
    tmp[STUB_H_HOOK_OFF + 3u] = (u8)(hook_val >> 24);
    gx9_code_write(STUB_SLOT, tmp, blen);      /* IRQ-locked stores + SMP broadcast (navv7) */
    for (i = 0; i < blen; i++) if (p_peek8(STUB_SLOT + i) != tmp[i]) {
        if (st.patched) st.rel = restore_site(st.patched);   /* adopted site: give it back */
        return WHY_READBK;                                  /* never wipe the slot */
    }
    if (p_peek32(STUB_SLOT + STUB_H_HOOK_OFF) != hook_val) {
        if (st.patched) st.rel = restore_site(st.patched);
        return WHY_READBK;
    }

    /* (h) patch the funnel (or confirm the adopted B.W), flush, read back.  A write that did not
     *     land whole is undone UNCONDITIONALLY: we are the ones who just wrote this site. */
    st.patched = patch;
    gx9_code_write(FUNNEL, bw, 4u);            /* IRQ-locked stores + SMP broadcast (navv7) */
    if (p_peek32(FUNNEL) != st.patched) {
        u8 o[4];
        st.patched = 0u;                             /* the site is not usable as a patch */
        o[0] = (u8)(FUNNEL_ORIG); o[1] = (u8)(FUNNEL_ORIG >> 8);
        o[2] = (u8)(FUNNEL_ORIG >> 16); o[3] = (u8)(FUNNEL_ORIG >> 24);
        gx9_code_write(FUNNEL, o, 4u);               /* undo OUR OWN partial write (navv7 door) */
        st.rel = (p_peek32(FUNNEL) == FUNNEL_ORIG) ? REL_OK : REL_READBK;
        if (st.rel != REL_OK) {
            gx9_code_write(FUNNEL, o, 4u);
            st.rel = (p_peek32(FUNNEL) == FUNNEL_ORIG) ? REL_OK : REL_READBK;
        }
        return WHY_VERIFY;
    }
    return 0;
}

/* ===========================================================================
 * logging (truncate-writes: one from entry, one from each release/periodic summary;
 * PAYLOAD-RULES 8 -- each write replaces the old content)
 * ========================================================================= */
typedef struct { char *p; u32 n; } sbuf;
static void sb_s(sbuf *s, const char *z) { u32 i = 0; while (z[i] && s->n) { s->p[0] = z[i]; s->p++; s->n--; i++; } }
static void sb_d(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0 && s->n; i--) { s->p[0] = t[i - 1]; s->p++; s->n--; }
}
/* navv36: SIGNED decimal, for the one field that is a kernel RETURN CODE (acre_tsk -> awaykptask=).
 * uITRON errors are negative (-1 E_SYS, -11 E_PAR, -17 E_NOMEM, -25 E_NOSPT...); printing them as
 * 4294967295 would lose exactly the information the field exists for, so the sign is kept. */
static void sb_i(sbuf *s, int v)
{
    if (v < 0) { sb_s(s, "-"); sb_d(s, (u32)(-(v + 1)) + 1u); }
    else sb_d(s, (u32)v);
}
static void sb_x8(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--; }
}

/* two hex digits, upper case: the mute= refusal codes print as `0x4x` (0x47 = KEYADDR refused),
 * which is the spelling the card pack and the tests quote. */
static void sb_x2(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    if (!s->n) return; s->p[0] = hx[(v >> 4) & 15u]; s->p++; s->n--;
    if (!s->n) return; s->p[0] = hx[v & 15u]; s->p++; s->n--;
}

/* navv35 F3: eight signature bytes as 16 hex digits in MEMORY order (byte 0 first), i.e. the way a
 * section dump reads: 0F 71 73 4C 17 58 33 4C -> 0F71734C1758334C.  Used for lutsig=/lutshadow= so
 * the two can be compared with the firmware's own compare fields by eye. */
static void sb_sig(sbuf *s, const u8 sig[8])
{
    u32 i;
    for (i = 0; i < 8u; i += 4u) {
        u32 w = ((u32)sig[i] << 24) | ((u32)sig[i + 1u] << 16) |
                ((u32)sig[i + 2u] << 8) | (u32)sig[i + 3u];
        sb_x8(s, w);
    }
}

/* 0 or 0x4x: the release verdict spelling the card log and the tests quote. */
/* navv31: the AWAY beacon -- one line, written by the WATCHDOG task (never by the display
 * callback), truncating a:\\NAVAWAY.LOG so the card always carries the LAST thing the flight did.
 * This is the answer to "the tap did nothing and the log only said when=install": tap/seen/ent/ex/
 * bad/fn2ms/pix are the detector's whole story for one press. */
static void away_beacon_write(void)
{
    char b[AWAY_BCN_LEN];
    sbuf t;
    u32 n;
    t.p = b; t.n = (u32)sizeof b - 1u;
    sb_s(&t, "NAVV43 away=1 state=");
    if (!st.away) sb_s(&t, "off");
    else sb_s(&t, st.away_menu ? "menu" : "pass");
    sb_s(&t, " tap="); sb_d(&t, st.away_tap);
    sb_s(&t, " seen="); sb_d(&t, st.away_seen);
    sb_s(&t, " ent="); sb_d(&t, st.away_ent);
    sb_s(&t, " ex="); sb_d(&t, st.away_ex);
    sb_s(&t, " bad="); sb_d(&t, st.away_bad);
    sb_s(&t, " fn2ms="); sb_d(&t, st.away_fn2ms);
    sb_s(&t, " pix=0x"); sb_x2(&t, st.away_pix);
    sb_s(&t, " db="); sb_d(&t, st.away_db);
    sb_s(&t, " keyreads="); sb_d(&t, st.keyreads);
    sb_s(&t, " poll="); sb_d(&t, st.away_kp_polls);
    sb_s(&t, " hit="); sb_d(&t, st.away_kp_hits);
    sb_s(&t, " apass="); sb_d(&t, st.away_pass);
    sb_s(&t, " asupp="); sb_d(&t, st.away_supp);
    sb_s(&t, " awaykey=0x"); sb_x8(&t, st.away_key);
    sb_s(&t, "\n");
    n = (u32)((sizeof b - 1u) - t.n);
    (void)p_file_write(AWAY_BCN_PATH, b, n);      /* swallow: PAYLOAD-RULES 5 */
}
static void sb_rel(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    if (!v) { sb_d(s, 0u); return; }
    sb_s(s, "0x");
    if (!s->n) return; s->p[0] = hx[(v >> 4) & 15u]; s->p++; s->n--;
    if (!s->n) return; s->p[0] = hx[v & 15u]; s->p++; s->n--;
}

/* navv13 LUTPROBE: one section as one token: valid,unit,flags,value,mode,sig0,sig1,serial */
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

/* navv35: ONE static text buffer for the card's log writes.  The boot beacon and the report can
 * never run at the same time (the beacon is written once in entry(), before any log_emit()), so
 * they share it -- that is what keeps F3 from costing a second 4 KiB of .bss. */
static char g_logbuf[4096];

/* navv37 (defect 2): THE LOG TARGET AND THE BOOT NUMBER.
 * g_logpath is where every write of THIS flight goes.  AWAY=0 keeps the historical
 * a:\NOVAHOLD.LOG and never opens the counter file (byte-identical flights, requirement 1); an
 * AWAY flight picks its slot from a:\NOVABOOT.DAT and starts every line with "boot#N t_entry=".
 * Slot 0 keeps the historical NAME on purpose: every existing log reader, the operator's
 * instructions and this project's own suites keep finding a log at a:\NOVAHOLD.LOG on the first
 * boot, and the three extra slots are what survive the second, third and fourth boots. */
static const char *g_logpath = LOG_PATH;
static u32 g_boot;          /* boot#N, 0 = no boot header (AWAY=0)                     */
static u32 g_entry_t;       /* p_ticks() when entry() reached the config stage         */
static u32 g_t_card;        /* navv43 P1-2: p_ticks() when entry() started (card insert) */

static u32 boot_counter_read(void)
{
    u8 b[8];
    if (p_file_read(BOOT_PATH, b, 8u) != 8) return 0u;
    if (b[0] != BOOT_MAGIC0 || b[1] != BOOT_MAGIC1 || b[2] != BOOT_MAGIC2 || b[3] != BOOT_MAGIC3)
        return 0u;
    return (u32)b[4] | ((u32)b[5] << 8) | ((u32)b[6] << 16) | ((u32)b[7] << 24);
}

static void boot_counter_write(u32 v)
{
    u8 b[8];
    b[0] = BOOT_MAGIC0; b[1] = BOOT_MAGIC1; b[2] = BOOT_MAGIC2; b[3] = BOOT_MAGIC3;
    b[4] = (u8)v; b[5] = (u8)(v >> 8); b[6] = (u8)(v >> 16); b[7] = (u8)(v >> 24);
    (void)p_file_write(BOOT_PATH, b, 8u);      /* swallow: PAYLOAD-RULES 5 */
}

static void log_path_select(void)
{
    static const char *const slot[LOG_SLOTS] = {
        "a:\\NOVAHOLD.LOG", "a:\\NOVAHOL1.LOG", "a:\\NOVAHOL2.LOG", "a:\\NOVAHOL3.LOG"
    };
    u32 n;
    g_entry_t = p_ticks();
    g_boot = 0u;
    g_logpath = LOG_PATH;
    if (!cfg.away || cfg.uninstall) return;
    n = boot_counter_read() + 1u;
    if (n == 0u || n > 99999999u) n = 1u;      /* a torn counter never makes an absurd file */
    g_boot = n;
    boot_counter_write(n);
    g_logpath = slot[(n - 1u) % LOG_SLOTS];
}

/* navv35 F3: the BOOT BEACON.  One line, written immediately after cfg_load() and BEFORE the
 * gates/install, so a flight that never reaches log_entry() still leaves evidence that the payload
 * ran.  Same file as the report (a:\\NOVAHOLD.LOG), so a later install/final line simply overwrites
 * it -- what the beacon answers is "did THIS boot get past the card config?", which is exactly the
 * question the silent first-boot case (M1) could not answer before.  It is written only for an
 * AWAY flight: that is the delivery whose first frame must be explainable, and keeping every
 * AWAY=0 flight byte-identical to navv31 is a hard requirement (test_navv35_equiv.py).  An
 * UNINSTALL card is restore-only and writes nothing but its own line. */
static void boot_beacon_write(void)
{
    sbuf t;
    u32 n;
    t.p = g_logbuf; t.n = (u32)sizeof g_logbuf - 1u;
    if (g_boot) {                               /* navv37: the boot marker leads every line */
        sb_s(&t, "boot#"); sb_d(&t, g_boot);
        sb_s(&t, " t_entry="); sb_d(&t, g_entry_t);
        sb_s(&t, " ");
    }
    sb_s(&t, "NOVA-GX9 NOVANAV-EDIT v1 gxld=0x"); sb_x8(&t, p_peek32(0x00A13000u + 4u));
    sb_s(&t, " when=boot seal="); sb_d(&t, nav_seal_rc);
    sb_s(&t, " t_boot_ms="); sb_d(&t, p_ticks());
    sb_s(&t, " cfg="); sb_d(&t, cfg.keys);
    sb_s(&t, " cfgfile="); sb_d(&t, cfg.file);
    sb_s(&t, " away="); sb_d(&t, cfg.away);
    sb_s(&t, " cfgtrunc="); sb_d(&t, cfg.trunc);
    sb_s(&t, " luthook="); sb_d(&t, cfg.luthook);
    sb_s(&t, " lutprobe="); sb_d(&t, cfg.lutprobe);
    sb_s(&t, " lutstr="); sb_d(&t, cfg.lutstr_set ? cfg.lutstr : 0xFFFFFFFFu);
    sb_s(&t, " settle="); sb_d(&t, cfg.settle_ms);
    sb_s(&t, "\n");
    n = (u32)((sizeof g_logbuf - 1u) - t.n);
    (void)p_file_write(g_logpath, g_logbuf, n);    /* swallow: PAYLOAD-RULES 5 */
}

/* navv19: mode 0 = install section (once), 1 = final section (once), 2 = PERIODIC final section
 * (every LOG_PERIOD_FRAMES frames; deliberately does NOT set logged_final, so a later real release
 * still writes).  Modes 1 and 2 both spell when=final: the periodic write IS the final summary. */
static void log_emit(u32 mode)
{
    char *log = g_logbuf;
    sbuf s;
    u32 len, i;
    if (mode == 1u) { if (st.logged_final) return; st.logged_final = 1u; }
    else if (mode == 0u) { if (st.logged_entry) return; st.logged_entry = 1u; }

    s.p = log; s.n = (u32)sizeof g_logbuf - 1u;
    if (g_boot) {                               /* navv37: same marker as the beacon */
        sb_s(&s, "boot#"); sb_d(&s, g_boot);
        sb_s(&s, " t_entry="); sb_d(&s, g_entry_t);
        sb_s(&s, " ");
    }
    sb_s(&s, "NOVA-GX9 NOVANAV-EDIT v1 gxld=0x"); sb_x8(&s, p_peek32(0x00A13000u + 4u));
    /* navv6 payload self-check: seal= 0 = the GX9S trailer verified (CRC/ABI/fw/flags all matched),
     * 1 = an exact-length pre-trailer image ran under the documented legacy policy.  A payload that
     * failed the check never reaches this line (it returned before init_mem()), so a log that
     * exists at all is evidence the image passed. */
    sb_s(&s, " seal="); sb_d(&s, nav_seal_rc);
    /* navv47 BOOT GUARD.  Printed when it CHANGED something (guard=1), when it REFUSED (guard=2),
     * and on every AWAY flight -- the delivery mode -- so that "the guard ran and found nothing"
     * (guard=0 stale=0) is a fact on the card's own log.  An AWAY=0 clean flight prints NOTHING
     * here: that is requirement 1, navv46's bytes unchanged (the same convention navv46 uses for
     * awaycfg=/osdsite=/cardprobe=).  gwhy=/gsite=/gsitew= are the refusal's evidence: which site
     * and the exact word that is not ours, so a refused card names the foreign patch it found
     * instead of only saying "why". */
    if (cfg.away || st.guard != GUARD_CLEAN) {
        sb_s(&s, " guard="); sb_d(&s, st.guard);
        sb_s(&s, " stale="); sb_d(&s, st.stale);
        if (st.guard == GUARD_REFUSE) {
            sb_s(&s, " gwhy=0x"); sb_x8(&s, st.gwhy);
            sb_s(&s, " gsite=0x"); sb_x8(&s, st.gsite);
            sb_s(&s, " gsitew=0x"); sb_x8(&s, st.gsitew);
        }
    }
    /* navv17: the gates' evidence.  Emitted only when the card asked for at least one of them, so
     * FUSE=SAFE=IDGATE=0 prints EXACTLY navv14's line (test_navv17_equiv.py pins that).
     *   fuse=retired  the card still says FUSE=1; the feature is gone and NO file is touched.
     *   refuse=       THE single reason code this version can produce: "-" / safefile / idgate.
     * There is deliberately no boot=/fail=/stage=/fslot=/flog=: those were the fuse's state and
     * this payload has none. */
    if (cfg.fuse || cfg.safe || cfg.idgate) {
        if (cfg.fuse) sb_s(&s, " fuse=retired");
        sb_s(&s, " refuse="); sb_s(&s, refuse_name(st.why));
    }
    /* navv49: THE BOOT-ATTEMPT FUSE, as numbers.  Every field is emitted only when this boot saw
     * or did something, so a first boot (and every AWAY=0 equivalence scenario, which is one)
     * prints exactly navv46's line -- that is what keeps the equivalence byte for byte.
     *   fuse_kept<N>   a valid record was found; N = boots it had recorded before this one.  This
     *                  is also the DRAM experiment: fuse_kept1 on a second boot proves the record
     *                  survived the payload reload (and, on the bench, a reset / a power-off).
     *   fuse_fail<N>   the consecutive-unproven count this boot inherited (0 = none, never printed)
     *   fuse_try<N>    the count this boot's own claim wrote (printed only when it is > 1, i.e.
     *                  when this boot is itself inside a loop)
     *   fuse=ok        this flight proved itself (30 s / 120 exchanges, or a complete release)
     *   fuse=recovered the operator cleared a fused record on this boot (token / Fn2+SET)       */
    if (fuse_seen()) { sb_s(&s, " fuse_kept"); sb_d(&s, fuse_total_seen()); }
    if (fuse_fail_seen()) { sb_s(&s, " fuse_fail"); sb_d(&s, fuse_fail_seen()); }
    if (fuse_claim_fail() > 1u) { sb_s(&s, " fuse_try"); sb_d(&s, fuse_claim_fail()); }
    if (fuse_recovered()) sb_s(&s, " fuse=recovered");
    /* fuse=ok is the LIVENESS proof only (30 s / 120 exchanges).  A clean release also clears the
     * counter, but it must not print: several equivalence scenarios end in a release and their log
     * is compared to navv46's byte for byte (test_navv43_equiv E3/E14).  The record still shows it. */
    if (fuse_tick_ok()) sb_s(&s, " fuse=ok");
    sb_s(&s, " when="); sb_s(&s, mode ? "final" : "install");
    sb_s(&s, " verdict=");
    if (st.verdict == V_HOOKED) { sb_s(&s, st.done ? "HOOKED-THEN-RELEASED" : "HOOKED"); }
    else if (st.verdict == V_PROBEONLY) { sb_s(&s, "PROBEONLY"); }
    else { sb_s(&s, "REFUSE"); }
    sb_s(&s, " why=0x"); sb_x8(&s, st.why);
    /* navv17: printed only when the pure-RAM first-frame deadline actually fired (see hook_swap).
     * A normal flight never prints it, so the all-switches-off line stays navv14's. */
    if (st.late) sb_s(&s, " late=1");
    sb_s(&s, " cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
    /* navv43: navv42's truncation alarm, byte for byte as navv42 printed it, plus navv41's
     * cfglen=/cfgmax= so a clipped file can be sized immediately. */
    if (cfg.trunc) {
        sb_s(&s, " cfgtrunc=1");
        sb_s(&s, " cfglen="); sb_d(&s, cfg.len);
        sb_s(&s, " cfgmax="); sb_d(&s, (u32)(sizeof cfgbuf - 1u));
    }
    /* navv43 (navv41 defect 0): the CONFIGURED away value.  navv41 printed it on every flight; this
     * build prints it only on an ARMING flight (AWAY=1 or LUTARM=1) so an AWAY=0 card keeps
     * navv42's exact summary line and the 14-scenario equivalence stays byte for byte.  The
     * redundancy that made the 2026-12-12 accident possible is still covered: a card that spells
     * LUTARM=1 prints awaycfg=0 when its AWAY=1 was lost.  Read-only echo: no branch reads it. */
    if (cfg.away || cfg.lutarm) { sb_s(&s, " awaycfg="); sb_d(&s, cfg.away); }
    if (cfg.holdmax_set) { sb_s(&s, " holdmax="); sb_d(&s, cfg.holdmax); }
    if (cfg.lutarm) sb_s(&s, " lutarm=1");
    /* navv37 (defect 2): printed ONLY when the first card read failed, so a card that reads its
     * config on the first attempt prints exactly navv36's line (every equivalence scenario does
     * that) while a first-boot race is visible even on a card that fell back to the defaults. */
    if (cfg.cfgretry) { sb_s(&s, " cfgretry="); sb_d(&s, cfg.cfgretry); }
    sb_s(&s, " site=0x"); sb_x8(&s, FUNNEL);
    sb_s(&s, " slot=0x"); sb_x8(&s, STUB_SLOT);
    sb_s(&s, " stub="); sb_d(&s, st.stub_len);
    sb_s(&s, " cleaned="); sb_d(&s, st.cleaned);
    /* P0: rel= is the release-path verdict (0 = the original bytes are back and read back,
     * 0x41 = the write-back did not read back, 0x42 = the site was not our patch word and was
     * left alone, 0x43 = nothing was patched).  sitew= is the funnel word install() actually READ,
     * so a refusal names what it found instead of only saying "why". */
    sb_s(&s, " rel="); sb_rel(&s, st.rel);
    sb_s(&s, " sitew=0x"); sb_x8(&s, st.sitew);

    /* navv22 EXIT: the new fields appear ONLY when a new trigger happened (menu/card/hard) or the
     * card spelled EXITWATCH, so a navv19 card's log -- including Fn2's final section -- stays
     * byte-identical (test_navv22_equiv.py compares it).  Fn2's own read-back is reported only
     * when it FAILED: hiding a failure to keep an equivalence test green is not allowed. */
    if (cfg.exitwatch_set || st.cardgone ||
        (st.exit_reason && st.exit_reason != EXIT_FN2)) {
        sb_s(&s, " wd="); sb_d(&s, st.wdtask ? 1u : 0u);
        if (st.cardgone) sb_s(&s, " cardgone=1");
    }
    if (st.exit_reason && st.exit_reason != EXIT_FN2) {
        sb_s(&s, " exit=");
        if (st.exit_reason == EXIT_MENU) sb_s(&s, "menu");
        else if (st.exit_reason == EXIT_CARD) sb_s(&s, "card");
        else if (st.exit_reason == EXIT_HARD) sb_s(&s, "hard");
        else sb_s(&s, "?");
        sb_s(&s, " released="); sb_d(&s, st.released);
        sb_s(&s, " restore="); sb_s(&s, st.rok ? "ok" : "FAIL");
        sb_s(&s, " rsite="); sb_d(&s, st.rn);
        sb_s(&s, " rbad="); sb_d(&s, st.rbad);
        sb_s(&s, " osd="); sb_d(&s, rep_osd_got); sb_s(&s, "/"); sb_d(&s, rep_osd_want);
        sb_s(&s, " lutrb="); sb_d(&s, rep_lut_got); sb_s(&s, "/"); sb_d(&s, rep_lut_want);
        for (i = 0; i < st.rn && i < EXIT_REP_MAX; i++) {
            sb_s(&s, "\nsite="); sb_x8(&s, rep[i].addr);
            sb_s(&s, ":"); sb_x8(&s, rep[i].want); sb_s(&s, "/"); sb_x8(&s, rep[i].got);
        }
    } else if (st.exit_reason == EXIT_FN2 && !st.rok) {
        sb_s(&s, " restore=FAIL rbad="); sb_d(&s, st.rbad);
    }

    sb_s(&s, "\nrec=0x"); sb_x8(&s, st.rec);
    sb_s(&s, " surf=0x"); sb_x8(&s, st.surf);
    sb_s(&s, " idx="); sb_d(&s, st.idx);
    sb_s(&s, " idxflips="); sb_d(&s, st.idxflip);
    sb_s(&s, " w="); sb_d(&s, st.w);
    sb_s(&s, " h="); sb_d(&s, st.h);
    sb_s(&s, " stride="); sb_d(&s, st.stride);
    sb_s(&s, " front=0x"); sb_x8(&s, st.front);
    sb_s(&s, " back=0x"); sb_x8(&s, st.back);
    sb_s(&s, " mfb=0x"); sb_x8(&s, MEASURED_FB[0]); sb_s(&s, "/0x"); sb_x8(&s, MEASURED_FB[1]);

    sb_s(&s, "\nframes="); sb_d(&s, st.frames);
    sb_s(&s, " suppressed="); sb_d(&s, st.suppressed);
    sb_s(&s, " passed="); sb_d(&s, st.frames - st.suppressed);
    sb_s(&s, " skip="); sb_d(&s, st.skipped);
    sb_s(&s, " eglw="); sb_d(&s, st.eglw);
    sb_s(&s, " rerenders="); sb_d(&s, st.rerenders);
    sb_s(&s, " intact="); sb_d(&s, st.intact_ok); sb_s(&s, "/"); sb_d(&s, st.intact_n);
    sb_s(&s, " repairs="); sb_d(&s, st.repairs);
    sb_s(&s, " rep_bands="); sb_d(&s, st.rep_bands);
    sb_s(&s, " composed="); sb_d(&s, st.composed);
    sb_s(&s, " panelw="); sb_d(&s, cfg.panel_w);
    sb_s(&s, " waited="); sb_d(&s, st.waited);
    sb_s(&s, " held_ms="); sb_d(&s, (st.t0 ? (p_ticks() - st.t0) : 0u));
    sb_s(&s, " band0=0x"); sb_x8(&s, st.h_band);

    sb_s(&s, "\nui="); sb_s(&s, ui_title());
    sb_s(&s, " rows="); sb_d(&s, (u32)ui_row_count());
    sb_s(&s, " sel="); sb_d(&s, (u32)ui_selected_row());
    sb_s(&s, " tw="); sb_d(&s, ui_text_width_sum());

    /* novanav: the key interface, as numbers.  keys= = decoded events, keyreads= = the one load per
     * suppressed exchange (the install latch is not counted), redraws=/navbands= = how much of the
     * page a move actually rewrote (0 = nothing changed, or the two-row path was not taken).
     * fullsel= = the sel the bands= hashes below belong to; sel= is live and may have moved since. */
    sb_s(&s, "\nnav keyaddr=0x"); sb_x8(&s, cfg.keyaddr);
    sb_s(&s, " keybad="); sb_d(&s, cfg.keybad);
    sb_s(&s, " keys="); sb_d(&s, st.keyev);
    sb_s(&s, " sel="); sb_d(&s, (u32)ui_selected_row());
    sb_s(&s, " fullsel="); sb_d(&s, st.fullsel);
    sb_s(&s, " fullval="); sb_d(&s, (u32)nav_fullval);
    /* navv3 A: the page model.  page= is LIVE (a flip inside the hold changes it, the install log
     * keeps the page the payload opened on), pages= is the model's size, fullpage= names the page
     * the bands= hashes below belong to, pagesw=/scrolls= say how many keys took the recompose path
     * instead of the two-row one. */
    sb_s(&s, " page="); sb_d(&s, (u32)ui_page_index());
    sb_s(&s, " pages="); sb_d(&s, (u32)ui_page_count());
    sb_s(&s, " fullpage="); sb_d(&s, st.fullpage);
    sb_s(&s, " pagesw="); sb_d(&s, st.pagesw);
    sb_s(&s, " pageblocked="); sb_d(&s, st.pageblocked);
    sb_s(&s, " scrolls="); sb_d(&s, st.scrolls);
    /* navv4 OSDOFF: osdreq= what the card asked for, osdoff= 1 when install+replay verified the
     * plane off, osdarm= the LIVE filter state (0 after the release path disarmed), osdst= the
     * install/verify code (0 = ok), osd0= the 0x05EE5DE4+0x1CC shadow word as read at log time
     * (after disarm it is the restored value, which is the point of the field). */
    sb_s(&s, " osdreq="); sb_d(&s, cfg.osdoff);
    sb_s(&s, " osdoff="); sb_d(&s, st.osdoff);
    sb_s(&s, " osdarm="); sb_d(&s, osd_off_armed());
    sb_s(&s, " osdst="); sb_d(&s, st.osdst);
    sb_s(&s, " osd0=0x");
    if (st.osdoff) sb_x8(&s, osd_off_shadow());
    else sb_s(&s, "00000000");
    /* P0: osdsite= is the applier word the OSD installer READ, osdrel= its restore verdict
     * (same 0 / 0x4x spelling as rel=).  Both are constants while OSDOFF=0.
     * navv46: AND IT IS PRINTED ONLY WHEN THE FILTER IS ARMED.  The menu-scoped install (OSDMENU=1)
     * runs the same installer, so navv45 printed 0xB0CEB510 -- the applier's virgin prologue
     * (osd_off.c:21 OSD_APPLIER_ORIG), which reports/navv26's hardware log prints on a flight that
     * lived 27.4 s and released cleanly.  A healthy constant read as a corruption signal costs a
     * delivery; with this gate "not armed => osdsite=0x00000000", the same spelling osd0= above has
     * always used.  AWAY=0 is untouched (`!cfg.away` short-circuits), so requirement 1 holds: the
     * only flight whose log can change is an AWAY one, and there the field was never meaningful. */
    sb_s(&s, " osdsite=0x");
    if (!cfg.away || osd_off_armed()) sb_x8(&s, osd_off_site_word());
    else sb_s(&s, "00000000");
    sb_s(&s, " osdrel="); sb_rel(&s, osd_off_rel());
    /* navv5 MUTEKEY: mutereq= what the card asked for, mute= 0 (never patched) / 1 (patched) /
     * 0x4x (refused, see mute_key.h), mutest= the site's own 4 bytes as read BEFORE the patch,
     * muteq= the patched word read back, mutel= the release restored the original bytes.  With
     * MUTEKEY=0 (the default) all five are constant and the site is never even read. */
    sb_s(&s, " mutereq="); sb_d(&s, st.mutereq);
    sb_s(&s, " mute=");
    if (st.mute == 0u || st.mute == 1u || st.mute == 2u) sb_d(&s, st.mute);
    else { sb_s(&s, "0x"); sb_x2(&s, st.mute); }
    sb_s(&s, " mutest=0x"); sb_x8(&s, st.mutest);
    sb_s(&s, " muteq="); sb_d(&s, st.muteq);
    sb_s(&s, " mutel="); sb_d(&s, st.mutel);
    /* navv13 LUT: emitted only when the card asked for the engine or the probe, so LUTHOOK=0
     * LUTPROBE=0 prints exactly navv12's log (that equality is a test, not a claim).  lutst= is the
     * last install verdict (0 = armed, 0x6x = a fail-closed refusal), lutrel= the release verdict
     * (0 / 0x7x), lutf=/lutr= the relay's entry/write counters while the hook was installed.
     * navv20 adds apbl= (dispatcher-path section writes; same value as lutr=, kept under the field
     * name the third party's log used) and apfix= (fixed-image sections reset to factory: the
     * 0x0403E07A path), plus lutlrn=/lutlr= when LUTPROBE=1 (the first eight DISTINCT apply LRs).
     * lutobs=1 says the relay is observe-only (LUTPROBE=1 without LUTHOOK=1). */
    if (cfg.lutprobe || cfg.luthook) {
        u32 lon, lsel;
        lut3d_menu_state(&lon, &lsel);
        sb_s(&s, "\nlutprobe="); sb_d(&s, cfg.lutprobe);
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
        sb_s(&s, " apbl="); sb_d(&s, lut3d_relay_writes());
        sb_s(&s, " apfix="); sb_d(&s, lut3d_relay_apfix());
        sb_s(&s, " lutobs="); sb_d(&s, lut3d_probe_only());
        sb_s(&s, " lutrel="); sb_rel(&s, lut3d_hook_rel());
        /* navv36 (merged from navv35 F1/F3): TRUTH, not compile-time constants.
         * Up to navv34 these two fields printed LUT3D_FLAGS_FULL / LUT3D_MODE_CUSTOM unconditionally,
         * so the log could never answer "did the firmware consume the section?" -- it printed our
         * intention, not the camera's state.  They are now reads of the kind-1 slot-0 section the
         * relay writes, plus this flight's signature/shadow/nonce evidence.  AWAY-GATED ON PURPOSE:
         * with AWAY=0 the log must stay byte-identical to navv34 (test_navv36_equiv.py), and the
         * nonce is not armed there either (lut3d_set_nonce(cfg.away)), so printing the same reads
         * would be the only change -- and a change is a change. */
        if (cfg.away) {
            u8 sig[8], shd[8];
            u32 u = lut3d_section_unit(1u);
            sb_s(&s, " lutflags=0x"); sb_x2(&s, lut3d_section_flags(1u));
            sb_s(&s, " lutmode="); sb_d(&s, lut3d_section_mode(1u));
            sb_s(&s, " lutunit="); sb_d(&s, u);
            lut3d_sig_bytes_of(lsel, sig);
            sb_s(&s, " lutsig=0x"); sb_sig(&s, sig);
            lut3d_shadow_bytes(u, shd);
            sb_s(&s, " lutshadow=0x"); sb_sig(&s, shd);
            sb_s(&s, " lutshadowok="); sb_d(&s, lut3d_shadow_ok());
            sb_s(&s, " lutnonce=0x"); sb_x8(&s, lut3d_nonce());
            sb_s(&s, " lutnstep="); sb_d(&s, lut3d_nonce_steps());
            sb_s(&s, " lutlr0=0x"); sb_x8(&s, lut3d_lr_first());
            sb_s(&s, " lutnonceon="); sb_d(&s, lut3d_nonce_on());
            sb_s(&s, " t_install_ms="); sb_d(&s, st.t0);
        } else {
            sb_s(&s, " lutflags=0x"); sb_x2(&s, LUT3D_FLAGS_FULL);
            sb_s(&s, " lutmode="); sb_d(&s, LUT3D_MODE_CUSTOM);
        }
        /* navv21: the strength rung actually in force, where it came from, and whether the row is
         * a real control on this card (lutlive= follows LUTHOOK/LUTPROBE, not the stored rung). */
        sb_s(&s, " lutstr="); sb_d(&s, lut3d_strength());
        sb_s(&s, " lutstrp="); sb_d(&s, lut3d_strength_pct());
        sb_s(&s, " lutstrsrc="); sb_d(&s, lut3d_strength_src());
        sb_s(&s, " lutstrset="); sb_d(&s, lut3d_strength_sets());
        sb_s(&s, " lutcfgw="); sb_d(&s, lut_cfg_stats[2]);
        sb_s(&s, " lutlive="); sb_d(&s, (u32)v21_lut_live());
        if (cfg.lutprobe) {
            u32 li, ln = lut3d_lr_count();
            sb_s(&s, " lutlrn="); sb_d(&s, ln);
            sb_s(&s, " lutlr=");
            for (li = 0; li < ln; li++) {
                if (li) sb_s(&s, ",");
                sb_s(&s, "0x"); sb_x8(&s, lut3d_lr_at(li));
            }
            lut_log_one(&s, "lutk0i0", 0u, 0u);
            lut_log_one(&s, "lutk0i1", 0u, 1u);
            lut_log_one(&s, "lutk1i0", 1u, 0u);
            lut_log_one(&s, "lutk1i1", 1u, 1u);
        }
    }
    /* navv28 AWAY: printed ONLY by an AWAY card, so every navv26 card keeps navv26's exact log
     * (test_navv28_equiv.py).  awaystate= is LIVE: pass = the camera is drawing its own frame (the
     * mode working), menu = the operator tapped Fn2 and our page is up, off = AWAY was asked for
     * but the hook never installed (nothing is being passed through either).
     *   apass= exchanges really let through   asupp= exchanges the MENU suppressed
     *   (apass + asupp == frames when awaystate != off, which makes "AWAY suppresses nothing"
     *   a number rather than a claim); awaysw= toggles; awayent=/awayex= menu entries/exits;
     *   awaybad= menu entries the record/pixel guard refused; awaylut=1 = the one auto-arm wrote
     *   the section at install (awaylutw= its LUT_OK / 0x6x verdict); awaydots= marker paints;
     *   awaykey= the toggle mask actually latched; osdskip=1 = OSDOFF was deliberately not
     *   installed because the flight is AWAY. */
    if (cfg.away) {
        sb_s(&s, "\naway=1");
        sb_s(&s, " awaystate=");
        if (!st.away || st.released) sb_s(&s, "off");   /* navv31: a released flight is over */
        else sb_s(&s, st.away_menu ? "menu" : "pass");
        sb_s(&s, " awaysw="); sb_d(&s, st.away_sw);
        sb_s(&s, " apass="); sb_d(&s, st.away_pass);
        sb_s(&s, " asupp="); sb_d(&s, st.away_supp);
        sb_s(&s, " awayent="); sb_d(&s, st.away_ent);
        sb_s(&s, " awayex="); sb_d(&s, st.away_ex);
        sb_s(&s, " awaybad="); sb_d(&s, st.away_bad);
        sb_s(&s, " awaylut="); sb_d(&s, st.away_lut);
        sb_s(&s, " awaylutw=");
        if (st.away_lutw >= 0x60u) { sb_s(&s, "0x"); sb_x2(&s, st.away_lutw); }
        else sb_d(&s, st.away_lutw);
        /* navv41 (defect 0): WHICH table the install-time arm used.
         *   2 = a:\NOVALU<n>.BIN named by NOVAUI.CFG's LUTSEL=n (the film page's own state)
         *   1 = a:\NOVALUT.BIN (the card's single table)
         *   0 = the identity table at sel 0 (no card table validated; the engine is still ON)
         * Before navv41 this could not be answered, and "which file did the picture come from"
         * was the exact question the 2026-12-12 log could not answer. */
        sb_s(&s, " awaylutsrc="); sb_d(&s, st.away_lutsrc);
        /* navv41 (defect 1): the hold policy actually in force (holdms=0 = no time budget) and
         * the ceiling the card asked for.  Printed in the AWAY block only, so every AWAY=0 log
         * stays navv40's byte for byte. */
        sb_s(&s, " holdms="); sb_d(&s, cfg.hold_ms);
        sb_s(&s, " holdmax="); sb_d(&s, cfg.holdmax);
        sb_s(&s, " awaydot="); sb_d(&s, cfg.awaydot);
        sb_s(&s, " awaydots="); sb_d(&s, st.away_dotn);
        sb_s(&s, " awaykey=0x"); sb_x8(&s, st.away_key);
        /* navv31: the detector's evidence.  awaytap= presses that became a tap, awayseen= press
         * edges seen (tap + ignored-while-not-armed), awayfn2= the last press's duration in ms,
         * awaypix= the pixel heuristic's verdict on the tap's buffer (0 = it would have passed;
         * nonzero = it would have refused, and navv31 painted anyway), awaydb=/awayboth=/awaylog=
         * the three navv31 keys as latched. */
        sb_s(&s, " awaytap="); sb_d(&s, st.away_tap);
        sb_s(&s, " awayseen="); sb_d(&s, st.away_seen);
        sb_s(&s, " awayfn2="); sb_d(&s, st.away_fn2ms);
        sb_s(&s, " awaypix=0x"); sb_x2(&s, st.away_pix);
        sb_s(&s, " awaydb="); sb_d(&s, st.away_db);
        sb_s(&s, " awayboth="); sb_d(&s, cfg.awayboth);
        sb_s(&s, " awaylog="); sb_d(&s, cfg.awaylog);
        /* navv34: THE SAMPLER'S EVIDENCE.  awaykp= = KEYPOLL as latched (0 = the sampler is off),
         * awaykptask= = the RAW acre_tsk() return, awaypoll=/awayhit=/awayedge= = samples taken /
         * samples that SAW the toggle bit / press edges latched, awayfed= = latches the hook used,
         * awaykw= = the last distinct nonzero words (the press's real bits, whichever they are).
         *
         * navv36: awaykptask= is the SIGNED return code, not a collapsed bit, because the card of
         * 2026-12-12 printed "created" and had no sampler.  Next to it:
         *   awaykpset=   1 = acre_tsk() returned a positive id (the id itself is awaykptask=)
         *   awayktcb=    0 no id / 1 not in the task table / 2 not a TCB / 3 not this task / 4 = the
         *                kernel's own TCB for THIS sampler (entry + priority verified)
         *   awayktlive=  1 = the sampler task beat within AWAY_KP_LIVE_MS (a task that was created
         *                but never scheduled stays 0 -- exactly the 2026-12-12 case)
         *   awayktask=   samples taken by the sampler task itself (its heartbeat count)
         *   awaywdpoll=  samples taken by the WATCHDOG tick (the fallback; 0 = the watchdog never
         *                ran, which is the one thing the log could not say before)
         *   awaywdfed=   latches the fallback raised and the hook consumed
         * awaypoll= = the two producers together, so "poll>0 but wdpoll=0 and task=0" is impossible. */
        sb_s(&s, " awaykp="); sb_d(&s, cfg.keypoll);
        sb_s(&s, " awaykptask="); sb_i(&s, (int)st.away_kp_rc);
        sb_s(&s, " awaykpset="); sb_d(&s, st.away_kptask ? 1u : 0u);
        sb_s(&s, " awayktcb="); sb_d(&s, st.away_kp_tcb);
        sb_s(&s, " awayktlive="); sb_d(&s, st.away_kp_live);
        sb_s(&s, " awayktask="); sb_d(&s, st.away_kp_taskpoll);
        /* navv37 (defect 1): the priority each task was actually created with, the WATCHDOG task's
         * own raw return / TCB verdict / tick count, and the defect-2 retry counts.  Until now the
         * log could not answer "was the fallback task created?" (awaywdpoll=0 is equally consistent
         * with "no task" and "task that never ticked"). */
        sb_s(&s, " awaykpri="); sb_d(&s, AWAY_KP_PRIO);
        sb_s(&s, " wdpri="); sb_d(&s, EXIT_WD_PRIO);
        sb_s(&s, " wdrc="); sb_i(&s, (int)st.wd_rc);
        sb_s(&s, " wdtcb="); sb_d(&s, st.wd_tcb);
        sb_s(&s, " wdruns="); sb_d(&s, st.wdruns);
        sb_s(&s, " wdboot="); sb_d(&s, st.wd_booted);
        /* navv46: 0 = this task never opened a card file on this flight (the fix), and it is a
         * NUMBER, not a promise.  Printed in the AWAY block only, so an AWAY=0 log is navv44's
         * byte for byte (requirement 1 of every delivery since navv28). */
        sb_s(&s, " cardprobe="); sb_d(&s, st.cardprobe);
        sb_s(&s, " lutretry="); sb_d(&s, cfg.lutretry);
        sb_s(&s, " lutpre="); sb_d(&s, st.lutpre);
        sb_s(&s, " awaywdpoll="); sb_d(&s, st.away_kp_wd);
        sb_s(&s, " awaywdfed="); sb_d(&s, st.away_kp_wdfed);
        sb_s(&s, " awaypoll="); sb_d(&s, st.away_kp_polls);
        sb_s(&s, " awayhit="); sb_d(&s, st.away_kp_hits);
        sb_s(&s, " awayedge="); sb_d(&s, st.away_kp_edges);
        sb_s(&s, " awayfed="); sb_d(&s, st.away_kp_fed);
        sb_s(&s, " awaykwn="); sb_d(&s, st.away_kw_n);
        for (i = 0; i < st.away_kw_n && i < AWAY_KW_RING; i++) {
            sb_s(&s, i ? ",0x" : " awaykw=0x"); sb_x8(&s, st.away_kw[i]);
        }
        sb_s(&s, " osdskip="); sb_d(&s, st.osdskip);
        /* navv38: THE FOUR FIXES OF THIS DELIVERY, as numbers.
         *   osdmenu=1  the visibility applier is patched in MENU-SCOPED mode (0 = not installed,
         *              see osdms= for the refusal code); osdsw= hide/show transitions that verified
         *              (2 = one full menu cycle: hidden on entry, restored on exit); osdon=1 = the
         *              camera's OSD planes are off RIGHT NOW because our menu holds the screen;
         *              osdms= the last osd_off_menu_hide()/show() code (0 = OSD_OK);
         *              osdfail= transitions that did NOT verify (the plane stayed as it was).
         *   awayclose= menu -> live-view transitions of any kind; awaywdc= of those, the ones the
         *              WATCHDOG had to complete because the swap hook could not consume the tap
         *              (nonzero here means the camera stopped swapping while the menu was up --
         *              the exact shape the card reported for defect 2).
         *   awayedit=  Fn2 taps that arrived while our menu was in EDIT.
         *   autoback=  the knob (1 = SET on the strength row also leaves the menu).
         *   lookoff=1  the status line drew "Look off" (rung 0 or section mode 0). */
        sb_s(&s, " osdmenu="); sb_d(&s, st.osdmenu);
        sb_s(&s, " osdon="); sb_d(&s, st.osdon);
        sb_s(&s, " osdsw="); sb_d(&s, st.osdsw);
        sb_s(&s, " osdms=");
        if (st.osdms >= 0x30u) { sb_s(&s, "0x"); sb_x2(&s, st.osdms); }
        else sb_d(&s, st.osdms);
        sb_s(&s, " osdfail="); sb_d(&s, st.osdfail);
        /* navv42: the two timing facts of defects B/C and the three of defect A.  They live in the
         * AWAY block, i.e. a card that does not spell AWAY=1 keeps navv40's exact log line.
         *   osdwait=   exchanges the page was held back because the OSD transition was still queued
         *   awayrep=   hold repeats nav_key() was handed (the "hold = keep paging" half)
         *   awaykeyfed=/awaykeys=  sampler word consumed / other-key edges the hook decoded from it
         *   awayfeedn= how many times the sampler's word was non-empty (its own evidence) */
        sb_s(&s, " osdwait="); sb_d(&s, st.away_osdwait);
        sb_s(&s, " awayrep="); sb_d(&s, st.away_rep_n);
        sb_s(&s, " awayqpush="); sb_d(&s, st.away_kpq_push);
        sb_s(&s, " awayqpop="); sb_d(&s, st.away_kpq_pop);
        sb_s(&s, " awayqdrop="); sb_d(&s, st.away_kpq_drop);
        sb_s(&s, " osdlate="); sb_d(&s, st.osdlate);
        sb_s(&s, " osdfix="); sb_d(&s, st.osdfix);
        sb_s(&s, " osdv8="); sb_d(&s, cfg.osdv8);
        sb_s(&s, " osdv9="); sb_d(&s, cfg.osdv9);
        sb_s(&s, " awayclose="); sb_d(&s, st.awayclose);
        sb_s(&s, " awaywdc="); sb_d(&s, st.awaywdc);
        sb_s(&s, " awayedit="); sb_d(&s, st.awayedit);
        sb_s(&s, " autoback="); sb_d(&s, cfg.autoback);
        sb_s(&s, " lookoff="); sb_d(&s, st.lookoff);
        sb_s(&s, " abandons="); sb_d(&s, (u32)nav_abandons);
    }
    /* navv7 MUTEKEY=2: the effective mask and the filter's live counters (absent from the log when
     * the card did not ask for mode 2, so a MUTEKEY=0/1 flight logs exactly what navv6 logged). */
    if (st.mutereq == 2u) {
        sb_s(&s, " mutemask=0x"); sb_x8(&s, st.mutemask);
        sb_s(&s, " mute2f="); sb_d(&s, mute_key2_fired());
        sb_s(&s, " mute2c="); sb_d(&s, mute_key2_cleared());
        sb_s(&s, " mute2s="); sb_d(&s, mute_key2_skipped());
        sb_s(&s, " mute2w="); sb_d(&s, mute_key2_write_events());
    }
    /* navv7 IMPROVEMENT 1: the SMP evidence.  smpcfg= the card's request, actlr=/smpbit= what the
     * CPU reports, smpsync=/smplock=/smplocal= what really happened. */
    sb_s(&s, " smpcfg="); sb_d(&s, st.smpcfg);
    sb_s(&s, " actlr=0x"); sb_x8(&s, st.actlr);
    sb_s(&s, " smpbit="); sb_d(&s, st.smpbit);
    sb_s(&s, " smpsync="); sb_d(&s, gx9_sync_calls());
    sb_s(&s, " smplock="); sb_d(&s, gx9_sync_locks());
    sb_s(&s, " smplocal="); sb_d(&s, gx9_sync_local());
    sb_s(&s, " keyreads="); sb_d(&s, st.keyreads);
    sb_s(&s, " redraws="); sb_d(&s, st.redraws);
    sb_s(&s, " navbands="); sb_d(&s, st.navbands);
    /* navanav EDIT: the live mode, the value index of the selected row, and what editing cost.
     * edits= counts value steps that were applied (a cancel puts the value back but is history, like
     * keys=/redraws=); editbands= is how much of the page those steps recomposed. */
    sb_s(&s, " mode="); sb_s(&s, nav_mode ? "EDIT" : "NAV");
    sb_s(&s, " val="); sb_d(&s, (u32)ui_value_get(ui_selected_row()));
    sb_s(&s, " edits="); sb_d(&s, (u32)nav_edits);
    sb_s(&s, " editbands="); sb_d(&s, (u32)nav_editbands);
    /* navv8: the EDIT mode is visible now, so its repaints are their own path with their own number.
     * modebands= = entering/leaving EDIT (the locked row's frame + the hint row's word set);
     * hintbands= = a hint-row repaint for a toast (on or off); toasts= = messages shown.  A reader
     * can now tell "the value changed" from "the mode changed" from "a key did nothing and said so". */
    sb_s(&s, " modebands="); sb_d(&s, st.modebands);
    sb_s(&s, " hintbands="); sb_d(&s, st.hintbands);
    sb_s(&s, " toasts="); sb_d(&s, st.toasts);
    sb_s(&s, " m_up=0x"); sb_x8(&s, cfg.key_up);
    sb_s(&s, " m_down=0x"); sb_x8(&s, cfg.key_down);
    sb_s(&s, " m_set=0x"); sb_x8(&s, cfg.key_set);
    sb_s(&s, " m_back=0x"); sb_x8(&s, cfg.key_back);
    sb_s(&s, " m_afae=0x"); sb_x8(&s, cfg.key_afae);
    sb_s(&s, " m_prev=0x"); sb_x8(&s, cfg.key_prev);
    sb_s(&s, " m_next=0x"); sb_x8(&s, cfg.key_next);

    /* navv10: the camera page's own evidence.  Emitted ONLY in real mode: a REAL=0 flight writes
     * exactly the log navv9 writes (that equality is a test, not a comment).  p0rd=/p0map= are the
     * last page build's counts, p0wr=/p0wrok=/p0l1= are cumulative over the hold, and the lines that
     * follow are the event ring (p0rd/p0wr/p0l1, oldest first). */
    if (cfg.real) {
        char ev[P0_LOG_CAP];
        char ev9[P9_LOG_CAP];
        char ev23[P23_LOG_CAP];
        /* navv18: the write whitelist's mode and its row census.  Emitted ONLY in REAL=1, so a
         * REAL=0 flight is navv17's log byte for byte.  `strict=` is the card's own switch;
         * `wl=`/`wl0=`/`wl9=` are the rows the gate will OPEN (13/6/7 by default, 12/6/6 with
         * WHITELIST_STRICT=1); bl=/wb=/unproven= are the measured refusal classes. */
        sb_s(&s, "\nwl="); sb_d(&s, wl_count((int)WL_PAGE0) + wl_count((int)WL_PAGE9));
        sb_s(&s, " wl0="); sb_d(&s, wl_count((int)WL_PAGE0));
        sb_s(&s, " wl9="); sb_d(&s, wl_count((int)WL_PAGE9));
        sb_s(&s, " strict="); sb_d(&s, (u32)wl_strict());
        sb_s(&s, " bl="); sb_d(&s, wl_class_count(WL_BLACK));
        sb_s(&s, " wb="); sb_d(&s, wl_class_count(WL_WAIT));
        sb_s(&s, " unproven="); sb_d(&s, wl_class_count(WL_UNPROV));
        /* navv23: the guard's own census.  Emitted ONLY when the card asked for it, so a
         * SUBMIT_GUARD=0 flight's log is navv19's, byte for byte (test_navv23_equiv.py). */
        if (cfg.guard) {
            sb_s(&s, "\nguard=1 win="); sb_d(&s, (u32)sg_win());
            sb_s(&s, " sgn="); sb_d(&s, sg_n());
            sb_s(&s, " sgok="); sb_d(&s, sg_nok());
            sb_s(&s, " sgrb="); sb_d(&s, sg_nrb());
            sb_s(&s, " sgcap="); sb_d(&s, sg_ncap());
            sb_s(&s, " sgside="); sb_d(&s, sg_nside());
            sb_s(&s, " sgctr="); sb_d(&s, sg_nctr());
            sb_s(&s, " sgmax="); sb_d(&s, sg_max());
            sb_s(&s, " gm="); sb_d(&s, (u32)sg_measure_done());
        }
        /* navv25: the PSTYLE probe's own line.  Emitted ONLY when the card asks for it, so a
         * PSTYLE_PROBE=0 flight's log is navv23's, byte for byte (test_navv25_equiv.py).  It is
         * printed at entry as "psprobe=1 pst=N psran=0" and re-read at every later rewrite, so the
         * final NOVAHOLD.LOG carries the measured values. */
        if (cfg.psprobe) {
            sb_s(&s, "\n");
            if (sg_menu_on()) sb_s(&s, ps_report_line());
            else sb_s(&s, "psprobe=1 pst=0 psran=0");
        }
        sb_s(&s, "\nreal=1 p0rd="); sb_d(&s, p0_stat_rd());
        sb_s(&s, " p0map="); sb_d(&s, p0_stat_map());
        sb_s(&s, " p0unk="); sb_d(&s, p0_stat_unk());
        sb_s(&s, " p0none="); sb_d(&s, p0_stat_none());
        sb_s(&s, " p0wr="); sb_d(&s, p0_stat_wr());
        sb_s(&s, " p0wrok="); sb_d(&s, p0_stat_wrok());
        sb_s(&s, " p0l1="); sb_d(&s, p0_stat_l1());
        /* navv14 row-3 fix: which ISO-limit recipe this flight is on (0 = one-shot, 1 = two-step). */
        sb_s(&s, " p0_2step="); sb_d(&s, (u32)p0_two_step());
        if (p0_log_text(ev, (int)sizeof ev) > 0) sb_s(&s, ev);
        /* navv11: camera page 9's evidence.  p9real=1 says the page is live; p9rd=/p9map=/p9unk=/
         * p9none= are the last page build's counts, p9wr=/p9wrok=/p9l1= are cumulative.  With
         * P9REAL=0 the page is read-only: p9real=0 and every count is 0 (no read, no write, no
         * call), which is the isolation assertion test_navv11_live.py makes. */
        sb_s(&s, "\np9real="); sb_d(&s, cfg.p9real ? 1u : 0u);
        sb_s(&s, " p9rd="); sb_d(&s, p9_stat_rd());
        sb_s(&s, " p9map="); sb_d(&s, p9_stat_map());
        sb_s(&s, " p9unk="); sb_d(&s, p9_stat_unk());
        sb_s(&s, " p9none="); sb_d(&s, p9_stat_none());
        sb_s(&s, " p9wr="); sb_d(&s, p9_stat_wr());
        sb_s(&s, " p9wrok="); sb_d(&s, p9_stat_wrok());
        sb_s(&s, " p9l1="); sb_d(&s, p9_stat_l1());
        if (p9_log_text(ev9, (int)sizeof ev9) > 0) sb_s(&s, ev9);
        /* navv11: pages 2/3 have no field and no level-2 call; the only event they can produce is a
         * level-1 open (p23l1=).  The line exists in REAL=1 so a reader can prove "0 calls". */
        sb_s(&s, "\np23l1="); sb_d(&s, p23_stat_l1());
        sb_s(&s, " p23mode="); sb_d(&s, (u32)p23_l1());
        if (p23_log_text(ev23, (int)sizeof ev23) > 0) sb_s(&s, ev23);
        /* navv14 P0-1: the case bodies re-pump the whole 664 B settings block into the RAM mirror,
         * so a commit can change OTHER items.  p9side= is the last call's changed-byte COUNT and
         * (up to EA_LOG=16) the bytes themselves as addr:old:new;; p9x=/p0x= are how many other
         * rows of each camera page moved with it.  All three are 0 on a clean flight. */
        {
            char side[EA_TEXT];
            /* navv18: p9side=/p0side= are now the SAFETY numbers -- bytes the last commit of that
             * page changed OUTSIDE the row's own field/eep copy (the whitelist's own-byte
             * subtraction).  navv14's field counted the row's own bytes too, so a perfectly clean
             * commit logged p9side=2; the total is kept as p9chg= and the byte list still names
             * every changed byte, own ones included.  0 everywhere = nothing outside the row. */
            sb_s(&s, "\np0side="); sb_d(&s, p0_side());
            sb_s(&s, " p9side="); sb_d(&s, p9_side());
            sb_s(&s, " p9chg="); sb_d(&s, ea_count());
            if (ea_text(side, (int)sizeof side) > 0) { sb_s(&s, " "); sb_s(&s, side); }
            sb_s(&s, " p9x="); sb_d(&s, p9_cross());
            sb_s(&s, " p0x="); sb_d(&s, p0_cross());
        }
    }
    /* navv12: the UI-task queue's evidence.  Emitted ONLY when the card asked for one of the three
     * keys: UIHOOK=UIQ=UITEST=0 writes exactly navv11's log (that equality is a test, not a
     * comment).  uihook= 0 not requested / 1 armed / 0x5x refused; uirecv= nv_ui_recv() entries;
     * uijobs= jobs the UI task executed; uitest= 0 not run / 1 the no-op job completed / 2 timeout;
     * uiself= 1 the job saw the UI task's stack; uiq= the EFFECTIVE switch (needs a live hook);
     * uiwk= wake ticks posted; uiwo= producer waits that timed out. */
    if (cfg.uihook || cfg.uiq || cfg.uitest) {
        sb_s(&s, "\nuihook=");
        if (st.uihook == 0u) sb_d(&s, 0u);
        else if (st.uihook == 1u) sb_d(&s, 1u);
        else { sb_s(&s, "0x"); sb_x2(&s, st.uihook); }
        sb_s(&s, " uirecv="); sb_d(&s, ui_recv_calls());
        sb_s(&s, " uijobs="); sb_d(&s, ui_jobs_run());
        sb_s(&s, " uitest="); sb_d(&s, ui_test_rc());
        sb_s(&s, " uiself="); sb_d(&s, ui_test_self());
        sb_s(&s, " uiq="); sb_d(&s, ui_effective_q());
        sb_s(&s, " uiwk="); sb_d(&s, ui_wakes());
        sb_s(&s, " uiwo="); sb_d(&s, ui_timeouts());
    }
    sb_s(&s, "\nbands="); sb_d(&s, BANDS);
    for (i = 0; i < BANDS; i++) { sb_s(&s, " h"); sb_d(&s, i); sb_s(&s, "="); sb_x8(&s, st.hb[i]); }

    if (st.why == WHY_PIX) {
        /* navv14 P1: the four counts the red team asked for, and how many attempts it took */
        sb_s(&s, "\npix=zero="); sb_d(&s, pix_zero);
        sb_s(&s, " ones="); sb_d(&s, pix_ones);
        sb_s(&s, " alpha_ok="); sb_d(&s, pix_alpha);
        sb_s(&s, " uniform="); sb_d(&s, pix_uniform);
        sb_s(&s, " tries="); sb_d(&s, pix_tries);
    }
    sb_s(&s, "\nprobe="); sb_d(&s, pr.pl_ok);
    if (pr.pl_ok) {
        sb_s(&s, " n="); sb_d(&s, pr.n);
        sb_s(&s, " flips="); sb_d(&s, pr.flips);
        sb_s(&s, " dAB="); sb_d(&s, pr.dAB);
        for (i = 0; i < 4u; i++) {
            sb_s(&s, "\nPL"); sb_d(&s, i);
            sb_s(&s, " out="); sb_d(&s, pr.pl_out[i]);
            sb_s(&s, " sel="); sb_d(&s, pr.pl_sel[i]);
            sb_s(&s, " addr=0x"); sb_x8(&s, pr.pl_addr[i]);
            sb_s(&s, " sq=0x"); sb_x8(&s, pr.pl_sq[i]);
            sb_s(&s, " w="); sb_d(&s, pr.pl_w[i]);
            sb_s(&s, " h="); sb_d(&s, pr.pl_h[i]);
        }
        for (i = 0; i < (u32)NSITES; i++) {
            sb_s(&s, "\nP "); sb_s(&s, SITES[i].name);
            sb_s(&s, "=0x"); sb_x8(&s, pr.site_w[2 * i]);
            sb_s(&s, ",0x"); sb_x8(&s, pr.site_w[2 * i + 1]);
        }
    }
    /* navv43 P0-4: THE FILM SET'S OWN NUMBERS, on their own line.  Printed when the flight is an
     * AWAY one (the film card's case) or when this card actually used the film path, so every
     * AWAY=0 card that never opens page 6 keeps navv42's log byte for byte (the equivalence suite
     * pins that).  filmpend= requests latched by the hook, filmapply= ones that switched the table,
     * filmread_ms= the last read's duration, filmto= times the 200 ms budget was hit (the request
     * was dropped), filmcfg= CFG rewrites that verified, lutrt= 1 when the last read failed and the
     * ORIGINAL table was kept. */
    if (cfg.away || st.filmpend || st.filmapply || st.filmto || st.lutrt) {
        sb_s(&s, "\nfilmpend="); sb_d(&s, st.filmpend);
        sb_s(&s, " filmapply="); sb_d(&s, st.filmapply);
        sb_s(&s, " filmread_ms="); sb_d(&s, st.filmread_ms);
        sb_s(&s, " filmto="); sb_d(&s, st.filmto);
        sb_s(&s, " filmcfg="); sb_d(&s, st.filmcfg_n);
        sb_s(&s, " lutrt="); sb_d(&s, st.lutrt);
    }
    /* navv43 P1-2: printed ONLY when the first-boot card settle actually waited (a ready card's log
     * is unchanged, which is what keeps AWAY=0 byte-identical to navv42). */
    if (st.cardsettle_ms) { sb_s(&s, " cardsettle_ms="); sb_d(&s, st.cardsettle_ms); }
    sb_s(&s, "\n");
    len = (u32)((sizeof g_logbuf - 1u) - s.n);
    if (p_file_write(g_logpath, log, len) < 0) return;        /* swallow: PAYLOAD-RULES 5 */
}
static void log_entry(void) { log_emit(0u); }
static void log_final(void) { log_emit(1u); }
static void log_periodic(void) { log_emit(2u); }

/* ===========================================================================
 * navv22: UNINSTALL=1 -- restore and leave, no hook, no paint, no screen takeover.
 * Every site is judged three ways: already original (ok), OUR exact patch word (restore + read
 * back), or a foreign word (never touched, reported as a mismatch).  The OSD plane is rebuilt by
 * the camera's own builder and the two known LUT slots are switched off, which is the standard
 * state a power cycle would give.  One log line is written; no log is written before/after that.
 * ========================================================================= */
static u32 leftover_site(u32 addr, u32 orig, u32 patch)
{
    u8 o[4];
    u32 cur = p_peek32(addr);
    if (cur == orig) return 1u;
    if (!patch || cur != patch) return 0u;
    o[0] = (u8)orig; o[1] = (u8)(orig >> 8); o[2] = (u8)(orig >> 16); o[3] = (u8)(orig >> 24);
    gx9_code_write(addr, o, 4u);
    if (p_peek32(addr) != orig) gx9_code_write(addr, o, 4u);
    return (p_peek32(addr) == orig) ? 1u : 0u;
}

static void log_uninstall(void);

static void nova_uninstall(void)
{
    u32 i;
    u8 bl[4];
    u32 lut_patch = 0u;
    rep_n = 0;
    rep_osd_tracked = 0u;
    rep_lut_tracked = 0u;
    st.rbad = 0;
    st.exit_reason = 0u;

    /* 1. every site this project has ever patched, in the release order */
    if (enc_bw(FUNNEL, STUB_SLOT, bl) == 0) {
        u32 p = (u32)bl[0] | ((u32)bl[1] << 8) | ((u32)bl[2] << 16) | ((u32)bl[3] << 24);
        rep_add(FUNNEL, FUNNEL_ORIG);
        rep[rep_n - 1u].got = p_peek32(FUNNEL);
        leftover_site(FUNNEL, FUNNEL_ORIG, p);
    }
    /* OSD applier: its own module knows the exact B.W this build writes */
    if (osd_off_applier_read() != osd_off_applier_orig()) {
        u32 rc = osd_off_restore_leftover();
        (void)rc;
    }
    rep_add(OSD_APPLIER_ADDR, osd_off_applier_orig());
    rep[rep_n - 1u].got = osd_off_applier_read();

    rep_add(MUTE_SITE, MUTE_SITE_ORIG);
    (void)mute_key_restore_leftover();
    rep[rep_n - 1u].got = p_peek32(MUTE_SITE);

    rep_add(MUTE2_SITE, MUTE2_ORIG);
    (void)mute_key2_restore_leftover();
    rep[rep_n - 1u].got = p_peek32(MUTE2_SITE);

    rep_add(UI_RECV_SITE, UI_RECV_ORIG);
    (void)ui_restore_leftover();
    rep[rep_n - 1u].got = p_peek32(UI_RECV_SITE);

    if (lut3d_site_word(&lut_patch)) {
        u32 had = (p_peek32(LUT_SITE) != LUT_SITE_ORIG) ? 1u : 0u;
        rep_add(LUT_SITE, LUT_SITE_ORIG);
        (void)lut3d_hook_restore_leftover();
        rep[rep_n - 1u].got = p_peek32(LUT_SITE);
        if (had) {
            /* only when OUR hook was there: that flight may have written the sections, and the
             * standard state is "no 3D LUT".  A clean camera's section is the operator's state. */
            rep_lut_tracked = 1u;
            rep_lut_want = 0u;
            rep_lut_got = lut3d_section_mode(1u);
        }
    }

    /* 2. the OSD plane: only when it is actually hidden (an interrupted release can leave it off) */
    rep_osd_tracked = 1u;
    rep_osd_want = 1u;
    if (!osd_off_plane_visible()) (void)osd_off_plane_restore();
    rep_osd_got = osd_off_plane_visible();

    /* 3. score + write the ONE report line */
    rep_refresh();
    st.rel = (p_peek32(FUNNEL) == FUNNEL_ORIG) ? REL_OK : REL_READBK;
    st.rn = rep_n;
    st.rbad = 0;
    for (i = 0; i < rep_n; i++) if (rep[i].got != rep[i].want) st.rbad++;
    if (rep_osd_got != rep_osd_want) st.rbad++;
    if (rep_lut_got != rep_lut_want) st.rbad++;
    st.rok = (st.rbad == 0u) ? 1u : 0u;
    st.done = 1u;
    st.released = 1u;
    st.verdict = V_UNINSTALL;
    log_uninstall();
}

static void log_uninstall(void)
{
    static char log[1024];
    sbuf s;
    u32 i, len;
    s.p = log; s.n = (u32)sizeof log - 1u;
    sb_s(&s, "NOVA-GX9 NOVANAV-EDIT v1 gxld=0x"); sb_x8(&s, p_peek32(0x00A13000u + 4u));
    sb_s(&s, " seal="); sb_d(&s, nav_seal_rc);
    /* navv47: an UNINSTALL card is allowed through even when the boot guard found a foreign word
     * (it only ever puts OUR bytes back), so its log has to carry the guard's finding too --
     * otherwise the one card that repairs a camera would say nothing about what it found.  Printed
     * only when the guard was NOT clean, so a clean card's uninstall line is unchanged. */
    if (st.guard != GUARD_CLEAN) {
        sb_s(&s, " guard="); sb_d(&s, st.guard);
        sb_s(&s, " stale="); sb_d(&s, st.stale);
        if (st.guard == GUARD_REFUSE) {
            sb_s(&s, " gwhy=0x"); sb_x8(&s, st.gwhy);
            sb_s(&s, " gsite=0x"); sb_x8(&s, st.gsite);
            sb_s(&s, " gsitew=0x"); sb_x8(&s, st.gsitew);
        }
    }
    sb_s(&s, " when=uninstall verdict=UNINSTALL");
    sb_s(&s, " restore="); sb_s(&s, st.rok ? "ok" : "FAIL");
    sb_s(&s, " rsite="); sb_d(&s, st.rn);
    sb_s(&s, " rbad="); sb_d(&s, st.rbad);
    sb_s(&s, " osd="); sb_d(&s, rep_osd_got); sb_s(&s, "/"); sb_d(&s, rep_osd_want);
    sb_s(&s, " lutrb="); sb_d(&s, rep_lut_got); sb_s(&s, "/"); sb_d(&s, rep_lut_want);
    for (i = 0; i < rep_n; i++) {
        sb_s(&s, "\nsite="); sb_x8(&s, rep[i].addr);
        sb_s(&s, ":"); sb_x8(&s, rep[i].want); sb_s(&s, "/"); sb_x8(&s, rep[i].got);
    }
    sb_s(&s, "\n");
    len = (u32)((sizeof log - 1u) - s.n);
    (void)p_file_write(g_logpath, log, len);                      /* swallow: PAYLOAD-RULES 5 */
    st.logged_final = 1u;
}

/* ===========================================================================
 * card config (8.3 name; '#' starts a comment; keys are case-insensitive)
 * ========================================================================= */
static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

static u32 key_match(const char *s, u32 i, const char *k)
{
    u32 n = 0;
    for (;;) {
        if (!k[n]) return n;
        if (c_upper((unsigned char)s[i + n]) != k[n]) return 0;
        n++;
    }
}

static u32 parse_u32(const char *s, u32 i, int *ok)
{
    u32 v = 0, any = 0, hex = 0;
    int d;
    while (s[i] == ' ' || s[i] == '\t') i++;
    if (s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X')) { hex = 1; i += 2; }
    for (;;) {
        int c = (unsigned char)s[i];
        d = -1;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (hex && c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (hex && c >= 'A' && c <= 'F') d = c - 'A' + 10;
        if (d < 0) break;
        v = v * (hex ? 16u : 10u) + (u32)d;
        any = 1; i++;
    }
    *ok = (int)any;
    return v;
}

static void cfg_default(void)
{
    cfg.hook = 1u; cfg.frames = DEF_FRAMES; cfg.hold_ms = DEF_HOLD_MS;
    cfg.settle_ms = DEF_SETTLE_MS; cfg.panel_w = DEF_PANELW; cfg.wait_ms = DEF_WAIT_MS; cfg.probe = 1u; cfg.draw = 1u; cfg.intact = 1u;
    cfg.pattern = 0u; cfg.inv = 1u; cfg.rerender = DEF_RERENDER; cfg.repair = DEF_REPAIR; cfg.keys = 0u; cfg.file = 0u;
    /* novanav: the measured key word and its masks are ON by default (reports/novanav.md 1.2), so a
     * card with no CFG at all is already interactive.  KEYADDR=0 in the CFG still turns the whole
     * interaction layer off -- that is the "behave like novahold" switch and the regression gate. */
    cfg.keyaddr = DEF_KEYADDR;
    cfg.key_up = DEF_KEY_UP; cfg.key_down = DEF_KEY_DOWN; cfg.key_set = DEF_KEY_SET;
    cfg.key_back = DEF_KEY_BACK; cfg.key_afae = DEF_KEY_AFAE;    cfg.sel0 = 0u; cfg.keybad = 0u;
    /* navanav: the values the page starts on are pages.c's defaults (ui.c:61), so an empty card
     * shows exactly the novahold screenshot; VAL0..VAL3 are the CFG knobs, VALn unchanged from
     * here is a no-op because ui.c already starts on these indices. */
    cfg.val0 = 1u; cfg.val1 = 0u; cfg.val2 = 1u; cfg.val3 = 0u;
    /* navv3 A: a page flip costs one mask bit each, and the GX9's LEFT/RIGHT bits are not measured,
     * so both are OFF (0) by default -- the default payload never leaves page 0.  PAGE= is the start
     * page (the full-page oracle knob for the tests; 0 = Interface, the navv2 picture). */
    cfg.key_prev = 0u; cfg.key_next = 0u; cfg.page0 = 0u;
    /* navv4: the camera OSD plane is only switched off when the operator asks for it.  OSDOFF=0
     * installs no visibility hook and writes not one byte of the OSD path -- v3's picture, bit for
     * bit.  OSDOFF=1 is the AF grid/arrow killer (reports/osd-deep-2026-12-08.md). */
    cfg.osdoff = 0u;
    /* navv38: the three knobs of this delivery, ON by default -- they only act on an AWAY flight,
     * so an AWAY=0 card is navv36's bit for bit (the equivalence suite proves it). */
    cfg.autoback = 1u; cfg.osdmenu = 1u; cfg.osdv8 = 1u; cfg.osdv9 = 0u; cfg.lookbadge = 1u;
    /* navv5: the key-publisher mute is OFF by default.  MUTEKEY=0 executes no site read, no store
     * and no cache call, so it is navv4 bit for bit; MUTEKEY=1 is the stutter fix
     * (reports/swallow-study-2026-12-09.md) and refuses itself unless KEYADDR is the measured word.
     */
    cfg.mutekey = 0u;
    /* navv7: MUTEKEY=2's mask defaults to "the six keys the menu already knows" and is only built
     * when MUTE_MASK= is absent; SMPSYNC=1 is the broadcast publish (the safe default on an SMP A7). */
    cfg.mutemask = 0u;
    cfg.mutemask_set = 0u;
    cfg.smpsync = 1u;
    /* navv10: REAL=1 is the product default (the milestone's whole point); REAL=0 is the fallback
     * card.  P0L1=1 opens the camera's own screen for the rows navv10 refuses to write. */
    cfg.real = 1u;
    cfg.p0l1 = 1u;
    /* navv14 row-3 fix: the ISO-limit two-step is OPT-IN.  0 = one-shot: p0_commit() reports
     * why=monotonic instead of "Not applied" for a factory card. */
    cfg.l1a2step = 0u;
    cfg.wlstrict = 0u;
    /* navv23: all three OFF/as-the-task-says by default -- SUBMIT_GUARD=0 is navv19, and the
     * measurement round changes camera settings, so it needs an explicit card. */
    cfg.guard = 0u;
    cfg.gwin = 1u;
    cfg.gmeasure = 0u;                 /* navv18: 13-row mode is the default */
    /* navv25: the PSTYLE probe is an explicit bench card, OFF by default.  0x001F is the measured
     * reachable item that shares 0x0032's case body (reports/pstyle-probe-2026-12-11.md); value 0
     * is the most neutral entry of its legal sub table {0,1,2}. */
    cfg.psprobe = 0u;
    cfg.psitem = 0x001Fu;
    cfg.psvalue = 0u;
    cfg.p9real = 1u;
    cfg.p9l1 = 1u;
    cfg.p23l1 = 1u;
    /* navv12: the UI-task queue is opt-in.  UIQ=1 without a successfully installed UIHOOK falls
     * back to navv11's direct commit (ui_effective_q=0) instead of hanging on a queue nobody runs. */
    cfg.uihook = 0u;
    cfg.uiq = 0u;
    cfg.uitest = 0u;
    cfg.lutprobe = 0u;
    cfg.luthook = 0u;
    /* navv26: LUTSTR defaults to 0 (identity) -- "not enabled" -- but is only APPLIED when the key
     * was spelled; with LUTSTR absent the rung is navv21's (a:\NOVAUI.CFG, default 100%). */
    cfg.lutstr = 0u;
    cfg.lutstr_set = 0u;
    /* navv17: FUSE is RETIRED and defaults to 0.  SAFE and IDGATE stay ON: both are pure reads
     * that cannot create the state they test, so a card that spells nothing still gets them. */
    cfg.fuse = 0u;
    cfg.safe = 1u;
    cfg.idgate = 1u;
    /* navv22: the card-gone watchdog is ON by default (the user's requirement is not an option);
     * EXITWATCH=0 is only the regression switch a test uses to prove the flight is navv19's.
     * UNINSTALL=1 is off: a normal card installs, an uninstall card only restores. */
    cfg.exitwatch = 1u;
    cfg.exitwatch_set = 0u;
    cfg.uninstall = 0u;
    /* navv28: AWAY is OFF by default -- a card that spells nothing is navv26's flight, and
     * test_navv28_equiv.py compares nine scenarios against the released navv26 BIN.  AWAYKEY=0
     * means "derive the toggle from the key masks" (key_back & ~key_afae); AWAYDOT is off. */
    cfg.away = 0u;
    cfg.awaykey = 0u;
    cfg.awaydot = 0u;
    /* navv31: the detector's defaults, all inert on an AWAY=0 card.
     * AWAYDB=0  the first sample that shows the press is the event (navv28 needed two samples)
     * AWAYBOTH=1  paint both scan-out buffers: which one the panel scans cannot be read from the
     *             display callback, and one extra page per TAP (not per frame) is cheap next to a
     *             menu that does not appear.
     * AWAYLOG=1  a pass-mode summary every LOG_PERIOD_FRAMES exchanges plus a one-line beacon on
     *             every state change (a:\NAVAWAY.LOG, written by the watchdog task). */
    cfg.awaydb = 0u;
    cfg.awayboth = 1u;
    cfg.awaylog = 1u;
    cfg.keypoll = AWAY_KP_MS;          /* navv34: 5 ms between two fast key samples (0 = off) */
    /* navv37 (defect 2): all three are OFF/zero by default, so a card that spells nothing is
     * navv36's flight exactly. */
    cfg.lutpre = 0u;
    cfg.cfgretry = 0u;
    cfg.lutretry = 0u;
    /* navv41 (defect 0/1): the truncation flag, the hold ceiling and the second arm switch.
     * holdmax defaults to 30 min ON PURPOSE: a card that spells only HOLD=1800000 must work,
     * and a card that spells nothing keeps DEF_HOLD_MS=15000 (the clamp is >, not <). */
    cfg.trunc = 0u;
    cfg.len = 0u;
    cfg.holdmax = DEF_HOLDMAX_MS;
    cfg.holdmax_set = 0u;
    cfg.lutarm = 0u;
}

static u32 cfg_num(const char *buf, u32 i, u32 k, u32 lo, u32 hi, u32 *out)
{
    u32 j = i + k;
    int ok = 0;
    u32 v;
    while (buf[j] == ' ') j++;
    if (buf[j] == '=') j++;
    while (buf[j] == ' ') j++;
    v = parse_u32(buf, j, &ok);
    if (!ok || v < lo || v > hi) return 0;
    *out = v;
    return 1;
}

static int cfg_parse(int n)
{
    u32 i, k;
    int got = 0;
    cfgbuf[n] = 0;
    i = 0;
    while (cfgbuf[i]) {
        while (cfgbuf[i] == ' ' || cfgbuf[i] == '\t') i++;
        if (cfgbuf[i] == '#' || cfgbuf[i] == '\r' || cfgbuf[i] == '\n' || cfgbuf[i] == 0) {
            while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
            if (cfgbuf[i]) i++;
            continue;
        }
        if ((k = key_match(cfgbuf, i, "HOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.hook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "FRAMES")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, MAX_FRAMES, &cfg.frames)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "HOLDMAX")) != 0) {
            /* navv41: tested BEFORE "HOLD" -- key_match() is a PREFIX test, so "HOLD" would
             * swallow this line and the cap could never be raised (that is exactly how the
             * 60 s policy survived: a HOLDMAX= line was parsed as HOLD with a junk tail, failed,
             * and the line was skipped silently).  This is the CEILING for HOLD=. */
            if (cfg_num(cfgbuf, i, k, 0u, HOLD_CEIL_MS, &cfg.holdmax)) {
                cfg.keys++; cfg.holdmax_set = 1u; got = 1;
            }
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, HOLD_CEIL_MS, &cfg.hold_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.settle_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "WAIT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_HOLD_MS, &cfg.wait_ms)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PANELW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 2048u, &cfg.panel_w)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "DRAW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.draw)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INTACT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.intact)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PATTERN")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.pattern)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INV")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.inv)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "REPAIR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.repair)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "RERENDER")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_RERENDER, &cfg.rerender)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEYADDR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_KEYADDR, &cfg.keyaddr)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_UP")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_up)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_DOWN")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_down)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_SET")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_set)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_BACK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_back)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_AFAE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_afae)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_PREV")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_prev)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEY_NEXT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.key_next)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PAGE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_PAGE, &cfg.page0)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AUTOBACK")) != 0) {
            /* navv38: SET on a strength/percentage row saves AND leaves the menu (defect 3). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.autoback)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "OSDV8")) != 0) {
            /* navv42: 1 (default) = the filter forces v[8] (+0x1CC bit0) off. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.osdv8)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "OSDV9")) != 0) {
            /* navv42: 1 (default) = the menu-scoped hide clears BOTH OSD planes; 0 = only v[8]. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.osdv9)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "OSDMENU")) != 0) {
            /* navv38: an AWAY flight hides the camera's OSD planes while OUR menu holds the screen
             * (defect 1: the AF frame was drawn over the page by the camera's own OSD plane). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.osdmenu)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LOOKBADGE")) != 0) {
            /* navv38: the status line's "Look off" badge (defect 4). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lookbadge)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "OSDOFF")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.osdoff)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "MUTEKEY")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 2u, &cfg.mutekey)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "MUTE_MASK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.mutemask)) { cfg.keys++; cfg.mutemask_set = 1u; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SMPSYNC")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.smpsync)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "REAL")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.real)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "P0L1")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 2u, &cfg.p0l1)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "L1A2STEP")) != 0) {
            /* navv14 row-3 fix: 1 = poke mirror+0x3A87 = 0x2B before the ISO-limit commit (two-step). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.l1a2step)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "WHITELIST_STRICT")) != 0) {
            /* navv18: 0 (default) = 13 whitelisted rows; 1 = 12 (page 9 drops 0x0022 Wind Cut).
             * Latched once, before the first commit. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.wlstrict)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SUBMIT_GUARD")) != 0) {
            /* navv23: 1 = wrap every level-2 commit in the read-modify-write guard. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.guard)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "GUARD_WIN")) != 0) {
            /* navv23: 1 (default) = the settings mirror window too, not only the two 664 B blocks. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.gwin)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "GUARD_MEASURE")) != 0) {
            /* navv23: 1 = run the per-row measurement round (needs SUBMIT_GUARD=1). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.gmeasure)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PSTYLE_PROBE")) != 0) {
            /* navv25: 1 = the Photo-Style / derived-menu re-run probe (needs REAL=1+SUBMIT_GUARD=1). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.psprobe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PSTYLE_ITEM")) != 0) {
            /* navv25: the item id submitted twice (default 0x001F = the reachable shared case body). */
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFu, &cfg.psitem)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PSTYLE_VALUE")) != 0) {
            /* navv25: the value submitted twice (0x001F accepts 0/1/2; 0 is the neutral one). */
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFu, &cfg.psvalue)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "P9REAL")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.p9real)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "P9L1")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 2u, &cfg.p9l1)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "P23L1")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.p23l1)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "UIHOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uihook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "UIQ")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uiq)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "UITEST")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uitest)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTARM")) != 0) {
            /* navv41: 1 = arm the LUT engine at install even when AWAY=0.  Default 0, so an
             * AWAY=0 flight is navv40's byte for byte; the navv41 card spells 1 as the second,
             * independent way to "be lit" -- if AWAY were ever lost again, this key still arms. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lutarm)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTPROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lutprobe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTHOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.luthook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTSTR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 4u, &cfg.lutstr)) { cfg.keys++; got = 1; cfg.lutstr_set = 1u; }
        } else if ((k = key_match(cfgbuf, i, "AWAYDB")) != 0) {
            /* navv31: extra agreeing samples for the debounce.  0 = the first sample decides. */
            if (cfg_num(cfgbuf, i, k, 0u, AWAY_DB_MAX, &cfg.awaydb)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AWAYBOTH")) != 0) {
            /* navv31: 1 (default) = compose the menu into BOTH buffers of the FB pair. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.awayboth)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AWAYLOG")) != 0) {
            /* navv31: 1 (default) = pass-mode summary + a:\NAVAWAY.LOG beacon. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.awaylog)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "KEYPOLL")) != 0) {
            /* navv34: the fast key sampler's period in ms (0 = no sampler, i.e. navv31's once per
             * exchange).  Tested next to the other AWAY keys; key_match() is a prefix test and
             * "KEYPOLL" shares no prefix with any other key in this chain. */
            if (cfg_num(cfgbuf, i, k, 0u, AWAY_KP_MAX_MS, &cfg.keypoll)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AWAYKEY")) != 0) {
            /* navv28: the Fn2 toggle mask.  0 = derive it from the key masks (key_back without the
             * AF/AE bit); the range equals the other masks' so a card can spell any word.  AWAYKEY
             * is tested BEFORE AWAY on purpose: key_match() is a prefix test, so "AWAY" would
             * otherwise swallow this line and silently ignore it. */
            if (cfg_num(cfgbuf, i, k, 0u, 0xFFFFFFFFu, &cfg.awaykey)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AWAYDOT")) != 0) {
            /* navv28: 1 = paint the 2x2 magenta marker into every passed frame (lab tracer). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.awaydot)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LUTPRE")) != 0) {
            /* navv37 (defect 2): 1 = write the validated card table BEFORE the settle as well as
             * at install (see the entry() comment).  Default 0: only a card that asks for it. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.lutpre)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "AWAY")) != 0) {
            /* navv28: 1 = the LUT pass-through mode (README/report).  0 is navv26, byte for byte. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.away)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "FUSE")) != 0) {
            /* navv17: accepted for old cards, INERT.  1 only prints fuse=retired; no file I/O. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.fuse)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SAFE")) != 0) {
            /* navv15: 1 (default) = A:\GX9SAFE.TXT refuses the flight; 0 = the file is not looked at. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.safe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "IDGATE")) != 0) {
            /* navv15: 1 (default) = version word + "DC-GX9" + the sites we will patch are checked. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.idgate)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "EXITWATCH")) != 0) {
            /* navv22: 1 (default) = the card-gone watchdog task; 0 = no task, no card probe.  The
             * key is only echoed in the log when it was spelled, so a navv19 card keeps navv19's
             * exact line (test_navv22_equiv.py). */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.exitwatch)) {
                cfg.keys++; cfg.exitwatch_set = 1u; got = 1;
            }
        } else if ((k = key_match(cfgbuf, i, "UNINSTALL")) != 0) {
            /* navv22: 1 = restore-only card: no hook, no paint, no screen takeover. */
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.uninstall)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SEL")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, MAX_SEL, &cfg.sel0)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "VAL0")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 19u, &cfg.val0)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "VAL1")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.val1)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "VAL2")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.val2)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "VAL3")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 3u, &cfg.val3)) { cfg.keys++; got = 1; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    /* navv41: HOLDMAX= is the CEILING for HOLD= (0 = no ceiling).  Applied after the whole file so
     * the two keys can appear in any order. */
    if (cfg.holdmax && cfg.hold_ms > cfg.holdmax) cfg.hold_ms = cfg.holdmax;
    return got;
}

/* navv43: ONE reader for both card names, so "did the card fit?" is asked in exactly one place.
 * navv42's structure (bigger buffer, same call, same bytes, same keys) plus navv41's cfg.len: the
 * byte count is what cfglen= needs when the alarm fires. */
static u32 cfg_read_one(const char *path, u32 which)
{
    int n = p_file_read(path, cfgbuf, (u32)sizeof cfgbuf - 1u);
    if (n <= 0) return 0u;
    cfg.file = which;
    cfg.len = (u32)n;
    if ((u32)n >= (u32)sizeof cfgbuf - 1u) cfg.trunc = 1u;   /* the tail was NOT parsed */
    cfg_parse((u32)n);
    return 1u;
}

/* navv43 P1-2: wait out fw.c:102's CARD_SETTLE_MS, measured from entry()'s first instruction.
 * Called ONLY on a path whose first card read has already failed -- a ready card never pays it.
 *
 * navv44 -- THE GATE IS A DEADLINE, NOT A SLEEP.  navv43 parked the caller for the REST of the
 * 4 s and this function is only ever called from cfg_load()/entry(), i.e. from inside the
 * kernel's card-mount work body 0x0407CF78 with mutex 0x19 held
 * (reports/hotinsert-verify-2026-12-12.md 2.1/2.3).  Offline that is invisible: the machine's
 * dly_tsk is `clock += r0` (port/gx9/novahold/test_novahold_unicorn.py), so 4000 ms of blocking
 * is one integer add, and test_navv43_p1.py even ASSERTS it (cardsettle_ms == 4000,
 * t_entry >= 4000).  On hardware the same call is a 4000 ms park of a kernel work body that has
 * never been asked for more than navv36's 3000 ms settle -- and the 2026-12-13 flight came back
 * with the boot beacon alone: no when=install, no when=final.
 *
 * ONE STEP, never the rest: the waiting is done by the callers' own retry loops (3 x 200 ms for
 * the CFG, 10 x 100 ms for the LUT), each of which re-reads the card between steps.  The mount
 * body is therefore never parked longer than CARD_SETTLE_MS/16 = 250 ms, and cardsettle_ms= still
 * reports exactly how long this call waited. */
static void nav_card_settle(void)
{
    u32 now, el, left;
    if (!g_t_card) return;
    now = p_ticks();
    el = (now >= g_t_card) ? (now - g_t_card) : 0u;   /* the first call can see a 0 tick */
    if (el >= CARD_SETTLE_MS) return;
    left = CARD_SETTLE_MS - el;
    if (left > (CARD_SETTLE_MS / 16u)) left = CARD_SETTLE_MS / 16u;   /* navv44: 250 ms, max */
    dly_tsk(left);
    st.cardsettle_ms = left;
}

static void cfg_load(void)
{
    u32 k;
    cfg_default();
    if (cfg_read_one(CFG_PATH, 1u)) return;
    if (cfg_read_one(CFG_ALT, 2u)) return;
    /* navv37 (defect 2): "the first boot after the card is inserted does nothing".  The payload
     * runs from the card-mount callback, which is NOT ordered against the file system being ready
     * (the same reason the scan-out record is polled instead of read once).  navv36 had ONE read
     * attempt here; a first boot whose card was still settling therefore ran with the DEFAULTS --
     * AWAY=0, LUTHOOK=0 -- and did nothing visible, while the second boot (warmer) read the same
     * files and worked.  Retry a bounded number of times before falling back to the defaults, and
     * record how many attempts it took (cfgretry= in the log).  The success path is unchanged (one
     * read, same bytes, same log), so every equivalence scenario is untouched. */
    nav_card_settle();              /* navv43 P1-2: the upstream 4 s card gate, first read failed */
    for (k = 0; k < CFG_RETRY; k++) {
        dly_tsk(CFG_RETRY_MS);
        if (cfg_read_one(CFG_PATH, 1u)) { cfg.cfgretry = k + 1u; return; }
        if (cfg_read_one(CFG_ALT, 2u)) { cfg.cfgretry = k + 1u; return; }
    }
    cfg.cfgretry = CFG_RETRY;
}

/* ===========================================================================
 * navv17: THE TWO READ-ONLY GATES -- everything between cfg_load() and the first firmware write
 * ===========================================================================
 * navv16's crash fuse is GONE (reports/navv17-decision.md).  The reason is structural: this
 * filesystem has no fsync and no rename, and fs_open(mode=1) truncates the whole file, so every
 * "small persistent counter" design either loses its evidence or turns a torn write into a
 * refusal.  Three rounds of that (navv15, navv16, the create-only sketch) each opened a new hole.
 * The recovery the fuse tried to automate is one card operation (delete/rename GX9LDR.BIN) and
 * cannot be lost by a crash.
 *
 * What is left are the two gates that are PURE READS and cannot create the state they test:
 *   1 SAFE     A:\\GX9SAFE.TXT exists -> refuse.  A human put the file there; this payload never
 *              creates, rewrites or removes it.  Removing the file is the whole recovery.
 *   2 IDGATE   the firmware version word, the model string and the originals of the sites this
 *              flight will patch.  Read-only; a mismatch refuses THIS flight and writes nothing.
 * FUSE= is still parsed so an old navv15/navv16 card does not look unknown, but it has NO
 * behaviour: no fuse file is opened, read, written or removed by this payload.
 *
 * A PROBE-ONLY flight (HOOK=0) patches nothing and is never refused by either gate.  There is no
 * DRAW=0 exception any more: DRAW=0 is simply a legal "install but do not paint" configuration,
 * exactly as it was in navv14, because no READY marker exists to miss.
 */
static const char *refuse_name(u32 w)
{
    if (w == WHY_SAFEFILE) return "safefile";
    if (w == WHY_CFGCLIP) return "cfgclip";
    if (w == WHY_GUARD_SITE || w == WHY_GUARD_RB) return "guard";
    if (w == WHY_IDG_FW || w == WHY_IDG_STR || w == WHY_IDG_SITE || w == WHY_IDG_HOOK)
        return "idgate";
    return "-";
}

static u32 gate_eval(void)
{
    u32 rc;
    if (!cfg.hook) return 0u;                    /* a probe patches nothing */
    /* navv41: a CLIPPED cfg is not a configuration, it is half a card.  Refusing is the only
     * honest answer: whatever the tail said (AWAY, LUTHOOK, SAFE, IDGATE ...) was never read, and
     * silently running the defaults is exactly how 2026-12-12 lost the LUT for 926 applies. */
    if (cfg.trunc) return WHY_CFGCLIP;
    if (cfg.safe && card_file_present(CARD_SAFE_PATH)) return WHY_SAFEFILE;
    if (cfg.idgate) {
        /* navv19: check 4/5/6 accept EITHER the analysed original OR the word this flight writes.
         * A stale flight (power cut) therefore gets adopted, not refused with why=0x35. */
        rc = idgate_check(cfg.hook ? 1u : 0u, (cfg.mutekey == 2u) ? 1u : 0u,
                          cfg.uihook ? 1u : 0u,
                          nav_swap_patch(),
                          (cfg.mutekey == 2u) ? mute_key2_patch() : 0u,
                          cfg.uihook ? ui_recv_patch() : 0u);
        if (rc) return rc;
    }
    return 0u;
}

/* ===========================================================================
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * ========================================================================= */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];
    for (i = 0; i < dbytes % 4u; i++) ((u8 *)__data_start)[dbytes / 4u * 4u + i] = ((const u8 *)__data_load)[dbytes / 4u * 4u + i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    u32 why, iw, pix;
    rec_t r;
    /* navv6 PAYLOAD SELF-CHECK -- the first thing this payload does, before init_mem() touches one
     * byte of our .data/.bss and long before any card / RAM / firmware write.
     *
     * kit/payload_seal.py appends a 40-byte GX9S trailer (fmt / abi / fw_ver / payload_len / crc32 /
     * flags) AFTER the GXLD image.  The flashed stub knows nothing about it and runs any 12-byte
     * GXLD file, so the payload has to judge itself.  `bytes_read` is how many bytes the loader
     * really read off the card (loader_gx9.S writes it into loader_status before the blx); gx[1] is
     * the GXLD size word, i.e. the offset the trailer must start at.
     *
     * POLICY (deliberate -- a reader must not have to guess it):
     *   rc == 0                          sealed and intact                    -> RUN
     *   rc == 1 and bytes_read == gx[1]  a genuine pre-trailer image: the file -> RUN (old format)
     *                                    ends exactly at the size word
     *   anything else                    CRC / length / magic / fmt / ABI / fw / flags / trailing
     *                                    bytes that are not our trailer        -> RETURN 0
     * A bare `return` lands on the stub's .Ldone: the caller's r0..r6/lr are restored and it tail-
     * branches to the stock firmware callee 0x0407C8EE.  No log (the log is a card write), no RAM
     * patch, no hook: the camera behaves exactly as if the card carried no payload at all.
     *
     * WHY "exact length" for the legacy case: without a signature a trailer whose magic was
     * destroyed is indistinguishable from the old format (reports/payload-integrity-2026-12-09.md 9).
     * Accepting only a file that really ENDS at the size word means a damaged trailer (40 junk bytes
     * still on the card) is refused instead of silently downgrading the check. */
    {
        const unsigned *gx = (const unsigned *)0x00A13000u;   /* GXLD head: magic, size, entry */
        const loader_status *ls = (const loader_status *)status;
        int vrc = payload_verify(gx, gx[1], ls->bytes_read);
        if (vrc != PV_OK && !(vrc == PV_NO_TRAILER && ls->bytes_read == gx[1])) return 0;
        init_mem();                                           /* our .data/.bss, now safe to touch */
        nav_seal_rc = (u32)vrc;                               /* log seal= (0 = sealed, 1 = old) */
    }
    /* ===========================================================================
     * navv49: THE FUSE GATE.  This is the FIRST behavioural action of every boot -- before
     * ui_init(), before cfg_load() reads a card file, before any write, task, hook or patch.
     *
     * WHY HERE.  A boot loop is caused by what install() patches, so the decision "do not install"
     * has to be taken before the first card read decides anything else.  The record lives in RAM
     * outside every load window (fuse.h), the read is a few loads, and a boot that is NOT fused
     * pays nothing else: fuse_boot() performs no card I/O at all.
     *
     * A FUSED BOOT.  If the recovery path is refused, the payload writes the one human notice
     * (a:\\NOVAFUSE.TXT, skipped when it is already byte-identical) and returns V_FUSE.  The return
     * lands on the loader stub's .Ldone exactly like the self-check's `return 0`: the stock
     * firmware continues its boot, this card installs nothing, creates no task, installs no hook
     * and writes no firmware byte.  That is the whole safety argument, and test_navv49_fuse.py
     * F4/F5 measure it with the store audit (outside_payload() is EMPTY, acre_tsk is EMPTY)
     * rather than trusting this comment.
     * =========================================================================== */
    fuse_boot(&g_fuse);
    if (g_fuse.verdict == FUSE_V_FUSED) {
        /* The operator's two ways out (fuse.h "RECOVERY"): a:\\NOVAFUSE.OK on the card, or
         * Fn2+SET held while switching on.  fuse_recover() consumes the token, clears the counter
         * and returns 1; only then does this boot continue to a normal flight. */
        if (!fuse_recover(&g_fuse)) {
            fuse_notice(&g_fuse);
            return (int)V_FUSE;
        }
    }
    /* navv47 + navv50 ORDERING: THE BOOT GUARD is the first thing this payload does to FIRMWARE
     * memory, and it is done before ui_init() (our own page model), before cfg_load() (the card's
     * first read) and before every action except the fuse gate above.  It has to be: a previous
     * flight's leftover patch is executed by the firmware on this boot, and the only way to stop
     * that loop is to put the original bytes back before anything else can go wrong.  It writes
     * firmware words and nothing else -- no file, no paint, no log (the log cannot exist yet: the
     * CFG is not even read).
     *
     * AND THE FUSED STATE NEVER REACHES THIS LINE: `return (int)V_FUSE` above is taken before the
     * call, so a fused boot performs zero site writes, creates no task and does no install -- the
     * guarantee requirement 2 asks for is this source order, and test_navv50_merge.py measures it
     * with the store audit. */
    nova_boot_guard();
    ui_init();                                               /* navv3 A: build page 0 before any value */
    nav_edit_row = -1;                                       /* -1 = no row locked (init_mem zeroes it) */
    st.magic = 0x4E564E56u;                                  /* "NVNV" (novahold: "NVHD") */
    g_t_card = p_ticks(); if (!g_t_card) g_t_card = 1u;
    cfg_load();
    /* navv36 (navv35 F3): the earliest possible evidence that this flight's card config was read --
     * before the gates, the LUT tables, the settle, install() and any log_entry().  AWAY-only: every
     * AWAY=0 flight stays exactly navv34's (no extra write, no extra byte on the card). */
    log_path_select();                       /* navv37: AWAY flights rotate + carry boot#N */
    if (cfg.away && !cfg.uninstall) boot_beacon_write();
    /* navv22 UNINSTALL=1: a restore-only card.  It deliberately runs BEFORE the gates and before
     * any page build: no hook is installed, no pixel is painted, no camera setting is read.  It
     * only puts back the sites this project can still recognise as its own and writes one log
     * line.  This is the "leave the camera factory-standard" card, not a flight. */
    if (cfg.uninstall) {
        nova_uninstall();
        return (int)V_UNINSTALL;
    }
    /* navv47: the boot guard found a site holding a word that is NOT ours -- so this flight must
     * not install anything.  REFUSE here: after the UNINSTALL card (that one only puts OUR own
     * bytes back and never touches a foreign word, so it stays usable as the recovery card) and
     * before the gates / install().  `cfg.hook` gates it because HOOK=0 is a read-only flight:
     * it patches nothing, so a foreign site is not its business -- the diagnostic card still runs
     * and its log says guard=2, which is exactly the evidence needed to decide what to do.
     * The card was read only so the line says what the card asked for; the guard itself wrote
     * nothing (phase 1 of nova_boot_guard() is read-only by construction). */
    if (st.guard == GUARD_REFUSE && cfg.hook) {
        st.why = st.gwhy;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    /* navv15: THE GATES.  Deliberately the first statement after the card config is parsed and
     * before lut3d_init()/p0_set_real()/gx9_smp_config()/key_setup()/nav_store_load_v4() -- none of
     * which patch firmware, but keeping the refusals this early makes the "zero writes" property a
     * property of the code layout rather than of a promise.  A refusal here logs and returns. */
    if (cfg.fuse || cfg.safe || cfg.idgate) {
        u32 gw = gate_eval();
        if (gw) {
            st.why = gw;
            st.verdict = V_REFUSE;
            log_entry();
            return (int)V_REFUSE;
        }
    }
    /* navv13: prepare the LUT tables (identity + optional a:\NOVALUT.BIN) and capture the known
     * slots' original section words.  Only when a LUT switch is on: with LUTPROBE=0 LUTHOOK=0 no
     * card file is opened, no slot is read and this flight stays navv12's. */
    /* navv21: the strength row is a real control only when the engine may write the section. */
    nav_page_set_lut_live(v21_lut_live());
    /* navv36 (navv35 F1): arm the per-boot nonce for THIS flight before the tables are built.  AWAY
     * is the delivery mode whose first frame must carry the LUT; an AWAY=0 flight keeps navv34's
     * exact serials (requirement 1: AWAY=0 stays byte-identical, signature included). */
    lut3d_set_nonce(cfg.away ? 1u : 0u);
    if (cfg.lutprobe || cfg.luthook) {
        u32 lr;
        lut3d_init();
        /* navv37 (defect 2): the same first-boot race, one file later.  a:\NOVALUT.BIN is 2948 B
         * and is read here (well before SETTLE); a first boot that read it too early ran without a
         * table -- awaylut=0, "the card did nothing" -- and the second boot worked.  Retry only on
         * FAILURE, so the success path is one read exactly as before (equivalence scenarios all
         * plant the file).  AWAY-only: an AWAY=0 flight keeps navv36's single attempt. */
        if (!lut3d_card_ok() && cfg.away) {
            /* navv43 P1-2: the LUT read can lose the same first-boot race as the CFG.  Keep the
             * upstream 4 s card gate in force here too (measured from entry, so this is usually the
             * ~1 s left after the 3 s scan-out settle).  AWAY-only by construction: this block is
             * the arming path. */
            nav_card_settle();
            for (lr = 0; lr < LUT_RETRY; lr++) {
                dly_tsk(LUT_RETRY_MS);
                if (lut3d_card_reload()) { cfg.lutretry = lr + 1u; break; }
            }
            if (!lut3d_card_ok()) cfg.lutretry = LUT_RETRY;
        }
        /* navv26: the card's LUTSTR wins over a:\NOVAUI.CFG (the operator's stored rung) because
         * a bench card states the table it wants; absent the key nothing is overridden. */
        if (cfg.lutstr_set) (void)lut3d_strength_set(cfg.lutstr);
        /* navv37 (defect 2): LUTPRE=1 writes the table a SECOND time, here, BEFORE the SETTLE
         * wait -- i.e. seconds earlier than the install-time arm.  If the first boot's problem is
         * that the display pipeline finishes its own initialisation after our install, this early
         * write either makes the table visible or proves (by the later re-arm) that something
         * overwrote it.  Fail-closed: only with a validated card table, and rolled back below if
         * the engine hook does not install (otherwise the section would stay modified). */
        if (cfg.away && cfg.lutpre && lut3d_card_ok()) {
            st.lutpre = (lut3d_menu_apply(1u, 1u) == LUT_OK) ? 1u : 2u;
        }
    }
    /* navv10: REAL= (default 1) decides whether the camera's page 0 is part of the model.  It has to
     * be set BEFORE any ui_set_page(), because page_build() asks page0_live.c for that page's values.
     * With REAL=0 the event ring stays empty and nothing below changes a navv9 field. */
    p0_set_real((int)cfg.real);
    /* navv14 row-3 fix: L1A2STEP is latched with REAL, before the first page build. */
    p0_set_two_step((int)cfg.l1a2step);
    /* navv18: the write whitelist's strict mode is latched before any page build/commit. */
    wl_set_strict((int)cfg.wlstrict);
    /* navv23: the guard's switches are latched here, before the first page build/commit.
     * GUARD_MEASURE needs SUBMIT_GUARD: measuring without the guard would change settings with no
     * way back.  sg_reset() clears the previous flight's counters (a re-entry would keep them). */
    sg_set_win((int)cfg.gwin);
    sg_set_on((int)cfg.guard);
    sg_set_measure((cfg.guard && cfg.gmeasure) ? 1 : 0);
    sg_reset();
    /* navv25: the PSTYLE probe's fourth region is enabled ONLY by an explicit card that also asks
     * for REAL=1 and SUBMIT_GUARD=1: its two submits are guarded with an empty mask, and a probe
     * without the guard could change a setting with no way back.  ps_reset() clears the previous
     * flight's probe state (a re-entry would otherwise keep ps_ran=1 and never measure again). */
    sg_set_menu((cfg.guard && cfg.real && cfg.psprobe) ? 1 : 0);
    ps_reset();
    ea_reset();                        /* navv14 P0-1: no side-write field before a call */
    p0_log_reset();
    /* navv11: the three switches are latched once, with the page model.  With REAL=0 all of them
     * are inert: no entry point is reached, and no navv11 log field is printed. */
    p9_set_real((int)cfg.p9real);
    p9_set_l1((int)cfg.p9l1);
    p9_log_reset();
    p23_set_l1((int)cfg.p23l1);
    p23_log_reset();
    /* navv7 IMPROVEMENT 1: choose the publish path and read ACTLR (logged).  No code has been
     * written yet, so the first gx9_code_write() below is this flight's first CP15 sync. */
    gx9_smp_config(cfg.smpsync);
    st.smpcfg = cfg.smpsync;
    st.actlr = gx9_smp_actlr();
    st.smpbit = (st.actlr >> 6) & 1u;
    key_setup();                                             /* validate + latch; 0 = no load ever */
    /* navanav: the start values (VAL0..VAL3).  Range-checked against each row's list, so a CFG that
     * says VAL0=99 leaves the default in place instead of faking an index.  navv3: these are PAGE 0's
     * rows by definition (nav_store owns them), so they are applied before PAGE= can switch away. */
    if (cfg.val0 < (u32)ui_value_count(0)) ui_value_set(0, (int)cfg.val0);
    if (cfg.val1 < (u32)ui_value_count(1)) ui_value_set(1, (int)cfg.val1);
    if (cfg.val2 < (u32)ui_value_count(2)) ui_value_set(2, (int)cfg.val2);
    if (cfg.val3 < (u32)ui_value_count(3)) ui_value_set(3, (int)cfg.val3);
    /* v2: the four PERSISTENT settings.  nav_store_load_v4() never fails; nav_store_stats[1] counts the
     * loads that got nothing usable, so "the card carried a file" is stats[1]==0.  When the card has no
     * a:\NOVAUI.CFG (or it is damaged) the page keeps ITS OWN defaults (Language=0, guide=1) instead of
     * the store's (0,0,1,0) -- otherwise the very first open would silently switch the language row.
     * navv4 defect B: the page's values are then ADOPTED into the store as its baseline (not dirty),
     * so a later confirm writes what the page shows, while exiting without a confirm writes nothing. */
    nav_store_load_v4();
    if (!nav_store_no_file()) {
        for (iw = 0; iw < NAV_STORE_N && iw < (u32)ui_row_count(); iw++) {
            u32 v = nav_store_get(iw);
            if (v < (u32)ui_value_count((int)iw)) ui_value_set((int)iw, (int)v);
        }
    } else {
        for (iw = 0; iw < NAV_STORE_N && iw < (u32)ui_row_count(); iw++)
            nav_store_adopt(iw, (unsigned)ui_value_get((int)iw));
    }
    /* navv3 A: PAGE= opens on another page.  It is the full-page oracle knob of the tests (like SEL=
     * and VALn) and it runs AFTER page 0's values, because those four rows are the persistent
     * settings no matter which page the operator lands on.  SEL= then names a row of the page the
     * payload opens on. */
    if (cfg.page0 && cfg.page0 <= MAX_PAGE) (void)ui_set_page((int)cfg.page0);
    v21_looks_sync();                       /* navv21: PAGE=6 opens showing the stored rung     */
    if (cfg.sel0 && cfg.sel0 < (u32)ui_row_count()) (void)ui_set_selected_row((int)cfg.sel0);
    /* navv10: if the card opens straight on the camera page, name the row it opens on -- the same
     * p0rd line a move would push, so the log always says which row the boot picture shows. */
    if (v11_page_is_camera(ui_page_index())) p0_note_row(ui_selected_row());
    else if (v11_page_is_p9(ui_page_index())) p9_note_row(ui_selected_row());
    dly_tsk(cfg.settle_ms);                                  /* let the firmware bring UI/scan-out up */

    /* The payload runs from the card-mount callback, which is not ordered against display init, so
     * the scan-out record may not exist yet when the settle expires.  Poll for it instead of
     * refusing on the first look: a wasted flight costs minutes, this costs a few hundred ms.
     * Bounded by WAIT (default 10 s); the total is logged as waited=. */
    { u32 w = 0;
      while ((why = rec_load(RO_SCR_LCD, &r)) != 0 && w < cfg.wait_ms) { dly_tsk(POLL_MS); w += POLL_MS; }
      st.waited = w; }

    /* 1) the frame we are going to freeze (read-only) */
    if (why) {
        st.why = why; st.rec = r.rec;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
    st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;

    /* 2) read-only probe: present rate, A/B difference, plane slots, the nine sites */
    if (cfg.probe) probe_run(&r);

    if (!cfg.hook) {                                          /* read-only flight (no patch, no paint) */
        st.verdict = V_PROBEONLY;
        log_entry();
        return (int)V_PROBEONLY;
    }

    /* 3) arm the suppression BEFORE painting (see the header: order matters).
     *    t0 is taken BEFORE the patch: between the funnel's last store and the next line,
     *    another task may already be in hook_swap; with t0 == 0 that call would read
     *    `ticks - 0 >= HOLD` and release immediately. */
    /* navv17: no ARMED/READY commit and no fuse write stands between the gates and install().
     * t0 is still taken immediately before the patch: it is the clock the RAM-only first-frame
     * deadline measures against, and the HOLD budget uses it too. */
    st.t0 = p_ticks();
    /* navv49 + navv50 ORDERING: CHARGE THE ATTEMPT, immediately before the first firmware write.
     * This is the point of no return: from here to "came back proven" (30 s of live exchanges or a
     * complete release) the boot is a claim on the camera.  fuse_claim() writes RAM only -- one
     * record update plus a dcache clean -- so it cannot fail, cannot block and cannot touch the card.
     * A boot that never reaches this line never charges anything (SAFE/IDGATE/PROBE/UNINSTALL above).
     *
     * AND A FLIGHT THE GUARD REFUSED NEVER REACHES IT EITHER: the guard's refusal (`st.guard ==
     * GUARD_REFUSE && cfg.hook`, above cfg_load()'s gates) logs and returns V_REFUSE long before
     * this line, so "the guard said no" is structurally NOT an unproven boot -- there is no claim to
     * roll back.  fuse_abort() below still covers the other refusal: install() itself saying no. */
    (void)fuse_claim(&g_fuse, st.t0);
    iw = install();
    if (iw) {
        /* install() may have adopted and then given back a previous flight's patch.  Either way
         * this flight does NOT own the hook, so a stale B.W must pass through (hook_swap's
         * st.done gate) instead of counting frames or suppressing an exchange. */
        fuse_abort(&g_fuse);        /* navv49: a refused install is NOT an unproven boot */
        st.done = 1u;
        st.why = iw;
        st.verdict = V_REFUSE;
        log_entry();
        return (int)V_REFUSE;
    }
    st.armed = 1u;                                            /* navv17: deadline may now fire */
    st.logper = LOG_PERIOD_FRAMES;                            /* navv19: summary every 200 frames */
    st.rr = cfg.rerender;
    st.verdict = V_HOOKED;                                    /* any concurrent release log is right */

    /* navv28: arm AWAY here -- AFTER the funnel is ours (so the fast path really is called on the
     * next exchange) and BEFORE the LUT hook below (so the auto-arm and any refusal are logged in
     * the same flight).  The toggle mask is latched once; nothing below re-derives it.
     * away_idle is seeded from the key word key_setup() latched: a card whose toggle key is
     * ALREADY held at install must not read that as a press (its first release would open the
     * menu), while an idle word means the very next edge is a real one. */
    if (cfg.away) {
        st.away = 1u;
        st.away_menu = 0u;
        st.away_key = away_toggle_mask();
        /* navv31: seed the detector from the word key_setup() latched.  A toggle key that is
         * ALREADY held at install is not an event (away_arm starts 0; the first release arms it);
         * an idle word arms it at once, so the very next press is a tap.  AWAYDB is latched here so
         * a card cannot change the debounce mid-flight. */
        st.away_db = cfg.awaydb;
        st.away_raw = ((cfg.keyaddr && (st.keyword & st.away_key)) != 0u) ? 1u : 0u;
        st.away_lvl = st.away_raw;
        st.away_cnt = st.away_db;
        st.away_arm = st.away_lvl ? 0u : 1u;
    }
    /* navv34: create the fast key sampler.  Here, not at the end of install(): everything it reads
     * (keyaddr, the toggle mask, st.away) is latched by the block above and this flight is already
     * V_HOOKED, while the watchdog is started at the end because it does the file probe.  A refused
     * acre_tsk() is not fatal -- awaykptask=0 is logged and nova_wd_tick() samples instead. */
    if (cfg.away) away_kp_start();

    /* navv12: the camera UI task's recv hook.  Installed only after the display hook is safely armed:
     * a flight that never holds the menu never needs it, and installing it before a REFUSE would
     * leave firmware code patched for a payload that is about to return.  A refusal here is LOGGED,
     * not fatal (the menu still works; UIQ=1 then falls back to navv11's direct call, and the log
     * says uihook=0x5x uiq=0).  ui_install() posts the one wake tick the UI task needs to leave
     * msg_recv(0xC1, sp, -1); without it the first job waits for a real message. */
    ui_config(cfg.uihook, cfg.uiq, cfg.uitest);
    (void)ui_install();
    st.uihook = ui_hook_active() ? 1u : ui_install_rc();
    ui_set_effective_q((cfg.uiq && ui_hook_active()) ? 1u : 0u);
    p0_set_uiq((int)ui_effective_q());
    p9_set_uiq((int)ui_effective_q());
    if (cfg.uitest) ui_selftest();

    /* navv4 OSDOFF: patch the visibility applier only after the swap hook is safely armed.  A
     * failure here is not fatal -- the menu still works, the camera grid simply stays on -- so it
     * is logged (osdreq=1 osdoff=0 osdst=<code>) instead of refusing the flight.  osd_off_install()
     * leaves nothing patched on any failure. */
    st.osdreq = cfg.osdoff;
    if (cfg.osdoff) {
        /* navv42: THE SESSION-WIDE MODE RUNS ON AN AWAY CARD TOO.
         *
         * navv28..40 deliberately SKIPPED it (`if (cfg.away) st.osdskip = 1`), on the theory that
         * nothing needed hiding while the camera drew its own live frame.  The field reports are the
         * counter-evidence: the camera's focus/selection indicator is drawn on the OSD plane, which
         * is composited ABOVE everything we paint, so it sits on the menu -- and on the film grid --
         * whatever the menu-scoped mode thinks.  Upstream NOVA's answer is the blunt one: the whole
         * session runs with the system OSD off (reports/nova-src-answers-2026-12-13.md), and the
         * operator accepted the trade (no camera icons in the finder) for a clean page.
         *
         * So the skip is gone: OSDOFF=1 arms the SAME 4-byte applier patch navv4 used, at install,
         * for the whole session, and the release path (osd_off_disarm(1) + the read-back report)
         * puts every byte back.  OSDMENU=1 remains the SELECTIVE alternative and is only installed
         * when OSDOFF did not take, because the two share the one applier site. */
        st.osdst = osd_off_install(cfg.osdv8);
        st.osdoff = (st.osdst == OSD_OK) ? 1u : 0u;
        st.osdarm = (st.osdoff && osd_off_armed()) ? 1u : 0u;
    }
    /* navv38 DEFECT 1: an AWAY flight patches the camera's visibility applier in MENU-SCOPED mode.
     * Same site, same 28-byte trampoline, same gates as OSDOFF=1 -- but the filter is left DISARMED,
     * so the live view keeps every OSD pixel the camera draws, and the planes are forced off only
     * between the menu taking the screen and giving it back.  This is the ONE code patch an AWAY
     * card adds in this delivery; a refusal is logged (osdmenu=0 osdms=<why>) and is NOT fatal --
     * the menu still works, the camera's OSD simply stays over it (which is navv36's picture). */
    if (cfg.away && cfg.osdmenu && !st.osdoff) {
        u32 rc = osd_off_install_menu(cfg.osdv9);
        st.osdmenu = (rc == OSD_OK) ? 1u : 0u;
        st.osdms = rc;
        st.osdsw = osd_off_menu_switches();
    }

    /* navv5 MUTEKEY: stop the camera from freezing the display on every key press by overwriting
     * the key-record publisher's ENTRY with `movs r0,#1 ; bx lr` (0x041B4EE4).  It is installed
     * AFTER the swap hook and the OSD plane, because it is the least reversible of the three and
     * every refusal below this point has to put it back -- which is why each of those returns calls
     * mute_key_release() first.  A refusal here is not fatal (the camera keeps its stutter, the menu
     * works) and leaves not one byte patched; mute_key.h owns the gate list and the 0x4x codes. */
    st.mutereq = cfg.mutekey;
    if (cfg.mutekey == 1u) {
        u32 mw = mute_key_install(cfg.keyaddr);
        st.mutest = mute_key_original();
        st.muteq = mute_key_readback_ok();
        st.mute = mute_key_installed() ? 1u : mw;
    } else if (cfg.mutekey == 2u) {
        /* navv7: the selective filter.  It does not need KEYADDR (it filters the firmware's own
         * record and our decode reads a different word), so it is not gated on that address. */
        u32 mw = mute_key2_install(cfg.keyaddr, mute_mask_effective());
        st.mutemask = mute_key2_mask();
        st.mutest = mute_key2_original();
        st.muteq = mute_key2_readback_ok();
        st.mute = mute_key2_installed() ? 2u : mw;
    }

    /* navv13: the real-time LUT hook.  Installed AFTER the swap/OSD/key hooks, because it is the
     * newest patch and every refusal below this point must give it back.  A refusal is not fatal
     * (the menu still works, the LUT section simply keeps the camera's own value) and leaves no
     * site bytes changed -- lut3d_hook_install() is fail-closed. */
    /* navv20: LUTPROBE=1 also installs the hook, in OBSERVE-ONLY mode (the relay records the apply
     * LRs and writes NO section), so the probe card can prove which of the two apply paths fires.
     * LUTHOOK=1 is the engine (writes flags/value/mode/nodes).  Both 0 leaves the firmware
     * completely alone, which is the navv19-equivalence case. */
    if (cfg.luthook || cfg.lutprobe) {
        lut3d_relay_config(cfg.luthook, cfg.lutprobe);
        (void)lut3d_hook_install();
        /* navv22: the exit report tracks the LUT site + section mode only when a LUT hook was
         * really armed -- engine OR observe-only, because both patch the two firmware branches. */
        st.lutinst = lut3d_hook_active() ? 1u : 0u;
        /* navv28 AWAY: arm the engine ONCE, here, so a pass-through card shows the LUT without
         * anyone opening a menu.
         *
         * navv41 DEFECT 0/1 -- ARMING IS NOT OPTIONAL ANY MORE.  The 2026-12-12 flight came up
         * with LUTHOOK=1, a validated card table and a live relay, and still wrote zero section
         * bytes, because this whole block sat behind `cfg.away &&` and AWAY=1 had been dropped by
         * the CFG truncation.  Two independent repairs, both in this block:
         *   (a) the gate is `cfg.away || cfg.lutarm`, so a card that spells LUTARM=1 is armed even
         *       if AWAY is lost (and AWAY=0 cards without LUTARM stay navv40's, byte for byte);
         *   (b) the TABLE IS NOT A PRECONDITION.  Three rungs are tried and the last one always
         *       succeeds, so an engine flight can never end with g_lut3d_on == 0:
         *         rung 2 = NOVAUI.CFG's LUTSEL=n -> a:\NOVALU<n>.BIN  (the film page's own state)
         *         rung 1 = a:\NOVALUT.BIN                             (the card's single table)
         *         rung 0 = the IDENTITY table at sel 0 (no pixel changes, but flags 0x07 / mode 7
         *                  are written and the relay's apbl= stops being 0: "the engine is live")
         *       rung 0 is the same call navv21's "LUT On" row made, so no new write path exists.
         * The rung is logged (awaylutsrc=0/1/2) and asserted in test_navv41_live.py. */
        if ((cfg.away || cfg.lutarm) && !cfg.lutprobe && st.lutinst) {
            u32 card0 = lut3d_card_ok();
            int lk = film_look_get();
            st.away_lutsrc = 0u;
            st.away_lutw = LUT_WHY_LOOK;
            if (lk >= 0 && lk < (int)LOOKS_N) {
                st.away_lutw = lut3d_look_apply((u32)lk);
                if (st.away_lutw == LUT_OK) st.away_lutsrc = 2u;
            }
            if (st.away_lutw != LUT_OK && card0) {
                st.away_lutw = lut3d_menu_apply(1u, 1u);
                if (st.away_lutw == LUT_OK) st.away_lutsrc = 1u;
            }
            if (st.away_lutw != LUT_OK) {
                st.away_lutw = lut3d_menu_apply(1u, 0u);
                st.away_lutsrc = 0u;
            }
            v21_looks_sync();                 /* navv31: rows 0/1 show the armed section */
            st.away_lut = (st.away_lutw == LUT_OK) ? 1u : 0u;
        }
        /* navv37 (defect 2): if the EARLY write happened but the engine hook did not install, put
         * the section back to the standard "off" state -- otherwise this flight would leave a LUT
         * table in a chain whose relay can never re-apply or release it.  Idempotent and read-back
         * safe (lut3d_disable is what a release writes). */
        if (st.lutpre && !st.lutinst) {
            (void)lut3d_menu_apply(0u, 0u);
            st.lutpre = 3u;
        }
    }

    /* 4) the record may have changed while we settled/probed/armed: re-read it now that the
     *    exchange is frozen, so the buffer we paint is the buffer being scanned. */
    if (!st.done) {
        why = rec_load(RO_SCR_LCD, &r);
        if (why) {
            nova_release_run(EXIT_NONE, 0u, 0u);  /* navv22: the one release path */
            st.why = why;
            st.verdict = V_REFUSE;
            log_entry();
            return (int)V_REFUSE;
        }
        st.rec = r.rec; st.surf = r.surf; st.idx = r.idx; st.stride = r.stride;
        st.w = r.w; st.h = r.h; st.front = r.front; st.back = r.back;

        /* 5) paint the frozen frame once (unless the operator asked for DRAW=0).
         *    navv28: an AWAY flight paints NOTHING -- not one pixel, not one band: the menu only
         *    comes up when the operator taps Fn2, and that composition happens in the hook
         *    (away_enter_menu()).  DRAW is therefore inert on an AWAY card, and pix_guard() is not
         *    even called (it is a 2048-sample read + up to 15 s of retries, and there is no pixel
         *    to judge).  st.composed stays 0, which also disables INTACT/RERENDER for free. */
        if (cfg.draw && !cfg.away) {
            pix = pix_guard(r.front, r.stride);
            if (pix) {
                nova_release_run(EXIT_NONE, 0u, 0u);  /* navv22: the one release path */
                st.why = pix;
                st.verdict = V_REFUSE;
                log_entry();
                return (int)V_REFUSE;
            }
            st.h_exp = compose(r.front, r.stride);
            st.composed = 1u;
            /* navv17: there is no persistent READY marker.  Painting the first frame writes
             * nothing, charges nothing and cannot make the next boot refuse.  The only self-unload
             * is the RAM-only first-frame deadline in hook_swap(). */
        }
    }

    /* navv22: start the card-gone watchdog now that the flight is really armed.  acre_tsk() is the
     * kernel's own task-create entry; a failure is not fatal (the menu/hard exits still work) but
     * it is recorded as wd=0 when the card spelled EXITWATCH, so an operator can see that the
     * pull-the-card path is unavailable on that body. */
    if (!st.done && cfg.exitwatch) nova_wd_start();

    if (!st.done) log_entry();                                /* keep a release log if we lost the race */
    return (int)V_HOOKED;
}
