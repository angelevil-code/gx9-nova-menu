/* hold74.h -- navv74: the long-press look switcher with NO TASK.
 * ===========================================================================
 * WHAT CHANGED FROM navv68, AND WHY (2026-12-14 hardware bisect, three cards)
 *
 *   A  hook + 10 ms task + section write   -> the finder never loaded, then froze
 *   C  hook + 10 ms task, no section write -> the same failure
 *   B  hook only (NO task at all)          -> connected, stable, no freeze
 *
 *   The bisect says the single different thing in A and C -- the 10 ms, priority-125 kernel task
 *   created with acre_tsk() -- is the one that breaks the Wi-Fi / live-view bring-up.  So navv74
 *   deletes it: no acre_tsk(), no dly_tsk(), no task stack, no task body.  The key word, the
 *   long-press FSM, the table switch, the selection store and the telemetry are moved into the LUT
 *   apply relay, which the camera already calls every frame:
 *
 *     firmware apply  ->  BL at 0x0403F31E  ->  8-byte trampoline  ->  lut3d_relay (lut_relay.S)
 *                              [ navv74: FSM runs here, once per apply, zero stack, no bl ]
 *                          ->  0x0403E990 apply, LR untouched (tail bx)
 *
 *   THE RELAY IS ASSEMBLY, AND THE FSM IS THEREFORE ASSEMBLY TOO.
 *   navv20 proved on hardware that the apply hook's stack is effectively off limits ("a previous
 *   attempt that put locals in the hook froze the menu").  The relay tail-calls the firmware apply
 *   with LR still holding the caller's return address; it can never return, so any push it does
 *   would be left on the stack and the caller's own epilogue would pop garbage.  A C function that
 *   (a) copies 2 916 bytes and (b) tail-branches to apply cannot be proven frameless, so the FSM
 *   is written in the same register discipline as the relay: r0 preserved, r1/r2/r3/r12 only,
 *   no SP, no r4-r11, no bl.  hold74.c is the C half (entry-time configuration, the preloaded
 *   packs, the precomputed selection cells); the semantics of the FSM are documented here and
 *   asserted against the *executed* relay by test_navv74_pure.py -- the suite drives the real
 *   patched site, not a model of it.
 *
 * TIMING SEMANTICS (the honest version)
 *   before: one sample every 10 ms, on one core, always.
 *   now:    one sample per firmware apply -- live view calls it ~every frame, i.e. ~33 ms at
 *           30 fps.  A 600 ms threshold is still resolved to 18 samples, so the gesture is the
 *           same.  What we lose:
 *             * while the camera is NOT applying (photo write / playback / menu), no sample is
 *               taken; a hold that starts and ends inside that window is never seen, and a hold
 *               that spans it is measured in wall-clock ms (the firmware tick), so it fires on
 *               the first apply after the window if the key is still down;
 *             * on a press whose edge falls in such a window, the level is still 0 when apply
 *               resumes, so the first apply after the window sees the edge and starts the timer
 *               from there -- the hold is measured from the resume, not from the real press.
 *           Both are acceptable for a "hold to change look" gesture; both are in the report.
 *
 * NOTHING HERE RUNS ON A CAMERA YET AS A BUILD.  The hook/relay half is navv65's hardware-proven
 * LUTMODE=0 shape; the FSM-in-relay half is offline (unicorn) only.  The report marks 未证.
 * =========================================================================== */
#ifndef HOLD74_H
#define HOLD74_H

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

/* ---- the time base: the firmware's own millisecond tick, READ not CALLED ------------------- */
/* sys_ticks() (0x04079CE8) is `push {r4,lr}; blx irq_lock; ldr r1,<lit>; ldr r4,[r1]; blx
 * irq_unlock; mov r0,r4; pop {r4,pc}`, and the literal at 0x04079CFC is the counter cell.  The
 * relay cannot call it (a `bl` would overwrite LR, which must survive for the tail call to apply),
 * so entry() validates those three instruction words once and the relay does a single aligned
 * `ldr` of the cell.  A 32-bit aligned word read is atomic; the firmware's irq_lock around its
 * own read is not needed for one word read by us, and no lock is taken in the render path.
 * Entry refuses the flight (no hook installed, camera untouched) if any of the three words moved. */
#define HOLD74_TICK_FN   0x04079CE8u   /* sys_ticks entry (Thumb)                              */
#define HOLD74_TICK_LIT  0x04079CFCu   /* the literal inside sys_ticks: address of the counter */
#define HOLD74_TICK_CELL 0x05ED1BF4u   /* the counter cell itself (ms since boot)              */
#define HOLD74_TICK_PUSH 0x0000B510u   /* push {r4,lr} (16-bit read)                           */
#define HOLD74_TICK_LDR  0x00004903u   /* ldr r1,[pc,#0xc] (16-bit read: the literal load)      */

/* ---- limits and defaults ------------------------------------------------------------------ */
#define HOLD_LOOKS_MAX   12u      /* a:\\NOVALU0.BIN .. NOVALU11.BIN                            */
#define HOLD_MS_DEFAULT  600u
#define HOLD_MS_MIN      100u
#define HOLD_MS_MAX      10000u
/* the periodic telemetry publish, in relay entries.  ~100 frames at 30 fps = ~3.3 s; the block is
 * also published on every key edge and on every switch, so the log's counters are never stale by
 * more than this window.  (navv68 published 100 x 10 ms = 1 s; there is no 10 ms clock any more.) */
