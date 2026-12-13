/* submit_guard.c -- navv23: read-modify-write guard + mask diff + snapshot rollback.
 *
 * See submit_guard.h for the contract, the limits and where the mask comes from.  This file is the
 * mechanism, not the policy: it is armed by p0_call()/p9_call() only when SUBMIT_GUARD=1, and with
 * SUBMIT_GUARD=0 (the default) not one byte of it runs -- no snapshot, no log field, no store.
 *
 * Style: no libc, no VFP/NEON, no variable divisors (PAYLOAD-RULES 2/9).  The 3-region snapshot is
 * one flat byte array with a prefix-offset table, so the diff is a single loop over it.
 */
#include "submit_guard.h"

/* ---- the regions ------------------------------------------------------------------------------ */
typedef struct {
    u32 addr;
    u32 len;
    u8  kind;                       /* 0 = field window, 1 = eep copy, 2 = exempt counters */
} sg_reg;

static const sg_reg SG_R[SG_NREG] = {
    { SG_WIN, SG_WIN_LEN, 0u },
    { SG_EEP, SG_EEP_LEN, 1u },
    { SG_CTR, SG_CTR_LEN, 2u },
};

static u32 sg_off[SG_NREG + 1u];

/* prefix offsets, computed once (cheap; called from the first sg_begin/sg_mask_of) */
static void sg_offsets(void)
{
    u32 r;
    if (sg_off[SG_NREG] == SG_TOTAL) return;
    sg_off[0] = 0u;
    for (r = 0u; r < SG_NREG; r++) {
        sg_off[r + 1u] = sg_off[r] + SG_R[r].len;
    }
}

static u32 sg_addr_of(u32 i)
{
    u32 r;
    for (r = 0u; r < SG_NREG; r++) {
        if (i < sg_off[r + 1u]) return SG_R[r].addr + (i - sg_off[r]);
    }
    return 0u;
}

static int sg_region_of(u32 i, u32 *off)
{
    u32 r;
    for (r = 0u; r < SG_NREG; r++) {
        if (i < sg_off[r + 1u]) { *off = i - sg_off[r]; return (int)r; }
    }
    *off = 0u;
    return -1;
}

/* ---- the snapshots --------------------------------------------------------------------------- */
static u8 sg_a[SG_TOTAL];           /* step 1: before the submit                                  */
static u8 sg_b[SG_TOTAL];           /* step 3: after it                                           */
static u8 sg_mbase[SG_TOTAL];       /* GUARD_MEASURE: before the round                            */
static sg_plan sg_p;                /* the armed mask                                             */
static int  sg_active;              /* 1 = a submit is being guarded                              */

/* navv25: the FOURTH region -- the derived menu block, PSTYLE_PROBE=1 only.  Never part of the
 * write-back set (see submit_guard.h): its 127 B first-run change is the probe's measured effect,
 * and the criterion is idempotence (second diff 0), not zero change. */
static u8  sg_menu[SG_MENU_LEN];
static int sg_menu_v;               /* PSTYLE_PROBE latch (0 = region disabled, no snapshot)      */

static void sg_snap(u8 *dst)
{
    u32 r, k;
    sg_offsets();
    for (r = 0u; r < SG_NREG; r++) {
        u32 a = SG_R[r].addr;
        u8 *d = dst + sg_off[r];
        for (k = 0u; k < SG_R[r].len; k++) d[k] = p_peek8(a + k);
    }
}

/* ---- the fourth region: the derived menu block (PSTYLE_PROBE=1) ------------------------------- */
int  sg_menu_on(void) { return sg_menu_v; }
void sg_set_menu(int on) { sg_menu_v = on ? 1 : 0; }
u32  sg_menu_len(void) { return SG_MENU_LEN; }
u32  sg_menu_addr(void) { return SG_MENU; }

void sg_menu_snap(void)
{
    u32 k;
    if (!sg_menu_v) return;                  /* PSTYLE_PROBE=0: the fourth region is disabled   */
    for (k = 0u; k < SG_MENU_LEN; k++) sg_menu[k] = p_peek8(SG_MENU + k);
}

u32 sg_menu_diff(void)
{
    u32 k, n = 0u;
    if (!sg_menu_v) return 0u;               /* no snapshot was taken => nothing to compare     */
    for (k = 0u; k < SG_MENU_LEN; k++) if (p_peek8(SG_MENU + k) != sg_menu[k]) n++;
    return n;
}

