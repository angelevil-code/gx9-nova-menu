/* osd_off.h -- navv4's camera-OSD-plane switch (CFG OSDOFF=0/1).
 *
 * WHAT IT DOES (and the one address it is allowed to change)
 *   The camera draws its AF grid / four arrows on a FOURTH display plane, not on the A/B/C colour
 *   overlay planes and not on the UI plane that scans our frozen frame.  That plane is enabled by
 *   v[8] of the visibility record: v[8]=0 clears bit0 of the shadow word at 0x05EE5DE4+0x1CC.
 *   The record is built by the firmware builder (0x0406C2B2) and applied by 0x0407F9AA; the applier
 *   only runs when the cached visibility mask changes, so arming alone is not enough -- install()
 *   forces one builder pass to capture the firmware's own 11-word record, then replays that record
 *   through the (already patched) applier.
 *
 *   NEVER touched: v[7] (the UI plane: our frame), v[1..3] (master/PIC), v[9] (the unused second
 *   OSD plane), and the shadow words directly.  The only write is v[8] on the LCD output (v[0]==0).
 *
 * FAIL-CLOSED
 *   install() checks the real bytes at the applier and in the loader-slot padding BEFORE writing
 *   anything, and judges the applier three ways: ORIG (install), OUR_PATCH (a previous flight's
 *   B.W -- ADOPT it, never refuse, or the site would stay patched for ever) and OTHER (refuse and
 *   report the word as osdsite=).  Every write is read back; a mismatch restores the applier and
 *   returns a non-zero status.  disarm(replay=1) replays the saved firmware records through the
 *   still-patched applier with armed=0 (pass-through), which restores the OSD plane, and only then
 *   restores the applier -- if, and only if, the site still holds OUR B.W.
 *
 *   The 28-byte trampoline is NEVER wiped.  The firmware's cache helper only invalidates the
 *   calling core, and a core that still holds the old B.W in its I-cache would fault on 0xFF; the
 *   next install() therefore ADOPTS a leftover trampoline and rewrites it in place (the blob
 *   differs only in the hook literal).  If the applier cannot be restored it is left with
 *   g.installed=0, so osd_vis_filter() passes every record through unchanged: the only safe
 *   failure mode.  (reports/hook-safety-2026-12-09.md P0-1/P0-2/P0-3.)
 *
 * Evidence: reports/osd-deep-2026-12-08.md; out/osd-deep/op_vis_filter_osd.c and
 * out/osd-deep/verify_osd_plane.py (real firmware bytes under unicorn, 7/7 PASS).
 */
#ifndef OSD_OFF_H
#define OSD_OFF_H

/* 0 = installed and replay succeeded (OSD plane cleared); non-zero = nothing is armed and the
 * applier is back to its original bytes.  The values are log codes, not errno. */
#define OSD_OK            0u
#define OSD_WHY_SITE      0x31u   /* applier prologue is not 10 B5 CE B0                     */
#define OSD_WHY_CONT      0x32u   /* continuation is not 04 46 (mov r4,r0)                   */
#define OSD_WHY_SLOT      0x33u   /* the 28 B trampoline area is not 0xFF                    */
#define OSD_WHY_BLOB      0x34u   /* embedded trampoline is not the shape we assembled       */
#define OSD_WHY_ENC       0x35u   /* B.W cannot be encoded / does not decode back            */
#define OSD_WHY_STUB      0x36u   /* trampoline read-back mismatch (wiped)                   */
#define OSD_WHY_PATCH     0x37u   /* applier read-back mismatch (site restored, stub wiped)  */
#define OSD_WHY_NOREC     0x38u   /* no firmware visibility record could be captured         */
#define OSD_WHY_RESTORE   0x39u   /* replay did not clear +0x1CC bit0 (site restored)        */
#define OSD_WHY_UI        0x3Au   /* replay moved the UI plane/source: restored, refused     */
#define OSD_WHY_MENU      0x3Bu   /* navv38: the menu-scoped arm did not clear the plane      */
/* the applier's ADDRESS (public only so the exit report can name the site in the log; the write
 * path stays private to osd_off.c). */
#define OSD_APPLIER_ADDR  0x0407F9AAu

/* osdrel= codes: the verdict of the applier restore (same 0 / 0x4x spelling as navanav's rel=). */
#define OSD_REL_OK        0x00u   /* original bytes back and read back                       */
#define OSD_REL_READBK    0x41u   /* the write-back did not read back as the original        */
#define OSD_REL_NOTOURS   0x42u   /* the site did not hold OUR B.W: not touched              */
#define OSD_REL_NONE      0x43u   /* nothing was patched: nothing to put back                */

/* 1 when the applier is patched and the trampoline is in the loader slot. */
unsigned osd_off_installed(void);
/* 1 when the 28 bytes at 0x03E9F0C8 are our assembled visibility trampoline (the hook literal is
 * ignored: it is filled at run time).  navanav's slot cleanup uses this to recognise a previous
 * flight's OSD stub before wiping the 104-byte padding. */
unsigned osd_off_slot_matches(void);
/* 1 while the filter is armed (v[8] is being forced off on LCD). */
unsigned osd_off_armed(void);
/* the last install()/replay status (OSD_OK or one of the OSD_WHY_* codes). */
unsigned osd_off_status(void);
/* current 0x05EE5DE4+0x1CC shadow word (log osd0=).  Only call it when the OSD path is relevant:
 * the test harness maps this block only for OSDOFF=1 flights. */
