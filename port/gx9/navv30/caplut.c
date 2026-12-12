/* caplut.c -- navv30: CAPLUT.  The photo half of the LUT: hand 0x041C7E80 the record it wants so
 * the JPEG carries the same look the live view does.  caplut.h owns the WHY/evidence block; this
 * file is only the mechanism.
 *
 * SHAPE OF THE CODE
 *   one RAM descriptor (64 B) + the packer's own 2916 B node table + three hand-assembled stubs
 *   copied into the firmware's near page.  Nothing here allocates, opens a file, or writes any
 *   firmware address except the three 4-byte sites and the stubs' own page -- and every one of
 *   those writes goes through gx9_code_write() (IRQ-locked stores + the SMP cache broadcast) and
 *   is read back.
 *
 * ROLLBACK DISCIPLINE
 *   The order is: check everything -> write the stubs -> write the sites.  A failure while writing
 *   stubs leaves NO site patched (the stubs are inert without a branch into them); a failure while
 *   writing sites puts back the ones already written.  Either way caplut_armed() stays 0 and the
 *   log carries the CAPLUT_WHY_* code.
 */
#include "caplut.h"
#include "lut_hook.h"
#include "smp_sync.h"

/* the assembled stubs (caplut_blob.S incbins out/caplut[abc].bin from caplut_stub.S) */
extern const u8 caplut_blob_a[];
extern const u8 caplut_blob_a_end[];
extern const u8 caplut_blob_b[];
extern const u8 caplut_blob_b_end[];
extern const u8 caplut_blob_c[];
extern const u8 caplut_blob_c_end[];

/* our own RAM: no firmware address, no card.  fires[] is written by the stubs themselves (one
 * increment per entry) -- the only way a payload can say "the photo really took this path". */
u32 g_caplut_fires[3] __attribute__((aligned(4)));
u32 g_caplut_desc[16] __attribute__((aligned(8)));

static u32 g_armed;                 /* 1 = the sites are patched right now                     */
static u32 g_scope;                 /* CFG CAPLUT_SCOPE as latched                              */
static u32 g_nsites;                /* 2 (stills) or 3 (+ the kind-1 record)                    */
static u32 g_why;                   /* last install code                                        */
static u32 g_rel = CAPLUT_REL_NONE; /* last release code                                        */
static u32 g_sel;                   /* which packer table D was built from                      */
static const u16 *g_nodes;          /* the 2916 B node buffer D points into                     */
static u32 g_word_a, g_word_b, g_word_c;   /* the patched site words (0 = not patched)         */

/* ------------------------------------------------------------------------------------------- */
/* small accessors: our RAM only, so plain stores are enough (this core is the only writer and the
 * only reader of the descriptor). */
static u32 ro_u32(const void *p) { const volatile u8 *b = (const volatile u8 *)p;
    return (u32)b[0] | ((u32)b[1] << 8) | ((u32)b[2] << 16) | ((u32)b[3] << 24); }
static void wr_u16(void *p, u32 v) { volatile u8 *b = (volatile u8 *)p; b[0] = (u8)v; b[1] = (u8)(v >> 8); }
static void wr_u32(void *p, u32 v) { volatile u8 *b = (volatile u8 *)p;
    b[0] = (u8)v; b[1] = (u8)(v >> 8); b[2] = (u8)(v >> 16); b[3] = (u8)(v >> 24); }

/* the two Thumb-2 branch encodings, byte-identical to lut_hook.c's (kept local: this module must
 * be able to refuse on its own, without the LUT hook's state machine). */
