/* plane_host.c -- emulated firmware memory + a model of the plane-source API.
 *
 * The model of host_plane_call() is a transcription of what emu_plane.py *measured*
 * on the real firmware body at 0x0405F850:
 *
 *   C[0x00] = driver base value (0x0406E602(out))
 *   C[0x04] = s->out
 *   C[0x08] = s->sel
 *   C[0x0c] = s->addr
 *   C[0x10] = s->addr                       (out 0; out 1 adds s->stride)
 *   C[0x14] = (s->stride + 0x3F) >> 6
 *   C[0x18] = s->hsize
 *   C[0x1c] = s->vsize                      (out 1 halves it)
 *   C[0x20] = s->hpos + dx
 *   C[0x24] = s->vpos + dy
 *   C[0x28] = s->vpos + dy
 *   C[0x38] = 0x2D, C[0x3C] = 0, C[0x40] = 1   (fixed defaults, see 0x0405F90C)
 *   slot    = map(s->sel) : 6->0, 18->1, 19->2, 20->3
 *   table   = 0x05F8D890 + slot*0x44        (output 0)
 *   return  : 0 on success, 4 when an enter() would have failed
 *
 * check_plane.py runs both this model and the real emulator on the same
 * descriptors and diffs the resulting config words.
 */
#include <string.h>

#include "plane_host.h"

#define LIT_BASE     PLANE_TABLE_LIT
#define LIT_BYTES   0x1000u
#define LIT_RAM     0x0405F000u          /* where the literal's page is mapped */

#define TBL_RAM     (PLANE_TABLE_BASE & ~0xFFFu)   /* 0x05F8D000 */
#define TBL_BYTES   0x2000u
#define TBL_FIRST   (PLANE_TABLE_BASE - TBL_RAM)   /* 0x890 */

#define FB_RAM      FB_BASE
static u32 fb[FB_BYTES / 4u];

static u32 lit_word;
static u32 tbl[TBL_BYTES / 4u];

static u32 writes, bad_writes, read_faults, opens;
static u32 sleeps, flushes, flush_bytes, flush_base;
static u32 plane_calls, plane_real_calls;
static plane_src last_desc;
static int plane_rc;
static u32 repoint_at_sleep, repoint_addr;

static char logbuf[8192];
static u32 loglen;
static char logpath[64];
static int fs_denied;

/* dx/dy the driver adds to hpos/vpos -- fixed values so tests can assert them */
#define MODEL_DX 0x11u
#define MODEL_DY 0x22u
#define MODEL_DRVBASE 0x12340000u

static int in_table(u32 a, u32 n)
{
    return a >= TBL_RAM && a + n <= TBL_RAM + TBL_BYTES && ((a | n) & 3u) == 0u;
}
static int in_fb(u32 a, u32 n)
{
    return a >= FB_RAM && a + n <= FB_RAM + FB_BYTES && ((a | n) & 3u) == 0u;
}
u32 host_rd32(u32 a)
{
    if (a == LIT_BASE) return lit_word;
    if (in_table(a, 4)) return tbl[(a - TBL_RAM) / 4u];
    if (in_fb(a, 4)) return fb[(a - FB_RAM) / 4u];
    read_faults++;
    return 0xDEADBEEFu;
}

void host_wr32(u32 a, u32 v)
{
    if (in_table(a, 4)) { tbl[(a - TBL_RAM) / 4u] = v; writes++; return; }
    if (in_fb(a, 4)) { fb[(a - FB_RAM) / 4u] = v; writes++; return; }
    bad_writes++;
}

void host_sleep(u32 ms)
{
    sleeps++;
    (void)ms;
    /* model the firmware re-pointing the plane asynchronously while we hold it */
    if (repoint_at_sleep && sleeps == repoint_at_sleep) tbl[TBL_FIRST / 4u + C_ADDR] = repoint_addr;
}

void host_clean(void *addr, u32 len)
{
    flushes++;
    flush_base = (u32)(uintptr_t)addr;
    flush_bytes = len;
}

/* --------------------------------------------------------------- card log */
int host_fs_open(fs_file *f, const char *path, int mode, int access)
{
    (void)mode; (void)access;
    opens++;
    if (fs_denied) return 1;
    if (!f || !path) return 1;
    strncpy(logpath, path, sizeof logpath - 1);
    logpath[sizeof logpath - 1] = 0;
    loglen = 0;
    logbuf[0] = 0;
    f->raw[0] = 1;
    return 0;
}

int host_fs_write(fs_file *f, const void *buf, u32 len)
{
    if (!f || f->raw[0] != 1 || !buf) return -1;
    if (len > sizeof logbuf - 1u - loglen) len = sizeof logbuf - 1u - loglen;
    memcpy(logbuf + loglen, buf, len);
    loglen += len;
    logbuf[loglen] = 0;
    return (int)len;
}

