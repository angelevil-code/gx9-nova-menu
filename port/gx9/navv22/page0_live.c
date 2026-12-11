/* page0_live.c -- the camera's page 0, read live and committed through the firmware's own handler.
 *
 * WHAT THE TWO DIRECTIONS ARE, EXACTLY
 *   read   p_peek8/16/32 of P0F[row].addr (mirror + off, generated from out/page0-map/items.json),
 *          then a linear scan of the row's own sub value table.  For the six bitfields the "value"
 *          is ONE bit of a shared 32-bit word (`(word >> bit) & 1`): 0x18/0x17 share mirror+0x3904,
 *          0x7E/0x7C share mirror+0x3910.
 *   write  G_BLOCK{page=0, item=id, value=sub[idx], level=2, table=0x05EB08E0} -> p_call(0x04270043)
 *          -> read the SAME field back -> compare.  No direct field store exists in this file: the
 *          case bodies write the mirror field AND an eeprom copy, and only the firmware knows the
 *          second offset (items.json items[].writes[] lists 2-5 stores per row, most of them at
 *          offsets this payload never computed).  The six bitfields are therefore read-modify-written
 *          by the firmware's own `bfi` (0x0426E47C, 0x042290F2, ...), which is the only version of
 *          that arithmetic that cannot clobber the neighbouring bit.
 *
 * WHAT A FAILURE LOOKS LIKE ON SCREEN
 *   A commit that does not verify re-reads the field and shows THAT (mapped through the row's table,
 *   or "?" when even the real value is not in the table).  It never keeps showing the value we asked
 *   for -- "the menu says 1:1" must mean the camera says 1:1.
 *
 * ROW-3 READ-BACK FIX (reports/row3-fix-2026-12-09.md; firmware bytes, 2026-12-09; navv14)
 *   Three rows were reported as "written but changed back".  They were written; the read-back was
 *   pointed at a field the firmware DERIVES from the store (0x07 mirror+0x38F2, 0x36 mirror+0x390C
 *   bit19), or at a setter with a monotonic gate (0x1A: current >= requested only).  A fourth row
 *   (0x7C 4K PHOTO) has the same derived-field trap on mirror+0x3910 bit9; its store is
 *   eep+0x88 bit9.  This file now reads the store (eep+0x6A / eep+0x84 bit19 / eep+0x88 bit9 /
 *   mirror+0x3A87+eep+0x1FF), logs the derived field as `eff=` for information, and reports
 *   0x1A's designed no-op as why=monotonic instead of a failure.  L1A2STEP=1 (CFG) enables the
 *   two-step recipe for 0x1A.  The value tables are untouched: 0x08 is displayed AUTO, never added
 *   to the selectable codes.
 *
 * WHY G_BLOCK IS SAVED AND RESTORED
 *   G_BLOCK is the firmware's own "menu job" block: the camera writes page/item/value/level/table
 *   into it before its key handler calls 0x04270042.  navset (the M7 probe payload) proved a
 *   save/restore cycle leaves it byte-identical (44/44), and leaving OUR item/value behind could
 *   change what a later camera-side menu operation thinks is being edited.  So every call is wrapped
 *   in save-call-restore, and the restore is part of the same function, not a cleanup path.
 */
#include "page0_live.h"
#include "ui_queue.h"              /* navv12: UIQ=1 runs the commit in the camera UI task */
#include "eep_audit.h"             /* navv14 P0-1: the 664 B block around every firmware call  */
#include "whitelist.h"             /* navv18: the measured write whitelist (reports/...)       */

/* ---- state ------------------------------------------------------------------------------------ */
static int p0_real_on = 1;                 /* REAL=1 (the CFG default)                          */
static int p0_two_step_on;                 /* L1A2STEP=1 (CFG, default 0): ISO-limit two-step   */
static int p0_uiq_on;                      /* navv12 UIQ=1 (default 0: direct call)             */
static int p0_idx[P0_N];                   /* the display index of each row (-1 = "?")          */
static u32 p0_raws[P0_N];                  /* the raw field value read last                     */
static u32 p0_why;                         /* why code of the last commit                       */
static u32 p0_class;                       /* navv18: whitelist class of the last refusal       */
static u32 p0_side_n;                        /* navv18: side bytes of the last commit (0 = clean) */
static u32 p0_side_at;                      /* navv18: first address outside the row's own bytes  */
static u32 p0_rd, p0_map, p0_unk, p0_none; /* the last refresh's counts                         */
static u32 p0_wr, p0_wrok, p0_l1;          /* cumulative since entry()                           */
static char p0_hex[P0_N][32][7];           /* the raw-code strings (0x0000..0xFFFF), built lazily */

