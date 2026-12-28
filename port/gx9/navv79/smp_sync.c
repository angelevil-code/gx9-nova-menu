/* smp_sync.c -- navv7: the one door every instruction-byte write goes through.
 *
 * Contract, evidence and the fallback: smp_sync.h.  This file is freestanding: no libc, no firmware
 * call except the three resolved ones (irq_lock / irq_restore / the local cache pair used only when
 * SMPSYNC=0), and no data of its own outside these counters.
 *
 * WHY IRQ_LOCK IS HERE AND NOT IN THE CALLERS
 *   Every write site in the payload is four bytes.  A Thumb-2 instruction pair that is half old and
 *   half new is not a valid instruction stream; an interrupt that lands between the two stores and
 *   executes the site would fetch garbage.  irq_lock() (0x04326468: mrs r3,apsr / cpsid i /
 *   mrc MPIDR / per-CPU nesting counter / mov r0,r3 / bx lr) disables IRQs on this core, and
 *   irq_restore(state) (0x041B1C30: ... / msr cpsr_c,r0 / bx lr) puts CPSR back.  Both are ARM-mode
 *   entries; gx9.h exposes them as pointers with an even address, which is what makes `blx` select
 *   ARM state.
 *
 *   Keeping the lock across the broadcast matters too: ICIALLUIS/BPIALLIS are only "one event" if
 *   no interrupt handler on this core runs (with its own I-cache view) inside the window.
 */
#include "smp_sync.h"

/* The ARM-mode routines live in smp_sync.S; these Thumb trampolines tail-branch to them (see the
 * comment block there).  Declaring the trampolines -- not the ARM symbols -- keeps every call site a
 * plain Thumb `bl`, and keeps the even-address rule in ONE file instead of at every caller. */
extern void gx9_smp_sync_call(u32 addr, u32 bytes);
extern u32  gx9_smp_actlr_call(void);

static u32 g_sync_on = 1u;      /* CFG SMPSYNC, default 1 */
static u32 g_calls;             /* broadcast syncs performed                       */
static u32 g_locks;             /* irq_lock/irq_restore pairs taken               */
static u32 g_local;             /* SMPSYNC=0 fallbacks (old local-only path)      */

void gx9_smp_config(u32 on) { g_sync_on = on ? 1u : 0u; }
u32  gx9_smp_on(void) { return g_sync_on; }

/* One publish step, called with IRQs already disabled.  Returns 0 for the broadcast path and 1 for
 * the SMPSYNC=0 fallback, so the counters say what really happened. */
static u32 publish(u32 addr, u32 len)
{
    if (g_sync_on) {
        g_calls++;
        gx9_smp_sync_call(addr, len);
        /* The firmware's own local invalidate is kept AFTER the broadcast: it is the LOCAL half of
         * the same operation (harmless when the broadcast is implemented, and the only invalidate
         * at all on a core where ICIALLUIS degrades to local).  It is also the fault-injection
         * point navv4's protected H5 suite hooks between a store and its read-back, so keeping it
         * keeps that gate meaningful instead of silently disabling a P0 test. */
        icache_invalidate_all();
        return 0u;
    }
    g_local++;
    dcache_clean((void *)addr, len);
    icache_invalidate_all();
    return 1u;
}

void gx9_code_write(u32 addr, const u8 *bytes, u32 len)
{
    u32 i, state;
    state = irq_lock();
    g_locks++;
    for (i = 0; i < len; i++) p_poke8(addr + i, bytes[i]);
    (void)publish(addr, len);
    irq_restore(state);
}

void gx9_code_write_words(u32 addr, const u32 *words, u32 nwords)
{
    u32 i, state;
    state = irq_lock();
    g_locks++;
    for (i = 0; i < nwords; i++) p_poke32(addr + i * 4u, words[i]);
    (void)publish(addr, nwords * 4u);
    irq_restore(state);
}

void gx9_code_sync(u32 addr, u32 len)
{
    u32 state = irq_lock();
    g_locks++;
    (void)publish(addr, len);
    irq_restore(state);
}

u32 gx9_sync_calls(void) { return g_calls; }
u32 gx9_sync_locks(void) { return g_locks; }
u32 gx9_sync_local(void) { return g_local; }

/* The ACTLR word is read once per flight (entry()) and logged; see README.md "detection".
 * Returning it through a function that lives next to the sync code keeps the one ARM-mode file
 * authoritative for every CP15 access this payload makes. */
u32 gx9_smp_actlr(void) { return gx9_smp_actlr_call(); }
