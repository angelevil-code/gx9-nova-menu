@ lut_relay.S -- navv20: the LUT apply relay, dispatched by the caller's LR.
@
@ WHY THIS FILE EXISTS (and why it is assembly)
@   The apply 0x0403E990 has exactly two callers in out/gx9_dec/03_program.bin:
@       0x0403F31E  bl  0x0403E990   dispatcher / live view   -> LR at apply = 0x0403F322
@       0x0403F7B6  b.w 0x0403E990   alternate fixed image    -> the function at 0x0403F71E
@                                    pops LR first and then TAIL-branches, so LR is still
@                                    0x0403E07A (the return address of `bl 0x0403F71E`)
@   navv20 patches BOTH 4-byte branches to the SAME 8-byte trampoline (0x03E9F0EC) and this relay
@   tells them apart by LR.  The dispatcher path gets the table written (flags 0x07 / value 0 /
@   mode 7 / nodes / signature).  The fixed-image path must NOT be coloured: it resets the image's
@   section to the factory state (flags 0 / value 0 / mode 0), cleans the D-cache over the section
@   and forwards to apply.  That is the third party's 2026-12-11 hardware finding, ported here.
@
@ HARD CONSTRAINT: ZERO STACK, NO LOCAL VARIABLES, NO `bl`.
@   The apply hook's stack is tiny -- a previous attempt that put locals in the hook froze the
@   menu.  So this function:
@     * never touches SP (no push/pop/sub sp/add sp),
@     * keeps every value in r0-r3/r12 (r4-r11 are NOT written, so AAPCS is preserved),
@     * never writes LR: the final transfer is `bx r3` to apply, i.e. a TAIL call that leaves the
@       caller's LR in place, so apply's own `pop {r4,pc}` returns exactly where the displaced
@       branch would have returned (0x0403F322 or 0x0403E07A),
@     * contains no `bl`/`blx`: the D-cache clean is the ARMv7-A DCCMVAC loop inlined here.
@   check_navv20.py re-derives all of this from the linked disassembly, and
@   test_navv20_lutlr.py asserts it again on the object it builds for unicorn.
@
@ ENCODINGS (checked with llvm-objdump --triple=thumbv7a-none-eabi):
@   bic  r1, lr, #1          -> lr with the Thumb bit cleared
@   movw/movt r2, #0x0403E07A  -> the alternate path's LR (the ONLY branch that skips the write)
@   mcr  p15, 0, r1, c7, c10, 1 -> DCCMVAC (clean D-cache line by MVA to PoC)
@   movw/movt r3, #0x0403E991 -> apply | Thumb; `bx r3` tail-calls it with LR untouched
@
@ C CONTRACT
@   u32 lut3d_relay(u8 *sec);   r0 = section, LR = caller's return address.
@   It reads (never writes) these globals, all defined in lut_hook.c:
@     g_lut3d_ready, g_lut3d_on, g_lut3d_sel, g_lut3d_probe_only, g_lut3d_lr_on,
@     g_lut3d_pack[2][1458] (4-byte aligned), g_lut3d_serial[2],
@     g_lut3d_frames, g_lut3d_writes, g_lut3d_apfix, g_lut3d_lr_n, g_lut3d_lr_ring[10],
@     g_lut3d_lr_first (navv35 F3: written once, with the first apply LR).

    .syntax unified
    .thumb
    .section .text.lut_relay,"ax",%progbits
    .balign 4
    .global lut3d_relay
    .type   lut3d_relay, %function
    .thumb_func
lut3d_relay:
    @ ---- navv68 v2: remember the LIVE section pointer the firmware handed in r0 --------------
    @ One store per entry; the factory-slot path uses it to turn the section off without ever
    @ guessing a hard-coded base.  r1 is reloaded immediately afterwards.
    ldr     r1, =g_lut3d_live_sec
    str     r0, [r1]

    @ ---- navv35 F3: latch the FIRST apply LR this flight (exactly one store) ------------------
    ldr     r1, =g_lut3d_lr_first
    ldr     r2, [r1]
    cbnz    r2, .Lframes
    bic     r2, lr, #1                  @ lr & ~1 -- the address the firmware will return to
    str     r2, [r1]
