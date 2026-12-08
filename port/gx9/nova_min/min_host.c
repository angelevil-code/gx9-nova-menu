/* min_host.c -- emulated 32-bit address space + in-memory card for selftest.c.
 *
 * The emulated RAM covers exactly OSD0_BASE .. OSD0_BASE + 2*OSD_FRAME, i.e. the
 * two framebuffers and nothing else.  Any access outside that window is a fault
 * (reads return 0xDEADBEEF, writes are refused and counted), so a payload that
 * writes past a framebuffer cannot pass the host test.
 */
#include <string.h>

#include "osd_gx9.h"
#include "min_host.h"

#define RAM_BYTES (2u * OSD_FRAME)
static u32 ram[RAM_BYTES / 4u];

static u32 writes, wmin, wmax, bad_writes, read_faults;
static u32 opens;
static int fs_denied;

static char logbuf[8192];
static u32 loglen;
static char logpath[64];

static int in_region(u32 a)
{
    if (a < OSD0_BASE) return 0;
    u32 off = a - OSD0_BASE;
    return (off & 3u) == 0u && off <= RAM_BYTES - 4u;
}

u32 host_rd32(u32 a)
{
    if (!in_region(a)) { read_faults++; return 0xDEADBEEFu; }
    return ram[(a - OSD0_BASE) / 4u];
}

void host_wr32(u32 a, u32 v)
{
    if (!in_region(a)) { bad_writes++; return; }
    ram[(a - OSD0_BASE) / 4u] = v;
    writes++;
    if (a < wmin) wmin = a;
    if (a > wmax) wmax = a;
}

void host_sleep(u32 ms) { (void)ms; }
void host_clean(void *addr, u32 len) { (void)addr; (void)len; }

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

void host_reset(void)
{
    writes = 0; wmin = 0xFFFFFFFFu; wmax = 0; bad_writes = 0; read_faults = 0; opens = 0;
    fs_denied = 0; loglen = 0; logbuf[0] = 0; logpath[0] = 0;
}

void host_fill_words(u32 base, u32 nwords, u32 mode)
{
    if (!in_region(base)) return;
    u32 *p = &ram[(base - OSD0_BASE) / 4u];
    for (u32 i = 0; i < nwords; i++) {
        u32 w;
        if (mode == HOST_FILL_ZERO) w = 0u;
        else if (mode == HOST_FILL_UI) w = (((i * 37u) & 0x7FFFFFu) << 8) | 0xFFu;
        else w = (((i * 53u) & 0xFFFFu) << 8) | 0xFFu;
        p[i] = w;
    }
}

void host_fs_deny(int on) { fs_denied = on; }

u32 host_writes(void) { return writes; }
u32 host_write_min(void) { return wmin; }
u32 host_write_max(void) { return wmax; }
u32 host_bad_writes(void) { return bad_writes; }
u32 host_read_faults(void) { return read_faults; }
u32 host_opens(void) { return opens; }
const char *host_log_data(void) { return logbuf; }
u32 host_log_len(void) { return loglen; }
const char *host_log_path(void) { return logpath; }
