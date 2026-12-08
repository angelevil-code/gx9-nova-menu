/* plane_test.c -- NOVA-GX9 "self-built plane" payload (自建上屏, plane 接口).
 *
 * Loaded from a:\GX9LDR.BIN by the flashed loader: code at 0x00A13008, Thumb,
 * r0 = loader_status. Same card pipeline as port/gx9/payload_ramdump.c.
 *
 * WHAT IT DOES (no framebuffer address anywhere)
 * ----------------------------------------------
 *   0. fail-closed preflight: is this the firmware the contract was measured on?
 *      (the literal at 0x0405FAB8 in the running image must still be 0x05F8D7D0)
 *   1. poll the firmware's 0x44-byte plane config for a live LCD/graphics entry
 *      (out=0, sel=6) -- the firmware writes it when the display comes up
 *   2. derive stride / hSize / vSize from that live entry (never invented)
 *   3. fill OUR buffer (0xA40000, 832 KiB) with magenta + a checkerboard, and
 *      clean the D-cache so the display engine sees it
 *   4. call AVIO_PLANE_SetGfxDisplaySource(&desc, 0x0406EB1D) with the source
 *      pointed at our buffer; the vSize is shortened to what our buffer holds
 *   5. hold, re-asserting every PLANE_REISSUE_MS and *measuring* whether the
 *      firmware re-pointed the plane in between (that answers the one question
 *      offline analysis cannot: does a present/GPU flip clobber the source?)
 *   6. restore the original entry through the same API
 *   7. write a:\NOVAPLN.LOG with every measurement
 *
 * Writes: our own buffer, the firmware's plane config (through its own API, then
 * restored), and one card log. No flash, no code patch, no framebuffer, no 0x70,
 * nothing at or above 0x40000000. Any failed check -> REFUSE: nothing is called.
 *
 * Host build (-DPLANE_HOST) compiles the SAME file against plane_host.* so the
 * decision logic, the descriptor and the rollback can be executed and asserted
 * offline. Build with port/gx9/nova_min/build_plane.sh.
 */

#ifdef PLANE_HOST
#include "plane_host.h"
#else
#include "gx9.h"

#define RD32(a)      (*(volatile const u32 *)(a))
#define WR32(a, v)   (*(volatile u32 *)(a) = (v))

#define P_SLEEP(ms)              dly_tsk(ms)
#define P_FLUSH(a, n)            dcache_clean((void *)(a), (n))
#define P_CALL(src)              plane_set_source((u32 *)(src), PLANE_CB_SENTINEL)
#define P_FS_OPEN(f, p, m, a)    fs_open((f), (p), (m), (a))
#define P_FS_WRITE(f, b, n)      fs_write((f), (b), (n))
#define P_FS_CLOSE(f)            fs_close(f)
#endif

#include "plane_gx9.h"

/* ---------------------------------------------------------------------------
 * live plane config access
 * ------------------------------------------------------------------------- */
static u32 cfg_read(u32 i) { return RD32(PLANE_TABLE_BASE + 4u * i); }

/* output-1 (TV/HDMI) table: the out-0 table plus the four plane slots, which is
 * exactly the firmware's own 0x0405FCB8 literal (0x05F8D890 + 0x110). */
static u32 cfg_read1(u32 i) { return RD32(PLANE_TABLE_OUT1 + 4u * i); }

/* 0 = usable, else a sub-reason (only used for the log).
 * `out0` = 0 checks the LCD table, 1 checks the second output's table. */
static u32 shape_problem_out(u32 out0)
{
    u32 (*rd)(u32) = out0 ? cfg_read1 : cfg_read;
    u32 out = rd(C_OUT), sel = rd(C_SEL);
    u32 addr = rd(C_ADDR) & ~PLANE_BUS_BIT;
    u32 s64 = rd(C_STRIDE64), hs = rd(C_HSIZE), vs = rd(C_VSIZE);

    if (out != out0) return 1;
    if (sel != PLANE_SEL_GFX) return 2;
    if (addr < 0x04000000u || addr >= 0x40000000u) return 3;
    if (s64 < 8u || s64 > 0x1000u) return 4;          /* 512 .. 65536 B per line */
    if (hs < 64u || hs > 4096u) return 5;
    if (vs < 16u || vs > 2160u) return 6;
    if (s64 * 64u < hs * 2u) return 7;                /* < 16 bpp makes no sense */
    return 0;
}

