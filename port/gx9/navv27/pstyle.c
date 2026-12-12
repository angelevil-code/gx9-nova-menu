/* pstyle.c -- navv27: the Photo Style write + publish + read-back + rollback path.
 * See pstyle.h for the address evidence and the UNPROVEN publisher note.
 *
 * The module is deliberately small and self-contained: two volatile byte stores, one opt-in
 * firmware call, a compare loop over the two 664 B blocks and one 32 B counter region, and one
 * 8-byte card file so the original survives a reboot.
 */
#include "pstyle.h"

/* the measured 13 codes of 0x0401DC60; PSTYLE_STYLE is an index into this table */
static const u8 ps_codes[13] = {
    0x0B, 0x10, 0x11, 0x12, 0x27, 0x34, 0x44, 0x49, 0x4A, 0x4B, 0x52, 0x56, 0x64
};
#define PS_CODES 13u
#define PS_VAR_MAX 3u

typedef struct {
    u32 set_req, rest_req, pub_req;
    u32 style_idx, var_req;
    u32 real, guard;
    u32 on, rest_on;
    u32 why;
    u32 ran, done, ok;
    u32 pub_called, pub_pre;
    u32 sync;               /* 0 skip/defer, 1 ok, 2 FAIL */
    u32 mask_bad;
    u32 diag;               /* 1=EEP diff, 2=RAM diff, 4=CTR diff (test/diagnosis only) */
    u32 rb;                 /* 0 not attempted, 1 ok, 2 fail */
    u32 restored;
    u32 wrote;              /* the two bytes were actually stored                            */
    u32 kept;               /* the write is in place and inside the mask (defer included)    */
    u32 orig_known;
    u32 have_ram_orig;
    u8  orig_style, orig_var;
    u8  req_style, req_var;
    u8  was_style, was_var;
    u8  eep[PS_BLOCK_LEN];
    u8  ram[PS_BLOCK_LEN];  /* the RAM copy BEFORE our write (pub=0 mask) */
    u8  ctr[PS_CTR_LEN];
} ps_t;

static ps_t ps;
static char ps_line_buf[360];
static char ps_log[640];
static u32  ps_log_len;
static u32  ps_log_rc;

/* ---- tiny formatting (no libc in this payload) ---------------------------------------------- */
static int ps_s(char *d, int n, int cap, const char *s)
{
    while (*s && n < cap - 1) d[n++] = *s++;
    return n;
}
static int ps_d(char *d, int n, int cap, u32 v)
{
    char t[10];
    int k = 0;
    if (v == 0u) t[k++] = '0';
    while (v && k < 10) { t[k++] = (char)('0' + (v % 10u)); v /= 10u; }
    while (k > 0 && n < cap - 1) d[n++] = t[--k];
    return n;
}
static int ps_h2(char *d, int n, int cap, u32 v)
{
    static const char hx[] = "0123456789abcdef";
    if (n < cap - 1) d[n++] = '0';
    if (n < cap - 1) d[n++] = 'x';
    if (n < cap - 1) d[n++] = hx[(v >> 4) & 0xFu];
    if (n < cap - 1) d[n++] = hx[v & 0xFu];
    return n;
}

u32 pst_style_count(void) { return PS_CODES; }
u32 pst_style_code(u32 idx) { return (idx < PS_CODES) ? (u32)ps_codes[idx] : 0xFFFFFFFFu; }

/* ---- the three sites -------------------------------------------------------------------------- */
static u32 ps_rd_eep(void)  { return (u32)p_peek8(PS_EEP_STYLE) | ((u32)p_peek8(PS_EEP_VAR) << 8); }
static u32 ps_rd_ram(void)  { return (u32)p_peek8(PS_RAM_STYLE) | ((u32)p_peek8(PS_RAM_VAR) << 8); }
static u32 ps_rd_mir(void)  { return (u32)p_peek8(PS_MIR_STYLE) | ((u32)p_peek8(PS_MIR_VAR) << 8); }
static u32 ps_pair(u8 a, u8 b) { return (u32)a | ((u32)b << 8); }

static int ps_pub_pre(void)
{
    return p_peek32(PS_PUB_ADDR) == PS_PUB_PRE0 && p_peek32(PS_PUB_ADDR + 4u) == PS_PUB_PRE1;
}

static void ps_call_pub(void)
{
    /* the hook is a normal Thumb function: r0=sp/r1=0 is its own prologue, no arguments */
    ((void (*)(void))(PS_PUB_ADDR | 1u))();
    ps.pub_called = 1u;
}

