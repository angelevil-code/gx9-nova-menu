/* memmode-test.c -- run the patched fw.c memory-mode gate on the PC, at the real addresses.
 *
 * Why this exists: `memmode_live()` lives in src/fw.c, which is the *camera* platform layer.
 * The PC simulator (host/sim.c) replaces that whole layer, so no simulator screenshot can
 * ever exercise this function.  This test links the real, patched fw.c object and calls
 * p_arena_free(), the only public door onto memmode_live():
 *
 *     int p_arena_free(void) { return memmode_live() && !st_recording(); }
 *
 * fw.c's p_peek32() is `*(volatile u32 *)a` -- a plain dereference of the camera address.
 * On a 64-bit host that address is valid as soon as the page exists, so the test reserves the
 * page 0x0634f000 (the mode word lives at 0x0634fcd4) and the page 0x01f5d000 (the shooting
 * state S2 = 0x01f5d0c8 that st_recording() reads) with VirtualAlloc, then writes the values.
 * The code under test is the unmodified patched source; only the memory contents are ours.
 *
 * Cases (mode word = one u32 read at 0x0634fcd4):
 *   0x04f40194 photo       -> live view  -> p_arena_free() 1
 *   0x05000194 video       -> live view  -> 1
 *   0x05550194 playback    -> not live   -> 0
 *   0x00000000 unknown     -> fail-closed -> 0
 *   0x00ff0194 unknown     -> 0
 *   0x05000294 low half off-> 0   (the low half is a constant in the GX9 mode word)
 * plus the recording gate the `&&` adds: photo + recording -> 0 (not "arena free").
 *
 * Exit 0 = every case matched.
 */
#include <stdio.h>
#include <windows.h>

int p_arena_free(void);                             /* src/fw.c, patched */

#define MEMMODE 0x0634fcd4u
#define ST_S2   0x01f5d0c8u                          /* src/gx80_state.h */
#define REC_A   (ST_S2 + 0x3d1)                      /* first st_recording() byte */
#define REC_B   (ST_S2 + 0x8f7)                      /* second st_recording() byte */

static int fails;

static int map_page(unsigned long a)
{
    void *p = VirtualAlloc((void *)a, 0x1000, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!p) printf("  WARN  VirtualAlloc(%#lx) failed, GetLastError=%lu\n", a, GetLastError());
    return p != 0;
}

static void put8(unsigned int a, unsigned char v) { *(volatile unsigned char *)a = v; }
static void put32(unsigned int a, unsigned int v) { *(volatile unsigned int *)a = v; }
static unsigned int get32(unsigned int a) { return *(volatile unsigned int *)a; }

static void case_mode(const char *name, unsigned int word, int rec, int want)
{
    put32(MEMMODE, word);
    put8(REC_A, (unsigned char)rec); put8(REC_B, 0);
    int got = p_arena_free();
    printf("  %s  %-22s word=%08x rec=%d -> p_arena_free()=%d (want %d)\n",
           got == want ? "PASS" : "FAIL", name, word, rec, got, want);
    if (got != want) fails++;
}

int main(void)
{
    printf("memmode-test: real src/fw.c, mode word at %#x, S2 at %#x\n", MEMMODE, ST_S2);
    if (!map_page(MEMMODE & ~0xfffu) || !map_page(ST_S2 & ~0xfffu)) {
        printf("memmode-test: FAILED (cannot map the camera pages; cannot run the real code)\n");
        return 2;
    }
    printf("    mode word reads %08x before any write\n", get32(MEMMODE));

    case_mode("photo",      0x04f40194u, 0, 1);
    case_mode("video",      0x05000194u, 0, 1);
    case_mode("playback",   0x05550194u, 0, 0);
    case_mode("unknown 0",  0x00000000u, 0, 0);
    case_mode("unknown ff", 0x00ff0194u, 0, 0);
    case_mode("low half",   0x05000294u, 0, 0);
    case_mode("photo+rec",  0x04f40194u, 1, 0);      /* the && !st_recording() half */
    case_mode("video+rec",  0x05000194u, 1, 0);

    printf("memmode-test: %s (%d failure(s))\n", fails ? "FAILED" : "ok", fails);
    return fails ? 1 : 0;
}
