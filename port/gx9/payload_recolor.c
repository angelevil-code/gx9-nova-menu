/* GX9 "OSD palette recolor" payload -- a RAM-only, power-cycle-reversible mod.
 *
 * Chain: the flashed GX9 loader reads  a:\\GX9LDR.BIN  at boot, checks the first four bytes
 * "GXLD", loads the file to 0x00A13000 and calls base+8 (Thumb) with r0 = loader_status.
 *
 * ------------------------------------------------------------------------------------------
 * WHAT THE PALETTE IS (evidence in reports/clut-hunt.md, do not edit the constants blindly)
 * ------------------------------------------------------------------------------------------
 * The external "Venus Engine IV" note (OSD CLUT at program+0xF600, mirror in eep_fix+0x4600,
 * copied to 0x7790B000, entries (Y<<8)|(Cb4<<4)|Cr4) does NOT hold on GX9:
 *   - program+0xF600   = 256 x 0xFF  (erased filler, not a table)
 *   - eep_fix+0x4600   = 256 x 0x00  (this section is sparse: 21.3% non-zero overall)
 *   - no 0x7790B000 literal anywhere in the 9.9 MiB program; the only 0x77xxxxxx page base
 *     present is 0x77900000 (one dword, a device map entry), and it is never used as a CLUT.
 *
 * GX9's real OSD/UI colour table is a 32-bit table, and the firmware expands it at boot into
 * the renderer's live palette:
 *
 *   source : 0x0467B88C   368 x 0xAARRGGBB   (descriptor 0x0467BE4C = {0, 0x0467B88C, 0x170, 0})
 *   expander: 0x041F89E8   loops i = 0..255, reads src[i], writes an 8-byte record:
 *                            +0..+3 = 0, +4 = (A+3)>>2 (6-bit alpha), +5 = R, +6 = G, +7 = B
 *   live    : 0x06291CEC   256 x 8 B = 0x800 B, ends at 0x062924EC
 *   object  : 0x062924EC   struct; +0x10 holds the live pointer 0x06291CEC
 *
 * Two independent evidences:
 *   (1) static: the literal pool of the expander above (0x0467B88C / 0x06291CEC / 0x062924EC);
 *   (2) runtime: out/ramdump/GX9RAM_full.BIN block 0x0621A400 contains 256/256 records that
 *       are byte-identical to the expansion of the first 256 source entries, and the struct at
 *       0x062924EC+0x10 already holds 0x06291CEC.  That dump was captured by this same loader
 *       hook, so the live palette exists by the time this payload runs.
 *
 * ------------------------------------------------------------------------------------------
 * WHAT THIS PAYLOAD WRITES
 * ------------------------------------------------------------------------------------------
 * ONLY the live palette records of the three whitelisted indices below (no source-palette
 * write: the source lives inside the loaded program image at 0x0467B88C, and although the
 * image is DRAM-resident, its page permissions have not been measured -- writing it would be
 * an unproven address, so we do not).  Everything else is read-only.
 *
 *   idx 1: 0xFF010101 (near black)  -> 0xFFFF0000 (pure red)
 *   idx 2: 0xFFFFFFFF (white)       -> 0xFF00FF00 (pure green)
 *   idx 3: 0xFFCE2D25 (dark red)    -> 0xFF0000FF (pure blue)
 *
 * Rationale: 1/2/3 are the base dark/light/accent entries of the stock theme; recolouring them
 * is visible without touching layout or alpha.  Any mismatch (struct pointer, pre-value,
 * reserved bytes, readback) => nothing is written and a REJECT line goes to the log.
 * No log file => no write.  Power cycle restores the stock colours.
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

#define LOG_PATH "a:\\GX9CLUT.LOG"

/* The 8-byte loader header.  The linker script puts .hdr at 0x00A13000 and the code at
 * 0x00A13008, so the emitted binary starts with "GXLD" and base+8 is entry. */
__attribute__((section(".hdr"), used))
const u8 gxld_header[8] = { 'G', 'X', 'L', 'D', 0, 0, 0, 0 };

