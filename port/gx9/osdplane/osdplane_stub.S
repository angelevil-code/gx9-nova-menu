@ osdplane_stub.S -- the single near trampoline for the visibility applier hook.
@
@ The payload body (op_vis_filter) lives in the payload image (~62 MiB away from
@ 0x0407F9AA), far outside B.W's +-16 MiB.  So the site gets a 28-byte stub in the
@ loader-hook padding, assembled AT its final address (osdplane_stub.ld), so the
@ "replay + continue" tail is plain PC-relative code and the hook pointer is the
@ only literal.
@
@   +0x00  4  push.w {r0-r3,r12,lr}   keeps SP 8-byte aligned across the C call
@   +0x04  4  ldr.w  r12, [pc,#0x10]  -> +0x18  (hook|1, written by op_install)
@   +0x08  2  blx    r12
@   +0x0a  4  pop.w  {r0-r3,r12,lr}  restore the entry registers exactly
@   +0x0e  2  push   {r4,lr}          replay #1  (0x0407F9AA)
@   +0x10  2  sub    sp,#0x138        replay #2  (0x0407F9AC)
@   +0x12  4  b.w    0x0407F9AE       continue at mov r4,r0
@   +0x16  2  pad
@   +0x18  4  .word  0
    .syntax unified
    .thumb

    .extern OP_CONT
    .section .stubv,"ax",%progbits
    .balign 4
    .global op_stub
    .type op_stub, %function
    .thumb_func
op_stub:
    push.w  {r0, r1, r2, r3, r12, lr}      @ +0x00
    ldr.w   r12, Lhook                     @ +0x04 -> +0x18
    blx     r12                            @ +0x08
    pop.w   {r0, r1, r2, r3, r12, lr}      @ +0x0a
    push    {r4, lr}                       @ +0x0e  replay #1
    sub     sp, #0x138                     @ +0x10  replay #2
    b.w     OP_CONT                        @ +0x12  -> 0x0407F9AE
    .balign 4
Lhook:
    .word   0                              @ +0x18  <- install() writes op_vis_filter|1
    .size op_stub, . - op_stub

    .section .note.GNU-stack,"",%progbits
