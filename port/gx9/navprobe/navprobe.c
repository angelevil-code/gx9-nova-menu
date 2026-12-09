/* navprobe.c -- GX9 probe: dump the native-menu memory structures to a:\NOVAHOLD.LOG, and
 * optionally (INJECT=1, default 0) put the i.Dynamic row into one empty My Menu slot.
 *
 * WHY THIS EXISTS
 *   reports/property-channel-2026-12-09.md resolved the camera's native settings channel statically
 *   and left exactly one unknown: the address of the GX9 twin of the GX80 menu-global block
 *   (G_BLOCK).  Everything else it named can be confirmed against the camera's own RAM in one
 *   flight:
 *
 *     C2  menu block   0x05EB0000   the RAM copy of the ROM template 0x0472E69C (167,292 B)
 *         page tables  0x05EB0800 / 0x05EB2000   (1024/1024 vs the template, on hardware)
 *         value table  0x05EB23C0   22 rows {u16 id, u16 flags, u32 ptr}, 0xFFFF-terminated; the
 *                                   selected row is the one with flags==0x0102
 *         sub-table    0x05EB1F80   what the template's +0x2000 rows point into
 *         registries   0x05EB0530 / 0x05EB0590   the two page registries the menu model uses
 *         page 0 table 0x05EB08E0   the 32 rows the model names
 *         My Menu      0x05EB9660   23 empty slots + {0xF7,4,1,0} + 0xFFFF (page 0x15)
 *     C4  mirror       0x06137C90   0x40 bytes (settings-mirror base twin of GX80 0x01F5D0C8)
 *     C3  G_BLOCK      a 4-byte-stride scan of 0x05E00000..0x06400000 for the GX80 shape
 *                      {page 0, item<0x200, value, level 0..3, table -> 0x05EBxxxx}
 *
 *   And one experiment the menu model makes possible (2026-12-09 handover): if 0x05EB9660 really is
 *   the My Menu slot area, writing {id=0x19 (i.Dynamic), state=4, type=1, sub=<the Dynamic value
 *   table the page-0 row 9 already carries>} into its first empty slot should make the camera show
 *   a "Dynamic" entry in My Menu -- because the row-state updater 0x0413CACE refuses rows whose
 *   state is 0, so nobody else ever claims those slots.  INJECT=1 enables it, INJECT=0 (default)
 *   is exactly the read-only probe, REVERT=1 (default) puts the 8 original bytes back on the way
 *   out.  The sub is COPIED from the camera's own row, never invented.
 *
 * WHAT IT MUST NEVER DO
 *   * INJECT=0: no store to any camera address at all.  The single store helper this image links
 *     (probe_store32) is not entered, and test_navprobe_unicorn.py proves zero writes in the whole
 *     firmware window with unicorn's write hook.
 *   * INJECT=1: exactly one 8-byte row at 0x05EB9660, gated by three checks (slot all zero, the
 *     copied sub inside the menu block, the bytes unchanged since we read them), cleaned through
 *     dcache_clean 0x0432688C, read back, and restored before returning unless REVERT=0.
 *   * no hook, no framebuffer, no OSD: neither 0x0480A442 (the swap funnel novahold/navv5 hook)
 *     nor 0x03E9F098 (the stub slot) nor 0x03E9F0C8 appears in this image; the screenshot is
 *     untouched because the payload simply returns.
 *   * fail-closed: every step is bounded and every failure is a log line followed by the release
 *     path (revert, footer, return).  There is no loop that can wait on the camera.
 *
 * WHAT A FLIGHT LOOKS LIKE
 *   entry(~boot, from the card-mount callback) -> read CFG -> log header -> settle (3000 ms) ->
 *   sample 1 -> log + FLUSH -> scan -> sample 2 (1 s later) -> ... -> sample 3 -> full hex of the
 *   newest sample + the candidate details -> [INJECT + post dump] -> REVERT -> footer -> FLUSH ->
 *   return.  Five truncate-writes, each one replacing the file with the complete log so far, so a
 *   camera reset in the middle of the 6 MiB scan still leaves everything logged before it.
 *
 * LAYOUT: out/GX9LDR_NAVPROBE.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
 */
#include "plat_gx9.h"
#include "probe.h"

/* --------------------------------------------------------------------------- bounds */
#define LOGBUF          0xB000u     /* ~30 KiB of text; the margin is logged as ovf= if it runs out  */
#define MAX_SAMPLES     8u
#define MAX_MATCH       16u         /* "record only the first 16 hits"                             */
#define MAX_MATCH_MENU  4u          /* ... of which at most 4 inside the menu block (it is dumped)  */
#define NOFF            8u          /* first 8 differing offsets per cmp                            */
#define NREG            8u
#define NREG_BYTES      (MNU_LEN + PGT_LEN + VTB_LEN + SUB_LEN + REGA_LEN + REGB_LEN + PT0E_LEN + MYM_LEN)
#define NCMP            3u
#define NSEG            5u
#define CFGBUF          512u

/* --------------------------------------------------------------------------- types */
typedef struct {
    u32 probe, dumpmenu, hook, frames, hold_ms, draw, intact, repair;
    u32 settle_ms, samples, sample_ms;
    u32 scan_lo, scan_hi;
    u32 inject, revert;
    u32 keys, file;
} cfg_t;