int host_fs_close(fs_file *f)
{
    if (!f || f->raw[0] != 1) return -1;
    f->raw[0] = 0;
    return 0;
}

/* ------------------------------------------------- model of the firmware API */
int host_plane_call(const plane_src *s)
{
    plane_calls++;
    if (!s) return -1;
    last_desc = *s;
    if (plane_rc != 0) return plane_rc;            /* failed enter(): nothing stored   */

    /* selector -> table slot, the firmware's own map at 0x0405FC5A */
    u32 slot = 0;
    if (s->sel == 18u) slot = 1;
    else if (s->sel == 19u) slot = 2;
    else if (s->sel == 20u) slot = 3;

    u32 base = TBL_FIRST + slot * PLANE_TABLE_ENTRY;
    u32 *c = &tbl[base / 4u];
    memset(c, 0, PLANE_TABLE_ENTRY);
    c[C_DRVBASE] = MODEL_DRVBASE;
    c[C_OUT] = s->out;
    c[C_SEL] = s->sel;
    c[C_ADDR] = s->addr;
    c[C_ADDR2] = (s->out == 1u) ? (s->addr + s->stride) : s->addr;
    c[C_STRIDE64] = (s->stride + 0x3Fu) >> 6;
    c[C_HSIZE] = s->hsize;
    c[C_VSIZE] = (s->out == 1u) ? (s->vsize >> 1) : s->vsize;
    c[C_HPOS] = s->hpos + MODEL_DX;
    c[C_VPOS] = s->vpos + MODEL_DY;
    c[C_VPOS2] = s->vpos + MODEL_DY;
    /* the firmware's own fixed tail (measured: 0x0405F90C..0x0405F912 writes
     * sp+0x4c=0x2d, sp+0x50=0, sp+0x54=1 into the same 0x44-byte config) */
    c[14] = 0x2Du;
    c[15] = 0u;
    c[16] = 1u;
    plane_real_calls++;
    return 0;
}

/* ------------------------------------------------------------------- reset */
void host_reset(void)
{
    memset(tbl, 0, sizeof tbl);
    memset(fb, 0, sizeof fb);
    memset(&last_desc, 0, sizeof last_desc);
    logbuf[0] = 0;
    loglen = 0;
    logpath[0] = 0;
    writes = bad_writes = read_faults = opens = 0;
    sleeps = flushes = flush_bytes = flush_base = 0;
    plane_calls = plane_real_calls = 0;
    plane_rc = 0;
    repoint_at_sleep = repoint_addr = 0;
    fs_denied = 0;
    lit_word = 0x05F8D7D0u;                 /* the measured literal value */
}

void host_set_literal(u32 v) { lit_word = v; }

void host_table_write(u32 idx, u32 val) { tbl[TBL_FIRST / 4u + idx] = val; }
u32  host_table_read(u32 idx) { return tbl[TBL_FIRST / 4u + idx]; }

void host_table_fill(u32 out, u32 sel, u32 addr, u32 stride, u32 hsize, u32 vsize)
{
    host_table_write(C_DRVBASE, MODEL_DRVBASE);
    host_table_write(C_OUT, out);
    host_table_write(C_SEL, sel);
    host_table_write(C_ADDR, addr);
    host_table_write(C_ADDR2, addr);
    host_table_write(C_STRIDE64, (stride + 0x3Fu) >> 6);
    host_table_write(C_HSIZE, hsize);
    host_table_write(C_VSIZE, vsize);
    host_table_write(C_HPOS, MODEL_DX);
    host_table_write(C_VPOS, MODEL_DY);
    host_table_write(C_VPOS2, MODEL_DY);
}

void host_plane_set_rc(int rc) { plane_rc = rc; }
u32  host_plane_calls(void) { return plane_calls; }
u32  host_plane_real_calls(void) { return plane_real_calls; }
const plane_src *host_plane_last(void) { return &last_desc; }
void host_repoint_after_sleeps(u32 sleeps, u32 addr) { repoint_at_sleep = sleeps; repoint_addr = addr; }

u32 host_sleeps(void) { return sleeps; }
u32 host_flushes(void) { return flushes; }
u32 host_flush_bytes(void) { return flush_bytes; }
u32 host_flush_base(void) { return flush_base; }
u32 host_bad_writes(void) { return bad_writes; }
u32 host_read_faults(void) { return read_faults; }
u32 host_opens(void) { return opens; }

u32 host_writes(void) { return writes; }

const char *host_log_data(void) { return logbuf; }
u32 host_log_len(void) { return loglen; }
const char *host_log_path(void) { return logpath; }