static u32 shape_problem(void) { return shape_problem_out(PLANE_OUT_LCD); }

static int entry_all_zero(void)
{
    for (u32 i = 0; i < C_WORDS; i++)
        if (cfg_read(i)) return 0;
    return 1;
}

/* the firmware-version guard: the literal inside the function must still point
 * at the table the contract describes (0x05F8D7D0 + 0xC0 == 0x05F8D890). */
static int literal_ok(void) { return (RD32(PLANE_TABLE_LIT) + 0xC0u) == PLANE_TABLE_BASE; }

/* ---------------------------------------------------------------------------
 * our buffer
 * ------------------------------------------------------------------------- */
typedef struct { u32 base, span, lines, stride; } fb_view;

static void fill_pattern(const fb_view *fb)
{
    for (u32 y = 0; y < fb->lines; y++) {
        u32 row = fb->base + y * fb->stride;
        int solid = (y < PLANE_SOLID_LINES);
        for (u32 x = 0; x < fb->stride / 4u; x++) {
            u32 w = PLANE_WORD_A;
            if (!solid && (((x >> 6) ^ (y >> 6)) & 1u)) w = PLANE_WORD_B;
            WR32(row + x * 4u, w);
        }
    }
}

static u32 fb_checksum(const fb_view *fb)
{
    u32 h = 2166136261u;                       /* FNV-1a, diagnostics only */
    for (u32 y = 0; y < fb->lines; y += (fb->lines / 8u) + 1u)
        h = (h ^ RD32(fb->base + y * fb->stride)) * 16777619u;
    return h;
}

/* ---------------------------------------------------------------------------
 * the descriptor
 * ------------------------------------------------------------------------- */
static void desc_build(plane_src *s, u32 out, u32 sel, u32 addr, u32 stride,
                       u32 hsize, u32 vsize)
{
    s->out = out;
    s->sel = sel;
    s->addr = addr;
    s->stride = stride;
    s->hpos = 0;
    s->vpos = 0;
    s->hsize = hsize;
    s->vsize = vsize;
    s->lcdevf = 0;                             /* 0 = main LCD */
}

/* rebuild the pair the firmware had before we touched it (the inverse of the
 * measured field map; hpos/vpos are 0 because the firmware's own are added by
 * the driver and cannot be separated -- the source address, which is what makes
 * the UI come back, is exact). */
static void desc_restore(plane_src *s, const u32 *c)
{
    desc_build(s, c[C_OUT], c[C_SEL], c[C_ADDR], c[C_STRIDE64] * 64u, c[C_HSIZE], c[C_VSIZE]);
}

/* ---------------------------------------------------------------------------
 * tiny no-libc log builder (a:\NOVAPLN.LOG)
 * ------------------------------------------------------------------------- */
#define LOG_PATH "a:\\NOVAPLN.LOG"

typedef struct { char *p; u32 n; } sbuf;

static void sb_str(sbuf *s, const char *z) { while (*z && s->n) { *s->p++ = *z++; s->n--; } }
static void sb_dec(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    while (k && s->n) { *s->p++ = t[--k]; s->n--; }
}
static void sb_hex(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    sb_str(s, "0x");
    for (int sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; *s->p++ = hx[(v >> sh) & 15u]; s->n--; }
}
static void sb_kv(sbuf *s, const char *k, u32 v) { sb_str(s, k); sb_dec(s, v); sb_str(s, "\n"); }
static void sb_ki(sbuf *s, const char *k, int v)
{
    sb_str(s, k);
    if (v < 0) { sb_str(s, "-"); sb_dec(s, (u32)0 - (u32)v); }
    else sb_dec(s, (u32)v);
    sb_str(s, "\n");
}
static void sb_kh(sbuf *s, const char *k, u32 v) { sb_str(s, k); sb_hex(s, v); sb_str(s, "\n"); }