/* the event ring: one line each.  p0rd/p0wr/p0l1 are the three things a reader must be able to
 * grep; 16 lines is more than one flight needs (a refresh adds <= 5) and keeps .bss tiny.
 * navv18: 80 chars, because a refusal names its class and a sidebar rollback names side=/rb=. */
#define P0_EVN 16
#define P0_EVL 80
static char p0_ev[P0_EVN][P0_EVL];
static int p0_evn, p0_evw;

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
static u32 p0_read_raw(int row)
{
    const p0_field *f = &P0F[row];
    switch (f->kind) {
    case P0K_D8:  return (u32)p_peek8(f->addr);
    case P0K_D16: return (u32)p_peek16(f->addr);
    case P0K_BIT: return (p_peek32(f->addr) >> f->bit) & 1u;
    default:      return 0u;
    }
}

static int p0_lookup(int row, u32 raw)
{
    const p0_field *f = &P0F[row];
    int k;
    for (k = 0; k < (int)f->nsub; k++) {
        u32 v = f->sub[k];
        if (f->kind == P0K_BIT) v &= 1u;
        if (v == raw) return k;
    }
    return -1;
}

/* ---- the row-3 read-back (reports/row3-fix-2026-12-09.md) -------------------------------------
 * Read the field the case body STORES, not the mirror field the analysis first chased.  The three
 * special rows are identified by item id (a switch on three u16 constants, no table to keep in
 * sync); every other row keeps the generated P0F[] address and the old behaviour.
 *
 * The judgement always uses this store value.  The mirror value the old code watched is still read
 * (p0_read_eff) and LOGGED as `eff=` -- information, never a pass/fail condition. */
static u32 p0_read_store(int row)
{
    u16 id = P0F[row].id;
    if (id == 0x0007u) return (u32)p_peek8(P0_RB_EEP6A);
    if (id == 0x0036u) return (p_peek32(P0_RB_EEP84) >> 19) & 1u;
    if (id == 0x007Cu) return (p_peek32(P0_RB_EEP88) >> 9) & 1u;
    /* 0x1A: mirror+0x3A87 is the value the monotonic gate compares and the one the commit writes;
     * the eep copy is read separately by p0_commit() and must agree for a PASS. */
    return p0_read_raw(row);
}

static u32 p0_read_eff(int row)
{
    u16 id = P0F[row].id;
    if (id == 0x0007u) return (u32)p_peek8(P0_RB_EFF38F2);
    if (id == 0x0036u) return (p_peek32(P0_RB_EFF390C) >> 19) & 1u;
    if (id == 0x007Cu) return (p_peek32(P0_RB_EFF3910) >> 9) & 1u;
    return 0xFFFFFFFFu;             /* no separate effective field */
}

/* map a raw store value to a display index; 0x1A's 0x08 is a known state, not an unknown value */
static int p0_idx_of(int row, u32 raw)
{
    int k = p0_lookup(row, raw);
    if (k < 0 && P0F[row].id == 0x001Au && raw == 0x08u) return P0_IDX_AUTO;
    return k;
}

/* ---- the level-1 / level-2 call (the ONLY firmware call in this payload) ------------------------
 * The recipe is navset's, unchanged and in the same order (page, item, value, level, table): that is
 * the order the firmware's own key handler presents it, and navset's unicorn run of the REAL
 * dispatcher showed exactly this sequence moving mirror+0x48C 0x100 -> 0x200. */
static u8 p0_gb_save[P0_GSAVE];

