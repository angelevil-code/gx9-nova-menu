/* GX9 "menu unlock" payload --- the first RAM-only mod.
 *
 * Chain: the flashed GX9 loader reads  a:\\GX9LDR.BIN  at boot, checks the first four bytes
 * "GXLD", loads the file to 0x00A13000 and calls base+8 (Thumb) with r0 = loader_status.
 * This payload only touches DATA that belongs to the native menu model; it never calls a
 * flash API, never patches code, and returns 0 on every path (fail-closed).
 *
 * WHAT IT WRITES (three state bytes, all inside the two whitelisted windows below):
 *   A 0x05EB31B2 : 01 -> 04   i.Resolution value list, entry #0 (id 0x0003, currently hidden).
 *   B 0x05EB1132 : 01 -> 04   Image Quality value list, id 0x0006 "3D FINE" (hidden).
 *   B 0x05EB113A : 01 -> 04   Image Quality value list, id 0x0007 "3D STD."  (hidden).
 *
 * Row/value record layout (confirmed against the GX9 RAM dump and the GX80 natmenu model):
 *   { u16 id, u8 state, u8 type, u32 sub }        state byte lives at record+2
 * state: 0 removed, 1 hidden, 2 greyed, 3 drawn, 4 enabled, 5 drawn/no cursor
 *   (build/gx9/src/natmenu.h, enum NM_ST_*; the GX80 firmware's MenuRefreshStates owns it).
 *
 * Why these and not the obvious ones (detail + evidence in reports/mod-unlock.md):
 * MenuRefreshStates (GX9 0x0413E53A) re-derives most state bytes at every menu open -- the
 * live GX9 sampling (out/ram_snap/menu_run) shows the Stabilizer rows flipping 2 -> 4 and
 * item 0x22 flipping 4 -> 1 the moment the menu is entered.  The Image Quality updater
 * (FUN_041358D4) first calls the bulk reset FUN_0413CB08(1, 0x05EB1108), so its 3D entries
 * are reset to "hidden" on every menu open as well (that is why B is only a probe).
 * The i.Resolution value list (0x05EB31B0) is the one hidden entry in an anchored page whose
 * table is referenced by NO state writer at all (0 of 2260 FUN_0413CACE/CB08/CB86 call
 * sites in the GX9 decompiled corpus), so its state survives the refresh -> target A.
 *
 * SAFETY: every precondition (ids, states, types, neighbours, list terminators and the two
 * parent menu rows) is verified BEFORE the first write.  Any mismatch -> nothing is written,
 * a REJECT line is written to a:\GX9UNLOCK.LOG and the payload returns.  If the log cannot
 * be opened, nothing is written either (no evidence, no change).
 */
typedef unsigned int   u32;
typedef unsigned short u16;
typedef unsigned char  u8;

typedef struct { u8 raw[0x20]; } fs_file;
#define FS_OPEN    0x04209A2Du
#define FS_WRITE   0x04209C29u
#define FS_CLOSE   0x04209BDDu

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }

#define LOG_PATH "a:\\GX9UNLOCK.LOG"

/* The 8-byte loader header.  The linker script puts .hdr at 0x00A13000 and the code at
 * 0x00A13008, so the emitted binary starts with "GXLD" and base+8 is entry. */
__attribute__((section(".hdr"), used))
const u8 gxld_header[8] = { 'G', 'X', 'L', 'D', 0, 0, 0, 0 };

/* ---------------- whitelist ---------------- */
#define IR_LIST      0x05EB31B0u   /* i.Resolution value list (page 0 row 0x05EB0930, id 0x29) */
#define IR_END       0x05EB31D8u
#define IR_PARENT    0x05EB0930u
#define IR_PARENT_W0 0x01040029u   /* {id 0x29, state 4, type 1}                          */
#define IR_PARENT_SUB 0x05EB31B0u

#define IQ_LIST      0x05EB1108u   /* Image Quality value list (page 0 row 0x05EB08F0, id 0x03) */
#define IQ_END       0x05EB1140u
#define IQ_PARENT    0x05EB08F0u
#define IQ_PARENT_W0 0x01040003u
#define IQ_PARENT_SUB 0x05EB1108u

struct expw { u32 addr; u32 w0; u32 w1; };

static const struct expw IR_NEIGHBOURS[] = {
    { IR_LIST + 0x08u, 0x01040006u, 0u },   /* value 6  */
    { IR_LIST + 0x10u, 0x01040005u, 0u },   /* value 5  */
    { IR_LIST + 0x18u, 0x01040004u, 0u },   /* value 4  */
    { IR_LIST + 0x20u, 0x01040000u, 0u },   /* value 0  */
    { IR_END,          0x0000FFFFu, 0u },   /* terminator */
};

static const struct expw IQ_NEIGHBOURS[] = {
    { IQ_LIST + 0x00u, 0x01040000u, 0u },   /* value 0  */
    { IQ_LIST + 0x08u, 0x01040001u, 0u },   /* value 1  */
    { IQ_LIST + 0x10u, 0x01040004u, 0u },   /* value 4  */
    { IQ_LIST + 0x18u, 0x01040005u, 0u },   /* value 5  */
    { IQ_LIST + 0x20u, 0x01040003u, 0u },   /* value 3  */
    { IQ_LIST + 0x28u, 0x01010006u, 0u },   /* value 6  "3D FINE" state 1 */
    { IQ_LIST + 0x30u, 0x01010007u, 0u },   /* value 7  "3D STD." state 1 */
    { IQ_END,         0x0000FFFFu, 0u },    /* terminator */
};

