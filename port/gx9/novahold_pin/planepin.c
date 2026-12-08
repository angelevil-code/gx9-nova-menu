/* planepin.c -- see planepin.h for the evidence behind every address below.
 *
 * Stubs (assembled by stub_pin.S at their final addresses, carried as data):
 *
 *   @ 0x03E9F0C8  applier entry stub          @ 0x03E9F0E4  setter entry stub
 *   push.w {r0-r3,r12,lr}                     push.w {r0-r3,r12,lr}
 *   movs   r1,#0                              movs   r1,#1
 *   ldr.w  r12,[pc,#0x10]                     ldr.w  r12,[pc,#0x10]
 *   blx    r12                                blx    r12
 *   pop.w  {r0-r3,r12,lr}                     pop.w  {r0-r3,r12,lr}
 *   push   {r4,lr}          (replay)          push.w {r4-r11,lr}  (replay)
 *   sub    sp,#0x138        (replay)
 *   b.w    0x0407F9AE                         b.w    0x0405F854
 *   .word  planepin_hook|1                    .word  planepin_hook|1
 *
 * 8-byte SP alignment: 24 B of saved registers keeps it, the replayed prologues then
 * leave SP exactly as the firmware functions expect (8+0x138 = 8-aligned, 36 B).
 */
#include "planepin.h"

/* ----------------------------------------------------------------- bytes ---- */
static u8  peek8(u32 a)            { return *(volatile u8 *)a; }
static u16 peek16(u32 a)           { return *(volatile u16 *)a; }
static u32 peek32(u32 a)           { return *(volatile u32 *)a; }
static void poke8(u32 a, u8 v)     { *(volatile u8 *)a = v; }

static const u8 *blob_v, *blob_s;          /* filled by blob_pin.S               */
extern const u8 pp_stub_v_blob[], pp_stub_v_blob_end[];
extern const u8 pp_stub_s_blob[], pp_stub_s_blob_end[];

/* firmware cache entry points (ARM mode: addresses stay EVEN, never |1) */
#define FW_DCACHE_CLEAN 0x0432688Cu
#define FW_ICACHE_INVAL 0x043269A0u

volatile u32 pp_st[PP_N];

/* ------------------------------------------------------------- hook bodies -- */
/* The applier's record is on the CALLER's stack and is consumed right after this hook
 * returns, so writing it here is the same thing the firmware would have built. */
static u32 pp_vis(u32 *v)
{
    u32 out, m;

    pp_st[PP_VIS_CALLS]++;
    if (!pp_st[PP_ARMED] || !(pp_st[PP_FLAGS] & PP_FLAG_VIS_ON)) return 0u;
    if (!v || ((u32)v & 3u) || (u32)v >= 0x0C000000u) { pp_st[PP_VIS_BAD]++; return 0u; }

    out = v[PP_V_IDX_OUT];
    if (out > 1u) { pp_st[PP_VIS_BAD]++; return 0u; }      /* not an output record: leave it */

    /* three overlay layers (A/B/C) off.  Mode 0 clears bit0 and bit4 and the three
     * attribute bits in the layer's shadow word, i.e. the layer is not shown. */
    v[PP_V_IDX_L0] = 0u;
    v[PP_V_IDX_L1] = 0u;
    v[PP_V_IDX_L2] = 0u;
    pp_st[PP_VIS_FORCED]++;

    /* keep the UI plane itself on: the builder writes 0 when mask bit3 is clear, and
     * mode 0 would switch the plane off (black screen).  Restore the firmware's own
     * per-output mode, but only when that value is a mode the sub-applier accepts
     * (1..3); never invent one -- fail-closed counts instead of guessing. */
    if (v[PP_V_IDX_UI] == 0u) {
        m = peek32(PP_UI_MODE_TAB + 4u * out);
        if (m >= 1u && m <= 3u) { v[PP_V_IDX_UI] = m; pp_st[PP_VIS_UI_FORCED]++; }
        else pp_st[PP_VIS_UI_SKIPPED]++;
    }
    return 0u;
}

/* The setter copies the descriptor into the plane table; field [8] is the scan-out
 * address and the body reads it (0x0405F8A4) before the record is committed, so
 * rewriting it here is enough -- no need to fight the table afterwards. */