typedef struct { const char *name; u32 addr; u32 len; u32 off; } reg_t;
typedef struct { u32 ram; u32 tpl_off; u32 len; } cmp_t;
typedef struct { u32 lo; u32 hi; } seg_t;
typedef struct { u32 addr, page, item, value, level, table; u8 raw[GB_SAVE]; } cand_t;
typedef struct { u32 n; u32 off[NOFF], ra[NOFF], rb[NOFF]; } cmpd_t;
typedef struct { char *p; u32 n; } sbuf;

/* the dumped regions, in dump-buffer order: the template offset == addr - 0x05EB0000 */
static const reg_t REG[NREG] = {
    { "menu",   MNU_ADDR,  MNU_LEN,  0x0000u },
    { "pgt2",   PGT_ADDR,  PGT_LEN,  0x1000u },
    { "vtab",   VTB_ADDR,  VTB_LEN,  0x1400u },
    { "subt",   SUB_ADDR,  SUB_LEN,  0x1600u },
    { "regA",   REGA_ADDR, REGA_LEN, 0x1700u },
    { "regB",   REGB_ADDR, REGB_LEN, 0x1780u },
    { "pt0e",   PT0E_ADDR, PT0E_LEN, 0x17E0u },
    { "mymenu", MYM_ADDR,  MYM_LEN,  0x19E0u },
};

/* the three template comparisons the flight asks for (plus the block head, which is live state and
 * therefore EXPECTED to differ -- logging it makes "the copy is faithful" a measurable statement) */
static const cmp_t CMP[NCMP] = {
    { MNU_ADDR, 0x0000u, 0x0400u },
    { PG0_ADDR, PG0_TPL_OFF, 0x0400u },
    { PGT_ADDR, PG1_TPL_OFF, 0x0400u },
};

/* Scan segments: disjoint, and their union is exactly [SCANLO, SCANHI) for the default range.
 * Order matters (see probe.h): the settings-mirror neighbourhood first, the menu block last. */
static const seg_t SEG[NSEG] = {
    { PRI_LO, PRI_HI },              /* 0  0x06130000..0x06140000  GX80-analogue neighbourhood  */
    { SCAN_LO_DEF, MENU_LO },        /* 1  0x05E00000..0x05EB0000  the low gap                     */
    { MENU_HI, PRI_LO },             /* 2  0x05F00000..0x06130000  heap / settings / TCB          */
    { PRI_HI, SCAN_HI_DEF },         /* 3  0x06140000..0x06400000  tail                            */
    { MENU_LO, MENU_HI },            /* 4  0x05EB0000..0x05F00000  the menu block itself (dumped)  */
};

/* --------------------------------------------------------------------------- state */
static cfg_t cfg;
static char cfgbuf[CFGBUF];

static char logb[LOGBUF];
static u32  logn;               /* bytes used                                                     */
static u32  logovf;             /* the log buffer ran out                                         */
static u32  logflushes;
static u32  logfail;

static u8 reg0[NREG_BYTES];     /* sample 1 (the baseline every later sample is differenced against) */
static u8 reg1[NREG_BYTES];     /* the newest sample (the one the hex dump prints)                  */
static u8 mir0[MIR_LEN], mir1[MIR_LEN];

static u32 csum[MAX_SAMPLES][NREG + 1u];
static u32 difc[MAX_SAMPLES][NREG + 1u];
static u32 smp_t[MAX_SAMPLES];
static u32 smp_match[MAX_SAMPLES];
static u32 smp_n;

static u32 seg_hits[NSEG];
static u32 nmatch, ncand, nmenu, nwide;
static cand_t cand[MAX_MATCH];
static cmpd_t cdiff[NCMP];
static u32 why = WHY_OK;

/* the optional experiment */
static u8  inj_pre[INJ_LEN];    /* the 8 bytes we found (and must give back)                       */
static u8  inj_new[INJ_LEN];    /* the 8 bytes we wrote (what a revert must re-check)              */
static u32 inj_sub;             /* the value-table pointer copied out of page 0 row 9              */
static u32 inj_armed;           /* 1 = our row is in the slot right now                            */
static u32 inj_patched;         /* sticky: this flight did write camera memory                     */
static u32 inj_refuse;          /* 0 = applied, else an INJ_CODE_* refusal                         */
static u32 inj_revert_rb[INJ_LEN];

/* ===========================================================================
 * log buffer: append-only, bounded, never trusts its input
 * ========================================================================= */
static void sb_s(sbuf *s, const char *z)
{
    u32 i = 0;
    while (z[i]) {                       /* PAYLOAD-RULES 2: indexed loop, never *p++ = *s++ */
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = z[i]; s->p++; s->n--; i++;
    }
}

static void sb_d(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0; i--) {
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = t[i - 1u]; s->p++; s->n--;
    }
}

static void sb_hx(sbuf *s, u32 v, u32 digits)
{
    static const char hx[] = "0123456789ABCDEF";
    u32 sh = (digits - 1u) * 4u;                             /* 8 -> 28,24,...,0 */
    for (;;) {
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--;
        if (!sh) break;
        sh -= 4u;
    }
}

