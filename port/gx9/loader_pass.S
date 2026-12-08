/* Minimal pass-through stub: proves the hook mechanism itself.
 * Hook site 0x0407D030 was "bl 0x0407C8EE"; it now "bl 0x03E9F000".
 * This stub touches no register and branches straight to the original callee,
 * so the firmware must behave exactly as stock. If the camera boots with this
 * flashed, the hook (bl -> slot -> bx back) is proven on hardware. */
    .syntax unified
    .arch   armv7-a
    .thumb
    .text
    .global _start
    .type   _start, %function
    .thumb_func
_start:
    ldr.w   pc, pool_tail
    .p2align 2
pool_tail:
    .word   0x0407C8EF          /* ORIG_CALLEE | 1 (Thumb) */
