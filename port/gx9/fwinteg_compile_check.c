/* fwinteg_compile_check.c -- compile-only probe for the generated GX9 firmware-integration files.
 * Built by: tools/llvm/bin/clang --target=armv7a-none-eabi -march=armv7-a -mthumb \
 *           -ffreestanding -Wall -Wextra -I port/gx9 -c port/gx9/fwinteg_compile_check.c
 * Nothing here is meant to be loaded on a camera; it proves both generated headers compile and that
 * the tables have the sizes the GX9 build expects. */
#include "fwid_gx9.h"
#include "unhook_tab_gx9.inc"

int fwinteg_fwid_probe(void) { return fwid_detect() + fwid_detect_gx9(); }

unsigned int fwinteg_unhook_probe(unsigned int i)
{
    if (i >= UNHOOK_GX9_N) return 0;
    return UNHOOK_GX9_ADDR[i] ^ UNHOOK_GX9_O[i] ^ (unsigned int)UNHOOK_GX9_IDX[i];
}
