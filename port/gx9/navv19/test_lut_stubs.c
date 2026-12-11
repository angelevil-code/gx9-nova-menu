/* test_lut_stubs.c -- the four platform primitives the LUT module uses, implemented as plain
 * memory/file stubs so test_lut3d_hook.py can run the REAL lut3d_hook.c / lut3d_lite.c under
 * unicorn without linking the whole payload.
 *
 * This file is test-only: it is never part of the payload image.
 */
#include "plat_gx9.h"

u8  g_card_buf[4096];
u32 g_card_len;

u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v) { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v) { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)   { *(volatile u8 *)a = v; }

int p_file_read(const char *path, void *dst, u32 max)
{
    u32 i, n;
    (void)path;
    if (!g_card_len) return -1;
    n = g_card_len < max ? g_card_len : max;
    for (i = 0; i < n; i++) ((u8 *)dst)[i] = g_card_buf[i];
    return (int)n;
}

/* no cache operations in the test: a byte copy is exactly what the code under test asks for */
void gx9_code_write(u32 addr, const u8 *bytes, u32 len)
{
    u32 i;
    for (i = 0; i < len; i++) *(volatile u8 *)(addr + i) = bytes[i];
}
