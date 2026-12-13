/* ui_queue.c -- navv12: the camera UI task's job queue (see ui_queue.h for the contract).
 *
 * Shape: upstream NOVA repo/developer/src/native.c C.  Fixed 8-slot ring, one runner (the UI task),
 * one producer lock (IRQ_LOCK 0x04326468 / IRQ_RESTORE 0x041B1C30), tickets 1..0x7FFFFFFF, and a
 * wake tick after every enqueue because the UI task is blocked in msg_recv(-1).
 *
 * Every write of instruction bytes goes through smp_sync.c's gx9_code_write()/gx9_code_write_words()
 * (IRQ lock + DCCMVAC + ICIALLUIS + BPIALLIS on every core), the same door navv11's other three
 * sites use.  The relay is POSITION INDEPENDENT: its one absolute word is nv_ui_recv|1, filled in
 * from the symbol at run time; nothing else in the 12 bytes depends on where it is copied to.
 */
#include "ui_queue.h"
#include "smp_sync.h"

#define DMB() __asm volatile("dmb ish" ::: "memory")

/* ---- state ------------------------------------------------------------------------------------ */
ui_job uiq[UIQ_LEN];
volatile u32 ui_head, ui_tail;            /* head: producers (IRQ-locked), tail: UI task only      */
volatile u32 ui_seq;
volatile u32 ui_active;                   /* 1 = the site holds our BL                             */
volatile u32 ui_in_recv;                  /* 1 while nv_ui_recv() runs jobs (job-context guard)    */
volatile u32 ui_recv_sp;                  /* the UI task's stack pointer seen in nv_ui_recv()      */
volatile u32 ui_marks[8];
volatile u32 ui_marks_n;

static u32 ui_want_hook;
static u32 ui_qon;
static u32 ui_inst_rc, ui_rel_rc;
static u32 ui_wakes_n, ui_recv_n, ui_jobs_n, ui_waits_n, ui_wo_n;
static u32 ui_orig_w;                     /* the original site word, as read at install             */
static u32 ui_bl_w;                       /* the BL word we installed                              */
static u32 ui_tst_rc, ui_tst_self, ui_tst_done, ui_noop_n, ui_noop_self_v;

/* ---- Thumb-2 BL encoder (same arithmetic as native.c:enc_branch; the 0x04758020 case is the
 * ---- one the tests pin: EA F3 34 F5 = 0xF534F3EA) ------------------------------------------------ */
static int enc_bl(u32 at, u32 to, u8 out[4])
{
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o, s, i1, i2, h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    s = (o >> 24) & 1u;
    i1 = (o >> 23) & 1u;
    i2 = (o >> 22) & 1u;
    h1 = 0xF000u | (s << 10) | ((o >> 12) & 0x3FFu);
    h2 = 0xD000u | (((~i1 ^ s) & 1u) << 13) | (((~i2 ^ s) & 1u) << 11) | ((o >> 1) & 0x7FFu);
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}

/* navv19: the exact BL word THIS image writes at UI_RECV_SITE.  idgate.c's check 6 accepts the
 * site's original OR this word; ui_install() adopts its own stale BL (power-cut leftover) instead
 * of refusing it.  Pure arithmetic, no memory access. */
u32 ui_recv_patch(void)
{
    u8 bl[4];
    if (enc_bl(UI_RECV_SITE, UI_RELAY_ADDR, bl)) return 0u;
    return (u32)bl[0] | ((u32)bl[1] << 8) | ((u32)bl[2] << 16) | ((u32)bl[3] << 24);
}