static void sb_h8(sbuf *s, u32 v) { sb_hx(s, v, 8u); }
static void sb_h4(sbuf *s, u32 v) { sb_hx(s, v, 4u); }
static void sb_h2(sbuf *s, u32 v) { sb_hx(s, v, 2u); }

static void sb_bytes(sbuf *s, const u8 *p, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) { sb_s(s, " "); sb_h2(s, p[i]); }
}

static void lg_begin(sbuf *s)
{
    s->p = logb + logn;
    s->n = (logn + 1u < LOGBUF) ? (LOGBUF - 1u - logn) : 0u;
}

static void lg_end(sbuf *s)
{
    logn = (u32)(s->p - logb);
    if (logn >= LOGBUF) { logn = LOGBUF - 1u; logovf = 1u; }
}

/* truncate-write the whole log so far (PAYLOAD-RULES 8: mode 1 truncates, so every write leaves
 * the file holding exactly the complete log up to this point) */
static void log_flush(void)
{
    u32 w;
    if (!logn) return;
    logflushes++;
    w = probe_log_write(PROBE_LOG_PATH, (const u8 *)logb, logn);
    if (w != logn) logfail = 1u;
}

/* ===========================================================================
 * card config: 8.3 name, '#' comment, keys case-insensitive, "KEY=" / "KEY =" / "KEY "
 * ========================================================================= */
static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

/* Returns the key length when s[i..] starts with k AND the character after k ends the token, so
 * "HOOKX" is not "HOOK" and "SAMPLES" is not "SAMPLE". */
static u32 key_match(const char *s, u32 i, const char *k)
{
    u32 n = 0;
    for (;;) {
        int c;
        if (!k[n]) {
            c = (int)(unsigned char)s[i + n];
            if (c == 0 || c == '=' || c == ' ' || c == '\t' || c == '\r' || c == '\n') return n;
            return 0;
        }
        if (c_upper((int)(unsigned char)s[i + n]) != k[n]) return 0;
        n++;
    }
}

static u32 parse_u32(const char *s, u32 i, int *ok)
{
    u32 v = 0, any = 0, hex = 0;
    int d;
    while (s[i] == ' ' || s[i] == '\t') i++;
    if (s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X')) { hex = 1; i += 2; }
    for (;;) {
        int c = (int)(unsigned char)s[i];
        d = -1;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (hex && c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (hex && c >= 'A' && c <= 'F') d = c - 'A' + 10;
        if (d < 0) break;
        v = v * (hex ? 16u : 10u) + (u32)d;
        any = 1; i++;
    }
    *ok = (int)any;
    return v;
}

static u32 cfg_num(const char *buf, u32 i, u32 k, u32 lo, u32 hi, u32 *out)
{
    u32 j = i + k;
    int ok = 0;
    u32 v;
    while (buf[j] == ' ') j++;
    if (buf[j] == '=') j++;
    while (buf[j] == ' ') j++;
    v = parse_u32(buf, j, &ok);
    if (!ok || v < lo || v > hi) return 0;
    *out = v;
    return 1;
}

static void cfg_default(void)
{
    cfg.probe = 1u;            /* navv5's "read-only mode" flag: this payload has no other mode   */
    cfg.dumpmenu = 1u;         /* the new, unambiguous switch: 1 = dump, 0 = read nothing          */
    cfg.hook = 1u;             /* accepted for card-pack compatibility; INERT (no hook exists)     */
    cfg.frames = DEF_FRAMES;   /* accepted, inert (no frame hook to count)                         */
    cfg.hold_ms = DEF_HOLD_MS; /* used as the time budget for settle + samples                     */
    cfg.draw = 0u; cfg.intact = 0u; cfg.repair = 0u;   /* accepted, inert: nothing is painted   */
    cfg.settle_ms = DEF_SETTLE_MS;
    cfg.samples = DEF_SAMPLES;
    cfg.sample_ms = DEF_SAMPLE_MS;
    cfg.scan_lo = SCAN_LO_DEF;
    cfg.scan_hi = SCAN_HI_DEF;
    cfg.inject = 0u;           /* the experiment is OFF unless the card says INJECT=1               */
    cfg.revert = 1u;           /* ... and even then the 8 bytes go back before we return            */
    cfg.keys = 0u; cfg.file = 0u;
}

static int cfg_parse(u32 n)
{
    u32 i, k;
    int got = 0;
    cfgbuf[n] = 0;
    i = 0;
    while (cfgbuf[i]) {
        while (cfgbuf[i] == ' ' || cfgbuf[i] == '\t') i++;
        if (cfgbuf[i] == '#' || cfgbuf[i] == '\r' || cfgbuf[i] == '\n' || cfgbuf[i] == 0) {
            while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
            if (cfgbuf[i]) i++;
            continue;
        }
        if ((k = key_match(cfgbuf, i, "DUMPMENU")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.dumpmenu)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INJECT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.inject)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "REVERT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.revert)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "HOOK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.hook)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "FRAMES")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, 6000u, &cfg.frames)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 60000u, &cfg.hold_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "DRAW")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.draw)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "INTACT")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.intact)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "REPAIR")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.repair)) cfg.keys++;
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 60000u, &cfg.settle_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SAMPLE_MS")) != 0) {
            if (cfg_num(cfgbuf, i, k, 100u, 60000u, &cfg.sample_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SAMPLES")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, MAX_SAMPLES, &cfg.samples)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SCANLO")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0x04000000u, 0x0FFFFFFFu, &cfg.scan_lo)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SCANHI")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0x04000000u, 0x0FFFFFFFu, &cfg.scan_hi)) { cfg.keys++; got = 1; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return got;
}

