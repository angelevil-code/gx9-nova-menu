/* page9_live.c -- the camera's page 9, read live and committed through the firmware's own handler.
 *
 * This is page0_live.c's machine with page 9's table.  The analysis proved the two pages share the
 * level-2 handler (0x0426E066), the 163-entry jump table (0x0426E0D8) and the gate (0x0413F8BE);
 * only the row table differs (0x05EB23C0, 22 rows) and the page number in G_BLOCK (9).
 *
 * READ   p_peek8/16/32 of P9F[row].addr (mirror + off, generated from
 *        out/page-map-others/items.json), then a linear scan of the row's own sub value table.
 *        The five bitfields take ONE bit of a shared word: 0x0025(3) / 0x002D(4) / 0x0027(8) /
 *        0x002A(9) in mirror+0x390C, 0x007E(11) in mirror+0x3910.
 * WRITE  G_BLOCK{page=9,item,value,level=2,table=0x05EB23C0} -> p_call(0x04270043) -> read back.
 *        No direct field store exists in this file: the firmware's case bodies write an EEPROM copy
 *        too, and the bitfields are the firmware's own `bfi`.
 *
 * P9REAL=0 makes every entry point a no-op and drops every index to -1.  P9L1=0/1/2 is page 0's
 * P0L1: don't call / call and hand the screen back / call and keep the frame.
 */
#include "page9_live.h"
#include "eep_audit.h"             /* navv14 P0-1: the 664 B block around every firmware call  */
#include "submit_guard.h"          /* navv23: the read-modify-write guard around every L2 call */
#include "ui_queue.h"              /* navv12: UIQ=1 runs the commit in the camera UI task */
#include "whitelist.h"             /* navv18: the measured write whitelist (reports/...)       */

/* ---- state ------------------------------------------------------------------------------------ */
static int p9_real_on = 1;                 /* P9REAL=1 (the CFG default)                        */
static int p9_uiq_on;                      /* navv12 UIQ=1 (default 0: direct call)             */
static int p9_l1_on = 1;                   /* P9L1=1 (the CFG default)                          */
static int p9_idx[P9_N];                   /* display index of each row (-1 = "?")              */
static u32 p9_raws[P9_N];                  /* raw field value read last                         */
static u32 p9_why;                         /* why code of the last commit                       */
static u32 p9_class;                       /* navv18: whitelist class of the last refusal       */
static u32 p9_side_n;                        /* navv18: side bytes of the last commit (0 = clean) */
static u32 p9_side_at;                      /* navv18: first address outside the row's own bytes  */
static u32 p9_rd, p9_map, p9_unk, p9_none; /* the last refresh's counts                         */
static u32 p9_wr, p9_wrok, p9_l1;          /* cumulative since entry()                          */
static char p9_hex[P9_N][32][7];           /* raw-code strings (0x0000..0xFFFF), built lazily   */

#define P9_EVN 16
/* P9_EVL now lives in page9_live.h (88: navv23's guard=/rb= on a p9wr line) */
static char p9_ev[P9_EVN][P9_EVL];
static int p9_evn, p9_evw;

/* ---- small formatters (no libc; constant divisors only, so no __aeabi_* helpers) --------------- */
static int put_s(char *d, int n, int cap, const char *s)
{
    int i = 0;
    while (s[i] && n < cap - 1) { d[n++] = s[i++]; }
    d[n] = 0;
    return n;
}

static int put_dec(char *d, int n, int cap, u32 v)
{
    char t[12];
    int k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + (int)(v % 10u)); v /= 10u; }
    for (i = k; i > 0 && n < cap - 1; i--) d[n++] = t[i - 1];
    d[n] = 0;
    return n;
}

static int put_hex4(char *d, int n, int cap, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 12; sh >= 0 && n < cap - 1; sh -= 4) d[n++] = hx[(v >> sh) & 15u];
    d[n] = 0;
    return n;
}

/* navv18: a full 32-bit address for the sidebar line ("at=0613B5C1") */
static int put_hex8(char *d, int n, int cap, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 28; sh >= 0 && n < cap - 1; sh -= 4) d[n++] = hx[(v >> sh) & 15u];
    d[n] = 0;
    return n;
}

