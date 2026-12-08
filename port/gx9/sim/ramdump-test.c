/* ramdump-test.c -- run the patched src/ramdump.c on the PC against a memory card model.
 *
 * The module was written with a host-test seam (`RAMDUMP_HOST_TEST` + ramdump_set_plat), so this
 * test links the real ramdump.c, installs a file-system model instead of the camera's fs_* calls,
 * and lets the real protocol run:
 *
 *     no a:\GX9DUMP   -> ONE read-open, nothing else (status RD_NO_MARKER)
 *     marker present  -> GX9RAM.BIN (16 B header + 13x {8 B block header + payload}),
 *                        marker removed, GX9RAM.LOG written
 *     ticks past 20 s -> RD_TIMEOUT, header rewritten with the complete blocks, GX9RAM.ERR
 *
 * What is checked (the "block table layout / CRC" part of the task):
 *   1. the 13 block headers in the file are exactly the 13 rows of out/ramdump_plan.tsv
 *      (address + size, in file order) -- the TSV is the independent artifact, generated from the
 *      real RAM readbacks, so this is not a comparison of the code against itself;
 *   2. plan_crc in the file header is CRC-32/IEEE (reflected 0xedb88320, init/xor 0xffffffff) over
 *      the 8-byte block headers, recomputed here from the file bytes;
 *   3. the payload of every block is the byte pattern this test wrote into the mapped page, i.e.
 *      RAM was copied from the planned address and not from somewhere else;
 *   4. file size = 16 + sum(8 + size); the marker is gone afterwards; the .LOG says ok;
 *   5. the stopped-dump path: block_count and plan_crc describe exactly the complete blocks.
 *
 * Usage: ramdump-test <out/ramdump_plan.tsv>      exit 0 = every check passed.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>

#define RAMDUMP_HOST_TEST 1
#include "ramdump.h"

static unsigned char pat(unsigned int a);            /* defined with the helpers below */

/* ------------------------------------------------------------------ card model */
#define MAXF 8
typedef struct { char path[64]; unsigned char *buf; unsigned len, cap, pos; int used; } mfile;
static mfile files[MAXF];
static int marker_present = 1, open_writes, marker_reads;
static unsigned long tick_ms, tick_step;

static mfile *slot(const char *p)
{
    for (int i = 0; i < MAXF; i++) if (files[i].used && !strcmp(files[i].path, p)) return &files[i];
    for (int i = 0; i < MAXF; i++) if (!files[i].used) {
        memset(&files[i], 0, sizeof files[i]);
        files[i].used = 1; snprintf(files[i].path, sizeof files[i].path, "%s", p);
        return &files[i];
    }
    return 0;
}
static mfile *find(const char *p) { for (int i = 0; i < MAXF; i++) if (files[i].used && !strcmp(files[i].path, p)) return &files[i]; return 0; }

static int m_marker(const char *p) { marker_reads++; return marker_present && !strcmp(p, "a:\\GX9DUMP"); }
static int m_open(void **fh, const char *p)
{
    open_writes++;
    mfile *f = slot(p); if (!f) return -1;
    f->len = 0; f->pos = 0; *fh = f; return 0;
}
static int m_write(void *fh, const void *b, u32 n)
{
    mfile *f = fh;
    if (f->pos + n > f->cap) { unsigned nc = (f->pos + n) * 2 + 256; unsigned char *nb = realloc(f->buf, nc); if (!nb) return -1; f->buf = nb; f->cap = nc; }
    memcpy(f->buf + f->pos, b, n); f->pos += n; if (f->pos > f->len) f->len = f->pos;
    return (int)n;
}
static int m_seek0(void *fh) { ((mfile *)fh)->pos = 0; return 0; }
static int m_close(void *fh) { (void)fh; return 0; }
static int m_remove(const char *p)
{
    if (!strcmp(p, "a:\\GX9DUMP")) { marker_present = 0; return 0; }
    mfile *f = find(p); if (f) f->used = 0; return 0;
}
static u32 m_ticks(void) { tick_ms += tick_step; return (u32)tick_ms; }
/* RAM model: the module asks for (dst, addr, len); the page contents are a pure function of the
 * address, so "the payload equals the RAM at that address" is checkable after the fact. */
static void m_read(void *dst, u32 addr, u32 len)
{
    unsigned char *d = dst;
    for (u32 i = 0; i < len; i++) d[i] = pat(addr + i);
}

