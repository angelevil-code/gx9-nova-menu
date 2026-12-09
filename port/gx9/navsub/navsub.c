/* navsub.c -- ONE experiment: give page-0 row 0x7C (4K PHOTO) a synthetic `sub` value table and
 * see whether the firmware's own level-2 commit path really accepts it.
 *
 * WHY
 *   reports/sub-zero-revive-2026-12-09.md (A grade) established the gate semantics:
 *     - lookup(table,item) returns the row's u32 at +4 (the "sub") with no validation;
 *     - available(sub,value) walks 8-byte {u16 value,u8 state,u8 type,u32 0} entries and returns 1
 *       only on state==4, terminated by 0xFFFF, with no length and no upper bound;
 *     - the level-2 gate uses lookup -> available and NEVER checks the row state.
 *   Row 0x7C has sub==0, so the gate rejects every value and the case body never runs.  Put a
 *   24-byte table at 0x03E9F200, point the row's sub at it, and the same gate admits value 0/3.
 *   This payload does exactly that, one step per log line, and gives every byte back.
 *
 * THE SEVEN STEPS (the report's §3 order; each step is logged and flushed BEFORE the next one)
 *   1  pure-read pre-check  p_call(0x0413F891, 2, 0x05EB08E0, 0x7C, value) == 0  [gate_pre]
 *      (a pre-existing 1 means the gate is already open through some other path -> abort=pre_ok,
 *       zero writes)
 *   2  write 32 B 0xFF at 0x03E9F200, then the 24 B table {0,4},{3,4},{FFFF}; read back 24 B
 *   3  write 0x05EB0994 = 0x03E9F200; read back
 *   4  the same pre-check again == 1  [gate_post]
 *   5  G_BLOCK {page 0,item 0x7C,value=SUBVAL,level 2,table 0x05EB08E0} -> p_call(0x04270043);
 *      the success tail 0x41AFE5E sets the one-bit latch 0x061293F8 -- cleared before the call,
 *      read after it, so "apply=1" proves the case body's success tail ran.  The reject side
 *      effect 0x41A555E is NOT entered: the gate was called with the identical arguments one
 *      instruction earlier and returned 1, and the row/sub/table bytes are re-verified unchanged.
 *   6  read 0x03EAF088 bit9.  value 0 -> must stay 0; value 3 -> must be 1, then clear it and
 *      verify 0.  (mirror+0x3910 bit9 is derived: logged, restored to its baseline bit, never a
 *      PASS/FAIL criterion -- the report's R7.)
 *   7  restore: sub -> 0, table area -> 32 B 0xFF, eep -> baseline, mirror bit -> baseline,
 *      G_BLOCK -> baseline; compare all of them again.
 *
 * SUBVAL selects one of the two table values: 0 -> value 0 ("net change 0" first flight),
 * 1 -> value 3 (the objective read-back).  Value 1 itself cannot be the objective probe: the 0x7C
 * case body branches 1 and 7 to screen commands (A: 0x0426E930/0x0426E936) and never reaches the
 * bit9 setter, so a table value of 1 would produce no eep change at all.
 *
 * SAFETY
 *   SUB0=0 (default) is a READ-ONLY baseline.  ns_store32() is the image's only store helper and
 *   the write path is structurally unreachable: entry() calls ns_experiment() only in the
 *   cfg.sub0 branch, and ns_experiment/ns_recover/ns_dispatch each start with "if (!cfg.sub0)
 *   return".  test_navsub_unicorn.py audits ZERO writes in 0x03E00000..0x0A000000 for every
 *   SUB0=0 scenario (clean, dirty hole, bad row, pre_ok).
 *   SUB0=1 is fail-closed: preflight (row id/state/type/sub, eep bit9, hole contents, apply latch
 *   shape, pre-gate) must all pass before the first write; every later mismatch jumps to
 *   ns_recover() and logs abort=step_N.  G_BLOCK is saved and restored around the one call.
 *   No hook, no screen takeover, no code patch, no flash: every change is RAM and a reboot also
 *   restores the menu model from the ROM template.
 *
 * LAYOUT: out/GX9LDR_NAVSUB.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
 */
