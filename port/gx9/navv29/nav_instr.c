/* nav_instr.c -- navv29: the read-only meter of the LUT consumer chain (see nav_instr.h).
 *
 * ONE SENTENCE: with LUTINSTR=1 this file installs three 4-byte B.W probes into the three
 * functions that can push a section to the 3D-LUT hardware, counts them BY UNIT and records the
 * last arguments, plus a menu-triggered snapshot of the three image pools, the staging buffer and
 * the counters into a:\NAVINSTR.LOG.  The hooks write only this module's own RAM words; the only
 * firmware words this file ever writes are the three probe branch words, and release() puts them
 * back (read-back checked).
 *
 * WHY BY UNIT: the display chain calls apply/upload/bank continuously while the menu holds the
 * frame (out/hwlog-2026-12-12-navv26-totalcard.log: frames=410 in 27.4 s), so raw counters always
 * climb.  A stills section is unit=1 (0x041C7E80 normalises the record kind to 0/1); live view is
 * unit=0.  The judgement therefore uses apu1/upu1/bnku1 and the distinct-LR ring, not the totals.
 */
#include "nav_instr.h"
#include "smp_sync.h"          /* gx9_code_write: IRQ-locked stores + cache/SMP broadcast */

/* ==========================================================================================
 * 1. this module's own memory -- the whitelist the static check re-derives from the disassembly
 * ========================================================================================== */
u32 g_instr_ap_calls;
u32 g_instr_up_calls;
u32 g_instr_bnk_calls;
u32 g_instr_ap_u0, g_instr_ap_u1;
u32 g_instr_up_u0, g_instr_up_u1;
u32 g_instr_bnk_u0, g_instr_bnk_u1;
u32 g_instr_ap_lra, g_instr_ap_lrb, g_instr_ap_lro;   /* apply LR classes                 */
u32 g_instr_ap_lr_n;
u32 g_instr_ap_lr_ring[10];                           /* [8..9] padding for an SMP race    */
u32 g_instr_ap_pc;                                    /* r0 at apply = section pointer     */
u32 g_instr_ap_lr;
u32 g_instr_ap_unit, g_instr_ap_flags, g_instr_ap_value, g_instr_ap_mode;
u32 g_instr_ap_sig0, g_instr_ap_sig1;
u32 g_instr_up_r0, g_instr_up_unit;
u32 g_instr_bnk_r0, g_instr_bnk_r1, g_instr_bnk_unit, g_instr_bnk_value;
u32 g_instr_stash3;                                   /* the bank relay's r3 save          */

/* ==========================================================================================
 * 2. state
 * ========================================================================================== */
static u32 g_ni_on;              /* CFG LUTINSTR (latched before the page model)              */
static u32 g_ni_osd;             /* CFG OSDOFF: it owns the 28-byte slot we need              */
static u32 g_ni_installed;
static u32 g_ni_why;
static u32 g_ni_rel;
static u32 g_ni_left;            /* bit mask of leftover probe words this flight restored     */
static u32 g_ni_seq;             /* snapshots taken this flight                               */
static u32 g_ni_phase;           /* phase of the last snapshot: 0 = before, 1 = after         */
static u32 g_ni_computed;
static u32 g_ni_bw[3];           /* the B.W word this build writes at each site               */
static u32 g_ni_relay[3];

/* ==========================================================================================
 * 3. the probe table
 * ========================================================================================== */
typedef struct { u32 site, orig, prev, next, cont, stub; } ni_site;

static const ni_site NI_SITES[3] = {
    { NI_APPLY,  NI_APPLY_ORIG,  NI_APPLY_PREV,  NI_APPLY_NEXT,  NI_APPLY_CONT,  NI_STUB0 },
    { NI_UPLOAD, NI_UPLOAD_ORIG, NI_UPLOAD_PREV, NI_UPLOAD_NEXT, NI_UPLOAD_CONT, NI_STUB1 },
    { NI_BANK,   NI_BANK_ORIG,   NI_BANK_PREV,   NI_BANK_NEXT,   NI_BANK_CONT,   NI_STUB2 },
};

/* the static checker reads these back; keeping them non-static means the linker cannot fold them */
u32 nav_instr_site_addr(u32 which) { return which < 3u ? NI_SITES[which].site : 0u; }
u32 nav_instr_site_orig(u32 which) { return which < 3u ? NI_SITES[which].orig : 0u; }

static u32 ro_u32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

/* Thumb-2 B.W (T4, unconditional): same immediate layout as BL, second halfword base 0x9000.
 * The site's original branches are not used for this (we ADD a branch), so no encoding anywhere
 * else in the payload is reused -- the tests encode/decode every word we install. */
