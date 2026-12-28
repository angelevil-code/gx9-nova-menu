/* sel68.c -- see sel68.h.  Freestanding, no libc, no fs in the task. */
#include "sel68.h"

static u32 g_selfile, g_selbad, g_selw, g_last_slot;

static u8 crc8(const u8 *p, u32 n)
{
    u8 c = 0u;
    u32 i, k;
    for (i = 0; i < n; i++) {
        c ^= p[i];
        for (k = 0; k < 8u; k++) c = (u8)((c & 0x80u) ? ((u8)(c << 1) ^ 0x07u) : (u8)(c << 1));
    }
    return c;
}

static u32 valid(const u8 *b, u32 looks, u32 *slot)
{
    u32 s;
    if (b[0] != 'N' || b[1] != 'V' || b[2] != 'S' || b[3] != '1') return 0u;
    s = b[4];
    if (s >= looks) return 0u;
    if (b[5] != (u8)(~s)) return 0u;
    if (b[6] != crc8(b, 6u)) return 0u;
    if (b[7] != 0xA5u) return 0u;
    *slot = s;
    return 1u;
}

static void bytes_of(u8 out[8], u32 slot)
{
    out[0] = 'N'; out[1] = 'V'; out[2] = 'S'; out[3] = '1';
    out[4] = (u8)slot;
    out[5] = (u8)(~slot);
    out[6] = crc8(out, 6u);
    out[7] = 0xA5u;
}

u32 sel68_parse(const u8 *b, u32 looks, u32 *slot)
{
    return valid(b, looks, slot);
}

void sel68_note(u32 selfile, u32 selbad)
{
    g_selfile = selfile ? 1u : 0u;
    g_selbad = selbad ? 1u : 0u;
}

u32 sel68_load(u32 looks, u32 *slot)
{
    u8 rb[8];
    u32 s = 0u, i;
    g_selfile = 0u;
    g_selbad = 0u;
    g_selw = 0u;
    if (!slot || looks == 0u) return 0u;
    for (i = 0; i < 8u; i++) rb[i] = p_peek8(SEL_RAM + i);
    if (valid(rb, looks, &s)) {
        g_selfile = 1u;
        g_last_slot = s;
        *slot = s;
        return 1u;
    }
    return 0u;
}

void sel68_store(u32 slot)
{
    u8 b[8];
    u32 w1;
    bytes_of(b, slot);
    /* invalidate -> payload word -> magic: a power loss between stores leaves the magic at 0,
     * which is read as "no selection" and falls back to CFG. */
    p_poke32(SEL_RAM, 0u);
    w1 = (u32)b[4] | ((u32)b[5] << 8) | ((u32)b[6] << 16) | ((u32)b[7] << 24);
    p_poke32(SEL_RAM + 4u, w1);
    p_poke32(SEL_RAM, SEL_MAGIC);
    /* navv68: DSB alone does NOT write a dirty line back.  On a soft reset the only copy could
     * be in the D-cache (navv49 fuse.c says exactly this).  Clean the 8-byte line, then DSB. */
    plat_flush((void *)SEL_RAM, 8u);
    __asm volatile("dsb sy" ::: "memory");
    g_selw = 1u;
    g_last_slot = slot;
}

/* navv74: word 1 of the record -- slot | ~slot<<8 | crc8<<16 | 0xA5<<24.  The relay's switch
 * stores this precomputed word (and SEL_MAGIC as word 0) instead of evaluating the CRC8 in the
 * render path.  ONE implementation of the format is still in this file. */
u32 sel68_cell_word1(u32 slot)
{
    u8 b[8];
    bytes_of(b, slot);
    return (u32)b[4] | ((u32)b[5] << 8) | ((u32)b[6] << 16) | ((u32)b[7] << 24);
}

u32 sel68_selfile(void)   { return g_selfile; }
u32 sel68_selbad(void)    { return g_selbad; }
u32 sel68_selw(void)      { return g_selw; }
u32 sel68_seltry(void)    { return 0u; }
u32 sel68_last_slot(void) { return g_last_slot; }