static const ramdump_plat PLAT = { m_marker, m_open, m_write, m_seek0, m_read, m_close, m_remove, m_ticks };

/* ------------------------------------------------------------------ helpers */
static int fails;
static int check(int cond, const char *fmt, ...);

static unsigned int crc32_ieee(const unsigned char *p, unsigned n)
{
    unsigned int c = 0xffffffffu;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xedb88320u & (unsigned)(-(int)(c & 1u)));
    }
    return ~c;
}
static unsigned int le32(const unsigned char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (unsigned)p[3] << 24; }
static unsigned char pat(unsigned int a) { return (unsigned char)(a ^ (a >> 8) ^ (a >> 16) ^ 0x5a); }

typedef struct { unsigned addr, size; } plan_t;
static plan_t plan[32]; static int plan_n;

static int load_plan(const char *tsv)
{
    FILE *f = fopen(tsv, "r");
    if (!f) { printf("  FAIL  cannot open %s\n", tsv); return -1; }
    char line[1024];
    while (fgets(line, sizeof line, f)) {
        unsigned a, s;
        if (sscanf(line, "0x%x\t0x%x", &a, &s) == 2 && plan_n < 32) { plan[plan_n].addr = a; plan[plan_n].size = s; plan_n++; }
    }
    fclose(f);
    return plan_n;
}

static void reset_card(int marker)
{
    for (int i = 0; i < MAXF; i++) { free(files[i].buf); memset(&files[i], 0, sizeof files[i]); }
    marker_present = marker; open_writes = 0; marker_reads = 0; tick_ms = 0; tick_step = 0;
}

/* ------------------------------------------------------------------ tests */
static void test_no_marker(void)
{
    printf("-- no a:\\GX9DUMP: the dump must not touch the card\n");
    reset_card(0);
    ramdump_run();
    ramdump_result r = ramdump_get_result();
    check(r.status == RD_NO_MARKER, "status = RD_NO_MARKER (got %u)", r.status);
    check(marker_reads == 1, "exactly one read-open of the marker (got %d)", marker_reads);
    check(open_writes == 0, "no file was created (got %d opens)", open_writes);
}

static void test_full(void)
{
    unsigned total = 0;
    for (int i = 0; i < plan_n; i++) total += 8 + plan[i].size;
    printf("-- marker present: full dump, %d blocks / %u B payload / %u B file\n", plan_n, total - 8u * (unsigned)plan_n, total + 16u);
    reset_card(1);
    ramdump_run();
    ramdump_result r = ramdump_get_result();
    check(r.status == RD_OK, "status = RD_OK (got %u)", r.status);
    check(r.blocks_done == (u32)plan_n, "blocks_done = %d (got %u)", plan_n, r.blocks_done);
    check(r.blocks_plan == (u32)plan_n, "blocks_plan = %d (got %u)", plan_n, r.blocks_plan);
    check(marker_present == 0, "the marker was removed");

    mfile *bin = find("a:\\GX9RAM.BIN");
    if (!check(bin != 0, "a:\\GX9RAM.BIN was written")) return;

    unsigned want = 16;
    for (int i = 0; i < plan_n; i++) want += 8 + plan[i].size;
    check(bin->len == want, "file size = 16 + sum(8+size) = %u (got %u)", want, bin->len);

    check(memcmp(bin->buf, "GXRAM", 5) == 0, "magic 'GXRAM'");
    check(bin->buf[5] | bin->buf[6] << 8, "version = %u (u16 at 5)", bin->buf[5] | bin->buf[6] << 8);
    check(le32(bin->buf + 8) == (unsigned)plan_n, "header block_count = %d (got %u)", plan_n, le32(bin->buf + 8));

    /* 1. layout: the block headers must be exactly out/ramdump_plan.tsv */
    unsigned off = 16, bad_layout = 0, bad_payload = 0;
    for (int i = 0; i < plan_n; i++) {
        unsigned a = le32(bin->buf + off), s = le32(bin->buf + off + 4);
        if (a != plan[i].addr || s != plan[i].size) { bad_layout++; printf("  FAIL  block %d = %#x+%#x, plan says %#x+%#x\n", i, a, s, plan[i].addr, plan[i].size); }
        off += 8;
        for (unsigned k = 0; k < s && off + k < bin->len; k++) if (bin->buf[off + k] != pat(a + k)) { bad_payload++; break; }
        off += s;
    }
    check(bad_layout == 0, "13 block headers match out/ramdump_plan.tsv (addr,size,order)");
    check(bad_payload == 0, "every block payload is the RAM pattern at its own address");

    /* 2. CRC over the block headers, recomputed from the file bytes */
    {
        unsigned char *h = malloc(8 * plan_n); unsigned n = 0;
        for (unsigned o = 16, i = 0; i < (unsigned)plan_n; o += 8 + le32(bin->buf + o + 4), i++) { memcpy(h + 8 * i, bin->buf + o, 8); n += 8; }
        unsigned crc = crc32_ieee(h, n);
        free(h);
        check(le32(bin->buf + 12) == crc, "header plan_crc = CRC-32 over the %u-byte block header run = %08x (got %08x)",
              n, crc, le32(bin->buf + 12));
        check(r.crc == crc, "ramdump_get_result().crc agrees with the file header (%08x vs %08x)", r.crc, crc);
    }

    /* 3. log written, error file absent */
    mfile *log = find("a:\\GX9RAM.LOG");
    check(log != 0, "a:\\GX9RAM.LOG was written");
    if (log) { int has = 0; for (unsigned i = 0; i + 3 < log->len; i++) if (!memcmp(log->buf + i, "ok ", 3)) has = 1;
               check(has, "the log says ok (%.*s)", (int)(log->len > 60 ? 60 : log->len), (char *)log->buf); }
    check(find("a:\\GX9RAM.ERR") == 0, "no a:\\GX9RAM.ERR after a complete dump");
}