/* ---- config / evidence ------------------------------------------------------------------------ */
void ui_config(u32 hook, u32 queue, u32 test)
{
    (void)queue; (void)test;
    ui_want_hook = hook ? 1u : 0u;
    ui_qon = 0u;
}
void ui_set_effective_q(u32 on) { ui_qon = on ? 1u : 0u; }
__attribute__((used, retain)) u32 ui_effective_q(void) { return ui_qon; }
__attribute__((used, retain)) int ui_hook_active(void) { return (int)ui_active; }
__attribute__((used, retain)) u32 ui_install_rc(void) { return ui_inst_rc; }
__attribute__((used, retain)) u32 ui_release_rc(void) { return ui_rel_rc; }
__attribute__((used, retain)) u32 ui_wakes(void) { return ui_wakes_n; }
__attribute__((used, retain)) u32 ui_recv_calls(void) { return ui_recv_n; }
__attribute__((used, retain)) u32 ui_jobs_run(void) { return ui_jobs_n; }
__attribute__((used, retain)) u32 ui_waits(void) { return ui_waits_n; }
__attribute__((used, retain)) u32 ui_timeouts(void) { return ui_wo_n; }
__attribute__((used, retain)) u32 ui_test_rc(void) { return ui_tst_rc; }
__attribute__((used, retain)) u32 ui_test_self(void) { return ui_tst_self; }
__attribute__((used, retain)) u32 ui_noop_runs(void) { return ui_noop_n; }
__attribute__((used, retain)) u32 ui_noop_self(void) { return ui_noop_self_v; }

/* ---- the wake tick ---------------------------------------------------------------------------- */
__attribute__((used, retain)) void ui_wake(void)
{
    if (!ui_active) return;
    /* Exactly the block the UI loop synthesises on a receive timeout at 0x03F6D638:
     * {0xC1, 0xE8, 0xE8003, 0, 0} = 20 B.  msg_send's layout (0x0421AD4E) is +0=arg1, +4=arg2,
     * +8=arg4, +0xC=arg5, +0x10=arg3, so this call writes that block byte for byte.
     * Task context only: msg_send allocates a pool-1 block (upstream native.c:130). */
    (void)msg_send(UI_MAILBOX, UI_TICK_W0, UI_TICK_W1, 0u, UI_TICK_W2, 0u, 0u, 10);
    ui_wakes_n++;
}

/* ---- the consumer ----------------------------------------------------------------------------- */
__attribute__((used, retain)) void ui_run_jobs(void)
{
    while (ui_tail != ui_head) {
        ui_job *j;
        u32 r;
        DMB();
        j = &uiq[ui_tail & (UIQ_LEN - 1u)];
        r = p_call(j->fn, j->a[0], j->a[1], j->a[2], j->a[3]);
        j->ret = r;
        DMB();
        j->done = j->seq;
        ui_tail = ui_tail + 1u;
        ui_jobs_n++;
    }
}

__attribute__((used, noinline)) int nv_ui_recv(int mbx, void *buf, int tmo)
{
    u32 sp;
    int r;
    __asm volatile("mov %0, sp" : "=r"(sp));
    ui_recv_sp = sp;
    ui_recv_n++;
    /* Before: jobs that arrived while the loop was busy.  After: jobs that arrived while this task
     * was blocked in the firmware's recv.  The firmware call keeps its exact arguments and its
     * exact return value; there is NO slicing here (the wake tick is what ends a -1 wait). */
    ui_in_recv = 1u;
    ui_run_jobs();
    ui_in_recv = 0u;
    r = msg_recv(mbx, buf, tmo);
    ui_in_recv = 1u;
    ui_run_jobs();
    ui_in_recv = 0u;
    return r;
}

/* ---- the producer ----------------------------------------------------------------------------- */
__attribute__((used, retain)) int ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    u32 irq, s, slot;
    ui_job *j;
    if (!ui_active) return -1;
    irq = irq_lock();
    if (ui_head - ui_tail >= UIQ_LEN) { irq_restore(irq); return -2; }
    s = (ui_seq % 0x7FFFFFFFu) + 1u;          /* tickets 1..0x7FFFFFFF, wraps                     */
    ui_seq = s;
    slot = ui_head & (UIQ_LEN - 1u);
    j = &uiq[slot];
    j->fn = fn; j->a[0] = a0; j->a[1] = a1; j->a[2] = a2; j->a[3] = a3;
    j->seq = s; j->done = 0;
    DMB();
    ui_head = ui_head + 1u;
    irq_restore(irq);
    ui_wake();                                 /* outside the lock: msg_send allocates            */
    return (int)s;
}

