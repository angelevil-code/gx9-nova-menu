/* probe_plat.c -- the READ-ONLY platform layer for navprobe.
 *
 * navv5's plat_gx9.c implements the whole plat.h contract, including p_poke8/16/32 and
 * p_code_patch.  A read-only probe must not even link those: this file is the same contract with
 * the write half deleted, so "the payload cannot write camera memory" is a property of the image
 * (the symbols do not exist, check_navprobe.py asserts that) and not merely of the call graph.
 *
 * Everything kept here is a direct transcription of port/gx9/navv5/plat_gx9.c, which ran on the
 * camera:
 *   memcpy/memset          fw.c:36-37 (the compiler emits calls to these)
 *   p_memcpy/p_memset      plat.h
 *   p_ticks                fw.c:39  -> sys_ticks (0x04079CE8, gx9.h)
 *   p_peek32/16/8          fw.c:40-42 (volatile loads)
 *   p_file_read            fw.c:97  -> fs_open(2,0)/fs_read/fs_close
 *   probe_log_write        fw.c:112 -> fs_open(1,1)/fs_write/fs_close, 8 KiB chunks
 *
 * NOT implemented on purpose (a link error is the correct failure mode):
 *   p_poke8/16/32, p_code_patch, p_call, p_ui_call, p_fopen/p_fread/p_fclose/p_fseek/p_fsize,
 *   p_file_remove, p_lease/p_unlease, p_scratch, p_log and the whole display/OSD/key set.
 *
 * Style: PAYLOAD-RULES 2 -- indexed byte loops only (clang 23.1.7 miscompiles
 * "while (*s) *p++ = *s++" into a dead loop at -O1 on this box).
 */
#include "plat_gx9.h"
#include "probe.h"

void *memcpy(void *d, const void *s, unsigned n)
{
    u8 *a = (u8 *)d; const u8 *b = (const u8 *)s;
    unsigned i;
    for (i = 0; i < n; i++) a[i] = b[i];
    return d;
}

void *memset(void *d, int c, unsigned n)
{
    u8 *a = (u8 *)d; u8 v = (u8)c;
    unsigned i;
    for (i = 0; i < n; i++) a[i] = v;
    return d;
}

void *p_memcpy(void *d, const void *s, u32 n) { return memcpy(d, s, n); }
void *p_memset(void *d, int c, u32 n) { return memset(d, c, n); }

/* ---- time: fw.c:39 p_ticks -> sys_ticks (ms since boot) ---- */
u32 p_ticks(void) { return sys_ticks(); }

/* ---- memory: READS ONLY, plus ONE explicitly named store -------------------------------
 * p_peek32/16/8 exactly as fw.c:40-42.  There is no p_poke8/16/32 in this image.
 *
 * probe_store16 is the single store helper the payload links, and it exists only for the optional
 * My Menu LIST experiment (MYMENU=1, default 0).  v3 calls it from mymenu_put() only -- the two
 * bytes at 0x0613B9F4 that tell the firmware "My Menu item 1 = i.Dynamic"; mymenu_put() is called
 * from mymenu_try() (install + at most one re-write) and mymenu_restore() (revert) only.
 * check_navprobe3.py asserts the only `strh` in the image is this one, that it is called from
 * exactly that one function, and the unicorn test audits EVERY write in the firmware window (the
 * only address it may ever touch is 0x0613B9F4, 2 bytes).  Keeping the store in one named function
 * is the point: "which code can write camera memory" has a one-line answer.
 */
u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }

void probe_store16(u32 addr, u16 v) { *(volatile u16 *)addr = v; }

/* ---- files: fw.c:97 semantics (read: fs_open(2,0)) ---- */int p_file_read(const char *path, void *dst, u32 max)
{
    fs_file f;
    int n;
    if (fs_open(&f, path, 2, 0)) return -1;
    n = fs_read(&f, dst, max);
    fs_close(&f);
    return n;                                     /* bytes, or the firmware's 0x8000xxxx error */
}

/* The log write: fw.c:112 semantics with the truncate-write contract of PAYLOAD-RULES 8 (mode
 * 1,1 truncates), but chunked because one dump is ~28 KiB.  The chunk size and the "write until
 * it stops accepting bytes" loop are the ones out/GX9LDR_RAMDUMP.BIN used on the camera to write
 * 320 KiB.  Returns the number of bytes accepted by the firmware (0 = could not open, or no
 * progress); never loops forever: every iteration either accepts bytes or breaks.
 */
u32 probe_log_write(const char *path, const u8 *src, u32 len)
{
    fs_file f;
    u32 off = 0;
    if (!len) return 0;
    if (fs_open(&f, path, 1, 1)) return 0;
    while (off < len) {
        u32 n = len - off;
        int w;
        if (n > PROBE_LOG_CHUNK) n = PROBE_LOG_CHUNK;
        w = fs_write(&f, src + off, n);
        if (w <= 0) break;
        off += (u32)w;
    }
    fs_close(&f);
    return off;
}
