/* plat_gx9.h -- the GX9 platform header for navset.
 *
 * This payload is not a renderer port: it needs the firmware entry points (port/gx9/sdk/gx9.h)
 * and the p_* contract prototypes (repo/developer/src/plat.h) so that plat_navset.c can
 * implement exactly the subset it uses:
 *
 *   p_memcpy / p_memset   own code (fw.c:36-37 also lets the compiler call memcpy/memset)
 *   p_ticks               fw.c:39   -> sys_ticks (0x04079CE8)
 *   p_peek32/16/8         fw.c:40-42 (volatile loads -- every camera read goes through these)
 *   p_poke32/16/8         fw.c:74-76 (volatile stores -- ONLY the five G_BLOCK recipe pokes)
 *   p_call                fw.c:82   (generic firmware call; navset uses it for 0x04270043 only)
 *   p_file_read           fw.c:97   -> fs_open(2,0)/fs_read/fs_close
 *   navset_log_write      fw.c:112  -> fs_open(1,1)/fs_write/fs_close (truncate-write, 8 KiB chunks)
 *
 * NOT implemented on purpose (a link error is the correct failure mode):
 *   p_code_patch, p_ui_call, p_scratch, p_lease, p_fopen/p_fread/p_fclose, p_file_remove,
 *   p_log and the whole display / OSD / key / plane set.  This image must not be able to install
 *   a hook, patch code, take the screen over or write flash; check_navset.py asserts the symbols
 *   and the display-path constants are absent.
 *
 * The cache routines stay unused: G_BLOCK is CPU-only state (no DMA reads it), and the payload
 * never owns a scanned-out buffer.  Not linking dcache_clean keeps that statement structural.
 */
#pragma once

#include "gx9.h"        /* u8/u16/u32, fs_file, fs_*, dly_tsk, sys_ticks (43/43 resolved) */
#include "plat.h"       /* SCR_W/SCR_H and the p_* prototypes this file's .c implements      */

#define PLAT_ISR_ARM_MODE 1

/* ---- memory accessors: identical semantics to fw.c:40-76 (volatile, no unaligned access) ---- */
static inline u32 plat_rd32(u32 a) { return *(volatile const u32 *)a; }
static inline u16 plat_rd16(u32 a) { return *(volatile const u16 *)a; }
static inline u8  plat_rd8(u32 a)  { return *(volatile const u8 *)a; }