unsigned osd_off_shadow(void);
/* the applier word install() actually READ (log osdsite=) and the restore verdict (log osdrel=). */
unsigned osd_off_site_word(void);
unsigned osd_off_rel(void);

/* ---- navv22: the exit report's OSD facts, and the UNINSTALL=1 leftover restore -------------------
 * osd_off_applier_orig() is the 4 original bytes (OSD_APPLIER_ORIG); osd_off_applier_read() is what
 * the applier holds NOW.  The exit report compares the two after disarm -- the same read-back the
 * funnel gets -- and osd_off_plane_visible() says whether the camera's OSD plane control bit is
 * back (1 = yes), which is the second half of "the OSD is standard again".
 * osd_off_restore_leftover() is the uninstall card's half (this flight never installed): if the
 * applier still holds THIS build's B.W it is put back to OSD_APPLIER_ORIG and read back.  A site
 * that is neither the original nor our word is left alone and reported OSD_REL_NOTOURS. */
unsigned osd_off_applier_orig(void);
unsigned osd_off_applier_read(void);
unsigned osd_off_plane_visible(void);
unsigned osd_off_restore_leftover(void);
/* Force one real visibility-builder pass with the applier restored (the same recipe install()
 * uses to capture the record) and report whether the OSD control bit is back.  Used by UNINSTALL=1
 * to put the camera's OSD plane back even when the previous flight was cut off mid-release.  This
 * writes no site bytes; it is a firmware CALL under lock 0x13, exactly like install()'s capture. */
unsigned osd_off_plane_restore(void);

/* Install + capture + arm + replay.  Returns OSD_OK only when the OSD plane was verifiably cleared
 * and the UI plane/source are unchanged; otherwise nothing is left patched. */
unsigned osd_off_install(unsigned v8);

/* Disarm.  replay != 0: push every saved firmware record through the patched applier with the
 * filter disarmed, restoring the OSD plane; then restore the applier (only if the site still holds
 * OUR B.W) and leave the trampoline in place -- see FAIL-CLOSED above. */
void osd_off_disarm(int replay);

/* ---- navv38: the MENU-SCOPED mode (an AWAY flight's answer to "the AF frame is on my menu") ----
 * OSDOFF=1 (an AWAY=0 card) hides the camera's OSD plane for the WHOLE flight.  An AWAY card must
 * not do that -- the live view has to look like the camera's -- yet the one moment the camera's OSD
 * is drawn ON TOP OF SOMETHING OF OURS is while our synthesized menu holds the screen.  So this
 * mode keeps the applier patch and the 28-byte trampoline installed for the whole flight and only
 * ARMS the filter while the menu is up:
 *
 *   osd_off_install_menu()  the same gates and the same install as OSDOFF=1, then the filter is left
 *                           DISARMED: the plane is exactly as the camera drew it (verified by
 *                           reading the shadow word back before returning).
 *   osd_off_menu_hide()     arms the filter and drives ONE visibility pass (replay of the captured
 *                           record, then -- only if that did not take -- one forced builder pass).
 *                           v[8] AND v[9] (both OSD planes, LCD output only) reach the firmware's
 *                           own leaf as 0, so nothing the camera paints on an OSD plane -- the AF
 *                           frame/grid, the four arrows, its own menu chrome -- can appear over our
 *                           page.  Returns OSD_OK only when +0x1CC bit0 really went to 0.
 *   osd_off_menu_show()     disarms and drives ONE visibility pass so the plane comes back from the
 *                           camera's OWN state (a forced builder pass rebuilds the record; a replay
 *                           of the saved record is the fallback).  Returns OSD_OK only when
 *                           +0x1CC bit0 really came back.
 *
 * Neither transition is called from the swap hook: they are one firmware call under lock 0x13 and
 * they run on the watchdog task (nova_wd_tick), so the display callback never blocks.  AWAY=0 code
 * never calls any of them, which is what keeps that flight navv36's, byte for byte.
 * The plane must be shown again before the release restores the applier; osd_off_disarm(replay=1)
 * does that (it replays the captured records with the filter disarmed). */
unsigned osd_off_install_menu(unsigned both);
unsigned osd_off_menu_hide(void);
unsigned osd_off_menu_show(void);
/* 0 = not installed in menu mode, 1 = installed and idle (the camera's OSD plane is up),
 * 2 = installed and hiding (the plane is forced off while our menu holds the screen). */
/* navv43: DISARM ONLY -- one payload store, no lock, no firmware call, no I/O.  The swap hook calls
 * it on the exchange that hands the screen back so the camera's own next visibility pass restores its
 * OSD plane from its own state (the applier then passes records through untouched).  The queued
 * osd_off_menu_show() on the watchdog tick stays the backstop for a camera that stops rebuilding.
 * Safe to call from any context and idempotent; a no-op when the menu mode is not installed. */
void osd_off_menu_disarm(void);
/* navv43: drive ONE pass that re-asserts the off state (the resident filter's self-heal).  Task
 * context only -- it is a firmware call under lock 0x13, like the other two transitions. */
unsigned osd_off_plane_fix(void);
unsigned osd_off_menu_state(void);
unsigned osd_off_menu_switches(void);   /* hide/show transitions that returned OSD_OK */

#endif /* OSD_OFF_H */
