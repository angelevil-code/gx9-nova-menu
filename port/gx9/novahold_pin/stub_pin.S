@ stub_pin.S -- the two near trampolines for T147 (visibility applier + plane source pin).
@
@ Both payload hook bodies live in the payload image (0x00A13000), ~62 MiB away from the
@ sites, far outside BL's +-16 MiB.  So each site gets a 28-byte stub that sits in the
@ loader-hook slot's padding next to NOVAHOLD's 48-byte swap stub:
@
@     0x03E9F098 + 48  NOVAHOLD swap stub
@     0x03E9F0C8 + 28  this file, .stubv   (applier entry  0x0407F9AA)
@     0x03E9F0E4 + 28  this file, .stubs   (setter  entry  0x0405F850)
@     = 104 B, the whole padding, no overlap.
@
@ Unlike NOVAHOLD's stub these are NOT position independent: they are assembled for their
@ final addresses so that the "replay + continue" tail is plain PC-relative code and the
@ hook pointer is the only literal.  That is what makes 28 bytes enough:
@
@   +0x00  4  push.w {r0-r3,r12,lr}   24 B: keeps SP 8-byte aligned across the C call,
@                                      and r0/r1 survive it (r0 = the record/descriptor)
@   +0x04  2  movs   r1, #which       0 = applier record, 1 = plane descriptor
@   +0x06  4  ldr.w  r12, [pc, #0x10] -> .word  planepin_hook|1   (filled in at install)
@   +0x0a  2  blx    r12
@   +0x0c  4  pop.w  {r0-r3,r12,lr}   restore the entry registers exactly
@   +0x10  4  <replay the displaced instructions>
@   +0x14  4  b.w    <site+4>         the firmware body continues as if nothing happened
@   +0x18  4  .word  0                hook|1, PAYLOAD-RULES 9 (a function pointer is odd)
@
@ Displaced bytes (asserted by install(), and by the live GX9 log "P VISFN"/"P PLANE"):
@   0x0407F9AA  10 b5       push {r4,lr}          } 4 bytes = exactly one B.W
@   0x0407F9AC  ce b0       sub  sp,#0x138        }
@   0x0405F850  2d e9 f0 4f push.w {r4-r11,lr}    one 32-bit instruction = one B.W

    .syntax unified
    .thumb

@ Continuation addresses come in as linker symbols (--defsym), NOT as .equ constants:
@ an assembler-time constant would make `b.w` a compile-time displacement, and the
@ object is assembled at VMA 0 while the section really lands at 0x03E9F0C8.  With
@ --defsym the branch is a relocation and the linker resolves it against the real
@ address.  planepin.h holds the same two values; install() re-derives them from the
@ assembled blob (`b.w` at +0x14 decoded at the stub's own address) and refuses to
@ patch if either side was edited without the other, so this is a checked duplicate,
@ not a second source of truth.
@     PP_VIS_CONT = 0x0407F9AE        (0x0407F9AA + 4, mov r4,r0)
@     PP_SRC_CONT = 0x0405F854        (0x0405F850 + 4, sub sp,#0xd4)
    .extern PP_VIS_CONT
    .extern PP_SRC_CONT

@ ---------------------------------------------------------------------------
@ applier entry 0x0407F9AA -> continue at 0x0407F9AE (mov r4,r0)
@ ---------------------------------------------------------------------------
    .section .stubv,"ax",%progbits
    .balign 4
    .global pp_stub_v_start
pp_stub_v_start:
    push.w  {r0, r1, r2, r3, r12, lr}      @ +0x00
    movs    r1, #0                          @ +0x04  which = 0 (applier record)
    ldr.w   r12, Lhookv                     @ +0x06 -> +0x18
    blx     r12                             @ +0x0a
    pop.w   {r0, r1, r2, r3, r12, lr}       @ +0x0c
    push    {r4, lr}                        @ +0x10  replay #1
    sub     sp, #0x138                      @ +0x12  replay #2
    b.w     PP_VIS_CONT                     @ +0x14  -> 0x0407F9AE
    .balign 4
Lhookv:
    .word   0                               @ +0x18  <- install() writes planepin_hook|1
pp_stub_v_end:

@ ---------------------------------------------------------------------------
@ plane source setter entry 0x0405F850 -> continue at 0x0405F854 (sub sp,#0xd4)
@ ---------------------------------------------------------------------------
    .section .stubs,"ax",%progbits
    .balign 4
    .global pp_stub_s_start
pp_stub_s_start:
    push.w  {r0, r1, r2, r3, r12, lr}      @ +0x00
    movs    r1, #1                          @ +0x04  which = 1 (plane descriptor)
    ldr.w   r12, Lhooks                     @ +0x06 -> +0x18
    blx     r12                             @ +0x0a
    pop.w   {r0, r1, r2, r3, r12, lr}       @ +0x0c
    push.w  {r4, r5, r6, r7, r8, r9, r10, r11, lr}   @ +0x10  replay (the displaced push)
    b.w     PP_SRC_CONT                     @ +0x14  -> 0x0405F854
    .balign 4
Lhooks:
    .word   0                               @ +0x18
pp_stub_s_end:

    .section .note.GNU-stack,"",%progbits