static u32 pp_src(u32 *s)
{
    u32 out, sel, a, bus;

    pp_st[PP_SRC_CALLS]++;
    if (!pp_st[PP_ARMED]) return 0u;
    if (!s || ((u32)s & 3u) || (u32)s >= 0x0C000000u) { pp_st[PP_PIN_BAD]++; return 0u; }

    out = s[0];
    sel = s[1];
    if (out > 1u || sel != PP_SEL_GFX) return 0u;   /* not the UI plane source: not ours */
    if (out == 1u && !(pp_st[PP_FLAGS] & PP_FLAG_PIN_OUT1)) {
        pp_st[PP_PIN_OTHER_OUT]++;                  /* second output: opt-in only        */
        return 0u;
    }

    if (pp_st[PP_TARGET] != PP_FB_A && pp_st[PP_TARGET] != PP_FB_B) {
        pp_st[PP_PIN_BAD]++;                        /* never pin to an unproven address */
        return 0u;
    }

    a = s[2];
    bus = a & PP_BUS_BIT;
    a &= ~PP_BUS_BIT;
    if (a != PP_FB_A && a != PP_FB_B) {              /* some other buffer: fail-closed    */
        pp_st[PP_PIN_FOREIGN]++;
        return 0u;
    }
    if (a == pp_st[PP_TARGET]) { pp_st[PP_PIN_SAME]++; return 0u; }

    s[2] = pp_st[PP_TARGET] | bus;
    pp_st[PP_PIN_HITS]++;
    return 0u;
}

u32 planepin_hook(u32 p, u32 which)
{
    if (which == 0u) return pp_vis((u32 *)p);
    return pp_src((u32 *)p);
}

/* ------------------------------------------------------------ arm / latch --- */
u32 planepin_arm(u32 front, u32 flags)
{
    if (front != PP_FB_A && front != PP_FB_B) {     /* only the measured pair, ever */
        pp_st[PP_WHY] = PP_REF_ARM_FRONT;
        pp_st[PP_ARMED] = 0u;
        return PP_REF_ARM_FRONT;
    }
    pp_st[PP_TARGET] = front;
    pp_st[PP_FLAGS]  = flags;
    pp_st[PP_MAGIC]  = PP_MAGIC_V;
    pp_st[PP_ARMED]  = 1u;
    pp_st[PP_WHY]    = 0u;
    return PP_OK;
}

void planepin_disarm(void)
{
    pp_st[PP_ARMED] = 0u;
    pp_st[PP_TARGET] = 0u;
}

static u32 pair_ok(u32 a, u32 b)
{
    a &= ~PP_BUS_BIT;
    b &= ~PP_BUS_BIT;
    return ((a == PP_FB_A && b == PP_FB_B) || (a == PP_FB_B && b == PP_FB_A)) ? 1u : 0u;
}

/* read-only: same source NOVAHOLD validated on the camera (SCR_LCD + 0x2C -> record) */
u32 planepin_latch(void)
{
    u32 rec = peek32(PP_SCR_LCD + PP_REC_OFF);
    u32 a, b, idx, front;

    if (!rec || (rec & 3u) || rec < 0x00010000u || rec >= 0x0C000000u
        || peek16(rec + PP_REC_W) != PP_MEAS_W
        || peek16(rec + PP_REC_H) != PP_MEAS_H
        || peek32(rec + PP_REC_STRIDE) != PP_MEAS_STRIDE) {
        pp_st[PP_WHY] = PP_REF_ARM_REC;
        return PP_REF_ARM_REC;
    }
    a = peek32(rec + PP_REC_A);
    b = peek32(rec + PP_REC_B);
    idx = peek16(rec + PP_REC_IDX);
    if (!pair_ok(a, b) || idx > 1u) { pp_st[PP_WHY] = PP_REF_ARM_REC; return PP_REF_ARM_REC; }

    front = (idx == 1u) ? (a & ~PP_BUS_BIT) : (b & ~PP_BUS_BIT);
    return planepin_arm(front, PP_FLAG_VIS_ON);
}

