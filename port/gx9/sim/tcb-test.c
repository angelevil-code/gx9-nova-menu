/* tcb-test.c -- host verification of patch 33 (GX9 task-control-block geometry and the
 * task_alive()/uh_journal_alive() aliveness tests).
 *
 * Everything here is real code from the tree (gen-host-probes.py copies it verbatim):
 *
 *   TCB_BASE/TCB_MAX/TCB_STRIDE/TCB_TASK     src/unhook.h
 *   TCB_OF(id) = TCB_BASE + (id-1)*0x144      src/unhook.h
 *   task_alive()                             src/fw.c   (the TCB test fw.c uses)
 *   uh_journal_alive()                       src/unhook.h (the journal's TCB test)
 *
 * The kernel's acre_tsk stores the array base in DAT_03FC2BE4 and its one-past-the-end pointer in
 * DAT_03FC2BF0 (= base + 237*0x144).  This probe maps the pool at its camera address
 * (0x061F0000.., VirtualAlloc), writes TCBs the way the kernel writes them ('THRD' at +0, the task
 * entry at +0xD8) and asks the two real predicates what they think.  Inputs: legal, out of range,
 * wrong magic, wrong task word, foreign base.  Only fail-closed answers pass.
 *
 * usage: tcb-test [--gate-selftest]     exit 0 = every check passed.
 */
#include "hostprobe.h"
#include "tcb_gen.h"

/* task_alive() compares TCB+0xD8 with these two symbols: give it real, distinct addresses. */
static void nova_task(u32 exinf) { (void)exinf; }
static void nova_inert_task(u32 exinf) { (void)exinf; }

/* compile-time proof of the pool/tail self-consistency (DAT_03FC2BE4 / DAT_03FC2BF0). */
_Static_assert(TCB_BASE == 0x061fdc00u, "GX9 TCB array base");
_Static_assert(TCB_MAX == 237u, "GX9 TCB slots 1..237");
_Static_assert(TCB_STRIDE == 0x144u, "kernel TCB stride");
_Static_assert(TCB_BASE + TCB_MAX * TCB_STRIDE == 0x062107f4u, "base + 237*0x144 == the kernel's end pointer");
_Static_assert(TCB_TASK == 0xd8u, "task entry word offset");
_Static_assert(TCB_BASE + (TCB_MAX - 1u) * TCB_STRIDE + TCB_STRIDE == 0x062107f4u, "the last slot ends exactly at the end pointer");

static volatile u32 *tcb_at(unsigned int id) { return (volatile u32 *)TCB_OF(id); }

static void mk_tcb(unsigned int id, u32 magic, u32 taskw)
{
    volatile u32 *t = tcb_at(id);
    for (unsigned int i = 0; i < TCB_STRIDE / 4; i++) t[i] = 0;
    t[0] = magic;
    t[TCB_TASK / 4] = taskw;
}

/* a journal header in host memory; only the fields the predicate reads are set */
static unsigned char JB[0x200];
static volatile nj_hdr *jrun(unsigned int tcb, u32 task_fn)
{
    volatile nj_hdr *j = (volatile nj_hdr *)JB;
    memset(JB, 0, sizeof JB);
    j->tcb = tcb; j->task_fn = task_fn;
    return j;
}

