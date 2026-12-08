/* Minimal GX9 payload: proves the whole card-boot chain end to end.
 *
 * The loader stub loads this file to 0x00A13000, checks the "GXLD" magic and
 * calls entry = base + 8 (Thumb). r0 = loader_status (0x03E9F100).
 * This payload does one observable thing: it creates a:\\GX9OK.TXT on the card.
 * If the file appears, then: file open of the payload, magic check, cache
 * maintenance, the call, and the firmware's own fs_* APIs all worked. */
#define FS_OPEN    0x04209A2C
#define FS_WRITE   0x04209C28
#define FS_CLOSE   0x04209BDC

    .syntax unified
    .arch   armv7-a
    .thumb
    .text
    .global hello_magic
hello_magic:
    .ascii  "GXLD"              /* bytes 0..3: payload magic           */
    .word   0                   /* bytes 4..7: reserved                */

    .global _entry
    .type   _entry, %function
    .thumb_func
_entry:                          /* base + 8, called with r0 = status  */
    push    {r4, r5, lr}
    sub     sp, #0x24            /* fs_file (0x20) + alignment         */
    mov     r4, sp

    mov     r0, r4
    adr     r1, path
    movs    r2, #1               /* mode 1  = write/create             */
    movs    r3, #1               /* access 1                           */
    ldr     r5, pool_open
    blx     r5
    cbnz    r0, .Lout

    mov     r0, r4
    adr     r1, msg
    movs    r2, #15
    ldr     r5, pool_write
    blx     r5

    mov     r0, r4
    ldr     r5, pool_close
    blx     r5

.Lout:
    add     sp, #0x24
    movs    r0, #0
    pop     {r4, r5, pc}

    .p2align 2
path:
    .asciz  "a:\\GX9OK.TXT"
    .p2align 2
msg:
    .ascii  "GX9 PAYLOAD OK\n"
    .p2align 2
pool_open:
    .word   FS_OPEN  | 1
pool_write:
    .word   FS_WRITE | 1
pool_close:
    .word   FS_CLOSE | 1