void sg_menu_rebase(void)
{
    u32 k;
    if (!sg_menu_v) return;
    for (k = 0u; k < SG_MENU_LEN; k++) sg_menu[k] = p_peek8(SG_MENU + k);
}

/* ---- the switches ---------------------------------------------------------------------------- */
static int sg_on_v;                 /* SUBMIT_GUARD (default 0)     */
static int sg_win_v = 1;            /* GUARD_WIN    (default 1)     */
static int sg_meas_v;              /* GUARD_MEASURE (default 0)    */

int  sg_on(void) { return sg_on_v; }
void sg_set_on(int on) { sg_on_v = on ? 1 : 0; }
int  sg_win(void) { return sg_win_v; }
void sg_set_win(int on) { sg_win_v = on ? 1 : 0; }
__attribute__((used)) int  sg_measure(void) { return sg_meas_v; }
void sg_set_measure(int on) { sg_meas_v = on ? 1 : 0; }
u32  sg_max(void) { return SG_MAX_CHANGED; }

/* ---- the last verdict / names ---------------------------------------------------------------- */
static int sg_v = SG_MISS;
static u32 sg_side_n, sg_chg_n, sg_ctr_n;
static u32 sg_l_win, sg_l_eep, sg_l_ctr, sg_l_mir;   /* navv25: per-region diff of that submit */
static int sg_rb = SG_RB_NA;
static u32 sg_named_n;
static u32 sg_naddr[SG_NAMED];
static u8  sg_nold[SG_NAMED];
static u8  sg_nnew[SG_NAMED];

int  sg_verdict(void) { return sg_v; }
u32  sg_side(void) { return sg_side_n; }
__attribute__((used)) u32  sg_changed(void) { return sg_chg_n; }
__attribute__((used)) u32  sg_ctr(void) { return sg_ctr_n; }
u32  sg_last_win(void) { return sg_l_win; }
u32  sg_last_eep(void) { return sg_l_eep; }
u32  sg_last_ctr(void) { return sg_l_ctr; }
u32  sg_last_mir(void) { return sg_l_mir; }
int  sg_rollback(void) { return sg_rb; }
__attribute__((used)) u32  sg_side_named(void) { return sg_named_n; }
u32  sg_side_at(u32 k) { return (k < sg_named_n) ? sg_naddr[k] : 0xFFFFFFFFu; }

const char *sg_name(int v)
{
    if (v == SG_OK) return "ok";
    if (v == SG_RB) return "rollback";
    if (v == SG_CAP) return "cap";
    return "none";
}

const char *sg_rb_name(int rb)
{
    if (rb == SG_RB_OK) return "ok";
    if (rb == SG_RB_FAIL) return "fail";
    return "na";
}

/* ---- counters -------------------------------------------------------------------------------- */
static u32 sg_cn, sg_cok, sg_crb, sg_ccap, sg_cside, sg_cctr;

void sg_reset(void)
{
    sg_cn = sg_cok = sg_crb = sg_ccap = sg_cside = sg_cctr = 0u;
    sg_active = 0;
    sg_v = SG_MISS;
    sg_side_n = sg_chg_n = sg_ctr_n = 0u;
    sg_named_n = 0u;
    sg_rb = SG_RB_NA;
}
u32 sg_n(void) { return sg_cn; }
u32 sg_nok(void) { return sg_cok; }
u32 sg_nrb(void) { return sg_crb; }
u32 sg_ncap(void) { return sg_ccap; }
u32 sg_nside(void) { return sg_cside; }
u32 sg_nctr(void) { return sg_cctr; }

/* ---- the mask -------------------------------------------------------------------------------- */
__attribute__((used)) int sg_exempt(u32 addr)
{
    return (addr >= SG_CTR && addr < SG_CTR + SG_CTR_LEN) ? 1 : 0;
}

/* 1 = this byte is inside the row's declared field, *bits = the bits it may change */
static int sg_allowed(const sg_plan *p, u32 addr, u32 *bits)
{
    u32 lo, hi;
    if (p->in_win) {
        lo = p->addr; hi = p->addr + p->width;
        if (addr >= lo && addr < hi) {
            if (!p->isbit) { *bits = 0xFFu; return 1; }
            if (addr == p->addr + p->bitoff) { *bits = p->bits; return 1; }
            return 0;
        }
    }
    if (p->in_eep && p->eep) {
        lo = p->eep; hi = p->eep + p->width;
        if (addr >= lo && addr < hi) {
            if (!p->isbit) { *bits = 0xFFu; return 1; }
            if (addr == p->eep + p->bitoff) { *bits = p->bits; return 1; }
            return 0;
        }
    }
    return 0;
}

