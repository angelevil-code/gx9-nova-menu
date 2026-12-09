/* plat_nandbak.c -- the platform layer for the factory-partition backup payload.
 *
 * This is navprobe's read-only platform layer with the one store helper (probe_store32) and the
 * memory-poke family REMOVED, plus the raw backup-file writer the backup needs.  What is left:
 *
 *   memcpy/memset      own code (fw.c:36-37)
 *   p_memcpy/p_memset  plat.h contract
 *   p_ticks            fw.c:39  -> sys_ticks (0x04079CE8, gx9.h)
 *   p_peek32           fw.c:40 (volatile load) -- used once, to print the GXLD size word
 *   p_file_read        fw.c:97  -> fs_open(2,0)/fs_read/fs_close          (the card CFG)
 *   nb_log_write       fw.c:112 -> fs_open(1,1)/fs_write/fs_close, 8 KiB chunks
 *   nb_bak_open/write/close     fs_open(1,1) once + sequential fs_write   (the raw partition)
 *
 * NOT implemented on purpose -- a link error is the correct failure mode, and their absence is
 * what "read-only" means structurally:
 *   p_poke8/16/32, probe_store32, p_code_patch, p_call, p_ui_call, p_fopen/p_fseek/p_fsize,
 *   p_file_remove, p_lease/p_unlease, p_scratch, p_log and the display/OSD/key set.
 *
 * The sequential raw write is the pattern out/GX9LDR_RAMDUMP.BIN used on the camera to write
 * 8,253,616 B into a:\GX9RAM.BIN with one fs_open and 8 KiB fs_write calls -- that file is on the
 * operator's desktop, so the "one open, many writes, no seek" assumption is hardware-proven.
 *
 * Style: PAYLOAD-RULES 2 -- indexed byte loops only (clang 23.1.7 miscompiles
 * "while (*s) *p++ = *s++" into a dead loop at -O1 on this box).
 */
#include "plat_gx9.h"
#include "nandbak.h"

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

/* ---- memory: READS ONLY.  There is no store helper in this image at all. ---- */
u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }

/* ---- the card CFG: fw.c:97 semantics (read: fs_open(2,0)) ---- */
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
 * truncates), chunked.  Returns the number of bytes the firmware accepted (0 = could not open, or
 * no progress); every iteration either accepts bytes or breaks. */
u32 nb_log_write(const char *path, const u8 *src, u32 len)
{
    fs_file f;
    u32 off = 0;
    if (!len) return 0;
    if (fs_open(&f, path, 1, 1)) return 0;
    while (off < len) {
        u32 n = len - off;
        int w;
        if (n > 8192u) n = 8192u;
        w = fs_write(&f, src + off, n);
        if (w <= 0) break;
        off += (u32)w;
    }
    fs_close(&f);
    return off;
}

/* ---- the raw partition file: ONE open, sequential writes, one close ----
 * The file is opened with mode 1 (create/write) and truncate, then written front to back in
 * NB_CHUNK pieces; no seek, so it does not depend on fs_seek being mapped. */
static fs_file bakf;
static u32 bopen;

int nb_bak_open(const char *path)
{
    bopen = 0u;
    if (fs_open(&bakf, path, 1, 1)) return 0;
    bopen = 1u;
    return 1;
}

int nb_bak_write(const u8 *src, u32 len)
{
    if (!bopen) return 0;
    return fs_write(&bakf, src, len);
}

void nb_bak_close(void)
{
    if (bopen) { fs_close(&bakf); bopen = 0u; }
}