static void cfg_load(void)
{
    int n = p_file_read(PROBE_CFG_PATH, cfgbuf, CFGBUF - 1u);
    if (n > 0) { cfg.file = 1u; (void)cfg_parse((u32)n); return; }
    n = p_file_read(PROBE_CFG_ALT, cfgbuf, CFGBUF - 1u);
    if (n > 0) { cfg.file = 2u; (void)cfg_parse((u32)n); }
}

/* clamp whatever the card asked for into something this flight can honour */
static void cfg_clamp(void)
{
    if (cfg.samples < 1u) cfg.samples = 1u;
    if (cfg.samples > MAX_SAMPLES) cfg.samples = MAX_SAMPLES;
    if (cfg.sample_ms < 100u) cfg.sample_ms = 100u;
    if (cfg.sample_ms > 60000u) cfg.sample_ms = 60000u;
    if (cfg.settle_ms > 60000u) cfg.settle_ms = 60000u;
    if (cfg.hold_ms > 60000u) cfg.hold_ms = 60000u;
    cfg.scan_lo &= ~(SCAN_STEP - 1u);
    cfg.scan_hi &= ~(SCAN_STEP - 1u);
    if (cfg.scan_hi <= cfg.scan_lo || cfg.scan_hi - cfg.scan_lo > 0x02000000u) {
        cfg.scan_lo = SCAN_LO_DEF;
        cfg.scan_hi = SCAN_HI_DEF;
        why = WHY_RANGE;
    }
}

static u32 budget_ms(void)
{
    u32 b;
    if (!cfg.hold_ms) return 30000u;            /* HOLD=0 on the card = "no budget": still bounded */
    b = cfg.hold_ms;
    if (b > 30000u) b = 30000u;
    return b;
}

/* ===========================================================================
 * sampling: copy the regions into our own buffer (READS ONLY) and fingerprint them
 * ========================================================================= */
static void grab(u8 *dst, u32 addr, u32 len)
{
    u32 i;
    for (i = 0; i < len; i += 4u) {
        u32 w = p_peek32(addr + i);
        dst[i + 0u] = (u8)(w & 0xFFu);
        dst[i + 1u] = (u8)((w >> 8) & 0xFFu);
        dst[i + 2u] = (u8)((w >> 16) & 0xFFu);
        dst[i + 3u] = (u8)((w >> 24) & 0xFFu);
    }
}

static u32 fnv32(const u8 *p, u32 n)
{
    u32 h = 2166136261u, i;
    for (i = 0; i < n; i++) { h ^= (u32)p[i]; h *= 16777619u; }
    return h;
}

static u32 bdiff(const u8 *a, const u8 *b, u32 n)
{
    u32 i, d = 0;
    for (i = 0; i < n; i++) if (a[i] != b[i]) d++;
    return d;
}

static void copy_bytes(u8 *d, const u8 *s, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) d[i] = s[i];
}

static u32 rd32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

/* ===========================================================================
 * the G_BLOCK candidate scan (probe.h carries the rule and the evidence for it)
 * ========================================================================= */
static u32 scan_one(u32 a)
{
    u32 tb;
    if ((p_peek32(a + GB_PAGE) & 0xFFFFu) != 0u) return 0u;      /* page (u16) == 0            */
    if (p_peek16(a + GB_ITEM) >= GB_ITEM_MAX) return 0u;         /* item < 0x200               */
    tb = p_peek32(a + GB_TABLE);
    if (tb < MENU_LO) return 0u;                                 /* not even the block         */
    if (p_peek8(a + GB_LEVEL) > 3u) return 0u;                   /* level 0..3                 */
    if (tb >= PROBE_TBL_HI) { nwide++; return 0u; }               /* the wide reading, counted  */
    nmatch++;
    if (ncand < MAX_MATCH && ((a < MENU_LO || a >= MENU_HI) || nmenu < MAX_MATCH_MENU)) {
        cand_t *c = &cand[ncand];
        u32 i;
        c->addr = a;
        c->page = p_peek32(a + GB_PAGE) & 0xFFFFu;
        c->item = p_peek16(a + GB_ITEM);
        c->value = p_peek16(a + GB_VALUE);
        c->level = p_peek8(a + GB_LEVEL);
        c->table = tb;
        for (i = 0; i < GB_SAVE; i++) c->raw[i] = p_peek8(a + i);
        if (a >= MENU_LO && a < MENU_HI) nmenu++;
        ncand++;
    }
    return 1u;
}

