/* ui_queue.h -- navv12: run a job in the camera's UI task (upstream native.c's ui_call/ui_wait).
 *
 * WHY THIS EXISTS
 *   navv11 calls the camera's level-2 commit dispatcher (0x04270043) directly from the swap-hook
 *   context -- the card-mount callback's frames, i.e. whichever task the loader runs.  Upstream NOVA
 *   never does that: nm_set() queues a job into the camera's OWN UI task and lets the firmware call
 *   its own dispatcher from the context its own key handler uses (native.c:97 ui_call() ->
 *   nv_ui_recv() at the UI task's msg_recv site).  The GX9 UI task's recv site is 0x03F6D5B4
 *   (`bl 0x0421AE16`, bytes ad f2 2f fc) in the loop at 0x03F6D59C; the queue is mailbox 0xC1.
 *
 * WHAT IS PROVEN AND WHAT IS NOT (read before enabling UIQ=1)
 *   * the site bytes, the BL target (0x0421AE16), the -1/-2 return contract at 0x03F6D5B8, the
 *     message id 0xC1 (0x03F6D5AE), the 20-byte buffer (sp, memset 0x14), the idle tick the loop
 *     synthesises on a timeout (0x03F6D638 = {0xC1,0xE8,0xE8003,0,0}) and msg_send's block layout
 *     are all re-derived from out/gx9_dec/03_program.bin (reports/property-channel-2026-12-09.md).
 *   * the relay slot 0x04758020 is all-FF in the program image and in the runtime dump, 4-byte
 *     aligned, and no literal in the image points into it.
 *   * NOT proven on hardware: that a job queued from the swap-hook context really runs while the
 *     payload is polling (it should: the UI task is a different task and dly_tsk() yields), and
 *     that a job's p_call(0x04270043) is harmless from the UI task's stack.  UIQ defaults to 0
 *     (navv11's direct call); UIHOOK defaults to 0 (nothing installed, no wake sent).
 *
 * THE DEADLOCK THIS FILE EXISTS TO PREVENT
 *   The UI task is normally BLOCKED inside msg_recv(0xC1, sp, -1).  Patching the site changes only
 *   the NEXT call; it does not make the blocked one return.  So a wake tick -- exactly the message
 *   the firmware itself synthesises on a receive timeout -- must be posted after the hook and after
 *   EVERY enqueue, or the first job waits for a real message that may never come.
 *
 * CONTEXT RULES (same as upstream)
 *   * ui_call() may run in any task context (the enqueue is IRQ-locked); ui_wake() is called
 *     outside the lock because msg_send() allocates a pool block (upstream's native.c:130 note).
 *   * a job must not block and must not do file IO: it runs in the UI task, whose stack belongs to
 *     the camera.  p0_job/p9_job keep the log in the RAM ring and the caller writes the file after
 *     the wait.
 *   * ui_wait() is called by the producer, never by a job (a job that waited for the UI task would
 *     deadlock: -2, the same guard upstream implements with its stack-pointer test).
 */
#ifndef UI_QUEUE_H
#define UI_QUEUE_H

#include "plat_gx9.h"

#define UIQ_LEN 8u

/* the UI task's receive site and the dispatch table entry it must still hold (Thumb BL) */
#define UI_RECV_SITE   0x03F6D5B4u
#define UI_RECV_ORIG   0xFC2FF2ADu        /* ad f2 2f fc = bl 0x0421AE16                */
#define UI_RELAY_ADDR  0x04758020u         /* 12 B of all-FF program padding             */
#define UI_MSG_RECV    0x0421AE16u
#define UI_MSG_SEND    0x0421ACF4u
#define UI_MAILBOX     0x000000C1u
/* The idle tick, byte for byte as 0x03F6D638 synthesises it.  NOTE the third word: the literal
 * the firmware loads (0x03F6D70C) is 0x000E8004, while the *dispatch compare* at 0x03F6D5C2 tests
 * for 0x000E8003 (sub.w #0xE8000 ; subs #3).  They are two different words; sending 0xE8003 would
 * take the 0x03F6D5E4 shortcut, which the timeout path itself never takes (0x03F6D64A branches to
 * 0x03F6D5CA).  We copy the block the firmware really synthesises -> 0xE8004 (README "the 3 vs 4"). */
#define UI_TICK_W0     0x000000C1u
#define UI_TICK_W1     0x000000E8u
#define UI_TICK_W2     0x000E8004u