/* ------------------------------------------------------------- B.W coding --- */
/* Thumb-2 T4 unconditional branch.  PC for the offset is site+4. [D] */
static u32 enc_bw(u32 site, u32 target, u8 out[4])
{
    int off = (int)target - (int)(site + 4u);
    u32 S, I1, I2, J1, J2, imm10, imm11, hw1, hw2;

    if ((off & 1) || off < -(1 << 24) || off > ((1 << 24) - 2)) return 1u;
    S = (u32)(off >> 24) & 1u;
    I1 = (u32)(off >> 23) & 1u;
    I2 = (u32)(off >> 22) & 1u;
    imm10 = (u32)(off >> 12) & 0x3FFu;
    imm11 = (u32)(off >> 1) & 0x7FFu;
    J1 = (~(I1 ^ S)) & 1u;
    J2 = (~(I2 ^ S)) & 1u;
    hw1 = 0xF000u | (S << 10) | imm10;
    hw2 = 0x9000u | (J1 << 13) | (J2 << 11) | imm11;
    out[0] = (u8)hw1; out[1] = (u8)(hw1 >> 8);
    out[2] = (u8)hw2; out[3] = (u8)(hw2 >> 8);
    return 0u;
}

static u32 dec_bw(const u8 b[4], u32 site)
{
    u32 hw1 = (u32)b[0] | ((u32)b[1] << 8);
    u32 hw2 = (u32)b[2] | ((u32)b[3] << 8);
    u32 S, J1, J2, I1, I2, imm10, imm11;
    int off;

    if ((hw1 & 0xF800u) != 0xF000u || (hw2 & 0xD000u) != 0x9000u) return 0u;
    S = (hw1 >> 10) & 1u;
    imm10 = hw1 & 0x3FFu;
    J1 = (hw2 >> 13) & 1u;
    J2 = (hw2 >> 11) & 1u;
    imm11 = hw2 & 0x7FFu;
    I1 = 1u - (J1 ^ S);
    I2 = 1u - (J2 ^ S);
    off = (int)((S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | (imm11 << 1));
    if (off & (1 << 24)) off -= (1 << 25);
    return (u32)((int)(site + 4u) + off);
}

/* ------------------------------------------------------------------ slot ---- */
static u32 slot_is_ours(u32 base, const u8 *blob, u32 len)
{
    u32 i;
    for (i = 0; i < len; i++) {
        if (i >= PP_STUB_HOOK_OFF && i < PP_STUB_HOOK_OFF + 4u) continue;   /* literal: any */
        if (peek8(base + i) != blob[i]) return 0u;
    }
    return 1u;
}

static void slot_fill(u32 base, u32 len)
{
    u32 i;
    for (i = 0; i < len; i++) poke8(base + i, PP_FILL);
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)base, len);
    ((void (*)(void))FW_ICACHE_INVAL)();
}

/* write one stub with its hook literal, read the whole thing back */
static u32 put_stub(u32 base, const u8 *blob, u32 len, u32 hook_val)
{
    u32 i;
    for (i = 0; i < len; i++) {
        u8 b = blob[i];
        if (i >= PP_STUB_HOOK_OFF && i < PP_STUB_HOOK_OFF + 4u)
            b = (u8)(hook_val >> (8u * (i - PP_STUB_HOOK_OFF)));
        poke8(base + i, b);
    }
    for (i = 0; i < len; i++) {
        u8 b = blob[i];
        if (i >= PP_STUB_HOOK_OFF && i < PP_STUB_HOOK_OFF + 4u)
            b = (u8)(hook_val >> (8u * (i - PP_STUB_HOOK_OFF)));
        if (peek8(base + i) != b) return 1u;
    }
    if (peek32(base + PP_STUB_HOOK_OFF) != hook_val) return 1u;
    return 0u;
}

