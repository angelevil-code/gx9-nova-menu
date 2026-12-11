/* test_navv21_hook_stub.c -- TEST ONLY: the card, for the strength/hook suite.
 *
 * Not part of any payload.  navv21's lut_hook.c reads TWO card files and the suite must be able to
 * present them independently:
 *     a:\\NOVALUT.BIN   the card LUT (what the strength rung mixes with identity)
 *     a:\\NOVAUI.CFG    the persistent rung ("LUTSTR=")
 * so this stub serves each path from its own buffer, plus the memory/code-write primitives the
 * hook needs.  Buffers are filled by the Python side before boot; a path whose `*_absent` word is
 * non-zero returns -2 ("no such file"), exactly like plat_gx9.c's p_file_read.
 */
#include "plat_gx9.h"

u8  g_lut_buf[4096];
u32 g_lut_len;
u32 g_lut_absent;
u8  g_cfg_buf[2048];
u32 g_cfg_len;
u32 g_cfg_absent;

static int name_is(const char *p, const char *tail)
{
    u32 i = 0, j = 0;
    while (p[i]) i++;
    while (tail[j]) j++;
    if (j > i) return 0;
    for (; j > 0; j--, i--)
        if (p[i - 1] != tail[j - 1]) return 0;
    return 1;
}

int p_file_read(const char *path, void *dst, u32 max)
{
    u32 i, n = 0;
    const u8 *src = 0;
    if (name_is(path, "NOVALUT.BIN")) {
        if (g_lut_absent) return -2;
        src = g_lut_buf;
        n = g_lut_len;
    } else if (name_is(path, "NOVAUI.CFG")) {
        if (g_cfg_absent) return -2;
        src = g_cfg_buf;
        n = g_cfg_len;
    } else {
        return -2;
    }
    if (n > max) n = max;
    for (i = 0; i < n; i++) ((u8 *)dst)[i] = src[i];
    return (int)n;
}

/* the payload's write path is not exercised here (the menu does that); refuse instead of pretending
 * a card write happened, so a hook test can never "pass" through an accidental write. */
int p_file_write(const char *path, const void *src, u32 len)
{
    (void)path; (void)src; (void)len;
    return -3;
}

u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v) { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v) { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)   { *(volatile u8 *)a = v; }

/* no cache operations in the test: a byte copy is exactly what the code under test asks for */
void gx9_code_write(u32 addr, const u8 *bytes, u32 len)
{
    u32 i;
    for (i = 0; i < len; i++) *(volatile u8 *)(addr + i) = bytes[i];
}
