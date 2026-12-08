/* GX9 "hole dump" payload -- batches A..D selected by a:\\STATE.TXT
 * ---------------------------------------------------------------------------
 * Loaded from a:\\GX9LDR.BIN by the flashed loader (GXLD header, code at +8,
 * linked at 0x00A13008, r0 = loader_status).  It only READS RAM and WRITES the
 * card; it never writes flash, never touches 0x40000000, and never writes RAM.
 *
 * Why this payload exists: reports/display-dump.md proved the two sampled
 * windows (0x07C00000 / 0x09000000) are resident UI/OSD *resources*, not a
 * framebuffer, and listed four unsampled holes.  This payload samples them in
 * batches small enough for one boot + one card write each.
 *
 * Protocol (all 8.3 names):
 *   card root STATE.TXT contains a single letter A/B/C/D (case-insensitive).
 *     A  0x08080000 + 0x00F80000  15.5 MiB  -> 0x09000000   (hole 1, exact)
 *     B  0x06353000 + 0x01000000  16   MiB  -> 0x07353000   (hole 2, first half)
 *     C  0x07353000 + 0x008AD000  8.676 MiB -> 0x07C00000   (hole 2, second half)
 *        0x09A00000 + 0x00600000  6    MiB  -> 0x0A000000   (hole 3, exact)
 *     D  0x04B4A000 + 0x00001000  4 KiB                    (font-block fixture)
 *        0x058CE000 + 0x00001000  4 KiB                    (OSD callback fixture)
 *   NOTE on C: the task text said "0x06B53000 + 8.7 MiB", but 0x06B53000 is
 *   only 8 MiB into the hole, which would overlap batch B by 8 MiB and leave
 *   0x073FA400..0x07C00000 unsampled.  The contiguous split is 0x07353000
 *   (base + 16 MiB) + 0x8AD000 = 8.676 MiB; that is what is implemented.
 *
 * Output: a:\\GX9RA<A|B|C|D>.BIN  (GXRM v1: 16 B header + per-block
 *         addr,len + data, interleaved -- the format analyze_display.py and
 *         analyze_ramdump.py already parse).
 *         Header fields are all initialized (ver is exactly 1; the old
 *         payload_ramdump3.c left hdr[5..7] as stack garbage).
 *
 * Progress / fail-safe files:
 *   GX9RA<X>.PRG  truncate-write: every 1 MiB step is rewritten to
 *                 "TRYING <addr>" BEFORE the read, then "LASTOK <end>".
 *                 Final line is "DONE <bytes> <blocks>" or
 *                 "FAIL <addr> <rc>".  If the camera dies mid-read, the last
 *                 TRYING text is the address that killed it.
 *   GX9RA<X>.TRY  created before the first RAM read.  If it already exists the
 *                 payload returns immediately -- this is the reboot-loop
 *                 breaker when an address faults (same idea as payload_ramdiff).
 *   GX9RA<X>.DON  created only after a complete dump.  Then later boots skip.
 *   GX9RA<X>.LOG  one-line summary, including ms measured with sys_ticks.
 *   To REDO a batch: delete GX9RA<X>.DON and GX9RA<X>.TRY (and the old .BIN).
 *
 * Payload rules honoured (port/gx9/PAYLOAD-RULES.md):
 *   - unicorn-verified real binary, no writable globals, -fno-inline,
 *     indexed copies only (the local clang 23.1.7 pointer-increment miscompile
 *     is avoided by never writing `while (*s) *p++ = *s;`).
 *   - 8 KiB fs_write chunks (the FS wants moderate sizes), short writes resume.
 *   - <= 1 MiB image; only reads RAM, only writes card.
 */
typedef unsigned int u32;
typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;      /* object filled by fs_open */

/* Firmware entries (port/gx9/sdk/gx9.h).  These are Thumb functions, so the
 * call target MUST carry bit0=1: with an even constant clang emits `bx rX`
 * (ARM state) and the camera would fault.  Addresses here already include |1. */
#define FS_OPEN   0x04209A2Du
#define FS_READ   0x04209BEBu
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu
#define SYS_TICKS 0x04079CE9u   /* u32 sys_ticks(void), read only, for ms= */

#define IOCHUNK   8192u         /* bytes per fs_write (proven moderate size)   */
#define PROGCHUNK 0x00100000u   /* 1 MiB per TRYING/LASTOK status line         */

struct blk { u32 addr; u32 len; };