/* ---- step 1 ---------------------------------------------------------------------------------- */
void sg_begin(const sg_plan *p)
{
    sg_offsets();
    sg_active = 0;
    sg_v = SG_MISS;
    sg_side_n = sg_chg_n = sg_ctr_n = 0u;
    sg_l_win = sg_l_eep = sg_l_ctr = sg_l_mir = 0u;
    sg_named_n = 0u;
    sg_rb = SG_RB_NA;
    if (!p) return;
    sg_p = *p;
    sg_snap(sg_a);
    sg_active = 1;
    sg_cn++;
}

/* ---- steps 3..5 ------------------------------------------------------------------------------ */
int sg_end(void)
{
    u32 i, side = 0u, chg = 0u, ctr = 0u, cap = 0u;
    u32 named = 0u;
    u32 bad = 0u, wrote = 0u;
    u32 winc = 0u, eepc = 0u, ctrc = 0u, mirc = 0u;
    int   verdict;

    if (!sg_active) return SG_MISS;
    sg_active = 0;
    sg_snap(sg_b);

    for (i = 0u; i < SG_TOTAL; i++) {
        u32 a = sg_a[i];
        u32 b = sg_b[i];
        u32 addr, bits = 0u, off = 0u;
        int r;
        if (a == b) continue;
        chg++;
        r = sg_region_of(i, &off);
        addr = sg_addr_of(i);
        /* navv25: per-region census (the PSTYLE probe's win=/eep=/ctr=/x664= fields).  SG_MIR is
         * a subset of SG_WIN, so it is counted in BOTH: win counts the whole window, x664 names
         * the 664 B mirror inside it. */
        if (r == 0) winc++;
        else if (r == 1) eepc++;
        else if (r == 2) ctrc++;
        if (addr >= SG_MIR && addr < SG_MIR + SG_MIR_LEN) mirc++;
        if (r == 2) {                       /* SG_CTR: ours.  Noticed, never rolled back */
            ctr++;
            continue;
        }
        if (sg_win_v == 0 && r == 0) {
            /* GUARD_WIN=0: only the two 664 B blocks are audited (the task's literal reading).
             * The megamorphic window is then NOT journaled: this branch documents the difference
             * by treating a window byte as invisible rather than as a side write. */
            if (!(addr >= SG_MIR && addr < SG_MIR + SG_MIR_LEN)) continue;
        }
        if (sg_allowed(&sg_p, addr, &bits) && ((a ^ b) & ~bits) == 0u) continue;
        side++;
        if (named < SG_NAMED) {
            sg_naddr[named] = addr;
            sg_nold[named] = (u8)a;
            sg_nnew[named] = (u8)b;
            named++;
        }
    }
    sg_named_n = named;
    sg_chg_n = chg;
    sg_side_n = side;
    sg_ctr_n = ctr;
    sg_l_win = winc;
    sg_l_eep = eepc;
    sg_l_ctr = ctrc;
    sg_l_mir = mirc;
    sg_cctr += ctr;

    if (chg > SG_MAX_CHANGED) { verdict = SG_CAP; cap = 1u; }
    else if (side) verdict = SG_RB;
    else verdict = SG_OK;
    sg_v = verdict;

    if (verdict == SG_OK) {
        sg_cok++;
        return verdict;
    }
    sg_cside += side;
    if (cap) sg_ccap++;
    else sg_crb++;

    /* 4a: write the out-of-mask bytes back from the step-1 snapshot (best effort) */
    for (i = 0u; i < SG_TOTAL; i++) {
        u32 addr, bits = 0u, off = 0u;
        int r;
        if (sg_a[i] == sg_b[i]) continue;
        r = sg_region_of(i, &off);
        if (r == 2) continue;                                  /* exempt */
        addr = sg_addr_of(i);
        if (sg_win_v == 0 && r == 0 && !(addr >= SG_MIR && addr < SG_MIR + SG_MIR_LEN)) continue;
        if (sg_allowed(&sg_p, addr, &bits) && ((sg_a[i] ^ sg_b[i]) & ~bits) == 0u) continue;
        p_poke8(addr, sg_a[i]);
        wrote++;
    }
    /* 4b: snapshot again and PROVE the write-back landed.  No "assume it worked" path. */
    if (wrote) {
        for (i = 0u; i < SG_TOTAL; i++) {
            u32 addr, bits = 0u, off = 0u;
            int r;
            if (sg_a[i] == sg_b[i]) continue;
            r = sg_region_of(i, &off);
            if (r == 2) continue;
            addr = sg_addr_of(i);
            if (sg_win_v == 0 && r == 0 && !(addr >= SG_MIR && addr < SG_MIR + SG_MIR_LEN)) continue;
            if (sg_allowed(&sg_p, addr, &bits) && ((sg_a[i] ^ sg_b[i]) & ~bits) == 0u) continue;
            if (p_peek8(addr) != sg_a[i]) bad++;
        }
        sg_rb = bad ? SG_RB_FAIL : SG_RB_OK;
    } else {
        sg_rb = SG_RB_OK;                                      /* nothing needed writing back */
    }
    return verdict;
}