static void scan_seg(u32 idx)
{
    u32 lo = SEG[idx].lo, hi = SEG[idx].hi, a;
    if (lo < cfg.scan_lo) lo = cfg.scan_lo;
    if (hi > cfg.scan_hi) hi = cfg.scan_hi;
    if (lo >= hi) return;
    lo = (lo + (SCAN_STEP - 1u)) & ~(SCAN_STEP - 1u);
    /* a candidate is 0x28 bytes long, so it is only tested when its whole shape is inside the
     * requested range: the walk must never touch one byte past SCANHI (that is exactly the kind of
     * "I read one word into the next page" that can data-abort the camera). */
    for (a = lo; a + GB_SAVE <= hi; a += SCAN_STEP) {
        if (scan_one(a)) seg_hits[idx]++;
    }
}

static void scan_all(void)
{
    u32 i;
    ncand = 0u; nmatch = 0u; nmenu = 0u; nwide = 0u;
    for (i = 0; i < NSEG; i++) seg_hits[i] = 0u;
    for (i = 0; i < NSEG; i++) scan_seg(i);
}

/* ===========================================================================
 * the My Menu experiment (INJECT=1): three gates, one 8-byte row, dcache_clean, read back
 * ========================================================================= */
static void log_inject_pre(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[inject] pre="); sb_h8(&s, MYM_ADDR); sb_s(&s, ":");
    sb_bytes(&s, inj_pre, INJ_LEN);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_inject_sub(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[inject] sub_src="); sb_h8(&s, INJ_SUB_ROW); sb_s(&s, " sub="); sb_h8(&s, inj_sub);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_inject_refuse(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[inject] refuse=0x"); sb_h2(&s, inj_refuse);
    sb_s(&s, " reason=");
    if (inj_refuse == INJ_CODE_PRE) sb_s(&s, "slot_not_zero");
    else if (inj_refuse == INJ_CODE_SUB) sb_s(&s, "sub_outside_menu_block");
    else if (inj_refuse == INJ_CODE_OWN) sb_s(&s, "bytes_changed_since_read");
    else if (inj_refuse == INJ_CODE_WR) sb_s(&s, "write_readback_mismatch");
    else sb_s(&s, "unknown");
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_inject_wrote(void)
{
    sbuf s;
    u32 i, match = 1u;
    lg_begin(&s);
    sb_s(&s, "[inject] wrote=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_new[i]); }
    sb_s(&s, " readback=");
    for (i = 0; i < INJ_LEN; i++) {
        u8 b = p_peek8(MYM_ADDR + i);
        if (b != inj_new[i]) match = 0u;
        if (i) sb_s(&s, " ");
        sb_h2(&s, b);
    }
    sb_s(&s, " match="); sb_d(&s, match);
    sb_s(&s, "\n");
    lg_end(&s);
    if (!match) inj_refuse = INJ_CODE_WR;
}

static void inject_apply(void)
{
    u32 i, ok;
    if (!cfg.inject) return;                          /* INJECT=0: this function does nothing      */
    /* gate 1: the slot's first 8 bytes must still be what the model says: all zero */
    for (i = 0; i < INJ_LEN; i++) inj_pre[i] = p_peek8(MYM_ADDR + i);
    log_inject_pre();
    ok = 1u;
    for (i = 0; i < INJ_LEN; i++) if (inj_pre[i]) ok = 0u;
    if (!ok) { inj_refuse = INJ_CODE_PRE; log_inject_refuse(); return; }
    /* gate 2: the sub we copy must be a pointer into the menu block (never invent an address) */
    inj_sub = p_peek32(INJ_SUB_ROW + INJ_SUB_OFF);
    log_inject_sub();
    if (inj_sub < MENU_LO || inj_sub >= MENU_BLOCK_END) {
        inj_refuse = INJ_CODE_SUB; log_inject_refuse(); return;
    }
    /* gate 3: the bytes must still be the ones we just read (nothing -- us included -- changed
     * them in between), and this flight must not have patched them already */
    for (i = 0; i < INJ_LEN; i++) if (p_peek8(MYM_ADDR + i) != inj_pre[i]) ok = 0u;
    if (!ok || inj_armed) { inj_refuse = INJ_CODE_OWN; log_inject_refuse(); return; }

    /* the row: {u16 id, u8 state, u8 type, u32 sub} */
    inj_new[0] = (u8)(INJ_ID & 0xFFu);
    inj_new[1] = (u8)((INJ_ID >> 8) & 0xFFu);
    inj_new[2] = (u8)INJ_STATE;
    inj_new[3] = (u8)INJ_TYPE;
    inj_new[4] = (u8)(inj_sub & 0xFFu);
    inj_new[5] = (u8)((inj_sub >> 8) & 0xFFu);
    inj_new[6] = (u8)((inj_sub >> 16) & 0xFFu);
    inj_new[7] = (u8)((inj_sub >> 24) & 0xFFu);
    probe_store32(MYM_ADDR, rd32(inj_new));
    probe_store32(MYM_ADDR + 4u, rd32(inj_new + 4u));
    dcache_clean((void *)MYM_ADDR, INJ_LEN);          /* 0x0432688C, ARM mode, even address */
    inj_armed = 1u;
    inj_patched = 1u;
    log_inject_wrote();
    /* A failed read-back is logged (refuse=0x44) but the row stays armed on purpose: the revert
     * must still try to put the original 8 bytes back. */
}

static void log_inject_revert(u32 attempted, u32 ok)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[inject] revert=");
    if (!attempted) sb_s(&s, "skipped");
    else sb_s(&s, ok ? "ok" : "fail");
    sb_s(&s, " readback=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_revert_rb[i]); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void inject_revert(void)
{
    u32 i, attempted = 0u, ok = 1u;
    if (!cfg.inject) return;                          /* INJECT=0: nothing to give back            */
    if (!inj_armed) {                                 /* nothing of ours is there                  */
        if (cfg.revert) { for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i); }
        log_inject_revert(0u, 0u);
        return;
    }
    if (cfg.revert) {
        attempted = 1u;
        /* only put the bytes back if they are still ours (never overwrite somebody else's row) */
        for (i = 0; i < INJ_LEN; i++) if (p_peek8(MYM_ADDR + i) != inj_new[i]) ok = 0u;
        if (ok) {
            probe_store32(MYM_ADDR, rd32(inj_pre));
            probe_store32(MYM_ADDR + 4u, rd32(inj_pre + 4u));
            dcache_clean((void *)MYM_ADDR, INJ_LEN);
        }
        for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i);
        for (i = 0; i < INJ_LEN; i++) if (inj_revert_rb[i] != inj_pre[i]) ok = 0u;
        inj_armed = 0u;
        if (!ok) inj_refuse = INJ_CODE_RB;
    } else {
        for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i);
        ok = 0u;                                      /* REVERT=0: the row stays until power-off   */
    }
    log_inject_revert(attempted, ok);
}

