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
static int sg_rb = SG_RB_NA;
static u32 sg_named_n;
static u32 sg_naddr[SG_NAMED];
static u8  sg_nold[SG_NAMED];
static u8  sg_nnew[SG_NAMED];

int  sg_verdict(void) { return sg_v; }
u32  sg_side(void) { return sg_side_n; }
__attribute__((used)) u32  sg_changed(void) { return sg_chg_n; }
__attribute__((used)) u32  sg_ctr(void) { return sg_ctr_n; }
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
    int k, n = 0, rows = 0;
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
    rows += k;
    for (k = 0; p9_meas_emit(k); k++) { sg_mlog_flush(); n++; }
    rows += k;

    residual = sg_measure_residual();
    k = sg_mlog_put_s(ln, 0, (int)sizeof ln, "round=");
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, residual ? "residual" : "ok");
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " residual=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, residual);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " rows=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, sg_m_rows);
    k = sg_mlog_put_s(ln, k, (int)sizeof ln, " measured=");
    k = sg_mlog_put_d(ln, k, (int)sizeof ln, (u32)n);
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
    (void)rows;
    return 1;
}