/* ----------------------------------------------------------------- install -- */
u32 planepin_install(void)
{
    u32 vlen = (u32)(pp_stub_v_blob_end - pp_stub_v_blob);
    u32 slen = (u32)(pp_stub_s_blob_end - pp_stub_s_blob);
    u32 hook_val = (u32)&planepin_hook;
    u32 i, why;
    u8 bv[4], bs[4];

    blob_v = pp_stub_v_blob;
    blob_s = pp_stub_s_blob;
    pp_st[PP_MAGIC] = PP_MAGIC_V;

    /* (a) the applier entry and its continuation are the bytes we analysed */
    if (peek32(PP_VIS_ENTRY) == 0u) return PP_REF_VIS_SITE;
    if (peek32(PP_VIS_ENTRY) != PP_VIS_ORIG) {
        /* already ours?  then this is an idempotent re-install, not a refusal */
        if (dec_bw((const u8 *)PP_VIS_ENTRY, PP_VIS_ENTRY) == PP_STUB_V_BASE
            && peek16(PP_VIS_CONT) == PP_VIS_CONT_W0) {
            pp_st[PP_INSTALLED] = 1u;
            return PP_OK;
        }
        return PP_REF_VIS_SITE;
    }
    if (peek16(PP_VIS_CONT) != PP_VIS_CONT_W0) return PP_REF_VIS_SITE;

    /* (b) the setter entry and its continuation */
    if (peek32(PP_SRC_ENTRY) != PP_SRC_ORIG) {
        if (dec_bw((const u8 *)PP_SRC_ENTRY, PP_SRC_ENTRY) == PP_STUB_S_BASE
            && peek16(PP_SRC_CONT) == PP_SRC_CONT_W0) {
            pp_st[PP_INSTALLED] = 1u;
            return PP_OK;
        }
        return PP_REF_SRC_SITE;
    }
    if (peek16(PP_SRC_CONT) != PP_SRC_CONT_W0) return PP_REF_SRC_SITE;

    /* (c) the builder still calls the applier entry (otherwise patching it is pointless) */
    if (peek32(PP_BUILDER_CALL) != PP_BUILDER_W0) return PP_REF_BUILDER;

    /* (d) the blob is the shape the offsets claim.  Three independent checks make the
     *     stub a checked artefact instead of "some bytes that compiled":
     *       - its replay bytes ARE the displaced firmware instructions (same u32),
     *       - its b.w, decoded at the stub's own address, lands on the analysed
     *         continuation (this is also what proves the blob was assembled for
     *         0x03E9F0C8: a blob built for another base fails the decode),
     *       - the hook literal really sits at +0x18.
     *     If stub_pin.S and this header ever disagree, install() refuses here. */
    if (vlen != PP_STUB_LEN || slen != PP_STUB_LEN) return PP_REF_BLOB;
    if (!(hook_val & 1u)) return PP_REF_BLOB;                 /* Thumb bit, rules 9 */
    if (peek32((u32)blob_v + 0x10u) != PP_VIS_ORIG) return PP_REF_BLOB;
    if (peek32((u32)blob_s + 0x10u) != PP_SRC_ORIG) return PP_REF_BLOB;
    if (dec_bw(blob_v + 0x14u, PP_STUB_V_BASE + 0x14u) != PP_VIS_CONT) return PP_REF_BLOB;
    if (dec_bw(blob_s + 0x14u, PP_STUB_S_BASE + 0x14u) != PP_SRC_CONT) return PP_REF_BLOB;

    /* (e) the 56 B are free, or verifiably our own leftovers from an earlier flight
     *     (the camera's power-off does not clear this RAM -- the bug L2 hit). */
    for (i = 0; i < PP_STUB_LEN; i++) {
        if (peek8(PP_STUB_V_BASE + i) != PP_FILL) {
            if (slot_is_ours(PP_STUB_V_BASE, blob_v, vlen)) { slot_fill(PP_STUB_V_BASE, PP_STUB_LEN); pp_st[PP_CLEANED] = 1u; break; }
            return PP_REF_STUB_SLOT;
        }
    }
    for (i = 0; i < PP_STUB_LEN; i++) {
        if (peek8(PP_STUB_S_BASE + i) != PP_FILL) {
            if (slot_is_ours(PP_STUB_S_BASE, blob_s, slen)) { slot_fill(PP_STUB_S_BASE, PP_STUB_LEN); pp_st[PP_CLEANED] = 1u; break; }
            return PP_REF_STUB_SLOT;
        }
    }

    /* (f) encode both patches and prove the encoder round-trips before touching code */
    if (enc_bw(PP_VIS_ENTRY, PP_STUB_V_BASE, bv)) return PP_REF_ENC;
    if (enc_bw(PP_SRC_ENTRY, PP_STUB_S_BASE, bs)) return PP_REF_ENC;
    if (dec_bw(bv, PP_VIS_ENTRY) != PP_STUB_V_BASE) return PP_REF_ENC;
    if (dec_bw(bs, PP_SRC_ENTRY) != PP_STUB_S_BASE) return PP_REF_ENC;

    /* (g) stubs, then icache, then the sites (order matters: never branch to bytes that
     *     are not there yet) */
    if (put_stub(PP_STUB_V_BASE, blob_v, vlen, hook_val)) { slot_fill(PP_STUB_V_BASE, PP_STUB_LEN); return PP_REF_READBACK; }
    if (put_stub(PP_STUB_S_BASE, blob_s, slen, hook_val)) {
        slot_fill(PP_STUB_S_BASE, PP_STUB_LEN);
        slot_fill(PP_STUB_V_BASE, PP_STUB_LEN);
        return PP_REF_READBACK;
    }
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)PP_STUB_V_BASE, 2u * PP_STUB_LEN);
    ((void (*)(void))FW_ICACHE_INVAL)();

    for (i = 0; i < 4u; i++) poke8(PP_VIS_ENTRY + i, bv[i]);
    for (i = 0; i < 4u; i++) poke8(PP_SRC_ENTRY + i, bs[i]);
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)PP_VIS_ENTRY, 4u);
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)PP_SRC_ENTRY, 4u);
    ((void (*)(void))FW_ICACHE_INVAL)();

    /* (h) read back; on any mismatch restore BOTH sites and wipe both stubs */
    why = PP_OK;
    if (peek32(PP_VIS_ENTRY) != ((u32)bv[0] | ((u32)bv[1] << 8) | ((u32)bv[2] << 16) | ((u32)bv[3] << 24))) why = PP_REF_READBACK;
    if (peek32(PP_SRC_ENTRY) != ((u32)bs[0] | ((u32)bs[1] << 8) | ((u32)bs[2] << 16) | ((u32)bs[3] << 24))) why = PP_REF_READBACK;
    if (peek32(PP_STUB_V_BASE + PP_STUB_HOOK_OFF) != hook_val) why = PP_REF_READBACK;
    if (peek32(PP_STUB_S_BASE + PP_STUB_HOOK_OFF) != hook_val) why = PP_REF_READBACK;
    if (why) {
        planepin_uninstall();
        pp_st[PP_WHY] = why;
        return why;
    }
    pp_st[PP_INSTALLED] = 1u;
    pp_st[PP_WHY] = 0u;
    return PP_OK;
}

