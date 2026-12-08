/* GX9 "menu unlock v3" payload --- hidden entries that actually have a label.
 *
 * WHY v3 EXISTS
 *   v1 raised [i.Resolution] value code 0x0003 from state 1 (hidden) to 4 (enabled) and the
 *   camera showed nothing.  The menu model says why: that value has no label at all
 *   (nm_values[137] = {0x0003, 0xffff, ...}), so the row is drawn as nothing.
 *   v3 only touches entries that HAVE a label.  They were found by parsing the
 *   image-resident template of the live menu model -- 0x0472E69C .. +0x28D7C in
 *   out/gx9_dec/03_program.bin, copied verbatim to RAM 0x05EB0000 (reports/menu-v3.md 1)
 *   -- and then matching every hidden record against the GX80 natmenu model
 *   (build/gx9/src/natmenu_table.inc), which is the only label source we have.
 *
 *   Result of the full scan (reports/menu-v3.md 2.3): exactly TWO state==1 records in the
 *   whole 167,292-byte model carry a valid label_sid.  Both live in [Quality]:
 *
 *     page 0 (REC) row 0x05EB08F0  id 0x03 [Quality]  -> value list 0x05EB1108
 *        row +0x28  value 0x0006  "3D FINE"  label_sid 0x1453  state 1 -> 4 @ 0x05EB1132
 *        row +0x30  value 0x0007  "3D STD."  label_sid 0x1454  state 1 -> 4 @ 0x05EB113A
 *
 *   The other hidden records are NOT usable and are deliberately left alone:
 *     i.Resolution value 0x0003   label_sid 0xffff  -> v1's invisible target
 *     Stabilizer  value 0x0000    label_sid 0xffff  -> also rewritten by FUN_04133478
 *     page-2 item 0x00C4         page 2 uses a DIFFERENT item-id space (only 4/32 ids
 *                                overlap the model), so its title cannot be substantiated
 *                                -> no evidence, not touched
 *
 * HONEST LIMIT (measured, not hidden)
 *   Both records are re-hidden by the menu refresher FUN_0413E53A, which runs when the
 *   menu screen is entered, and calls FUN_041358D4: that function does
 *   FUN_0413CB08(1, 0x05EB1108) (bulk reset every row to 1) and then re-enables only
 *   ids 0,1,4,5,3 -- never 6 or 7.  A boot-time state write is therefore undone before
 *   the user looks at [Quality].  This payload still writes them (it is what the task
 *   asks for and it is the only labelled pair there is) and it re-reads at t=0 and
 *   t=+1000 ms so the card states plainly whether the firmware took the write back during
 *   the boot window.  It never fights a state 2/3 (the UI itself draws/greys rows).
 *
 * WHAT IT WRITES (RAM only, two state bytes, nothing else)
 *   0x05EB1132 : 01 -> 04   Quality value 6 "3D FINE"
 *   0x05EB113A : 01 -> 04   Quality value 7 "3D STD."
 *
 * LOG (truncate-write semantics, port/gx9/PAYLOAD-RULES.md rule 8)
 *   a:\\GX9UL3.LOG  final report, written through one open handle:
 *       GX9 UNLOCK v3 (RAM only)
 *       PRE 05eb1130 id=0006 state=01 type=01 sub=00000000
 *       PRE 05eb1138 id=0007 state=01 type=01 sub=00000000
 *       W 05eb1132 01->04
 *       W 05eb113a 01->04
 *       T0 READ 04 04
 *       TICK 00000000 000003e8
 *       T1000 READ 04 04
 *       RESULT OK w=2 rev=0 rw=0 fail=00000000
 *   a:\\GX9U3.PRG   last completed stage, rewritten (truncated) at every stage so the card
 *                   keeps the newest state even if the camera dies later.
 *
 * SAFETY (every path returns 0, no flash API is ever referenced)
 *   - only the two whitelisted state bytes are ever stored; allowed_state() refuses any
 *     other address even if a constant were wrong;
 *   - before the first store the whole neighbourhood is verified word by word: both target
 *     rows (id / state==1 / type==1 / sub==0), the five visible Quality values, the Quality
 *     terminator, the Quality page-0 row and the page-0 registry row.  Any mismatch ->
 *     zero stores and "RESULT REJECT fail=xxxxxxxx";
 *   - the log is opened before anything is written; if it cannot be opened, nothing is
 *     written at all and the payload returns immediately;
 *   - every store is read back immediately; a state that is not 1 is never invented.
 */
typedef unsigned int   u32;
typedef unsigned short u16;
typedef unsigned char  u8;

typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN    0x04209A2Du   /* int fs_open (fs_file*, path, mode, access)  0 = ok */
#define FS_WRITE   0x04209C29u   /* int fs_write(fs_file*, buf, len)                   */
#define FS_CLOSE   0x04209BDDu   /* int fs_close(fs_file*)                             */
#define DLY_TSK    0x041B2F35u   /* uITRON dly_tsk == os_sleep_ms, 1 unit = 1 ms (Thumb) */
#define SYS_TICKS  0x04079CE9u   /* u32 sys_ticks(void) --- read only, sleep check     */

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

#define LOG_PATH  "a:\\GX9UL3.LOG"
#define PROG_PATH "a:\\GX9U3.PRG"

/* The 8-byte loader header.  The linker script puts .hdr at 0x00A13000 and the code at
 * 0x00A13008, so the emitted binary starts with "GXLD" and base+8 is entry. */
__attribute__((section(".hdr"), used))
const u8 gxld_header[8] = { 'G', 'X', 'L', 'D', 0, 0, 0, 0 };

/* ---------------- layout constants (verified against out/ramdump/GX9RAM.BIN) -------- */
#define IQ_LIST      0x05EB1108u   /* [Quality] value list, page 0 row 0x05EB08F0 (id 0x03) */
#define IQ_PARENT    0x05EB08F0u
#define IQ_REG       0x05EB0558u   /* page-registry row: page 0 -> page table             */
#define IQ_REG_SUB   0x05EB08E0u

struct expw { u32 addr, w0, bite; };

/* Neighbourhood of the two targets.  Every word must match exactly or nothing is written.
 * The two target rows themselves are checked by TARGETS, not here. */
static const struct expw FIXED[] = {
    /* the five visible Quality values, in table order 0,1,4,5,3 */
    { IQ_LIST + 0x00u, 0x01040000u, 0x0002u },
    { IQ_LIST + 0x08u, 0x01040001u, 0x0002u },
    { IQ_LIST + 0x10u, 0x01040004u, 0x0002u },
    { IQ_LIST + 0x18u, 0x01040005u, 0x0002u },
    { IQ_LIST + 0x20u, 0x01040003u, 0x0002u },
    { IQ_LIST + 0x38u, 0x0000FFFFu, 0x0002u },
    /* [Quality]'s page-0 row and the page-0 registry row (page 0 -> 0x05EB08E0) */
    { IQ_PARENT + 0x0u, 0x01040003u, 0x0004u },
    { IQ_PARENT + 0x4u, IQ_LIST,     0x0004u },
    { IQ_REG    + 0x0u, 0x01040000u, 0x0004u },
    { IQ_REG    + 0x4u, IQ_REG_SUB,  0x0004u },
};

struct tgt { u32 entry; u16 id; u32 sub; u32 fail_bit; };

/* The only records this payload is allowed to rewrite (state byte only). */
static const struct tgt TARGETS[] = {
    { IQ_LIST + 0x28u, 0x0006u, 0x00000000u, 0x0001u },  /* Quality value 6 "3D FINE" */
    { IQ_LIST + 0x30u, 0x0007u, 0x00000000u, 0x0010u },  /* Quality value 7 "3D STD." */
};
#define NT (sizeof TARGETS / sizeof TARGETS[0])
#define NF (sizeof FIXED   / sizeof FIXED[0])

/* The write whitelist is exactly the two state bytes above: an address that is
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

/* NOTE: explicit indexes on purpose.  The toolchain in use (llvm-mingw clang 23.1.7,
 * --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7) miscompiles
 * "while (*s) *p++ = *s;" into a loop that stores the first character forever (the
 * post-increment of s disappears).  Found by the offline unicorn test; keep the index
 * form and -fno-inline. */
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

/* Crash-proof progress: the card keeps the last completed stage even if the camera dies.
 * Rewritten (truncated) at every stage -- PAYLOAD-RULES rule 8. */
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

static void emit_reads(fs_file *f, const char *tag)
{
    char line[128];
    char *p = put_s(line, tag);
    for (u32 i = 0; i < NT; i++) {
        p = put_hex(p, rd8(TARGETS[i].entry + 2u), 2);
        if (i + 1u < NT) *p++ = ' ';
    }
    p = put_nl(p);
    emit(f, line, p);
    progress(line, (u32)(p - line));
}

