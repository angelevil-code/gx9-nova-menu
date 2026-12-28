@ smp_sync.S -- navv7 improvement 1: make a code write visible to EVERY Cortex-A7 core.
@
@ WHY THIS FILE EXISTS
@   The firmware's own helper 0x043269A0 (gx9.h icache_invalidate_all) ends in ICIALLU, a LOCAL
@   instruction-cache invalidate: it only guarantees the core that CALLED it.  The GX9 is a
@   Cortex-A7 SMP part; the key/display tasks may migrate or run on either core.  When we overwrite
@   four bytes of firmware code (the swap funnel, the key-record publisher, the visibility applier)
@   and only the calling core's I-cache is invalidated, the other core can still hold the OLD
@   instruction (or, worse, half of an old/new pair) and execute it.  navv7 therefore does the
@   ARMv7-A Inner-Shareable broadcast sequence after every code write, exactly as the third-party
@   DC-GX9 v1.5 (0x0151) report does:
@
@       clean the written lines to the point of coherency (DCCMVAC)
@       DSB
@       ICIALLUIS  -- broadcast I-cache invalidate, Inner Shareable domain
@       ICIALLU    -- local I-cache invalidate (belt and braces; it is also what the old helper did)
@       BPIALLIS   -- broadcast branch-predictor invalidate
@       BPIALL     -- local branch-predictor invalidate
@       DSB ; ISB  -- make the whole sequence complete before the next instruction is fetched
@
@   The routine is ARM mode on purpose.  The payload is compiled -mthumb, but these are CP15
@   operations with an ARM-state encoding; a .arm section keeps clang's integrated assembler honest
@   and makes the bytes easy to audit.  It is entered with `blx` from Thumb (the caller keeps the
@   address EVEN -- bit0 = 0 selects ARM state), returns with `bx lr`, and only clobbers r0-r3,
@   which are caller-saved under AAPCS.
@
@ ENCODINGS (checked with llvm-objdump --triple=armv7a-none-eabi; check_navv7.py re-derives every
@ one of them from the linked image):
@   e3c0201f  bic  r2, r0, #31          r2 = the first 32-byte line at or below addr
@   e0801001  add  r1, r0, r1           r1 = addr + len
@   e281101f  add  r1, r1, #31
@   e3c1101f  bic  r1, r1, #31          r1 = the first line at or above addr+len
@   f57ff04f  dsb  sy                   ARMv7 DSB, full system
@   e1520001  cmp  r2, r1
@   2a000002  bhs  <done>
@   ee072f3a  mcr  p15, 0, r2, c7, c10, 1   DCCMVAC  (clean D-cache line by MVA to PoC)
@   e2822020  add  r2, r2, #32
@   eafffffa  b    <loop>
@   f57ff04f  dsb  sy
@   e3b00000  movs r0, #0
@   ee070f11  mcr  p15, 0, r0, c7, c1, 0    ICIALLUIS (broadcast I-cache invalidate, Inner Shareable)
@   ee070f15  mcr  p15, 0, r0, c7, c5, 0    ICIALLU   (local I-cache invalidate)
@   ee070fd1  mcr  p15, 0, r0, c7, c1, 6    BPIALLIS  (broadcast branch-predictor invalidate)
@   ee070fd5  mcr  p15, 0, r0, c7, c5, 6    BPIALL    (local branch-predictor invalidate)
@   f57ff04f  dsb  sy
@   f57ff06f  isb  sy                   synchronise the context of the new instructions
@   e12fff1e  bx   lr                  return r0 = 0
@
@ The unit range is closed at the TOP: [addr & ~31, (addr+len+31) & ~31).  len = 0 is therefore a
@ pure "invalidate everything" call, which is what the restore paths use.
@
@ gx9_actlr_read is here because the same "is the SMP bit really on?" question applies to this file:
@   ee110f30  mrc  p15, 0, r0, c1, c0, 1    ACTLR (Cortex-A7: bit 6 = SMP)
@ The caller logs the word; a zero SMP bit means ICIALLUIS degrades to a local operation (see
@ README.md "if ICIALLUIS is not supported / SMP is off").

    .syntax unified
    .arm
    .section .text.smp_sync,"ax",%progbits
    .balign 4
    .global gx9_icache_sync_smp
    .type   gx9_icache_sync_smp, %function
