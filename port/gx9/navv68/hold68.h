/* hold68.h -- navv68: the long-press Fn2 look switcher, and NOTHING else.
 * ===========================================================================
 * THE GESTURE
 *   The card asks for a look and a threshold.  One task samples the firmware's key word every
 *   10 ms.  A press edge starts a timer; if the key is STILL down after LUTHOLD ms the task
 *   switches to the next look from RAM.  A short press is never consumed, never intercepted and
 *   never written: the camera keeps receiving exactly the key it received before this payload
 *   existed.  That is the whole reason this shape was chosen over a multi-tap:
 *
 *     triple tap: the camera gets three presses (three native actions), and to keep the first two
 *                 from doing anything you have to SWALLOW them -- which breaks the single tap;
 *     long press: the camera gets the same ONE press a normal tap gives it.  We only add an
 *                 action the firmware has no meaning for ("hold Fn2"), so there is nothing to
 *                 swallow at all.
 *
 * WHAT IS NOT HERE (on purpose)
 *   - no write to 0x062191A8 or any key structure (the word is read-only for us);
 *   - no key filter, no trampoline, no code site, no task other than the one below;
 *   - no pixel, no OSD, no MUTE/UI/setting site, no camera setting;
 *   - no file I/O in the task: entry() preloads every look into .bss, and a switch only swaps the
 *     pack/serial the relay reads.  The relay itself is the one that paints the LIVE section the
 *     firmware handed it (r0), on the next apply -- this module never writes a hard-coded section.
 *
 * THE ONE TASK: priority 125 / 4 KiB, the two values the project has actually seen scheduled on
 * this camera (navv37/navv45's exit watchdog).  Its first act is dly_tsk(), the yield navv45
 * proved is needed so a freshly-created task cannot preempt entry() while entry() still holds
 * the card-mount lock.
 *
 * NOTHING HERE HAS RUN ON A CAMERA.  The report marks every hardware claim 未证.
 * =========================================================================== */
#ifndef HOLD68_H
#define HOLD68_H

#include "plat_gx9.h"
#include "sel68.h"

/* ---- the measured key word, and the one bit this module watches --------------------------- */
/* 0x062191A8: the key module's debounce/latch word (reports/keyswallow-2026-12-08.md 2.1-2.3:
 * the only static reader is the key task body's own bit0/1 read-modify-write; the camera's UI
 * consumes the 0x54-byte record at key+0x50, NOT this word).  Fn2 = bit 7 = 0x80: measured on
 * hardware, reports/key-input-gx9.md 9 ("Fn2 0x00000080 实测"). */
#define HOLD_KEY_ADDR    0x062191A8u
#define HOLD_KEY_FN2     0x00000080u
#define HOLD_KEY_AFAE    0x00000400u
#define HOLD_KEY_DISP    0x00000800u

/* ---- task shape (navv37/45's hardware-proven values) -------------------------------------- */
#define HOLD_TICK_MS     10u      /* the task's period; also the sampling resolution          */
#define HOLD_PRIO        125u     /* navv45's EXIT_WD_PRIO, the task that really ran          */
#define HOLD_STACK       4096u    /* 4 KiB: navv45's wd_stack                                 */

/* ---- limits and defaults ------------------------------------------------------------------ */
#define HOLD_LOOKS_MAX   12u      /* a:\NOVALU0.BIN .. NOVALU11.BIN                            */
#define HOLD_MS_DEFAULT  600u
#define HOLD_MS_MIN      100u
#define HOLD_MS_MAX      10000u

/* ---- return codes (0x9x: a fourth range, distinct from WHY_/DA_/LUT_) --------------------- */
#define HOLD_OK          0x00u
#define HOLD_WHY_INIT    0x90u
#define HOLD_WHY_LOOK    0x91u    /* initial slot outside LOOKS / not loaded                 */
#define HOLD_WHY_NOLOAD  0x92u    /* no preloaded look at all                                */
#define HOLD_WHY_COMMIT  0x93u    /* lut3d_live_commit() refused                              */
#define HOLD_WHY_ACRE    0x94u    /* acre_tsk() returned <= 0                                */

/* Configure the gesture BEFORE preload/arm.  Values are clamped here, once, so the runtime
 * comparison never has to defend against a card's arbitrary number:
 *   hold_ms  clamped to [HOLD_MS_MIN, HOLD_MS_MAX]  (changing it sets hold_clamped())
 *   cycle    0 = a hit only counts (RAM), 1 = a hit switches the look
 *   looks    1..HOLD_LOOKS_MAX
 */
void hold68_config(u32 hold_ms, u32 cycle, u32 looks, u32 key_bits);

/* ENTRY ONLY.  Read a:\NOVALU<n>.BIN for n = 0..looks-1 into private packs.  Returns the number
 * loaded.  If the first pass loads NOTHING, one bounded second pass retries only the failed
 * slots (navv37's first-boot-after-insert race).  Never called from the task. */
u32  hold68_preload(u32 looks);

/* ENTRY ONLY.  Apply `look` (a missing file = the FACTORY slot: site restored, section off)
 * and arm the gesture.  Returns LUT_OK or HOLD_WHY_*.  On failure the task is NOT armed. */
u32  hold68_arm(u32 look);

/* ENTRY ONLY.  Create the ONE kernel task.  Idempotent. */
void hold68_start(void);

/* TASK CONTEXT.  One 10 ms observation: read the key word, run the press/release/long-press
 * machine, and switch at most once per press.  A switch is a RAM swap (the relay paints the live
 * section on the next apply).  Contains no file I/O, no section store and no key write.  Exposed
 * by name so the suite can execute one tick at a time instead of a real kernel. */
void hold68_tick(void);

/* ---- state, for the log and for the suite (all reads of this module's own RAM) ------------- */
u32  hold68_loaded(void);
u32  hold68_mask(void);
u32  hold68_cur(void);
u32  hold68_presses(void);
u32  hold68_releases(void);
u32  hold68_hits(void);
u32  hold68_switches(void);
u32  hold68_swfail(void);
u32  hold68_nocycle(void);
u32  hold68_commit_rc(void);
u32  hold68_task_id(void);
u32  hold68_acre_rc(void);
u32  hold68_task_booted(void);
u32  hold68_hold_ms(void);
u32  hold68_hold_clamped(void);
u32  hold68_key_reads(void);
u32  hold68_key_bits(void);
u32  hold68_sites(void);
u32  hold68_off(void);
const u16 *hold68_look_pack(u32 look);

#endif /* HOLD68_H */
