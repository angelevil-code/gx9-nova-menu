/* navprobe3.c -- GX9 probe v3: dump the native-menu memory structures to a:\NOVAHOLD.LOG, detect
 * whether a patch from an earlier flight survived the power cycle, and optionally (MYMENU=1,
 * default 0) put i.Dynamic into My Menu by writing the CAMERA'S OWN LIST -- two bytes at
 * 0x0613B9F4 -- instead of hand-writing a row into page 0x15.
 *
 * WHY v3 (2026-12-09, A-level evidence in reports/menu-draw-2026-12-09.md 5)
 *   Page 0x15 (0x05EB9660) is My Menu, and the firmware REBUILDS all 23 of its slots at the end of
 *   every MenuRefreshStates (0x0413E53A) with 0x041386CC(1): for each of the 23 u16 items at
 *   0x0613B9F4 it finds the matching row in six source page tables and copies that row's EIGHT
 *   bytes into the slot (empty item -> {id 0, state 1}).  The call edge is
 *   0x0413E9D2 movs r0,#1 ; 0x0413E9D4 bl 0x041386CC.  The hardware dump has the list all 0xFFFF,
 *   which is exactly why the 23 slots read as {0,1}: they are BUILT, not empty leftovers.
 *   => a row written into 0x05EB9660 at boot is overwritten the next time the menu opens.
 *   => the minimal honest write is 0x0613B9F4 = 0x0019 (2 bytes); the firmware then copies the
 *      REAL page 0 row {id 0x19, state 4, type 1, sub 0x05EB5240} into My Menu slot 0 itself.
 *
 * WHAT IT STILL DOES (unchanged from v1/v2)
 *   Dumps the native-menu regions, compares them against the ROM template, scans
 *   0x05E00000..0x06400000 for the GX80-shaped menu-global block and logs everything to
 *   a:\NOVAHOLD.LOG in several truncate-writes so a crash still leaves the earlier evidence.
 *   The persistence check (four code sites, 0 = ORIG / 1 = our patch word / 2 = other) still runs
 *   BEFORE anything else, and a dirty site still refuses the experiment with 0x47 and zero writes.
 *
 * NEW READ-ONLY IN v3 (always executed, MYMENU=0 included)
 *   * the 23-item My Menu list 0x0613B9F4 (0x2E bytes) as items + bytes;
 *   * page 0x15 0x05EB9660 (0xC0 bytes = 23 slots + the live 0xF7 row) at entry, and again at the
 *     end of an MYMENU=1 flight;
 *   * the G_BLOCK twin 0x0613B0E0 (0x2C bytes), decoded as page/item/value/level/table;
 *   * the call-edge bytes 0x0413E9D2 (6 bytes: 01 20 F9 F7 7A FE = movs r0,#1; bl 0x041386CC).
 *
 * WHAT IT MUST NEVER DO
 *   * MYMENU=0: no store to any camera address at all.  The single store helper this image links
 *     (probe_store16) is not entered, and test_navprobe3_unicorn.py proves zero writes in the whole
 *     firmware window with unicorn's write hook.
 *   * MYMENU=1: TWO bytes at 0x0613B9F4 and nothing else -- not 0x05EB9660, not any table, not any
 *     terminator.  Gated four ways (persistence clean, the 23-item list empty, id 0x0019 present in
 *     page 0's table, the list unchanged since that read), then dcache_clean of the enclosing
 *     aligned line and a read-back.  500 ms later (dly_tsk) the list and slot 0 are re-read: a list
 *     put back to 0xFFFF is re-written ONCE, a slot 0 that now carries id 0x0019 is logged as the
 *     strongest success signal.  REVERT=1 (default) writes 0xFFFF back before the payload returns.
 *   * no hook, no framebuffer, no OSD: 0x0480A442 (the swap funnel) is only READ (4 bytes, for the
 *     persistence check); 0x03E9F098 (the stub slot) and 0x03E9F0C8 do not appear in this image at
 *     all.  The screenshot is untouched because the payload simply returns.
 *   * fail-closed: every step is bounded and every failure is a log line followed by the release
 *     path (revert, footer, return).  There is no loop that can wait on the camera: the optional
 *     slot watch is bounded by steps AND by p_ticks().
 *
 * TIMING (read this before running the MYMENU=1 card)
 *   The experiment is attempted EARLY (right after the read-only block, before the 3000 ms settle)
 *   so that the list is already set while the camera becomes usable: the user has the whole flight
 *   (settle + samples + the bounded watch) to open MENU -> My Menu, and the firmware then rebuilds
 *   slot 0 from our item.  The prescribed 500 ms re-check still happens immediately after the write;
 *   a late watch (default 6000 ms, WATCH=0 disables it) polls slot 0 every 250 ms.  If the early
 *   attempt is refused only because the list is not empty / changed (0x41/0x43 -- it may simply not
 *   be initialised yet at card-mount time), it is retried ONCE after the dump instead of failing the
 *   flight.  0x47 (persistence) and 0x42 (id absent) are permanent refusals.
 *
 * LAYOUT: out/GX9LDR_NAVPROBE3.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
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
    u32 mymenu, revert, watch_ms;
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

/* the optional experiment (v3 state) */
static u32 my_armed;            /* 1 = 0x0613B9F4 currently holds our item 0x0019                 */
static u32 my_patched;          /* sticky: this flight did write camera memory                     */
static u32 my_refuse;           /* 0 = not refused, else a MYL_GATE_* code                         */
static u32 my_defer;            /* 1 = the early attempt hit a transient gate; retry after the dump */
static u32 my_idx;              /* index of id 0x0019 in page 0's table (the source row)            */
static u32 my_src[4];           /* that row: {id, state, type, sub}                               */
static u32 my_writes;           /* 2-byte stores performed (install / one re-write / revert)        */
static u32 my_rb;               /* the last 16-bit read-back                                       */
static u32 my_reset;            /* 1 = the list was put back to 0xFFFF and we re-wrote it once      */
static u32 my_rewrites;         /* 0..MYL_REWRITE_MAX                                              */
static u32 my_slot_seen;        /* 1 = slot 0 was seen carrying id 0x0019 (the success signal)      */
static u32 my_slot_when;        /* 1 = seen by the 500 ms re-check, 2 = seen by the late watch     */
static u32 my_watch_steps;      /* polls the late watch performed                                 */
static u32 my_watch_found;      /* 1 = the watch stopped because slot 0 appeared                  */
static u32 my_late_ok;          /* the lift of the final list check                               */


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
    cfg.mymenu = 0u;           /* the experiment is OFF unless the card says MYMENU=1              */
    cfg.revert = 1u;           /* ... and even then the 2 bytes go back before we return           */
    cfg.watch_ms = DEF_WATCH_MS;  /* MYMENU=1: how long the list stays set for the user's menu open */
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
        } else if ((k = key_match(cfgbuf, i, "MYMENU")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.mymenu)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "WATCH")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 20000u, &cfg.watch_ms)) { cfg.keys++; got = 1; }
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
/* NOTE: copies FOUR bytes per iteration, so len MUST be a multiple of 4 -- a 46-byte window
 * (the 23-item list) would write dst[46] and dst[47] past the caller's buffer.  MYL_READ is
 * MYL_BYTES rounded up for exactly that reason, and the caller must only USE the first MYL_BYTES. */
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
 * The reads happen before the settle, before the samples and before the experiment, and are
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