static void test_timeout(void)
{
    printf("-- 20 s limit: stopped dump keeps only complete blocks, header must say so\n");
    reset_card(1);
    tick_step = 3000;                       /* one tick call per block header / chunk -> ~4 blocks */
    ramdump_run();
    ramdump_result r = ramdump_get_result();
    check(r.status == RD_TIMEOUT, "status = RD_TIMEOUT (got %u)", r.status);
    check(r.blocks_done > 0 && r.blocks_done < (u32)plan_n, "stopped inside the plan (%u of %d blocks)", r.blocks_done, plan_n);
    mfile *bin = find("a:\\GX9RAM.BIN");
    if (check(bin != 0, "the partial a:\\GX9RAM.BIN exists")) {
        check(le32(bin->buf + 8) == r.blocks_done, "header block_count = blocks_done = %u (got %u)", r.blocks_done, le32(bin->buf + 8));
        unsigned char *h = malloc(8 * (r.blocks_done + 1)); unsigned n = 0;
        for (unsigned o = 16, i = 0; i < r.blocks_done; o += 8 + le32(bin->buf + o + 4), i++) { memcpy(h + 8 * i, bin->buf + o, 8); n += 8; }
        unsigned crc = crc32_ieee(h, n); free(h);
        check(le32(bin->buf + 12) == crc, "header plan_crc describes only the %u complete block(s) (%08x)", r.blocks_done, crc);
    }
    mfile *err = find("a:\\GX9RAM.ERR");
    check(err != 0, "a:\\GX9RAM.ERR was written");
    if (err) { int has = 0; for (unsigned i = 0; i + 7 < err->len; i++) if (!memcmp(err->buf + i, "timeout", 7)) has = 1;
               check(has, "the error file says timeout (%.*s)", (int)(err->len > 60 ? 60 : err->len), (char *)err->buf); }
    check(marker_present == 0, "the marker is removed even after a stop (one attempt per marker)");
}

int main(int argc, char **argv)
{
    const char *tsv = argc > 1 ? argv[1] : "out/ramdump_plan.tsv";
    printf("ramdump-test: real src/ramdump.c + plan %s\n", tsv);
    if (load_plan(tsv) <= 0) return 2;
    { unsigned tot = 0; for (int i = 0; i < plan_n; i++) tot += plan[i].size; printf("   plan: %d blocks, %u B payload\n", plan_n, tot); }
    ramdump_set_plat(&PLAT);
    test_no_marker();
    test_full();
    test_timeout();
    printf("ramdump-test: %s (%d failure(s))\n", fails ? "FAILED" : "ok", fails);
    return fails ? 1 : 0;
}

/* minimal variadic check(): declared above */
static int check(int cond, const char *fmt, ...)
{
    va_list ap;
    printf("  %s  ", cond ? "PASS" : "FAIL");
    va_start(ap, fmt); vprintf(fmt, ap); va_end(ap);
    printf("\n");
    if (!cond) fails++;
    return cond;
}
