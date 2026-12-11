/* nav_store_v4.h -- the navv4 persistence contract: navlib/nav_store.c's four settings plus the
 * "what you see is what a later save writes" rule (defect B).
 *
 * WHY THIS WRAPPER EXISTS
 *   navlib/nav_store.c owns the file format, the ranges and the verified write.  navv4 must not fork
 *   that code (navv2/navv3 still compile it as a read-only input), so the base module is INCLUDED
 *   verbatim by nav_store_v4.c and only two additions are layered on top:
 *
 *     1. ADOPT   When the card has no usable a:\NOVAUI.CFG, the page already shows ui.c's defaults
 *                (Language=1, guide=1) while the store's own defaults are (0,0,1,0).  v3 left the
 *                two apart; the first save then wrote LANG_IDX=0 and the next open silently changed
 *                the Language row to "Auto (camera)".  navv4 adopts the page's current values as
 *                the store BASELINE at load time: g_val == g_saved, so "nothing changed" still means
 *                dirty==0 and an untouched card is still not written.
 *     2. COMMIT  A SET confirm on page 0 is an explicit "persist this row" action.  It records the
 *                value and, when the card had no file at load, arms ONE forced save so that
 *                "SET -> SET without moving" still writes a file whose LANG_IDX/MENU_STYLE/S9_GUIDE/
 *                ACCENT equal the four values the page displayed.  On a card that already had a
 *                file, an unchanged confirm is not a write (dirty stays 0), exactly like v3.
 *
 *   nav_store_pending() is "dirty OR the one forced save"; nav_persist() uses it, and the build's
 *   tests assert both halves: empty card + no edit => no file, empty card + SET/SET => file with the
 *   page's values, empty card + edit accent => LANG_IDX is the page's 1 and not the store's 0.
 *
 * The base API (nav_store_load/get/set/dirty/save, nav_store_stats, NAV_STORE_*) is unchanged and
 * comes from navlib/nav_store.h; this header only adds the four navv4 entry points.
 */
#ifndef NAV_STORE_V4_H
#define NAV_STORE_V4_H

#include "../navlib/nav_store.h"

/* nav_store_load() + remember whether the card carried a usable file.  Call once, before commit(). */
void nav_store_load_v4(void);

/* 1 = the last load found no usable file (no file, read error, oversized); 0 = a file was read. */
int nav_store_no_file(void);

/* Make `v` the baseline for item `idx`: g_val = g_saved = v, so it does NOT mark the store dirty.
 * Used at start-up to make the store agree with the values the page is already showing. */
void nav_store_adopt(unsigned idx, unsigned v);

/* A SET confirm for item `idx`: set the value; when the card had no file, arm one forced save so
 * an unchanged confirm still materialises the four displayed values.  Out-of-range input is ignored
 * (the base table owns the range, exactly like nav_store_set()). */
void nav_store_commit(unsigned idx, unsigned v);

/* 1 = nav_store_dirty() OR a commit armed the one forced save.  nav_persist() writes on this. */
int nav_store_pending(void);

/* nav_store_save(), plus clearing the forced-save arm on success.  Same 0/-1 contract. */
int nav_store_save_v4(void);

#endif /* NAV_STORE_V4_H */