/* v3 read-only: the 23-item My Menu list.  One read, then both the item line and the byte view
 * come from the same 46 bytes, so a concurrent write cannot make them disagree. */
static u32 myl_item(const u8 *raw, u32 i)
{
    return (u32)raw[2u * i] | ((u32)raw[2u * i + 1u] << 8);
}

static void sb_mylist(sbuf *s, const u8 *raw)
{
    u32 i;
    for (i = 0; i < MYL_N; i++) {
        if (i) sb_s(s, "/");
        sb_h4(s, myl_item(raw, i));
    }
}

static void log_mylist(const char *name, const char *head)
{
    sbuf s;
    u8 raw[MYL_READ];
    grab(raw, MYL_ADDR, MYL_READ);
    lg_begin(&s);
    sb_s(&s, head);
    sb_mylist(&s, raw);
    sb_s(&s, " (23)\n");
    lg_end(&s);
    log_block(raw, name, MYL_ADDR, MYL_BYTES);
}

/* page 0x15 (My Menu) as 24 rows: the 23 slots the builder owns + the live 0xF7 row.  The line
 * prints the first 8 rows; the block carries all 0xC0 bytes. */
static void log_p15view(const char *name, const char *head)
{
    sbuf s;
    u8 b[P15_VIEW_LEN];
    u32 r, i;
    grab(b, P15_VIEW, P15_VIEW_LEN);
    lg_begin(&s);
    sb_s(&s, head);
    for (r = 0; r < 8u; r++) {
        if (r) sb_s(&s, ",");
        for (i = 0; i < 8u; i++) sb_h2(&s, b[r * 8u + i]);
    }
    sb_s(&s, " (8 rows of 8)\n");
    lg_end(&s);
    log_block(b, name, P15_VIEW, P15_VIEW_LEN);
}

