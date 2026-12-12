@ nav_instr_relay.S -- navv29: the three READ-ONLY probes of the LUT consumer chain.
@
@ WHY ASSEMBLY, AND WHY THESE THREE SITES
@   0x0403E990  apply        (r0 = section = image+0x14E4)
@   0x04046828  729 nodes -> staging 0x05EEE9FC  (r0 = descriptor, [r0] = unit)
@   0x040466C4  bank control word                (r0 = descriptor, [r0] = unit)
@   A C hook is not allowed here: the apply entry runs on the display task, whose stack is the
@   firmware's, and navv20 already measured that a hook with locals on this path can freeze the
@   menu.  So the relays are straight-line Thumb with no stack frame for the bank probe and an
@   8-byte register save for apply/upload that the DISPLACED push overwrites before any firmware
@   instruction runs (see below).  No bl/blx, no cache instruction, no svc.
@
@ HOW THE PATCH WORKS (a B.W, not a BL)
@   Each 4-byte site is replaced by `b.w <trampoline>`; the trampoline is
@   `ldr.w pc,[pc,#0]` + `.word <relay|1>` in the loader-slot page (0x03E9F0C8/+0D0/+0D8).
@   A B.W does NOT write LR, so the relay sees the ORIGINAL caller return address -- exactly the
@   value the displaced `push {r4,lr}` / `push.w {..,lr}` must save, and the value the firmware
@   function pops at its own exit.  That is why an entry hook is possible at all here.
@
@ THE DISPLACED INSTRUCTIONS, RE-EMITTED VERBATIM (checked against the firmware bytes by
@ check_navv29.py and exercised for real by test_navv29_instr.py):
@   apply   0x0403E990: 10 b5        push {r4,lr}
@           0x0403E992: 88 b0        sub  sp,#0x20
@   upload  0x04046828: 2d e9 f0 43  push.w {r4,r5,r6,r7,r8,sb,lr}
@   bank    0x040466C4: 81 88        ldrh r1,[r0,#4]
@           0x040466C6: 02 68        ldr  r2,[r0]
@
@ READ-ONLY DISCIPLINE
@   * apply/upload: `push {r2,r3}` ... `pop {r2,r3}` saves the two scratch registers.  The bytes
@     this touches are [sp-8,sp); the displaced `push` then stores its own registers there, so at
@     the continuation the stack is byte-identical to a native entry.
@   * bank: no stack at all.  r3 (dead at the continuation, first written by the function itself)
@     is stashed in g_instr_stash3, and r2 is overwritten by the displaced `ldr r2,[r0]`, so both
@     architectural values are restored without touching memory outside this module's own block.
@   * every `str` below has a base loaded from `ldr rX, =<symbol>` and the symbol is one of this
@     module's own BSS words (the whitelist check_navv29.py re-derives from the disassembly).
@   * r0/r1 are never written; r4-r11 are never written; LR is never written.
@
@ C CONTRACT (nav_instr.h): the relays are `void f(void)`; they are only reached through the
@ trampoline literals, never called from C.

    .syntax unified
    .thumb
    .section .text.navinstr,"ax",%progbits
    .balign 4

@ ===================================================================================== apply
    .global nav_instr_relay_apply
    .type   nav_instr_relay_apply, %function
    .thumb_func
nav_instr_relay_apply:
    push    {r2, r3}                    @ scratch save; [sp-8,sp) is re-written by the displaced push
    @ ---- ap_calls++ -------------------------------------------------------------------------
    ldr     r2, =g_instr_ap_calls
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    @ ---- last LR / section pointer -----------------------------------------------------------
    ldr     r2, =g_instr_ap_lr
    str     lr, [r2]
    ldr     r2, =g_instr_ap_pc
    str     r0, [r2]
    @ ---- classify LR: 0x0403F322 = dispatcher/live-view, 0x0403E07A = fixed-image path ------
    movw    r2, #0xF322
    movt    r2, #0x0403
    cmp     lr, r2
    beq     .Lap_lra
    movw    r2, #0xE07A
    movt    r2, #0x0403
    cmp     lr, r2
    beq     .Lap_lrb
    ldr     r2, =g_instr_ap_lro
    b       .Lap_lrbump
.Lap_lra:
    ldr     r2, =g_instr_ap_lra
    b       .Lap_lrbump
.Lap_lrb:
    ldr     r2, =g_instr_ap_lrb
.Lap_lrbump:
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    @ ---- distinct-LR ring: 0 = empty sentinel, capacity 8, ring[8..9] padding ----------------
    ldr     r2, =g_instr_ap_lr_n
    ldr     r3, [r2]
    cmp     r3, #8
    bhs     .Lap_unit
    ldr     r2, =g_instr_ap_lr_ring
.Lap_ring:
    ldr     r3, [r2], #4
    cbz     r3, .Lap_ins
    cmp     r3, lr
    beq     .Lap_unit
    b       .Lap_ring
.Lap_ins:
    subs    r2, r2, #4
    str     lr, [r2]
    ldr     r2, =g_instr_ap_lr_n
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    @ ---- section header: only when r0 is a plausible RAM pointer -----------------------------
.Lap_unit:
    movw    r2, #0x0000
    movt    r2, #0x0400
    cmp     r0, r2
    blo     .Lap_cont
    movw    r2, #0x0000
    movt    r2, #0x4000
    cmp     r0, r2
    bhs     .Lap_cont
    tst     r0, #3
    bne     .Lap_cont
    ldr     r3, [r0]                    @ unit
    ldr     r2, =g_instr_ap_unit
    str     r3, [r2]
    cbz     r3, .Lap_u0
    ldr     r2, =g_instr_ap_u1
    b       .Lap_ubump
.Lap_u0:
    ldr     r2, =g_instr_ap_u0
.Lap_ubump:
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    @ ---- flags (u8@+4), value (u16@+6), mode (u32@+8), signature (8 B @+0xB70) --------------
    ldrb    r3, [r0, #4]
    ldr     r2, =g_instr_ap_flags
    str     r3, [r2]
    ldrh    r3, [r0, #6]
    ldr     r2, =g_instr_ap_value
    str     r3, [r2]
    ldr     r3, [r0, #8]
    ldr     r2, =g_instr_ap_mode
    str     r3, [r2]
    ldr     r3, [r0, #0xB70]
    ldr     r2, =g_instr_ap_sig0
    str     r3, [r2]
    ldr     r3, [r0, #0xB74]
    ldr     r2, =g_instr_ap_sig1
    str     r3, [r2]
    @ ---- the displaced instructions, then continue at apply+4 --------------------------------
.Lap_cont:
    pop     {r2, r3}
    push    {r4, lr}                    @ 0x0403E990: 10 b5
    sub     sp, #0x20                   @ 0x0403E992: 88 b0
    .balign 4
    ldr.w   pc, [pc, #0]
    .word   0x0403E995                 @ NI_APPLY_CONT | Thumb
    .size   nav_instr_relay_apply, . - nav_instr_relay_apply

@ ==================================================================================== upload
    .balign 4
    .global nav_instr_relay_upload
    .type   nav_instr_relay_upload, %function
    .thumb_func
nav_instr_relay_upload:
    push    {r2, r3}
    ldr     r2, =g_instr_up_calls
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    ldr     r2, =g_instr_up_r0
    str     r0, [r2]
    @ ---- unit = [r0] (the committer's descriptor; reports/gx9-mirror-builder 3.1) -----------
    movw    r2, #0x0000
    movt    r2, #0x0400
    cmp     r0, r2
    blo     .Lup_cont
    movw    r2, #0x0000
    movt    r2, #0x4000
    cmp     r0, r2
    bhs     .Lup_cont
    tst     r0, #3
    bne     .Lup_cont
    ldr     r3, [r0]
    ldr     r2, =g_instr_up_unit
    str     r3, [r2]
    cbz     r3, .Lup_u0
    ldr     r2, =g_instr_up_u1
    b       .Lup_ubump
.Lup_u0:
    ldr     r2, =g_instr_up_u0
.Lup_ubump:
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    @ ---- displaced push.w {r4,r5,r6,r7,r8,sb,lr} (0x04046828: 2d e9 f0 43) -------------------
.Lup_cont:
    pop     {r2, r3}
    push.w  {r4, r5, r6, r7, r8, sb, lr}
    .balign 4
    ldr.w   pc, [pc, #0]
    .word   0x0404682D                 @ NI_UPLOAD_CONT | Thumb
    .size   nav_instr_relay_upload, . - nav_instr_relay_upload

@ ====================================================================================== bank
    .balign 4
    .global nav_instr_relay_bank
    .type   nav_instr_relay_bank, %function
    .thumb_func
nav_instr_relay_bank:
    @ r3 is dead at bank+4 (first written at 0x040466EA); stash/restore it so even that scratch
    @ register is bit-identical at the continuation.  No stack is used on this path.
    ldr     r2, =g_instr_stash3
    str     r3, [r2]
    ldr     r2, =g_instr_bnk_calls
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    ldr     r2, =g_instr_bnk_r0
    str     r0, [r2]
    ldr     r2, =g_instr_bnk_r1
    str     r1, [r2]
    @ ---- which bank / which unit: r0 = descriptor, [r0] = unit, [r0+4] = value ---------------
    movw    r2, #0x0000
    movt    r2, #0x0400
    cmp     r0, r2
    blo     .Lbn_restore
    movw    r2, #0x0000
    movt    r2, #0x4000
    cmp     r0, r2
    bhs     .Lbn_restore
    tst     r0, #3
    bne     .Lbn_restore
    ldr     r3, [r0]
    ldr     r2, =g_instr_bnk_unit
    str     r3, [r2]
    cbz     r3, .Lbn_u0
    ldr     r2, =g_instr_bnk_u1
    b       .Lbn_ubump
.Lbn_u0:
    ldr     r2, =g_instr_bnk_u0
.Lbn_ubump:
    ldr     r3, [r2]
    adds    r3, r3, #1
    str     r3, [r2]
    ldrh    r3, [r0, #4]
    ldr     r2, =g_instr_bnk_value
    str     r3, [r2]
    @ ---- restore r3, run the displaced instructions, continue at bank+4 ----------------------
.Lbn_restore:
    ldr     r2, =g_instr_stash3
    ldr     r3, [r2]
    ldrh    r1, [r0, #4]               @ 0x040466C4: 81 88
    ldr     r2, [r0]                    @ 0x040466C6: 02 68
    .balign 4
    ldr.w   pc, [pc, #0]
    .word   0x040466C9                 @ NI_BANK_CONT | Thumb
    .size   nav_instr_relay_bank, . - nav_instr_relay_bank

    .section .note.GNU-stack,"",%progbits