/* ---- the original pair, on the card, across a power cycle ------------------------------------- */
static void ps_orig_save(void)
{
    u8 rec[8];
    rec[0] = 'P'; rec[1] = 'S'; rec[2] = '2'; rec[3] = '7';
    rec[4] = ps.orig_style; rec[5] = ps.orig_var;
    rec[6] = (u8)(~ps.orig_style); rec[7] = (u8)(~ps.orig_var);
    (void)p_file_write(PS_ORIG_PATH, rec, (u32)sizeof rec);
}

static int ps_orig_load(void)
{
    u8 rec[8];
    int n = p_file_read(PS_ORIG_PATH, rec, (u32)sizeof rec);
    if (n != (int)sizeof rec) return 0;
    if (rec[0] != 'P' || rec[1] != 'S' || rec[2] != '2' || rec[3] != '7') return 0;
    if ((u8)(~rec[4]) != rec[6] || (u8)(~rec[5]) != rec[7]) return 0;
    ps.orig_style = rec[4];
    ps.orig_var = rec[5];
    ps.orig_known = 1u;
    return 1;
}

/* ---- lifecycle -------------------------------------------------------------------------------- */
void pst_init(u32 set, u32 restore, u32 pub, u32 style, u32 var, u32 real, u32 guard)
{
    ps.set_req = set ? 1u : 0u;
    ps.rest_req = restore ? 1u : 0u;
    ps.pub_req = pub ? 1u : 0u;
    ps.style_idx = style;
    ps.var_req = var;
    ps.real = real ? 1u : 0u;
    ps.guard = guard ? 1u : 0u;
    ps.on = (ps.set_req && ps.real && ps.guard) ? 1u : 0u;
    ps.rest_on = (ps.real && ps.guard) ? 1u : 0u;   /* menu restore also needs the gates */
    ps.why = PS_WHY_NONE;
    ps.ran = ps.done = ps.ok = 0u;
    ps.pub_called = ps.pub_pre = 0u;
    ps.sync = 0u;
    ps.mask_bad = 0u;
    ps.diag = 0u;
    ps.wrote = 0u;
    ps.kept = 0u;
    ps.rb = 0u;
    ps.restored = 0u;
    ps.orig_known = 0u;
    ps.have_ram_orig = 0u;
    ps.was_style = ps.was_var = 0u;
    ps_log_len = 0u;
    ps_log_rc = 0u;
    ps_log[0] = 0;
    ps_line_buf[0] = 0;
    /* PSTYLE_SET=0 and PSTYLE_RESTORE=0: do not even READ the block.  A navv27 flight that never
     * asked for the Photo Style control makes the same firmware accesses as navv26. */
    ps.orig_style = 0u;
    ps.orig_var = 0u;
    if (ps.set_req || ps.rest_req) {
        ps.orig_style = p_peek8(PS_EEP_STYLE);
        ps.orig_var = p_peek8(PS_EEP_VAR);
    }
    ps.req_style = ps.orig_style;
    ps.req_var = ps.orig_var;
    if (style < PS_CODES) ps.req_style = ps_codes[style];
    ps.req_var = (u8)(var & 0xFFu);
    if (ps.set_req) {
        if (!ps.real) ps.why = PS_WHY_REAL;
        else if (!ps.guard) ps.why = PS_WHY_GUARD;
        else if (style >= PS_CODES) ps.why = PS_WHY_STYLE;
        else if (var > PS_VAR_MAX) ps.why = PS_WHY_VAR;
    } else if (ps.rest_req) {
        if (!ps.real) ps.why = PS_WHY_REAL;
        else if (!ps.guard) ps.why = PS_WHY_GUARD;
    }
}

int pst_on(void) { return (int)ps.on; }
int pst_restore_on(void) { return (int)ps.rest_on; }
int pst_rest_ran(void) { return (int)ps.restored; }
int pst_done(void) { return (int)ps.done; }
int pst_ran(void) { return (int)ps.ran; }
u32 pst_ok(void) { return ps.ok; }
u32 pst_why(void) { return ps.why; }
u32 pst_pub(void) { return ps.pub_called; }
u32 pst_sync_code(void) { return ps.sync; }
u32 pst_log_bytes(void) { return ps_log_rc; }

/* ---- the mask --------------------------------------------------------------------------------- */
/* expected EEP bytes: the snapshot with +2/+3 replaced by the request; nothing else may move.
 * expected RAM bytes (publisher called): exactly the EEP block -- the publisher's first action is
 * memcpy(RAM, EEP, 0x664).  Without the call the RAM block must not have moved at all. */