/* ui_install()/ui_release() verdicts: 0 = ok, 0x5x = refused (the site was NOT left patched). */
#define UI_OK           0u
#define UI_WHY_SITE     0x51u              /* the recv site is not `ad f2 2f fc`           */
#define UI_WHY_BL       0x52u              /* the BL from the site to the relay did not fit */
#define UI_WHY_RELAY    0x53u              /* the relay did not read back                   */
#define UI_WHY_WRITE    0x54u              /* the patched site did not read back            */
#define UI_WHY_NOTOURS  0x55u              /* release: the site is not our patched word     */
#define UI_WHY_READBK   0x56u              /* release: the restore did not read back        */

/* CFG: UIHOOK= (install the recv hook), UIQ= (L2 commits go through the queue), UITEST= (one
 * no-op job).  All three default to 0; with all three 0 not one byte is read at the site, no wake
 * is ever sent, no log field is added, and the flight is navv11 (test_navv12_equiv.py). */
void ui_config(u32 hook, u32 queue, u32 test);
void ui_set_effective_q(u32 on);
u32  ui_effective_q(void);

/* entry(): install the hook when UIHOOK=1 (0 = ok, or a UI_WHY_* value; UIHOOK=0 returns 0 and
 * touches nothing).  Posts the first wake tick on success.  Never fatal to the caller. */
u32  ui_install(void);
/* release paths: restore the 4 original bytes through the SMP publish gate, read back, and cancel
 * any job still queued (so a producer cannot wait for a task that is gone).  The relay is left in
 * place on purpose (never wipe bytes another core may be executing -- the P0-1 rule). */
void ui_release(void);

int  ui_hook_active(void);              /* 1 = the site holds our BL                          */
u32  ui_install_rc(void);
u32  ui_release_rc(void);
u32  ui_wakes(void);                    /* msg_send idle ticks posted                         */
u32  ui_recv_calls(void);               /* nv_ui_recv() entries (log uirecv=)                 */
u32  ui_jobs_run(void);                 /* jobs executed (log uijobs=)                        */
u32  ui_waits(void);
u32  ui_timeouts(void);                 /* ui_wait() timeouts (log uiwo=)                     */

/* navv19: the exact BL word this image writes at UI_RECV_SITE.  idgate.c's check 6 accepts the
 * site's original OR this word; ui_install() adopts its own stale BL (power-cut leftover) instead
 * of refusing it, and release restores the analysed original.  Pure arithmetic, no memory access. */
u32  ui_recv_patch(void);
/* navv22 (UNINSTALL=1): put UI_RECV_ORIG back if the site holds this build's BL.  1 = original now
 * (already-original included); 0 = foreign word, untouched.  The relay is not wiped (P0-1). */
u32  ui_restore_leftover(void);

/* producer: enqueue fn(a0..a3) with interrupts locked, then post one wake tick.  Returns the
 * ticket (1..0x7FFFFFFF), -1 when the hook is not installed, -2 when the queue is full. */
int  ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3);
/* producer: 0 = done (*ret = the job's return), -1 = timeout, -2 = called from inside the UI task
 * (would deadlock), -3 = the ticket is not in the queue (already consumed and overwritten). */
int  ui_wait(int ticket, u32 timeout_ms, u32 *ret);

/* the UI task's replacement for msg_recv(0x0421AE16): run queued jobs, call the firmware's recv
 * with the SAME arguments and return its SAME value (no slicing: tmo=-1 stays -1), run jobs again. */
__attribute__((used, noinline)) int nv_ui_recv(int mbx, void *buf, int tmo);
/* consumer: run every queued job, oldest first (FIFO; the tail is only advanced here). */
void ui_run_jobs(void);
/* post the camera's own idle-tick message (0x03F6D638's 20 bytes) to the UI task's mailbox. */
void ui_wake(void);

/* UITEST=1: enqueue one no-op job and wait 300 ms.  ui_test_rc(): 0 = not run, 1 = the job ran
 * and returned its token, 2 = timeout/refused.  ui_test_self(): 1 = the job saw itself on the UI
 * task's stack (the only context nv_ui_recv runs in), the positive control the card log prints. */
void ui_selftest(void);
u32  ui_test_rc(void);
u32  ui_test_self(void);
int  ui_noop_job(u32 a0, u32 a1, u32 a2, u32 a3);   /* marks a0; returns 0x5E1F              */
u32  ui_noop_runs(void);
u32  ui_noop_self(void);       /* the no-op job's own stack-identity verdict */

/* test surface: the queue itself (the suites drive it and inject a simulated interrupt).  These
 * are exported, not hidden, so a test can enqueue from "another task" while the consumer runs. */
typedef struct { u32 fn, a[4]; volatile u32 seq, done, ret; } ui_job;
extern ui_job uiq[UIQ_LEN];
extern volatile u32 ui_head, ui_tail, ui_seq;
extern volatile u32 ui_active, ui_in_recv, ui_recv_sp;
extern volatile u32 ui_marks[8];
extern volatile u32 ui_marks_n;

#endif /* UI_QUEUE_H */