/* the GX80-shaped menu-global block on GX9: page/item/value/level/table, then the raw 0x2C bytes */
static void log_gblock(void)
{
    sbuf s;
    u8 b[GB_LEN];
    grab(b, GB_ADDR, GB_LEN);
    lg_begin(&s);
    sb_s(&s, "[probe] gblock page="); sb_h4(&s, (u32)p_peek16(GB_ADDR + GB_PAGE));
    sb_s(&s, " item="); sb_h4(&s, (u32)p_peek16(GB_ADDR + GB_ITEM));
    sb_s(&s, " value="); sb_h4(&s, (u32)p_peek16(GB_ADDR + GB_VALUE));
    sb_s(&s, " level="); sb_d(&s, (u32)p_peek8(GB_ADDR + GB_LEVEL));
    sb_s(&s, " table="); sb_h8(&s, p_peek32(GB_ADDR + GB_TABLE));
    sb_s(&s, "\n");
    lg_end(&s);
    log_block(b, "gblock", GB_ADDR, GB_LEN);
}

/* the MenuRefreshStates tail really is "movs r0,#1 ; bl 0x041386CC" (01 20 F9 F7 7A FE) */
static const u8 BLD_WANT[BLD_N] = { 0x01u, 0x20u, 0xF9u, 0xF7u, 0x7Au, 0xFEu };