#include "plat_gx9.h"
#include "navsub.h"

/* --------------------------------------------------------------------------- types / state */
typedef struct { u32 sub0, subval, settle_ms, probe, keys, file; } cfg_t;
typedef struct { char *p; u32 n; } sbuf;

static cfg_t cfg;
static char cfgbuf[NS_CFGBUF];

static char logb[NS_LOGBUF];
static u32  logn;               /* bytes used                                                    */
static u32  logovf;             /* the log buffer ran out                                        */
static u32  logflushes;
static u32  logfail;

/* experiment state */
static u32 gb_pre[NS_GB_WORDS]; /* G_BLOCK before the first poke                                 */
static u32 eep0, mir0;          /* baseline words                                                */
static u32 apply_pre;           /* the success-tail latch before we cleared it                   */
static u32 f_wrote_hole, f_wrote_sub, f_gb_dirty, f_apply_cleared;
static u32 f_changed_eep, f_changed_mir;
static u32 ns_writes;           /* every ns_store32() call (0 for SUB0=0)                        */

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
    u32 sh = (digits - 1u) * 4u;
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
    s->n = (logn + 1u < NS_LOGBUF) ? (NS_LOGBUF - 1u - logn) : 0u;
}

static void lg_end(sbuf *s)
{
    logn = (u32)(s->p - logb);
    if (logn >= NS_LOGBUF) { logn = NS_LOGBUF - 1u; logovf = 1u; }
}

/* truncate-write the whole log so far (PAYLOAD-RULES 8: mode 1 truncates).  The experiment calls
 * this after every step, so a crash still leaves the complete evidence up to the last step. */
static void log_flush(void)
{
    u32 w;
    if (!logn) return;
    logflushes++;
    w = ns_log_write(NS_LOG_PATH, (const u8 *)logb, logn);
    if (w != logn) logfail = 1u;
}

/* ===========================================================================
 * card config: 8.3 name, '#' comment, keys case-insensitive, "KEY=" / "KEY =" / "KEY "
 * ========================================================================= */
static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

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
    cfg.sub0 = 0u;             /* the experiment is OFF unless the card says SUB0=1             */
    cfg.subval = 0u;           /* 0 -> table value 0 (net change 0); 1 -> value 3 (bit9 probe)  */
    cfg.settle_ms = NS_DEF_SETTLE;
    cfg.probe = 1u;            /* accepted for card compatibility; inert (no probe, no keys)    */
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
        if ((k = key_match(cfgbuf, i, "SUB0")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.sub0)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SUBVAL")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.subval)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, NS_MAX_SETTLE, &cfg.settle_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) { cfg.keys++; got = 1; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return got;
}

static void cfg_load(void)
{
    int n = p_file_read(NS_CFG_PATH, cfgbuf, NS_CFGBUF - 1u);
    if (n > 0) { cfg.file = 1u; (void)cfg_parse((u32)n); return; }
    n = p_file_read(NS_CFG_ALT, cfgbuf, NS_CFGBUF - 1u);
    if (n > 0) { cfg.file = 2u; (void)cfg_parse((u32)n); }
}

/* ===========================================================================
 * small read helpers
 * ========================================================================= */
static u32 ns_value(void) { return cfg.subval ? NS_VAL1 : NS_VAL0; }

static int ns_row_shape_ok(u32 row0)
{
    u32 id = row0 & 0xFFFFu;
    u32 st = (row0 >> 16) & 0xFFu;
    u32 ty = (row0 >> 24) & 0xFFu;
    if (id != NS_ITEM_7C) return 0;
    if (st != NS_ROW_STATE_ON) return 0;
    if (ty != NS_ROW_TYPE_VAL) return 0;
    return 1;
}

static int ns_eq_words(u32 addr, const u32 *w, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) if (p_peek32(addr + i * 4u) != w[i]) return 0;
    return 1;
}

