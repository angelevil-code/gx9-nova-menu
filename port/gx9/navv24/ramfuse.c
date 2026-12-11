/* ramfuse.c -- navv24: the RAM-only crash fuse (see ramfuse.h for the contract and the evidence).
 *
 * NO CARD I/O.  This file must never grow a p_file_* / fs_* / fopen call: the whole point of
 * navv24 is that the crash counter is not on the FAT filesystem that cannot atomically update a
 * small file.  check_navv24.py enforces this on the source AND on the linked disassembly.
 *
 * Only three things are called from here:
 *   - volatile 32-bit loads/stores on 0x03E9F100
 *   - plat_flush() = dcache_clean(addr, len), the project's one data-publish routine
 *     (plat_gx9.h; the firmware's ARM-mode 0x0432688C)
 *   - nothing else
 */
#include "ramfuse.h"

static u32 g_ls;        /* 0x03E9F100 when bound; 0 = inert (this flight will not touch RAM) */
static u32 g_fail;      /* fail_count the gate left in RAM (attempt number: 1..LIMIT)       */
static u32 g_kept;      /* 1 = boot_ok was MAGIC when the gate read it                      */

u32 ramfuse_bind(u32 status_addr)
{
    if (status_addr != RAMFUSE_LS_ADDR) {
        g_ls = 0u;
        return 0u;
    }
    g_ls = RAMFUSE_LS_ADDR;
    return 1u;
}

u32 ramfuse_active(void) { return (g_ls == RAMFUSE_LS_ADDR) ? 1u : 0u; }

static u32 rf_rd(u32 off) { return *(volatile const u32 *)(g_ls + off); }
static void rf_wr(u32 off, u32 v) { *(volatile u32 *)(g_ls + off) = v; }

/* Publish the two user words.  dcache_clean over the whole 32-byte block (one or two lines, and
 * cleaning already-clean lines is a no-op) so a dirty line cannot be the only copy. */
static void rf_publish(void)
{
    plat_flush((void *)RAMFUSE_LS_ADDR, RAMFUSE_LS_LEN);
}

void ramfuse_peek(void)
{
    u32 fail, ok;

    g_fail = 0u;
    g_kept = 0u;
    if (g_ls != RAMFUSE_LS_ADDR) return;
    fail = rf_rd(RAMFUSE_FAIL_OFF);
    ok = rf_rd(RAMFUSE_OK_OFF);
    if (fail > 0xFFu) fail = 0xFFu;
    g_fail = fail;
    g_kept = (ok == RAMFUSE_BOOT_OK) ? 1u : 0u;
}

u32 ramfuse_gate(void)
{
    u32 fail, ok;

    g_fail = 0u;
    g_kept = 0u;
    if (g_ls != RAMFUSE_LS_ADDR) return RAMFUSE_BADADDR;

    fail = rf_rd(RAMFUSE_FAIL_OFF);
    ok = rf_rd(RAMFUSE_OK_OFF);
    g_kept = (ok == RAMFUSE_BOOT_OK) ? 1u : 0u;

    /* A wild RAM value (uninitialised word, a foreign writer) is treated as "many failures": this
     * is fail-closed, and it costs one battery pull to clear -- the same recovery the fuse is
     * about.  The cap keeps `fail=` readable and cannot overflow the increment below. */
    if (fail > 0xFFu) fail = 0xFFu;

    /* THE REFUSAL: check the counter BEFORE the increment, so the sequence is
     *   attempt 1 (fail 0 -> 1) runs, attempt 2 (fail 1 -> 2) runs, attempt 3 (fail 2) REFUSED.
     * That is "two crashes, the THIRD insertion installs nothing" -- one more chance than Luminol,
     * deliberately, because a refused payload costs a battery pull too. */
    if (fail >= RAMFUSE_LIMIT) {
        g_fail = fail;                       /* untouched: the refusal is stable across re-mounts */
        return RAMFUSE_REFUSE;
    }

    if (ok == RAMFUSE_BOOT_OK) {
        fail = 0u;                           /* the previous flight reached the success marker:
                                              * this is the first attempt of a fresh cycle     */
    }
    fail++;                                  /* and THIS attempt is claimed either way          */

    /* Claim the slot: boot_ok=0 now, and fail_count=the attempt number.  A crash anywhere above
     * install() leaves exactly this state, which is what the NEXT gate reads. */
    rf_wr(RAMFUSE_OK_OFF, 0u);
    rf_wr(RAMFUSE_FAIL_OFF, fail);
    g_fail = fail;
    rf_publish();
    return RAMFUSE_GO;
}

void ramfuse_mark_success(void)
{
    if (g_ls != RAMFUSE_LS_ADDR) return;
    rf_wr(RAMFUSE_OK_OFF, RAMFUSE_BOOT_OK);
    rf_wr(RAMFUSE_FAIL_OFF, 0u);
    rf_publish();
}

u32 ramfuse_fail(void) { return g_fail; }
u32 ramfuse_kept(void) { return g_kept; }

const char *ramfuse_paused_msg(void)
{
    /* EXACTLY the sentence the card carries.  The RAMFUSE limit is a compile-time 2, so it is not
     * parameterised; an operator who sees fail=3+ (a wild word) still reads "2 crashes" and pulls
     * the battery, which is the correct action. */
    return "NOVA paused: 2 crashes. Pull battery to reset.";
}
