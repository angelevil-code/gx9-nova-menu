/* GX9 "menu unlock v2" payload --- time-sliced, adversarial read-back.
 *
 * WHY v2 EXISTS
 *   v1 (payload_unlock.c) wrote the three state bytes once, at the card-mount
 *   callback, and read them back immediately: the real camera logged
 *   "RESULT OK 03/03", yet neither the 5th [i.Resolution] entry nor the two
 *   3D [Quality] entries appeared in the menu.
 *   New static evidence (reports/menu-retry.md 2): the live menu model at
 *   0x05EB0000 is a *byte-for-byte copy* of an image-resident template at
 *   0x048AE69C (0x28D7C bytes, 99.9 % identical) -- i.e. the model is built by a
 *   bulk copy, not field by field.  A later copy would silently restore every
 *   state byte.  v1 could not see that because it only looked at t=0.
 *   v2 keeps looking: it re-reads the same three state bytes at ~0/1/3/6 s
 *   after the write and re-applies the write whenever a byte has fallen back
 *   to "hidden" (0x01).
 *
 * WHAT IT WRITES (unchanged whitelist, RAM only, three state bytes)
 *   A 0x05EB31B2 : 01 -> 04   i.Resolution value list, entry #0 (id 0x0003)
 *   B1 0x05EB1132: 01 -> 04   Image Quality id 0x0006 "3D FINE"
 *   B2 0x05EB113A: 01 -> 04   Image Quality id 0x0007 "3D STD."
 *
 * LOG (a:\GX9UL2.LOG, plus a crash-proof progress file a:\GX9V2.PRG)
 *   GX9 UNLOCK v2 (RAM only)
 *   COLS 05eb31b2 05eb1132 05eb113a
 *   PRE ... / PARENT ...                      (same as v1)
 *   T0000 READ 04 04 04                       (time point, three state bytes)
 *   T1000 READ 04 04 04
 *   T3000 READ 04 01 01 REWRITE               (a fallback was seen -> rewritten)
 *   W3 05eb1132 01->04
 *   T6000 READ 04 04 04
 *   TICK 000003e8 000007d0 00000bb8           (kernel ticks spent in each sleep)
 *   RESULT OK rev=1 first=3000 rw=2 fail=00000000
 *
 *   The single number that matters is the first value of each T line (column A,
 *   i.Resolution); "first=<ms>" in RESULT says when the firmware took the write
 *   back ("none" = it never did).
 *
 * SAFETY (every path returns 0, no flash API is ever referenced)
 *   - the four whitelisted bytes are the only stores; allowed_state() refuses
 *     anything else;
 *   - all structural preconditions (ids, types, sub fields, neighbours,
 *     terminators, both parent rows) are verified before the first store; any
 *     mismatch -> nothing is written and RESULT REJECT fail=xxxxxxxx is logged;
 *   - a sleep never turns into a spin: dly_tsk is the kernel call, already used
 *     by port/gx9/nova_min/min.c in this same callback;
 *   - a state byte is only ever raised from 1 (hidden) to 4 (enabled): if the
 *     firmware itself moved it to 2/3 (greyed/drawn, the UI does that when the
 *     cursor passes) it is left alone and merely logged.
 */
typedef unsigned int   u32;
typedef unsigned short u16;
typedef unsigned char  u8;

typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN    0x04209A2Du   /* int fs_open (fs_file*, path, mode, access)  0 = ok */
#define FS_WRITE   0x04209C29u    /* int fs_write(fs_file*, buf, len)                        */
#define FS_CLOSE   0x04209BDDu   /* int fs_close(fs_file*)                                  */
#define DLY_TSK    0x041B2F35u   /* uITRON dly_tsk == os_sleep_ms, 1 unit = 1 ms (Thumb)     */
#define SYS_TICKS  0x04079CE9u   /* u32 sys_ticks(void) --- read only, used as a sleep check */

static int  x_open (fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int  x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int  x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }
static void x_sleep(u32 ms)
{ ((void (*)(u32))DLY_TSK)(ms); }
static u32  x_ticks(void)
{ return ((u32 (*)(void))SYS_TICKS)(); }

#define LOG_PATH  "a:\\GX9UL2.LOG"
#define PROG_PATH "a:\\GX9V2.PRG"

/* The 8-byte loader header.  The linker script puts .hdr at 0x00A13000 and the code at
 * 0x00A13008, so the emitted binary starts with "GXLD" and base+8 is entry. */