static void p0_call(u32 level, u16 item, u16 value)
{
    u32 i;
    for (i = 0; i < P0_GSAVE; i++) p0_gb_save[i] = p_peek8(P0_GBLOCK + i);
    p_poke8 (P0_GBLOCK + 0x0u, (u8)P0_PAGEID);
    p_poke16(P0_GBLOCK + 0x2u, item);
    p_poke16(P0_GBLOCK + 0x4u, value);
    p_poke8 (P0_GBLOCK + 0xau, (u8)level);
    p_poke32(P0_GBLOCK + 0xcu, P0_ROW_TABLE);
    /* navv14 P0-1: the case body re-pumps the whole 664 B settings block, so ONE commit can change
     * OTHER items.  Snapshot before, diff after -- the audit is around the call itself, so it also
     * covers the level-1 path and the UI-task (UIQ=1) job. */
    ea_begin();
    (void)p_call(P0_FW_DISPATCH | 1u, 0u, 0u, 0u, 0u);
    (void)ea_end();
    for (i = 0; i < P0_GSAVE; i++) p_poke8(P0_GBLOCK + i, p0_gb_save[i]);
}

/* ---- the cross-row rescan (navv14 P0-1) -----------------------------------------------------
 * Re-read every row of this page after a commit, EXCEPT the row we just wrote, and count the rows
 * whose store value moved.  p0_commit() has already read the committed row back; this is about the
 * rows nobody asked for -- the ones the eep_fix re-pump silently changes.  The count is what the
 * card log's p0x= prints and what makes nav_confirm_edit() suggest a reboot. */
static u32 p0_xrows;

u32 p0_cross(void) { return p0_xrows; }

static void p0_rescan_except(int row)
{
    int r, n = 0;
    for (r = 0; r < P0_N; r++) {
        u32 raw;
        int idx;
        if (r == row || P0F[r].kind == P0K_NONE) continue;
        raw = p0_read_store(r);
        idx = p0_idx_of(r, raw);
        if (raw != p0_raws[r] || idx != p0_idx[r]) n++;
        p0_raws[r] = raw;
        p0_idx[r] = idx;
    }
    p0_xrows = (u32)n;
}

/* ---- the ring -------------------------------------------------------------------------------- */
static void ev_begin(char *d)
{
    if (p0_evn < P0_EVN) p0_evn++;
    d[0] = 0;
}

static void ev_put_rd(u32 id, u32 raw, int idx)
{
    char *d = p0_ev[p0_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P0_EVL, "p0rd id=");
    n = put_hex4(d, n, P0_EVL, id);
    n = put_s(d, n, P0_EVL, " v=");
    n = put_hex4(d, n, P0_EVL, raw);
    n = put_s(d, n, P0_EVL, " idx=");
    if (idx < 0) n = put_s(d, n, P0_EVL, "-");
    n = put_dec(d, n, P0_EVL, (u32)(idx < 0 ? -idx : idx));
    d[n] = 0;
    p0_evw = (p0_evw + 1) % P0_EVN;
}