typedef struct {
    u32 ok, why, shape, waited, calls, took, reissues, repoints, last_repoint;
    u32 shape1, addr0, addr1;         /* diagnostics: what the other table held */
    int rc, rc2;                      /* the API returns int: keep the sign */
    u32 rollback_ok, rolling_back;
    u32 stride, hsize, vsize, lines, span, fb_ck, status;
} result;

static void write_log(const result *r)
{
    char buf[768];
    sbuf s = { buf, sizeof buf };
    fs_file f;

    sb_str(&s, "NOVA-GX9 plane-present (self-built plane)\n");
    sb_str(&s, r->ok ? "verdict=OK\n" : "verdict=REFUSE\n");
    sb_kh(&s, "why=", r->why);
    sb_kv(&s, "shape=", r->shape);
    sb_kv(&s, "shape_out1=", r->shape1);
    sb_kh(&s, "tbl0_addr=", r->addr0);
    sb_kh(&s, "tbl1_addr=", r->addr1);
    sb_kv(&s, "waited_ms=", r->waited);
    sb_kh(&s, "fb=", FB_BASE);
    sb_kv(&s, "lines=", r->lines);
    sb_kv(&s, "stride=", r->stride);
    sb_kv(&s, "hsize=", r->hsize);
    sb_kv(&s, "vsize=", r->vsize);
    sb_kh(&s, "span=", r->span);
    sb_kh(&s, "fb_ck=", r->fb_ck);
    sb_kv(&s, "calls=", r->calls);
    sb_kv(&s, "reissues=", r->reissues);
    sb_kv(&s, "repoints=", r->repoints);
    sb_kh(&s, "last_repoint=", r->last_repoint);
    sb_kv(&s, "took=", r->took);
    sb_ki(&s, "rc=", r->rc);
    sb_kv(&s, "rollback=", r->rolling_back);
    sb_ki(&s, "rc2=", r->rc2);
    sb_kv(&s, "rollback_ok=", r->rollback_ok);
    sb_kh(&s, "status=", r->status);

    if (P_FS_OPEN(&f, LOG_PATH, 1, 1) != 0) return;   /* 1,1 = write/create */
    (void)P_FS_WRITE(&f, buf, (u32)(s.p - buf));
    (void)P_FS_CLOSE(&f);
}

/* ---------------------------------------------------------------------------
 * entry
 * ------------------------------------------------------------------------- */
