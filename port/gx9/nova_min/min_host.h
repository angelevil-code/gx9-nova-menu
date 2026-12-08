/* min_host.h -- host shim for the GX9 min-draw payload logic (selftest only).
 *
 * The device code talks to memory through RD32/WR32 and to the kernel/filesystem
 * through the MIN_* macros.  On the host those become an emulated 32-bit address
 * space plus an in-memory card log, so the *same* min.c can be executed and every
 * store checked against the two framebuffers.
 */
#pragma once

#include <stdint.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef struct { u8 raw[0x20]; } fs_file;

u32  host_rd32(u32 a);
void host_wr32(u32 a, u32 v);
void host_sleep(u32 ms);
void host_clean(void *addr, u32 len);

int  host_fs_open(fs_file *f, const char *path, int mode, int access);
int  host_fs_write(fs_file *f, const void *buf, u32 len);
int  host_fs_close(fs_file *f);

#define RD32(a)                host_rd32((u32)(a))
#define WR32(a, v)             host_wr32((u32)(a), (v))
#define MIN_SLEEP(ms)          host_sleep(ms)
#define MIN_FLUSH(a, n)        host_clean((void *)(uintptr_t)(a), (n))
#define MIN_FS_OPEN(f, p, m, a) host_fs_open((f), (p), (m), (a))
#define MIN_FS_WRITE(f, b, n)  host_fs_write((f), (b), (n))
#define MIN_FS_CLOSE(f)        host_fs_close(f)

/* ---- test control / observation (selftest.c) ---- */
#define HOST_FILL_UI   0u   /* pixel-like: alpha 0xFF, varying RGB   */
#define HOST_FILL_ZERO 1u   /* blank                                 */
#define HOST_FILL_ALT  2u   /* pixel-like but a different picture     */

void host_reset(void);
void host_fill_words(u32 base, u32 nwords, u32 mode);
void host_fs_deny(int on);

u32  host_writes(void);        /* stores that landed inside the region      */
u32  host_write_min(void);
u32  host_write_max(void);
u32  host_bad_writes(void);    /* stores outside the emulated region        */
u32  host_read_faults(void);   /* reads outside the emulated region         */
u32  host_opens(void);
const char *host_log_data(void);
u32  host_log_len(void);
const char *host_log_path(void);
