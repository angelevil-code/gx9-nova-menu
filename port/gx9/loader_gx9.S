/* ============================================================================
 * port/gx9/loader_gx9.S -- GX9 version of the NOVA "SD-card boot" loader stub
 *
 * This is the GX9 counterpart of the 288-byte blob the GX80 installer writes to
 * program+0x1F000 (0x3F000).  Every field below is transcribed from an existing
 * artifact; none of it is guessed:
 *
 *   hook site       0x0407D030  (was "bl 0x0407C8EE")     reports/loader-hook.md 2.2
 *   original callee 0x0407C8EE  (= FUN_001a7862 twin)      reports/loader-hook.md 2.1
 *   stub slot       0x03E9F000  (= 0x03E80000 + 0x1F000)   reports/loader-hook.md 2.3
 *   loader_status   0x03E9F100  (= slot + 0x100, the GX80 +0x100 relation)
 *   payload base    0x00A13000                            out/gx9_memplan.json layout.payload_base
 *   file APIs       fs_open / fs_read / fs_close          port/gx9/sdk/gx9.h
 *   cache routines  dcache_clean / icache_invalidate_all  port/gx9/sdk/gx9.h
 *
 * Behavior is the GX80 loader v6 sequence instruction for instruction
 * (out/loader_analysis/loader_v6_disasm.txt, targets.json blob):
 *
 *   tries++ -> fs_open("a:\GX9LDR.BIN",2,0)          (fail -> tail call)
 *   fs_read(1 MiB -> 0x00A13000) -> fs_close
 *   bytes < 12 -> tail call
 *   [0x00A13000] != "GXLD" -> tail call
 *   dcache_clean(base,len) / icache_invalidate_all()      (ARM-mode routines)
 *   ret = ((int (*)(u32))(base+9))(loader_status)         (Thumb payload, r0=status)
 *   pop r0..r6,lr  ->  branch to the ORIGINAL CALLEE
 *
 * The last two steps are the whole point of the design: the stub restores the
 * caller's original r0..r6/lr and *branches* to the function the hook site used
 * to call, so the firmware cannot tell the hook is there.
 *
 * WHY EVERY CALL GOES THROUGH THE LITERAL POOL (not through bl/blx immediates):
 *   llvm-mc encodes a bare numeric branch operand as a raw *displacement*, not
 *   as a target address:  "bl 0x100" at .+2 encodes imm=0x100 and lands on
 *   .+0x106 (verified, see reports/loader-stub.md 3.4).  Building the stub that
 *   way would silently mis-target every call by that instruction's offset.
 *   Loading the target from a pool word and using blx/bx/ldr-pc is offset
 *   independent, needs no linker relocation, and has a bonus: the six absolute
 *   targets then live in one contiguous, greppable table that check_loader.py
 *   (and a bring-up engineer) can verify or re-point without reassembling.
 *
 * State contract: Thumb mode in; ARM-mode callees only for the two cache
 * routines (blx r3 with r3 even); r7-r11 untouched; r0..r6/lr restored before
 * the tail branch.
 * ===========================================================================*/

#ifndef LDR_FILE
/* File name follows the GX80 convention "<MODEL>LDR.BIN" (GX80LDR.BIN ->
 * GX9LDR.BIN).  There is NO GX9-side evidence for this name yet: no GX9
 * installer target file exists under repo/installer, and nothing observed in
 * the GX9 image opens a file named like this.  It is a parameter so the name
 * can be re-pointed without touching the logic:
 *   clang -DLDR_FILE='"a:\\OTHER.BIN"' ...
 * See reports/loader-stub.md 6 (needs-hardware list). */
#define LDR_FILE "a:\\GX9LDR.BIN"
#endif

/* --- geometry ------------------------------------------------------------ */
#define SLOT_BASE        0x03E9F000   /* stub slot = program + 0x1F000, FF hole */
#define LOADER_STATUS    0x03E9F100   /* {open_rc, bytes_read, ret, tries}      */
#define PAYLOAD_BASE     0x00A13000   /* out/gx9_memplan.json layout.payload_base */
#define PAYLOAD_MAX      0x00100000   /* 1 MiB, same as GX80 targets.json max_len */
#define LDR_MAGIC        0x444C5847   /* "GXLD" LE -> bytes 47 58 4C 44         */