/* ---------------- whitelist (the ONLY window this payload may store into) ---------------- */
#define LIVE_BASE    0x06291CECu   /* 256 x 8-byte live palette records                       */
#define LIVE_END     0x062924ECu   /* exclusive; 0x800 bytes                                  */
#define LIVE_STRUCT  0x062924ECu   /* object whose +0x10 must point back at LIVE_BASE         */
#define LIVE_STRIDE  8u
#define LIVE_N       256u

struct tgt {
    u16 idx;        /* palette index, must be < LIVE_N                */
    u8  r, g, b;    /* requested opaque colour                        */
    u32 stock;      /* expected stock source ARGB (for the pre-check)  */
    u32 fail;       /* fail bit raised when this target is not usable  */
};

static const struct tgt TARGETS[] = {
    { 1u, 0xFFu, 0x00u, 0x00u, 0xFF010101u, 0x00000001u },   /* near black -> red   */
    { 2u, 0x00u, 0xFFu, 0x00u, 0xFFFFFFFFu, 0x00000002u },   /* white      -> green */
    { 3u, 0x00u, 0x00u, 0xFFu, 0xFFCE2D25u, 0x00000004u },   /* dark red   -> blue  */
};
#define N_TGT (sizeof TARGETS / sizeof TARGETS[0])

/* A palette index is writable only if it is one of the rows above. */
static int allowed_idx(u32 idx)
{
    for (u32 i = 0; i < N_TGT; i++)
        if ((u32)TARGETS[i].idx == idx) return 1;
    return 0;
}
/* The record address of index idx, or 0 when the index is not whitelisted or the record
 * would fall outside [LIVE_BASE, LIVE_END).  "0" can never be a valid result. */
static u32 live_addr(u32 idx)
{
    u32 a;
    if (!allowed_idx(idx)) return 0u;
    if (idx >= LIVE_N) return 0u;
    a = LIVE_BASE + idx * LIVE_STRIDE;
    if (a < LIVE_BASE) return 0u;               /* wrap guard                          */
    if (a + LIVE_STRIDE < a) return 0u;         /* wrap guard                          */
    if (a + LIVE_STRIDE > LIVE_END) return 0u;  /* end guard                           */
    if (a & 3u) return 0u;                      /* 4-byte alignment for the u32 stores */
    return a;
}
static int in_live(u32 a, u32 n)
{
    if (a < LIVE_BASE) return 0;
    if (a + n < a) return 0;
    return (a + n <= LIVE_END);
}

/* Expansion the firmware applies to a source ARGB entry (6-bit alpha + R,G,B bytes). */
static u32 expand_src(u32 argb)
{
    u32 a6 = ((argb >> 24) + 3u) >> 2;
    /* NOTE: a6 is 6-bit *unsigned* in 0..64, not 0..63: opaque (A=0xFF) maps to 0x40,
     * which is exactly what the firmware stores (see dump record 40 ff ff ff).  Do NOT
     * mask this with 0x3F -- that would turn opaque into fully transparent. */
    return a6
         | (((argb >> 16) & 0xFFu) << 8)
         | (((argb >>  8) & 0xFFu) << 16)
         | (( argb        & 0xFFu) << 24);
}

static u32 rd32(u32 a) { return *(volatile u32 *)(void *)a; }

/* ---------------- tiny string helpers (index form; see toolchain note in payload_unlock.c) */
static char *put_s(char *p, const char *s)
{
    int i = 0;
    for (; s[i] != 0; i++) p[i] = s[i];
    return p + i;
}
static char *put_hex(char *p, u32 v, int digits)
{
    static const char H[] = "0123456789abcdef";
    for (int i = digits - 1; i >= 0; i--) *p++ = H[(v >> (i * 4)) & 0xfu];
    return p;
}
static char *put_nl(char *p) { *p++ = '\n'; return p; }
static void emit(fs_file *f, char *line, char *end)
{ x_write(f, line, (u32)(end - line)); }