/* ===========================================================================
 * the log
 * ========================================================================= */
static void log_addr(const char *what, u32 addr, u32 len)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] "); sb_s(&s, what);
    sb_s(&s, "="); sb_h8(&s, addr);
    sb_s(&s, "/"); sb_h8(&s, len);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_hdr(u32 t0)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] navprobe=1 v=2 gxld="); sb_h8(&s, p_peek32(0x00A13000u + 4u)); sb_s(&s, "\n");
    sb_s(&s, "[probe] when=entry verdict="); sb_s(&s, cfg.dumpmenu ? "DUMPMENU" : "SKIP");
    sb_s(&s, " patched=0 hooked=0 t0="); sb_d(&s, t0); sb_s(&s, "\n");
    sb_s(&s, "[probe] cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
    sb_s(&s, " probe="); sb_d(&s, cfg.probe);
    sb_s(&s, " dumpmenu="); sb_d(&s, cfg.dumpmenu);
    sb_s(&s, " hookreq="); sb_d(&s, cfg.hook);
    sb_s(&s, " hook=0 draw="); sb_d(&s, cfg.draw);
    sb_s(&s, " intact="); sb_d(&s, cfg.intact);
    sb_s(&s, " repair="); sb_d(&s, cfg.repair);
    sb_s(&s, " frames="); sb_d(&s, cfg.frames);
    sb_s(&s, " hold="); sb_d(&s, cfg.hold_ms);
    sb_s(&s, "\n[probe] settle="); sb_d(&s, cfg.settle_ms);
    sb_s(&s, " samples="); sb_d(&s, cfg.samples);
    sb_s(&s, " sample_ms="); sb_d(&s, cfg.sample_ms);
    sb_s(&s, " inject="); sb_d(&s, cfg.inject);
    sb_s(&s, " revert="); sb_d(&s, cfg.revert);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n");
    lg_end(&s);
    log_addr("addr_menu", MNU_ADDR, MNU_LEN);
    log_addr("addr_pgt2", PGT_ADDR, PGT_LEN);
    log_addr("addr_vtab", VTB_ADDR, VTB_LEN);
    log_addr("addr_subt", SUB_ADDR, SUB_LEN);
    log_addr("addr_rega", REGA_ADDR, REGA_LEN);
    log_addr("addr_regb", REGB_ADDR, REGB_LEN);
    log_addr("addr_pt0e", PT0E_ADDR, PT0E_LEN);
    log_addr("addr_mymenu", MYM_ADDR, MYM_LEN);
    log_addr("addr_mirror", MIR_ADDR, MIR_LEN);
    log_addr("addr_tpl", TPL_ADDR, MENU_BLOCK_LEN);
    lg_begin(&s);
    sb_s(&s, "[probe] scan lo="); sb_h8(&s, cfg.scan_lo);
    sb_s(&s, " hi="); sb_h8(&s, cfg.scan_hi);
    sb_s(&s, " step="); sb_d(&s, SCAN_STEP);
    sb_s(&s, " segs="); sb_d(&s, NSEG);
    sb_s(&s, " levelmax=3 itemmax="); sb_h4(&s, GB_ITEM_MAX);
    sb_s(&s, "\n[probe] layout page=0x00 item=0x02 value=0x04 level=0x0A table=0x0C save=");
    sb_h4(&s, GB_SAVE);
    sb_s(&s, " menu_len="); sb_h8(&s, MENU_BLOCK_LEN);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_skip(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] skip=1 reason=0x"); sb_h2(&s, WHY_DISARM);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[probe] done=1 samples=0 patched=0\n");
    lg_end(&s);
}