static void ev_put_wr(u32 id, u32 want, u32 back, u32 eff, u32 second, u32 klass, u32 side,
                      int ok, u32 why)
{
    char *d = p0_ev[p0_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P0_EVL, "p0wr id=");
    n = put_hex4(d, n, P0_EVL, id);
    n = put_s(d, n, P0_EVL, " v=");
    n = put_hex4(d, n, P0_EVL, want);
    n = put_s(d, n, P0_EVL, " back=");
    n = put_hex4(d, n, P0_EVL, back);
    if (eff != 0xFFFFFFFFu) {              /* the derived mirror field: information, not a verdict */
        n = put_s(d, n, P0_EVL, " eff=");
        n = put_hex4(d, n, P0_EVL, eff);
    }
    if (second != 0xFFFFFFFFu) {          /* 0x1A: the eep copy, so both writes are in the log     */
        n = put_s(d, n, P0_EVL, " e2=");
        n = put_hex4(d, n, P0_EVL, second);
    }
    n = put_s(d, n, P0_EVL, " ok=");
    n = put_dec(d, n, P0_EVL, ok ? 1u : 0u);
    if (!ok) {
        n = put_s(d, n, P0_EVL, " why=");
        if (why == P0_WHY_GATE)  n = put_s(d, n, P0_EVL, "gate");
        else if (why == P0_WHY_BACK) n = put_s(d, n, P0_EVL, "back");
        else if (why == P0_WHY_UITIMEOUT) n = put_s(d, n, P0_EVL, "uitimeout");
        else if (why == P0_WHY_MONOTONIC) n = put_s(d, n, P0_EVL, "monotonic");
        else if (why == P0_WHY_NOTWL) {
            /* navv18: refused by the whitelist gate -- no G_BLOCK store, no p_call. */
            n = put_s(d, n, P0_EVL, "notwhitelisted class=");
            n = put_s(d, n, P0_EVL, wl_class_name((int)klass));
        } else if (why == P0_WHY_SIDEBAR) {
            /* navv18: a whitelisted call moved a byte it does not own; the value was rolled
             * back with one more level-2 call (best effort). */
            n = put_s(d, n, P0_EVL, "sidebar side=");
            n = put_dec(d, n, P0_EVL, side);
            n = put_s(d, n, P0_EVL, " rb=1 at=");
            n = put_hex8(d, n, P0_EVL, p0_side_at);
        } else n = put_s(d, n, P0_EVL, "range");
    } else {
        /* navv18: every successful whitelisted commit states the side-byte count, so "0" is a
         * claim a reader can grep rather than an absence of evidence. */
        n = put_s(d, n, P0_EVL, " side=");
        n = put_dec(d, n, P0_EVL, side);
    }
    d[n] = 0;
    p0_evw = (p0_evw + 1) % P0_EVN;
}

static void ev_put_l1(u32 id)
{
    char *d = p0_ev[p0_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P0_EVL, "p0l1 id=");
    n = put_hex4(d, n, P0_EVL, id);
    n = put_s(d, n, P0_EVL, " lv=1 rel=1 unver=1");
    d[n] = 0;
    p0_evw = (p0_evw + 1) % P0_EVN;
}

static void ev_put_sum(void)
{
    char *d = p0_ev[p0_evw];
    int n;
    ev_begin(d);
    n = put_s(d, 0, P0_EVL, "p0rd n=");
    n = put_dec(d, n, P0_EVL, p0_rd);
    n = put_s(d, n, P0_EVL, " map=");
    n = put_dec(d, n, P0_EVL, p0_map);
    n = put_s(d, n, P0_EVL, " unk=");
    n = put_dec(d, n, P0_EVL, p0_unk);
    n = put_s(d, n, P0_EVL, " none=");
    n = put_dec(d, n, P0_EVL, p0_none);
    d[n] = 0;
    p0_evw = (p0_evw + 1) % P0_EVN;
}

/* ---- public ---------------------------------------------------------------------------------- */
void p0_set_real(int on) { p0_real_on = on ? 1 : 0; }
int  p0_real(void) { return p0_real_on; }

void p0_set_two_step(int on) { p0_two_step_on = on ? 1 : 0; }
int  p0_two_step(void) { return p0_two_step_on; }

void p0_log_reset(void)
{
    p0_evn = 0;
    p0_evw = 0;
    p0_ev[0][0] = 0;
}

int p0_log_text(char *dst, int cap)
{
    int n = 0, i, k;
    if (!p0_evn) { if (cap > 0) dst[0] = 0; return 0; }
    for (i = 0; i < p0_evn; i++) {
        k = (p0_evw - p0_evn + i + P0_EVN * 2) % P0_EVN;
        n = put_s(dst, n, cap, "\n");
        n = put_s(dst, n, cap, p0_ev[k]);
    }
    return n;
}

void p0_evt_save(void)
{
    char buf[P0_EVN * P0_EVL + 8];
    int n = p0_log_text(buf, (int)sizeof buf);
    if (n <= 0) return;
    (void)p_file_write("a:\\NAVW10.LOG", buf, (u32)n);   /* fail-closed: a write error is swallowed */
}

