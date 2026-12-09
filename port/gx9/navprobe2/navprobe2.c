/* navprobe2.c -- GX9 probe v2: dump the native-menu memory structures to a:\NOVAHOLD.LOG, detect
 * whether a patch from an earlier flight survived the power cycle, and optionally (INJECT=1,
 * default 0) put the i.Dynamic row into one empty My Menu slot with the corrected write order.
 *
 * WHY v2 (2026-12-09)
 *   Three facts from upstream NOVA and the independent flickering-star/lumix-firmware-research
 *   notes change the experiment:
 *     1. a menu row {u16 id, u8 state, u8 type, u32 sub} must be published sub -> state/type -> id,
 *        otherwise the camera can read "valid id + garbage sub" (v1 wrote both words at once);
 *     2. MenuRefreshStates (upstream 0x2152CC; GX9 service 0x0413E53A) rewrites the row state byte
 *        (+2) every time the menu opens, so the "did it take" signature must EXCLUDE +2 and the
 *        payload must re-check 500 ms after the write and rewrite (<=2 times) if it changed back;
 *     3. upstream unhook.h says the power switch does not clear RAM, so a patch from a previous
 *        flight may still be installed.  v2 reads the four sites below BEFORE anything else and
 *        classifies each word 0 = ORIG / 1 = one of our patch words / 2 = other.
 *
 * WHAT IT STILL DOES (unchanged from v1)
 *   Dumps the native-menu regions, compares them against the ROM template, scans
 *   0x05E00000..0x06400000 for the GX80-shaped menu-global block and logs everything to
 *   a:\NOVAHOLD.LOG in five/six truncate-writes so a crash still leaves the earlier evidence.
 *
 * WHAT IT MUST NEVER DO
 *   * INJECT=0: no store to any camera address at all.  The single store helper this image links
 *     (probe_store32) is not entered, and test_navprobe2_unicorn.py proves zero writes in the whole
 *     firmware window with unicorn's write hook.
 *   * INJECT=1: one 8-byte row at 0x05EB9660, gated by four checks (all four persistence sites are
 *     ORIG, slot all zero, the copied sub inside the menu block, the bytes unchanged since the
 *     read), written in the v2 order with dcache_clean after every store and dsb sy at the end,
 *     re-checked after 500 ms, and restored before returning unless REVERT=0.
 *   * no hook, no framebuffer, no OSD: 0x0480A442 (the swap funnel) is only READ (4 bytes, for the
 *     persistence check); 0x03E9F098 (the stub slot) and 0x03E9F0C8 do not appear in this image at
 *     all.  The screenshot is untouched because the payload simply returns.
 *   * fail-closed: every step is bounded and every failure is a log line followed by the release
 *     path (revert, footer, return).  There is no loop that can wait on the camera.
 *
 * WHAT A FLIGHT LOOKS LIKE
 *   entry(~boot, from the card-mount callback) -> read CFG -> log header -> READ THE FOUR
 *   PERSISTENCE SITES + MenuRefreshStates + page 0x15 context -> FLUSH -> settle (3000 ms) ->
 *   sample 1 -> log + FLUSH -> scan -> sample 2 (1 s later) -> ... -> sample 3 -> full hex of the
 *   newest sample + the candidate details -> [INJECT + 500 ms re-check + post dump] -> REVERT ->
 *   footer -> FLUSH -> return.  The persistence block is on the card before the settle, so even a
 *   data abort in the 6 MiB scan cannot lose it.
 *
 * LAYOUT: out/GX9LDR_NAVPROBE2.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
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

/* the optional experiment (v2 state) */
static u8  inj_pre[INJ_LEN];    /* the 8 bytes we found (and must give back)                       */
static u8  inj_new[INJ_LEN];    /* the 8 bytes we wrote (what a revert must re-check)              */
static u8  inj_final[INJ_LEN];  /* the 8 bytes read by the last delayed re-check                   */
static u32 inj_sub;             /* the value-table pointer copied out of page 0 row 9              */
static u32 inj_armed;           /* 1 = our row is in the slot right now                            */
static u32 inj_patched;         /* sticky: this flight did write camera memory                     */
static u32 inj_refuse;          /* 0 = applied, else an INJ_CODE_* refusal                         */
static u32 inj_revert_rb[INJ_LEN];
static u32 inj_recheck;         /* delayed verifications performed (>=1 after a write)             */
static u32 inj_rewrites;        /* rewrites performed (0..INJ_RETRY_MAX)                           */
static u32 inj_final_ok;        /* the state-excluded signature matched at the last check          */
static u32 inj_state_ok;        /* state byte == INJ_STATE at the last check                       */
static u32 inj_wseq_off[INJ_WSEQ_N];  /* in-payload write audit: offset written ...                 */
static u32 inj_wseq_val[INJ_WSEQ_N];  /* ... and the 32-bit value (so the log proves the order)     */
static u32 inj_wseq_n;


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
 * v2 A. the persistence check -- READ ONLY, before any install action
 *
 * Upstream NOVA's unhook.h says the power switch does not clear RAM, so a patch our earlier
 * payload installed can still be there after a "cold" boot.  Four code sites are read and
 * classified:
 *   0 = the known ORIGINAL word (clean: nothing of ours survived)
 *   1 = a 4-byte word one of our own payloads writes (a patch SURVIVED the power cycle)
 *   2 = anything else (a different firmware, or somebody else's patch)
 * The reads happen before the settle, before the samples and before the injection, and are
 * flushed to the card immediately: this is the flight's most important datum even if the long
 * scan later faults.
 * ========================================================================= */
typedef struct { u32 addr, orig, patch; const char *name; } pre_t;

static const pre_t PRE[PRE_N] = {
    { PRE_FUNNEL, PRE_FUNNEL_ORIG, PRE_FUNNEL_PATCH, "swap_funnel" },
    { PRE_PUB,    PRE_PUB_ORIG,    PRE_PUB_PATCH,    "publisher"   },
    { PRE_APP,    PRE_APP_ORIG,    PRE_APP_PATCH,    "applier"     },
    { PRE_KEY,    PRE_KEY_ORIG,    PRE_KEY_PATCH,    "key_pack"    },
};

static u32 pre_val[PRE_N];
static u32 pre_code[PRE_N];
static u32 pre_dirty;               /* 1 = at least one site is not ORIG                          */

static u32 presit_code(u32 val, u32 orig, u32 patch)
{
    if (val == orig) return 0u;
    if (val == patch) return 1u;
    return 2u;
}

/* four hex bytes in MEMORY order (the way the camera stores the word) */
static void sb_val(sbuf *s, u32 v)
{
    u32 b;
    for (b = 0; b < 4u; b++) sb_h2(s, (v >> (b * 8u)) & 0xFFu);
}

static void log_presit(void)
{
    sbuf s;
    u32 i;
    pre_dirty = 0u;
    for (i = 0; i < PRE_N; i++) {
        pre_val[i] = p_peek32(PRE[i].addr);
        pre_code[i] = presit_code(pre_val[i], PRE[i].orig, PRE[i].patch);
        if (pre_code[i] != 0u) pre_dirty = 1u;
    }
    lg_begin(&s);
    sb_s(&s, "[probe] presit=");
    for (i = 0; i < PRE_N; i++) {
        if (i) sb_s(&s, ",");
        sb_h8(&s, PRE[i].addr); sb_s(&s, ":"); sb_val(&s, pre_val[i]);
    }
    sb_s(&s, "\n[probe] presitcode=");
    for (i = 0; i < PRE_N; i++) {
        if (i) sb_s(&s, ",");
        sb_h8(&s, PRE[i].addr); sb_s(&s, ":"); sb_d(&s, pre_code[i]);
    }
    sb_s(&s, "\n");
    lg_end(&s);
    for (i = 0; i < PRE_N; i++) {
        lg_begin(&s);
        sb_s(&s, "[probe] presite site="); sb_h8(&s, PRE[i].addr);
        sb_s(&s, " name="); sb_s(&s, PRE[i].name);
        sb_s(&s, " val="); sb_val(&s, pre_val[i]);
        sb_s(&s, " code="); sb_d(&s, pre_code[i]);
        sb_s(&s, " why=");
        if (pre_code[i] == 0u) sb_s(&s, "orig");
        else if (pre_code[i] == 1u) sb_s(&s, "patch_alive");
        else sb_s(&s, "other");
        sb_s(&s, "\n");
        lg_end(&s);
    }
    lg_begin(&s);
    sb_s(&s, "[probe] presit_clean="); sb_d(&s, pre_dirty ? 0u : 1u);
    sb_s(&s, " prev="); sb_d(&s, pre_dirty);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* v2 C1: the GX9 MenuRefreshStates service entry must still be the image's bytes. */
static u32 mrs_val, mrs_ok;

static void log_mrs(void)
{
    sbuf s;
    mrs_val = p_peek32(MRS_ADDR);
    mrs_ok = (mrs_val == MRS_ORIG) ? 1u : 0u;
    lg_begin(&s);
    sb_s(&s, "[probe] mrs="); sb_h8(&s, MRS_ADDR); sb_s(&s, ":");
    sb_val(&s, mrs_val);
    sb_s(&s, " orig="); sb_val(&s, MRS_ORIG);
    sb_s(&s, " ok="); sb_d(&s, mrs_ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_block(const u8 *p, const char *name, u32 addr, u32 len);

/* v2 C2: the 0x40 bytes before and after page 0x15, before the write and (post=1) after it. */
static void log_p15ctx(u32 post)
{
    u8 b[P15_CTX_LEN];
    grab(b, P15_PRE_ADDR, P15_CTX_LEN);
    log_block(b, post ? "p15_pre_post" : "p15_pre", P15_PRE_ADDR, P15_CTX_LEN);
    grab(b, P15_AFT_ADDR, P15_CTX_LEN);
    log_block(b, post ? "p15_aft_post" : "p15_aft", P15_AFT_ADDR, P15_CTX_LEN);
}

/* ===========================================================================
 * v2 B. the My Menu experiment (INJECT=1): gates, ordered write, delayed re-check, safe revert
 *
 * WRITE ORDER (v2 evidence: upstream NOVA natmenu.h + the independent
 * flickering-star/lumix-firmware-research notes): the camera may read the row table at any
 * moment, so a row is published in exactly this order:
 *   1. sub          one 32-bit store at +4; the id is still 0, so the row is unclaimed
 *   2. state/type   one 32-bit store at +0 with the id bytes forced to 0
 *   3. id           one 32-bit store at +0 that finally names the row
 * Each step is an independent aligned 32-bit store followed by dcache_clean of the 32-byte line;
 * the sequence ends with dsb sy and one more clean.  A single 8-byte copy (v1's approach) can
 * expose "valid id + garbage sub", which is what the new order removes.
 *
 * RE-CHECK: MenuRefreshStates rewrites the row state byte (+2) every time the menu opens.  500 ms
 * after the write (dly_tsk -- never a busy wait) the 8 bytes are read again; if anything changed
 * back, the row is rewritten in the same order, at most INJ_RETRY_MAX times, and every round is
 * logged.  The *signature* that decides "did our row take" EXCLUDES the state byte, because the
 * camera is allowed to own that byte; the re-check itself still wants state == INJ_STATE.
 *
 * REVERT (REVERT=1, the default) runs on every exit path.  It restores in the safe reverse order:
 * id/state/type first (the row stops being claimed), then sub -- never sub first.  The ownership
 * test also excludes the state byte, so a camera-rewritten state cannot make us refuse to restore
 * our own row.
 * ========================================================================= */
static void dsb_sy(void) { __asm__ __volatile__("dsb sy" ::: "memory"); }

static void inj_line_clean(void)
{
    dcache_clean((void *)MYM_ADDR, INJ_LINE_LEN);     /* 0x0432688C, ARM mode, even address */
}

static void inj_note(u32 off, u32 val)
{
    if (inj_wseq_n < INJ_WSEQ_N) {
        inj_wseq_off[inj_wseq_n] = off;
        inj_wseq_val[inj_wseq_n] = val;
        inj_wseq_n++;
    }
}

static void inj_write_row(void)
{
    u32 w_st = (((u32)INJ_STATE) << 16) | (((u32)INJ_TYPE) << 24);   /* id = 0, state, type */
    u32 w_sub = rd32(inj_new + 4u);
    u32 w_id = rd32(inj_new);
    probe_store32(MYM_ADDR + 4u, w_sub);              /* 1. sub: the pointer first            */
    inj_note(4u, w_sub);
    inj_line_clean();
    probe_store32(MYM_ADDR, w_st);                    /* 2. state/type, id still zero         */
    inj_note(0u, w_st);
    inj_line_clean();
    probe_store32(MYM_ADDR, w_id);                    /* 3. id: the row becomes visible       */
    inj_note(0u, w_id);
    inj_line_clean();
    dsb_sy();                                         /* the barrier the clean does not give  */
    inj_line_clean();
}

/* reverse order: id/state/type first (unclaims the row), sub last */
static void inj_restore_row(void)
{
    probe_store32(MYM_ADDR, rd32(inj_pre));
    inj_note(0u, rd32(inj_pre));
    inj_line_clean();
    probe_store32(MYM_ADDR + 4u, rd32(inj_pre + 4u));
    inj_note(4u, rd32(inj_pre + 4u));
    inj_line_clean();
    dsb_sy();
    inj_line_clean();
}

/* The row signature EXCLUDES the state byte (+2): see the block comment above. */
static u32 inj_sig_ok(const u8 *b, const u8 *want)
{
    u32 i;
    for (i = 0; i < INJ_LEN; i++) {
        if (i == INJ_STATE_OFF) continue;
        if (b[i] != want[i]) return 0u;
    }
    return 1u;
}

static u32 inj_state_is(const u8 *b, u32 st)
{
    return (b[INJ_STATE_OFF] == (u8)st) ? 1u : 0u;
}

static u32 inj_diff_bits(const u8 *b)
{
    u32 i, bits = 0u;
    for (i = 0; i < INJ_LEN; i++) if (b[i] != inj_new[i]) bits |= (1u << i);
    return bits;
}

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
    else if (inj_refuse == INJ_CODE_PREV) sb_s(&s, "persistence_site_not_clean");
    else sb_s(&s, "unknown");
    sb_s(&s, "\n");
    lg_end(&s);
}

/* one line: the order, the in-payload write audit, and the immediate read-back */
static void log_inject_wrote(void)
{
    sbuf s;
    u8 rb[INJ_LEN];
    u32 i, sig, st;
    for (i = 0; i < INJ_LEN; i++) rb[i] = p_peek8(MYM_ADDR + i);
    sig = inj_sig_ok(rb, inj_new);
    st = inj_state_is(rb, INJ_STATE);
    lg_begin(&s);
    sb_s(&s, "[inject] inject_seq=sub,statetype,id\n[inject] inject_wseq=");
    for (i = 0; i < inj_wseq_n; i++) {
        if (i) sb_s(&s, ",");
        sb_s(&s, "+"); sb_h2(&s, inj_wseq_off[i]); sb_s(&s, ":"); sb_h8(&s, inj_wseq_val[i]);
    }
    sb_s(&s, "\n[inject] wrote=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_new[i]); }
    sb_s(&s, " readback=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, rb[i]); }
    sb_s(&s, " match="); sb_d(&s, sig);            /* signature: state byte excluded */
    sb_s(&s, " state_ok="); sb_d(&s, st);
    sb_s(&s, "\n");
    lg_end(&s);
    if (!sig) inj_refuse = INJ_CODE_WR;
}

static void log_inject_recheck(u32 round, u32 bits, u32 sig, u32 st)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[inject] recheck round="); sb_d(&s, round);
    sb_s(&s, " diff=0x"); sb_h8(&s, bits);
    sb_s(&s, " sig="); sb_d(&s, sig);
    sb_s(&s, " state_ok="); sb_d(&s, st);
    sb_s(&s, " bytes=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_final[i]); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_inject_rewrite(u32 n, u32 bits)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[inject] rewrite="); sb_d(&s, n);
    sb_s(&s, " why=diff:0x"); sb_h8(&s, bits);
    sb_s(&s, " bytes=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_final[i]); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_inject_final(void)
{
    sbuf s;
    u32 i, id_ok = 1u;
    if (inj_final[0] != inj_new[0] || inj_final[1] != inj_new[1]) id_ok = 0u;
    lg_begin(&s);
    sb_s(&s, "[inject] inject_recheck="); sb_d(&s, inj_recheck);
    sb_s(&s, " inject_rewrite="); sb_d(&s, inj_rewrites);
    sb_s(&s, "\n[inject] inject_final=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_final[i]); }
    sb_s(&s, " sig_ok="); sb_d(&s, inj_final_ok);
    sb_s(&s, " state_ok="); sb_d(&s, inj_state_ok);
    sb_s(&s, " id_ok="); sb_d(&s, id_ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void inject_apply(void)
{
    u32 i, ok, round, bits;
    if (!cfg.inject) return;              /* INJECT=0: the whole write path is not entered      */
    if (inj_armed) return;
    /* v2 gate 0: never install on top of a state we do not understand */
    if (pre_dirty) { inj_refuse = INJ_CODE_PREV; log_inject_refuse(); return; }
    for (i = 0; i < INJ_LEN; i++) inj_pre[i] = p_peek8(MYM_ADDR + i);
    log_inject_pre();
    ok = 1u;
    for (i = 0; i < INJ_LEN; i++) if (inj_pre[i]) ok = 0u;
    if (!ok) { inj_refuse = INJ_CODE_PRE; log_inject_refuse(); return; }
    inj_sub = p_peek32(INJ_SUB_ROW + INJ_SUB_OFF);
    log_inject_sub();
    if (inj_sub < MENU_LO || inj_sub >= MENU_BLOCK_END) {
        inj_refuse = INJ_CODE_SUB; log_inject_refuse(); return;
    }
    ok = 1u;
    for (i = 0; i < INJ_LEN; i++) if (p_peek8(MYM_ADDR + i) != inj_pre[i]) ok = 0u;
    if (!ok) { inj_refuse = INJ_CODE_OWN; log_inject_refuse(); return; }

    /* the row: {u16 id, u8 state, u8 type, u32 sub} */
    inj_new[0] = (u8)(INJ_ID & 0xFFu);
    inj_new[1] = (u8)((INJ_ID >> 8) & 0xFFu);
    inj_new[2] = (u8)INJ_STATE;
    inj_new[3] = (u8)INJ_TYPE;
    inj_new[4] = (u8)(inj_sub & 0xFFu);
    inj_new[5] = (u8)((inj_sub >> 8) & 0xFFu);
    inj_new[6] = (u8)((inj_sub >> 16) & 0xFFu);
    inj_new[7] = (u8)((inj_sub >> 24) & 0xFFu);

    inj_wseq_n = 0u;
    inj_recheck = 0u;
    inj_rewrites = 0u;
    inj_final_ok = 0u;
    inj_state_ok = 0u;
    inj_write_row();
    inj_armed = 1u;
    inj_patched = 1u;
    log_inject_wrote();

    /* delayed re-check: dly_tsk, never a busy wait */
    for (round = 0; round <= INJ_RETRY_MAX; round++) {
        dly_tsk(INJ_RECHECK_MS);
        for (i = 0; i < INJ_LEN; i++) inj_final[i] = p_peek8(MYM_ADDR + i);
        inj_recheck++;
        bits = inj_diff_bits(inj_final);
        inj_final_ok = inj_sig_ok(inj_final, inj_new);
        inj_state_ok = inj_state_is(inj_final, INJ_STATE);
        log_inject_recheck(round + 1u, bits, inj_final_ok, inj_state_ok);
        if (bits == 0u || round == INJ_RETRY_MAX) break;
        inj_rewrites++;
        log_inject_rewrite(round + 1u, bits);
        inj_write_row();                  /* the camera changed something back: write again */
    }
    if (inj_final_ok) inj_refuse = 0u;
    log_inject_final();
}

static void log_inject_revert(u32 attempted, u32 ok, u32 retry, u32 refused)
{
    sbuf s;
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[inject] revert=");
    if (!attempted) sb_s(&s, "skipped");
    else if (refused) sb_s(&s, "refused");
    else sb_s(&s, ok ? "ok" : "fail");
    sb_s(&s, " retry="); sb_d(&s, retry);
    sb_s(&s, " readback=");
    for (i = 0; i < INJ_LEN; i++) { if (i) sb_s(&s, " "); sb_h2(&s, inj_revert_rb[i]); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void inject_revert(void)
{
    u32 i, attempted = 0u, ok = 1u, retry = 0u, ours, refused = 0u;
    u8 cur[INJ_LEN];
    if (!cfg.inject) return;                          /* INJECT=0: nothing to give back */
    if (!inj_armed) { log_inject_revert(0u, 0u, 0u, 0u); return; }
    if (cfg.revert) {
        attempted = 1u;
        for (i = 0; i < INJ_LEN; i++) cur[i] = p_peek8(MYM_ADDR + i);
        ours = inj_sig_ok(cur, inj_new);
        if (ours) {
            inj_restore_row();
            for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i);
            ok = 1u;
            for (i = 0; i < INJ_LEN; i++) if (inj_revert_rb[i] != inj_pre[i]) ok = 0u;
            if (!ok) {                       /* one bounded retry: the camera may race the state */
                retry = 1u;
                inj_restore_row();
                for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i);
                ok = 1u;
                for (i = 0; i < INJ_LEN; i++) if (inj_revert_rb[i] != inj_pre[i]) ok = 0u;
            }
        } else {                             /* never overwrite somebody else's row */
            refused = 1u;
            ok = 0u;
            for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = cur[i];
            inj_refuse = INJ_CODE_RB;
        }
    } else {
        for (i = 0; i < INJ_LEN; i++) inj_revert_rb[i] = p_peek8(MYM_ADDR + i);
        ok = 0u;                             /* REVERT=0: the row stays until power-off */
    }
    inj_armed = 0u;
    log_inject_revert(attempted, ok, retry, refused);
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
    sb_s(&s, "[probe] navprobe=2 v=3 gxld="); sb_h8(&s, p_peek32(0x00A13000u + 4u)); sb_s(&s, "\n");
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
    u32 i;
    lg_begin(&s);
    sb_s(&s, "[probe] skip=1 reason=0x"); sb_h2(&s, WHY_DISARM);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[probe] presit_codes=");
    for (i = 0; i < PRE_N; i++) sb_d(&s, pre_code[i]);
    sb_s(&s, " presit_clean="); sb_d(&s, pre_dirty ? 0u : 1u);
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
    sb_s(&s, "\n[probe] presit_codes=");
    for (i = 0; i < PRE_N; i++) sb_d(&s, pre_code[i]);
    sb_s(&s, " presit_clean="); sb_d(&s, pre_dirty ? 0u : 1u);
    sb_s(&s, " mrs_ok="); sb_d(&s, mrs_ok);
    sb_s(&s, "\n[probe] ovf="); sb_d(&s, logovf);
    sb_s(&s, " logfail="); sb_d(&s, logfail);
    sb_s(&s, " flushes="); sb_d(&s, logflushes + 1u);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    if (cfg.inject) {
        sb_s(&s, "\n[probe] inject_recheck="); sb_d(&s, inj_recheck);
        sb_s(&s, " inject_rewrite="); sb_d(&s, inj_rewrites);
        sb_s(&s, " inject_sig_ok="); sb_d(&s, inj_final_ok);
        sb_s(&s, " inject_state_ok="); sb_d(&s, inj_state_ok);
        sb_s(&s, " inj_refuse=0x"); sb_h2(&s, inj_refuse);
    }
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
    inj_recheck = 0u; inj_rewrites = 0u; inj_final_ok = 0u; inj_state_ok = 0u; inj_wseq_n = 0u;
    pre_dirty = 0u; mrs_val = 0u; mrs_ok = 0u;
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
    /* v2: the persistence check comes BEFORE any install action, and before the long scan.  If the
     * camera reboots in the middle of the 6 MiB walk, the card already holds these four sites. */
    log_presit();
    log_mrs();
    log_p15ctx(0u);                                       /* the 0x40 bytes around page 0x15    */
    log_flush();                                          /* write 1: header + presit + context */
    if (!cfg.dumpmenu) {                                  /* DUMPMENU=0: no dump, but the 16 B
                                                           * persistence read above still ran   */
        why = WHY_DISARM;
        inject_revert();                                  /* nothing armed; logs revert=skipped  */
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
            log_p15ctx(1u);                               /* the same 0x40 windows, after        */
        }
    }
    inject_revert();                                      /* REVERT=1: always try before leaving */

    log_footer(smp_n, cut);
    log_flush();                                          /* write 6: the whole dump             */

    return 0;                                             /* release: nothing else was patched   */
}
