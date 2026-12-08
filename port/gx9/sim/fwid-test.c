/* fwid-test.c -- run the *patched* src/fwid.h fingerprint logic on the PC, no camera.
 *
 * The header is compiled three times (FWID_MODEL=15 / 12 / 13) because fwid_detect() has one
 * #if branch per model family: the GX9 vector is only read in a model-15 build, the GX80
 * vectors only in a model-12/13 build (reading the wrong model's sites could fault on the
 * camera, so the header forbids it).  One binary per model is therefore the honest shape of
 * this test, and it is exactly what a GX9 / GX80 build does.
 *
 * FWID_READ_WORD(a) is replaced by a memory model: a list of (address, word) pairs.  Any
 * address the test did not load reads 0xdeadbeef, so a build cannot "accidentally" match a
 * vector it was not given.
 *
 * Build (see build-sim.sh):
 *   cc -DCUBE_HOST -DFWID_MODEL=$M -I<tree>/src fwid-test.c -o fwid-test-m$M
 * Exit 0 = every check passed.
 */
#include <stdio.h>
#include <string.h>

static unsigned int g_addr[8], g_word[8];
static int g_n;

static unsigned int mock_read(unsigned int a)
{
    for (int i = 0; i < g_n; i++) if (g_addr[i] == a) return g_word[i];
    return 0xdeadbeefu;
}
#define FWID_READ_WORD(a) mock_read((unsigned int)(a))
#include "fwid.h"                       /* the real, patched header: src/fwid.h */

static int fails;
static void check(int cond, const char *what)
{
    printf("  %s  %s\n", cond ? "PASS" : "FAIL", what);
    if (!cond) fails++;
}

static void load(const unsigned int *addr, const unsigned int *word, int n)
{
    g_n = 0;
    for (int i = 0; i < n; i++) { g_addr[g_n] = addr[i]; g_word[g_n] = word[i]; g_n++; }
}

int main(void)
{
#if NOVA_FW == FWID_GX9_ID
    printf("fwid-test: model %d (DC-GX9 V1.5 vector, FWID_GX9_ADDR[%d])\n", NOVA_FW, FWID_GX9_N);
#else
    printf("fwid-test: model %d (GX80 vector, FWID_ADDR[%d])\n", NOVA_FW, FWID_N);
#endif

#if NOVA_FW == FWID_GX9_ID
    /* 1. the GX9 image words -> 15 */
    load(FWID_GX9_ADDR, FWID_GX9, FWID_GX9_N);
    printf("    words: %08x %08x %08x %08x -> fwid_detect()=%d\n",
           FWID_GX9[0], FWID_GX9[1], FWID_GX9[2], FWID_GX9[3], fwid_detect());
    check(fwid_detect() == 15, "GX9 V1.5 four words -> 15");
    check(fwid_detect_gx9() == 15, "fwid_detect_gx9() wrapper -> 15");

    /* 2. every single-word bit flip -> 0 */
    {
        int all_zero = 1;
        for (int i = 0; i < FWID_GX9_N; i++)
            for (int b = 0; b < 32; b++) {
                unsigned int save = g_word[i];
                g_word[i] = save ^ (1u << b);
                if (fwid_detect() != 0) { all_zero = 0; printf("    flip word %d bit %2d -> %d\n", i, b, fwid_detect()); }
                g_word[i] = save;
            }
        check(all_zero, "128 single-bit flips (4 words x 32) -> 0");
        check(fwid_detect() == 15, "restored words still -> 15");
    }

    /* 3. a GX80 answer must not pass as a GX9: the GX9 sites read 0xdeadbeef */
    load(FWID_ADDR, FWID_V12, FWID_N);
    check(fwid_detect() == 0, "GX80 v1.2 words (GX9 sites unreadable) -> 0");
    load(FWID_ADDR, FWID_V13, FWID_N);
    check(fwid_detect() == 0, "GX80 v1.3 words -> 0");
    /* 4. and an empty/flipped GX9 image -> 0 */
    load(FWID_GX9_ADDR, FWID_GX9, FWID_GX9_N); g_word[3] ^= 1u;
    check(fwid_detect() == 0, "one GX9 word off by one bit -> 0 (inert)");
#else
    /* 1. the GX80 v1.2 words -> 12 */
    load(FWID_ADDR, FWID_V12, FWID_N);
    printf("    V12 words: %08x %08x %08x %08x -> fwid_detect()=%d\n",
           FWID_V12[0], FWID_V12[1], FWID_V12[2], FWID_V12[3], fwid_detect());
    check(fwid_detect() == 12, "GX80 v1.2 four words -> 12");
    /* 2. the v1.3 words -> 13 */
    load(FWID_ADDR, FWID_V13, FWID_N);
    printf("    V13 words: %08x %08x %08x %08x -> fwid_detect()=%d\n",
           FWID_V13[0], FWID_V13[1], FWID_V13[2], FWID_V13[3], fwid_detect());
    check(fwid_detect() == 13, "GX80 v1.3 four words -> 13");
    /* 3. single-bit flips of either vector -> 0 unless they still form the other vector */
    {
        int bad = 0;
        for (int i = 0; i < FWID_N && !bad; i++) {
            unsigned int save = g_word[i];
            g_word[i] = save ^ 1u;
            if (fwid_detect() != 0) { bad = 1; printf("    V13 word %d bit0 flip -> %d (expected 0)\n", i, fwid_detect()); }
            g_word[i] = save;
        }
        check(!bad, "4 single-bit flips of the v1.3 vector -> 0");
        load(FWID_ADDR, FWID_V12, FWID_N); g_word[0] ^= 1u;
        check(fwid_detect() == 0, "v1.2 word 0 bit0 flip -> 0");
    }
    /* 4. the GX9 words at the GX9 addresses are not visible at the GX80 sites -> 0 */
    load(FWID_GX9_ADDR, FWID_GX9, FWID_GX9_N);
    check(fwid_detect() == 0, "GX9 words (GX80 sites unreadable) -> 0");
#endif

    printf("fwid-test: %s (%d failure(s))\n", fails ? "FAILED" : "ok", fails);
    return fails ? 1 : 0;
}