static int ps_mask_bad_now(u32 published)
{
    u32 i;
    ps.diag = 0u;
    for (i = 0; i < PS_BLOCK_LEN; i++) {
        u8 want = ps.eep[i];
        if (i == 2u) want = ps.req_style;
        if (i == 3u) want = ps.req_var;
        if (p_peek8(PS_EEP_BASE + i) != want) { ps.diag |= 1u; return 1; }
    }
    for (i = 0; i < PS_BLOCK_LEN; i++) {
        u8 want;
        if (published) {
            want = ps.eep[i];
            if (i == 2u) want = ps.req_style;
            if (i == 3u) want = ps.req_var;
        } else {
            want = ps.ram[i];        /* no publish: the RAM copy must not have moved at all */
        }
        if (p_peek8(PS_RAM_BASE + i) != want) { ps.diag |= 2u; return 1; }
    }
    for (i = 0; i < PS_CTR_LEN; i++)
        if (p_peek8(PS_CTR_BASE + i) != ps.ctr[i]) { ps.diag |= 4u; return 1; }
    return 0;
}

static void ps_snap(void)
{
    u32 i;
    for (i = 0; i < PS_BLOCK_LEN; i++) ps.eep[i] = p_peek8(PS_EEP_BASE + i);
    for (i = 0; i < PS_BLOCK_LEN; i++) ps.ram[i] = p_peek8(PS_RAM_BASE + i);
    for (i = 0; i < PS_CTR_LEN; i++) ps.ctr[i] = p_peek8(PS_CTR_BASE + i);
}

/* put OUR two bytes back.  If the publisher was used once, use it again so the RAM/effective copies
 * follow; a failed publish leaves the effective copy as it was and is reported (rb=fail). */
static void ps_rollback(void)
{
    u32 e, r, m;
    p_poke8(PS_EEP_STYLE, ps.eep[2]);
    p_poke8(PS_EEP_VAR, ps.eep[3]);
    if (ps.pub_called && ps_pub_pre()) ps_call_pub();
    e = ps_rd_eep(); r = ps_rd_ram(); m = ps_rd_mir();
    ps.rb = (e == ps_pair(ps.eep[2], ps.eep[3]) &&
             r == ps_pair(ps.eep[2], ps.eep[3]) &&
             m == ps_pair(ps.eep[2], ps.eep[3])) ? 1u : 2u;
}

/* ---- the log ---------------------------------------------------------------------------------- */
static void ps_build_line(const char *what, u32 why)
{
    int n = 0;
    int cap = (int)sizeof ps_line_buf;
    n = ps_s(ps_line_buf, n, cap, what);
    n = ps_s(ps_line_buf, n, cap, "=");
    n = ps_h2(ps_line_buf, n, cap, ps.req_style);
    n = ps_s(ps_line_buf, n, cap, "/");
    n = ps_h2(ps_line_buf, n, cap, ps.req_var);
    n = ps_s(ps_line_buf, n, cap, " orig=");
    n = ps_h2(ps_line_buf, n, cap, ps.orig_style);
    n = ps_s(ps_line_buf, n, cap, "/");
    n = ps_h2(ps_line_buf, n, cap, ps.orig_var);
    n = ps_s(ps_line_buf, n, cap, " pub=");
    n = ps_d(ps_line_buf, n, cap, ps.pub_called ? 1u : 0u);
    n = ps_s(ps_line_buf, n, cap, " sync=eep:mir:eff=");
    if (ps.sync == 1u) n = ps_s(ps_line_buf, n, cap, "ok");
    else if (ps.sync == 2u) n = ps_s(ps_line_buf, n, cap, "FAIL");
    else n = ps_s(ps_line_buf, n, cap, ps.pub_called ? "skip" : "defer");
    n = ps_s(ps_line_buf, n, cap, " sty=");
    n = ps_d(ps_line_buf, n, cap, ps.style_idx);
    n = ps_s(ps_line_buf, n, cap, " var=");
    n = ps_d(ps_line_buf, n, cap, ps.var_req);
    n = ps_s(ps_line_buf, n, cap, " mask=");
    n = ps_s(ps_line_buf, n, cap, ps.mask_bad ? "bad" : "ok");
    n = ps_s(ps_line_buf, n, cap, " dg=");
    n = ps_d(ps_line_buf, n, cap, ps.diag);
    n = ps_s(ps_line_buf, n, cap, " rb=");
    n = ps_s(ps_line_buf, n, cap, ps.rb == 1u ? "ok" : (ps.rb == 2u ? "fail" : "-"));
    n = ps_s(ps_line_buf, n, cap, " eep=");
    n = ps_h2(ps_line_buf, n, cap, ps_rd_eep() & 0xFFu);
    n = ps_s(ps_line_buf, n, cap, " mir=");
    n = ps_h2(ps_line_buf, n, cap, ps_rd_ram() & 0xFFu);
    n = ps_s(ps_line_buf, n, cap, " eff=");
    n = ps_h2(ps_line_buf, n, cap, ps_rd_mir() & 0xFFu);
    if (why != PS_WHY_NONE) {
        n = ps_s(ps_line_buf, n, cap, " why=");
        if (why == PS_WHY_SWITCH) n = ps_s(ps_line_buf, n, cap, "switch");
        else if (why == PS_WHY_REAL) n = ps_s(ps_line_buf, n, cap, "real");
        else if (why == PS_WHY_GUARD) n = ps_s(ps_line_buf, n, cap, "guard");
        else if (why == PS_WHY_STYLE) n = ps_s(ps_line_buf, n, cap, "style");
        else if (why == PS_WHY_VAR) n = ps_s(ps_line_buf, n, cap, "var");
        else if (why == PS_WHY_PRE) n = ps_s(ps_line_buf, n, cap, "pubpre");
        else if (why == PS_WHY_ORIG) n = ps_s(ps_line_buf, n, cap, "no-orig");
        else n = ps_d(ps_line_buf, n, cap, why);
    }
    if (n < cap) ps_line_buf[n] = 0;
    ps_log_len = (u32)ps_s(ps_log, 0, (int)sizeof ps_log, what);
    ps_log_len = (u32)ps_s(ps_log, (int)ps_log_len, (int)sizeof ps_log, " ");
    ps_log_len = (u32)ps_s(ps_log, (int)ps_log_len, (int)sizeof ps_log, ps_line_buf);
    ps_log_len = (u32)ps_s(ps_log, (int)ps_log_len, (int)sizeof ps_log, "\n");
}