/* ---- the field ------------------------------------------------------------------------------- */
static u32 p9_read_raw(int row)
{
    const p9_field *f = &P9F[row];
    switch (f->kind) {
    case P9K_D8:  return (u32)p_peek8(f->addr);
    case P9K_D16: return (u32)p_peek16(f->addr);
    case P9K_BIT: return (p_peek32(f->addr) >> f->bit) & 1u;
    default:      return 0u;
    }
}

static int p9_lookup(int row, u32 raw)
{
    const p9_field *f = &P9F[row];
    int k;
    for (k = 0; k < (int)f->nsub; k++) {
        u32 v = f->sub[k];
        if (f->kind == P9K_BIT) v &= 1u;
        if (v == raw) return k;
    }
    return -1;
}

/* ---- the one firmware call (page 9's table; page 0's recipe, unchanged in order) --------------- */
static u8 p9_gb_save[P9_GSAVE];

/* navv23: page 9's mask, from the compiled P9F[] (page0_live.c's p0_mask_fill, same rule). */
static int p9_mask_fill(int row, sg_plan *p)
{
    const p9_field *f = &P9F[row];
    if (f->kind == P9K_NONE || !f->width) return 0;
    p->page = (u16)P9_PAGEID;
    p->item = f->id;
    p->addr = f->addr;
    p->width = (u32)f->width;
    p->isbit = (f->kind == P9K_BIT) ? 1u : 0u;
    p->bitoff = (f->kind == P9K_BIT) ? (u8)(f->bit >> 3) : 0u;
    p->bits = (f->kind == P9K_BIT) ? (1u << (f->bit & 7u)) : 0xFFu;
    p->eep = 0u;
    p->in_eep = 0u;
    if (f->addr >= SG_MIR && f->addr + p->width <= SG_MIR + SG_MIR_LEN) {
        p->eep = SG_EEP + (f->addr - SG_MIR);
        p->in_eep = 1u;
    }
    p->in_win = (f->addr >= SG_WIN && f->addr + p->width <= SG_WIN + SG_WIN_LEN) ? 1u : 0u;
    return (p->in_win || p->in_eep) ? 1 : 0;
}

int p9_mask(u16 item, sg_plan *p)
{
    int r;
    for (r = 0; r < P9_N; r++) {
        if (P9F[r].id != item || P9F[r].kind == P9K_NONE) continue;
        return p9_mask_fill(r, p);
    }
    return 0;
}

static void p9_call(u32 level, int row, u16 item, u16 value)
{
    u32 i;
    sg_plan gp;
    int g = 0;
    /* navv23 step 1: snapshot before the G_BLOCK store; only a level-2 commit is guarded. */
    if (level == 2u && row >= 0 && row < P9_N && sg_on() && p9_mask(P9F[row].id, &gp)) {
        sg_begin(&gp);
        g = 1;
    }
    for (i = 0; i < P9_GSAVE; i++) p9_gb_save[i] = p_peek8(P9_GBLOCK + i);
    p_poke8 (P9_GBLOCK + 0x0u, (u8)P9_PAGEID);
    p_poke16(P9_GBLOCK + 0x2u, item);
    p_poke16(P9_GBLOCK + 0x4u, value);
    p_poke8 (P9_GBLOCK + 0xau, (u8)level);
    p_poke32(P9_GBLOCK + 0xcu, P9_ROW_TABLE);
    /* navv14 P0-1: page 9's case bodies re-pump the same 664 B block (the red team measured
     * 0x007B=1 / 0x002A=1 changing 0x0008 and 0x005B) -- snapshot, call, diff. */
    ea_begin();
    (void)p_call(P9_FW_DISPATCH | 1u, 0u, 0u, 0u, 0u);   /* navv23 step 2: submit */
    (void)ea_end();
    /* G_BLOCK is inside the guard's window: restore it BEFORE the guard reads back. */
    for (i = 0; i < P9_GSAVE; i++) p_poke8(P9_GBLOCK + i, p9_gb_save[i]);
    if (g) (void)sg_end();                               /* navv23 steps 3-5 */
}

/* ---- the cross-row rescan (navv14 P0-1): every page-9 row except the one just written ---- */
static u32 p9_xrows;

u32 p9_cross(void) { return p9_xrows; }

static void p9_rescan_except(int row)
{
    int r, n = 0;
    for (r = 0; r < P9_N; r++) {
        u32 raw;
        int idx;
        if (r == row || P9F[r].kind == P9K_NONE) continue;
        raw = p9_read_raw(r);
        idx = p9_lookup(r, raw);
        if (raw != p9_raws[r] || idx != p9_idx[r]) n++;
        p9_raws[r] = raw;
        p9_idx[r] = idx;
    }
    p9_xrows = (u32)n;
}