u32 p0_stat_rd(void)   { return p0_rd; }
u32 p0_stat_map(void)  { return p0_map; }
u32 p0_stat_unk(void)  { return p0_unk; }
u32 p0_stat_none(void) { return p0_none; }
u32 p0_stat_wr(void)   { return p0_wr; }
u32 p0_stat_wrok(void) { return p0_wrok; }
u32 p0_stat_l1(void)   { return p0_l1; }
u32 p0_last_why(void)  { return p0_why; }
u32 p0_last_class(void){ return p0_class; }
u32 p0_side(void)      { return p0_side_n; }
int p0_index(int row)  { return (row >= 0 && row < P0_N) ? p0_idx[row] : -1; }
u32 p0_raw(int row)    { return (row >= 0 && row < P0_N) ? p0_raws[row] : 0u; }
int *p0_slot(int row)  { return (row >= 0 && row < P0_N) ? &p0_idx[row] : 0; }

/* navv18: the menu's " *" predicate.  A row WITHOUT a value case (GATE/NONE) keeps the old
 * level-1 behaviour and is not marked here; a row WITH a value case that is not whitelisted is
 * marked, because SET->confirm on it now refuses without a call. */
int p0_row_value_locked(int row)
{
    if (!p0_real_on || row < 0 || row >= P0_N) return 0;
    if (P0_CAT(row) != P0_CAT_REAL) return 0;
    return wl_open((int)WL_PAGE0, P0F[row].id) ? 0 : 1;
}

int p0_choices(int row)
{
    if (row < 0 || row >= P0_N) return 0;
    if (P0F[row].kind == P0K_NONE) return 0;
    return (int)P0F[row].nsub;
}

/* A display list entry: the GX80 label when the generator could prove the sequences match, else the
 * raw code the camera holds.  The code spelling is "0xNNNN" (four digits: the values are u16). */
const char *p0_choice(int row, int k)
{
    const p0_field *f;
    if (row < 0 || row >= P0_N) return 0;
    f = &P0F[row];
    if (k < 0 || k >= (int)f->nsub) return 0;
    if (f->nm) return f->nm[k];
    {
        char *d = p0_hex[row][k < 32 ? k : 31];
        int n;
        n = put_s(d, 0, 7, "0x");
        (void)put_hex4(d, n, 7, f->sub[k]);
        return d;
    }
}

void p0_refresh(void)
{
    int r;
    if (!p0_real_on) return;
    p0_rd = p0_map = p0_unk = p0_none = 0;
    for (r = 0; r < P0_N; r++) {
        const p0_field *f = &P0F[r];
        u32 raw;
        int idx;
        if (f->kind == P0K_NONE) {       /* no field: nothing is read, nothing is claimed */
            p0_idx[r] = -1;
            p0_raws[r] = 0;
            p0_none++;
            continue;
        }
        raw = p0_read_store(r);          /* row 3: the STORE field, not the derived mirror one  */
        p0_raws[r] = raw;
        idx = p0_idx_of(r, raw);
        p0_idx[r] = idx;
        p0_rd++;
        if (idx == P0_IDX_AUTO) {
            p0_map++;                    /* 0x1A = 0x08 is "AUTO": a known state, drawn as such */
        } else if (idx < 0) {
            p0_unk++;
            if (p0_unk <= 4) ev_put_rd(f->id, raw, idx);   /* the rows a reader must see */
        } else {
            p0_map++;
        }
    }
    ev_put_sum();
}

/* the row the operator is looking at: one p0rd line, pushed by the interaction layer */
void p0_note_row(int row)
{
    if (!p0_real_on || row < 0 || row >= P0_N) return;
    if (P0F[row].kind == P0K_NONE) return;
    ev_put_rd(P0F[row].id, p0_raws[row], p0_idx[row]);
}

int p0_needs_native(int row)
{
    if (row < 0 || row >= P0_N) return 0;
    return (P0_CAT(row) != P0_CAT_REAL) ? 1 : 0;
}

int p0_open(int row)
{
    if (!p0_real_on || row < 0 || row >= P0_N) return 0;
    if (!p0_needs_native(row)) return 0;
    p0_call(1u, P0F[row].id, 0u);          /* level 1 = the firmware's open handler 0x0426F412 */
    p0_l1++;
    ev_put_l1(P0F[row].id);
    p0_evt_save();
    return 1;
}

