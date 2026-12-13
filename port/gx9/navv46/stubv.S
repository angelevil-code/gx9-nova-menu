@ stubv.S -- the second near trampoline: the camera's visibility applier (0x0407F9AA) is patched to
@ jump here, so OSDOFF=1 can rewrite v[8] (the camera OSD plane enable) without touching v[7] (the UI
@ plane that scans OUR frame).
@
@ Provenance: port/gx9/osdplane/osdplane_stub.S, unchanged in shape (28 bytes, one literal).  It is
@ assembled AT its final address (osd_stub.ld) because the applier is ~62 MiB away from the payload
@ image, far outside B.W's +-16 MiB; the replay tail is therefore plain PC-relative code and the only
@ literal is the hook pointer the payload fills in at install time.
@
@ The slot plan: NOVAHOLD's 48 B swap stub owns 0x03E9F098..0x03E9F0C7; this stub owns the next 28 B
@ (0x03E9F0C8..0x03E9F0E3), and 0x03E9F0E4..0x03E9F0FF stay 0xFF.  Together 76 B of the 104 B
@ loader-slot padding.
@
@   +0x00  4  push.w {r0-r3,r12,lr}   keeps SP 8-byte aligned across the C call
@   +0x04  4  ldr.w  r12, [pc,#0x10]  -> +0x18  (hook|1, written by osdoff_install)
@   +0x08  2  blx    r12
@   +0x0a  4  pop.w  {r0-r3,r12,lr}  restore the entry registers exactly
@   +0x0e  2  push   {r4,lr}          replay #1  (0x0407F9AA)
@   +0x10  2  sub    sp,#0x138        replay #2  (0x0407F9AC)
@   +0x12  4  b.w    0x0407F9AE       continue at mov r4,r0
@   +0x16  2  pad
@   +0x18  4  .word  0
    .syntax unified
    .thumb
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
    @ +0x12: b.w 0x0407F9AE (continuation at mov r4,r0), encoded for the FINAL address
    @ 0x03E9F0C8+0x12 -> 0x0407F9AE; the assembler cannot know the link address, so the four
    @ bytes the linker would have produced are written here and checked by check_navv4.py.
    .hword  0xF1E0
    .hword  0xBC68
    .balign 4
Lhook:
    .word   0                              @ +0x18  <- osdoff_install writes osd_vis_filter|1
    .size op_stub, . - op_stub

    .section .note.GNU-stack,"",%progbits