/* ---- the log text: "addr:old:new;" for up to SG_NAMED side bytes ----------------------------- */
int sg_text(char *dst, int cap)
{
    static const char hx[] = "0123456789ABCDEF";
    int n = 0;
    u32 k;
    if (cap <= 0) return 0;
    dst[0] = 0;
    for (k = 0u; k < sg_named_n; k++) {
        int sh;
        if (n + 15 + 1 >= cap) break;
        for (sh = 28; sh >= 0; sh -= 4) dst[n++] = hx[(sg_naddr[k] >> sh) & 15u];
        dst[n++] = ':';
        dst[n++] = hx[(sg_nold[k] >> 4) & 15u];
        dst[n++] = hx[sg_nold[k] & 15u];
        dst[n++] = ':';
        dst[n++] = hx[(sg_nnew[k] >> 4) & 15u];
        dst[n++] = hx[sg_nnew[k] & 15u];
        dst[n++] = ';';
    }
    dst[n] = 0;
    return n;
}

/* ---- the mask for (page,item), from the page module that owns the compiled table --------------- */
__attribute__((used)) int sg_mask_of(u16 page, u16 item, u32 *o)
{
    sg_plan p;
    int ok;
    if (page == 0u) ok = p0_mask(item, &p);
    else if (page == 9u) ok = p9_mask(item, &p);
    else ok = 0;
    if (!ok) return 0;
    o[0] = p.addr;
    o[1] = p.eep;
    o[2] = p.width;
    o[3] = p.bits | (p.isbit ? 0x80000000u : 0u);
    o[4] = (u32)p.bitoff;
    o[5] = p.in_win ? 1u : 0u;
    o[6] = p.in_eep ? 1u : 0u;
    return 1;
}

/* ==============================================================================================
 * GUARD_MEASURE=1: the per-row measurement round
 * ==============================================================================================
 * The round is orchestrated here (snapshot, per-row flush, final residual); the row enumeration and
 * the guarded per-row commit live in page0_live.c / page9_live.c, next to the field tables. */

static int  sg_mlog_n;                          /* bytes used in sg_mlog                    */
static int  sg_mlog_full;
static char sg_mlog[SG_MLOG_MAX];
static int  sg_meas_ran;
static int  sg_arm_on;
static int  sg_arm_page = -1, sg_arm_row = -1;
static u32  sg_m_rows, sg_m_skip, sg_m_ok, sg_m_rb, sg_m_cap, sg_m_restfail, sg_m_side;

void sg_mlog_reset(void) { sg_mlog_n = 0; sg_mlog_full = 0; sg_mlog[0] = 0; }

int sg_mlog_add(const char *line)
{
    int i = 0;
    if (sg_mlog_full) return 0;
    while (line[i]) {
        if (sg_mlog_n + 3 >= SG_MLOG_MAX) { sg_mlog_full = 1; break; }
        sg_mlog[sg_mlog_n++] = line[i++];
    }
    if (sg_mlog_full) { sg_mlog[sg_mlog_n] = 0; return 0; }
    sg_mlog[sg_mlog_n++] = '\n';
    sg_mlog[sg_mlog_n] = 0;
    return i;
}

int sg_mlog_put_s(char *d, int n, int cap, const char *s)
{
    int i = 0;
    while (s[i] && n < cap - 1) d[n++] = s[i++];
    d[n] = 0;
    return n;
}

int sg_mlog_put_d(char *d, int n, int cap, u32 v)
{
    char t[12];
    int k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + (int)(v % 10u)); v /= 10u; }
    for (i = k; i > 0 && n < cap - 1; i--) d[n++] = t[i - 1];
    d[n] = 0;
    return n;
}