/* ---- navv18: the own-byte audit around a whitelisted commit -----------------------------------
 * navv14's ea_count() counts EVERY changed byte of the two 664 B blocks (eep_fix + its mirror).
 * A whitelist row may change only its own field and that field's eep copy, so
 *
 *     side = ea_count() - (own bytes that really changed)
 *
 * with "own" being the field's byte range in BOTH copies (1/2/4 bytes; the report's own set).
 * A bitfield additionally must move ONLY its own bit: a sibling bit of the same 32-bit word is a
 * side write even though the changed byte lies in "our" range.
 *
 * The whitelist was measured with the real dispatcher: on those 13 rows side is 0 (the report's
 * CLEAN + restore).  This code re-checks it on EVERY commit, on the real camera, so a firmware
 * that behaves differently from the dump cannot silently damage another setting. */
#define P0_EA_MIR  0x0613B518u
#define P0_EA_BASE 0x03EAF000u

static u32 p0_eep_addr(u32 addr) { return P0_EA_BASE + (addr - P0_EA_MIR); }

/* read the row's own field in both copies; returns its byte width */
static u32 p0_own_read(int row, u32 *m, u32 *e)
{
    const p0_field *f = &P0F[row];
    u32 ea = p0_eep_addr(f->addr);
    switch (f->kind) {
    case P0K_D8:  *m = (u32)p_peek8(f->addr);  *e = (u32)p_peek8(ea);  return 1u;
    case P0K_D16: *m = (u32)p_peek16(f->addr); *e = (u32)p_peek16(ea); return 2u;
    default:      *m = p_peek32(f->addr);      *e = p_peek32(ea);      return 4u;
    }
}

static u32 p0_diff_bytes(u32 a, u32 b, u32 n)
{
    u32 i, k = 0u;
    for (i = 0u; i < n; i++) if (((a >> (i * 8u)) & 0xFFu) != ((b >> (i * 8u)) & 0xFFu)) k++;
    return k;
}

/* navv12: the dispatcher call + read-back, with NO file IO.  It only fills the RAM ring; p0_commit()
 * writes a:\NAVW10.LOG after the (optional) UI-task wait.  A job must not touch the card, and
 * navv19 keeps that property: this function contains no p_file_write and no p0_evt_save call. */