__attribute__((used, retain)) int ui_wait(int ticket, u32 timeout_ms, u32 *ret)
{
    u32 t0, i;
    if (ticket <= 0) return -3;
    if (ui_in_recv) return -2;                 /* a job must not wait for the task it runs in     */
    ui_waits_n++;
    t0 = p_ticks();
    for (;;) {
        int found = 0;
        for (i = 0; i < UIQ_LEN; i++) {
            ui_job *j = &uiq[i];
            if (j->seq != (u32)ticket) continue;
            found = 1;
            if (j->done == j->seq) {
                DMB();
                if (ret) *ret = j->ret;
                return 0;
            }
        }
        if (!found) return -3;
        if (p_ticks() - t0 >= timeout_ms) { ui_wo_n++; return -1; }
        dly_tsk(5u);
    }
}

/* ---- install / release ------------------------------------------------------------------------ */
__attribute__((used, retain)) u32 ui_install(void)
{
    static const u8 relay_bytes[8] = { 0xDF, 0xF8, 0x04, 0xC0, 0x60, 0x47, 0x00, 0xBF };
    u32 relay[3], w, i, blw;
    u8 bl[4];
    u8 orig[4];
    ui_inst_rc = UI_OK;
    if (!ui_want_hook) return UI_OK;           /* UIHOOK=0: nothing is read at the site          */
    if (ui_active) return UI_OK;
    /* 0. the word THIS image writes.  Computed before the site read: the three-state gate below
     * needs it (navv19). */
    if (enc_bl(UI_RECV_SITE, UI_RELAY_ADDR, bl)) { ui_inst_rc = UI_WHY_BL; return ui_inst_rc; }
    blw = (u32)bl[0] | ((u32)bl[1] << 8) | ((u32)bl[2] << 16) | ((u32)bl[3] << 24);
    /* 1. the site three ways (navv19): the analysed ORIGINAL -> normal install; OUR OWN BL (a
     * previous flight that did not exit, power cut) -> ADOPT and rewrite the relay with THIS
     * image's handler literal; anything else -> refuse, never write over it.  ui_orig_w is ALWAYS
     * the analysed original, so release restores the firmware's own instruction. */
    w = p_peek32(UI_RECV_SITE);
    if (w != UI_RECV_ORIG && w != blw) { ui_inst_rc = UI_WHY_SITE; return ui_inst_rc; }
    /* 2. build the 12-byte relay and publish it through the SMP gate */
    for (i = 0; i < 8u; i++) ((u8 *)relay)[i] = relay_bytes[i];
    relay[2] = ((u32)(void *)nv_ui_recv) | 1u;
    gx9_code_write_words(UI_RELAY_ADDR, relay, 3u);
    if (p_peek32(UI_RELAY_ADDR) != relay[0] || p_peek32(UI_RELAY_ADDR + 8u) != relay[2]) {
        ui_inst_rc = UI_WHY_RELAY;
        return ui_inst_rc;
    }
    /* 3. the site store through the same gate (on an adopted site this re-writes the same BL) */
    ui_orig_w = UI_RECV_ORIG;
    ui_bl_w = blw;
    ui_active = 1u;
    DMB();
    gx9_code_write(UI_RECV_SITE, bl, 4u);
    if (p_peek32(UI_RECV_SITE) != ui_bl_w) {
        /* fail closed: put the exact original bytes back and report the read-back failure */
        orig[0] = (u8)ui_orig_w; orig[1] = (u8)(ui_orig_w >> 8);
        orig[2] = (u8)(ui_orig_w >> 16); orig[3] = (u8)(ui_orig_w >> 24);
        gx9_code_write(UI_RECV_SITE, orig, 4u);
        ui_active = 0u;
        ui_inst_rc = UI_WHY_WRITE;
        return ui_inst_rc;
    }
    /* 4. the UI task is blocked in msg_recv(0xC1, sp, -1) RIGHT NOW: make it return */
    ui_wake();
    return UI_OK;
}

/* navv22: the UNINSTALL=1 card's half.  The recv site is restored only when it still holds THIS
 * build's BL (ui_recv_patch()); a foreign word is left untouched.  The 12-byte relay is never wiped
 * (P0-1), exactly like ui_release(). */