const char *pst_line(void) { return ps_line_buf; }

u32 pst_log_write(void)
{
    int rc;
    if (!ps.set_req && !ps.rest_req) return 0u;
    if (!ps_log_len) return 0u;
    rc = p_file_write(PS_LOG_PATH, ps_log, ps_log_len);
    ps_log_rc = (rc > 0) ? (u32)rc : 0u;
    return ps_log_rc;
}

/* ---- the set run ------------------------------------------------------------------------------ */
int pst_run(void)
{
    u32 e, r, m;
    u32 why = ps.why;

    if (!ps.set_req || ps.ran) return 0;
    ps.ran = 1u;
    ps.done = 1u;

    if (!ps.on) {
        if (why == PS_WHY_NONE) why = PS_WHY_GUARD;
        ps.why = why;
        ps.sync = 0u;
        ps_build_line("psset", why);
        (void)pst_log_write();
        return 0;
    }
    if (ps.style_idx >= PS_CODES) { ps.why = PS_WHY_STYLE; ps_build_line("psset", PS_WHY_STYLE); (void)pst_log_write(); return 0; }
    if (ps.var_req > PS_VAR_MAX)  { ps.why = PS_WHY_VAR;   ps_build_line("psset", PS_WHY_VAR);   (void)pst_log_write(); return 0; }

    /* 1. the publisher preflight happens BEFORE the first store: a mismatched firmware must not
     *    be left with two changed bytes we cannot publish. */
    ps.pub_pre = (u32)ps_pub_pre();
    if (ps.pub_req && !ps.pub_pre) {
        ps.why = PS_WHY_PRE;
        ps.sync = 0u;
        ps_build_line("psset", PS_WHY_PRE);
        (void)pst_log_write();
        return 0;
    }

    /* 2. snapshot + save the original pair */
    ps_snap();
    ps.orig_style = ps.eep[2];
    ps.orig_var = ps.eep[3];
    ps.orig_known = 1u;
    ps.have_ram_orig = 1u;
    ps_orig_save();

    /* 3. write exactly two bytes (the authoritative block header) */
    ps.req_style = ps_codes[ps.style_idx];
    ps.req_var = (u8)(ps.var_req & 0xFFu);
    p_poke8(PS_EEP_STYLE, ps.req_style);
    p_poke8(PS_EEP_VAR, ps.req_var);
    ps.wrote = 1u;

    /* 4. ask the firmware to publish (opt-in) or leave it to the next republish */
    if (ps.pub_req && ps.pub_pre) ps_call_pub();

    /* 5. read back the three representations */
    e = ps_rd_eep(); r = ps_rd_ram(); m = ps_rd_mir();
    ps.sync = (e == ps_pair(ps.req_style, ps.req_var) &&
               r == ps_pair(ps.req_style, ps.req_var) &&
               m == ps_pair(ps.req_style, ps.req_var)) ? 1u : 2u;
    if (!ps.pub_called) ps.sync = 0u;               /* publish deferred: not a failure yet */
    ps.mask_bad = (u32)ps_mask_bad_now(ps.pub_called);
    ps.ok = (ps.sync == 1u && !ps.mask_bad) ? 1u : 0u;
    /* the bytes are "kept" when the authoritative pair is the request and the mask is clean; a
     * deferred publish (PSTYLE_PUB=0) is a valid state and must NOT be rolled back. */
    ps.kept = ((ps.pub_called ? (ps.sync == 1u)
                              : (ps_rd_eep() == ps_pair(ps.req_style, ps.req_var)))
               && !ps.mask_bad) ? 1u : 0u;

    /* 6. fail closed: put our two bytes back only when the write itself is not trustworthy */
    if (!ps.kept) ps_rollback();

    ps_build_line("psset", ps.why);
    (void)pst_log_write();
    return (int)ps.ok;
}