int entry(u32 status)
{
    fs_file f;
    char line[160];
    char *p;
    u32 fail = 0, written = 0, rev = 0, rw = 0;
    u8  before = 0;

    (void)status;

    /* ---------- phase 1: verify everything, write nothing ---------- */
    for (u32 i = 0; i < NT; i++) {
        const struct tgt *t = &TARGETS[i];
        if (!allowed_state(t->entry + 2u) || (t->entry & 7u)) { fail |= t->fail_bit; continue; }
        if (rd32(t->entry) != ((u32)t->id | 0x01010000u)) fail |= t->fail_bit;  /* id|st=1|ty=1 */
        if (rd32(t->entry + 4u) != t->sub)                fail |= t->fail_bit;  /* sub field   */
    }
    for (u32 i = 0; i < NF; i++)
        if (rd32(FIXED[i].addr) != FIXED[i].w0) fail |= FIXED[i].bite;

    /* ---------- phase 2: open the log (no log -> no change) ---------- */
    if (x_open(&f, LOG_PATH, 1, 1) != 0) return 0;

    p = put_s(line, "GX9 UNLOCK v3 (RAM only)\n");               emit(&f, line, p);
    for (u32 i = 0; i < NT; i++) {
        u32 a = TARGETS[i].entry;
        p = put_s(line, "PRE ");   p = put_hex(p, a, 8);
        p = put_s(p, " id=");      p = put_hex(p, rd16(a), 4);
        p = put_s(p, " state=");   p = put_hex(p, rd8(a + 2u), 2);
        p = put_s(p, " type=");    p = put_hex(p, rd8(a + 3u), 2);
        p = put_s(p, " sub=");     p = put_hex(p, rd32(a + 4u), 8);
        p = put_nl(p); emit(&f, line, p);
    }

    if (fail != 0) {
        p = put_s(line, "RESULT REJECT fail="); p = put_hex(p, fail, 8); p = put_nl(p);
        emit(&f, line, p);
        progress(line, (u32)(p - line));
        x_close(&f);
        return 0;
    }

    /* stage 1 of the crash-proof progress file: everything verified, nothing written yet */
    p = put_s(line, "S1 PRE ok\n"); progress(line, (u32)(p - line));

    /* ---------- phase 3: the two state stores ---------- */
    for (u32 i = 0; i < NT; i++) {
        u32 s = TARGETS[i].entry + 2u;
        if (store_state(s, &before)) written++;
        else fail |= 0x0100u;
        p = put_s(line, "W ");  p = put_hex(p, s, 8);
        p = put_s(p, " ");      p = put_hex(p, before, 2);
        p = put_s(p, "->");     p = put_hex(p, rd8(s), 2);
        p = put_nl(p); emit(&f, line, p);
    }

    /* ---------- phase 4: read back now and after the card-mount window ---------- */
    emit_reads(&f, "T0 READ ");
    {
        u32 t0 = x_ticks();
        x_sleep(1000u);
        u32 t1 = x_ticks();
        p = put_s(line, "TICK "); p = put_hex(p, t0, 8);
        p = put_s(p, " ");        p = put_hex(p, (t1 - t0) & 0xFFFFFFFFu, 8);
        p = put_nl(p); emit(&f, line, p);
    }
    emit_reads(&f, "T1000 READ ");

    /* The refresher may have re-hidden a byte inside that second; log it and try once
     * more, which is still only "state 1 -> 4" on the same two bytes. */
    for (u32 i = 0; i < NT; i++) if (rd8(TARGETS[i].entry + 2u) == 1u) rev = 1u;
    if (rev) {
        for (u32 i = 0; i < NT; i++) {
            u32 s = TARGETS[i].entry + 2u;
            if (rd8(s) != 1u) continue;
            if (store_state(s, &before)) rw++;
            else fail |= 0x0100u;
            p = put_s(line, "W1 "); p = put_hex(p, s, 8);
            p = put_s(p, " ");      p = put_hex(p, before, 2);
            p = put_s(p, "->");     p = put_hex(p, rd8(s), 2);
            p = put_nl(p); emit(&f, line, p);
        }
        emit_reads(&f, "T1200 READ ");
    }

    /* ---------- phase 5: summary ---------- */
    p = put_s(line, "RESULT ");
    p = (fail == 0u) ? put_s(p, "OK ") : put_s(p, "PARTIAL ");
    p = put_s(p, "w=");   p = put_dec(p, written);
    p = put_s(p, " rev="); p = put_dec(p, rev);
    p = put_s(p, " rw=");  p = put_dec(p, rw);
    p = put_s(p, " fail="); p = put_hex(p, fail, 8);
    p = put_nl(p); emit(&f, line, p);
    progress(line, (u32)(p - line));

    x_close(&f);
    return 0;
}

/* keep the linker happy if a libgcc helper ever shows up */
unsigned int payload_crc_placeholder;