int sg_mlog_put_x4(char *d, int n, int cap, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 12; sh >= 0 && n < cap - 1; sh -= 4) d[n++] = hx[(v >> sh) & 15u];
    d[n] = 0;
    return n;
}

int sg_mlog_flush(void)
{
    if (!sg_mlog_n) return 0;
    (void)p_file_write("a:\\NAVGUARD.LOG", sg_mlog, (u32)sg_mlog_n);
    return sg_mlog_n;
}

void sg_measure_arm(int page, int row)
{
    sg_arm_on = 1;
    sg_arm_page = page;
    sg_arm_row = row;
}
void sg_measure_disarm(void) { sg_arm_on = 0; sg_arm_row = -1; }

int sg_measure_row_ok(int page, int row)
{
    int p, r;
    if (!sg_on_v || !sg_meas_v) return 0;
    if (!sg_measure_armed_page(&p, &r)) return 0;
    return (p == page && r == row) ? 1 : 0;
}

int sg_measure_armed_page(int *page, int *row)
{
    if (!sg_arm_on) return 0;
    if (page) *page = sg_arm_page;
    if (row) *row = sg_arm_row;
    return 1;
}

void sg_measure_base(void) { sg_snap(sg_mbase); }

u32 sg_measure_residual(void)
{
    u32 r, k, n = 0u;
    sg_offsets();
    for (r = 0u; r < SG_NREG; r++) {
        u32 a = SG_R[r].addr;
        const u8 *b = sg_mbase + sg_off[r];
        for (k = 0u; k < SG_R[r].len; k++) {
            if (p_peek8(a + k) != b[k]) n++;
        }
    }
    return n;
}

int sg_measure_done(void) { return sg_meas_ran; }

/* one row's statistics, folded into the round line by the page modules */
void sg_meas_note(int skip, int verdict, int rest_ok, u32 side)
{
    sg_m_rows++;
    if (skip) { sg_m_skip++; return; }
    sg_m_side += side;
    if (verdict == SG_OK) sg_m_ok++;
    else if (verdict == SG_CAP) sg_m_cap++;
    else if (verdict == SG_RB) sg_m_rb++;
    if (rest_ok == 0) sg_m_restfail++;
}

int sg_measure_round(void)
{
    char ln[200];
    int k, n = 0;
    u32 residual;

    if (!sg_on_v || !sg_meas_v || sg_meas_ran) return 0;
    sg_meas_ran = 1;
    sg_mlog_reset();
    sg_m_rows = sg_m_skip = sg_m_ok = sg_m_rb = sg_m_cap = sg_m_restfail = sg_m_side = 0u;
    sg_measure_base();                     /* the round's own before-image */

    k = sg_mlog_put_s(ln, 0, (int)sizeof ln, "navv23 navguard round: guard=1 win=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_win_v ? 1u : 0u);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " max=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, SG_MAX_CHANGED);
    (void)k;
    sg_mlog_add(ln);
    sg_mlog_flush();

    for (k = 0; p0_meas_emit(k); k++) { sg_mlog_flush(); n++; }
    for (k = 0; p9_meas_emit(k); k++) { sg_mlog_flush(); n++; }

    residual = sg_measure_residual();
    k = sg_mlog_put_s(ln, 0, (int)sizeof ln, "round=");
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, residual ? "residual" : "ok");
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " residual=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, residual);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " rows=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_rows);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " measured=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_rows - sg_m_skip);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " skipped=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_skip);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " guard_ok=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_ok);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " guard_rb=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_rb);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " guard_cap=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_cap);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " rest_fail=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_restfail);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " side=");
    (void)sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_side);
    sg_mlog_add(ln);
    sg_mlog_flush();
    (void)n;
    return 1;
}