/* ---- the ring -------------------------------------------------------------------------------- */
static void ev_begin(char *d)
{
    if (p9_evn < P9_EVN) p9_evn++;
    d[0] = 0;
}

static void ev_put_rd(u32 id, u32 raw, int idx)
{
    char *d = p9_ev[p9_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P9_EVL, "p9rd id=");
    n = put_hex4(d, n, P9_EVL, id);
    n = put_s(d, n, P9_EVL, " v=");
    n = put_hex4(d, n, P9_EVL, raw);
    n = put_s(d, n, P9_EVL, " idx=");
    if (idx < 0) n = put_s(d, n, P9_EVL, "-");
    n = put_dec(d, n, P9_EVL, (u32)(idx < 0 ? -idx : idx));
    d[n] = 0;
    p9_evw = (p9_evw + 1) % P9_EVN;
}

static void ev_put_wr(u32 id, u32 want, u32 back, u32 klass, u32 side, int ok, u32 why,
                      int gv, int grb)
{
    char *d = p9_ev[p9_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P9_EVL, "p9wr id=");
    n = put_hex4(d, n, P9_EVL, id);
    n = put_s(d, n, P9_EVL, " v=");
    n = put_hex4(d, n, P9_EVL, want);
    n = put_s(d, n, P9_EVL, " back=");
    n = put_hex4(d, n, P9_EVL, back);
    n = put_s(d, n, P9_EVL, " ok=");
    n = put_dec(d, n, P9_EVL, ok ? 1u : 0u);
    if (!ok) {
        n = put_s(d, n, P9_EVL, " why=");
        if (why == P9_WHY_GATE)  n = put_s(d, n, P9_EVL, "gate");
        else if (why == P9_WHY_BACK) n = put_s(d, n, P9_EVL, "back");
        else if (why == P9_WHY_UITIMEOUT) n = put_s(d, n, P9_EVL, "uitimeout");
        else if (why == P9_WHY_NOTWL) {
            /* navv18: refused by the whitelist gate -- no G_BLOCK store, no p_call. */
            n = put_s(d, n, P9_EVL, "notwhitelisted class=");
            n = put_s(d, n, P9_EVL, wl_class_name((int)klass));
        } else if (why == P9_WHY_SIDEBAR) {
            /* navv18: a whitelisted call moved a byte it does not own; rolled back. */
            n = put_s(d, n, P9_EVL, "sidebar side=");
            n = put_dec(d, n, P9_EVL, side);
            n = put_s(d, n, P9_EVL, " rb=1 at=");
            n = put_hex8(d, n, P9_EVL, p9_side_at);
        } else if (why == P9_WHY_GUARD) {
            /* navv23: the guard wrote the out-of-mask bytes back and put the field back. */
            n = put_s(d, n, P9_EVL, "guard guard=");
            n = put_s(d, n, P9_EVL, sg_name(gv));
            n = put_s(d, n, P9_EVL, " side=");
            n = put_dec(d, n, P9_EVL, side);
            n = put_s(d, n, P9_EVL, " rb=");
            n = put_s(d, n, P9_EVL, sg_rb_name(grb));
        } else n = put_s(d, n, P9_EVL, "range");
    } else {
        n = put_s(d, n, P9_EVL, " side=");
        n = put_dec(d, n, P9_EVL, side);
        if (gv != SG_MISS) {
            n = put_s(d, n, P9_EVL, " guard=");
            n = put_s(d, n, P9_EVL, sg_name(gv));
            n = put_s(d, n, P9_EVL, " rb=");
            n = put_s(d, n, P9_EVL, sg_rb_name(grb));
        }
    }
    d[n] = 0;
    p9_evw = (p9_evw + 1) % P9_EVN;
}

static void ev_put_l1(u32 id, int rel)
{
    char *d = p9_ev[p9_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P9_EVL, "p9l1 id=");
    n = put_hex4(d, n, P9_EVL, id);
    n = put_s(d, n, P9_EVL, " lv=1 rel=");
    n = put_dec(d, n, P9_EVL, rel ? 1u : 0u);
    n = put_s(d, n, P9_EVL, " unver=1");
    d[n] = 0;
    p9_evw = (p9_evw + 1) % P9_EVN;
}

