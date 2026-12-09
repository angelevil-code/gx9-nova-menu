/* plat_navset.c -- the platform layer for navset: the smallest plat.h subset this payload uses.
 *
 * The read half is copied from navprobe's proven probe_plat.c (which in turn is a transcription of
 * navv5's plat_gx9.c, the build that ran on the camera):
 *   memcpy/memset      fw.c:36-37 (the compiler emits calls to these)
 *   p_memcpy/p_memset  plat.h
 *   p_ticks            fw.c:39  -> sys_ticks (0x04079CE8, gx9.h)
 *   p_peek32/16/8      fw.c:40-42 (volatile loads)
 *   p_file_read        fw.c:97  -> fs_open(2,0)/fs_read/fs_close
 *   navset_log_write   fw.c:112 -> fs_open(1,1)/fs_write/fs_close, 8 KiB chunks
 *
 * The write half is deliberately the SMALLEST possible: three poke helpers and one generic call.
 * No p_code_patch, no p_ui_call, no cache routine, no flash write, no display/OSD/key helper.
 * Every camera store in this image happens through p_poke8/16/32, and navset.c calls them from
 * exactly one function (recipe) -- check_navset.py asserts that from the disassembly.
 *
 * Style: PAYLOAD-RULES 2 -- indexed byte loops only (clang 23.1.7 miscompiles
 * "while (*s) *p++ = *s++" into a dead loop at -O1 on this box).
 */
#include "plat_gx9.h"
#include "navset.h"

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

/* ---- memory: READS (any camera address) + the three pokes the recipe needs -----------------
 * p_peek32/16/8 exactly as fw.c:40-42.  p_poke32/16/8 exactly as fw.c:74-76; navset.c's recipe()
 * is their only caller, and it writes G_BLOCK's five fields and nothing else. */
u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v) { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v) { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)   { *(volatile u8 *)a = v; }

/* ---- generic firmware call (fw.c:82 p_call): no address of its own ----
 * The ONLY call site in this image is menu_call(), which passes FW_DISPATCH | 1 (Thumb bit set,
 * PAYLOAD-RULES 9).  check_navset.py asserts the odd operand and the two callers. */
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

/* The log write: fw.c:112 semantics with the truncate-write contract of PAYLOAD-RULES 8 (mode
 * 1,1 truncates), chunked because the log is a few KiB.  Returns the number of bytes accepted by
 * the firmware (0 = could not open, or no progress); never loops forever: every iteration either
 * accepts bytes or breaks.
 */
u32 navset_log_write(const char *path, const u8 *src, u32 len)
{
    fs_file f;
    u32 off = 0;
    if (!len) return 0;
    if (fs_open(&f, path, 1, 1)) return 0;
    while (off < len) {
        u32 n = len - off;
        int w;
        if (n > NAVSET_LOG_CHUNK) n = NAVSET_LOG_CHUNK;
        w = fs_write(&f, (const void *)(src + off), n);
        if (w <= 0) break;
        off += (u32)w;
    }
    fs_close(&f);
    return off;
}