/* --- GX9 entry points (port/gx9/sdk/gx9.h, transcribed verbatim) ----------
 * The header builds these as data pointers with bit0 set ("(addr) | 1"), i.e.
 * Thumb entry points; the two cache routines are explicitly ARM-mode and are
 * kept even.  Both conventions are preserved here and checked by the checker. */
#define FS_OPEN          0x04209A2C   /* gx9.h fs_open   (was 0x317850; 222 B structural) */
#define FS_READ          0x04209BEA   /* gx9.h fs_read   (was 0x31795c; exact 62 B)      */
#define FS_CLOSE         0x04209BDC   /* gx9.h fs_close  (was 0x31794e; exact 14 B)      */
#define DCACHE_CLEAN     0x0432688C   /* gx9.h dcache_clean, ARM mode, even              */
#define ICACHE_INV_ALL   0x043269A0   /* gx9.h icache_invalidate_all, ARM mode, even     */

/* --- the function the hook site used to call ----------------------------- */
#define ORIG_CALLEE      0x0407C8EE   /* reports/loader-hook.md 2.1 / 2.2 */

#define THUMB(x)         ((x) | 1)    /* the "| 1" gx9.h uses for Thumb entries */

    .syntax unified
    .arch   armv7-a
    .thumb
    .text

    .global _start
    .type   _start, %function
    .thumb_func