/* 1 = all 0xFF (clean), 2 = exactly our 24-byte table then 0xFF, 0 = something else */
static u32 ns_hole_state(void)
{
    static const u32 ff[8] = { 0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu,
                               0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu, 0xFFFFFFFFu };
    static const u32 tbl24[6] = { NS_ENTRY0_W0, 0u, NS_ENTRY1_W0, 0u, 0xFFFFFFFFu, 0xFFFFFFFFu };
    if (ns_eq_words(NS_HOLE, ff, 8u)) return 1u;
    if (ns_eq_words(NS_HOLE, tbl24, 6u)) return 2u;
    return 0u;
}

/* ===========================================================================
 * the write path: ONE store helper, cache clean + barrier around every change
 * ========================================================================= */
static void ns_dsb(void) { __asm__ __volatile__("dsb sy" ::: "memory"); }

static void ns_clean(u32 addr, u32 len)
{
    dcache_clean((void *)addr, len);
    ns_dsb();
}

static void ns_wr32(u32 addr, u32 v)
{
    ns_store32(addr, v);         /* ALWAYS through the single named helper */
    ns_writes++;
}

static void ns_fill_ff(u32 addr, u32 len)
{
    u32 i;
    for (i = 0; i < len; i += 4u) ns_wr32(addr + i, 0xFFFFFFFFu);
}

/* the arm's gate, called as a pure function: no G_BLOCK, no writes inside it */
static u32 ns_gate(u32 item, u32 value)
{
    return p_call(NS_GATE, 2u, NS_PG0, item, value);
}

/* ===========================================================================
 * log lines
 * ========================================================================= */
static const char *ns_ab_name(u32 a)
{
    switch (a) {
    case NS_AB_PRE_ROW:   return "pre_row";
    case NS_AB_PRE_SUB:   return "pre_sub";
    case NS_AB_PRE_EEP:   return "pre_eep";
    case NS_AB_PRE_APPLY: return "pre_apply";
    case NS_AB_HOLE:      return "hole_dirty";
    case NS_AB_PRE_OK:    return "pre_ok";
    case NS_AB_STEP2:     return "step_2";
    case NS_AB_STEP3:     return "step_3";
    case NS_AB_STEP4:     return "step_4";
    case NS_AB_STEP5:     return "step_5";
    case NS_AB_STEP5G:    return "step_5_gate";
    case NS_AB_STEP6:     return "step_6";
    case NS_AB_STEP7:     return "step_7";
    default:              return "none";
    }
}