/* ==============================================================================================
 * navv25 PSTYLE_PROBE=1: ask the firmware to re-run its Photo-Style / derived-menu refresh once.
 * ==============================================================================================
 * TWO identical level-2 submits of an item that has NO field row (default 0x001F, P0K_NONE) go
 * through the SAME G_BLOCK + p_call(0x04270043) path as every other commit (p0_l2_submit_hs()).
 * Each submit is guarded with an EMPTY mask: the three setting regions must not move, and if any
 * byte there does move the guard rolls it back (verdict=rollback) and the probe fails.
 *
 * WHAT IS MEASURED, AND WHY IT IS NOT A CODE HOOK
 *   reports/pstyle-probe-2026-12-11.md: 0x001F shares the case body 0x0426E814 with 0x0032 but has
 *   a legal sub table, so the L2 gate accepts it and the case body runs
 *       0x0426E814  cmp sl,#0 / beq 0x0426E8B0
 *       0x0426E81A  bl 0x0413E53A     <- the derived-menu / PS refresh (this is the effect)
 *       0x0426E81E  bl 0x041AFE5E     <- writes u32 1 to 0x061293F8 (the case body's receipt)
 *       0x0426E828  b.w 0x04265858    <- 0x04265868 sets G_BLOCK+0x14 = 1 (job completion)
 *   The probe reads BOTH witnesses: the completion handshake (+0x14, read before G_BLOCK is
 *   restored) and the receipt (0x061293F8).  It writes neither: the ONLY store this module adds
 *   outside the payload is the G_BLOCK job block the existing commit path already owns.  That is
 *   deliberately the report's recommendation for the first card -- no trampoline, no code patch,
 *   no counter firmware cannot see.
 *   psapply is derived from pscase and the disassembly above: the only path to the +0x14 handshake
 *   runs `bl 0x0413E53A` first; the sl==0 branch (0x0426E8B0 -> 0x0426EA3A) never sets it.
 */
#define PS_LOG_MAX 2048
#define PS_SUM_MAX 320

static u32 ps_ran, ps_ok_v, ps_item_v, ps_value_v;
static u32 ps_hs1_v, ps_hs2_v;
static u32 ps_flag0_v, ps_flag1_v, ps_flag2_v;
static u32 ps_rej0_v, ps_rej1_v, ps_rej2_v;
static u32 ps_reg1_v, ps_reg2_v;
static u32 ps_w1, ps_e1, ps_c1, ps_m1;
static u32 ps_w2, ps_e2, ps_c2, ps_m2;
static char ps_log[PS_LOG_MAX];
static int  ps_log_n;
static int  ps_log_rc;
static char ps_sum[PS_SUM_MAX];

void ps_reset(void)
{
    ps_ran = ps_ok_v = ps_item_v = ps_value_v = 0u;
    ps_hs1_v = ps_hs2_v = 0u;
    ps_flag0_v = ps_flag1_v = ps_flag2_v = 0u;
    ps_rej0_v = ps_rej1_v = ps_rej2_v = 0u;
    ps_reg1_v = ps_reg2_v = 0u;
    ps_w1 = ps_e1 = ps_c1 = ps_m1 = 0u;
    ps_w2 = ps_e2 = ps_c2 = ps_m2 = 0u;
    ps_log_n = 0;
    ps_log_rc = 0;
    ps_log[0] = 0;
    ps_sum[0] = 0;
}

int ps_probe_done(void) { return (int)ps_ran; }
u32 ps_ok(void) { return ps_ok_v; }

u32 ps_case(void)
{
    return ((ps_hs1_v == 1u) ? 1u : 0u) + ((ps_hs2_v == 1u) ? 1u : 0u);
}
/* see the header block: a completed case body necessarily ran `bl 0x0413E53A` */
u32 ps_apply(void) { return ps_case(); }

u32 ps_hs1(void) { return ps_hs1_v; }
u32 ps_hs2(void) { return ps_hs2_v; }
u32 ps_flag0(void) { return ps_flag0_v; }
u32 ps_flag1(void) { return ps_flag1_v; }
u32 ps_flag2(void) { return ps_flag2_v; }
u32 ps_rej0(void) { return ps_rej0_v; }
u32 ps_rej1(void) { return ps_rej1_v; }
u32 ps_rej2(void) { return ps_rej2_v; }
u32 ps_reg1(void) { return ps_reg1_v; }
u32 ps_reg2(void) { return ps_reg2_v; }
u32 ps_win(void) { return ps_w1 + ps_w2; }
u32 ps_eep(void) { return ps_e1 + ps_e2; }
u32 ps_ctr(void) { return ps_c1 + ps_c2; }
u32 ps_mir(void) { return ps_m1 + ps_m2; }
u32 ps_item(void) { return ps_item_v; }
u32 ps_value(void) { return ps_value_v; }

static void ps_add(const char *line)
{
    int i = 0;
    while (line[i] && ps_log_n < PS_LOG_MAX - 2) ps_log[ps_log_n++] = line[i++];
    ps_log[ps_log_n++] = '\n';
    ps_log[ps_log_n] = 0;
}