/* novahold_pin integration: the ORIGINAL planepin_uninstall() also filled all 104 B of the borrowed
 * padding with 0xFF.  That is exactly the "wipe the trampoline on release" bug that was measured on
 * DISPHOLD on 2026-12-06 (4 unicorn assertions failed: the release runs *through* those bytes).
 * In this tree the release only restores the two entry instructions; the leftover stubs are
 * recognised and cleaned by NOVAHOLD_PIN's install-time SLOT PROTOCOL (novahold_pin.c), which
 * compares each 48/28/28 B segment byte-for-byte against the enumerated shapes. */
void planepin_uninstall(void)
{
    u8 o[4];

    pp_st[PP_ARMED] = 0u;

    if (dec_bw((const u8 *)PP_VIS_ENTRY, PP_VIS_ENTRY) == PP_STUB_V_BASE) {
        o[0] = (u8)PP_VIS_ORIG; o[1] = (u8)(PP_VIS_ORIG >> 8);
        o[2] = (u8)(PP_VIS_ORIG >> 16); o[3] = (u8)(PP_VIS_ORIG >> 24);
        if (peek16(PP_VIS_CONT) == PP_VIS_CONT_W0) {
            u32 i;
            for (i = 0; i < 4u; i++) poke8(PP_VIS_ENTRY + i, o[i]);
        }
    }
    if (dec_bw((const u8 *)PP_SRC_ENTRY, PP_SRC_ENTRY) == PP_STUB_S_BASE) {
        o[0] = (u8)PP_SRC_ORIG; o[1] = (u8)(PP_SRC_ORIG >> 8);
        o[2] = (u8)(PP_SRC_ORIG >> 16); o[3] = (u8)(PP_SRC_ORIG >> 24);
        if (peek16(PP_SRC_CONT) == PP_SRC_CONT_W0) {
            u32 i;
            for (i = 0; i < 4u; i++) poke8(PP_SRC_ENTRY + i, o[i]);
        }
    }
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)PP_VIS_ENTRY, 4u);
    ((void (*)(void *, u32))FW_DCACHE_CLEAN)((void *)PP_SRC_ENTRY, 4u);
    ((void (*)(void))FW_ICACHE_INVAL)();

    /* NO slot_fill() here: the borrowed padding keeps this flight's two stubs.  Clearing it while
     * a core may still be executing one of them is a guaranteed crash; the next install cleans. */
    pp_st[PP_INSTALLED] = 0u;
}

const volatile u32 *planepin_state(void) { return pp_st; }