__attribute__((section(".hdr"), used))
const u8 gxld_header[8] = { 'G', 'X', 'L', 'D', 0, 0, 0, 0 };

/* ---------------- whitelist (identical to v1) ---------------- */
#define IR_LIST      0x05EB31B0u   /* i.Resolution value list (page row 0x05EB0930, id 0x29) */
#define IR_END       0x05EB31D8u
#define IR_PARENT    0x05EB0930u
#define IR_PARENT_W0 0x01040029u
#define IR_PARENT_SUB 0x05EB31B0u

#define IQ_LIST      0x05EB1108u   /* Image Quality value list (page row 0x05EB08F0, id 0x03) */
#define IQ_END       0x05EB1140u
#define IQ_PARENT    0x05EB08F0u
#define IQ_PARENT_W0 0x01040003u
#define IQ_PARENT_SUB 0x05EB1108u

struct expw { u32 addr; u32 w0; u32 w1; };

static const struct expw IR_NEIGHBOURS[] = {
    { IR_LIST + 0x08u, 0x01040006u, 0u },
    { IR_LIST + 0x10u, 0x01040005u, 0u },
    { IR_LIST + 0x18u, 0x01040004u, 0u },
    { IR_LIST + 0x20u, 0x01040000u, 0u },
    { IR_END,          0x0000FFFFu, 0u },
};

static const struct expw IQ_NEIGHBOURS[] = {
    { IQ_LIST + 0x00u, 0x01040000u, 0u },
    { IQ_LIST + 0x08u, 0x01040001u, 0u },
    { IQ_LIST + 0x10u, 0x01040004u, 0u },
    { IQ_LIST + 0x18u, 0x01040005u, 0u },
    { IQ_LIST + 0x20u, 0x01040003u, 0u },
    { IQ_LIST + 0x28u, 0x01010006u, 0u },
    { IQ_LIST + 0x30u, 0x01010007u, 0u },
    { IQ_END,          0x0000FFFFu, 0u },
};

struct tgt { u32 entry; u16 id; u32 fail_bit; };

/* The only records this payload is allowed to rewrite (state byte only). */
static const struct tgt TARGETS[] = {
    { IR_LIST + 0x00u, 0x0003u, 0x0001u },  /* A  : i.Resolution hidden value       */
    { IQ_LIST + 0x28u, 0x0006u, 0x0010u },  /* B1 : 3D FINE                        */
    { IQ_LIST + 0x30u, 0x0007u, 0x0020u },  /* B2 : 3D STD.                        */
};
#define NT (sizeof TARGETS / sizeof TARGETS[0])

/* The write whitelist is exactly the three state bytes above: an address that is
 * not one of them is refused, so a bad constant can never become a stray store. */
static int allowed_state(u32 s)
{
    for (u32 i = 0; i < NT; i++)
        if (TARGETS[i].entry + 2u == s) return 1;
    return 0;
}

/* ---------------- tiny helpers ---------------- */
static u32 rd32(u32 a) { return *(volatile u32 *)(void *)a; }
static u16 rd16(u32 a) { return *(volatile u16 *)(void *)a; }
static u8  rd8 (u32 a) { return *(volatile u8  *)(void *)a; }

/* NOTE: written with explicit indexes on purpose.  The toolchain in use
 * (llvm-mingw clang 23.1.7, --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7)
 * miscompiles BOTH "while (*s) *p++ = *s;" and its inlined copy into a loop that
 * stores the first character forever (the post-increment of s disappears).
 * Found by the offline unicorn test; keep the index form and -fno-inline. */
static char *put_s(char *p, const char *s)
{
    int i = 0;
    for (; s[i] != 0; i++) p[i] = s[i];
    return p + i;
}
static char *put_nl(char *p) { *p++ = '\n'; return p; }
static char *put_hex(char *p, u32 v, int digits)
{
    static const char H[] = "0123456789abcdef";
    for (int i = digits - 1; i >= 0; i--) *p++ = H[(v >> (i * 4)) & 0xfu];
    return p;
}
static char *put_dec(char *p, u32 v)
{
    char tmp[10];
    int n = 0;
    if (v == 0u) { *p++ = '0'; return p; }
    while (v != 0u && n < 10) { tmp[n] = (char)('0' + (v % 10u)); n++; v /= 10u; }
    for (int i = n - 1; i >= 0; i--) *p++ = tmp[i];
    return p;
}