static void ev_put_sum(void)
{
    char *d = p9_ev[p9_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P9_EVL, "p9rd n=");
    n = put_dec(d, n, P9_EVL, p9_rd);
    n = put_s(d, n, P9_EVL, " map=");
    n = put_dec(d, n, P9_EVL, p9_map);
    n = put_s(d, n, P9_EVL, " unk=");
    n = put_dec(d, n, P9_EVL, p9_unk);
    n = put_s(d, n, P9_EVL, " none=");
    n = put_dec(d, n, P9_EVL, p9_none);
    d[n] = 0;
    p9_evw = (p9_evw + 1) % P9_EVN;
}

/* navv23: the guard's address list, appended to a:\NAVW11.LOG after the event ring. */
static char p9_gd[P9_GDN][P9_GDL];
static int  p9_gdn, p9_gdw;

static void ev_put_gd(const char *txt)
{
    char *d = p9_gd[p9_gdw];
    int n;
    n = put_s(d, 0, P9_GDL, "p9gd ");
    n = put_s(d, n, P9_GDL, txt);
    d[n] = 0;
    if (p9_gdn < P9_GDN) p9_gdn++;
    p9_gdw = (p9_gdw + 1) % P9_GDN;
}

/* ---- public ---------------------------------------------------------------------------------- */
void p9_set_real(int on)
{
    int r;
    p9_real_on = on ? 1 : 0;
    if (!p9_real_on) {                 /* isolated: every row is "?" and read-only, no stale index */
        for (r = 0; r < P9_N; r++) { p9_idx[r] = -1; p9_raws[r] = 0u; }
        p9_rd = p9_map = p9_unk = p9_none = 0u;
    }
}

int p9_real(void) { return p9_real_on; }
void p9_set_l1(int mode) { p9_l1_on = (mode < 0) ? 0 : (mode > 2 ? 2 : mode); }
int p9_l1_mode(void) { return p9_l1_on; }

void p9_log_reset(void)
{
    p9_evn = 0;
    p9_evw = 0;
    p9_ev[0][0] = 0;
    p9_gdn = 0;
    p9_gdw = 0;
    p9_gd[0][0] = 0;
}

int p9_log_text(char *dst, int cap)
{
    int n = 0, i, k;
    if (!p9_evn && !p9_gdn) { if (cap > 0) dst[0] = 0; return 0; }
    for (i = 0; i < p9_evn; i++) {
        k = (p9_evw - p9_evn + i + P9_EVN * 2) % P9_EVN;
        n = put_s(dst, n, cap, "\n");
        n = put_s(dst, n, cap, p9_ev[k]);
    }
    for (i = 0; i < p9_gdn; i++) {
        k = (p9_gdw - p9_gdn + i + P9_GDN * 2) % P9_GDN;
        n = put_s(dst, n, cap, "\n");
        n = put_s(dst, n, cap, p9_gd[k]);
    }
    return n;
}

void p9_evt_save(void)
{
    char buf[P9_LOG_CAP];
    int n = p9_log_text(buf, (int)sizeof buf);
    if (n <= 0) return;
    (void)p_file_write("a:\\NAVW11.LOG", buf, (u32)n);   /* fail-closed: error swallowed */
}

/* navv23: the last commit's guard verdict (kept here so the field-restore call cannot clobber it) */
static u32 p9_gv_last;
static int p9_gv_code;
static u32 p9_gv_side;
static int p9_gv_rb;

__attribute__((used)) u32 p9_guard(void) { return p9_gv_last; }
int p9_guard_v(void)    { return p9_gv_code; }
u32 p9_guard_side(void) { return p9_gv_side; }
int p9_guard_rb(void)   { return p9_gv_rb; }

u32 p9_stat_rd(void)   { return p9_rd; }
u32 p9_stat_map(void)  { return p9_map; }
u32 p9_stat_unk(void)  { return p9_unk; }
u32 p9_stat_none(void) { return p9_none; }
u32 p9_stat_wr(void)   { return p9_wr; }
u32 p9_stat_wrok(void) { return p9_wrok; }
u32 p9_stat_l1(void)   { return p9_l1; }
u32 p9_last_why(void)  { return p9_why; }
u32 p9_last_class(void){ return p9_class; }
u32 p9_side(void)      { return p9_side_n; }
int p9_index(int row)  { return (row >= 0 && row < P9_N) ? p9_idx[row] : -1; }
u32 p9_raw(int row)    { return (row >= 0 && row < P9_N) ? p9_raws[row] : 0u; }
int *p9_slot(int row)  { return (row >= 0 && row < P9_N) ? &p9_idx[row] : 0; }