__attribute__((used, retain)) u32 ui_restore_leftover(void)
{
    u32 cur = p_peek32(UI_RECV_SITE), want = ui_recv_patch();
    u8 orig[4];
    if (cur == UI_RECV_ORIG) return 1u;
    if (!want || cur != want) return 0u;
    orig[0] = (u8)UI_RECV_ORIG; orig[1] = (u8)(UI_RECV_ORIG >> 8);
    orig[2] = (u8)(UI_RECV_ORIG >> 16); orig[3] = (u8)(UI_RECV_ORIG >> 24);
    gx9_code_write(UI_RECV_SITE, orig, 4u);
    if (p_peek32(UI_RECV_SITE) != UI_RECV_ORIG) {
        gx9_code_write(UI_RECV_SITE, orig, 4u);
    }
    ui_active = 0u;
    return (p_peek32(UI_RECV_SITE) == UI_RECV_ORIG) ? 1u : 0u;
}

__attribute__((used, retain)) void ui_release(void)
{
    u8 orig[4];
    if (!ui_active) return;
    ui_rel_rc = UI_OK;
    if (p_peek32(UI_RECV_SITE) != ui_bl_w) {
        ui_rel_rc = UI_WHY_NOTOURS;            /* never write over somebody else's bytes          */
    } else {
        orig[0] = (u8)ui_orig_w; orig[1] = (u8)(ui_orig_w >> 8);
        orig[2] = (u8)(ui_orig_w >> 16); orig[3] = (u8)(ui_orig_w >> 24);
        gx9_code_write(UI_RECV_SITE, orig, 4u);
        if (p_peek32(UI_RECV_SITE) != ui_orig_w) {
            gx9_code_write(UI_RECV_SITE, orig, 4u);   /* one retry, like restore_site()        */
            ui_rel_rc = (p_peek32(UI_RECV_SITE) == ui_orig_w) ? UI_OK : UI_WHY_READBK;
        }
    }
    /* Cancel anything still queued: after the release there is no guarantee the UI task ever
     * reaches the patched call again, and a producer waiting on it must not hang until its timeout.
     * The relay is deliberately NOT wiped (P0-1: a core may still hold it in its I-cache). */
    while (ui_tail != ui_head) {
        ui_job *j = &uiq[ui_tail & (UIQ_LEN - 1u)];
        j->ret = 0xFFFFFFFFu;
        DMB();
        j->done = j->seq;
        ui_tail = ui_tail + 1u;
    }
    ui_active = 0u;
    DMB();
}

/* ---- UITEST ----------------------------------------------------------------------------------- */
__attribute__((used, retain)) int ui_noop_job(u32 a0, u32 a1, u32 a2, u32 a3)
{
    u32 sp, i;
    (void)a1; (void)a2; (void)a3;
    __asm volatile("mov %0, sp" : "=r"(sp));
    i = ui_marks_n & 7u;
    ui_marks[i] = a0;
    ui_marks_n++;
    ui_noop_n++;
    /* Same task as the UI task's recv?  Stack distance is the identity proxy upstream native.c:109
     * itself uses for its deadlock guard (a task id would need a firmware global we have not
     * identified).  ui_in_recv makes it exact: the job only reaches this point through ui_run_jobs()
     * called by nv_ui_recv(). */
    if (ui_in_recv && ui_recv_sp) {
        u32 d = (sp > ui_recv_sp) ? sp - ui_recv_sp : ui_recv_sp - sp;
        if (d < 0x4000u) ui_noop_self_v = 1u;
    }
    return 0x5E1F;
}

__attribute__((used, retain)) void ui_selftest(void)
{
    int tk;
    u32 ret = 0;
    ui_tst_rc = 0;
    if (ui_tst_done) return;
    ui_tst_done = 1;
    if (!ui_active) { ui_tst_rc = 2u; return; }
    tk = ui_call(((u32)(void *)ui_noop_job) | 1u, 0u, 0u, 0u, 0u);
    if (tk <= 0) { ui_tst_rc = 2u; return; }
    if (ui_wait(tk, 300u, &ret) == 0 && ret == 0x5E1Fu) ui_tst_rc = 1u;
    else ui_tst_rc = 2u;
    ui_tst_self = ui_noop_self_v;
}