static void log_header(void)
{
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_HEAD " date=2026-12-09\n");
    sb_s(&s, NS_TOK_CFG "sub0="); sb_d(&s, cfg.sub0);
    sb_s(&s, " subval="); sb_d(&s, cfg.subval);
    sb_s(&s, " value="); sb_h4(&s, ns_value());
    sb_s(&s, " settle="); sb_d(&s, cfg.settle_ms);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
    sb_s(&s, " keys="); sb_d(&s, cfg.keys);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_snap(void)
{
    u32 row0 = p_peek32(NS_ROW_7C), row1 = p_peek32(NS_SUB_7C);
    u32 eep = p_peek32(NS_EEP), mir = p_peek32(NS_MIR), app = p_peek32(NS_APPLY);
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_SNAP "row="); sb_h8(&s, NS_ROW_7C); sb_s(&s, ":");
    sb_h8(&s, row0); sb_h8(&s, row1);
    sb_s(&s, " sub="); sb_h8(&s, row1);
    sb_s(&s, " eep="); sb_h8(&s, NS_EEP); sb_s(&s, ":"); sb_h8(&s, eep);
    sb_s(&s, " eep_bit9="); sb_d(&s, (eep >> 9) & 1u);
    sb_s(&s, " mirror="); sb_h8(&s, NS_MIR); sb_s(&s, ":"); sb_h8(&s, mir);
    sb_s(&s, " mir_bit9="); sb_d(&s, (mir >> 9) & 1u);
    sb_s(&s, " latch="); sb_h8(&s, NS_APPLY); sb_s(&s, ":"); sb_h8(&s, app);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_hole(const char *tag)
{
    u32 i;
    sbuf s; lg_begin(&s);
    sb_s(&s, "[sub] hole_"); sb_s(&s, tag); sb_s(&s, "=");
    sb_h8(&s, NS_HOLE); sb_s(&s, ":");
    for (i = 0; i < NS_HOLE_LEN; i += 4u) { if (i) sb_s(&s, ","); sb_h8(&s, p_peek32(NS_HOLE + i)); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_gb(void)
{
    u32 i;
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_GB); sb_h8(&s, NS_GBLOCK); sb_s(&s, ":");
    for (i = 0; i < NS_GB_LEN; i++) { sb_h2(&s, p_peek8(NS_GBLOCK + i)); }
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_gate_pre(u32 v)
{
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_GATEPRE); sb_d(&s, v);
    sb_s(&s, " expect=0 value="); sb_h4(&s, ns_value());
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_fail(u32 code, const char *why)
{
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_FAIL "step="); sb_d(&s, code);
    sb_s(&s, " why="); sb_s(&s, why);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * step 2/3/5/6 primitives
 * ========================================================================= */
static void ns_write_table(void)
{
    u32 i;
    /* 1) 32 B of 0xFF first: any u16 is a terminator, so even a half-written table is safe */
    ns_fill_ff(NS_HOLE, NS_HOLE_LEN);
    ns_clean(NS_HOLE, NS_HOLE_LEN);
    /* 2) the two entries; the terminator is the 0xFF already in place */
    ns_wr32(NS_HOLE + 0x00u, NS_ENTRY0_W0);
    ns_wr32(NS_HOLE + 0x04u, 0u);
    ns_wr32(NS_HOLE + 0x08u, NS_ENTRY1_W0);
    ns_wr32(NS_HOLE + 0x0Cu, 0u);
    ns_clean(NS_HOLE, NS_TBL_LEN);
}

static int ns_table_rb(void)
{
    static const u32 want[6] = { NS_ENTRY0_W0, 0u, NS_ENTRY1_W0, 0u,
                                 0xFFFFFFFFu, 0xFFFFFFFFu };
    return ns_eq_words(NS_HOLE, want, 6u);
}

static void ns_write_sub(void)
{
    ns_wr32(NS_SUB_7C, NS_HOLE);
    ns_clean(NS_ROW_7C, NS_DC_LINE);
}

static void ns_gb_save(void)
{
    u32 i;
    for (i = 0; i < NS_GB_WORDS; i++) gb_pre[i] = p_peek32(NS_GBLOCK + i * 4u);
}

static void ns_gb_restore(void)
{
    u32 i;
    for (i = 0; i < NS_GB_WORDS; i++) ns_wr32(NS_GBLOCK + i * 4u, gb_pre[i]);
    ns_clean(NS_GBLOCK, NS_GB_LEN);
    f_gb_dirty = 0u;
}

static void ns_gb_poke(u32 value)
{
    ns_wr32(NS_GBLOCK + 0x00u, (gb_pre[0] & 0x0000FF00u) | (NS_ITEM_7C << 16)); /* page 0, item 0x7C */
    ns_wr32(NS_GBLOCK + 0x04u, (gb_pre[1] & 0xFFFF0000u) | value);       /* value (u16)      */
    ns_wr32(NS_GBLOCK + 0x08u, (gb_pre[2] & 0xFF00FFFFu) | (NS_GB_LEVEL2 << 16));
    ns_wr32(NS_GBLOCK + 0x0Cu, NS_PG0);                                  /* page-0 row table */
    f_gb_dirty = 1u;
    ns_clean(NS_GBLOCK, NS_GB_LEN);
}

/* ===========================================================================
 * recovery: every path goes through here; it never gives up on a step it knows it changed
 * ========================================================================= */
static void ns_recover(void)
{
    u32 eep_now, mir_now, v;
    if (!cfg.sub0) return;                  /* structural: no write path when SUB0=0 */

    if (f_wrote_sub) {
        ns_wr32(NS_SUB_7C, 0u);
        ns_clean(NS_ROW_7C, NS_DC_LINE);
        if (p_peek32(NS_SUB_7C) == 0u) f_wrote_sub = 0u;
    }
    if (f_wrote_hole) {
        ns_fill_ff(NS_HOLE, NS_HOLE_LEN);
        ns_clean(NS_HOLE, NS_HOLE_LEN);
        if (ns_hole_state() == 1u) f_wrote_hole = 0u;
    }
    /* the dispatch may have written eep bit9 even if we abort before step 6 */
    eep_now = p_peek32(NS_EEP);
    if (eep_now != eep0) {
        ns_wr32(NS_EEP, eep0);
        ns_clean(NS_EEP, 4u);
        if (p_peek32(NS_EEP) == eep0) f_changed_eep = 0u;
        else f_changed_eep = 1u;
    }
    /* mirror bit9 is derived; put the bit back to its baseline and keep the rest */
    mir_now = p_peek32(NS_MIR);
    if (((mir_now ^ mir0) & NS_BIT9) != 0u) {
        v = (mir_now & ~NS_BIT9) | (mir0 & NS_BIT9);
        ns_wr32(NS_MIR, v);
        ns_clean(NS_MIR, 4u);
        if (((p_peek32(NS_MIR) ^ mir0) & NS_BIT9) == 0u) f_changed_mir = 0u;
        else f_changed_mir = 1u;
    }
    if (f_gb_dirty) ns_gb_restore();
    /* the latch: only restore a 1 we personally cleared; a 0 baseline is left as the firmware set it */
    if (f_apply_cleared) {
        if (p_peek32(NS_APPLY) != apply_pre) {
            ns_wr32(NS_APPLY, apply_pre);
            ns_clean(NS_APPLY, 4u);
        }
        f_apply_cleared = 0u;
    }

    /* the evidence line: all six sites, after recovery */
    {
        sbuf s; lg_begin(&s);
        u32 row0 = p_peek32(NS_ROW_7C), row1 = p_peek32(NS_SUB_7C);
        u32 h0 = p_peek32(NS_HOLE);
        u32 eep = p_peek32(NS_EEP), mir = p_peek32(NS_MIR);
        u32 gb_ok = ns_eq_words(NS_GBLOCK, gb_pre, NS_GB_WORDS);
        u32 hole_ok = (ns_hole_state() == 1u) ? 1u : 0u;
        sb_s(&s, NS_TOK_REVERT "sub="); sb_h8(&s, row1);
        sb_s(&s, " hole="); sb_h8(&s, h0);
        sb_s(&s, " hole_ff="); sb_d(&s, hole_ok);
        sb_s(&s, " eep="); sb_h8(&s, eep);
        sb_s(&s, " eep_eq="); sb_d(&s, (eep == eep0) ? 1u : 0u);
        sb_s(&s, " mirror="); sb_h8(&s, mir);
        sb_s(&s, " mirror_eq="); sb_d(&s, (mir == mir0) ? 1u : 0u);
        sb_s(&s, " row="); sb_h8(&s, row0);
        sb_s(&s, " gb_eq="); sb_d(&s, gb_ok);
        sb_s(&s, " eep_chg="); sb_d(&s, f_changed_eep);
        sb_s(&s, " mir_chg="); sb_d(&s, f_changed_mir);
        sb_s(&s, " writes="); sb_d(&s, ns_writes);
        sb_s(&s, " flushes="); sb_d(&s, logflushes);
        sb_s(&s, "\n");
        lg_end(&s);
    }
}

static void log_abort(u32 code)
{
    sbuf s; lg_begin(&s);
    sb_s(&s, NS_TOK_ABORT); sb_s(&s, ns_ab_name(code));
    sb_s(&s, " done="); sb_d(&s, (code == NS_AB_NONE) ? 1u : 0u);
    sb_s(&s, " writes="); sb_d(&s, ns_writes);
    sb_s(&s, " ovf="); sb_d(&s, logovf);
    sb_s(&s, " logfail="); sb_d(&s, logfail);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * the experiment (only reachable when cfg.sub0 != 0)
 * ========================================================================= */
static void ns_experiment(void)
{
    u32 row0, row1, value, gate_pre, gate_post, apply_after, eep1, mir1;
    u32 fail = NS_AB_NONE;

    if (!cfg.sub0) return;                  /* structural guard #1: SUB0=0 never enters the writes */

    value = ns_value();
    ns_gb_save();
    eep0 = p_peek32(NS_EEP);
    mir0 = p_peek32(NS_MIR);
    apply_pre = p_peek32(NS_APPLY);
    row0 = p_peek32(NS_ROW_7C);
    row1 = p_peek32(NS_SUB_7C);

    log_snap();
    log_hole("pre");
    log_gb();
    log_flush();

    /* ---- preflight (zero writes so far) ---------------------------------------------------- */
    if (!ns_row_shape_ok(row0)) {
        fail = NS_AB_PRE_ROW;
        log_fail(1u, "row_shape");
        goto recover;
    }
    if ((eep0 & NS_BIT9) != 0u) {
        fail = NS_AB_PRE_EEP;
        log_fail(1u, "eep_bit9_not_zero");
        goto recover;
    }
    if (apply_pre != 0u && apply_pre != 1u) {
        fail = NS_AB_PRE_APPLY;
        log_fail(1u, "apply_latch_shape");
        goto recover;
    }
    if (ns_hole_state() == 0u) {
        fail = NS_AB_HOLE;
        log_fail(1u, "hole_not_ff");
        goto recover;
    }
    /* A leftover sub can only be safely dereferenced when it is our own table address; any
     * other nonzero pointer is refused BEFORE the gate (fail-closed, no data abort). */
    if (row1 != 0u && row1 != NS_HOLE) {
        fail = NS_AB_PRE_SUB;
        log_fail(1u, "sub_not_zero");
        goto recover;
    }

    /* ---- step 1: pure-read pre-check (the gate must be CLOSED before the table) ------------ */
    gate_pre = ns_gate(NS_ITEM_7C, value);
    log_gate_pre(gate_pre);
    log_flush();
    if (gate_pre != 0u) {                    /* another path already opens this gate: stop, no writes */
        fail = NS_AB_PRE_OK;
        log_fail(1u, "gate_already_open");
        goto recover;
    }
    if (row1 != 0u) {                        /* our table address but a gate that stays closed */
        fail = NS_AB_PRE_SUB;
        log_fail(1u, "leftover_sub_table_broken");
        goto recover;
    }

    /* ---- step 2: table ------------------------------------------------------------------ */
    f_wrote_hole = 1u;
    ns_write_table();
    if (!ns_table_rb()) {
        fail = NS_AB_STEP2;
        log_fail(2u, "table_readback");
        goto recover;
    }
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_STEP2 "hole_wr=1 rb=1 w0="); sb_h8(&s, p_peek32(NS_HOLE));
        sb_s(&s, " w2="); sb_h8(&s, p_peek32(NS_HOLE + 8u));
        sb_s(&s, " term="); sb_h8(&s, p_peek32(NS_HOLE + 16u));
        sb_s(&s, " writes="); sb_d(&s, ns_writes);
        sb_s(&s, "\n");
        lg_end(&s);
    }
    log_flush();

    /* ---- step 3: row 0x7C sub -> table -------------------------------------------------- */
    f_wrote_sub = 1u;
    ns_write_sub();
    if (p_peek32(NS_SUB_7C) != NS_HOLE) {
        fail = NS_AB_STEP3;
        log_fail(3u, "sub_readback");
        goto recover;
    }
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_STEP3 "sub_wr=1 rb=1 sub="); sb_h8(&s, p_peek32(NS_SUB_7C));
        sb_s(&s, " row="); sb_h8(&s, p_peek32(NS_ROW_7C));
        sb_s(&s, "\n");
        lg_end(&s);
    }
    log_flush();

    /* ---- step 4: the same pre-check again, now expected OPEN ----------------------------- */
    gate_post = ns_gate(NS_ITEM_7C, value);
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_STEP4 "gate_post="); sb_d(&s, gate_post);
        sb_s(&s, " expect=1\n");
        lg_end(&s);
    }
    log_flush();
    if (gate_post != 1u) {
        fail = NS_AB_STEP4;
        log_fail(4u, "gate_post_not_1");
        goto recover;
    }

    /* ---- step 5: the camera's own level-2 commit ---------------------------------------- */
    if (p_peek32(NS_ROW_7C) != row0 || p_peek32(NS_SUB_7C) != NS_HOLE || !ns_table_rb()) {
        fail = NS_AB_STEP5G;
        log_fail(5u, "pre_call_changed");
        goto recover;
    }
    /* clear the one-bit success latch 0x41AFE5E stores, so a 1 after the call is new */
    if (apply_pre == 1u) {
        f_apply_cleared = 1u;
        ns_wr32(NS_APPLY, 0u);
        ns_clean(NS_APPLY, 4u);
    }

    ns_gb_poke(value);
    log_flush();                             /* the dispatch is the one dangerous call: flush first */
    (void)p_call(NS_DISPATCH, 0u, 0u, 0u, 0u);
    apply_after = p_peek32(NS_APPLY);
    ns_gb_restore();
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_STEP5 "page=0 item="); sb_h4(&s, NS_ITEM_7C);
        sb_s(&s, " value="); sb_h4(&s, value);
        sb_s(&s, " level=2 table="); sb_h8(&s, NS_PG0);
        sb_s(&s, " call=04270043 apply_pre="); sb_h8(&s, apply_pre);
        sb_s(&s, " apply="); sb_h8(&s, apply_after);
        sb_s(&s, " rej=0 via=gate_equiv\n");
        lg_end(&s);
    }
    log_flush();
    if (apply_after == 0u) {
        fail = NS_AB_STEP5;
        log_fail(5u, "apply_latch_still_0");
        goto recover;
    }

    /* ---- step 6: objective read-back ---------------------------------------------------- */
    eep1 = p_peek32(NS_EEP);
    mir1 = p_peek32(NS_MIR);
    {
        u32 want = (value & 1u) ? 1u : 0u;   /* only 0/3 are in the table: 0 -> 0, 3 -> 1 */
        u32 got = (eep1 >> 9) & 1u;
        if ((eep1 & ~NS_BIT9) != (eep0 & ~NS_BIT9) || got != want) {
            fail = NS_AB_STEP6;
            log_fail(6u, "eep_bit9_mismatch");
            goto recover;
        }
        if (want == 1u) {
            /* the report's rule: clear bit9 immediately and verify */
            ns_wr32(NS_EEP, eep1 & ~NS_BIT9);
            f_changed_eep = 1u;
            ns_clean(NS_EEP, 4u);
            if (((p_peek32(NS_EEP) >> 9) & 1u) != 0u) {
                fail = NS_AB_STEP6;
                log_fail(6u, "eep_clear_readback");
                goto recover;
            }
        }
        {
            sbuf s; lg_begin(&s);
            sb_s(&s, NS_TOK_STEP6 "eep="); sb_h8(&s, NS_EEP); sb_s(&s, ":");
            sb_h8(&s, eep1);
            sb_s(&s, " bit9="); sb_d(&s, got);
            sb_s(&s, " expect="); sb_d(&s, want);
            sb_s(&s, " obj="); sb_d(&s, (got == want) ? 1u : 0u);
            sb_s(&s, " clear="); sb_d(&s, want);
            sb_s(&s, " rb="); sb_d(&s, (p_peek32(NS_EEP) >> 9) & 1u);
            sb_s(&s, " mirror_bit9="); sb_d(&s, (mir1 >> 9) & 1u);
            sb_s(&s, "\n");
            lg_end(&s);
        }
        log_flush();
    }

    /* ---- step 7: restore and final comparison ------------------------------------------- */
    if (f_wrote_sub) {
        ns_wr32(NS_SUB_7C, 0u);
        ns_clean(NS_ROW_7C, NS_DC_LINE);
        if (p_peek32(NS_SUB_7C) == 0u) f_wrote_sub = 0u;
    }
    if (f_wrote_hole) {
        ns_fill_ff(NS_HOLE, NS_HOLE_LEN);
        ns_clean(NS_HOLE, NS_HOLE_LEN);
        if (ns_hole_state() == 1u) f_wrote_hole = 0u;
    }
    eep1 = p_peek32(NS_EEP);
    if (eep1 != eep0) {
        ns_wr32(NS_EEP, eep0);
        ns_clean(NS_EEP, 4u);
    }
    mir1 = p_peek32(NS_MIR);
    if (((mir1 ^ mir0) & NS_BIT9) != 0u) {
        ns_wr32(NS_MIR, (mir1 & ~NS_BIT9) | (mir0 & NS_BIT9));
        ns_clean(NS_MIR, 4u);
    }
    if (f_apply_cleared) {
        if (p_peek32(NS_APPLY) != apply_pre) {
            ns_wr32(NS_APPLY, apply_pre);
            ns_clean(NS_APPLY, 4u);
        }
        f_apply_cleared = 0u;
    }
    {
        u32 row_ok = (p_peek32(NS_ROW_7C) == row0 && p_peek32(NS_SUB_7C) == 0u) ? 1u : 0u;
        u32 hole_ok = (ns_hole_state() == 1u) ? 1u : 0u;
        u32 eep_ok = (p_peek32(NS_EEP) == eep0) ? 1u : 0u;
        u32 mir_ok = (p_peek32(NS_MIR) == mir0) ? 1u : 0u;
        u32 gb_ok = ns_eq_words(NS_GBLOCK, gb_pre, NS_GB_WORDS);
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_STEP7 "row_ok="); sb_d(&s, row_ok);
        sb_s(&s, " sub="); sb_h8(&s, p_peek32(NS_SUB_7C));
        sb_s(&s, " hole_ff="); sb_d(&s, hole_ok);
        sb_s(&s, " eep_eq="); sb_d(&s, eep_ok);
        sb_s(&s, " mirror_eq="); sb_d(&s, mir_ok);
        sb_s(&s, " gb_eq="); sb_d(&s, gb_ok);
        sb_s(&s, " writes="); sb_d(&s, ns_writes);
        sb_s(&s, "\n");
        lg_end(&s);
        if (!row_ok || !hole_ok || !eep_ok || !gb_ok) {
            log_fail(7u, "restore_compare");
            fail = NS_AB_STEP7;
            goto recover;
        }
    }
    log_flush();
    log_abort(NS_AB_NONE);
    log_flush();
    return;