/* navv18: the menu's " *" predicate (page 0's rule, page 9's table). */
int p9_row_value_locked(int row)
{
    if (!p9_real_on || row < 0 || row >= P9_N) return 0;
    if (P9_CAT(row) != P9_CAT_REAL) return 0;
    return wl_open((int)WL_PAGE9, P9F[row].id) ? 0 : 1;
}

int p9_choices(int row)
{
    if (!p9_real_on || row < 0 || row >= P9_N) return 0;
    if (P9F[row].kind == P9K_NONE) return 0;
    return (int)P9F[row].nsub;
}

const char *p9_choice(int row, int k)
{
    const p9_field *f;
    if (!p9_real_on || row < 0 || row >= P9_N) return 0;
    f = &P9F[row];
    if (k < 0 || k >= (int)f->nsub) return 0;
    if (f->nm) return f->nm[k];
    {
        char *d = p9_hex[row][k < 32 ? k : 31];
        int n;
        n = put_s(d, 0, 7, "0x");
        (void)put_hex4(d, n, 7, f->sub[k]);
        return d;
    }
}

void p9_refresh(void)
{
    int r;
    if (!p9_real_on) return;
    p9_rd = p9_map = p9_unk = p9_none = 0;
    for (r = 0; r < P9_N; r++) {
        const p9_field *f = &P9F[r];
        u32 raw;
        int idx;
        if (f->kind == P9K_NONE) {       /* no field: nothing is read, nothing is claimed */
            p9_idx[r] = -1;
            p9_raws[r] = 0;
            p9_none++;
            continue;
        }
        raw = p9_read_raw(r);
        p9_raws[r] = raw;
        idx = p9_lookup(r, raw);
        p9_idx[r] = idx;
        p9_rd++;
        if (idx < 0) {
            p9_unk++;
            if (p9_unk <= 4) ev_put_rd(f->id, raw, idx);   /* the rows a reader must see */
        } else {
            p9_map++;
        }
    }
    ev_put_sum();
}

void p9_note_row(int row)
{
    if (!p9_real_on || row < 0 || row >= P9_N) return;
    if (P9F[row].kind == P9K_NONE) return;
    ev_put_rd(P9F[row].id, p9_raws[row], p9_idx[row]);
}

int p9_needs_native(int row)
{
    if (row < 0 || row >= P9_N) return 0;
    return (P9_CAT(row) != P9_CAT_REAL) ? 1 : 0;
}

int p9_open(int row)
{
    if (!p9_real_on || row < 0 || row >= P9_N) return 0;
    if (!p9_needs_native(row)) return 0;
    if (p9_l1_on == 0) return 0;                /* P9L1=0: the caller only shows a toast       */
    p9_call(1u, row, P9F[row].id, 0u);          /* level 1 = the firmware's open handler       */
    p9_l1++;
    ev_put_l1(P9F[row].id, p9_l1_on == 1);
    p9_evt_save();
    return 1;
}

/* ---- navv18: the own-byte audit around a whitelisted commit (page 0's rule, page 9's table) ---
 * ea_count() counts every changed byte of the two 664 B blocks.  A whitelist row may change only
 * its own field and that field's eep copy, so side = ea_count() - own bytes changed.  A bitfield
 * must move only its own bit; a sibling bit in the same word is a side write. */
#define P9_EA_MIR  0x0613B518u
#define P9_EA_BASE 0x03EAF000u

static u32 p9_eep_addr(u32 addr) { return P9_EA_BASE + (addr - P9_EA_MIR); }

static u32 p9_own_read(int row, u32 *m, u32 *e)
{
    const p9_field *f = &P9F[row];
    u32 ea = p9_eep_addr(f->addr);
    switch (f->kind) {
    case P9K_D8:  *m = (u32)p_peek8(f->addr);  *e = (u32)p_peek8(ea);  return 1u;
    case P9K_D16: *m = (u32)p_peek16(f->addr); *e = (u32)p_peek16(ea); return 2u;
    default:      *m = p_peek32(f->addr);      *e = p_peek32(ea);      return 4u;
    }
}

