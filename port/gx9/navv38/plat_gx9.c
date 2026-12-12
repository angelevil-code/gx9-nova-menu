/* plat_gx9.c -- GX9 implementations of the NOVA platform layer (plat.h), see plat_gx9.h.
 *
 * Style notes (all inherited from the payload rules, port/gx9/PAYLOAD-RULES.md):
 *   - no libc, no VFP/NEON: byte loops are written as indexed loops, never as
 *     "while (*s) *p++ = *s++" (rule 2: clang 23.1.7 miscompiles that to a dead loop at -O1/-O2);
 *   - every firmware call goes through the resolved entry in port/gx9/sdk/gx9.h;
 *   - file I/O failures are returned, never retried, never fatal.
 *
 * The only NOVA logic dropped on purpose is fw.c's nova_fs_ok() guard (no file I/O while the
 * camera records). It needs st_recording() from gx80_state.h, which has 26 unresolved GX9
 * addresses; our payload runs from the card loader at mount time, before any recording exists.
 * reports/nova-display-port.md 5.3 lists this as a risk, not as a silent removal.
 */
#include "plat_gx9.h"

/* ---- libc bits the compiler may emit calls to (fw.c:36-37 does the same) ---- */
void *memcpy(void *d, const void *s, unsigned n)
{
    u8 *a = (u8 *)d; const u8 *b = (const u8 *)s;
    for (unsigned i = 0; i < n; i++) a[i] = b[i];
    return d;
}
void *memset(void *d, int c, unsigned n)
{
    u8 *a = (u8 *)d; u8 v = (u8)c;
    for (unsigned i = 0; i < n; i++) a[i] = v;
    return d;
}

void *p_memcpy(void *d, const void *s, u32 n) { return memcpy(d, s, n); }
void *p_memset(void *d, int c, u32 n) { return memset(d, c, n); }

/* ---- time: fw.c:39 p_ticks -> sys_ticks (ms since boot) ---- */
u32 p_ticks(void) { return sys_ticks(); }

/* ---- memory: fw.c:40-42 / 74-76 (volatile accessors, identical semantics) ---- */
u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v) { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v) { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)   { *(volatile u8 *)a = v; }

/* ---- files: fw.c:97-131 semantics, GX9 fs_* entries from gx9.h ----
 *
 * navv16 makes the two failure kinds DISTINGUISHABLE, because the fuse must not confuse
 * "there is no file" with "the file is there but unreadable" (red team A11):
 *    p_file_read  -2 = fs_open failed (no file / no card)   -3 = fs_read failed (I/O error)
 *    p_file_write -2 = fs_open failed   -3 = fs_write short/failed   -4 = fs_close failed
 * The negative codes stay negative, so every existing caller's "< 0" test keeps working; only
 * navv16's fuse.c interprets the exact value.  fs_close()'s return is now part of the verdict:
 * discarding it was the root cause the red team called A8. */
int p_file_read(const char *path, void *dst, u32 max)
{
    fs_file f;
    int n;
    if (fs_open(&f, path, 2, 0)) return -2;       /* 2,0 = read; open failed */
    n = fs_read(&f, dst, max);
    (void)fs_close(&f);
    if (n < 0) return -3;                         /* the firmware's 0x8000xxxx read error */
    return n;
}
int p_file_write(const char *path, const void *src, u32 len)
{
    fs_file f;
    int n, c;
    if (fs_open(&f, path, 1, 1)) return -2;       /* 1,1 = write/create (truncates, rule 8) */
    n = fs_write(&f, src, len);
    c = fs_close(&f);
    if (n != (int)len) return -3;                 /* short write: the data is NOT on the card */
    if (c != 0) return -4;                        /* close failed: durability is NOT proven */
    return (int)len;
}
int p_file_remove(const char *path) { return fs_remove(path) == 0 ? 0 : -1; }

static fs_file g_stream;
static int g_stream_open;
int p_fopen(const char *path)
{
    if (g_stream_open) { fs_close(&g_stream); g_stream_open = 0; }
    if (fs_open(&g_stream, path, 2, 0)) return -1;
    g_stream_open = 1;
    return 0;
}
int p_fread(void *dst, u32 len) { return g_stream_open ? fs_read(&g_stream, dst, len) : -1; }
void p_fclose(void) { if (g_stream_open) { fs_close(&g_stream); g_stream_open = 0; } }
int p_fseek(u32 off)
{
    if (!g_stream_open) return -1;
    long long r = fs_seek(&g_stream, 0, (long long)off, 0);
    return (u32)r == off && (u32)((unsigned long long)r >> 32) == 0 ? 0 : -1;
}
int p_fsize(void)
{
    if (!g_stream_open) return -1;
    long long r = fs_seek(&g_stream, 0, 0, 2);    /* fw.c:146: whence 2 = end */
    if ((u32)((unsigned long long)r >> 32) != 0 || (u32)r >= 0x80000000u) return -1;
    if (p_fseek(0)) return -1;
    return (int)(u32)r;
}

/* ---- generic firmware call (fw.c:82 p_call): no address of its own ---- */
u32 p_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    return ((u32 (*)(u32, u32, u32, u32))fn)(a0, a1, a2, a3);
}

/* ---- debug print: fw.c:84 is a no-op on the camera as well ---- */
void p_log(const char *s) { (void)s; }

#ifdef PLAT_GX9_ALLOW_UNPORTED
/* Explicit failures, never fake successes. Only compiled with -DPLAT_GX9_ALLOW_UNPORTED. */
int  p_ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3) { (void)fn; (void)a0; (void)a1; (void)a2; (void)a3; return -1; }
int  p_cinelike(int on) { (void)on; return -1; }
int  p_touch_enable(int on) { (void)on; return -1; }
void p_key_inject(u32 m) { (void)m; }
void p_block_flip(int on) { (void)on; }
int  p_plain_shooting(void) { return -1; }
void p_state_text(int what, char *dst) { (void)what; if (dst) dst[0] = 0; }
int  p_recording(void) { return -1; }
int  p_battery_bars(void) { return -1; }
void *p_scratch(u32 *len) { if (len) *len = 0; return 0; }
int  p_arena_free(void) { return 0; }
int  p_ip_hook(int on) { (void)on; return -1; }
u32  p_ip_calls(void) { return 0; }
void p_code_patch(u32 addr, const u8 *bytes, u32 n) { (void)addr; (void)bytes; (void)n; }  /* never a no-op success: callers only use it to patch */
void *p_lease(u32 size) { (void)size; return 0; }
void p_unlease(void *p) { (void)p; }
#endif
