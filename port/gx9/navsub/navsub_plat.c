/* navsub_plat.c -- the platform layer for navsub: the smallest subset this experiment needs.
 *
 * The read/file half is a direct transcription of navprobe2's probe_plat.c, which in turn is
 * navv5's plat_gx9.c (the build that ran on the camera):
 *   memcpy/memset          fw.c:36-37 (the compiler emits calls to these)
 *   p_ticks                fw.c:39  -> sys_ticks
 *   p_peek32/16/8          fw.c:40-42 (volatile loads)
 *   p_file_read            fw.c:97  -> fs_open(2,0)/fs_read/fs_close
 *   ns_log_write           fw.c:112 -> fs_open(1,1)/fs_write/fs_close, 8 KiB chunks
 *   p_call                 fw.c:82  -> the generic firmware call (no address of its own)
 *   ns_store32             fw.c:74-76 semantics, but ONE named helper.  Every camera-memory store
 *                          in this image goes through it; navsub.c calls it only from the write
 *                          path, and check_navsub.py audits the call sites from the disassembly.
 *
 * NOT implemented on purpose (a link error is the correct failure mode): p_code_patch, p_ui_call,
 * p_scratch, p_lease/p_unlease, p_key_*, and every display/OSD helper.  The payload never branches
 * to 0x0480A442 (swap funnel), 0x03E9F098 (near-stub slot) or 0x03E9F0C8 (OSDOFF trampoline).
 *
 * Style: PAYLOAD-RULES 2 -- indexed byte loops only (clang 23.1.7 miscompiles
 * "while (*s) *p++ = *s++" into a dead loop at -O1 on this box).
 */
#include "plat_gx9.h"
#include "navsub.h"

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

/* ---- memory: READS (any camera address), plus the ONE named store helper ------------------
 * p_peek32/16/8 exactly as fw.c:40-42.  There is no p_poke8/16/32 in this image: if the payload
 * ever needs a store it must call ns_store32(), so "which code can write camera memory" has a
 * one-line answer and the static checker can enumerate it. */
u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }

void ns_store32(u32 addr, u32 v) { *(volatile u32 *)addr = v; }

/* ---- generic firmware call (fw.c:82 p_call): no address of its own ----
 * navsub.c calls it with the Thumb bit already OR'ed into the function address
 * (0x0413F891 gate, 0x04270043 dispatcher, 0x0432688C ARM dcache_clean); PAYLOAD-RULES 9. */
u32 p_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    return ((u32 (*)(u32, u32, u32, u32))fn)(a0, a1, a2, a3);
}

/* ---- files: fw.c:97 semantics (read: fs_open(2,0)) ---- */
int p_file_read(const char *path, void *dst, u32 max)
{
    fs_file f;
    int n;
    if (fs_open(&f, path, 2, 0)) return -1;
    n = fs_read(&f, dst, max);
    fs_close(&f);
    return n;                                     /* bytes, or the firmware's 0x8000xxxx error */
}

/* The log write: fw.c:112 semantics with the truncate-write contract of PAYLOAD-RULES 8 (mode 1,1
 * truncates), chunked.  Returns the number of bytes accepted; never loops forever (every
 * iteration either accepts bytes or breaks). */
u32 ns_log_write(const char *path, const u8 *src, u32 len)
{
    fs_file f;
    u32 off = 0;
    if (!len) return 0;
    if (fs_open(&f, path, 1, 1)) return 0;
    while (off < len) {
        u32 n = len - off;
        int w;
        if (n > NS_LOG_CHUNK) n = NS_LOG_CHUNK;
        w = fs_write(&f, (const void *)(src + off), n);
        if (w <= 0) break;
        off += (u32)w;
    }
    fs_close(&f);
    return off;
}