static u32 p9_diff_bytes(u32 a, u32 b, u32 n)
{
    u32 i, k = 0u;
    for (i = 0u; i < n; i++) if (((a >> (i * 8u)) & 0xFFu) != ((b >> (i * 8u)) & 0xFFu)) k++;
    return k;
}

/* navv12: page 0's split, for page 9.  The core only fills the RAM ring -- no p_file_write and no
 * p9_evt_save here, because it also runs as a job in the camera's UI task; p9_commit() writes the
 * file once on EVERY return path (navv19). */
static int p9_commit_core(int row, int idx)
{
    const p9_field *f = &P9F[row];
    u32 want = f->sub[idx], back;
    u32 m0 = 0u, e0 = 0u, m1 = 0u, e1 = 0u, own_n, own_changed, total, side = 0u;
    u32 orig, g0 = 0u, gside = 0u;
    int gv = SG_MISS, grb = SG_RB_NA;
    int klass = wl_class((int)WL_PAGE9, f->id);
    if (klass != WL_OK && sg_measure_row_ok((int)WL_PAGE9, row)) klass = WL_OK;
    if (klass != WL_OK) return 0;          /* unreachable: p9_commit() gates first */
    orig = p9_read_raw(row);               /* the value to put back if the call sides  */
    own_n = p9_own_read(row, &m0, &e0);
    g0 = sg_n();
    p9_call(2u, row, f->id, (u16)want);   /* level 2 = the firmware's commit handler 0x0426E066 */
    if (sg_n() != g0) { gv = sg_verdict(); grb = sg_rollback(); gside = sg_side(); }
    p9_gv_last = (gv != SG_MISS) ? 1u : 0u;
    p9_gv_code = gv;
    p9_gv_side = gside;
    p9_gv_rb = grb;
    /* navv23: the guard's verdict is authoritative when it ran.  It already wrote the out-of-mask
     * bytes back; put the row's own field back (guarded, best effort) and report ok=0 why=guard.
     * The address list is taken BEFORE the restore call, which re-arms the guard. */
    if (gv != SG_MISS && gv != SG_OK) {
        char gtxt[P9_GDL];
        (void)sg_text(gtxt, (int)sizeof gtxt);
        ev_put_gd(gtxt);
        p9_side_at = sg_side_at(0u);
        (void)p9_call(2u, row, f->id, (u16)orig);
        back = p9_read_raw(row);
        p9_rescan_except(row);
        p9_raws[row] = back;
        p9_idx[row] = p9_lookup(row, back);
        p9_why = P9_WHY_GUARD;
        p9_side_n = gside;
        ev_put_wr(f->id, want, back, (u32)klass, gside, 0, P9_WHY_GUARD, gv, grb);
        return 0;
    }
    total = ea_count();
    (void)p9_own_read(row, &m1, &e1);
    own_changed = p9_diff_bytes(m0, m1, own_n) + p9_diff_bytes(e0, e1, own_n);
    side = (total > own_changed) ? total - own_changed : 0u;
    if (f->kind == P9K_BIT) {
        if ((m0 ^ m1) & ~(1u << f->bit)) side++;
        if ((e0 ^ e1) & ~(1u << f->bit)) side++;
    }
    p9_side_n = side;
    p9_side_at = 0xFFFFFFFFu;
    if (side) {
        /* navv18: the report measured side=0 on these rows; the camera is the judge.  Put the
         * original value back with ONE more level-2 call (best effort) and say why. */
        p9_side_at = ea_first_outside(f->addr, f->addr + own_n,
                                      p9_eep_addr(f->addr), p9_eep_addr(f->addr) + own_n);
        (void)p9_call(2u, row, f->id, (u16)orig);
        back = p9_read_raw(row);
        p9_rescan_except(row);
        p9_raws[row] = back;
        p9_idx[row] = p9_lookup(row, back);
        p9_why = P9_WHY_SIDEBAR;
        ev_put_wr(f->id, want, back, (u32)klass, side, 0, P9_WHY_SIDEBAR, gv, grb);
        return 0;
    }
    back = p9_read_raw(row);
    p9_rescan_except(row);           /* navv14 P0-1: did the call move OTHER rows? */
    p9_raws[row] = back;
    if ((f->kind == P9K_BIT ? (back & 1u) : back) == (f->kind == P9K_BIT ? (want & 1u) : want)) {
        p9_idx[row] = idx;
        p9_wrok++;
        ev_put_wr(f->id, want, back, (u32)klass, side, 1, P9_WHY_NONE, gv, grb);
        return 1;
    }
    /* The camera did not take the value (or took a different one).  Show what it really holds. */
    p9_why = P9_WHY_BACK;
    p9_idx[row] = p9_lookup(row, back);
    ev_put_wr(f->id, want, back, (u32)klass, side, 0, P9_WHY_BACK, gv, grb);
    return 0;
}