/* one log line: "psN case=.. apply=.. flag=..->.. rej=.... win=.. eep=.. ctr=.. x664=.. reg=.." */
static int ps_line(char *d, int cap, int idx, u32 hs, u32 flag_a, u32 flag_b, u32 rej,
                   u32 w, u32 e, u32 c, u32 m, u32 reg)
{
    int n = 0;
    n = sg_mlog_put_s(d, n, cap, "ps");
    n = sg_mlog_put_d(d, n, cap, (u32)idx);
    n = sg_mlog_put_s(d, n, cap, " case=");   n = sg_mlog_put_d(d, n, cap, hs);
    n = sg_mlog_put_s(d, n, cap, " apply=");  n = sg_mlog_put_d(d, n, cap, hs);
    n = sg_mlog_put_s(d, n, cap, " flag=");   n = sg_mlog_put_d(d, n, cap, flag_a);
    n = sg_mlog_put_s(d, n, cap, "->");       n = sg_mlog_put_d(d, n, cap, flag_b);
    n = sg_mlog_put_s(d, n, cap, " rej=");    n = sg_mlog_put_x4(d, n, cap, rej);
    n = sg_mlog_put_s(d, n, cap, " win=");    n = sg_mlog_put_d(d, n, cap, w);
    n = sg_mlog_put_s(d, n, cap, " eep=");    n = sg_mlog_put_d(d, n, cap, e);
    n = sg_mlog_put_s(d, n, cap, " ctr=");    n = sg_mlog_put_d(d, n, cap, c);
    n = sg_mlog_put_s(d, n, cap, " x664=");   n = sg_mlog_put_d(d, n, cap, m);
    n = sg_mlog_put_s(d, n, cap, " reg=");    n = sg_mlog_put_d(d, n, cap, reg);
    return n;
}

/* "pscrit psflag=0->1 && psrej=0000 && win=0 && eep=0 && ctr=0 && x664=0 && second=0" */
static int ps_crit_line(char *d, int cap)
{
    int n = 0;
    n = sg_mlog_put_s(d, n, cap, "pscrit psflag=");
    n = sg_mlog_put_d(d, n, cap, ps_flag0_v);
    n = sg_mlog_put_s(d, n, cap, "->");
    n = sg_mlog_put_d(d, n, cap, ps_flag2_v);
    n = sg_mlog_put_s(d, n, cap, " && psrej=");
    n = sg_mlog_put_x4(d, n, cap, ps_rej2_v);
    n = sg_mlog_put_s(d, n, cap, " && win=");  n = sg_mlog_put_d(d, n, cap, ps_win());
    n = sg_mlog_put_s(d, n, cap, " && eep=");  n = sg_mlog_put_d(d, n, cap, ps_eep());
    n = sg_mlog_put_s(d, n, cap, " && ctr=");  n = sg_mlog_put_d(d, n, cap, ps_ctr());
    n = sg_mlog_put_s(d, n, cap, " && x664="); n = sg_mlog_put_d(d, n, cap, ps_mir());
    n = sg_mlog_put_s(d, n, cap, " && second=");
    n = sg_mlog_put_d(d, n, cap, ps_reg2_v);
    return n;
}

/* the NOVAHOLD.LOG fields; also the last NAVPS.LOG line.  NO extra token when not armed. */
const char *ps_report_line(void)
{
    int n = 0;
    if (!sg_menu_on()) return "";
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, "psprobe=1 pst=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, (u32)sg_menu_on());
    if (!ps_ran) {
        n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psran=0");
        (void)n;
        return ps_sum;
    }
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " item=");
    n = sg_mlog_put_x4(ps_sum, n, (int)sizeof ps_sum, ps_item_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " value=");
    n = sg_mlog_put_x4(ps_sum, n, (int)sizeof ps_sum, ps_value_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " pscase=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_case());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psapply=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_apply());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psflag=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_flag0_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, "->");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_flag2_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psrej=");
    n = sg_mlog_put_x4(ps_sum, n, (int)sizeof ps_sum, ps_rej2_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psreg1=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_reg1_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psreg2=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_reg2_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " win=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_win());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " eep=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_eep());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " ctr=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_ctr());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " x664=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_mir());
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " second=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_reg2_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, " psok=");
    n = sg_mlog_put_d(ps_sum, n, (int)sizeof ps_sum, ps_ok_v);
    n = sg_mlog_put_s(ps_sum, n, (int)sizeof ps_sum, ps_ok_v ? " pstyle=ok"
                                                              : " pstyle=no effect");
    (void)n;
    return ps_sum;
}