static void log_mybuild(void)
{
    sbuf s;
    u8 b[BLD_N];
    u32 i, ok = 1u;
    for (i = 0; i < BLD_N; i++) b[i] = p_peek8(BLD_ADDR + i);
    for (i = 0; i < BLD_N; i++) if (b[i] != BLD_WANT[i]) ok = 0u;
    lg_begin(&s);
    sb_s(&s, "[probe] mybuild="); sb_h8(&s, BLD_ADDR); sb_s(&s, ":");
    for (i = 0; i < BLD_N; i++) sb_h2(&s, b[i]);
    sb_s(&s, " orig=");
    for (i = 0; i < BLD_N; i++) sb_h2(&s, BLD_WANT[i]);
    sb_s(&s, " ok="); sb_d(&s, ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * v3 B. the My Menu LIST experiment (MYMENU=1): gates, the 2-byte write, the delayed re-check,
 * the late watch and the safe revert
 *
 * THE MODEL (A-level, reports/menu-draw-2026-12-09.md 5)
 *   Page 0x15 is not a table we own: at the end of every MenuRefreshStates the firmware rebuilds
 *   all 23 slots with 0x041386CC(1) from the list at 0x0613B9F4 and six source page tables.  An
 *   empty list is why the 23 slots read {id 0, state 1}: they are BUILT, not untouched.  So the
 *   write that the firmware will honour is the LIST ITEM, and the minimal one is two bytes:
 *
 *       0x0613B9F4 = 0x0019      (item 0 of 23; 0xFFFF = empty)
 *
 *   On the next menu open the builder finds page 0's real row {id 0x19, state 4, type 1,
 *   sub 0x05EB5240} and copies its EIGHT bytes into slot 0 itself -- no invented pointer, no
 *   invented state, no invented title.  That is the whole experiment.
 *
 * GATES (any failure = a refusal and ZERO writes; the payload never guesses)
 *   0x47  a persistence site is not clean              (the v2 gate, unchanged)
 *   0x41  the 23-item list is not empty                (head 4 items logged apart; deferred once)
 *   0x42  id 0x0019 is absent from page 0's table      (permanent: the table is static)
 *   0x43  the list changed between the gate and the write (deferred once)
 *   0x44  the 2-byte write did not read back           (deferred once)
 *   0x45  revert refused: item 0 is not ours any more
 *
 * WHEN
 *   The attempt runs EARLY (before the settle) so the list is set while the camera comes up; the
 *   prescribed 500 ms re-check runs immediately after the write.  If the early attempt is refused
 *   only transiently (0x41/0x43/0x44) it is retried ONCE after the dump (my_defer), because at
 *   card-mount time the list may simply not be initialised yet.  0x47/0x42 are permanent.
 * ========================================================================= */
static void dsb_sy(void) { __asm__ __volatile__("dsb sy" ::: "memory"); }

static void myl_grab(u8 *raw) { grab(raw, MYL_ADDR, MYL_READ); }

static u32 myl_empty(const u8 *raw)
{
    u32 i;
    for (i = 0; i < MYL_N; i++) if (myl_item(raw, i) != (u32)MYL_EMPTY) return 0u;
    return 1u;
}

static u32 myl_head_empty(const u8 *raw)
{
    u32 i;
    for (i = 0; i < 4u; i++) if (myl_item(raw, i) != (u32)MYL_EMPTY) return 0u;
    return 1u;
}

/* the D-cache clean of the ENCLOSING aligned 64-byte window (0x0613B9C0..+0x3F): MYL_ADDR is
 * 0x14 mod 0x20, and clean-by-MVA must not be given an unaligned address. */
static void myl_clean(void)
{
    dcache_clean((void *)MYL_LINE_ADDR, MYL_LINE_LEN);
}

/* THE store: two bytes, the line clean, the barrier, the read-back.  This is the only caller of
 * probe_store16 in the image; it is called from mymenu_try() (install + one bounded re-write) and
 * mymenu_restore() (the revert) only, and check_navprobe3.py asserts exactly that. */
static u32 mymenu_put(u16 v)
{
    probe_store16(MYL_ADDR, v);
    myl_clean();
    dsb_sy();
    return (u32)p_peek16(MYL_ADDR);
}

static void log_mymenu_refuse(const char *reason)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_refuse=0x"); sb_h2(&s, my_refuse);
    sb_s(&s, " reason="); sb_s(&s, reason);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_mymenu_src(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_src id="); sb_h4(&s, my_src[0]);
    sb_s(&s, " idx="); sb_d(&s, my_idx);
    sb_s(&s, " state="); sb_d(&s, my_src[1]);
    sb_s(&s, " type="); sb_d(&s, my_src[2]);
    sb_s(&s, " sub="); sb_h8(&s, my_src[3]);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_mymenu_write(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_write addr="); sb_h8(&s, MYL_ADDR);
    sb_s(&s, " val="); sb_h4(&s, (u32)MYL_OUR_ID);
    sb_s(&s, " readback="); sb_h4(&s, my_rb);
    sb_s(&s, " ok="); sb_d(&s, (my_rb == (u32)MYL_OUR_ID) ? 1u : 0u);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_mymenu_reset(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_reset=1 rewrite="); sb_d(&s, my_rewrites);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_mymenu_other(const u8 *raw)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_reset=0 ok=0 why=list_not_ours item0=");
    sb_h4(&s, myl_item(raw, 0));
    sb_s(&s, "\n");
    lg_end(&s);
}

/* the strongest success signal: the firmware copied a REAL page-0 row into My Menu slot 0 */
static void log_mymenu_slot(u32 when)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_slot="); sb_h4(&s, (u32)p_peek16(MYM_ADDR));
    sb_s(&s, " state="); sb_d(&s, (u32)p_peek8(MYM_ADDR + 2u));
    sb_s(&s, " type="); sb_d(&s, (u32)p_peek8(MYM_ADDR + 3u));
    sb_s(&s, " sub="); sb_h8(&s, p_peek32(MYM_ADDR + 4u));
    sb_s(&s, " at="); sb_s(&s, when == 1u ? "recheck" : "watch");
    sb_s(&s, "\n");
    lg_end(&s);
}

/* Re-read the list and slot 0.  when: 1 = the prescribed 500 ms re-check, 2 = the late watch.
 * Returns 1 while item 0 still carries our 0x0019. */
static u32 mymenu_recheck(u32 when, u32 round)
{
    sbuf s;
    u8 raw[MYL_READ], slot[8];
    u32 i, ok, sid;
    myl_grab(raw);
    for (i = 0; i < 8u; i++) slot[i] = p_peek8(MYM_ADDR + i);
    ok = (myl_item(raw, 0) == (u32)MYL_OUR_ID) ? 1u : 0u;
    sid = (u32)slot[0] | ((u32)slot[1] << 8);
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_recheck list=");
    sb_mylist(&s, raw);
    sb_s(&s, " slot0=");
    for (i = 0; i < 8u; i++) sb_h2(&s, slot[i]);
    sb_s(&s, " ok="); sb_d(&s, ok);
    sb_s(&s, " round="); sb_d(&s, round);
    sb_s(&s, "\n");
    lg_end(&s);
    if (sid == (u32)MYL_OUR_ID) {
        if (!my_slot_seen) { my_slot_seen = 1u; my_slot_when = when; }
        log_mymenu_slot(my_slot_when);
    }
    return ok;
}

/* index of id 0x0019 in page 0's table, stopping at the 0xFFFF terminator (0x05EB08E0, 32 rows
 * + the terminator in the hardware dump; bounded by PT0E_LEN / 8 either way) */
static u32 mymenu_find_src(void)
{
    u32 i;
    for (i = 0; i < PT0E_LEN / 8u; i++) {
        u32 a = PT0E_ADDR + i * 8u;
        u32 id = (u32)p_peek16(a);
        if (id == 0xFFFFu) return 0u;
        if (id == (u32)MYL_OUR_ID) {
            my_idx = i;
            my_src[0] = id;
            my_src[1] = (u32)p_peek8(a + 2u);
            my_src[2] = (u32)p_peek8(a + 3u);
            my_src[3] = p_peek32(a + 4u);
            return 1u;
        }
    }
    return 0u;
}

/* phase 0 = early (before the settle), 1 = the one deferred retry (after the dump) */
static void mymenu_try(u32 phase)
{
    u8 raw[MYL_READ], raw2[MYL_READ];
    u32 i, ok, same;
    if (!cfg.mymenu || my_armed) return;
    if (phase && !my_defer) return;
    my_defer = 0u;
    my_refuse = 0u;

    /* gate 0: never install on top of a state we do not understand */
    if (pre_dirty) { my_refuse = MYL_GATE_PREV; log_mymenu_refuse("persistence_site_not_clean"); return; }

    /* gate 1: the list must be empty.  The head 4 items are checked first so the log says which
     * kind of "not empty" this is (an uninitialised region is zeros, a user list starts with ids). */
    myl_grab(raw);
    if (!myl_head_empty(raw)) {
        my_refuse = MYL_GATE_LIST; my_defer = 1u;
        log_mymenu_refuse("list_head_not_empty");
        return;
    }
    if (!myl_empty(raw)) {
        my_refuse = MYL_GATE_LIST; my_defer = 1u;
        log_mymenu_refuse("list_not_empty");
        return;
    }

    /* gate 2: the real page 0 row must exist (its index and bytes are logged for the report) */
    if (!mymenu_find_src()) {
        my_refuse = MYL_GATE_SRC;
        log_mymenu_refuse("id_0019_absent_from_page0");
        return;
    }
    log_mymenu_src();

    /* gate 3: what the gates judged must still be what is there */
    for (i = 0; i < MYL_BYTES; i++) raw2[i] = p_peek8(MYL_ADDR + i);
    same = 1u;
    for (i = 0; i < MYL_BYTES; i++) if (raw2[i] != raw[i]) same = 0u;
    if (!same) {
        my_refuse = MYL_GATE_CHG; my_defer = 1u;
        log_mymenu_refuse("list_changed_before_write");
        return;
    }

    /* the write: TWO bytes, then read back */
    my_writes++;
    my_rb = mymenu_put((u16)MYL_OUR_ID);
    log_mymenu_write();
    if (my_rb != (u32)MYL_OUR_ID) {
        my_refuse = MYL_GATE_WR; my_defer = 1u;
        log_mymenu_refuse("write_readback_mismatch");
        return;
    }
    my_armed = 1u;
    my_patched = 1u;

    /* the prescribed re-check: 500 ms via dly_tsk, never a busy wait */
    dly_tsk(MYL_RECHECK_MS);
    ok = mymenu_recheck(1u, 1u);
    if (!ok) {
        myl_grab(raw2);
        if (myl_head_empty(raw2)) {
            /* the list was put back to the empty state: rewrite ONCE (bounded by MYL_REWRITE_MAX) */
            my_reset = 1u;
            my_rewrites = MYL_REWRITE_MAX;
            my_writes++;
            my_rb = mymenu_put((u16)MYL_OUR_ID);
            log_mymenu_reset();
            log_mymenu_write();
            dly_tsk(MYL_RECHECK_MS);
            ok = mymenu_recheck(1u, 2u);
        } else {
            log_mymenu_other(raw2);
        }
    }
    if (!ok) my_armed = 0u;               /* whatever is there now is not ours: never touch it */
}

/* MYMENU=1: hold the list and watch slot 0 for a bounded window, so the user can open
 * MENU -> My Menu during the flight and the firmware's own builder can run.  Bounded twice: by
 * cfg.watch_ms and by MYL_WATCH_STEPS, so a stalled clock still cannot hang the payload. */
static void mymenu_watch(void)
{
    u32 t0, steps = 0u;
    sbuf s;
    if (!cfg.mymenu || !my_armed) return;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_watch=1 ms="); sb_d(&s, cfg.watch_ms);
    sb_s(&s, " step="); sb_d(&s, MYL_WATCH_STEP);
    sb_s(&s, "\n");
    lg_end(&s);
    t0 = p_ticks();
    while (cfg.watch_ms && steps < MYL_WATCH_STEPS) {
        if ((u32)p_peek16(MYM_ADDR) == (u32)MYL_OUR_ID) { my_watch_found = 1u; break; }
        if (p_ticks() - t0 >= cfg.watch_ms) break;
        dly_tsk(MYL_WATCH_STEP);
        steps++;
    }
    my_watch_steps = steps;
    my_late_ok = mymenu_recheck(2u, 0u);       /* the last look at list + slot 0 */
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_late ok="); sb_d(&s, my_late_ok);
    sb_s(&s, " steps="); sb_d(&s, my_watch_steps);
    sb_s(&s, " found="); sb_d(&s, my_watch_found);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void mymenu_restore(void)
{
    my_writes++;
    my_rb = mymenu_put((u16)MYL_EMPTY);
}

/* REVERT=1 (the default): put 0xFFFF back before the payload returns.  Never touches an item that
 * is not ours; one bounded retry if the read-back disagrees; logs the raw 16-bit read-back. */
static void mymenu_revert(void)
{
    u32 cur, ok = 1u, retry = 0u, refused = 0u;
    sbuf s;
    if (!cfg.mymenu) return;
    if (!my_armed) {
        lg_begin(&s);
        sb_s(&s, "[probe] mymenu_revert=skipped retry=0 readback=");
        sb_h4(&s, (u32)p_peek16(MYL_ADDR));
        sb_s(&s, "\n");
        lg_end(&s);
        return;
    }
    if (!cfg.revert) {
        my_armed = 0u;
        lg_begin(&s);
        sb_s(&s, "[probe] mymenu_revert=kept retry=0 readback=");
        sb_h4(&s, (u32)p_peek16(MYL_ADDR));
        sb_s(&s, " reason=revert_off\n");
        lg_end(&s);
        return;
    }
    cur = (u32)p_peek16(MYL_ADDR);
    my_rb = cur;                        /* the reverted/refused line shows the CURRENT item */
    if (cur == (u32)MYL_OUR_ID) {
        mymenu_restore();
        ok = (my_rb == (u32)MYL_EMPTY) ? 1u : 0u;
        if (!ok) {                       /* one bounded retry */
            retry = 1u;
            mymenu_restore();
            ok = (my_rb == (u32)MYL_EMPTY) ? 1u : 0u;
        }
    } else {
        refused = 1u;                    /* never overwrite what is not ours */
        ok = 0u;
        my_refuse = MYL_GATE_RB;
    }
    my_armed = 0u;
    lg_begin(&s);
    sb_s(&s, "[probe] mymenu_revert=");
    if (refused) sb_s(&s, "refused");
    else sb_s(&s, ok ? "ok" : "fail");
    sb_s(&s, " retry="); sb_d(&s, retry);
    sb_s(&s, " readback="); sb_h4(&s, my_rb);
    sb_s(&s, "\n");
    lg_end(&s);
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
    sb_s(&s, "[probe] navprobe=3 v=4 gxld="); sb_h8(&s, p_peek32(0x00A13000u + 4u)); sb_s(&s, "\n");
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
    sb_s(&s, " mymenu="); sb_d(&s, cfg.mymenu);
    sb_s(&s, " revert="); sb_d(&s, cfg.revert);
    sb_s(&s, " watch="); sb_d(&s, cfg.watch_ms);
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
    log_addr("addr_mylist", MYL_ADDR, MYL_BYTES);
    log_addr("addr_gblock", GB_ADDR, GB_LEN);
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
    sb_s(&s, "\n[probe] done=1 samples=0 patched="); sb_d(&s, my_patched);
    sb_s(&s, " mrs_ok="); sb_d(&s, mrs_ok);
    sb_s(&s, "\n");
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
    sb_s(&s, " patched="); sb_d(&s, my_patched);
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
    if (cfg.mymenu) {
        sb_s(&s, "\n[probe] mymenu_writes="); sb_d(&s, my_writes);
        sb_s(&s, " mymenu_rewrite="); sb_d(&s, my_rewrites);
        sb_s(&s, " mymenu_reset="); sb_d(&s, my_reset);
        sb_s(&s, " mymenu_slot_seen="); sb_d(&s, my_slot_seen);
        sb_s(&s, " mymenu_refuse=0x"); sb_h2(&s, my_refuse);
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
    my_armed = 0u; my_patched = 0u; my_refuse = 0u; my_defer = 0u; my_idx = 0u;
    my_writes = 0u; my_rb = 0u; my_reset = 0u; my_rewrites = 0u;
    my_slot_seen = 0u; my_slot_when = 0u; my_watch_steps = 0u; my_watch_found = 0u;
    my_late_ok = 0u;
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
    /* v2/v3: the persistence check comes BEFORE any install action, and before the long scan.  If
     * the camera reboots in the middle of the 6 MiB walk, the card already holds these four sites. */
    log_presit();
    log_mrs();
    log_mybuild();                                        /* the call edge that rebuilds page 0x15 */
    log_mylist("mylist", "[probe] mylist=");                       /* the 23-item list (what MYMENU writes) */
    log_p15view("p15v_pre", "[probe] p15=");                       /* page 0x15 before anything happens    */
    log_gblock();                                         /* the G80-shaped menu-global block     */
    log_flush();                                          /* write 1: header + presit + evidence  */

    /* v3: the experiment is attempted EARLY.  It is gated (persistence / empty list / source row /
     * unchanged), and its prescribed 500 ms re-check runs immediately; the list then stays set for
     * the rest of the flight so the user can open MENU -> My Menu while the payload is still
     * running, which is the only way the firmware's own builder can be observed. */
    mymenu_try(0u);

    if (!cfg.dumpmenu) {                                  /* DUMPMENU=0: no dump, but every
                                                           * read-only block above still ran     */
        why = WHY_DISARM;
        mymenu_revert();                                  /* give the two bytes back if we wrote */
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
        mymenu_revert();                                  /* nothing may be left behind          */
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

    /* the one deferred retry: the early attempt was refused by a gate that may simply not have been
     * satisfied yet at card-mount time (an uninitialised list, or a list that changed under us) */
    if (cfg.mymenu && !my_armed && my_defer) mymenu_try(1u);

    /* hold the list and watch slot 0 for the bounded window, then record what came out of it */
    mymenu_watch();
    if (cfg.mymenu) log_p15view("p15v_post", "[probe] p15_post=");

    mymenu_revert();                                      /* REVERT=1: always before the footer  */
    if (cfg.mymenu) log_mylist("mylist_final", "[probe] mylist_final=");

    log_footer(smp_n, cut);
    log_flush();                                          /* write 6: the whole dump             */

    return 0;                                             /* release: nothing else was touched   */
}
