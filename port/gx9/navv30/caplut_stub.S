@ caplut_stub.S -- navv30: the CAPLUT near stubs (copied to 0x03E9F120 at run time).
@
@ WHAT THEY DO (reports/ps0c-lut-2026-12-12.md 5.2/5.3, byte level: 2.1, 1.3, 1.4)
@   The firmware's own Photo-Style 0x0C branch is dead only because nothing ever puts a descriptor
@   pointer into record+0x18C.  0x041C7E80 writes sec[8]=7, copies 2916 B from that descriptor and
@   then -- at 0x041C811A -- overwrites sec[4] with the style table's flags (0x05 = chroma-only).
@   These three stubs therefore sit on the TWO call sites the stills record goes through:
@
@     A  site 0x04051C82  b.w  -> stub A   (the photo record, right after 0x040513BC built it)
@        replay `mov r1,r5 ; mov r0,sp`, then record[0x18C] = &desc, record[0x190]/[0x194] = 0,
@        then continue at 0x04051C86 (the develop call).
@     B  site 0x041D0CC4  bl   -> stub B   (after 0x041C7E80, before 0x041D10BC reads sec[4])
@        sec[4] = 0x07, then tail-jump to 0x041D10BC with the LR the `bl` installed, so the
@        firmware's function returns to 0x041D0CC8 exactly as it would have.
@     C  site 0x04052412  bl   -> stub C   (CAPLUT_SCOPE=1: the kind-1 record, 0x04052394)
@        same record patch, then tail-jump to 0x0420435E, returning to 0x04052416.
@
@ HARD CONSTRAINTS (the same discipline as lut_relay.S and navv29's probes)
@   * NO STACK: no push/pop/sub sp/add sp.  Every stub runs on the firmware's own frame; touching
@     SP would also break the "stack unchanged" assertion.
@   * NO `bl`/`blx`: the payload is ~56 MiB from 0x04xxxxxx, far outside a BL's +-16 MiB.  Jumps out
@     are literal loads + `bx`, which is a full 32-bit register branch.
@   * Only r2/r3 are written (caller-saved, and DEAD at every continuation: 0x04051C86 and
@     0x04052416 are the first halfword of a BL; 0x041D0CC8 is `mov r0,r4 ; pop.w {...lr} ;
@     b.w ...`).  r0/r1/r4-r11/SP/LR are left exactly as the displaced instructions left them
@     (site A is a B.W, so LR is untouched; sites B/C are BLs, so LR is the continuation the
@     firmware's own instruction would have produced).
@   * POSITION INDEPENDENT: absolute values (the descriptor, the counter, the jump target) are read
@     from literals inside the blob by `ldr rX, [pc, #...]`; the payload fills them in after the
@     copy.  Stub A's two replay instructions and SP-relative stores have no absolute operands.
@
@ Blob layout: the payload copies .capluta/.caplutb/.caplutc to CAPLUT_STUB_A/_B/_C and patches
@ the literals whose offsets are declared in caplut.h.  The offsets are verified at build time by
@ disassembling this object (build_navv30.sh) and again by check_navv30.py.

    .syntax unified
    .thumb

@ ===================================================================================== stub A
    .section .capluta,"ax",%progbits
    .balign 4
    .global caplut_stub_a_start
caplut_stub_a_start:
    ldr     r3, Lcnta               @ r3 = &fires[0]
    ldr     r2, [r3]
    adds    r2, r2, #1
    str     r2, [r3]
    mov     r1, r5                  @ replay #1 of the displaced pair (0x04051C82)
    mov     r0, sp                  @ replay #2 (0x04051C84)
    movs    r2, #0x0C               @ record[0x2A] = 0x0C: the CUSTOM-LUT style code
    strb.w  r2, [sp, #0x2A]         @   0x041C7ECC dispatches on THIS byte (tbb 0x0B..0x15);
                                    @   without it 0x041C7E80 never looks at record[0x18C]
    ldr     r2, Ldesc               @ r2 = our 64 B descriptor D
    str.w   r2, [sp, #0x18C]        @ record[0x18C] = D   <- 0x041C7E80's only test
    movs    r2, #0
    str.w   r2, [sp, #0x190]        @ record[0x190] = 0   (model,  C: semantics unproven)
    str.w   r2, [sp, #0x194]        @ record[0x194] = 0   (version, same)
    ldr     r2, LcontA
    bx      r2                      @ continue at 0x04051C86
    .balign 4
Lcnta:  .word   0                   @ +0x1C <- &caplut_fires[0]
Ldesc:  .word   0                   @ +0x20 <- &caplut_desc
LcontA: .word   0                   @ +0x24 <- 0x04051C86 | 1
    .global caplut_stub_a_end
caplut_stub_a_end:

@ ===================================================================================== stub B
    .section .caplutb,"ax",%progbits
    .balign 4
    .global caplut_stub_b_start
caplut_stub_b_start:
    ldr     r3, Lcntb               @ r3 = &fires[1]
    ldr     r2, [r3]
    adds    r2, r2, #1
    str     r2, [r3]
    ldr     r2, [r0]                @ r2 = image (record[0], 0x041C7E80's own load)
    movw    r3, #0x14E4             @ sec = image + 0x14E4 (does not fit ADD.W imm12: 0x14E4 > 0xFFF)
    adds    r2, r2, r3
    movs    r3, #7
    strb    r3, [r2, #4]            @ sec[4] = 0x07 (full LUT, not the firmware's chroma-only 0x05)
    ldr     r3, Lapply
    bx      r3                      @ tail-call 0x041D10BC; LR is still 0x041D0CC9
    .balign 4
Lcntb:  .word   0                   @ +0x18 <- &caplut_fires[1]
Lapply: .word   0                   @ +0x1C <- 0x041D10BC | 1
    .global caplut_stub_b_end
caplut_stub_b_end:

@ ===================================================================================== stub C
    .section .caplutc,"ax",%progbits
    .balign 4
    .global caplut_stub_c_start
caplut_stub_c_start:
    ldr     r3, Lcntc               @ r3 = &fires[2]
    ldr     r2, [r3]
    adds    r2, r2, #1
    str     r2, [r3]
    movs    r2, #0x0C
    strb.w  r2, [sp, #0x2A]         @ record[0x2A] = 0x0C (same reason as stub A)
    ldr     r2, Ldesc2
    str.w   r2, [sp, #0x18C]        @ record[0x18C] = D   (record == sp at 0x04052408)
    movs    r2, #0
    str.w   r2, [sp, #0x190]
    str.w   r2, [sp, #0x194]
    ldr     r2, Lnext
    bx      r2                      @ tail-call 0x0420435E; LR is still 0x04052417
    .balign 4
Lcntc:  .word   0                   @ +0x18 <- &caplut_fires[2]
Ldesc2: .word   0                   @ +0x1C <- &caplut_desc
Lnext:  .word   0                   @ +0x20 <- 0x0420435E | 1
    .global caplut_stub_c_end
caplut_stub_c_end:

    .section .note.GNU-stack,"",%progbits