/* --- the four plans ------------------------------------------------------ */
static const struct blk PLAN_A[] = {
    { 0x08080000u, 0x00F80000u },   /* 15.5 MiB -> 0x09000000                 */
};
static const struct blk PLAN_B[] = {
    { 0x06353000u, 0x01000000u },   /* 16 MiB   -> 0x07353000                 */
};
static const struct blk PLAN_C[] = {
    { 0x07353000u, 0x008AD000u },   /* 8.676 MiB -> 0x07C00000                */
    { 0x09A00000u, 0x00600000u },   /* 6 MiB     -> 0x0A000000                */
};
static const struct blk PLAN_D[] = {
    { 0x04B4A000u, 0x00001000u },   /* font block FONT/SIZE/CHAR/BITM/...     */
    { 0x058CE000u, 0x00001000u },   /* OSD text object callback 0x058CE518    */
};

static const char PRE[]     = "a:\\GX9RA";
static const char HEX[]     = "0123456789abcdef";
static const char STATE[]   = "a:\\STATE.TXT";

/* --- helper prototypes (definitions below entry so entry is emitted first,
 *     at the link address 0x00A13008 where the loader branches) ----------- */
static int  fs_open_x (fs_file *f, const char *p, int mode, int acc);
static int  fs_read_x (fs_file *f, void *b, u32 n);
static int  fs_write_x(fs_file *f, const void *b, u32 n);
static int  fs_close_x(fs_file *f);
static u32  x_ticks   (void);
static int  write_all (fs_file *f, const void *p, u32 n);
static void make_name (char *out, char letter, const char *ext);
static void prog_start(const char *prg, char letter);
static int  prog_line (const char *prg, const char *tag, u32 a, u32 b, int has_b);
static void log_done (const char *log, u32 bytes, u32 nblk, u32 ms);
static void log_fail (const char *log, u32 addr, u32 rc, u32 bytes, u32 ms);
static u8  *put_s     (u8 *p, const char *s);
static u8  *put_hex8  (u8 *p, u32 v);
static u8  *put_dec   (u8 *p, u32 v);
static const struct blk *pick_plan(char c, u32 *pn);
static int  dump_block(fs_file *f, const char *prg, const struct blk *b,
                       u32 *bytes, u32 *fail_addr, u32 *fail_rc);

/* ------------------------------------------------------------------------- */
int entry(u32 status)
{
    (void)status;
    fs_file sf, f;
    u32 mbuf[4];
    char name_bin[16], name_prg[16], name_try[16], name_don[16], name_log[16];
    char letter = 0;
    const struct blk *plan;
    u32 nblk = 0, bi, bytes = 0, t0, t1, ms;
    u32 fail_addr = 0, fail_rc = 0;
    u32 hdr[4];
    int n, i, ok = 1;

    /* 1. batch selector.  Absent / unreadable / no A-D -> touch nothing. */
    if (fs_open_x(&sf, STATE, 2, 0) != 0) return 0;
    n = fs_read_x(&sf, mbuf, 16);
    fs_close_x(&sf);
    if (n <= 0) return 0;
    if (n > 16) n = 16;
    for (i = 0; i < n; i++) {
        u8 ch = ((const u8 *)mbuf)[i];
        if (ch >= 'A' && ch <= 'D') { letter = (char)ch; break; }
        if (ch >= 'a' && ch <= 'd') { letter = (char)(ch - 32); break; }
    }
    if (letter == 0) return 0;

    plan = pick_plan(letter, &nblk);
    if (plan == 0 || nblk == 0) return 0;

    make_name(name_bin, letter, "BIN");
    make_name(name_prg, letter, "PRG");
    make_name(name_try, letter, "TRY");
    make_name(name_don, letter, "DON");
    make_name(name_log, letter, "LOG");

    /* 2. already complete?  Then this boot does nothing. */
    if (fs_open_x(&sf, name_don, 2, 0) == 0) { fs_close_x(&sf); return 0; }

    /* 3. previous attempt unfinished?  Do not loop on a faulting address. */
    if (fs_open_x(&sf, name_try, 2, 0) == 0) { fs_close_x(&sf); return 0; }

    /* 4. START evidence, then the trip file -- before any RAM read. */
    prog_start(name_prg, letter);
    if (fs_open_x(&sf, name_try, 1, 1) != 0) return 0;
    write_all(&sf, "TRY\n", 4);
    fs_close_x(&sf);

    /* 5. output file + fully-initialised GXRM v1 header. */
    if (fs_open_x(&f, name_bin, 1, 1) != 0) {
        prog_line(name_prg, "FAIL", 1u, 0xFFFFFFFFu, 1);
        return 0;
    }
    hdr[0] = 0x4D525847u;                 /* 'G','X','R','M' (little endian)  */
    hdr[1] = 1u;                          /* version 1, fully initialised     */
    hdr[2] = nblk;                        /* block count                      */
    hdr[3] = 0u;                          /* crc field unused                 */
    if (write_all(&f, hdr, 16) != 0) {
        ok = 0; fail_addr = 0u; fail_rc = 0xE0u;
    }

    /* 6. the dump: read-only RAM -> card, 1 MiB status steps / 8 KiB writes. */
    t0 = x_ticks();
    if (ok) {
        for (bi = 0; bi < nblk; bi++) {
            if (dump_block(&f, name_prg, &plan[bi],
                           &bytes, &fail_addr, &fail_rc) != 0) {
                ok = 0;
                break;
            }
        }
    }
    t1 = x_ticks();
    ms = t1 - t0;                         /* unsigned wrap is fine            */

    fs_close_x(&f);

    /* 7. result files.  .DON only on success (a crash leaves .TRY instead). */
    if (ok) {
        prog_line(name_prg, "DONE", bytes, nblk, 1);
        if (fs_open_x(&sf, name_don, 1, 1) == 0) {
            write_all(&sf, "DONE\n", 5);
            fs_close_x(&sf);
        }
        log_done(name_log, bytes, nblk, ms);
    } else {
        prog_line(name_prg, "FAIL", fail_addr, fail_rc, 1);
        log_fail(name_log, fail_addr, fail_rc, bytes, ms);
    }
    return 0;
}