/* ---- restore ---------------------------------------------------------------------------------- */
int pst_restore(u32 why, u32 force)
{
    u32 e, r, m;
    if ((!ps.rest_req && !force) || ps.restored) return 0;
    if (!ps.rest_on) {
        ps.restored = 1u;
        ps.why = (ps.why == PS_WHY_NONE) ? PS_WHY_GUARD : ps.why;
        ps_build_line("psrest", ps.why);
        (void)pst_log_write();
        return 0;
    }
    ps.restored = 1u;

    /* the original: the same flight's RAM copy first, then the card file (power cycle) */
    if (ps.orig_known && ps.have_ram_orig) {
        /* already in ps.orig_style/ps.orig_var (the set run of this flight) */
    } else if (!ps_orig_load()) {
        ps.why = PS_WHY_ORIG;
        ps.sync = 0u;
        ps_build_line("psrest", PS_WHY_ORIG);
        (void)pst_log_write();
        return 0;
    }
    ps.was_style = p_peek8(PS_EEP_STYLE);
    ps.was_var = p_peek8(PS_EEP_VAR);
    ps.req_style = ps.orig_style;
    ps.req_var = ps.orig_var;

    ps.pub_pre = (u32)ps_pub_pre();
    if (ps.pub_req && !ps.pub_pre) {
        ps.why = PS_WHY_PRE;
        ps.sync = 0u;
        ps_build_line("psrest", PS_WHY_PRE);
        (void)pst_log_write();
        return 0;
    }
    ps_snap();
    p_poke8(PS_EEP_STYLE, ps.orig_style);
    p_poke8(PS_EEP_VAR, ps.orig_var);
    ps.wrote = 1u;
    if (ps.pub_req && ps.pub_pre) ps_call_pub();
    e = ps_rd_eep(); r = ps_rd_ram(); m = ps_rd_mir();
    ps.sync = (e == ps_pair(ps.orig_style, ps.orig_var) &&
               r == ps_pair(ps.orig_style, ps.orig_var) &&
               m == ps_pair(ps.orig_style, ps.orig_var)) ? 1u : 2u;
    if (!ps.pub_called) ps.sync = 0u;
    ps.mask_bad = (u32)ps_mask_bad_now(ps.pub_called);
    ps.ok = (ps.sync == 1u && !ps.mask_bad) ? 1u : 0u;
    ps_build_line("psrest", why);
    (void)pst_log_write();
    return (int)ps.ok;
}

/* release-time re-read: with PSTYLE_PUB=0 the two bytes are published by the next firmware
 * republish (any settings-setter tail -- 130 measured b.w sites).  This turns "deferred" into a
 * measured ok at the end of the flight.  It never turns it into FAIL: with no republish event the
 * honest reading is "not published yet", and the card file keeps the original. */
void pst_defer_check(void)
{
    if (!ps.set_req || !ps.ran || !ps.wrote || ps.pub_called || ps.sync != 0u) return;
    if (ps_rd_eep() == ps_pair(ps.req_style, ps.req_var) &&
        ps_rd_ram() == ps_pair(ps.req_style, ps.req_var) &&
        ps_rd_mir() == ps_pair(ps.req_style, ps.req_var)) {
        ps.sync = 1u;
        ps.ok = 1u;
        ps_build_line("psset", PS_WHY_NONE);
    }
}
