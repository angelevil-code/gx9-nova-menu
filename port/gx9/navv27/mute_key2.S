@ mute_key2.S -- navv7 improvement 2: the selective key filter's ABI glue.
@
@ WHAT THIS IS
@   MUTEKEY=2 patches the four bytes at 0x041B5C2C -- the `bl 0x041B5150` that the key task executes
@   right before it decides whether to publish the 0x54-byte key record -- with a B.W to an 8-byte
@   thunk in the loader slot's padding (0x03E9F0E4, see sites.h).  The thunk is
@       00 4b 18 47   ldr r3,[pc,#0] ; bx r3
@       <entry | 1>   gx9_mute2_entry
@   so THIS file is the code that runs instead of the displaced `bl`.  (`ldr.w pc,[pc,#0]` would do
@   the same on the camera but unicorn 2.1.4 mis-executes it, and the offline suite must run the
@   same instruction stream the camera does.)
@
@ CONTRACT (it must look exactly like the BL it replaced)
@   entry:  r0 = the key record pointer (0x062191F8, proven by the install gate: the `ldr r1` at
@           0x041B5C24 reads the literal 0x062191A8 and 0x041B5C28 is `add.w r0,r1,#0x50`),
@           r1 = the key-manager state pointer the caller put in r8,
@           LR = the key task's own return address, SP 8-byte aligned.
@   exit:   the original function has really run with those arguments, r0 = its return value
@           (dead at 0x041B5C30, but kept anyway), r4 restored, LR restored, SP balanced, and the
@           PC continues at 0x041B5C30 -- the instruction after the displaced BL.  Nothing about the
@           caller's register state (other than the caller-saved r0-r3) changes.
@
@ WHY THE BITS ARE CLEARED *AFTER* THE CALL (the third-party's finding)
@   0x041B5150 BUILDS the record; clearing before it would be undone by it.  The publisher
@   0x041B4EE4 -- called later at 0x041B5CA0 with the same pointer -- memcpy's the record into the
@   IPC message.  So "call first, filter second" is what makes the published message carry the
@   filtered word while our own key decode (0x062191A8, a different word) never changes.
@
@ THUMB, NOT ARM: unlike smp_sync.S this is ordinary Thumb-2 code (it calls two Thumb functions --
@ the firmware builder and our filter -- through blx/bl).
@
@   e92d 47f0?  no -- the exact bytes are re-derived from the linked image by check_navv7.py
@   push {r0-r3,r4,lr}   24 B: SP stays 8-byte aligned across the call below
@   ldr  r4, Lbuild      r4 = 0x041B5151 (the displaced BL's target, Thumb bit set)
@   blx  r4              the firmware's own key-record builder, same args
@   mov  r4, r0          keep its return value (r4 is callee-saved across the filter call)
@   ldr  r0, [sp]        r0 = the record pointer the caller passed (saved at +0)
@   bl   gx9_mute2_clear C: IRQ-locked read-modify-write of the record's first word
@   mov  r0, r4          as if the BL had just returned
@   pop  {r1-r4,lr}      restore everything a BL would not have to restore, but we do
@   add  sp, sp, #4      skip the saved r0 we deliberately did NOT pop
@   ldr  r1, Lcont
@   bx   r1              continue at 0x041B5C30

    .syntax unified
    .thumb
    .section .text.mute2,"ax",%progbits
    .balign 4
    .global gx9_mute2_entry
    .type   gx9_mute2_entry, %function
    .thumb_func
gx9_mute2_entry:
    push    {r0-r3, r4, lr}         @ 24 B
    ldr     r4, Lbuild
    blx     r4                      @ 0x041B5150(record, state)
    mov     r4, r0                  @ the builder's return value
    ldr     r0, [sp]                @ record pointer (argument #1 as the caller passed it)
    bl      gx9_mute2_clear         @ clear the swallowed bits (C, IRQ-locked)
    mov     r0, r4                  @ the BL's return value, as the caller would see it
    pop     {r1-r4, lr}
    add     sp, sp, #4              @ the saved r0 slot; r0 now holds the return value
    ldr     r1, Lcont
    bx      r1                      @ 0x041B5C30
    .balign 4
Lbuild:
    .word   0x041B5151              @ MUTE2_TARGET | Thumb
Lcont:
    .word   0x041B5C30              @ MUTE2_CONT (the instruction after the BL)
    .size   gx9_mute2_entry, . - gx9_mute2_entry

    .section .note.GNU-stack,"",%progbits