#define HOLD74_TEL_PERIOD 100u

/* ---- return codes (0x9x: a fourth range, distinct from WHY_/DA_/LUT_) --------------------- */
#define HOLD_OK          0x00u
#define HOLD_WHY_INIT    0x90u
#define HOLD_WHY_LOOK    0x91u    /* initial slot outside LOOKS / not loaded                 */
#define HOLD_WHY_NOLOAD  0x92u    /* no preloaded look at all                                */
#define HOLD_WHY_COMMIT  0x93u    /* the live table could not be set                         */
#define HOLD_WHY_TICK    0x95u    /* sys_ticks() is not the analysed function (fail closed)   */

/* Entry: clamp/validate the gesture BEFORE anything else.  hold_ms -> [100,10000]; cycle 0/1;
 * looks 1..12; key_bits 0 means Fn2. */
void hold74_config(u32 hold_ms, u32 cycle, u32 looks, u32 key_bits);
u32  hold74_config_bad(void);          /* 1 = the card's numbers were clamped                 */

/* ENTRY ONLY.  Read a:\\NOVALU<n>.BIN for n = 0..looks-1 into the private packs and precompute,
 * for every LOADED slot, the serial the relay must publish.  The serial is the file's own 32-bit
 * serial passed through the per-flight nonce -- exactly what navv68's lut3d_live_commit() did at
 * switch time, done once here because the relay cannot call C.  I/O: this function only. */
u32  hold74_preload(u32 looks);

/* ENTRY ONLY.  Build the pointer/serial/selection-cell tables, validate sys_ticks(), and point
 * the relay at `look` (a missing file = the FACTORY slot: relay writes flags/mode 0).  Returns
 * LUT_OK or HOLD_WHY_*.  On failure the caller installs NO hook. */
u32  hold74_prepare(u32 look);

/* ENTRY ONLY.  Publish a fresh telemetry block and let the relay's FSM run.  Idempotent. */
void hold74_start(void);
u32  hold74_prepared(void);            /* 1 = hold74_prepare() succeeded                      */

/* ---- state, for the log and for the suite (reads of this module's own RAM) ---------------- */
u32  hold74_loaded(void);
u32  hold74_mask(void);
u32  hold74_cur(void);
u32  hold74_keys(void);
u32  hold74_releases(void);
u32  hold74_hits(void);
u32  hold74_switches(void);
u32  hold74_swfail(void);
u32  hold74_nocycle(void);
u32  hold74_frames(void);
u32  hold74_maxhold(void);
u32  hold74_hold_ms(void);
u32  hold74_cycle(void);
u32  hold74_hold_clamped(void);
u32  hold74_key_bits(void);
u32  hold74_sites(void);
u32  hold74_off(void);
u32  hold74_telok(void);
const u16 *hold74_pack(u32 look);
u32  hold74_serial(u32 look);
u32  hold74_cell1(u32 look);

/* ---- the RAM the relay's FSM reads and writes BY NAME (lut_relay.S) ----------------------- */
/* Defined in hold74.c.  `volatile` because C only fills them at entry and the asm mutates them
 * afterwards; the accessors above must always reload instead of caching a boot-time value. */
extern volatile u32 g_hold_ms;          /* threshold, ms                                      */
extern volatile u8  g_hold_cycle;       /* 1 = a hit switches the look                        */
extern volatile u8  g_hold_looks;       /* 1..12                                              */
extern volatile u32 g_hold_mask;        /* bit n = slot n has a loaded look                   */
extern volatile u32 g_hold_keybits;     /* which bits of the key word are the gesture         */
extern volatile u8  g_hold_cur;         /* the slot now live                                  */
extern volatile u8  g_hold_lvl;         /* 1 = the key is currently down                      */
extern volatile u8  g_hold_consumed;    /* this press already produced its one action         */
extern volatile u8  g_hold_armed;       /* 1 = the relay's FSM may run                        */
extern volatile u32 g_hold_t0;          /* tick of the 0->1 edge                              */
extern volatile u32 g_hold_keys;        /* 0->1 edges seen                                    */
extern volatile u32 g_hold_releases;    /* 1->0 edges seen                                    */
extern volatile u32 g_hold_hits;        /* holds that reached the threshold                   */
extern volatile u32 g_hold_switches;    /* successful slot changes                            */
extern volatile u32 g_hold_swfail;      /* a slot change that could not be set                */
extern volatile u32 g_hold_nocycle;     /* a hit with fewer than two slots                    */
extern volatile u32 g_hold_frames;      /* relay entries the FSM has seen                     */
extern volatile u32 g_hold_maxhold;     /* longest hold seen, ms                              */
extern volatile u8  g_hold_telleft;     /* countdown to the periodic telemetry publish        */
extern volatile u8  g_tel_dirty;        /* 1 = publish the block on this entry                */

#endif /* HOLD74_H */
