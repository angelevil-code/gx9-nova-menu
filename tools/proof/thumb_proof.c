/* Minimal freestanding Thumb proof for the NOVA-GX9 build chain.
 * No libc, no crt: linked by ld.lld at the same base NOVA.BIN uses (0x0080c000),
 * so a success here is the same code path build.sh needs.
 *
 * Two functions on purpose: the call to thumb_callee forces an R_ARM_THM_CALL
 * relocation, which is what makes ld.lld set the Thumb bit (LSB) in the linked
 * symbol table — an independent marker that this is Thumb code, not A32. */
typedef unsigned int u32;

#define FAKE_MMIO 0x40000000u

__attribute__((noinline)) u32 thumb_callee(u32 x)
{
    return x * 3u + 7u;          /* 32-bit Thumb-2 mul/add encodings */
}

__attribute__((section(".text.entry"), noreturn))
void proof_entry(void)
{
    volatile u32 *mmio = (volatile u32 *)FAKE_MMIO;
    u32 acc = 0;
    for (u32 i = 0; i < 4u; i++)
        acc = acc * 3u + i;
    acc = thumb_callee(acc);           /* bl -> Thumb bit on the callee */
    acc += *(volatile u32 *)0x00100000u;
    *mmio = acc;
    for (;;)
        ;                              /* _end must stay inside the image */
}
