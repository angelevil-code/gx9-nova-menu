/* tel68.c -- see tel68.h.  Pure RAM stores; no fs, no allocation. */
#include "tel68.h"

static u32 g_tasks, g_keys, g_sw, g_hold, g_dirty;

static void fields(u32 tasks, u32 keys, u32 sw, u32 hold, u32 last, u32 scr, u32 erases)
{
    p_poke32(TEL_RAM + 0u,  TEL_MAGIC);
    p_poke32(TEL_RAM + 4u,  tasks);
    p_poke32(TEL_RAM + 8u,  keys);
    p_poke32(TEL_RAM + 12u, sw);
    p_poke32(TEL_RAM + 16u, hold);
    p_poke32(TEL_RAM + 20u, last);
    p_poke32(TEL_RAM + 24u, scr);        /* navv78: the gate's last read + its erase count */
    p_poke32(TEL_RAM + 28u, erases);
    plat_flush((void *)TEL_RAM, 32u);
    __asm volatile("dsb sy" ::: "memory");
}

u32 tel68_entry_read(u32 out[7])
{
    u32 i;
    if (p_peek32(TEL_RAM) != TEL_MAGIC) return 0u;
    for (i = 0; i < 7u; i++) out[i] = p_peek32(TEL_RAM + 4u + i * 4u);
    return 1u;
}

void tel68_entry_reset(void)
{
    fields(0u, 0u, 0u, 0u, 0u, 0u, 0u);
    p_poke32(TEL_RAM, 0u);
    plat_flush((void *)TEL_RAM, 32u);
    __asm volatile("dsb sy" ::: "memory");
}

void tel68_task_start(void)
{
    g_tasks = 0u; g_keys = 0u; g_sw = 0u; g_hold = 0u; g_dirty = 0u;
    fields(0u, 0u, 0u, 0u, p_ticks(), 0xFFFFu, 0u);
}

void tel68_tick(u32 now)
{
    g_tasks++;
    if ((g_tasks % TEL_PERIOD) == 0u || g_dirty) {
        fields(g_tasks, g_keys, g_sw, g_hold, now, 0xFFFFu, 0u);
        g_dirty = 0u;
    }
}

void tel68_key(void)    { g_keys++; g_dirty = 1u; }
void tel68_switch(void) { g_sw++;   g_dirty = 1u; }
void tel68_hold(u32 ms) { if (ms > g_hold) g_hold = ms; g_dirty = 1u; }
void tel68_flush(u32 now) { fields(g_tasks, g_keys, g_sw, g_hold, now, 0xFFFFu, 0u); g_dirty = 0u; }
