/* plat_gx9.h -- the GX9 platform layer for upstream NOVA's renderer (repo/developer/src/plat.h contract).
 *
 * WHY THIS FILE EXISTS
 *   NOVA's C core (gfx.c / ui.c / menu.c) is written against plat.h: screen geometry SCR_W/SCR_H,
 *   p_memcpy/p_memset, p_ticks, p_peek*, p_poke*, p_scratch, p_ui_call, ... . On the GX80 fw.c
 *   implements that contract with firmware v1.2 addresses. This header + plat_gx9.c implement the
 *   *same contract* with the GX9 addresses that are resolved in port/gx9/sdk/gx9.h (43/43).
 *
 *   Every implementation below is a direct transcription of an entry in
 *   out/gx9_port/gx9_addrmap_final.tsv (class = high/single) or out/equivalents.json.
 *   Nothing here is guessed: an entry that has no resolved GX9 address is NOT stubbed to a
 *   fake success -- it is left undefined, so a build that needs it fails at link time. That is
 *   the fail-closed half of this file ("缺就写缺").
 *
 * WHAT THE RENDER PATH ACTUALLY NEEDS (repo/developer/src/  reference)
 *   gfx.c   : 0 firmware addresses. It only needs the types/SCR_W/SCR_H from plat.h; it does not
 *             call a single p_* function (verified: grep -n 'p_' gfx.c -> no call sites).
 *             => NOVA's renderer compiles for GX9 as-is, no edit, no patch.
 *   fw.c    : render()/osd_flush()/g_present() glue (fw.c:354-391) -- 28 firmware words, of which
 *             the present path needs exactly two data addresses (OSD0/OSD1) and no functions.
 *   disp.c  : 14 addresses, 9 of them RAM (REFUSE) -- NOT part of the minimal port, see
 *             reports/nova-display-port.md 4.
 *
 * SCREEN GEOMETRY (unchanged from plat.h, and why)
 *   SCR_W=720 SCR_H=480 is NOVA's design raster (the 720-px-wide window inside a 1280x720x4
 *   scan-out buffer, stride 5120 B). On the GX9 the *visible* raster and stride are NOT measured;
 *   do not invent them here. The stride is a runtime/build parameter of the present layer
 *   (NV_STRIDE_PX in nvdraw.c, default 1280 px = the GX80 value, overridable from the card config).
 */
#pragma once

/* ---- firmware entry points (43/43 resolved; this is the fail-closed SDK header) ---- */
#include "gx9.h"
/* ---- NOVA's platform contract: typedefs, SCR_W/SCR_H, the prototypes implemented below ---- */
#include "plat.h"

/* ---------------------------------------------------------------------------
 * which GX80 platform entry became which GX9 address
 * (column 1 = repo/developer/src/plat.h prototype, column 2 = GX80 fw.c implementation site)
 * ---------------------------------------------------------------------------
 *  p_memcpy/p_memset      fw.c:36-37     own code (no firmware address)        <- implemented here
 *  p_ticks                fw.c:39        0x00325e8  -> 0x04079CE8  gx9.h sys_ticks
 *  p_peek32/16/8          fw.c:40        own code (volatile load)              <- implemented here
 *  p_poke32/16/8          fw.c:74-76     own code (volatile store)             <- implemented here
 *  p_file_read            fw.c:97        0x0031777c/0x00317888/0x0031787a fs_*  <- fs_open/read/close
 *  p_file_write           fw.c:112       0x0031777c/0x003178c6                <- fs_open(mode 1)/write/close
 *  p_fopen/p_fread/p_fclose  fw.c:117    same three fs_* entries
 *  p_fseek                fw.c:132       0x00317902 fs_seek -> 0x04209C64
 *  p_file_remove          fw.c:128       0x002da8a6 fs_remove -> 0x040E5AA2
 *  dly/sleep              fw.c:...       0x002e53c  -> 0x041B2F34  gx9.h dly_tsk
 *  dcache_clean           sdk/gx80.h    0x0043413c  -> 0x0432688C  (ARM mode, even address)
 *  icache_invalidate_all  sdk/gx80.h    0x00434250  -> 0x043269A0  (ARM mode, even address)
 *  irq_lock/irq_restore   sdk/gx80.h    0x00031ccc  -> 0x04326468 / 0x041B1C30
 *
 * NOT PORTED (left undefined on purpose -- a link error is the correct failure mode):
 *   p_ui_call        needs the GX9 UI-task message marshalling (site 0x03F6D5B4 is resolved,
 *                    fx_wait_msg/msg_recv are resolved, but the call-marshalling layout is not)
 *   p_code_patch     NOVA fw.c:63-72 + tramp.S nv_store32/nv_icache_all (tramp.S has 4 REFUSE)
 *   p_scratch        ovl_band_claim() -- ovl.c not ported; band buffer is per-payload instead
 *   p_arena_free     same (needs ovl.c / feat.c memory mode)
 *   p_lease/p_unlease mpl API is resolved (ref_mpl 0x0407F50C / pget_mpl 0x040DDD3C /
 *                    rel_mpl 0x040B27D0) but the GX9 variable-pool id and the "128 KiB free"
 *                    probe are not measured
 *   p_cinelike       feat.c (12 unresolved addresses)
 *   p_touch_enable   needs a code patch at 0x041F8DB4's call site (0x00182408 -> REFUSE)
 *   p_key_inject /
 *   p_block_flip /
 *   p_plain_shooting /
 *   p_state_text /
 *   p_recording /
 *   p_battery_bars   gx80_state.h: 26 unresolved addresses (shooting-state structure)
 *   p_ip_hook /
 *   p_ip_calls       image-processing push hook, not resolved on GX9
 *   p_call           generic "call a firmware function": implemented (no address of its own)
 *   p_log            debug print: no-op on both targets (fw.c:84 does nothing either)
 * ------------------------------------------------------------------------- */