recover:
    ns_recover();
    log_abort(fail);
    log_flush();
}

/* ===========================================================================
 * the read-only baseline (SUB0=0): row/eep/mirror/latch/hole + the gate pre-check
 * ========================================================================= */
static void ns_baseline(void)
{
    u32 g0, g3;
    log_snap();
    log_hole("pre");
    log_gb();
    log_flush();
    g0 = ns_gate(NS_ITEM_7C, 0u);
    g3 = ns_gate(NS_ITEM_7C, NS_VAL1);
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_GATEPRE); sb_d(&s, g0);
        sb_s(&s, " gate_pre3="); sb_d(&s, g3);
        sb_s(&s, " expect=0\n");
        lg_end(&s);
    }
    {
        sbuf s; lg_begin(&s);
        sb_s(&s, NS_TOK_RO "1 writes="); sb_d(&s, ns_writes);
        sb_s(&s, " done=1\n");
        lg_end(&s);
    }
    log_flush();
}

/* ===========================================================================
 * init + entry
 * ========================================================================= */
extern u32 __data_start[], __data_end[], __data_load[], __bss_start[], __bss_end[];

static void init_mem(void)
{
    u32 dbytes = (u32)((u8 *)__data_end - (u8 *)__data_start);
    u32 bbytes = (u32)((u8 *)__bss_end - (u8 *)__bss_start);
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
    (void)status;
    init_mem();
    cfg_default();
    cfg_load();
    if (cfg.settle_ms > NS_MAX_SETTLE) cfg.settle_ms = NS_MAX_SETTLE;
    log_header();
    log_flush();
    if (logfail) return 0;      /* no evidence -> no camera write, not even the read-only baseline */
    if (cfg.settle_ms) dly_tsk(cfg.settle_ms);
    if (cfg.sub0) ns_experiment();
    else ns_baseline();
    return 0;
}