static void log_sample(u32 k)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[probe] sample="); sb_d(&s, k + 1u);
    sb_s(&s, " t="); sb_d(&s, smp_t[k]);
    sb_s(&s, "\n");
    for (i = 0; i <= NREG; i++) {
        const char *nm = (i < NREG) ? REG[i].name : "mirror";
        u32 addr = (i < NREG) ? REG[i].addr : MIR_ADDR;
        u32 len = (i < NREG) ? REG[i].len : MIR_LEN;
        sb_s(&s, "[probe] rgn "); sb_s(&s, nm);
        sb_s(&s, "="); sb_h8(&s, addr);
        sb_s(&s, " len="); sb_h8(&s, len);
        sb_s(&s, " fnv="); sb_h8(&s, csum[k][i]);
        sb_s(&s, " diff="); sb_d(&s, difc[k][i]);
        sb_s(&s, "\n");
    }
    lg_end(&s);
}

/* the three template comparisons; the first 8 differing bytes of each are kept for the final log */
static void log_cmp(void)
{
    sbuf s;
    u32 c;
    for (c = 0; c < NCMP; c++) {
        u32 i, diff = 0, n = 0;
        for (i = 0; i < CMP[c].len; i++) {
            u32 a = p_peek8(CMP[c].ram + i);
            u32 b = p_peek8(TPL_ADDR + CMP[c].tpl_off + i);
            if (a != b) {
                if (n < NOFF) { cdiff[c].off[n] = i; cdiff[c].ra[n] = a; cdiff[c].rb[n] = b; n++; }
                diff++;
            }
        }
        cdiff[c].n = n;
        lg_begin(&s);
        sb_s(&s, "[probe] cmp "); sb_h8(&s, CMP[c].ram); sb_s(&s, " vs tpl: same=");
        sb_d(&s, CMP[c].len - diff); sb_s(&s, " diff="); sb_d(&s, diff);
        sb_s(&s, " len="); sb_h8(&s, CMP[c].len);   /* the window this cmp covers (parser needs it) */
        sb_s(&s, "\n");
        lg_end(&s);
    }
}

static void log_matches_line(u32 k)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] matches="); sb_d(&s, nmatch);
    sb_s(&s, " detail="); sb_d(&s, ncand);
    sb_s(&s, " wide="); sb_d(&s, nwide);
    sb_s(&s, "\n");
    lg_end(&s);
    smp_match[k] = nmatch;
}

static void log_block(const u8 *p, const char *name, u32 addr, u32 len)
{
    sbuf s;
    u32 o, i;
    lg_begin(&s);
    sb_s(&s, "[probe] block="); sb_h8(&s, addr);
    sb_s(&s, " len="); sb_h8(&s, len);
    sb_s(&s, " name="); sb_s(&s, name);
    sb_s(&s, "\n");
    for (o = 0; o < len; o += 32u) {
        u32 n = len - o;
        if (n > 32u) n = 32u;
        sb_s(&s, "[hex] "); sb_h8(&s, addr + o); sb_s(&s, ":");
        for (i = 0; i < n; i++) { sb_s(&s, " "); sb_h2(&s, p[o + i]); }
        sb_s(&s, "\n");
        lg_end(&s);
        lg_begin(&s);
    }
    lg_end(&s);
}

static void log_cmpdiff(void)
{
    sbuf s;
    u32 c, i, total = 0;
    for (c = 0; c < NCMP; c++) total += cdiff[c].n;
    lg_begin(&s);
    sb_s(&s, "[probe] cmpdiffs="); sb_d(&s, total);
    sb_s(&s, " shown="); sb_d(&s, total);
    sb_s(&s, "\n");
    lg_end(&s);
    for (c = 0; c < NCMP; c++) {
        for (i = 0; i < cdiff[c].n; i++) {
            lg_begin(&s);
            sb_s(&s, "[probe] cmpdiff "); sb_h8(&s, CMP[c].ram);
            sb_s(&s, " off="); sb_h8(&s, cdiff[c].off[i]);
            sb_s(&s, " ram="); sb_h2(&s, cdiff[c].ra[i]);
            sb_s(&s, " tpl="); sb_h2(&s, cdiff[c].rb[i]);
            sb_s(&s, "\n");
            lg_end(&s);
        }
    }
}

static void log_segs(void)
{
    sbuf s;
    u32 i;
    for (i = 0; i < NSEG; i++) {
        lg_begin(&s);
        sb_s(&s, "[probe] seg i="); sb_d(&s, i);
        sb_s(&s, " lo="); sb_h8(&s, SEG[i].lo);
        sb_s(&s, " hi="); sb_h8(&s, SEG[i].hi);
        sb_s(&s, " hits="); sb_d(&s, seg_hits[i]);
        sb_s(&s, "\n");
        lg_end(&s);
    }
}

static void log_match_details(void)
{
    sbuf s;
    u32 i, o;
    for (i = 0; i < ncand; i++) {
        lg_begin(&s);
        sb_s(&s, "[probe] match addr="); sb_h8(&s, cand[i].addr);
        sb_s(&s, " page="); sb_h4(&s, cand[i].page);
        sb_s(&s, " item="); sb_h4(&s, cand[i].item);
        sb_s(&s, " value="); sb_h4(&s, cand[i].value);
        sb_s(&s, " level="); sb_d(&s, cand[i].level);
        sb_s(&s, " table="); sb_h8(&s, cand[i].table);
        sb_s(&s, "\n[hex] "); sb_h8(&s, cand[i].addr); sb_s(&s, ":");
        for (o = 0; o < GB_SAVE; o++) { sb_s(&s, " "); sb_h2(&s, cand[i].raw[o]); }
        sb_s(&s, "\n");
        lg_end(&s);
    }
}