/* Define this ONLY to turn the unported entries into explicit failure returns instead of a link
 * error (for a build that wants to link a larger NOVA module set while the addresses are missing).
 * It never turns them into successes: every one returns -1 / 0 with a documented meaning. */
#ifdef PLAT_GX9_ALLOW_UNPORTED
int  p_ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3);   /* -1 */
int  p_cinelike(int on);                                   /* -1 */
int  p_touch_enable(int on);                               /* -1 */
void p_key_inject(u32 raw_mask);                           /* no-op */
void p_block_flip(int on);                                 /* no-op */
int  p_plain_shooting(void);                               /* -1 (unknown, never "yes") */
void p_state_text(int what, char *dst);                    /* dst[0]=0 */
int  p_recording(void);                                    /* -1 */
int  p_battery_bars(void);                                 /* -1 */
void *p_scratch(u32 *len);                                 /* 0, *len=0 */
int  p_arena_free(void);                                   /* 0 (never "free to use") */
int  p_ip_hook(int on);                                    /* -1 */
u32  p_ip_calls(void);                                     /* 0 */
void p_code_patch(u32 addr, const u8 *bytes, u32 n);       /* no-op, NEVER implemented */
void *p_lease(u32 size); void p_unlease(void *p);           /* 0 / no-op */
#endif

/* ---- the two GX9 cache routines are ARM-mode: calling them from Thumb must keep the address
 * ---- even (gx9.h already does: (void(*)(void*,u32))0x432688c without |1). */
#define PLAT_ISR_ARM_MODE 1

/* ---- the present layer's one hardware fact: the CPU must clean the D-cache over every word it
 * ---- wrote before the display DMA reads it back (fw.c:370 osd_flush does exactly this). */
static inline void plat_flush(void *addr, u32 len) { dcache_clean(addr, len); }

/* clean+invalidate.  Upstream NOVA uses this exact function (GX80 0x434028, see repo/developer/src/disp.c
 * `DC_CLEAN_INV`) before READING a buffer the GPU/firmware wrote, with the comment "no stale CPU lines".
 * GX9 equivalent verified through the address map (out/gx9_port/gx9_addrmap_final.tsv:
 * 0x00434028 -> 0x04326778, ghidra:exact).  Our own writes are cleaned by plat_flush, so invalidating
 * here can only drop clean lines -- it cannot lose data we were supposed to keep. */
#define DC_CLEAN_INV_ADDR 0x04326778u
static inline void plat_dcache_clean_inv(void *addr, u32 len)
{
    ((void (*)(void *, u32))DC_CLEAN_INV_ADDR)(addr, len);
}

/* ---- memory accessors: identical semantics to fw.c:40-76 (volatile, no unaligned access) ---- */
static inline u32 plat_rd32(u32 a) { return *(volatile const u32 *)a; }
static inline u16 plat_rd16(u32 a) { return *(volatile const u16 *)a; }
static inline u8  plat_rd8(u32 a)  { return *(volatile const u8 *)a; }