static int p0_commit_core(int row, int idx)
{
    const p0_field *f = &P0F[row];
    u32 want = f->sub[idx], back, eff, second;
    u32 m0 = 0u, e0 = 0u, m1 = 0u, e1 = 0u, own_n, own_changed, total, side = 0u;
    u32 orig;
    int ok;
    int klass = wl_class((int)WL_PAGE0, f->id);
    if (klass != WL_OK) return 0;     /* unreachable: p0_commit() gates before any call/job */
    eff = 0xFFFFFFFFu;                /* "no separate effective field" (the log then omits eff=) */
    second = 0xFFFFFFFFu;             /* "no second store"                                      */
    /* navv18: the value to put back if the call turns out to have a side write.  Read through the
     * same store field the read-back uses, so rollback and verification speak one language. */
    orig = p0_read_store(row);
    own_n = p0_own_read(row, &m0, &e0);

    if (f->id == 0x001Au) {
        /* 0x1A ISO LIMIT: the setter is a MONOTONIC GATE, not a plain store.  Firmware:
         *   0x0401FB9C ldrb r1,[mirror+0x3A87] ; r1 = current
         *   0x0401FB9E cmp  r1,r4               ; r4 = requested
         *   0x0401FBA0 blo  #0x401FBAC          ; current <  requested -> NO STORE (by design)
         *   0x0401FBA8 b.w  #0x40268F6          ; current >= requested -> store both copies
         * A factory card holds 0x08 ("AUTO"), which is numerically below every legal code, so a
         * one-shot commit of 0x0B/0x0E/... is a designed no-op.  Say WHY instead of "Not applied".
         * L1A2STEP=1 first writes the always-legal 0x2B into mirror+0x3A87 (the start of the
         * report's recipe), which makes current >= requested true, then submits. */
        u32 cur = (u32)p_peek8(P0_RB_1A_MIR);
        if (!p0_two_step_on && cur < want) {
            p0_raws[row] = cur;
            p0_idx[row] = p0_idx_of(row, cur);
            p0_why = P0_WHY_MONOTONIC;
            ev_put_wr(f->id, want, cur, 0xFFFFFFFFu, (u32)p_peek8(P0_RB_1A_EEP),
                      (u32)klass, 0u, 0, P0_WHY_MONOTONIC);
            return 0;
        }
        if (p0_two_step_on) {
            /* ONE byte.  0x0613B717 is odd and its neighbour mirror+0x3A88 (= eep+0x200, the ISO
             * item) must not be cleared -- a literal p_poke16() here would write two bytes.  The
             * recipe's 0x2B is a byte value, so the byte store is the exact operation. */
            p_poke8(P0_RB_1A_MIR, (u8)P0_1A_UNLOCK);
        }
        p0_call(2u, f->id, (u16)want);
        back = (u32)p_peek8(P0_RB_1A_MIR);
        second = (u32)p_peek8(P0_RB_1A_EEP);
        ok = (back == want && second == want);   /* BOTH copies must hold the value */
    } else {
        p0_call(2u, f->id, (u16)want);   /* level 2 = the firmware's commit handler 0x0426E066 */
        back = p0_read_store(row);       /* row 3: the store byte/bit, not the derived mirror */
        eff = p0_read_eff(row);          /* row 3: the derived mirror field, logged only       */
        ok = ((f->kind == P0K_BIT ? (back & 1u) : back) ==
              (f->kind == P0K_BIT ? (want & 1u) : want));
    }
    /* navv18: the side-write regression.  Run BEFORE the verdict: even a commit that read back
     * correctly is not allowed to keep a byte it does not own. */
    total = ea_count();
    (void)p0_own_read(row, &m1, &e1);
    own_changed = p0_diff_bytes(m0, m1, own_n) + p0_diff_bytes(e0, e1, own_n);
    side = (total > own_changed) ? total - own_changed : 0u;
    if (f->kind == P0K_BIT) {
        if ((m0 ^ m1) & ~(1u << f->bit)) side++;     /* a sibling bit of our own word         */
        if ((e0 ^ e1) & ~(1u << f->bit)) side++;     /* ... in the eep copy too              */
    }
    p0_side_n = side;
    p0_side_at = 0xFFFFFFFFu;
    if (side) {
        /* navv18: double safety.  The report says these rows are CLEAN; if the real camera
         * disagrees, put the ORIGINAL value back with ONE more level-2 call (best effort -- the
         * firmware may do whatever it does) and say so.  The row is left showing the read-back,
         * never the value the operator asked for. */
        p0_side_at = ea_first_outside(f->addr, f->addr + own_n,
                                      p0_eep_addr(f->addr), p0_eep_addr(f->addr) + own_n);
        (void)p0_call(2u, f->id, (u16)orig);
        back = p0_read_store(row);
        p0_rescan_except(row);
        p0_raws[row] = back;
        p0_idx[row] = p0_idx_of(row, back);
        p0_why = P0_WHY_SIDEBAR;
        ev_put_wr(f->id, want, back, eff, second, (u32)klass, side, 0, P0_WHY_SIDEBAR);
        return 0;
    }

    p0_rescan_except(row);           /* navv14 P0-1: did the call move OTHER rows? */
    p0_raws[row] = back;
    if (ok) {
        p0_idx[row] = idx;
        p0_wrok++;
        ev_put_wr(f->id, want, back, eff, second, (u32)klass, side, 1, P0_WHY_NONE);
        return 1;
    }
    /* The camera did not take the value (or took a different one).  Show what it really holds. */
    p0_why = P0_WHY_BACK;
    p0_idx[row] = p0_idx_of(row, back);
    ev_put_wr(f->id, want, back, eff, second, (u32)klass, side, 0, P0_WHY_BACK);
    return 0;
}

/* the job the camera UI task runs (UIQ=1): p_call(fn, a0..a3) reaches this with row/idx */
static int p0_job(u32 row, u32 idx, u32 a2, u32 a3)
{
    (void)a2; (void)a3;
    return p0_commit_core((int)row, (int)idx);
}

void p0_set_uiq(int on) { p0_uiq_on = on ? 1 : 0; }
int  p0_uiq(void) { return p0_uiq_on; }

