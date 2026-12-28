/* lut_cfg.h -- navv21: the LUT strength rung, persisted on the card in a:\NOVAUI.CFG.
 *
 * WHY A SEPARATE MODULE
 *   navv4's nav_store owns four keys of a:\NOVAUI.CFG (LANG_IDX / MENU_STYLE / S9_GUIDE / ACCENT)
 *   and its range table is part of navlib/, which navv2..navv20 all compile.  navv21 must not change
 *   what those builds produce, so the strength key is added by a module of its own that reads and
 *   rewrites exactly ONE key and preserves every other byte of the file.
 *
 * WHY THE CARD AND NOT THE CAMERA FLASH
 *   reports/upstream-port-2026-12-11.md section 6/7: the LUT strength is a LOOK decision, not a
 *   camera setting; nothing in the firmware has a strength field (there is no strength knob to
 *   write -- that is the whole reason navv13 marked the row " *").  The card file is the payload's
 *   own persistence (nav_store's precedent), it needs no firmware address, and deleting the key
 *   restores the default.  The camera's flash is never touched by this module.
 *
 * FILE FORMAT (identical to nav_store.c -- one 'KEY=VALUE' per line, '#' comments, unknown keys
 * kept verbatim, ASCII case-insensitive key names, decimal values):
 *   LUTSTR=0..4      0/25/50/75/100 percent, 4 = the card table untouched (the default)
 *
 * FAIL-CLOSED CONTRACT (same as nav_store.c, for the same reasons)
 *   - absent key, damaged line, value out of range, file > 1 KiB, read error -> read_rung() returns
 *     -1 and the caller keeps the default.  Nothing is repaired, nothing is rewritten.
 *   - write_rung() reads the whole file, substitutes ONLY the LUTSTR value (or appends the key),
 *     writes the result in ONE p_file_write (which truncates: PAYLOAD-RULES rule 8), then reads it
 *     back and compares byte for byte.  Any failure (-1) leaves the card as it was and the caller's
 *     in-memory rung unchanged.
 *   - the rewritten file must stay <= 1 KiB, exactly like nav_store's: an unreadable/oversized file
 *     is not ours to truncate.
 *
 * NOT REENTRANT: the two 1 KiB buffers are static (a save must not spend the payload's stack).
 * Call it from one task only -- the menu task, like the rest of the menu.
 */
#ifndef LUT_CFG_H
#define LUT_CFG_H

#ifdef LUT_CFG_HOST
#include <stdint.h>
typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
/* the two card calls, implemented by test_navv21_cfg.c with the SAME prototypes plat_gx9.h uses */
int p_file_read(const char *path, void *dst, u32 max);
int p_file_write(const char *path, const void *src, u32 len);
#else
#include "plat_gx9.h"
#endif

#define LUT_CFG_PATH  "a:\\NOVAUI.CFG"    /* 8.3, the file nav_store already owns a share of */
#define LUT_CFG_KEY   "LUTSTR"
#define LUT_CFG_BUF   1024u              /* read buffer AND write buffer, like nav_store's budget */

/* 0..4 (the menu rung) or -1 when the card does not carry a usable LUTSTR.  Reads only. */
int lut_cfg_read_rung(void);

/* 0 = the card now holds LUTSTR=rung and every other byte survived; -1 = nothing was written. */
int lut_cfg_write_rung(unsigned rung);

/* {loads, load_failures, saves, save_failures} -- for the on-card log / the bench, the same idea as
 * nav_store_stats[5]. */
extern volatile unsigned lut_cfg_stats[4];

#endif /* LUT_CFG_H */