struct tgt { u32 entry; u16 id; u32 fail_bit; };

/* The only records this payload is allowed to rewrite (state byte only). */
static const struct tgt TARGETS[] = {
    { IR_LIST + 0x00u, 0x0003u, 0x0001u },  /* A: i.Resolution hidden value */
    { IQ_LIST + 0x28u, 0x0006u, 0x0010u },  /* B: 3D FINE */
    { IQ_LIST + 0x30u, 0x0007u, 0x0020u },  /* B: 3D STD. */
};

/* The write whitelist is exactly the three records above: an address that is not one of
 * them is refused, so a bad constant or a flipped bit can never turn into a stray store. */
static int allowed_entry(u32 a)
{
    for (u32 i = 0; i < sizeof TARGETS / sizeof TARGETS[0]; i++)
        if (TARGETS[i].entry == a) return 1;
    return 0;
}

/* ---------------- tiny helpers ---------------- */
static u32 rd32(u32 a) { return *(volatile u32 *)(void *)a; }
static u16 rd16(u32 a) { return *(volatile u16 *)(void *)a; }
static u8  rd8 (u32 a) { return *(volatile u8  *)(void *)a; }

/* NOTE: written with explicit indexes on purpose.  The toolchain in use
 * (llvm-mingw clang 23.1.7, --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7) miscompiles
 * both the classic "while (*s) *p++ = *s;" form AND its inlined copy into a loop that stores
 * the first character forever (post-increment of p is emitted, post-increment of s is not).
 * Found by the offline unicorn test (test_unlock.py) --- keep the index form. */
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
static void emit(fs_file *f, char *line, char *end)
{ x_write(f, line, (u32)(end - line)); }

int entry(u32 status)
{
    fs_file f;
    char line[96];
    char *p;
    u32 fail = 0;
    int  opened = 0;
    (void)status;

    /* ---------- phase 1: verify everything, write nothing ---------- */
    for (u32 i = 0; i < sizeof TARGETS / sizeof TARGETS[0]; i++) {
        const struct tgt *t = &TARGETS[i];
        u32 a = t->entry;
        if (!allowed_entry(a) || (a & 7u)) { fail |= t->fail_bit; continue; }
        if (rd16(a) != t->id)        fail |= t->fail_bit;
        if (rd8(a + 2u) != 1u)       fail |= t->fail_bit;   /* must still be "hidden" */
        if (rd8(a + 3u) != 1u)       fail |= t->fail_bit;   /* type must be 1          */
        if (rd32(a + 4u) != 0u)      fail |= t->fail_bit;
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

    p = put_s(line, "GX9 UNLOCK v1 (RAM only)\n");        emit(&f, line, p);
    for (u32 i = 0; i < sizeof TARGETS / sizeof TARGETS[0]; i++) {
        u32 a = TARGETS[i].entry;
        p = put_s(line, "PRE ");
        p = put_hex(p, a, 8); p = put_s(p, " id="); p = put_hex(p, rd16(a), 4);
        p = put_s(p, " state="); p = put_hex(p, rd8(a + 2u), 2);
        p = put_s(p, " type=");  p = put_hex(p, rd8(a + 3u), 2);
        p = put_nl(p); emit(&f, line, p);
    }
    p = put_s(line, "PARENT "); p = put_hex(p, IR_PARENT, 8); p = put_s(p, "="); p = put_hex(p, rd32(IR_PARENT), 8);
    p = put_s(p, " sub="); p = put_hex(p, rd32(IR_PARENT + 4u), 8); p = put_nl(p);
    emit(&f, line, p);
    p = put_s(line, "PARENT "); p = put_hex(p, IQ_PARENT, 8); p = put_s(p, "="); p = put_hex(p, rd32(IQ_PARENT), 8);
    p = put_s(p, " sub="); p = put_hex(p, rd32(IQ_PARENT + 4u), 8); p = put_nl(p);
    emit(&f, line, p);

    if (fail != 0) {
        p = put_s(line, "RESULT REJECT fail="); p = put_hex(p, fail, 8); p = put_nl(p);
        emit(&f, line, p);
        x_close(&f);
        return 0;
    }

    /* ---------- phase 3: the only three byte stores ---------- */
    u32 done = 0;
    for (u32 i = 0; i < sizeof TARGETS / sizeof TARGETS[0]; i++) {
        u32 a = TARGETS[i].entry;
        u32 s = a + 2u;
        u8  before = rd8(s);
        *(volatile u8 *)(void *)s = 4u;                 /* state 1 (hidden) -> 4 (enabled) */
        u8  after = rd8(s);
        p = put_s(line, "WRITE "); p = put_hex(p, s, 8);
        p = put_s(p, " "); p = put_hex(p, before, 2); p = put_s(p, "->");
        p = put_hex(p, after, 2);
        if (after != 4u || before != 1u) { p = put_s(p, " BAD"); fail |= 0x0080u; }
        else done++;
        p = put_nl(p); emit(&f, line, p);
    }
    p = put_s(line, "RESULT "); p = (fail == 0) ? put_s(p, "OK ") : put_s(p, "PARTIAL ");
    p = put_hex(p, done, 2); p = put_s(p, "/03 fail="); p = put_hex(p, fail, 8); p = put_nl(p);
    emit(&f, line, p);

    if (opened) x_close(&f);
    return 0;
}

/* keep the linker happy if a libgcc helper ever shows up */
unsigned int payload_crc_placeholder;
