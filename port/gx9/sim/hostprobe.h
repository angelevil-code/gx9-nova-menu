/* hostprobe.h -- shared plumbing for the port/gx9/sim deep probes (patches 31/32/33/34 + rom_desc).
 *
 * The probes execute the *real* source text of the patched files (gen-host-probes.py copies the
 * functions verbatim into out/sim/work/gx9/gen/*.h).  What they must never do is touch the camera,
 * so every absolute address a probe runs at is a page this header maps with VirtualAlloc.
 *
 * Every check prints "PASS"/"FAIL"; main() returns 1 if anything failed, so build-sim.sh --all goes
 * red on a single mismatch.  `--gate-selftest` makes a probe exit 1 *on purpose*: build-sim.sh runs
 * that once per probe to prove the harness can fail at all (a green run is not vacuous).
 */
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <windows.h>

static int g_fails;
static int g_checks;

static void check(int cond, const char *fmt, ...)
{
    char msg[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    printf("  %s  %s\n", cond ? "PASS" : "FAIL", msg);
    g_checks++;
    if (!cond) g_fails++;
}

/* a check that is expected to FAIL (the negative side of a comparison): the probe passes when the
 * code under test rejects the input.  Named differently so a red run is unambiguous. */
static void check_reject(int cond, const char *fmt, ...)
{
    char msg[448];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    printf("  %s  %s (must be rejected)\n", cond ? "PASS" : "FAIL", msg);
    g_checks++;
    if (!cond) g_fails++;
}

static void summary(const char *name)
{
    printf("%s: %d check(s), %d failure(s) -> %s\n", name, g_checks, g_fails, g_fails ? "FAILED" : "ok");
}

/* --gate-selftest: a real red path, run by build-sim.sh once per probe. */
static int gate_requested(int argc, char **argv)
{
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--gate-selftest")) return 1;
    return 0;
}

static int gate_finish(int gate)
{
    if (gate) {
        printf("  gate  --gate-selftest: forcing exit 1 to prove this probe's red path\n");
        return 1;
    }
    return g_fails ? 1 : 0;
}

static unsigned char *read_file(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    if (!f) {
        printf("  WARN  cannot open %s\n", path);
        return 0;
    }
    if (fseek(f, 0, SEEK_END)) { fclose(f); return 0; }
    long n = ftell(f);
    rewind(f);
    unsigned char *b = (unsigned char *)malloc((size_t)n ? (size_t)n : 1);
    if (!b) { fclose(f); return 0; }
    size_t got = fread(b, 1, (size_t)n, f);
    fclose(f);
    *len = got;
    return b;
}

/* Reserve `addr` (page aligned down) .. +size read/write, exactly once, at the camera address. */
static int map_pages(unsigned int addr, unsigned int size)
{
    unsigned int base = addr & ~0xfffu;
    void *p = VirtualAlloc((void *)(ULONG_PTR)base, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!p) {
        printf("  WARN  VirtualAlloc(%#x, %#x) failed, GetLastError=%lu\n", base, size, GetLastError());
        return 0;
    }
    return 1;
}

static unsigned int rd32le(const unsigned char *p) { return (unsigned int)p[0] | (unsigned int)p[1] << 8 | (unsigned int)p[2] << 16 | (unsigned int)p[3] << 24; }
static unsigned int rd16le(const unsigned char *p) { return (unsigned int)p[0] | (unsigned int)p[1] << 8; }