gx9_icache_sync_smp:                    @ void gx9_icache_sync_smp(u32 addr, u32 bytes)
    bic     r2, r0, #31                 @ e3c0201f  first line at or below addr
    add     r1, r0, r1                  @ e0801001  end = addr + bytes
    add     r1, r1, #31                 @ e281101f
    bic     r1, r1, #31                 @ e3c1101f  first line at or above the end
    dsb     sy                          @ f57ff04f
1:
    cmp     r2, r1                      @ e1520001
    bhs     2f                          @ 2a000002
    mcr     p15, 0, r2, c7, c10, 1      @ ee072f3a  DCCMVAC
    add     r2, r2, #32                 @ e2822020
    b       1b                          @ eafffffa
2:
    dsb     sy                          @ f57ff04f  the cleaned lines are visible before ICIALLUIS
    movs    r0, #0                      @ e3b00000  operand for the invalidates; also the return value
    mcr     p15, 0, r0, c7, c1, 0       @ ee070f11  ICIALLUIS  (broadcast, Inner Shareable)
    mcr     p15, 0, r0, c7, c5, 0       @ ee070f15  ICIALLU
    mcr     p15, 0, r0, c7, c1, 6       @ ee070fd1  BPIALLIS   (broadcast)
    mcr     p15, 0, r0, c7, c5, 6       @ ee070fd5  BPIALL
    dsb     sy                          @ f57ff04f
    isb     sy                          @ f57ff06f
    bx      lr                          @ e12fff1e  back to Thumb, r0 = 0
    .size   gx9_icache_sync_smp, . - gx9_icache_sync_smp

    .balign 4
    .global gx9_actlr_read
    .type   gx9_actlr_read, %function
gx9_actlr_read:                         @ u32 gx9_actlr_read(void)
    mrc     p15, 0, r0, c1, c0, 1       @ ee110f30  ACTLR
    bx      lr                          @ e12fff1e
    .size   gx9_actlr_read, . - gx9_actlr_read

@ ---------------------------------------------------------------------------
@ Thumb entry points: a C caller in this -mthumb image cannot name an ARM symbol in a direct `bl`
@ (the linker would have to build a veneer), so each ARM routine gets a 2-instruction Thumb tail
@ call.  `bx r3` with an EVEN r3 switches to ARM state and leaves LR untouched, so the ARM routine
@ returns straight to the C caller.  This is the same trick gx9.h relies on when it casts the
@ firmware's ARM-mode cache/lock entries to pointers instead of calling them by name.
@ ---------------------------------------------------------------------------
    .thumb
    .section .text.smp_sync,"ax",%progbits
    .balign 4
    .global gx9_smp_sync_call
    .type   gx9_smp_sync_call, %function
    .thumb_func
gx9_smp_sync_call:                      @ void gx9_smp_sync_call(u32 addr, u32 bytes)
    ldr     r3, Lsync_arm               @ 4b0b  r3 = gx9_icache_sync_smp (bit0 = 0 -> ARM state)
    bx      r3                          @ 4718  tail call; ARM routine returns to OUR caller
    .balign 4
Lsync_arm:
    .word   gx9_icache_sync_smp
    .size   gx9_smp_sync_call, . - gx9_smp_sync_call

    .balign 4
    .global gx9_smp_actlr_call
    .type   gx9_smp_actlr_call, %function
    .thumb_func
gx9_smp_actlr_call:                     @ u32 gx9_smp_actlr_call(void)
    ldr     r3, Lactlr_arm
    bx      r3
    .balign 4
Lactlr_arm:
    .word   gx9_actlr_read
    .size   gx9_smp_actlr_call, . - gx9_smp_actlr_call

    .section .note.GNU-stack,"",%progbits