int entry(u32 status)
{
    fs_file f;
    char line[128];
    char *p;
    u32 fail = 0;
    u32 done = 0;
    (void)status;

    /* ---------- phase 1: verify everything, write nothing ---------- */
    {
        u32 obj = rd32(LIVE_STRUCT + 0x10u);
        if (obj != LIVE_BASE) fail |= 0x00000008u;
    }
    for (u32 i = 0; i < N_TGT; i++) {
        const struct tgt *t = &TARGETS[i];
        u32 a = live_addr((u32)t->idx);
        u32 want;
        if (a == 0u || !in_live(a, LIVE_STRIDE)) { fail |= t->fail; continue; }
        if (rd32(a) != 0u) { fail |= t->fail; continue; }   /* +0..+3 must stay zero */
        want = expand_src(t->stock);
        if (rd32(a + 4u) != want) { fail |= t->fail; }
    }

    /* ---------- phase 2: open the log (no log -> no change) ---------- */
    if (x_open(&f, LOG_PATH, 1, 1) != 0) return 0;

    p = put_s(line, "GX9 OSD CLUT recolor v1 (RAM only)\n"); emit(&f, line, p);
    p = put_s(line, "LIVE ");   p = put_hex(p, LIVE_BASE, 8);
    p = put_s(p, "..");         p = put_hex(p, LIVE_END, 8);
    p = put_s(p, " n=");        p = put_hex(p, LIVE_N, 3);
    p = put_s(p, " stride=");   p = put_hex(p, LIVE_STRIDE, 2); p = put_nl(p); emit(&f, line, p);
    p = put_s(line, "STRUCT "); p = put_hex(p, LIVE_STRUCT, 8);
    p = put_s(p, " ptr=");      p = put_hex(p, rd32(LIVE_STRUCT + 0x10u), 8);
    p = put_nl(p); emit(&f, line, p);

    for (u32 i = 0; i < N_TGT; i++) {
        const struct tgt *t = &TARGETS[i];
        u32 a = live_addr((u32)t->idx);
        p = put_s(line, "PRE idx="); p = put_hex(p, (u32)t->idx, 3);
        p = put_s(p, " live=");
        p = put_hex(p, a ? rd32(a) : 0u, 8);
        p = put_s(p, " rec=");
        p = put_hex(p, a ? rd32(a + 4u) : 0u, 8);
        p = put_nl(p); emit(&f, line, p);
    }

    if (fail != 0) {
        p = put_s(line, "RESULT REJECT fail="); p = put_hex(p, fail, 8); p = put_nl(p);
        emit(&f, line, p);
        x_close(&f);
        return 0;
    }

    /* ---------- phase 3: the only stores (two u32 per whitelisted record) ---------- */
    for (u32 i = 0; i < N_TGT; i++) {
        const struct tgt *t = &TARGETS[i];
        u32 a = live_addr((u32)t->idx);
        u32 before, after, nv;
        if (a == 0u || !in_live(a, LIVE_STRIDE)) { fail |= t->fail; continue; }
        before = rd32(a + 4u);
        nv = (0x40u)                                  /* (0xFF+3)>>2 = 0x40            */
           | ((u32)t->r << 8) | ((u32)t->g << 16) | ((u32)t->b << 24);
        *(volatile u32 *)(void *)a       = 0u;         /* +0..+3 stay zero             */
        *(volatile u32 *)(void *)(a + 4u) = nv;
        after = rd32(a + 4u);
        p = put_s(line, "WRITE idx="); p = put_hex(p, (u32)t->idx, 3);
        p = put_s(p, " "); p = put_hex(p, before, 8);
        p = put_s(p, "->"); p = put_hex(p, after, 8);
        if (after != nv || before != expand_src(t->stock)) { p = put_s(p, " BAD"); fail |= 0x00000010u; }
        else done++;
        p = put_nl(p); emit(&f, line, p);
    }

    p = put_s(line, "RESULT ");
    p = (fail == 0) ? put_s(p, "OK ") : put_s(p, "PARTIAL ");
    p = put_hex(p, done, 2); p = put_s(p, "/"); p = put_hex(p, N_TGT, 2);
    p = put_s(p, " fail="); p = put_hex(p, fail, 8); p = put_nl(p);
    emit(&f, line, p);

    x_close(&f);
    return 0;
}

/* keep the linker happy if a libgcc helper ever shows up */
unsigned int payload_crc_placeholder;
