/* host-stubs.c -- the few symbols the camera build gets from files the PC simulator does not compile.
 *
 * Why this file exists (LESSONS.md, GX9-nova-main: "The PC simulator build script is stale"): the
 * simulator's SRC list in repo/developer/host/readme_shots.py compiles the portable core (gfx, menu,
 * pages, feat, looks, ...) but not the platform files (expo.c, g9_camset.c, fw.c, native.c).  Over
 * time feat.c grew references into those files, so the link now fails with undefined symbols:
 *
 *     c24_fix_extra    expo.c:246   int c24_fix_extra;            (a global *variable*, not a function)
 *     g9cs_current_crc g9_camset.c  int (int with_slots, u32 *crc)
 *     g9cs_file_crc    g9_camset.c  u32 (int slot)
 *     g9cs_restore     g9_camset.c  int (int slot, int with_slots)
 *     nova_fs_ok       fw.c         int (void)          -- "can we touch the SD card right now?"
 *     nova_card_events fw.c         volatile u32        -- bumped when the card comes back
 *
 * The fix the LESSONS recommends, and what this file does: keep the original SRC list and define just
 * these symbols here.  Do NOT add expo.c / g9_camset.c / fw.c to the build -- they would duplicate
 * symbols that sim.c and g9menu.c already stub (c24_set, grain_*, p_arena_free, ...) and they are the
 * platform layer, which the simulator replaces on purpose.
 *
 * Semantics chosen (deliberately inert, honest for a simulator with no card and no settings file):
 *   nova_fs_ok() == 1      the simulator's p_fopen/p_fread read real host files (out/NOVALUTS.BIN etc.),
 *                          so "the SD card is there" is the truthful answer; ff 0 instead, feat.c would
 *                          never load LUTs and screens would render with empty previews for the wrong reason.
 *   g9cs_file_crc() == 0   there is no settings file on the host -> "nothing saved yet", so the
 *                          auto-restore path in feat.c stays off (0 is the "no file" value there).
 *   g9cs_current_crc() == 0 / g9cs_restore() == 0  "no drift, nothing to restore" -> no-ops.
 *   c24_fix_extra == 0     no hidden quality selected at start-up.
 *   nova_card_events == 0  the card has been in since start-up.
 * None of this changes the menu/UI code paths the simulator is used to look at; it only stops the link.
 */
#include "plat.h"                                                   /* u32 (compiled with -I<TREE>/src) */

int c24_fix_extra;                                                  /* expo.c: set by feat.c */
volatile u32 nova_card_events;                                      /* fw.c: bumped when the card returns */
int nova_fs_ok(void) { return 1; }                                  /* fw.c: the file API is usable */
u32 g9cs_file_crc(int slot) { (void)slot; return 0; }               /* g9_camset.c: no settings file */
int g9cs_current_crc(int with_slots, u32 *crc) { (void)with_slots; if (crc) *crc = 0; return 0; }
int g9cs_restore(int slot, int with_slots) { (void)slot; (void)with_slots; return 0; }