u32 ps_log_write(void)
{
    int rc;
    if (!ps_log_n) return 0u;
    rc = p_file_write("a:\\NAVPS.LOG", ps_log, (u32)ps_log_n);
    ps_log_rc = rc;
    return (rc > 0) ? (u32)rc : 0u;
}

u32 ps_log_bytes(void) { return (u32)(ps_log_rc > 0 ? ps_log_rc : 0); }

int ps_probe_run(u16 item, u16 value)
{
    u32 ok;
    if (!sg_menu_on() || ps_ran) return 0;       /* PSTYLE_PROBE=0 (or already ran) -> no-op  */
    ps_ran = 1u;
    ps_item_v = (u32)item;
    ps_value_v = (u32)value;

    /* ---- BEFORE: the receipt, the rejection ledger, the menu block -------------------------- */
    ps_flag0_v = p_peek32(SG_PS_FLAG);
    ps_rej0_v = (u32)p_peek16(SG_PS_REJ);
    sg_menu_snap();

    /* ---- submit 1 (guarded, empty mask) ---------------------------------------------------- */
    ps_hs1_v = p0_l2_submit_hs(item, value);
    ps_flag1_v = p_peek32(SG_PS_FLAG);
    ps_rej1_v = p0_l2_last_rej();          /* read BEFORE the guard's rollback of the ledger */
    ps_reg1_v = sg_menu_diff();
    ps_w1 = sg_last_win(); ps_e1 = sg_last_eep(); ps_c1 = sg_last_ctr(); ps_m1 = sg_last_mir();

    /* ---- BETWEEN the two submits: read back BOTH witnesses (never fire them back to back) --- */
    sg_menu_rebase();

    /* ---- submit 2: same item, same value; the derived table must not move again ------------ */
    ps_hs2_v = p0_l2_submit_hs(item, value);
    ps_flag2_v = p_peek32(SG_PS_FLAG);
    ps_rej2_v = p0_l2_last_rej();
    ps_reg2_v = sg_menu_diff();
    ps_w2 = sg_last_win(); ps_e2 = sg_last_eep(); ps_c2 = sg_last_ctr(); ps_m2 = sg_last_mir();

    /* ---- the success criterion (the task's, verbatim) -------------------------------------- */
    ok = 0u;
    if (ps_case() == 2u && ps_flag0_v == 0u && ps_flag1_v == 1u && ps_flag2_v == 1u
        && ps_rej1_v == 0u && ps_rej2_v == 0u
        && ps_win() == 0u && ps_eep() == 0u && ps_ctr() == 0u && ps_mir() == 0u
        && ps_reg1_v <= SG_PS_MAXDIFF && ps_reg2_v == 0u) ok = 1u;
    ps_ok_v = ok;

    /* ---- a:\NAVPS.LOG (the evidence file; also says "no effect" out loud on a failure) ------ */
    {
        char ln[220];
        int n = 0;
        ps_log_n = 0;
        ps_log[0] = 0;
        n = sg_mlog_put_s(ln, 0, (int)sizeof ln, "navv25 PSTYLE probe: item=");
        n = sg_mlog_put_x4(ln, n, (int)sizeof ln, ps_item_v);
        n = sg_mlog_put_s(ln, n, (int)sizeof ln, " value=");
        n = sg_mlog_put_x4(ln, n, (int)sizeof ln, ps_value_v);
        n = sg_mlog_put_s(ln, n, (int)sizeof ln, " (two identical guarded submits)");
        (void)n;
        ps_add(ln);
        (void)ps_line(ln, (int)sizeof ln, 1, ps_hs1_v, ps_flag0_v, ps_flag1_v, ps_rej1_v,
                      ps_w1, ps_e1, ps_c1, ps_m1, ps_reg1_v);
        ps_add(ln);
        (void)ps_line(ln, (int)sizeof ln, 2, ps_hs2_v, ps_flag1_v, ps_flag2_v, ps_rej2_v,
                      ps_w2, ps_e2, ps_c2, ps_m2, ps_reg2_v);
        ps_add(ln);
        (void)ps_crit_line(ln, (int)sizeof ln);
        ps_add(ln);
        ps_add(ok ? "pstyle=ok"
                  : "PS probe: no effect (pscase=0, psflag not 0->1, psreg2!=0, or a "
                    "setting region moved)");
        ps_add(ps_report_line());
    }
    (void)ps_log_write();
    return 1;
}