.Lframes:
    @ ---- frame counter (diagnostic; a plain RMW like the C code it replaces) ------------------
    ldr     r1, =g_lut3d_frames
    ldr     r2, [r1]
    adds    r2, r2, #1
    str     r2, [r1]

    @ ---- LUTPROBE: remember up to 8 DISTINCT apply LRs ----------------------------------------
    ldr     r1, =g_lut3d_lr_on
    ldrb    r1, [r1]
    cmp     r1, #0
    beq .Ldispatch
    bic     r2, lr, #1                  @ lrc = lr & ~1 (the real return address)
    ldr     r1, =g_lut3d_lr_n
    ldr     r3, [r1]
    cmp     r3, #8
    bhs     .Ldispatch
    ldr     r12, =g_lut3d_lr_ring
.Lwalk:
    cmp     r3, #0
    beq .Ladd
    ldr     r1, [r12], #4               @ r12 walks ring[0..n-1]
    cmp     r1, r2
    beq     .Ldispatch                  @ already recorded
    subs    r3, r3, #1
    b       .Lwalk
.Ladd:
    ldr     r1, =g_lut3d_lr_n
    ldr     r3, [r1]
    cmp     r3, #8                      @ re-check: another core may have filled the ring
    bhs     .Ldispatch
    ldr     r12, =g_lut3d_lr_ring
    str     r2, [r12, r3, lsl #2]
    adds    r3, r3, #1
    str     r3, [r1]

    @ ---- which path? --------------------------------------------------------------------------
.Ldispatch:
    bic     r1, lr, #1
    movw    r2, #0xE07A
    movt    r2, #0x0403                 @ 0x0403E07A = the fixed-image path
    cmp     r1, r2
    beq     .Lfixed

    @ ---- dispatcher path: write the prepared table (unless observe-only / off / invalid) ------
    ldr     r1, =g_lut3d_probe_only
    ldrb    r1, [r1]
    cmp    r1, #0
    bne .Lcall
    ldr     r1, =g_lut3d_ready
    ldrb    r1, [r1]
    cmp     r1, #0
    beq .Lcall
    @ ---- navv68 B: the FACTORY slot keeps the hook installed and lets this relay turn the
    @ section off on every apply.  No task code write, so the 2-byte-aligned site is never touched.
    ldr     r1, =g_lut3d_factory
    ldrb    r1, [r1]
    cmp     r1, #0
    bne .Lfixed
    ldr     r1, =g_lut3d_on
    ldrb    r1, [r1]
    cmp     r1, #0
    beq .Lcall
    tst     r0, #3                      @ sec must be 4-aligned ...
    bne     .Lcall
    movw    r1, #0x0000
    movt    r1, #0x0400
    cmp     r0, r1                      @ ... and inside the firmware RAM window
    blo     .Lcall
    movw    r1, #0x0000
    movt    r1, #0x4000
    cmp     r0, r1
    bhs     .Lcall

    @ serial = g_lut3d_serial[g_lut3d_sel]; src = g_lut3d_pack + sel*2916
    ldr     r12, =g_lut3d_sel
    ldrb    r12, [r12]
    ldr     r3, =g_lut3d_pack
    cmp     r12, #0
    beq     .Lpack0
    add     r3, r3, #2916
.Lpack0:
    ldr     r1, =g_lut3d_serial
    ldr     r1, [r1, r12, lsl #2]

    @ signature: bytes 0..2 = serial, byte3 = 'L', u16@4 = 0x5800|serial>>24, 6..7 = "3L"
    lsls    r2, r1, #8
    lsrs    r2, r2, #8
    orr     r2, r2, #0x4C000000
    lsr     r3, r1, #24
    orr     r3, r3, #0x5800
    movw    r12, #0x0000
    movt    r12, #0x4C33
    orr     r3, r3, r12

    @ ---- navv61: WRITE ONCE UNTIL THE CAMERA CHANGED IT (AWAY flights only) --------------------
    @ The section is already ours iff flags/value word == 7, mode == 7 and BOTH signature words
    @ equal the ones just built.  Then the 2916-byte node copy is redundant: count a skip and
    @ forward.  Any camera re-initialisation changes at least one of those words (a different
    @ table changes the signature; a reset zeroes flags/mode), so the fast path cannot leave the
    @ LUT stale -- it only stops rewriting a section that is already exactly right.
    @ g_lut3d_fast is 0 on an AWAY=0 flight: that flight keeps navv50's every-apply write and its
    @ exact counters/log, byte for byte.
    ldr     r1, =g_lut3d_fast
    ldrb    r1, [r1]
    cmp     r1, #0
    beq     .Lwrite
    ldr     r12, [r0, #4]
    cmp     r12, #7
    bne     .Lwrite
    ldr     r12, [r0, #8]
    cmp     r12, #7
    bne     .Lwrite
    ldr     r12, [r0, #0xB70]
    cmp     r12, r2
    bne     .Lwrite
    ldr     r12, [r0, #0xB74]
    cmp     r12, r3
    bne     .Lwrite
    ldr     r1, =g_lut3d_skips
    ldr     r2, [r1]
    adds    r2, r2, #1
    str     r2, [r1]
    b       .Lcall

.Lwrite:
    str     r2, [r0, #0xB70]
    str     r3, [r0, #0xB74]

    @ 729 x 4-byte nodes, copied in the hardware order the C packer produced
    ldr     r3, =g_lut3d_pack
    ldr     r12, =g_lut3d_sel
    ldrb    r12, [r12]
    cmp     r12, #0
    beq     .Lnodes
    add     r3, r3, #2916
.Lnodes:
    add     r2, r0, #0x0C
    movw    r12, #729
.Lcopy:
    ldr     r1, [r3], #4
    str     r1, [r2], #4
    subs    r12, r12, #1
    bne     .Lcopy

    @ flags 0x07 / value 0 (one word) and mode 7 (one word)
    movs    r1, #7
    str     r1, [r0, #4]
    str     r1, [r0, #8]

    ldr     r1, =g_lut3d_writes       @ apbl= / lutr=
    ldr     r2, [r1]
    adds    r2, r2, #1
    str     r2, [r1]
    b       .Lcall

    @ ---- fixed-image path: restore the factory section, clean, forward ------------------------
.Lfixed:
    ldr     r1, =g_lut3d_probe_only
    ldrb    r1, [r1]
    cbnz    r1, .Lcall                 @ observe-only: write nothing
    tst     r0, #3
    bne     .Lcall
    movw    r1, #0x0000
    movt    r1, #0x0400
    cmp     r0, r1
    blo     .Lcall
    movw    r1, #0x0000
    movt    r1, #0x4000
    cmp     r0, r1
    bhs     .Lcall

    @ flags 0, value 0, mode 0 -- and NEVER sec+0x000 (the firmware already put unit 0/1 there)
    movs    r1, #0
    str     r1, [r0, #4]
    str     r1, [r0, #8]

    @ dcache_clean(sec, 0xC20), inlined: DCCMVAC over the 32-byte lines, then DSB
    bic     r1, r0, #31
    add     r2, r0, #0xC20
    adds    r2, r2, #31
    bic     r2, r2, #31
.Lclean:
    cmp     r1, r2
    bhs     .Lclean_done
    mcr     p15, 0, r1, c7, c10, 1     @ DCCMVAC
    adds    r1, r1, #32
    b       .Lclean
.Lclean_done:
    dsb     sy

    ldr     r1, =g_lut3d_apfix        @ apfix=
    ldr     r2, [r1]
    adds    r2, r2, #1
    str     r2, [r1]

    @ ---- forward to the firmware apply exactly as the displaced branch did --------------------
.Lcall:
    movw    r3, #0xE991
    movt    r3, #0x0403                 @ 0x0403E990 | Thumb
    bx      r3                          @ tail call: LR is still the caller's
    .size   lut3d_relay, . - lut3d_relay

    .section .note.GNU-stack,"",%progbits