static void emit(fs_file *f, char *b, char *e) { x_write(f, b, (u32)(e - b)); }

/* Crash-proof progress: the card keeps the last completed time point even if the
 * camera dies inside a later dly_tsk.  Rewritten (truncated) at every stage. */
static void progress(const char *b, u32 n)
{
    fs_file pf;
    if (x_open(&pf, PROG_PATH, 1, 1) != 0) return;
    x_write(&pf, b, n);
    x_close(&pf);
}

/* Write one state byte and read it back.  Returns 1 when the readback is 4. */
static int store_state(u32 s, u8 *before)
{
    u8 b, a;
    if (!allowed_state(s)) return 0;
    b = rd8(s);
    *before = b;
    if (b != 1u) return 0;                 /* only 1 (hidden) is ever raised */
    *(volatile u8 *)(void *)s = 4u;        /* state 1 (hidden) -> 4 (enabled) */
    a = rd8(s);
    return (a == 4u) ? 1 : 0;
}

int entry(u32 status)
{
    fs_file f;
    char line[128];
    char *p;
    u32 fail = 0;
    u8  vals[NT];
    u32 rev = 0, first = 0, rw = 0, done0 = 0;
    u32 tick[3];
    int opened = 0;

    const u32 DELTA[3] = { 1000u, 2000u, 3000u };   /* cumulative 0/1/3/6 s */
    const u32 LABEL[3] = { 1000u, 3000u, 6000u };

    (void)status;

    /* ---------- phase 1: verify everything, write nothing ---------- */
    for (u32 i = 0; i < NT; i++) {
        const struct tgt *t = &TARGETS[i];
        u32 a = t->entry;
        u8  st;
        if (!allowed_state(a + 2u) || (a & 7u)) { fail |= t->fail_bit; continue; }
        if (rd16(a) != t->id)                   fail |= t->fail_bit;
        st = rd8(a + 2u);
        if (st != 1u)                            fail |= t->fail_bit;  /* must still be "hidden" */
        if (rd8(a + 3u) != 1u)                   fail |= t->fail_bit;
        if (rd32(a + 4u) != 0u)                  fail |= t->fail_bit;
    }
    for (u32 i = 0; i < sizeof IR_NEIGHBOURS / sizeof IR_NEIGHBOURS[0]; i++)
        if (rd32(IR_NEIGHBOURS[i].addr) != IR_NEIGHBOURS[i].w0) fail |= 0x0002u;
    for (u32 i = 0; i < sizeof IQ_NEIGHBOURS / sizeof IQ_NEIGHBOURS[0]; i++)
        if (rd32(IQ_NEIGHBOURS[i].addr) != IQ_NEIGHBOURS[i].w0) fail |= 0x0004u;
    if (rd32(IR_PARENT) != IR_PARENT_W0 || rd32(IR_PARENT + 4u) != IR_PARENT_SUB) fail |= 0x0008u;
    if (rd32(IQ_PARENT) != IQ_PARENT_W0 || rd32(IQ_PARENT + 4u) != IQ_PARENT_SUB) fail |= 0x0040u;

    /* ---------- phase 2: open the log (no log -> no change) ---------- */
    if (x_open(&f, LOG_PATH, 1, 1) != 0) return 0;
    opened = 1;

    p = put_s(line, "GX9 UNLOCK v2 (RAM only)\n");              emit(&f, line, p);
    p = put_s(line, "COLS 05eb31b2 05eb1132 05eb113a\n");       emit(&f, line, p);
    for (u32 i = 0; i < NT; i++) {
        u32 a = TARGETS[i].entry;
        p = put_s(line, "PRE "); p = put_hex(p, a, 8);
        p = put_s(p, " id=");    p = put_hex(p, rd16(a), 4);
        p = put_s(p, " state="); p = put_hex(p, rd8(a + 2u), 2);
        p = put_s(p, " type=");  p = put_hex(p, rd8(a + 3u), 2);
        p = put_nl(p); emit(&f, line, p);
    }
    p = put_s(line, "PARENT "); p = put_hex(p, IR_PARENT, 8); p = put_s(p, "=");
    p = put_hex(p, rd32(IR_PARENT), 8); p = put_s(p, " sub=");
    p = put_hex(p, rd32(IR_PARENT + 4u), 8); p = put_nl(p); emit(&f, line, p);
    p = put_s(line, "PARENT "); p = put_hex(p, IQ_PARENT, 8); p = put_s(p, "=");
    p = put_hex(p, rd32(IQ_PARENT), 8); p = put_s(p, " sub=");
    p = put_hex(p, rd32(IQ_PARENT + 4u), 8); p = put_nl(p); emit(&f, line, p);

    if (fail != 0) {
        p = put_s(line, "RESULT REJECT fail="); p = put_hex(p, fail, 8); p = put_nl(p);
        emit(&f, line, p);
        x_close(&f);
        return 0;
    }

    /* ---------- phase 3: the initial three byte stores ---------- */
    for (u32 i = 0; i < NT; i++) {
        u32 a = TARGETS[i].entry;
        u32 s = a + 2u;
        u8  before = 0;
        if (store_state(s, &before)) done0++;
        else fail |= 0x0080u;
        p = put_s(line, "W0 "); p = put_hex(p, s, 8);
        p = put_s(p, " ");      p = put_hex(p, before, 2);
        p = put_s(p, "->");     p = put_hex(p, rd8(s), 2);
        p = put_nl(p); emit(&f, line, p);
    }

    /* ---------- phase 4: the four time points ---------- */
    for (u32 i = 0; i < NT; i++) vals[i] = rd8(TARGETS[i].entry + 2u);
    p = put_s(line, "T0 READ ");
    for (u32 i = 0; i < NT; i++) { p = put_hex(p, vals[i], 2); if (i + 1u < NT) *p++ = ' '; }
    p = put_nl(p); emit(&f, line, p);
    progress(line, (u32)(p - line));

    for (u32 st = 0; st < 3u; st++) {
        u32 t0, t1, revert = 0;
        t0 = x_ticks();
        x_sleep(DELTA[st]);
        t1 = x_ticks();
        tick[st] = t1 - t0;

        for (u32 i = 0; i < NT; i++) vals[i] = rd8(TARGETS[i].entry + 2u);
        for (u32 i = 0; i < NT; i++) if (vals[i] == 1u) revert = 1u;

        p = put_s(line, "T"); p = put_dec(p, LABEL[st]);
        p = put_s(p, " READ ");
        for (u32 i = 0; i < NT; i++) { p = put_hex(p, vals[i], 2); if (i + 1u < NT) *p++ = ' '; }
        if (revert) p = put_s(p, " REWRITE");
        p = put_nl(p); emit(&f, line, p);
        progress(line, (u32)(p - line));

        if (revert) {
            if (rev == 0u) first = LABEL[st];
            rev++;
            for (u32 i = 0; i < NT; i++) {
                u32 s = TARGETS[i].entry + 2u;
                u8  before = 0;
                if (vals[i] != 1u) continue;          /* 2/3 = the UI moved it, not a reset */
                if (store_state(s, &before)) rw++;
                else fail |= 0x0080u;
                p = put_s(line, "W"); p = put_dec(p, LABEL[st] / 1000u);
                p = put_s(p, " ");    p = put_hex(p, s, 8);
                p = put_s(p, " ");    p = put_hex(p, before, 2);
                p = put_s(p, "->");   p = put_hex(p, rd8(s), 2);
                p = put_nl(p); emit(&f, line, p);
            }
        }
    }

    /* ---------- phase 5: summary ---------- */
    p = put_s(line, "TICK ");
    for (u32 i = 0; i < 3u; i++) { p = put_hex(p, tick[i], 8); if (i < 2u) *p++ = ' '; }
    p = put_nl(p); emit(&f, line, p);

    p = put_s(line, "RESULT ");
    p = (fail == 0u) ? put_s(p, "OK ") : put_s(p, "PARTIAL ");
    p = put_s(p, "w0="); p = put_dec(p, done0);
    p = put_s(p, " rev="); p = put_dec(p, rev);
    p = put_s(p, " first=");
    if (rev == 0u) p = put_s(p, "none"); else p = put_dec(p, first);
    p = put_s(p, " rw="); p = put_dec(p, rw);
    p = put_s(p, " fail="); p = put_hex(p, fail, 8);
    p = put_nl(p); emit(&f, line, p);
    progress(line, (u32)(p - line));

    if (opened) x_close(&f);
    return 0;
}

/* keep the linker happy if a libgcc helper ever shows up */
unsigned int payload_crc_placeholder;
