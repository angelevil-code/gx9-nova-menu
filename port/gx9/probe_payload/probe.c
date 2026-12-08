/* probe.c -- NOVA-GX9 payload pipeline self-proof.
 *
 * This is NOT NOVA.  It exists to prove that the GX9 payload pipeline can really
 * compile, link at 0x00A13000 and produce a binary:
 *   - only entries that gen_sdk_gx9.py RESOLVED are used (sys_ticks, dly_tsk);
 *   - the header it includes (gx9_probe.h) contains ONLY resolved entries, so a
 *     use of any unresolved entry fails to compile (undeclared identifier);
 *   - the two calls are indirect (BLX) through the literal pool / movw+movt, and
 *     the same two GX9 addresses are pinned in a const table, so the binary must
 *     contain 0x04079CE9 and 0x041B2F35 (Thumb bit set);
 *   - .data / .rodata / .bss / literal pool are all exercised.
 *
 * Entry point is nova_entry; the linker script places it at 0x00A13008, so the
 * loader enters 0x00A13009 (Thumb bit), exactly like the GX80 payload.
 */
#include "gx9_probe.h"

#define PROBE_MAGIC 0x47583950u          /* 'GX9P' */

typedef struct { u32 magic, t0, t1, delta, calls, checksum, pinned; const char *tag; } probe_state;

volatile u32 probe_seed = 0x12345678u;   /* .data: must be inside the file image */
volatile u32 probe_ticks;                /* .bss */
volatile u32 probe_delta;                /* .bss */
volatile u32 probe_sys_calls;            /* .bss */
volatile u32 probe_dly_calls;            /* .bss */
static volatile probe_state st;          /* .bss */
static const char probe_tag[] = "NOVA-GX9 payload probe";   /* .rodata */

/* Pinned GX9 addresses of the two entries this probe calls (Thumb bit included).
 * Having them in a const table forces them into the file image as raw words, so
 * "the literal pool is right" is checkable with a byte search, not just by eye. */
static const u32 probe_targets[2] = { 0x04079CE9u, 0x041B2F35u };
/* volatile pointer + volatile read: the compiler cannot constant-fold the table
 * away, so the two addresses really stay in the file image. */
volatile const u32 *volatile probe_target_table = probe_targets;

__attribute__((noinline))
static u32 checksum(const u8 *p, u32 n)
{
    u32 h = 2166136261u;
    while (n--) { h ^= *p++; h *= 16777619u; }
    return h;
}

__attribute__((section(".text.entry"), noreturn))
void nova_entry(void)
{
    u32 a = sys_ticks();                 /* resolved: equivalents.json sys_ticks */
    dly_tsk(2);                          /* resolved: equivalents.json dly_tsk   */
    u32 b = sys_ticks();

    probe_sys_calls += 2; probe_dly_calls += 1;
    probe_ticks = b; probe_delta = b - a;

    st.magic   = PROBE_MAGIC;
    st.t0      = a;
    st.t1      = b;
    st.delta   = b - a;
    st.calls   = probe_sys_calls + probe_dly_calls;
    st.checksum= checksum((const u8 *)probe_tag, sizeof probe_tag - 1) ^ probe_seed;
    st.pinned  = probe_target_table[0] ^ probe_target_table[1];
    st.tag     = probe_tag;

    for (;;) dly_tsk(1000);
}