__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    result r;
    u32 c_orig[C_WORDS];
    plane_src s;
    fb_view fb;

    r.ok = 0; r.why = WHY_OK; r.shape = 0; r.waited = 0; r.calls = 0; r.took = 0;
    r.reissues = 0; r.repoints = 0; r.last_repoint = 0; r.rc = 0; r.rc2 = 0;
    r.rollback_ok = 0; r.rolling_back = PLANE_ROLLBACK ? 1u : 0u;
    r.stride = 0; r.hsize = 0; r.vsize = 0; r.lines = 0; r.span = 0; r.fb_ck = 0;
    r.status = status; r.shape1 = 0; r.addr0 = 0; r.addr1 = 0;

    /* 0. firmware-version guard: refuse if the image is not the measured one */
    if (!literal_ok()) { r.why = WHY_LITERAL; write_log(&r); return (int)WHY_LITERAL; }

    /* 1. wait for the firmware to publish a live LCD/graphics plane entry */
    r.shape1 = shape_problem_out(PLANE_OUT_TV);
    r.addr0 = cfg_read(C_ADDR);
    r.addr1 = cfg_read1(C_ADDR);
    r.shape = shape_problem();
    while (r.shape && r.waited < PLANE_WAIT_MS) {
        P_SLEEP(PLANE_POLL_MS);
        r.waited += PLANE_POLL_MS;
        r.shape = shape_problem();
    }
    if (r.shape) {
        r.shape1 = shape_problem_out(PLANE_OUT_TV);
        r.addr0 = cfg_read(C_ADDR);
        r.addr1 = cfg_read1(C_ADDR);
        r.why = entry_all_zero() ? WHY_NO_TABLE : WHY_SHAPE;
        write_log(&r);
        return (int)r.why;
    }

    for (u32 i = 0; i < C_WORDS; i++) c_orig[i] = cfg_read(i);

    /* 2. geometry comes from the live entry, never from a constant */
    fb.stride = c_orig[C_STRIDE64] * 64u;
    fb.base = FB_BASE;
    r.stride = fb.stride;
    r.hsize = c_orig[C_HSIZE];
    r.vsize = c_orig[C_VSIZE];

    /* no __aeabi_uidiv in a freestanding payload: count the lines that fit */
    u32 max_lines = 0;
    while ((max_lines + 1u) * fb.stride <= FB_BYTES) max_lines++;
    fb.lines = (r.vsize < max_lines) ? r.vsize : max_lines;
    if (fb.lines < PLANE_MIN_LINES) { r.why = WHY_TOO_SMALL; write_log(&r); return (int)WHY_TOO_SMALL; }
    fb.span = fb.lines * fb.stride;
    r.lines = fb.lines;
    r.span = fb.span;

    /* 3. paint our buffer and make it visible to the display engine */
    fill_pattern(&fb);
    P_FLUSH(fb.base, fb.span);
    r.fb_ck = fb_checksum(&fb);

    /* 4. point the graphics plane at us. Same output/selector and the same bit-28
     *    flag the firmware itself was using; everything else from the live entry. */
    desc_build(&s, c_orig[C_OUT], c_orig[C_SEL],
               FB_BASE | (c_orig[C_ADDR] & PLANE_BUS_BIT),
               fb.stride, r.hsize, fb.lines);
    r.rc = P_CALL(&s);
    r.calls++;
    r.took = ((cfg_read(C_ADDR) & ~PLANE_BUS_BIT) == FB_BASE) ? 1u : 0u;
    if (r.rc != 0) { r.why = WHY_CALL; write_log(&r); return (int)WHY_CALL; }

    /* 5. hold, re-asserting, and measure whether the firmware re-points the plane.
     *    `repoints` counts the polls in which the config table no longer pointed
     *    at us -- i.e. the firmware re-set its own source (a real finding). */
    for (u32 t = 0; t < PLANE_HOLD_MS; t += PLANE_REISSUE_MS) {
        P_SLEEP(PLANE_REISSUE_MS);
        if ((cfg_read(C_ADDR) & ~PLANE_BUS_BIT) != FB_BASE) {
            r.repoints++;
            r.last_repoint = cfg_read(C_ADDR);
        }
        r.rc = P_CALL(&s);
        r.calls++;
        r.reissues++;
        if (r.rc != 0) { r.why = WHY_CALL; write_log(&r); break; }
    }

    /* 6. put the firmware's own source back through the same API */
    if (PLANE_ROLLBACK) {
        plane_src back;
        desc_restore(&back, c_orig);
        r.rc2 = P_CALL(&back);
        r.calls++;
        r.rollback_ok = ((cfg_read(C_ADDR) & ~PLANE_BUS_BIT) ==
                         (c_orig[C_ADDR] & ~PLANE_BUS_BIT)) ? 1u : 0u;
        if (r.rc2 != 0) { r.why = WHY_ROLLBACK_CALL; write_log(&r); return (int)WHY_ROLLBACK_CALL; }
        if (!r.rollback_ok) { r.why = WHY_ROLLBACK_TBL; write_log(&r); return (int)WHY_ROLLBACK_TBL; }
    }

    if (r.why != WHY_OK) { write_log(&r); return (int)r.why; }
    r.ok = 1;
    write_log(&r);
    return 0;
}
