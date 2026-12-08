/* plane_host.h -- host shim for the GX9 plane-present payload (selftest only).
 *
 * Device code reaches firmware memory through RD32/WR32 and the firmware through
 * the P_* macros.  On the host those become an emulated 32-bit address space that
 * contains EXACTLY three things:
 *
 *   0x0405FAB8   the literal slot inside the firmware function (version guard)
 *   0x05F8D890   the 0x44-byte plane config table (600 words incl. output 1)
 *   0x00A30000   our buffer (FB_BYTES)
 *
 * Any access to anything else is a fault (reads return 0xDEADBEEF, writes are
 * refused and counted), so a payload that writes outside its own buffer or the
 * firmware's plane table cannot pass the host test.
 *
 * host_plane_call() is a *model* of the mapped firmware function, derived from
 * emu_plane.py (which proves the real one): it stores the same 0x44-byte config
 * and reports the same return values. The model is checked against the emulator
 * by check_plane.py, so the two cannot drift apart silently.
 */
#pragma once

#include <stdint.h>

#include "plane_gx9.h"

/* u32 comes from plane_gx9.h (unsigned int, same type as gx9.h's) */
typedef uint8_t u8;
typedef struct { u8 raw[0x20]; } fs_file;

u32  host_rd32(u32 a);
void host_wr32(u32 a, u32 v);
void host_sleep(u32 ms);
void host_clean(void *addr, u32 len);

int  host_fs_open(fs_file *f, const char *path, int mode, int access);
int  host_fs_write(fs_file *f, const void *buf, u32 len);
int  host_fs_close(fs_file *f);

/* model of AVIO_PLANE_SetGfxDisplaySource: 0 = ok, 4 = enter() failed, .. */
int  host_plane_call(const plane_src *s);

#define RD32(a)                host_rd32((u32)(a))
#define WR32(a, v)             host_wr32((u32)(a), (v))
#define P_SLEEP(ms)            host_sleep(ms)
#define P_FLUSH(a, n)          host_clean((void *)(uintptr_t)(a), (n))
#define P_CALL(src)            host_plane_call((const plane_src *)(src))
#define P_FS_OPEN(f, p, m, a)  host_fs_open((f), (p), (m), (a))
#define P_FS_WRITE(f, b, n)    host_fs_write((f), (b), (n))
#define P_FS_CLOSE(f)          host_fs_close(f)

/* ---- test control / observation ---- */
void host_reset(void);

void host_set_literal(u32 v);                  /* value at 0x0405FAB8          */
void host_table_write(u32 idx, u32 val);       /* config word C[idx]           */
u32  host_table_read(u32 idx);
void host_table_fill(u32 out, u32 sel, u32 addr, u32 stride, u32 hsize, u32 vsize);

void host_plane_set_rc(int rc);                /* next call returns this       */
u32  host_plane_calls(void);
u32  host_plane_real_calls(void);              /* calls that reached the table */
const plane_src *host_plane_last(void);
void host_repoint_after_sleeps(u32 sleeps, u32 addr);  /* firmware re-points mid-hold */

u32  host_sleeps(void);
u32  host_flushes(void);
u32  host_flush_bytes(void);
u32  host_flush_base(void);
u32  host_writes(void);                        /* stores inside the model       */
u32  host_bad_writes(void);                    /* stores outside the model      */
u32  host_read_faults(void);                   /* loads outside the model      */
u32  host_opens(void);

const char *host_log_data(void);
u32  host_log_len(void);
const char *host_log_path(void);