_start:
    /* ---- prologue: save the arguments we must hand back untouched -------- */
    push    {r0, r1, r2, r3, r4, r5, r6, lr}
    sub     sp, #0x20                   /* fs_file (0x20 bytes), same as GX80  */

    ldr     r4, pool_status             /* r4 = loader_status                  */
    ldr     r6, pool_payload            /* r6 = payload base 0x00A13000        */

    /* ---- tries++ -------------------------------------------------------- */
    ldr     r0, [r4, #0xC]
    adds    r0, #1
    str     r0, [r4, #0xC]

    /* ---- open a:\GX9LDR.BIN  (mode 2 = read, access 0) ------------------ */
    mov     r0, sp                      /* &fs_file                            */
    adr     r1, ldr_name                /* path (assembler picks the wide ADR.w
                                         * because the label is external; GX80's
                                         * hand-built blob used the 2-byte form) */
    movs    r2, #2                      /* mode                                */
    movs    r3, #0                      /* access                              */
    ldr     r5, pool_fs_open            /* r5 = fs_open | 1  (scratch: r3 is an arg) */
    blx     r5
    str     r0, [r4]                    /* loader_status.open_rc               */
    cbnz    r0, .Ldone                  /* open failed -> behave like stock    */

    /* ---- read 1 MiB to the payload base -------------------------------- */
    mov     r0, sp
    mov     r1, r6
    mov.w   r2, #PAYLOAD_MAX
    ldr     r3, pool_fs_read
    blx     r3
    str     r0, [r4, #4]                /* loader_status.bytes_read            */
    mov     r5, r0                      /* r5 = bytes_read                     */
    mov     r0, sp
    ldr     r3, pool_fs_close
    blx     r3

    /* ---- reject short files and non-payloads ---------------------------- */
    cmp     r5, #0xC
    blt     .Ldone
    ldr     r0, [r6]                    /* payload magic                       */
    ldr     r1, pool_magic
    cmp     r0, r1
    bne     .Ldone

    /* ---- make the payload visible, then run it -------------------------- */
    mov     r0, r6                      /* dcache_clean(base, len)             */
    mov     r1, r5
    ldr     r3, pool_dcache_clean
    blx     r3                          /* r3 even -> ARM state                */
    ldr     r3, pool_icache_inv
    blx     r3
    add.w   r1, r6, #9                  /* entry = base + 8, Thumb bit set      */
    mov     r0, r4                      /* payload(loader_status *)            */
    blx     r1
    str     r0, [r4, #8]                /* loader_status.ret                   */

.Ldone:
    /* ---- restore the caller's world and branch to the original callee ---
     * ldr.w pc, <pool> is an architecturally defined branch (B1/B2 class);
     * pool_tail is odd, so the core switches to Thumb at ORIG_CALLEE.  This is
     * the register-free equivalent of GX80's "b.w 0x1a7862": nothing the
     * callee can see has been clobbered. */
    add     sp, #0x20
    pop.w   {r0, r1, r2, r3, r4, r5, r6, lr}
    ldr.w   pc, pool_tail

    /* ---- data ---------------------------------------------------------- */
    .p2align 2
    .global ldr_name
ldr_name:
    .asciz  LDR_FILE

    .p2align 2
    .global loader_gx9_pool
loader_gx9_pool:
    .global loader_gx9_pool_fs_open
loader_gx9_pool_fs_open:
pool_fs_open:
    .word   THUMB(FS_OPEN)              /* operand of "ldr r5" above           */
    .global loader_gx9_pool_fs_read
loader_gx9_pool_fs_read:
pool_fs_read:
    .word   THUMB(FS_READ)
    .global loader_gx9_pool_fs_close
loader_gx9_pool_fs_close:
pool_fs_close:
    .word   THUMB(FS_CLOSE)
    .global loader_gx9_pool_dcache
loader_gx9_pool_dcache:
pool_dcache_clean:
    .word   DCACHE_CLEAN                /* even on purpose: ARM mode           */
    .global loader_gx9_pool_icache
loader_gx9_pool_icache:
pool_icache_inv:
    .word   ICACHE_INV_ALL              /* even on purpose: ARM mode           */
    .global loader_gx9_pool_tail
loader_gx9_pool_tail:
pool_tail:
    .word   THUMB(ORIG_CALLEE)          /* odd: ldr pc -> Thumb at ORIG_CALLEE */
    .global loader_gx9_pool_status
loader_gx9_pool_status:
pool_status:
    .word   LOADER_STATUS
    .global loader_gx9_pool_payload
loader_gx9_pool_payload:
pool_payload:
    .word   PAYLOAD_BASE
    .global loader_gx9_pool_magic
loader_gx9_pool_magic:
pool_magic:
    .word   LDR_MAGIC
    .global loader_gx9_pool_end
loader_gx9_pool_end:
    .global loader_gx9_code_end
loader_gx9_code_end:

    /* ---- layout guard + slot fill ---------------------------------------
     * 0xFF up to slot+0x100, then the 32-byte loader_status image (all zero),
     * exactly like the GX80 installer's 288-byte region
     * (out/loader_analysis/loader_v6_blob.bin: code+string+pool end at +0x7C,
     * FF to +0x100, zeros to +0x120).  ".org" is itself the guard: if this file
     * ever grows past 0x100 bytes the assembler refuses with
     *   "invalid .org offset '256' (at offset 'N')"   -- fail-closed at build.
     * 0x100 + 0x20 = 288 = the GX80 slot size. */
    .org    0x100, 0xFF
    .fill   32, 1, 0x00

    .global loader_gx9_image_end
loader_gx9_image_end:

/* ============================================================================
 * CROSSREF -- constant -> artifact that proves it
 *
 *   0x03E9F000  reports/loader-hook.md 2.3 (slot = program base 0x03E80000 +
 *               0x1F000; its 256 B block hash 3d6876a0.. equals GX80
 *               blocks.ldr.official -- the same FF hole on both sides)
 *   0x03E9F100  _derived_: slot + 0x100, the GX80 loader_status relation
 *               (0x3F000 -> 0x3F100) applied to the GX9 slot
 *   0x00A13000  out/gx9_memplan.json layout.payload_base (hole 0x9F0000..0xC40000)
 *   0x00100000  repo/installer/data/targets.json max_len (GX80); same slot budget
 *   0x444C5847  out/loader_analysis/loader_v6_disasm.txt (magic "GXLD")
 *   0x04209A2C  port/gx9/sdk/gx9.h fs_open  (was 0x31777c/0x317850)
 *   0x04209BEA  port/gx9/sdk/gx9.h fs_read  (was 0x317888/0x31795c)
 *   0x04209BDC  port/gx9/sdk/gx9.h fs_close (was 0x31787a/0x31794e)
 *   0x0432688C  port/gx9/sdk/gx9.h dcache_clean          (was 0x43413c/0x43423c)
 *   0x043269A0  port/gx9/sdk/gx9.h icache_invalidate_all (was 0x434250/0x434350)
 *   0x0407C8EE  reports/loader-hook.md 2.2 (hook site original target)
 * ==========================================================================*/