/* ========================= implementation ================================ */

static int fs_open_x(fs_file *f, const char *p, int mode, int acc)
{
    return ((int (*)(fs_file *, const char *, int, int))FS_OPEN)(f, p, mode, acc);
}
static int fs_read_x(fs_file *f, void *b, u32 n)
{
    return ((int (*)(fs_file *, void *, u32))FS_READ)(f, b, n);
}
static int fs_write_x(fs_file *f, const void *b, u32 n)
{
    return ((int (*)(fs_file *, const void *, u32))FS_WRITE)(f, b, n);
}
static int fs_close_x(fs_file *f)
{
    return ((int (*)(fs_file *))FS_CLOSE)(f);
}
static u32 x_ticks(void)
{
    return ((u32 (*)(void))SYS_TICKS)();
}

/* Write n bytes, resuming a short write at the byte where it stopped. */
static int write_all(fs_file *f, const void *p, u32 n)
{
    const u8 *b = (const u8 *)p;
    u32 done = 0;
    while (done < n) {
        int w = fs_write_x(f, b + done, n - done);
        if (w <= 0) return -1;
        done += (u32)w;
    }
    return 0;
}

/* "a:\\GX9RA" + letter + "." + ext  ->  e.g. "a:\\GX9RAA.BIN" (8.3). */
static void make_name(char *out, char letter, const char *ext)
{
    u32 i = 0;
    while (PRE[i] != 0) { out[i] = PRE[i]; i++; }
    out[i] = letter; i++;
    out[i] = '.';    i++;
    out[i] = ext[0]; i++;
    out[i] = ext[1]; i++;
    out[i] = ext[2]; i++;
    out[i] = 0;
}

static void prog_start(const char *prg, char letter)
{
    fs_file f;
    char line[12];
    u32 n = 0, i = 0;
    static const char tag[] = "START ";
    while (tag[i] != 0) { line[n++] = tag[i]; i++; }
    line[n++] = letter;
    line[n++] = '\n';
    if (fs_open_x(&f, prg, 1, 1) != 0) return;
    write_all(&f, line, n);
    fs_close_x(&f);
}

/* One truncate-write progress line: "<tag> <addr-hex8> [<b-hex8>]\n".
 * Returns 0 only if open+write+close all succeeded.  The caller treats a
 * failed TRYING write as "do not read this chunk". */
static int prog_line(const char *prg, const char *tag, u32 a, u32 b, int has_b)
{
    fs_file f;
    char line[40];
    u32 n = 0, i;
    for (i = 0; tag[i] != 0; i++) line[n + i] = tag[i];
    n += i;
    line[n++] = ' ';
    for (i = 0; i < 8; i++) line[n + i] = HEX[(a >> ((7u - i) * 4u)) & 0xFu];
    n += 8;
    if (has_b) {
        line[n++] = ' ';
        for (i = 0; i < 8; i++) line[n + i] = HEX[(b >> ((7u - i) * 4u)) & 0xFu];
        n += 8;
    }
    line[n++] = '\n';
    if (fs_open_x(&f, prg, 1, 1) != 0) return -1;
    if (write_all(&f, line, n) != 0) { fs_close_x(&f); return -1; }
    fs_close_x(&f);
    return 0;
}