/* navv19: p0_commit() is a single-exit wrapper.  Whatever the body returned -- success, a
 * whitelist refusal, a monotonic no-op, a side-write rollback, a read-back mismatch, a range/gate
 * error, or a UI-task timeout -- the ring is persisted on the card BEFORE the caller sees the
 * result.  That is why a commit now always leaves a NAVW10.LOG line the moment it happens.
 *
 * The single p0_evt_save() call is deliberately OUTSIDE p0_commit_core(): the core also runs as a
 * job in the camera's UI task, and a job must never touch the card (navv12's rule). */
static int p0_commit_body(int row, int idx)
{
    const p0_field *f;
    u32 want, back;
    int tk, klass;
    u32 ret = 0;
    p0_why = P0_WHY_NONE;
    p0_side_n = 0u;
    p0_class = (u32)WL_OK;
    if (!p0_real_on || row < 0 || row >= P0_N) { p0_why = P0_WHY_RANGE; return 0; }
    f = &P0F[row];
    if (f->kind == P0K_NONE || f->gate || !f->nsub) {
        p0_why = P0_WHY_GATE;         /* the gate would silently drop the call: do not issue it */
        return 0;
    }
    if (idx < 0 || idx >= (int)f->nsub) { p0_why = P0_WHY_RANGE; return 0; }
    want = f->sub[idx];
    /* navv18: THE WRITE WHITELIST.  Only the rows measured CLEAN (own field + eep copy, restored
     * by writing the original value back) may reach the dispatcher.  Everything else -- the three
     * measured SIDEBAR rows, page 9's waitbench rows, 0x0007's unproven encoding and the 13
     * page-0 rows that were never certified -- is refused HERE, before any G_BLOCK store, before
     * ea_begin(), before ui_call(): the log's p0wr line is the only trace and a reader can prove
     * "0 calls" from it.  sub==0 rows never reach p0_commit (the caller opens the camera's own
     * screen at level 1), so their behaviour is unchanged. */
    klass = wl_class((int)WL_PAGE0, f->id);
    if (klass != WL_OK) {
        p0_wr++;                      /* an attempted commit, refused by policy               */
        p0_why = P0_WHY_NOTWL;
        p0_class = (u32)klass;
        p0_xrows = 0u;                /* nothing moved: the caller must not say "reboot"      */
        back = p0_read_store(row);    /* read-only; the row keeps showing the camera's value  */
        p0_raws[row] = back;
        p0_idx[row] = p0_idx_of(row, back);
        ev_put_wr(f->id, want, back, 0xFFFFFFFFu, 0xFFFFFFFFu, (u32)klass, 0u, 0,
                  P0_WHY_NOTWL);
        return 0;
    }
    p0_wr++;
    if (p0_uiq_on) {
        /* navv12 UIQ=1: the camera's own UI task runs the commit (upstream nm_set's shape).  The
         * wait is bounded by 1500 ms; a timeout is a FAILED commit (ok=0 why=uitimeout), never a
         * silent success.  If the job runs after the timeout it still writes G_BLOCK and calls the
         * dispatcher -- the caller has already shown the camera's re-read value, so the screen
         * never claims the write happened. */
        tk = ui_call(((u32)(void *)p0_job) | 1u, (u32)row, (u32)idx, 0u, 0u);
        if (tk <= 0 || ui_wait(tk, 1500u, &ret) != 0) {
            p0_why = P0_WHY_UITIMEOUT;
            back = p0_read_raw(row);
            p0_raws[row] = back;
            p0_idx[row] = p0_idx_of(row, back);
            /* navv14 row-3 port: ev_put_wr() grew eff=/e2=; a timed-out wait has neither (the
             * commit never ran), so the line stays exactly navv13's: back= raw, ok=0 why=uitimeout. */
            ev_put_wr(f->id, want, back, 0xFFFFFFFFu, 0xFFFFFFFFu, (u32)klass, 0u, 0,
                      P0_WHY_UITIMEOUT);
            return 0;
        }
        /* the ring was filled in the UI task; p0_commit() writes the FILE after this return */
        return (int)ret;
    }
    return p0_commit_core(row, idx);
}

int p0_commit(int row, int idx)
{
    int rc = p0_commit_body(row, idx);
    p0_evt_save();                   /* navv19: persist once on EVERY return path (success/failure) */
    return rc;
}
