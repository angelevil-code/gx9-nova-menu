/* smp_sync.h -- navv7 improvement 1: every write of instruction bytes goes through ONE door.
 *
 * THE PROBLEM (documented in README.md 1 and in reports/hook-safety-2026-12-09.md G2.12/G4.9)
 *   The firmware helper 0x043269A0 (gx9.h icache_invalidate_all) is LOCAL: ICIALLU only orders the
 *   calling core's instruction cache.  The GX9 is a Cortex-A7 SMP part, and the tasks we patch (the
 *   GUI swap funnel, the key-record publisher, the visibility applier) are not pinned to the core
 *   that runs this payload.  A core that still holds an old instruction -- or a half-updated pair --
 *   can execute it after our write.  navv7 therefore follows the ARMv7-A Inner-Shareable recipe
 *   (DCCMVAC + DSB + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL + DSB + ISB), the same sequence the
 *   third-party DC-GX9 v1.5 (fw 0x0151) report uses, and wraps "write the bytes + publish them" in
 *   IRQ_LOCK/IRQ_RESTORE so no interrupt handler can observe a half-written site.
 *
 * WHAT A CALLER MAY ASSUME
 *   gx9_code_write(addr, bytes, len):
 *       * the stores happen with interrupts disabled (irq_lock ... irq_restore);
 *       * the written range is D-cache cleaned to PoC and the I-cache/branch predictor are
 *         invalidated on EVERY core (SMPSYNC=1, the default);
 *       * with SMPSYNC=0 it falls back to the pre-navv7 path (dcache_clean + icache_invalidate_all),
 *         which is local only -- the escape hatch described in README.md;
 *       * it performs NO read-back; the caller does that (every site in this payload reads back and
 *         treats a mismatch as a refusal, PAYLOAD-RULES 5).
 *
 *   gx9_code_sync(addr, len) is the same broadcast without a write (used to re-publish bytes that
 *   were written by a replay path, and by the tests to prove the sequence runs).
 *
 *   The counters are what the card log prints:
 *       smpsync=  gx9_icache_sync_smp calls (every one also bumped the lock pair)
 *       smplock=  irq_lock/irq_restore pairs taken around a code write/sync
 *       smplocal= calls that took the SMPSYNC=0 local-only fallback
 *   A flight that patches code with smpsync=0 did NOT publish its writes beyond the caller's core.
 */
#ifndef SMP_SYNC_H
#define SMP_SYNC_H

#include "plat_gx9.h"

/* smp_sync.S (ARM mode; the address stays EVEN, like the two firmware cache routines gx9.h casts) */
extern void gx9_icache_sync_smp(u32 addr, u32 bytes);
extern u32  gx9_actlr_read(void);            /* ACTLR; Cortex-A7 bit 6 = SMP */

/* CFG SMPSYNC=0 selects the old local-only path; default 1.  Call once, before the first write. */
void gx9_smp_config(u32 on);
u32  gx9_smp_on(void);

/* ACTLR as read at entry (Cortex-A7: bit 6 = SMP).  Logged as actlr=/smpbit=; see README.md. */
u32 gx9_smp_actlr(void);

/* Write instruction bytes at `addr` and publish them to every core (IRQ-locked). */
void gx9_code_write(u32 addr, const u8 *bytes, u32 len);

/* Same, for word-aligned code written as 32-bit stores: a single aligned store is single-copy
 * atomic on ARMv7, so even a core that executes the word while we write it sees old or new, never
 * a byte-torn instruction.  Used for the 8-byte MUTEKEY=2 thunk. */
void gx9_code_write_words(u32 addr, const u32 *words, u32 nwords);

/* Publish bytes that are already in memory (no store).  IRQ-locked, same broadcast. */
void gx9_code_sync(u32 addr, u32 len);

/* log evidence (0 when the payload never wrote code -- e.g. HOOK=0) */
u32 gx9_sync_calls(void);
u32 gx9_sync_locks(void);
u32 gx9_sync_local(void);

#endif /* SMP_SYNC_H */