int main(int argc, char **argv)
{
    int gate = gate_requested(argc, argv);

    printf("tcb-test: patch 33 (GX9 TCB pool 0x061fdc00 / 237 slots / stride 0x144 / task word +0xD8)\n");
    if (!map_pages(TCB_BASE, 0x30000u)) {
        printf("tcb-test: FAILED (cannot map the TCB pool at its camera address)\n");
        return gate_finish(gate);
    }
    printf("    pool mapped at %#x .. %#x (+%#x)\n", TCB_BASE, TCB_BASE + 0x30000u, 0x30000u);

    /* ------------------------------------------------------------- geometry */
    check(TCB_BASE == 0x061fdc00u, "TCB_BASE = %#010x (DAT_03FC2BE4, the acre_tsk array base)", TCB_BASE);
    check(TCB_MAX == 237u, "TCB_MAX = %u (ids 1..237)", (unsigned)TCB_MAX);
    check(TCB_STRIDE == 0x144u, "TCB_STRIDE = %#x", TCB_STRIDE);
    check(TCB_MAGIC == 0x54485244u, "TCB_MAGIC = 'THRD' (%#010x)", TCB_MAGIC);
    check(TCB_TASK == 0xd8u, "TCB_TASK = %#x (acre_tsk copies TSK.task there)", TCB_TASK);

    /* the end pointer: arithmetic vs the address the kernel actually holds */
    {
        unsigned int tail = TCB_BASE + TCB_MAX * TCB_STRIDE;
        check(tail == 0x062107f4u, "TCB_BASE + TCB_MAX*TCB_STRIDE = %#010x (DAT_03FC2BF0)", tail);
        size_t n = 0;
        unsigned char *src = read_file("build/gx9/tree/src/unhook.h", &n);
        check(src && strstr((char *)src, "0x062107F4"), "src/unhook.h documents the same end pointer 0x062107F4");
        free(src);
    }

    /* --------------------- acre_tsk block arithmetic, all 237 elements */
    {
        int stride_ok = 1, align_ok = 1, inwin_ok = 1, grow_ok = 1;
        unsigned int prev = TCB_OF(1u);
        for (unsigned int id = 1; id <= TCB_MAX; id++) {
            unsigned int a = TCB_OF(id);
            if (a + TCB_STRIDE != TCB_OF(id + 1u)) grow_ok = 0;
            if (a & 3u) align_ok = 0;
            if (id > 1 && a != prev + TCB_STRIDE) stride_ok = 0;
            if (a < TCB_BASE || a + TCB_STRIDE > TCB_BASE + TCB_MAX * TCB_STRIDE) inwin_ok = 0;
            prev = a;
        }
        check(TCB_OF(1u) == TCB_BASE, "TCB_OF(1) == the array base (%#010x): acre_tsk's first block", TCB_OF(1u));
        check(grow_ok, "TCB_OF(id+1) - TCB_OF(id) == 0x144 for all 237 elements");
        check(stride_ok && align_ok, "every TCB is 4-aligned and lands on a stride boundary");
        check(inwin_ok, "every TCB lies inside [base, base+237*0x144)");
        check(TCB_OF(TCB_MAX) + TCB_STRIDE == 0x062107f4u, "the last block (id 237) ends at the end pointer");
        check(TCB_OF(TCB_MAX + 1u) >= 0x062107f4u, "id 238 is outside the pool (the kernel's end pointer is one-past)");
        check(TCB_OF(0u) == TCB_BASE - TCB_STRIDE, "TCB_OF(0) underflows to base-0x144: task_alive's (id-1) must reject 0 first");
    }

    /* the pool at 0x061fdc00 really reads 'THRD' in the recorded RAM readback */
    {
        size_t n = 0;
        unsigned char *b = read_file("out/ram_snap/cand_readback.txt", &n);
        unsigned int v = 0;
        int found = 0;
        if (b) {
            char *p = strstr((char *)b, "0x061fdc00");
            if (p && (p = strchr(p, '='))) { v = (unsigned int)strtoul(p + 1, 0, 0); found = 1; }
        }
        check(found && v == TCB_MAGIC, "recorded readback out/ram_snap/cand_readback.txt: 0x061fdc00 = %#010x ('THRD')", v);
        free(b);
    }

    /* --------------------------------------------- the real task_alive() predicate */
    S.magic = MAGIC;
    S.task_id = 7;
    mk_tcb(7, TCB_MAGIC, (u32)nova_task);
    check(task_alive() == 1, "task_alive: legal TCB (id 7, 'THRD', +0xD8 = nova_task) -> 1");
    mk_tcb(7, TCB_MAGIC, (u32)nova_inert_task);
    check(task_alive() == 1, "task_alive: +0xD8 = nova_inert_task is also ours -> 1");
    mk_tcb(7, 0x12345678u, (u32)nova_task);
    check_reject(task_alive() == 0, "task_alive: wrong magic at TCB+0 -> 0");
    mk_tcb(7, TCB_MAGIC, 0xdeadbeefu);
    check_reject(task_alive() == 0, "task_alive: TCB+0xD8 is a foreign task -> 0");
    mk_tcb(7, TCB_MAGIC, (u32)nova_task);
    S.task_id = 238;
    check_reject(task_alive() == 0, "task_alive: id 238 (out of range) -> 0");
    S.task_id = 0;
    check_reject(task_alive() == 0, "task_alive: id 0 (unsigned wrap) -> 0");
    S.task_id = 7; S.magic = 0;
    check_reject(task_alive() == 0, "task_alive: S.magic unknown (the payload was not set up) -> 0");
    S.magic = MAGIC;
    /* id 237 is legal and must not read past the pool */
    S.task_id = 237; mk_tcb(237, TCB_MAGIC, (u32)nova_task);
    check(task_alive() == 1, "task_alive: the last legal id (237) -> 1");
    S.task_id = 7;

    /* --------------------------------------- the real uh_journal_alive() predicate */
    check(uh_journal_alive(jrun(TCB_OF(7u), (u32)nova_task)) == 1, "uh_journal_alive: journal tcb = TCB_OF(7), task_fn = nova_task -> 1");
    mk_tcb(7, TCB_MAGIC, (u32)nova_task);
    check(uh_journal_alive(jrun(TCB_OF(7u), (u32)nova_task)) == 1, "uh_journal_alive: (re-checked after the TCB was rewritten) -> 1");
    check(uh_journal_alive(jrun(TCB_OF(TCB_MAX), (u32)nova_task)) == 1, "uh_journal_alive: the last slot (237) -> 1");
    check_reject(uh_journal_alive(jrun(TCB_BASE + TCB_MAX * TCB_STRIDE, (u32)nova_task)) == 0,
                 "uh_journal_alive: tcb == the end pointer (one past) -> 0");
    check_reject(uh_journal_alive(jrun(0x01d004b4u, (u32)nova_task)) == 0,
                 "uh_journal_alive: the GX80 TCB base 0x01D004B4 is not a GX9 TCB -> 0 (no deref)");
    check_reject(uh_journal_alive(jrun(TCB_BASE + 0x144u / 2u, (u32)nova_task)) == 0,
                 "uh_journal_alive: half-stride offset -> 0");
    check_reject(uh_journal_alive(jrun(TCB_OF(7u), 0u)) == 0, "uh_journal_alive: task_fn == 0 -> 0");
    check_reject(uh_journal_alive(jrun(TCB_OF(7u), 0xcafef00du)) == 0, "uh_journal_alive: task_fn != TCB+0xD8 -> 0");
    mk_tcb(7, 0x42424242u, (u32)nova_task);
    check_reject(uh_journal_alive(jrun(TCB_OF(7u), (u32)nova_task)) == 0, "uh_journal_alive: wrong magic at TCB+0 -> 0");
    mk_tcb(7, TCB_MAGIC, 0u);
    check_reject(uh_journal_alive(jrun(TCB_OF(7u), 0u)) == 0, "uh_journal_alive: TCB+0xD8 == 0 and task_fn == 0 -> 0");

    /* two predicates answer the same question the same way (they share the TCB geometry) */
    {
        int agree = 1;
        u32 ids[3] = { 1u, 7u, 237u };
        for (int i = 0; i < 3; i++) {
            mk_tcb(ids[i], TCB_MAGIC, (u32)nova_task);
            S.magic = MAGIC; S.task_id = ids[i];
            int a = task_alive();
            int b = uh_journal_alive(jrun(TCB_OF(ids[i]), (u32)nova_task));
            if (a != 1 || b != 1) agree = 0;
        }
        check(agree, "task_alive() and uh_journal_alive() agree on 3 legal TCBs (ids 1, 7, 237)");
    }

    summary("tcb-test");
    return gate_finish(gate);
}