static int p9_job(u32 row, u32 idx, u32 a2, u32 a3)
{
    (void)a2; (void)a3;
    return p9_commit_core((int)row, (int)idx);
}

void p9_set_uiq(int on) { p9_uiq_on = on ? 1 : 0; }
int  p9_uiq(void) { return p9_uiq_on; }

/* navv19: single-exit wrapper.  Every return path -- success, whitelist refusal, side-write
 * rollback, read-back mismatch, range/gate error, UI-task timeout -- persists the ring once before
 * the caller sees the result.  The call is OUTSIDE the core so a UI-task job never touches the card. */
static int p9_commit_body(int row, int idx)
{
    const p9_field *f;
    u32 want, back;
    int tk, klass;
    u32 ret = 0;
    p9_why = P9_WHY_NONE;
    p9_side_n = 0u;
    p9_class = (u32)WL_OK;
    p9_gv_last = 0u;
    p9_gv_code = SG_MISS;
    p9_gv_side = 0u;
    p9_gv_rb = SG_RB_NA;
    if (!p9_real_on || row < 0 || row >= P9_N) { p9_why = P9_WHY_RANGE; return 0; }
    f = &P9F[row];
    if (f->kind == P9K_NONE || f->gate || !f->nsub) {
        p9_why = P9_WHY_GATE;         /* the gate would silently drop the call: do not issue it */
        return 0;
    }
    if (idx < 0 || idx >= (int)f->nsub) { p9_why = P9_WHY_RANGE; return 0; }
    want = f->sub[idx];
    /* navv18: THE WRITE WHITELIST (page 9).  Seven measured-clean rows with WHITELIST_STRICT=0,
     * six with 1 (0x0022's write-back syncs a pre-existing 1-byte eep divergence).  Every other
     * row -- including all the ABORT/waitbench rows whose value "landed" before the simulator
     * stopped -- is refused before any G_BLOCK store or p_call.  sub==0 rows never get here. */
    klass = wl_class((int)WL_PAGE9, f->id);
    if (klass != WL_OK && sg_measure_row_ok((int)WL_PAGE9, row)) klass = WL_OK;
    if (klass != WL_OK) {
        p9_wr++;
        p9_why = P9_WHY_NOTWL;
        p9_class = (u32)klass;
        p9_xrows = 0u;                /* nothing moved: no "reboot" hint from a stale count    */
        back = p9_read_raw(row);      /* read-only                                             */
        p9_raws[row] = back;
        p9_idx[row] = p9_lookup(row, back);
        ev_put_wr(f->id, want, back, (u32)klass, 0u, 0, P9_WHY_NOTWL, SG_MISS, SG_RB_NA);
        return 0;
    }
    p9_wr++;
    if (p9_uiq_on) {
        tk = ui_call(((u32)(void *)p9_job) | 1u, (u32)row, (u32)idx, 0u, 0u);
        if (tk <= 0 || ui_wait(tk, 1500u, &ret) != 0) {
            p9_why = P9_WHY_UITIMEOUT;
            back = p9_read_raw(row);
            p9_raws[row] = back;
            p9_idx[row] = p9_lookup(row, back);
            ev_put_wr(f->id, want, back, (u32)klass, 0u, 0, P9_WHY_UITIMEOUT, SG_MISS, SG_RB_NA);
            return 0;
        }
        /* ring filled in the UI task; p9_commit() writes the FILE after this return */
        return (int)ret;
    }
    return p9_commit_core(row, idx);
}

int p9_commit(int row, int idx)
{
    int rc = p9_commit_body(row, idx);
    p9_evt_save();                   /* navv19: persist once on EVERY return path (success/failure) */
    return rc;
}

/* ==============================================================================================
 * navv23 GUARD_MEASURE: page 9's per-row measurement
 * ==============================================================================================
 * Page 9 has 22 rows, 7 open, so 15 are CLOSED; 9 of those have a value table and are measured
 * (the six others -- no field, or a field with no value table -- are `mask=skip`).  The rule is
 * page 0's: first legal table value != the camera's current value, one guarded commit, then the
 * original value back through the same guarded path, one a:\\NAVGUARD.LOG line per row. */