static int enc_bl(u32 at, u32 to, u8 out[4])
{
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o; u16 h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    h1 = (u16)(0xF000u | (((o >> 24) & 1u) << 10) | ((o >> 12) & 0x3FFu));
    h2 = (u16)(0xD000u
               | (((~(((o >> 23) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 13)
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}
static int enc_bw(u32 at, u32 to, u8 out[4])
{
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o; u16 h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;
    o = (u32)off;
    h1 = (u16)(0xF000u | (((o >> 24) & 1u) << 10) | ((o >> 12) & 0x3FFu));
    h2 = (u16)(0x9000u
               | (((~(((o >> 23) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 13)
               | (1u << 12)
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}
static u32 dec_branch(u32 at, u32 word)
{
    u32 h1 = word & 0xFFFFu, h2 = (word >> 16) & 0xFFFFu;
    u32 s = (h1 >> 10) & 1u;
    u32 j1 = (h2 >> 13) & 1u, j2 = (h2 >> 11) & 1u;
    u32 i1 = (~(j1 ^ s)) & 1u, i2 = (~(j2 ^ s)) & 1u;
    u32 imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FFu) << 12) | ((h2 & 0x7FFu) << 1);
    if (s) imm |= 0xFE000000u;
    return (u32)(at + 4u + imm);
}

/* ------------------------------------------------------------------------------------------- */
/* the 64 B descriptor: the firmware's own 8 x {u16 count; u16 pad; u32 src} layout, with the
 * counts/offsets from 0x0403E828 (reports/ps0c-lut-2026-12-12.md 3.1/3.2).  Rebuilt whenever the
 * packer's table changes, so the photo always follows the look in force. */
static const u16 CAPLUT_COUNTS[8] = { 125u, 100u, 100u, 80u, 100u, 80u, 80u, 64u };
static const u32 CAPLUT_OFFS[8] = { 0x000u, 0x1F4u, 0x384u, 0x514u, 0x654u, 0x7E4u, 0x924u, 0xA64u };

static void build_desc(const u16 *nodes)
{
    u32 i;
    u32 n = (u32)(const void *)nodes;
    for (i = 0; i < 8u; i++) {
        wr_u16((u8 *)g_caplut_desc + i * 8u + 0u, (u32)CAPLUT_COUNTS[i]);
        wr_u16((u8 *)g_caplut_desc + i * 8u + 2u, 0u);              /* pad: firmware leaves it too */
        wr_u32((u8 *)g_caplut_desc + i * 8u + 4u, n + CAPLUT_OFFS[i]);
    }
}

/* ------------------------------------------------------------------------------------------- */
/* stub blobs.  which: 0 = A (photo record), 1 = B (flags/strength), 2 = C (kind-1 record).
 * Returns the blob length and fills start/end/lit (the literal offsets install() refreshes) --
 * those literal words are the ONLY bytes that differ between two builds. */
static u32 blob_of(u32 which, const u8 **start, const u8 **end, u16 lit[3], u32 *nlit)
{
    if (which == 0u) {
        *start = caplut_blob_a; *end = caplut_blob_a_end;
        lit[0] = CAPLUT_A_CNT_OFF; lit[1] = CAPLUT_A_DESC_OFF; lit[2] = CAPLUT_A_CONT_OFF;
        *nlit = 3u;
        return (u32)(caplut_blob_a_end - caplut_blob_a);
    }
    if (which == 1u) {
        *start = caplut_blob_b; *end = caplut_blob_b_end;
        lit[0] = CAPLUT_B_CNT_OFF; lit[1] = CAPLUT_B_APPLY_OFF; lit[2] = 0u;
        *nlit = 2u;
        return (u32)(caplut_blob_b_end - caplut_blob_b);
    }
    *start = caplut_blob_c; *end = caplut_blob_c_end;
    lit[0] = CAPLUT_C_CNT_OFF; lit[1] = CAPLUT_C_DESC_OFF; lit[2] = CAPLUT_C_NEXT_OFF;
    *nlit = 3u;
    return (u32)(caplut_blob_c_end - caplut_blob_c);
}

static u32 stub_addr_of(u32 which)
{
    if (which == 0u) return CAPLUT_STUB_A;
    if (which == 1u) return CAPLUT_STUB_B;
    return CAPLUT_STUB_C;
}

/* 1 = every byte is 0xFF (free), or the code bytes are exactly ours (an earlier CAPLUT flight;
 * adopted and refreshed in place, never wiped -- the P0 rule). */
static u32 stub_slot_ok(u32 which)
{
    const u8 *b, *e; u16 lit[3]; u32 nlit, i, j, len;
    u32 addr = stub_addr_of(which);
    len = blob_of(which, &b, &e, lit, &nlit);
    for (i = 0; i < len; i++) if (p_peek8(addr + i) != CAPLUT_SLOT_FILL) break;
    if (i == len) return 1u;
    for (i = 0; i < len; i++) {
        u32 skip = 0u;
        for (j = 0; j < nlit; j++)
            if (i >= (u32)lit[j] && i < (u32)lit[j] + 4u) { skip = 1u; break; }
        if (skip) continue;
        if (p_peek8(addr + i) != b[i]) return 0u;
    }
    return 1u;
}

/* write one stub: blob bytes + the literals this build needs, then read the whole thing back */
static u32 write_stub(u32 which, u32 lit0, u32 lit1, u32 lit2)
{
    const u8 *b, *e; u16 lit[3]; u32 nlit, i, len;
    u8 buf[CAPLUT_STUB_STRIDE];
    u32 addr = stub_addr_of(which);
    len = blob_of(which, &b, &e, lit, &nlit);
    if (len > CAPLUT_STUB_STRIDE) return 0u;
    for (i = 0; i < len; i++) buf[i] = b[i];
    wr_u32(buf + lit[0], lit0);
    wr_u32(buf + lit[1], lit1);
    if (nlit > 2u) wr_u32(buf + lit[2], lit2);
    gx9_code_write(addr, buf, len);
    for (i = 0; i < len; i++) if (p_peek8(addr + i) != buf[i]) return 0u;
    return 1u;
}

/* ------------------------------------------------------------------------------------------- */
/* the site words.  `prev_addr` is 0 when the neighbour to check is the word at addr itself. */
static u32 site_word_ok(u32 addr, u32 orig, u32 prev_addr, u16 prev, u16 next)
{
    if (p_peek32(addr) != orig) return 0u;
    if (prev_addr && p_peek16(prev_addr) != prev) return 0u;
    if (p_peek16(addr + 4u) != next) return 0u;
    return 1u;
}

/* patch one site with `word` and read it back */
static u32 patch_one(u32 addr, u32 word)
{
    u8 b[4]; u32 i;
    b[0] = (u8)word; b[1] = (u8)(word >> 8); b[2] = (u8)(word >> 16); b[3] = (u8)(word >> 24);
    gx9_code_write(addr, b, 4u);
    for (i = 0; i < 4u; i++) if (p_peek8(addr + i) != b[i]) return 0u;
    return 1u;
}

/* put one site back, but only when it still holds OUR word; 1 = restored and read back */
static u32 restore_one(u32 addr, u32 ours, u32 orig)
{
    u8 b[4];
    if (p_peek32(addr) != ours) return 0u;      /* never write over somebody else */
    b[0] = (u8)orig; b[1] = (u8)(orig >> 8); b[2] = (u8)(orig >> 16); b[3] = (u8)(orig >> 24);
    gx9_code_write(addr, b, 4u);
    if (p_peek32(addr) != orig) gx9_code_write(addr, b, 4u);   /* one retry, as navanav does */
    return (p_peek32(addr) == orig) ? 1u : 0u;
}

/* ------------------------------------------------------------------------------------------- */
u32 caplut_install(u32 luthook_on, u32 scope)
{
    u32 sel_on = 0u, sel = 0u;
    u8 bw[4], bl[4], blc[4];
    u32 nodes, naddr, cnt;

    /* a second install first puts the previous patch back: the module owns exactly one set of
     * site words, and leaving the old ones patched while the new attempt refuses would strand
     * them (the payload calls this once, but the tests re-install and a human may replay it). */
    if (g_armed) (void)caplut_release();
    g_armed = 0u;
    g_nsites = 0u;
    g_scope = scope ? 1u : 0u;
    g_word_a = g_word_b = g_word_c = 0u;
    g_why = CAPLUT_OK;
    g_rel = CAPLUT_REL_NONE;

    /* 1) the table.  CAPLUT is a second consumer of the LUT engine, not a second engine: without
     *    LUTHOOK=1 there is no validated table and nothing to inject (the card's log says
     *    "caplut=skip nolut").  The check is FIRST so LUTHOOK=0 opens no file (lut3d_ready()
     *    would otherwise initialise the module and read a:\NOVALUT.BIN for nothing). */
    if (!luthook_on) { g_why = CAPLUT_WHY_NOLUT; return g_why; }
    if (!lut3d_ready()) { g_why = CAPLUT_WHY_INIT; return g_why; }
    if (!lut3d_card_ok()) { g_why = CAPLUT_WHY_NOCARD; return g_why; }
    lut3d_menu_state(&sel_on, &sel);
    (void)sel_on;
    g_sel = sel;
    g_nodes = lut3d_pack_table(sel);
    nodes = (u32)(const void *)g_nodes;
    if (!nodes || (nodes & 3u)) { g_why = CAPLUT_WHY_TABLE; return g_why; }
    g_caplut_fires[0] = 0u; g_caplut_fires[1] = 0u; g_caplut_fires[2] = 0u;
    build_desc(g_nodes);

    /* 2) every precondition, before the first write.  Site A is the photo record; site B is the
     *    flags/strength read that follows it.  Both belong to the stills chain. */
    if (!site_word_ok(CAPLUT_SITE_A, CAPLUT_SITE_A_ORIG,
                      (u32)CAPLUT_SITE_A - 4u, CAPLUT_SITE_A_PREV, CAPLUT_SITE_A_NEXT)) {
        g_why = CAPLUT_WHY_SITE; return g_why;
    }
    if (!site_word_ok(CAPLUT_SITE_B, CAPLUT_SITE_B_ORIG,
                      (u32)CAPLUT_SITE_B - 2u, CAPLUT_SITE_B_PREV, CAPLUT_SITE_B_NEXT)) {
        g_why = CAPLUT_WHY_SITE; return g_why;
    }
    if (g_scope) {
        if (!site_word_ok(CAPLUT_SITE_C, CAPLUT_SITE_C_ORIG,
                          (u32)CAPLUT_SITE_C - 2u, CAPLUT_SITE_C_PREV, CAPLUT_SITE_C_NEXT)) {
            g_why = CAPLUT_WHY_SITE_C; return g_why;
        }
    }
    if (!stub_slot_ok(0u) || !stub_slot_ok(1u) || (g_scope && !stub_slot_ok(2u))) {
        g_why = CAPLUT_WHY_SLOT; return g_why;
    }
    /* the blobs must be the shape this build claims (a bad link would otherwise copy garbage) */
    if ((u32)(caplut_blob_a_end - caplut_blob_a) != CAPLUT_STUB_A_LEN
        || (u32)(caplut_blob_b_end - caplut_blob_b) != CAPLUT_STUB_B_LEN
        || (u32)(caplut_blob_c_end - caplut_blob_c) != CAPLUT_STUB_C_LEN) {
        g_why = CAPLUT_WHY_BLOB; return g_why;
    }

    /* 3) the branches, encoded and decoded back before anything is written */
    if (enc_bw(CAPLUT_SITE_A, CAPLUT_STUB_A, bw)
        || dec_branch(CAPLUT_SITE_A, ro_u32(bw)) != (CAPLUT_STUB_A | 0u)
        || enc_bl(CAPLUT_SITE_B, CAPLUT_STUB_B, bl)
        || dec_branch(CAPLUT_SITE_B, ro_u32(bl)) != (CAPLUT_STUB_B | 0u)) {
        g_why = CAPLUT_WHY_ENC; return g_why;
    }
    if (g_scope) {
        if (enc_bl(CAPLUT_SITE_C, CAPLUT_STUB_C, blc)
            || dec_branch(CAPLUT_SITE_C, ro_u32(blc)) != (CAPLUT_STUB_C | 0u)) {
            g_why = CAPLUT_WHY_ENC; return g_why;
        }
    }

    /* 4) the stubs (inert until a site points at them) */
    naddr = (u32)(const void *)g_caplut_desc;
    cnt = (u32)(const void *)&g_caplut_fires[0];
    if (!write_stub(0u, cnt, naddr, CAPLUT_SITE_A_CONT | 1u)
        || !write_stub(1u, cnt + 4u, CAPLUT_APPLY_B | 1u, 0u)
        || (g_scope && !write_stub(2u, cnt + 8u, naddr, CAPLUT_NEXT_C | 1u))) {
        g_why = CAPLUT_WHY_READBK; return g_why;      /* no site patched: nothing to roll back */
    }

    /* 5) the sites */
    g_word_a = ro_u32(bw);
    g_word_b = ro_u32(bl);
    g_word_c = g_scope ? ro_u32(blc) : 0u;
    if (!patch_one(CAPLUT_SITE_A, g_word_a)) {
        g_why = CAPLUT_WHY_READBK; g_word_a = g_word_b = g_word_c = 0u; return g_why;
    }
    if (!patch_one(CAPLUT_SITE_B, g_word_b)) {
        (void)restore_one(CAPLUT_SITE_A, g_word_a, CAPLUT_SITE_A_ORIG);
        g_why = CAPLUT_WHY_READBK; g_word_a = g_word_b = g_word_c = 0u; return g_why;
    }
    if (g_scope && !patch_one(CAPLUT_SITE_C, g_word_c)) {
        (void)restore_one(CAPLUT_SITE_B, g_word_b, CAPLUT_SITE_B_ORIG);
        (void)restore_one(CAPLUT_SITE_A, g_word_a, CAPLUT_SITE_A_ORIG);
        g_why = CAPLUT_WHY_READBK; g_word_a = g_word_b = g_word_c = 0u; return g_why;
    }

    g_armed = 1u;
    g_nsites = g_scope ? 3u : 2u;
    g_why = CAPLUT_OK;
    return g_why;
}

u32 caplut_release(void)
{
    u32 ok = 1u, any = 0u;
    if (!g_armed) { g_rel = CAPLUT_REL_NONE; return g_rel; }
    g_armed = 0u;                                    /* a second call is a no-op */
    if (g_word_a) { ok &= restore_one(CAPLUT_SITE_A, g_word_a, CAPLUT_SITE_A_ORIG); any = 1u; }
    if (g_word_b) { ok &= restore_one(CAPLUT_SITE_B, g_word_b, CAPLUT_SITE_B_ORIG); any = 1u; }
    if (g_word_c) { ok &= restore_one(CAPLUT_SITE_C, g_word_c, CAPLUT_SITE_C_ORIG); any = 1u; }
    if (!any) { g_rel = CAPLUT_REL_NONE; return g_rel; }
    g_rel = ok ? CAPLUT_REL_OK : CAPLUT_REL_READBK;
    return g_rel;
}

u32 caplut_refresh(void)
{
    u32 on = 0u, sel = 0u;
    u32 nodes;
    if (!g_armed) return CAPLUT_OK;
    lut3d_menu_state(&on, &sel);
    (void)on;
    g_nodes = lut3d_pack_table(sel);
    nodes = (u32)(const void *)g_nodes;
    if (!nodes || (nodes & 3u)) return CAPLUT_WHY_TABLE;
    g_sel = sel;
    build_desc(g_nodes);
    /* the descriptor's ADDRESS never changes, so no stub literal has to move; the stubs read &D at
     * every entry, i.e. a rebuilt descriptor is picked up by the very next photo. */
    return CAPLUT_OK;
}

u32 caplut_armed(void) { return g_armed; }
u32 caplut_why(void) { return g_why; }
u32 caplut_rel(void) { return g_rel; }
u32 caplut_nsites(void) { return g_nsites; }
u32 caplut_fires(void) { return g_caplut_fires[0] + g_caplut_fires[1] + g_caplut_fires[2]; }
u32 caplut_fires_at(u32 i) { return i < 3u ? g_caplut_fires[i] : 0u; }
u32 caplut_desc_addr(void) { return (u32)(const void *)g_caplut_desc; }
u32 caplut_nodes_addr(void) { return (u32)(const void *)g_nodes; }
u32 caplut_sel(void) { return g_sel; }
u32 caplut_site_word(u32 i)
{
    if (i == 0u) return g_word_a;
    if (i == 1u) return g_word_b;
    return g_word_c;
}