static int ni_enc_bw(u32 at, u32 to, u8 out[4])
{
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o;
    u16 h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    h1 = (u16)(0xF000u | (((o >> 24) & 1u) << 10) | ((o >> 12) & 0x3FFu));
    h2 = (u16)(0x9000u
               | (((~(((o >> 23) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 13)
               | ((1u) << 12)
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}

/* decode a BL/B.W word at `at` (the same routine lut_hook.c uses to recognise its own patch) */
static u32 ni_dec_branch(u32 at, u32 word)
{
    u32 h1 = word & 0xFFFFu, h2 = (word >> 16) & 0xFFFFu;
    u32 s = (h1 >> 10) & 1u;
    u32 j1 = (h2 >> 13) & 1u, j2 = (h2 >> 11) & 1u;
    u32 i1 = (~(j1 ^ s)) & 1u, i2 = (~(j2 ^ s)) & 1u;
    u32 imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FFu) << 12) | ((h2 & 0x7FFu) << 1);
    if (s) imm |= 0xFE000000u;
    return (u32)(at + 4u + imm);
}

static void ni_compute(void)
{
    u32 i;
    if (g_ni_computed) return;
    g_ni_relay[0] = ((u32)(void *)&nav_instr_relay_apply) | 1u;
    g_ni_relay[1] = ((u32)(void *)&nav_instr_relay_upload) | 1u;
    g_ni_relay[2] = ((u32)(void *)&nav_instr_relay_bank) | 1u;
    for (i = 0; i < 3u; i++) {
        u8 b[4];
        if (ni_enc_bw(NI_SITES[i].site, NI_SITES[i].stub, b)) g_ni_bw[i] = 0u;
        else g_ni_bw[i] = ro_u32(b);
    }
    g_ni_computed = 1u;
}

u32 nav_instr_site_word(u32 which)
{
    ni_compute();
    return which < 3u ? g_ni_bw[which] : 0u;
}

u32 nav_instr_stub_bytes(u32 which, u8 out[NI_STUB_LEN])
{
    u32 i, w0, w1;
    ni_compute();
    if (which >= 3u) return 0u;
    w0 = NI_STUB_W0;
    w1 = g_ni_relay[which];
    for (i = 0; i < 4u; i++) {
        out[i] = (u8)(w0 >> (8u * i));
        out[4u + i] = (u8)(w1 >> (8u * i));
    }
    return NI_STUB_LEN;
}

/* 1 = the OSDOFF slot is free (all 0xFF) or holds exactly THIS build's three trampolines and the
 * four bytes after them are still 0xFF.  Anything else (an OSDOFF stub, foreign code, a torn
 * write) is not ours and must not be overwritten. */
u32 nav_instr_slot_matches(void)
{
    u32 i;
    int clean = 1;
    for (i = 0; i < NI_STUB_REGION_LEN; i++) {
        if (p_peek8(NI_STUB_BASE + i) != 0xFFu) { clean = 0; break; }
    }
    if (clean) return 1u;
    for (i = 0; i < NI_STUB_SPAN; i++) {
        u8 sb[NI_STUB_LEN];
        u32 which = i / NI_STUB_LEN, off = i % NI_STUB_LEN;
        (void)nav_instr_stub_bytes(which, sb);
        if (p_peek8(NI_STUB_BASE + i) != sb[off]) return 0u;
    }
    for (i = NI_STUB_SPAN; i < NI_STUB_REGION_LEN; i++) {
        if (p_peek8(NI_STUB_BASE + i) != 0xFFu) return 0u;
    }
    return 1u;
}

/* ==========================================================================================
 * 4. CFG latch / accessors
 * ========================================================================================== */
void nav_instr_set_enabled(u32 on) { g_ni_on = on ? 1u : 0u; }
u32  nav_instr_enabled(void)       { return g_ni_on; }
u32  nav_instr_ui_on(void)         { return g_ni_on; }
u32  nav_instr_active(void)        { return g_ni_installed; }
u32  nav_instr_why(void)           { return g_ni_why; }
u32  nav_instr_leftover_mask(void) { return g_ni_left; }
void nav_instr_set_osd(u32 on)     { g_ni_osd = on ? 1u : 0u; }

/* ==========================================================================================
 * 5. install / release / leftover restore
 * ========================================================================================== */
static int ni_site_ok(u32 i)
{
    const ni_site *s = &NI_SITES[i];
    return p_peek32(s->site) == s->orig
        && p_peek32(s->site - 4u) == s->prev
        && p_peek32(s->site + 4u) == s->next;
}

static u32 ni_write_site(u32 i)
{
    const ni_site *s = &NI_SITES[i];
    u8 o[4];
    if (!g_ni_bw[i]) return 0u;
    o[0] = (u8)(g_ni_bw[i]); o[1] = (u8)(g_ni_bw[i] >> 8);
    o[2] = (u8)(g_ni_bw[i] >> 16); o[3] = (u8)(g_ni_bw[i] >> 24);
    gx9_code_write(s->site, o, 4u);
    return (p_peek32(s->site) == g_ni_bw[i]) ? 1u : 0u;
}

static u32 ni_restore_site(u32 i)
{
    const ni_site *s = &NI_SITES[i];
    u8 o[4];
    if (p_peek32(s->site) != g_ni_bw[i]) return 0u;
    o[0] = (u8)(s->orig); o[1] = (u8)(s->orig >> 8);
    o[2] = (u8)(s->orig >> 16); o[3] = (u8)(s->orig >> 24);
    gx9_code_write(s->site, o, 4u);
    if (p_peek32(s->site) != s->orig) gx9_code_write(s->site, o, 4u);
    return (p_peek32(s->site) == s->orig) ? 1u : 0u;
}

u32 nav_instr_install(void)
{
    u8 st[NI_STUB_LEN];
    u32 i, n = 0;
    ni_compute();
    g_ni_why = NI_OK;
    if (!g_ni_on) return g_ni_why = 0x87u;             /* wiring bug: caller must guard this */
    if (g_ni_installed) return NI_OK;
    if (g_ni_osd) return g_ni_why = NI_WHY_OSD;
    if (!nav_instr_slot_matches()) return g_ni_why = NI_WHY_SLOT;
    for (i = 0; i < 3u; i++) if (!ni_site_ok(i)) return g_ni_why = NI_WHY_SITE;
    for (i = 0; i < 3u; i++) {
        if (!g_ni_bw[i]) return g_ni_why = NI_WHY_ENC;
        if (ni_dec_branch(NI_SITES[i].site, g_ni_bw[i]) != (NI_SITES[i].stub | 0u))
            return g_ni_why = NI_WHY_ENC;
    }
    /* trampolines first: a site must never point at bytes that are not there yet */
    for (i = 0; i < 3u; i++) {
        (void)nav_instr_stub_bytes(i, st);
        gx9_code_write(NI_SITES[i].stub, st, NI_STUB_LEN);
        for (n = 0; n < NI_STUB_LEN; n++) {
            if (p_peek8(NI_SITES[i].stub + n) != st[n]) return g_ni_why = NI_WHY_RB;
        }
    }
    for (i = 0; i < 3u; i++) {
        if (!ni_write_site(i)) {
            u32 k;
            for (k = 0; k < 3u; k++) (void)ni_restore_site(k);
            return g_ni_why = NI_WHY_RB;
        }
    }
    g_ni_installed = 1u;
    return NI_OK;
}

u32 nav_instr_release(void)
{
    u32 i, ok = 1u, ours = 0u;
    if (!g_ni_installed) return NI_REL_NONE;
    for (i = 0; i < 3u; i++) {
        if (p_peek32(NI_SITES[i].site) == g_ni_bw[i]) {
            ours = 1u;
            if (!ni_restore_site(i)) ok = 0u;
        } else if (p_peek32(NI_SITES[i].site) != NI_SITES[i].orig) {
            ok = 0u;                                   /* a foreign word: never overwritten */
        }
    }
    g_ni_installed = 0u;
    g_ni_rel = !ours ? NI_REL_NOTOURS : (ok ? NI_REL_OK : NI_REL_READBK);
    return g_ni_rel;
}

u32 nav_instr_restore_leftover(void)
{
    u32 i, mask = 0u;
    ni_compute();
    for (i = 0; i < 3u; i++) {
        if (p_peek32(NI_SITES[i].site) == g_ni_bw[i]) {
            if (ni_restore_site(i)) mask |= (1u << i);
        }
    }
    g_ni_left |= mask;
    return mask;
}

/* ==========================================================================================
 * 6. the journal: a:\NAVINSTR.LOG
 *
 * The filesystem truncates on open (fs_open mode 1), so "append" = read the old journal into a
 * static buffer and write old + new.  If the new block would not fit, the journal RESTARTS (the
 * oldest content is dropped, never a half block) and the block header says trunc=1.  Every line
 * starts with ph=<before|after|boot> so a reader can pair blocks without a parser.
 * ========================================================================================== */
static char ni_log[NI_LOG_CAP];
static u32  ni_at;                 /* write cursor                                              */

static void ni_c(char c) { if (ni_at < NI_LOG_CAP - 1u) ni_log[ni_at++] = c; }
static void ni_s(const char *s) { while (*s) ni_c(*s++); }
static void ni_u(u32 v)
{
    char t[12];
    u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0u; i--) ni_c(t[i - 1u]);
}
static void ni_x8(u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 28; sh >= 0; sh -= 4) ni_c(hx[(v >> (u32)sh) & 15u]);
}
static void ni_kv(const char *k, u32 v) { ni_s(k); ni_u(v); }

static void ni_phase_word(u32 before)
{
    ni_s("ph=");
    ni_s(before ? "before" : "after");
}

/* u8 at an address that must be inside the RAM window the firmware owns (defensive read) */
static int ni_ptr_ok(u32 a)
{
    if (a & 3u) return 0;
    if (a < 0x04000000u || a >= 0x40000000u) return 0;
    return 1;
}

static void ni_img_line(u32 before, u32 pool, u32 base, u32 idx)
{
    u32 sec = base + idx * NI_IMG_STRIDE + NI_SEC_OFF;
    u32 valid, unit = 0, flags = 0, value = 0, mode = 0, s0 = 0, s1 = 0;
    valid = ni_ptr_ok(sec) ? 1u : 0u;
    if (valid) {
        unit = p_peek32(sec);
        flags = p_peek8(sec + 4u);
        value = p_peek16(sec + 6u);
        mode = p_peek32(sec + 8u);
        s0 = p_peek32(sec + NI_SIG_OFF);
        s1 = p_peek32(sec + NI_SIG_OFF + 4u);
    }
    ni_phase_word(before);
    ni_s(" img pool="); ni_u(pool);
    ni_s(" idx="); ni_u(idx);
    ni_s(" sec=0x"); ni_x8(sec);
    ni_s(" valid="); ni_u(valid);
    ni_s(" unit="); ni_u(unit);
    ni_s(" flags="); ni_u(flags);
    ni_s(" value="); ni_u(value);
    ni_s(" mode="); ni_u(mode);
    ni_s(" sig=0x"); ni_x8(s0);
    ni_s(",0x"); ni_x8(s1);
    ni_c('\n');
}

static void ni_stage_line(u32 before, u32 off)
{
    u32 i, w;
    ni_phase_word(before);
    ni_s(" stage +");
    ni_c("0123456789ABCDEF"[(off >> 4) & 15u]);
    ni_c("0123456789ABCDEF"[off & 15u]);
    for (i = 0; i < 4u; i++) {
        w = p_peek32(NI_STAGING + off + i * 4u);
        ni_c(' ');
        ni_x8(w);
    }
    ni_c('\n');
}

static u32 ni_block(u32 before, u32 fresh)
{
    u32 i, n, k;
    ni_phase_word(before);
    ni_s(" v=1 sn="); ni_u(g_ni_seq);
    ni_s(" t="); ni_u(p_ticks());
    ni_s(" inst=0x"); ni_x8(g_ni_installed ? NI_OK : g_ni_why);
    ni_s(" left="); ni_u(g_ni_left);
    if (fresh) ni_s(" trunc=1");
    ni_kv(" ap=", g_instr_ap_calls);
    ni_kv(" up=", g_instr_up_calls);
    ni_kv(" bnk=", g_instr_bnk_calls);
    ni_kv(" apu0=", g_instr_ap_u0);
    ni_kv(" apu1=", g_instr_ap_u1);
    ni_kv(" upu0=", g_instr_up_u0);
    ni_kv(" upu1=", g_instr_up_u1);
    ni_kv(" bnku0=", g_instr_bnk_u0);
    ni_kv(" bnku1=", g_instr_bnk_u1);
    ni_kv(" aplra=", g_instr_ap_lra);
    ni_kv(" aplrb=", g_instr_ap_lrb);
    ni_kv(" aplro=", g_instr_ap_lro);
    ni_kv(" aplrn=", g_instr_ap_lr_n);
    ni_c('\n');
    /* the distinct apply LRs (n is capped at 8; a torn read can only shorten the list) */
    n = g_instr_ap_lr_n;
    if (n > 8u) n = 8u;
    ni_phase_word(before);
    ni_s(" aplr n="); ni_u(n);
    for (k = 0; k < n; k++) {
        ni_s(" lr"); ni_u(k);
        ni_s("=0x"); ni_x8(g_instr_ap_lr_ring[k]);
    }
    ni_c('\n');
    ni_phase_word(before);
    ni_s(" ap lr=0x"); ni_x8(g_instr_ap_lr);
    ni_s(" sec=0x"); ni_x8(g_instr_ap_pc);
    ni_s(" unit="); ni_u(g_instr_ap_unit);
    ni_s(" flags="); ni_u(g_instr_ap_flags);
    ni_s(" value="); ni_u(g_instr_ap_value);
    ni_s(" mode="); ni_u(g_instr_ap_mode);
    ni_s(" sig=0x"); ni_x8(g_instr_ap_sig0);
    ni_s(",0x"); ni_x8(g_instr_ap_sig1);
    ni_s(" ptr="); ni_u(ni_ptr_ok(g_instr_ap_pc) ? 1u : 0u);
    ni_c('\n');
    ni_phase_word(before);
    ni_s(" up r0=0x"); ni_x8(g_instr_up_r0);
    ni_s(" unit="); ni_u(g_instr_up_unit);
    ni_c('\n');
    ni_phase_word(before);
    ni_s(" bnk r0=0x"); ni_x8(g_instr_bnk_r0);
    ni_s(" r1=0x"); ni_x8(g_instr_bnk_r1);
    ni_s(" unit="); ni_u(g_instr_bnk_unit);
    ni_s(" value="); ni_u(g_instr_bnk_value);
    ni_c('\n');
    for (i = 0; i < NI_POOL0_N; i++) ni_img_line(before, 0u, NI_POOL0_BASE, i);
    for (i = 0; i < NI_POOL1_N; i++) ni_img_line(before, 1u, NI_POOL1_BASE, i);
    for (i = 0; i < NI_POOL8_N; i++) ni_img_line(before, 8u, NI_POOL8_BASE, i);
    for (i = 0; i < NI_STAGING_LEN; i += 16u) ni_stage_line(before, i);
    return NI_OK;
}

/* read the old journal into ni_log (0 when absent); returns the byte count */
static u32 ni_read_old(void)
{
    int n = p_file_read(NI_LOG_PATH, ni_log, NI_LOG_CAP - 1u);
    if (n < 0) return 0u;
    if ((u32)n >= NI_LOG_CAP - 1u) return 0u;         /* a full buffer may be a truncated prefix */
    return (u32)n;
}

u32 nav_instr_snapshot(void)
{
    u32 before, old, rc, dropped = 0u;
    int w;
    before = (g_ni_seq & 1u) ? 0u : 1u;               /* 1st press = before, 2nd = after, ... */
    old = ni_read_old();
    if (old + NI_LOG_BLOCK_MAX > NI_LOG_CAP - 1u) {   /* restart: never a half block */
        if (old) dropped = 1u;
        old = 0u;
    }
    ni_at = old;
    g_ni_phase = before ? 0u : 1u;
    (void)ni_block(before, dropped);
    rc = NI_OK;
    w = p_file_write(NI_LOG_PATH, ni_log, ni_at);
    if (w < 0) rc = (u32)w;
    g_ni_seq++;
    return rc;
}

u32 nav_instr_phase(void) { return g_ni_phase; }
u32 nav_instr_seq(void)   { return g_ni_seq; }

u32 nav_instr_calls(u32 which)
{
    if (which == 0u) return g_instr_ap_calls;
    if (which == 1u) return g_instr_up_calls;
    if (which == 2u) return g_instr_bnk_calls;
    return 0u;
}

u32 nav_instr_u1(u32 which)
{
    if (which == 0u) return g_instr_ap_u1;
    if (which == 1u) return g_instr_up_u1;
    if (which == 2u) return g_instr_bnk_u1;
    return 0u;
}

u32 nav_instr_lr_count(void)
{
    u32 n = g_instr_ap_lr_n;
    return (n > 8u) ? 8u : n;
}

u32 nav_instr_lr_at(u32 i)
{
    return (i < 8u) ? g_instr_ap_lr_ring[i] : 0u;
}

u32 nav_instr_boot_log(void)
{
    u32 old, rc;
    int w;
    if (!g_ni_on) return NI_OK;
    old = ni_read_old();
    if (old + 160u > NI_LOG_CAP - 1u) old = 0u;
    ni_at = old;
    ni_s("ph=boot v=1 t="); ni_u(p_ticks());
    ni_s(" inst=0x"); ni_x8(g_ni_installed ? NI_OK : g_ni_why);
    ni_s(" left="); ni_u(g_ni_left);
    ni_s(" cap="); ni_u(NI_LOG_CAP);
    ni_c('\n');
    rc = NI_OK;
    w = p_file_write(NI_LOG_PATH, ni_log, ni_at);
    if (w < 0) rc = (u32)w;
    return rc;
}