static int p9_meas_row(int row, char *ln, int cap)
{
    const p9_field *f = &P9F[row];
    int n, k, pick = -1, oidx, gv, rest;
    u32 orig, back, gside;

    if (f->kind == P9K_NONE || !f->nsub || f->gate) {
        n = sg_mlog_put_s(ln, 0, cap, "p9 ");
        n = sg_mlog_put_x4(ln, n, cap, f->id);
        n = sg_mlog_put_s(ln, n, cap, " r=");
        n = sg_mlog_put_x4(ln, n, cap, (u32)row);
        n = sg_mlog_put_s(ln, n, cap, " mask=skip why=");
        n = sg_mlog_put_s(ln, n, cap, (f->kind == P9K_NONE) ? "no_field" : "no_value_table_or_gate");
        (void)sg_mlog_add(ln);
        sg_meas_note(1, SG_MISS, 1, 0u);
        return 1;
    }
    orig = p9_read_raw(row);
    oidx = p9_lookup(row, orig);
    for (k = 0; k < (int)f->nsub; k++) {
        u32 v = f->sub[k];
        if (f->kind == P9K_BIT) v &= 1u;
        if (v != (f->kind == P9K_BIT ? (orig & 1u) : orig)) { pick = k; break; }
    }
    n = sg_mlog_put_s(ln, 0, cap, "p9 ");
    n = sg_mlog_put_x4(ln, n, cap, f->id);
    n = sg_mlog_put_s(ln, n, cap, " r=");
    n = sg_mlog_put_x4(ln, n, cap, (u32)row);
    if (pick < 0) {
        n = sg_mlog_put_s(ln, n, cap, " mask=skip why=no_other_value");
        (void)sg_mlog_add(ln);
        sg_meas_note(1, SG_MISS, 1, 0u);
        return 1;
    }
    n = sg_mlog_put_s(ln, n, cap, " v=");
    n = sg_mlog_put_x4(ln, n, cap, (u32)f->sub[pick]);
    n = sg_mlog_put_s(ln, n, cap, " idx=");
    n = sg_mlog_put_d(ln, n, cap, (u32)pick);

    sg_measure_arm((int)WL_PAGE9, row);
    (void)p9_commit(row, pick);
    sg_measure_disarm();
    gv = p9_guard_v();
    gside = p9_guard_side();
    n = sg_mlog_put_s(ln, n, cap, " mask=");
    n = sg_mlog_put_s(ln, n, cap, (gv == SG_MISS) ? "none" : ((gv == SG_OK) ? "ok" : "no"));
    n = sg_mlog_put_s(ln, n, cap, " side=");
    n = sg_mlog_put_d(ln, n, cap, gside);
    n = sg_mlog_put_s(ln, n, cap, " rb=");
    n = sg_mlog_put_s(ln, n, cap, sg_rb_name(p9_guard_rb()));

    sg_measure_arm((int)WL_PAGE9, row);
    if (oidx >= 0) {
        (void)p9_commit(row, oidx);
    } else {
        p9_call(2u, row, f->id, (u16)(f->kind == P9K_BIT ? (orig & 1u) : (orig & 0xFFFFu)));
    }
    sg_measure_disarm();
    back = p9_read_raw(row);
    rest = (back == (f->kind == P9K_BIT ? (orig & 1u) : orig)) ? 1 : 0;
    n = sg_mlog_put_s(ln, n, cap, " rest=");
    n = sg_mlog_put_s(ln, n, cap, rest ? "ok" : "fail");
    {
        char at[P9_GDL];
        if (sg_text(at, (int)sizeof at) > 0) {
            n = sg_mlog_put_s(ln, n, cap, " at=");
            (void)sg_mlog_put_s(ln, n, cap, at);
        }
    }
    (void)sg_mlog_add(ln);
    sg_meas_note(0, gv, rest, gside);
    return 1;
}

int p9_meas_emit(int k)
{
    char ln[240];
    int r, n = 0;
    for (r = 0; r < P9_N; r++) {
        if (wl_open((int)WL_PAGE9, P9F[r].id)) continue;      /* only CLOSED rows */
        if (n++ != k) continue;
        return p9_meas_row(r, ln, (int)sizeof ln);
    }
    return 0;
}