/* Dump one plan block: 8 B block header, then 1 MiB status steps made of
 * 8 KiB fs_write calls.  Returns 0, or -1 with fail_addr and fail_rc set. */
static int dump_block(fs_file *f, const char *prg, const struct blk *b,
                      u32 *bytes, u32 *fail_addr, u32 *fail_rc)
{
    u32 bh[2];
    u32 a = b->addr, left = b->len;

    bh[0] = b->addr;
    bh[1] = b->len;
    if (write_all(f, bh, 8) != 0) {
        *fail_addr = b->addr; *fail_rc = 0xE0u; return -1;
    }

    while (left != 0) {
        u32 n = (left > PROGCHUNK) ? PROGCHUNK : left;
        u32 off = 0;

        /* evidence BEFORE the read: if the read faults, this is the last line */
        if (prog_line(prg, "TRYING", a, 0, 0) != 0) {
            *fail_addr = a; *fail_rc = 0xE1u; return -1;
        }
        while (off < n) {
            u32 k = n - off;
            int w;
            if (k > IOCHUNK) k = IOCHUNK;
            w = fs_write_x(f, (const void *)(a + off), k);  /* reads RAM here */
            if (w <= 0) {
                *fail_addr = a + off; *fail_rc = (u32)w; return -1;
            }
            off += (u32)w;
        }
        prog_line(prg, "LASTOK", a + n, 0, 0);   /* best effort after success */
        a += n;
        left -= n;
        *bytes += n;
    }
    return 0;
}

static const struct blk *pick_plan(char c, u32 *pn)
{
    const struct blk *p = 0;
    u32 n = 0;
    if (c == 'A')      { p = PLAN_A; n = (u32)(sizeof(PLAN_A) / sizeof(PLAN_A[0])); }
    else if (c == 'B') { p = PLAN_B; n = (u32)(sizeof(PLAN_B) / sizeof(PLAN_B[0])); }
    else if (c == 'C') { p = PLAN_C; n = (u32)(sizeof(PLAN_C) / sizeof(PLAN_C[0])); }
    else if (c == 'D') { p = PLAN_D; n = (u32)(sizeof(PLAN_D) / sizeof(PLAN_D[0])); }
    *pn = n;
    return p;
}

/* ---------------- one-line text helpers (no division) ------------------- */

static u8 *put_s(u8 *p, const char *s)
{
    u32 i = 0;
    while (s[i] != 0) { p[i] = (u8)s[i]; i++; }
    return p + i;
}

static u8 *put_hex8(u8 *p, u32 v)
{
    int i;
    for (i = 7; i >= 0; i--) { p[i] = (u8)HEX[v & 0xFu]; v >>= 4; }
    return p + 8;
}

/* Unsigned decimal without a hardware divider (same approach as
 * payload_ramdiff.c). */
static u8 *put_dec(u8 *p, u32 v)
{
    static const u32 P10[10] = {
        1u, 10u, 100u, 1000u, 10000u, 100000u, 1000000u,
        10000000u, 100000000u, 1000000000u
    };
    int i = 9;
    while (i > 0 && v < P10[i]) i--;
    for (; i >= 0; i--) {
        u32 d = 0;
        while (v >= P10[i]) { v -= P10[i]; d++; }
        *p++ = (u8)('0' + d);
    }
    return p;
}

static void log_done(const char *log, u32 bytes, u32 nblk, u32 ms)
{
    fs_file f;
    u8 lb[96];
    u8 *p = lb;
    if (fs_open_x(&f, log, 1, 1) != 0) return;
    p = put_s(p, "GX9HOLE ok bytes="); p = put_dec(p, bytes);
    p = put_s(p, " blocks=");         p = put_dec(p, nblk);
    p = put_s(p, " ms=");             p = put_dec(p, ms);
    *p++ = '\n';
    write_all(&f, lb, (u32)(p - lb));
    fs_close_x(&f);
}

static void log_fail(const char *log, u32 addr, u32 rc, u32 bytes, u32 ms)
{
    fs_file f;
    u8 lb[96];
    u8 *p = lb;
    if (fs_open_x(&f, log, 1, 1) != 0) return;
    p = put_s(p, "GX9HOLE fail addr="); p = put_hex8(p, addr);
    p = put_s(p, " rc=");              p = put_hex8(p, rc);
    p = put_s(p, " bytes=");           p = put_dec(p, bytes);
    p = put_s(p, " ms=");              p = put_dec(p, ms);
    *p++ = '\n';
    write_all(&f, lb, (u32)(p - lb));
    fs_close_x(&f);
}

/* No writable globals on purpose: image is pure code + const tables, so the
 * loader's cache clean covers everything the payload reads. */