static void log_footer(u32 samples_done, u32 cut)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[probe] samples_done="); sb_d(&s, samples_done);
    sb_s(&s, " cut="); sb_d(&s, cut);
    sb_s(&s, " patched="); sb_d(&s, inj_patched);
    sb_s(&s, " hooks=0\n");
    sb_s(&s, "[probe] total_matches="); sb_d(&s, nmatch);
    sb_s(&s, " detail="); sb_d(&s, ncand);
    sb_s(&s, " wide="); sb_d(&s, nwide);
    for (i = 0; i < samples_done; i++) {
        sb_s(&s, " m"); sb_d(&s, i + 1u); sb_s(&s, "="); sb_d(&s, smp_match[i]);
    }
    sb_s(&s, "\n[probe] ovf="); sb_d(&s, logovf);
    sb_s(&s, " logfail="); sb_d(&s, logfail);
    sb_s(&s, " flushes="); sb_d(&s, logflushes + 1u);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[probe] log="); sb_s(&s, PROBE_LOG_PATH);
    sb_s(&s, " bytes="); sb_d(&s, logn);
    sb_s(&s, "\n[probe] done=1\n");
    lg_end(&s);
}

/* ===========================================================================
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * ========================================================================= */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    u32 t0, budget, settle, k, cut = 0u;
    (void)status;

    init_mem();
    logn = 0u; logovf = 0u; logflushes = 0u; logfail = 0u; why = WHY_OK;
    smp_n = 0u; nmatch = 0u; ncand = 0u; nmenu = 0u; nwide = 0u;
    inj_armed = 0u; inj_patched = 0u; inj_refuse = 0u; inj_sub = 0u;
    t0 = p_ticks();

    cfg_default();
    cfg_load();
    cfg_clamp();
    budget = budget_ms();
    /* the settle may never eat the budget; the clamp is written back into cfg so the header of the
     * log states the delay the flight really used */
    if (cfg.settle_ms > budget / 2u) cfg.settle_ms = budget / 2u;
    settle = cfg.settle_ms;

    log_hdr(t0);
    log_flush();                                          /* write 1: the header is on the card */
    if (!cfg.dumpmenu) {                                  /* DUMPMENU=0: read nothing at all    */
        why = WHY_DISARM;
        log_skip();
        log_flush();
        return 0;
    }

    if (settle) dly_tsk(settle);

    for (k = 0; k < cfg.samples; k++) {
        u32 dt, i;
        if (k && cfg.sample_ms) dly_tsk(cfg.sample_ms);
        dt = p_ticks() - t0;
        if (dt > budget) { cut = 1u; break; }             /* the card's time budget, never overrun */

        for (i = 0; i < NREG; i++) grab(reg1 + REG[i].off, REG[i].addr, REG[i].len);
        grab(mir1, MIR_ADDR, MIR_LEN);
        if (k == 0u) { copy_bytes(reg0, reg1, NREG_BYTES); copy_bytes(mir0, mir1, MIR_LEN); }

        for (i = 0; i <= NREG; i++) {
            const u8 *now = (i < NREG) ? (reg1 + REG[i].off) : mir1;
            const u8 *ref = (i < NREG) ? (reg0 + REG[i].off) : mir0;
            u32 len = (i < NREG) ? REG[i].len : MIR_LEN;
            csum[k][i] = fnv32(now, len);
            difc[k][i] = bdiff(ref, now, len);
        }
        smp_t[k] = dt;
        log_sample(k);
        log_cmp();
        log_flush();                                      /* write 2..4: BEFORE the 6 MiB walk  */

        scan_all();                                       /* the only long read of the flight     */
        log_matches_line(k);
        smp_n = k + 1u;
    }

    if (smp_n == 0u) {
        why = WHY_NODATA;
        inject_revert();                                  /* nothing was armed, but be explicit  */
        log_footer(0u, cut);
        log_flush();
        return 0;
    }

    /* the newest sample, byte for byte, then the evidence around it */
    for (k = 0; k < NREG; k++) log_block(reg1 + REG[k].off, REG[k].name, REG[k].addr, REG[k].len);
    log_block(mir1, "mirror", MIR_ADDR, MIR_LEN);
    log_cmpdiff();
    log_segs();
    log_match_details();

    /* the optional experiment: after the pristine samples, before the footer */
    if (cfg.inject) {
        inject_apply();
        if (inj_armed) {                                  /* show the row we just wrote          */
            u8 post[MYM_LEN];
            grab(post, MYM_ADDR, MYM_LEN);
            log_block(post, "mymenu_post", MYM_ADDR, MYM_LEN);
        }
    }
    inject_revert();                                      /* REVERT=1: always try before leaving */

    log_footer(smp_n, cut);
    log_flush();                                          /* write 5: the whole dump             */

    return 0;                                             /* release: nothing else was patched   */
}
