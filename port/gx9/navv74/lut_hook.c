/* lut_hook.c -- see lut_hook.h.  Freestanding; integer only; no file I/O on the hook path.
 *
 * navv20 (this file): the hook is installed at TWO firmware branches that both enter the same
 * LUT apply 0x0403E990:
 *   0x0403F31E  bl 0x0403E990   (dispatcher / live view; LR at apply = 0x0403F322)
 *   0x0403F7B6  b.w 0x0403E990  (alternate fixed image; the caller's LR 0x0403E07A is still live
 *                                because the function ends with a tail call after pop {..,lr})
 * Both are pointed at the same 8-byte trampoline; the relay is lut_relay.S (NOT this file) and it
 * decides by LR which path it came from.  The relay has no stack frame, no local variables and no
 * `bl` -- that is a hard requirement (the apply hook's stack is tiny; a previous attempt with
 * locals froze the menu).  install()/release() here only manage the two sites and the trampoline.
 */
#include "lut_hook.h"
#include "lut3d_lite.h"
#include "smp_sync.h"
#include "lut9.h"          /* navv21: upstream lutc.c arithmetic (byte-exact port)              */
#include "lut_str.h"       /* navv21: rung -> packed table (the mix rule)                        */
#include "lut_cfg.h"       /* navv21: the rung on the card (a:\NOVAUI.CFG)                     */

/* --------------------------------------------------------------------------- constants */
#define LUT_SITE_CONT_DELTA LUT_CONT_DELTA

/* --------------------------------------------------------------------------- state */
/* The globals below are read by lut_relay.S, so they have external linkage and stable names. */
u8  g_lut3d_ready;                  /* identity table generated, originals captured            */
u8  g_lut3d_card_ok;                /* a:\NOVALUT.BIN parsed and validated                     */
u8  g_lut3d_card_why;               /* LUT_OK / LUT_WHY_FILE / LUT_WHY_SIZE / LUT_WHY_TABLE     */
u8  g_lut3d_on;                     /* menu: LUT on                                             */
u8  g_lut3d_sel;                    /* menu: 0 = identity, 1 = card                             */
u8  g_lut3d_probe_only;             /* 1 = observe-only relay (LUTPROBE=1, LUTHOOK=0)           */
u8  g_lut3d_lr_on;                  /* 1 = keep the distinct-LR ring (LUTPROBE=1)               */
u8  g_touched;                      /* menu wrote at least one live section                     */
u8  g_patched;                      /* site A currently holds OUR BL                            */
u8  g_patched2;                     /* site B currently holds OUR B.W                           */
u8  g_hook_ok;                      /* a LUT hook is armed in this flight                       */
u8  g_why;                          /* last install code                                        */
u8  g_rel;                          /* last release code                                        */

/* counters (apbl= is g_lut3d_writes, apfix= is g_lut3d_apfix) */
u32 g_lut3d_live_sec;               /* navv68 v2: r0 of the last relay entry (the live section) */
u8  g_lut3d_factory;                /* navv68 B: the hook stays, the relay writes flags/mode 0 */
u32 g_lut3d_frames;
u32 g_lut3d_writes;
u32 g_lut3d_apfix;
u32 g_lut3d_skips;                  /* navv61: node copies the relay fast path avoided */

/* the LR ring (LUTPROBE): up to 8 distinct apply LRs.  ring[9]/[10] are padding so a one-slot
 * SMP race can never write past the array.  Diagnostic only. */
u32 g_lut3d_lr_ring[10];
u32 g_lut3d_lr_n;
/* navv35 F3: LR of the FIRST apply this flight saw (latched in lut_relay.S, one store ever).
 * Diagnostic only -- the relay's control flow does not read it back. */
u32 g_lut3d_lr_first;

/* relay-facing state: the prepared tables and the serial each one carries */
u16 g_lut3d_pack[2][LUT3D_PACKED_U16] __attribute__((aligned(4)));
u32 g_lut3d_serial[2] = { 0x4E564C31u, 0u };   /* "NVL1" identity; card file's serial + nonce    */

/* navv74: what the relay actually copies from.  A switch is two stores here instead of a 2 916-byte
 * copy into g_lut3d_pack[1]; see lut_hook.h.  All three are read by lut_relay.S by name. */
u32 g_lut3d_live_pack;
u32 g_lut3d_live_serial;
u8  g_lut3d_repaint;

u32 lut3d_relay(u8 *sec);           /* lut_relay.S; its address is the trampoline literal        */

static u32 g_menu_writes;

static u8  g_id_lut[LUT3D_NODES * 3];
static u8  g_file[LUT_FILE_LEN];

/* navv21: the strength rung.  g_lut3d_card_pack is the PURE card table (a:\NOVALUT.BIN, hardware
 * order); g_lut3d_pack[1] is the EFFECTIVE table for the rung in force and is what the relay and
 * lut3d_menu_apply() read, so nothing below the menu has to know strength exists. */
static u16 g_lut3d_card_pack[LUT3D_PACKED_U16];
static u32 g_lut3d_card_serial;
static u8  g_lut3d_str = LUT_STR_DEFAULT;      /* rung; 4 = 100% = navv20's behaviour by default */
static u8  g_lut3d_str_src;                    /* 0 = default, 1 = read from a:\NOVAUI.CFG      */
static u32 g_lut3d_str_sets;                   /* how many times set() rebuilt the table         */

/* navv35 F1: what the firmware believes it last UPLOADED, read once at lut3d_init() from
 * LUT_SIG_SHADOW[unit*8] (two units x 8 bytes).  g_lut3d_nonce is a per-flight seed; the card
 * table's low 24 serial bits are xored with it and then nudged until the resulting signature
 * differs (under the firmware's own compare rule) from BOTH shadows.  Effect: even when the mode
 * table already says 7, the gate's "signature changed" test is 1 on the first apply. */
static u8  g_lut3d_shadow[2][8];
static u8  g_lut3d_shadow_ok;
static u32 g_lut3d_nonce;
static u32 g_lut3d_nonce_steps;
/* navv35 F1 arming: the CALLER decides whether this flight takes the nonce.  The delivery card is
 * an AWAY card (the first-boot-invisible-LUT bug is the pass-through flight's), and an AWAY=0
 * flight must stay navv31's BYTE FOR BYTE -- including the LUT signature a menu confirm writes.
 * So navanav entry() calls lut3d_set_nonce(cfg.away) before lut3d_init(); with it at 0 the serial,
 * the shadow read and the log's lutnonce= are all navv31's (lutshadowok=0 says why). */
static u8  g_lut3d_nonce_on;
/* navv61: the SECOND apply site (fixed image / playback) is opt-in.  Default 0 = only LUT_SITE is
 * patched, the fixed-image branch keeps its factory bytes and the relay never runs there.  See
 * lut_hook.h for why (the 2026-12-13 playback grid lines + the JPEG already carrying the LUT). */
static u8  g_site2_on;
/* navv61: the relay fast path (write once until the camera changes the section) is an AWAY-flight
 * optimisation ONLY.  An AWAY=0 flight keeps navv50's exact per-apply writes and counters, which is
 * what makes its log byte-identical (test F).  The relay reads this byte by name.
 * navv65: there is no AWAY in this payload, so entry() enables it explicitly -- the section is
 * armed once and then only rewritten when the camera's own apply changed flags/mode/signature. */
u8  g_lut3d_fast;

static void lut3d_str_refresh(void);
static void lut3d_nonce_apply(u32 serial_in, u32 *serial_out);

typedef struct { u32 unit, flags, value, mode; u8 sig[8]; } lut_orig_t;
static lut_orig_t g_orig[2][2];                 /* [kind][idx 0/1]                              */

/* --------------------------------------------------------------------------- helpers */
static u32 ro_u32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}
static u16 ro_u16(const u8 *p) { return (u16)((u16)p[0] | ((u16)p[1] << 8)); }
static void wr_u32(u8 *p, u32 v)
{
    p[0] = (u8)v; p[1] = (u8)(v >> 8); p[2] = (u8)(v >> 16); p[3] = (u8)(v >> 24);
}

static u32 crc32(const u8 *p, u32 n)
{
    u32 c = 0xFFFFFFFFu, i, k;
    for (i = 0; i < n; i++) {
        c ^= (u32)p[i];
        for (k = 0; k < 8u; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    }
    return ~c;
}

/* section pointer of a known image slot */
static u8 *slot_sec(u32 kind, u32 idx)
{
    u32 base = kind ? LUT_IMG1_BASE : LUT_IMG0_BASE;
    return (u8 *)(base + idx * LUT_IMG_STRIDE + LUT_SEC_OFF);
}

static u32 sec_ok(u32 a)
{
    if (a & 3u) return 0;
    if (a < 0x04000000u || a >= 0x40000000u) return 0;
    return 1;
}

/* Thumb-2 BL: same immediate as B.W, second halfword base 0xD000 instead of 0x9000. */
static int enc_bl(u32 at, u32 to, u8 out[4])
{
    int off = (int)((to & ~1u) - (at + 4u));
    u32 o;
    u16 h1, h2;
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

/* Thumb-2 B.W (unconditional, T4): identical immediate; second halfword base 0x9000.  Used for
 * 0x0403F7B6, where the displaced instruction is a tail branch (a BL there would destroy the
 * caller's LR 0x0403E07A, which is exactly the value the relay must see). */
static int enc_bw(u32 at, u32 to, u8 out[4])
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

/* decode a BL/B.W's target address (only used to recognise OUR patch / adopt it).  The J1/J2/imm11
 * fields are shared by both encodings; bits 15:14 and 12 are not part of the offset. */
static u32 dec_branch(u32 at, u32 word)
{
    u32 h1 = word & 0xFFFFu, h2 = (word >> 16) & 0xFFFFu;
    u32 s = (h1 >> 10) & 1u;
    u32 j1 = (h2 >> 13) & 1u, j2 = (h2 >> 11) & 1u;
    u32 i1 = (~(j1 ^ s)) & 1u, i2 = (~(j2 ^ s)) & 1u;
    u32 imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FFu) << 12) | ((h2 & 0x7FFu) << 1);
    if (s) imm |= 0xFE000000u;                 /* sign-extend the 25-bit offset from bit 24 */
    return (u32)(at + 4u + imm);
}

/* the trampoline's expected bytes with the CURRENT build's relay literal */
u32 lut3d_stub_bytes(u8 out[LUT_STUB_LEN])
{
    u32 relay = ((u32)(void *)&lut3d_relay) | 1u;
    wr_u32(out + 0, LUT_STUB_W0);
    wr_u32(out + 4, relay);
    return LUT_STUB_LEN;
}

u32 lut3d_site_word(u32 *word)
{
    u8 bl[4];
    if (enc_bl(LUT_SITE, LUT_STUB, bl)) return 0;
    *word = ro_u32(bl);
    return 1;
}

u32 lut3d_site2_word(u32 *word)
{
    u8 bw[4];
    if (enc_bw(LUT_SITE2, LUT_STUB, bw)) return 0;
    *word = ro_u32(bw);
    return 1;
}

static u32 stub_is_ours(void)
{
    u8 want[LUT_STUB_LEN];
    u32 i, relay;
    if (p_peek32(LUT_STUB) != LUT_STUB_W0) return 0;
    relay = p_peek32(LUT_STUB + 4);
    if (!(relay & 1u)) return 0;
    /* the literal must point into THIS payload's 1 MiB window; a stale literal from another
     * build is not "ours" and must not be silently kept. */
    if (relay < 0x00A13001u || relay >= 0x00B13001u) return 0;
    (void)lut3d_stub_bytes(want);
    for (i = 0; i < 4u; i++) if (p_peek8(LUT_STUB + i) != want[i]) return 0;
    return 1;
}

u32 lut_hook_slot_matches(void)
{
    u32 i;
    for (i = 0; i < LUT_STUB_LEN; i++) if (p_peek8(LUT_STUB + i) != 0xFFu) break;
    if (i == LUT_STUB_LEN) return 1u;                  /* free */
    return stub_is_ours();
}

u32 lut3d_ready(void) { return g_lut3d_ready ? 1u : 0u; }
u32 lut3d_card_ok(void) { return g_lut3d_card_ok ? 1u : 0u; }
u32 lut3d_card_reason(void) { return g_lut3d_card_why; }
u32 lut3d_card_serial(void) { return g_lut3d_serial[1]; }
u32 lut3d_hook_active(void) { return g_hook_ok ? 1u : 0u; }
u32 lut3d_hook_why(void) { return g_why; }
u32 lut3d_hook_rel(void) { return g_rel; }
u32 lut3d_relay_frames(void) { return g_lut3d_frames; }
u32 lut3d_relay_writes(void) { return g_lut3d_writes; }
u32 lut3d_relay_apfix(void) { return g_lut3d_apfix; }
u32 lut3d_relay_skips(void) { return g_lut3d_skips; }
u32 lut3d_probe_only(void) { return g_lut3d_probe_only ? 1u : 0u; }
u32 lut3d_lr_count(void) { return g_lut3d_lr_n > 8u ? 8u : g_lut3d_lr_n; }
u32 lut3d_lr_at(u32 i) { return i < 8u ? g_lut3d_lr_ring[i] : 0u; }
u32 lut3d_menu_writes(void) { return g_menu_writes; }
void lut3d_menu_state(u32 *on, u32 *sel) { *on = g_lut3d_on; *sel = g_lut3d_sel; }

/* ---- navv35 F1/F3: signature + shadow + first-LR read-back, for the log and the tests --------- */
u32 lut3d_serial_of(u32 sel) { return g_lut3d_serial[sel ? 1u : 0u]; }
void lut3d_sig_bytes_of(u32 sel, u8 out[8])
{
    lut3d_sig_bytes(out, g_lut3d_serial[sel ? 1u : 0u]);
}
void lut3d_shadow_bytes(u32 unit, u8 out[8])
{
    u32 i, u = unit > 1u ? 1u : unit;
    for (i = 0; i < 8u; i++) out[i] = g_lut3d_shadow_ok ? g_lut3d_shadow[u][i] : 0u;
}
u32 lut3d_shadow_ok(void) { return g_lut3d_shadow_ok ? 1u : 0u; }
u32 lut3d_nonce(void) { return g_lut3d_nonce; }
void lut3d_set_nonce(u32 on) { g_lut3d_nonce_on = on ? 1u : 0u; }
void lut3d_site2_enable(u32 on) { g_site2_on = on ? 1u : 0u; }
u32 lut3d_site2_enabled(void) { return g_site2_on ? 1u : 0u; }
void lut3d_fast_enable(u32 on) { g_lut3d_fast = on ? 1u : 0u; }
u32 lut3d_nonce_on(void) { return g_lut3d_nonce_on ? 1u : 0u; }
u32 lut3d_nonce_steps(void) { return g_lut3d_nonce_steps; }
u32 lut3d_lr_first(void) { return g_lut3d_lr_first; }

/* --------------------------------------------------------------------------- navv21: strength */
u32 lut3d_strength(void) { return (u32)g_lut3d_str; }
u32 lut3d_strength_pct(void) { return lut_str_pct((u32)g_lut3d_str); }
u32 lut3d_strength_src(void) { return (u32)g_lut3d_str_src; }
u32 lut3d_strength_sets(void) { return g_lut3d_str_sets; }

u32 lut3d_strength_set(u32 rung)
{
    if (!g_lut3d_ready) lut3d_init();
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    if (!lut_str_valid(rung)) return LUT_WHY_RUNG;
    if (!g_lut3d_card_ok) return LUT_WHY_NOCARD;       /* no card table: nothing to mix          */
    g_lut3d_str = (u8)rung;
    lut3d_str_refresh();
    g_lut3d_str_sets++;
    return LUT_OK;
}

const u16 *lut3d_pack_table(u32 sel)
{
    if (!g_lut3d_ready) lut3d_init();
    return g_lut3d_pack[sel ? 1u : 0u];
}

void lut3d_relay_config(u32 engine, u32 lr_probe)
{
    g_lut3d_lr_on = lr_probe ? 1u : 0u;
    g_lut3d_probe_only = (lr_probe && !engine) ? 1u : 0u;
    g_lut3d_lr_n = 0u;
}

/* --------------------------------------------------------------------------- init */
static void capture_orig(void)
{
    u32 k, i, j;
    for (k = 0; k < 2u; k++)
        for (i = 0; i < 2u; i++) {
            u8 *sec = slot_sec(k, i);
            g_orig[k][i].unit = p_peek32((u32)(void *)sec);
            g_orig[k][i].flags = p_peek8((u32)(void *)(sec + 0x04));
            g_orig[k][i].value = p_peek16((u32)(void *)(sec + 0x06));
            g_orig[k][i].mode = p_peek32((u32)(void *)(sec + 0x08));
            for (j = 0; j < 8u; j++) g_orig[k][i].sig[j] = p_peek8((u32)(void *)(sec + LUT3D_SIG_OFF + j));
        }
}

/* navv35 F1: read the firmware's per-unit "already uploaded" signature.  Pure reads of a fixed
 * firmware RAM address (4-aligned, inside the 0x04000000..0x40000000 window the payload already
 * reads sections and keys from).  Returns 1 when both units were read. */
static u32 shadow_read(void)
{
    u32 u, i, a, ok = 1u;
    for (u = 0; u < 2u; u++) {
        a = LUT_SIG_SHADOW + u * 8u;
        if (a & 3u) { ok = 0u; break; }
        if (a < 0x04000000u || a >= 0x40000000u) { ok = 0u; break; }
        for (i = 0; i < 8u; i++) g_lut3d_shadow[u][i] = p_peek8(a + i);
    }
    g_lut3d_shadow_ok = ok;
    return ok;
}

/* navv35 F1: this flight's nonce.  p_ticks() (ms since boot at lut3d_init) is the seed -- it
 * differs between boots on the camera, where card/UI bring-up has millisecond jitter; the mix
 * makes the low bits independent of the tick's low bits.  CORRECTNESS DOES NOT DEPEND ON THE SEED
 * DIFFERING between boots: the shadow rule below forces a difference from what the firmware thinks
 * it already has, whatever the seed is. */
static u32 nonce_seed(void)
{
    u32 t;
    if (g_lut3d_nonce) return g_lut3d_nonce;
    t = p_ticks();
    t ^= t >> 16; t *= 0x7FEB352Du;
    t ^= t >> 15; t *= 0x846CA68Bu;
    t ^= t >> 16;
    if (!t) t = 0x9E3779B9u;                 /* p_ticks()==0 must not mean "no nonce" */
    g_lut3d_nonce = t;
    return t;
}

/* navv35 F1: choose the low 24 bits of `serial` so the signature differs from both shadows in the
 * bytes 0x0423C628 compares.  Only bytes 0..2 move: byte 3 stays 'L', u16@4 stays
 * 0x5800|serial>>24 (the rung encoding) and u16@6 stays "3L".  The rung's high byte is preserved
 * exactly, so lut3d_sig_serial() still decodes the card identity.
 * The +1 nudge runs at most three times: only the two shadow values can collide with a candidate. */
static void lut3d_nonce_apply(u32 serial_in, u32 *serial_out)
{
    u8 cand[8];
    u32 low, hi, tries;
    g_lut3d_nonce_steps = 0u;
    if (!g_lut3d_nonce_on) { *serial_out = serial_in; return; }   /* AWAY=0: navv31's exact serial */
    low = (serial_in & 0x00FFFFFFu) ^ (nonce_seed() & 0x00FFFFFFu);
    hi = serial_in & 0xFF000000u;
    for (tries = 0; tries < 4u; tries++) {
        u32 clash = 0u;
        lut3d_sig_bytes(cand, hi | low);
        if (g_lut3d_shadow_ok) {
            u32 u;
            for (u = 0; u < 2u; u++)
                if (lut3d_sig_equal(cand, g_lut3d_shadow[u])) clash = 1u;
        }
        if (!clash) break;
        low = (low + 1u) & 0x00FFFFFFu;
        g_lut3d_nonce_steps++;
    }
    if (tries == 4u) low = (low ^ 0x000001u) & 0x00FFFFFFu;   /* unreachable; never publish a clash */
    *serial_out = hi | low;
}

/* navv21: rebuild the effective card table for the rung in force.  Called once after parse_card()
 * and on every strength change; it never touches a section.  navv35: the serial handed to the
 * relay passes through the per-flight nonce, so the low 24 bits are not the card file's any more. */
static void lut3d_str_refresh(void)
{
    u32 s = 0u;
    if (!g_lut3d_card_ok) return;
    lut_str_build(g_lut3d_card_pack, (u32)g_lut3d_str, g_lut3d_card_serial,
                  g_lut3d_pack[1], &s);
    lut3d_nonce_apply(s, &g_lut3d_serial[1]);
}

/* navv39: the path of the look the film grid selects.  ONE mutable buffer instead of twelve
 * literals: a:\NOVALU<n>.BIN, n written before every read (n is 0..11, so the name is one OR two
 * digits; "NOVALU10.BIN" is a legal 8.3 name). */
static char g_lookpath[16];
static void lut3d_look_path(u32 look)
{
    static const char pre[] = "a:\\NOVALU";
    static const char suf[] = ".BIN";
    u32 n = 0, i;
    for (i = 0; pre[i]; i++) g_lookpath[n++] = pre[i];
    if (look >= 10u) g_lookpath[n++] = (char)('0' + (int)(look / 10u));
    g_lookpath[n++] = (char)('0' + (int)(look % 10u));
    for (i = 0; suf[i]; i++) g_lookpath[n++] = suf[i];
    g_lookpath[n] = 0;
}

/* Read and validate ONE NOVALUT-format file into `dst`.  The file is fully checked
 * (magic / header / CRC / node ranges) BEFORE `dst` is written, so a bad NOVALU<n>.BIN leaves
 * the table that is already applied exactly as it was -- the menu can then say "no look file"
 * without the picture changing.
 *
 * navv68 split the destination out of this function: the hold task switches between twelve packs
 * that entry() preloaded, so the packer must be able to fill a caller's buffer (and hand back the
 * FILE's serial) without going through g_lut3d_card_pack.  parse_file() below is the old
 * single-table entry point, byte-for-byte behaviour. */
static u32 parse_file_into(const char *path, u16 *dst, u32 *serial_out)
{
    u32 i, nodes, crc, want, w0, w1;
    if (!dst || !serial_out) return LUT_WHY_INIT;
    if (p_file_read(path, g_file, (u32)sizeof g_file) != (int)LUT_FILE_LEN) return LUT_WHY_FILE;
    if (g_file[0] != 'N' || g_file[1] != 'V' || g_file[2] != 'L' || g_file[3] != 'U' ||
        g_file[4] != 'T' || g_file[5] != 'B' || g_file[6] != 'I' || g_file[7] != 'N') return LUT_WHY_SIZE;
    if (ro_u16(g_file + 8) != 1u) return LUT_WHY_SIZE;                 /* version */
    if (ro_u16(g_file + 10) != LUT_FILE_HDR) return LUT_WHY_SIZE;
    nodes = ro_u32(g_file + 12);
    if (nodes != LUT3D_NODES) return LUT_WHY_SIZE;
    if (ro_u32(g_file + 16) != LUT3D_MODE_CUSTOM) return LUT_WHY_SIZE;
    if (ro_u32(g_file + 20) != LUT3D_FLAGS_FULL) return LUT_WHY_SIZE;
    crc = ro_u32(g_file + 28);
    want = crc32(g_file + LUT_FILE_HDR, LUT3D_PACKED_BYTES);
    if (crc != want) return LUT_WHY_SIZE;
    for (i = 0; i < LUT3D_NODES; i++) {                 /* same predicate as lut3d_packed_valid,
                                                         * but on the file: nothing is written yet */
        w0 = ro_u16(g_file + LUT_FILE_HDR + 4u * i);
        w1 = ro_u16(g_file + LUT_FILE_HDR + 4u * i + 2u);
        if (w0 > LUT3D_NODE_MAX0 || w1 > LUT3D_NODE_MAX1) return LUT_WHY_TABLE;
    }
    for (i = 0; i < LUT3D_PACKED_U16; i++)
        dst[i] = ro_u16(g_file + LUT_FILE_HDR + 2u * i);
    *serial_out = ro_u32(g_file + 24);
    return LUT_OK;
}

static u32 parse_file(const char *path)
{
    u32 serial = 0u;
    u32 rc = parse_file_into(path, g_lut3d_card_pack, &serial);
    if (rc == LUT_OK) g_lut3d_card_serial = serial;
    return rc;
}

static u32 parse_card(void)
{
    return parse_file(LUT_FILE_PATH);
}

/* --------------------------------------------------------------------------- navv68: RAM packs */
/* One-time setup for a caller that preloads its tables and never reads the card from its task.
 * Same shadow read as lut3d_init() (the nonce must know what the camera last uploaded), NO file
 * access, and the rung is fixed at 4 (100%: a look shows the look, exactly like look_commit). */
void lut3d_ram_init(void)
{
    if (g_lut3d_ready) return;
    lut3d_identity_lut(g_id_lut);
    lut3d_pack(g_lut3d_pack[0], g_id_lut);
    g_lut3d_serial[0] = 0x4E564C31u;
    g_lut3d_card_why = (u8)LUT_OK;
    g_lut3d_card_ok = 0u;               /* until a real pack is committed                     */
    g_lut3d_str = LUT_STR_STEPS - 1u;   /* 4: the look's own table, no strength mix           */
    g_lut3d_str_src = 0u;
    if (g_lut3d_nonce_on) (void)shadow_read();
    else g_lut3d_shadow_ok = 0u;
    g_lut3d_ready = 1u;
}

/* Read + validate a:\NOVALU<look>.BIN into `packed`; `*serial` gets the file's own card serial.
 * I/O ONLY (plus the shared 2 948-byte g_file buffer) -- this runs in entry(), never in the task. */
u32 lut3d_look_preload(u32 look, u16 *packed, u32 *serial)
{
    if (look >= 12u) return LUT_WHY_LOOK;
    if (!packed || !serial) return LUT_WHY_INIT;
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    lut3d_look_path(look);
    return parse_file_into(g_lookpath, packed, serial);
}

/* Make a preloaded pack the table the RELAY will write.  RAM ONLY: no section store, no firmware
 * call, no file.  The next entry through the patch at LUT_SITE gets the live section pointer in r0
 * and paints it with this pack + this (nonce'd) serial.  Changing the serial is what defeats the
 * relay's write-once fast path on a switch: the section still carries the previous look's
 * signature, so the mismatch sends it down .Lwrite. */
u32 lut3d_live_serial_prepare(u32 file_serial)
{
    u32 s = 0u;
    lut3d_nonce_apply(file_serial, &s);
    return s;
}

/* Make a preloaded pack the table the RELAY will write.  RAM ONLY: no section store, no firmware
 * call, no file.  The next entry through the patch at LUT_SITE gets the live section pointer in r0
 * and paints it with this pack + this (nonce'd) serial.  Changing the serial is what defeats the
 * relay's write-once fast path on a switch: the section still carries the previous look's
 * signature, so the mismatch sends it down .Lwrite.
 *
 * navv74: the payload's switch no longer calls this (the relay points g_lut3d_live_pack straight at
 * the selected holding pack).  It is kept as the menu path's entry point and as the reference for
 * what a "commit" means; the extra two stores keep the relay's source consistent if it is called. */
u32 lut3d_live_commit(const u16 *packed, u32 serial)
{
    u32 i;
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    if (!packed) return LUT_WHY_INIT;
    for (i = 0; i < LUT3D_PACKED_U16; i++) g_lut3d_card_pack[i] = packed[i];
    g_lut3d_card_serial = serial;
    g_lut3d_card_ok = 1u;
    g_lut3d_card_why = (u8)LUT_OK;
    g_lut3d_str = LUT_STR_STEPS - 1u;   /* rung 4                                                     */
    g_lut3d_str_sets++;
    lut3d_str_refresh();                /* -> g_lut3d_pack[1] + g_lut3d_serial[1]                     */
    g_lut3d_sel = 1u;
    g_lut3d_on = 1u;
    g_lut3d_live_pack = (u32)g_lut3d_pack[1];
    g_lut3d_live_serial = g_lut3d_serial[1];
    g_lut3d_factory = 0u;
    g_lut3d_repaint = 1u;
    return LUT_OK;
}

void lut3d_init(void)
{
    if (g_lut3d_ready) return;
    lut3d_identity_lut(g_id_lut);
    lut3d_pack(g_lut3d_pack[0], g_id_lut);
    g_lut3d_serial[0] = 0x4E564C31u;
    g_lut3d_card_why = (u8)parse_card();
    g_lut3d_card_ok = (g_lut3d_card_why == LUT_OK) ? 1u : 0u;
    g_lut3d_str = LUT_STR_DEFAULT;
    g_lut3d_str_src = 0u;
    /* navv35 F1: read the firmware's per-unit "already uploaded" signature ONCE, before the first
     * serial is built.  The strength refresh below turns it into a signature the gate cannot call
     * "unchanged".  A read failure (impossible on the analysed firmware, but not assumed) only
     * loses the guarantee -- the nonce still changes the signature every flight.  An AWAY=0 flight
     * does not read it at all: its serial must be navv31's exactly. */
    if (g_lut3d_nonce_on) (void)shadow_read();
    else g_lut3d_shadow_ok = 0u;
    /* navv21: the rung the operator left on the card.  Read only here (i.e. only when a LUT switch
     * asked for this module), so LUTHOOK=0 LUTPROBE=0 still opens no file at all. */
    {
        int r = lut_cfg_read_rung();
        if (r >= 0 && (u32)r < LUT_STR_STEPS) { g_lut3d_str = (u8)r; g_lut3d_str_src = 1u; }
    }
    lut3d_str_refresh();
    capture_orig();
    g_lut3d_ready = 1u;
}

/* navv37 (defect 2): RE-READ a:\NOVALUT.BIN after a failed first attempt.
 *
 * WHY IT EXISTS.  lut3d_init() reads the card table exactly once, at entry, ~3 s before the display
 * pipeline is installed.  The payload runs from the card-mount callback, which is not ordered
 * against the file system being ready, so the FIRST boot after a card insert can open the file
 * before the card has settled -- parse_card() returns LUT_WHY_FILE, the flight runs with no table
 * (awaylut=0) and "the card did nothing", while the second boot reads the same file and works.
 * navv36 had no second attempt.  This is that second attempt, and navanav entry() calls it in a
 * bounded loop ONLY when the first read failed, so the success path is one read exactly as before
 * (every equivalence scenario plants the file and never reaches this code).
 *
 * The card table is rebuilt from scratch (parse_card) and the rung's effective pack + signature are
 * refreshed, so a successful retry is indistinguishable from a first-try success.  A failed retry
 * leaves card_ok=0 and the reason of the LAST attempt, which is what the log prints. */
u32 lut3d_card_reload(void)
{
    if (!g_lut3d_ready) return 0u;
    g_lut3d_card_why = (u8)parse_card();
    g_lut3d_card_ok = (g_lut3d_card_why == LUT_OK) ? 1u : 0u;
    if (g_lut3d_card_ok) lut3d_str_refresh();
    return g_lut3d_card_ok;
}

/* --------------------------------------------------------------------------- probe */
void lut3d_probe(u32 kind, u32 idx, lut_probe_t *out)
{
    u32 a = (u32)(void *)slot_sec(kind, idx);
    u32 i;
    u8 sig[8];
    out->valid = sec_ok(a);
    out->unit = out->flags = out->value = out->mode = out->sig0 = out->sig1 = out->serial = 0;
    if (!out->valid) return;
    out->unit = p_peek32(a);
    out->flags = p_peek8(a + 0x04);
    out->value = p_peek16(a + 0x06);
    out->mode = p_peek32(a + 0x08);
    for (i = 0; i < 8u; i++) sig[i] = p_peek8(a + LUT3D_SIG_OFF + i);
    out->sig0 = ro_u32(sig);
    out->sig1 = ro_u32(sig + 4);
    out->serial = (u32)sig[0] | ((u32)sig[1] << 8) | ((u32)sig[2] << 16) | ((u32)sig[4] << 24);
}

/* --------------------------------------------------------------------------- menu */
u32 lut3d_menu_apply(u32 on, u32 sel)
{
    u32 k;
    if (!g_lut3d_ready) lut3d_init();
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    if (sel > 1u) sel = 0u;
    if (sel == 1u && !g_lut3d_card_ok) return LUT_WHY_NOCARD;
    g_lut3d_on = on ? 1u : 0u;
    g_lut3d_sel = (u8)sel;
    for (k = 0; k < 2u; k++) {
        u8 *sec = slot_sec(k, 0u);
        if (!sec_ok((u32)(void *)sec)) continue;
        if (g_lut3d_on) lut3d_apply_packed(sec, g_lut3d_pack[g_lut3d_sel], g_lut3d_serial[g_lut3d_sel]);
        else lut3d_disable(sec);
        g_touched = 1u;
        g_menu_writes++;
    }
    /* navv60: ONE CLEAN PER SECTION, THEN `dsb sy` -- the barrier the triple-tap's "one section
     * write" rule asks for.
     *
     * The relay's inlined clean (lut_relay.S) already ends in DSB, but this path wrote the section
     * and returned with no barrier at all.  A table still sitting in the writer's D-cache is a
     * table the camera's LUT unit can miss on the next frame -- the "first frame after a switch is
     * garbled / the switch did not take" shape.  One clean per section plus one DSB is cheap and
     * it is the operation the hardware notes ask for (dmb alone is not enough). */
    for (k = 0; k < 2u; k++) {
        u8 *sec = slot_sec(k, 0u);
        if (sec_ok((u32)(void *)sec)) plat_flush(sec, LUT_FIXED_SEC_LEN);
    }
    __asm volatile("dsb sy" ::: "memory");
    /* idx 1 of each kind is left alone: it is the camera's own shadow slot; the probe logs it. */
    return LUT_OK;
}

/* --------------------------------------------------------------------------- navv39: film grid */
/* Apply look `look` (0..7) from a:\NOVALU<look>.BIN: read + validate the file, make its table the
 * PURE card table, rebuild the effective table at rung 4 (100% -- a film card shows the film, not a
 * mix), then hand it to the SAME apply path the two menu rows used.  No new hook, no new firmware
 * address, no direct section store.
 *
 * FAIL-CLOSED: a missing/short/damaged look file returns before anything is copied, so the section
 * and the picture keep the look that is already live; the caller says so in the hint row. */
/* navv43 P0-4: THE CARD HALF AND THE SECTION HALF ARE NOW TWO CALLS.
 *
 * WHY.  On navv42 the whole thing -- p_fopen()/p_fread() of a 2 948 B table, the validate, the
 * rebuild and the section store -- ran inside hook_swap(), i.e. inside the display exchange
 * callback, with no timeout and no task of its own.  A card that stalls there freezes the picture
 * (the operator's 2026-12-12 hang: frozen frame + the write lamp on, battery out).  The split gives
 * the caller a place to put a deadline BETWEEN the two halves:
 *
 *   lut3d_look_load(look)   I/O ONLY.  Opens and reads a:\NOVALU<look>.BIN into the PENDING pack,
 *                           validates it, and touches NOTHING the camera can see: no card_ok, no
 *                           serial, no section store.  A timeout or a bad file is therefore a
 *                           no-op, not a half-applied table.
 *   lut3d_look_commit()     RAM/VIDEO ONLY.  Makes the pending pack THE table (card_ok, rung 4,
 *                           serial) and hands it to the same lut3d_menu_apply(1,1) the menu rows
 *                           use.  It opens no file, so it cannot block on the card.
 *
 * lut3d_look_apply() is the two calls back to back, kept for the boot-time arm path (entry()) and
 * for every caller that is ALREADY in a task context.
 *
 * FAIL-CLOSED: a missing/short/damaged look file returns before anything is copied, so the picture
 * keeps the look that is already live. */
u32 lut3d_look_load(u32 look)
{
    u32 rc;
    if (look >= 12u) return LUT_WHY_LOOK;
    if (!g_lut3d_ready) lut3d_init();
    if (!g_lut3d_ready) return LUT_WHY_INIT;

    lut3d_look_path(look);
    rc = parse_file(g_lookpath);
    if (rc != LUT_OK) {
        if (rc == LUT_WHY_FILE || rc == LUT_WHY_SIZE || rc == LUT_WHY_TABLE)
            g_lut3d_card_why = (u8)rc;      /* remember why, but keep card_ok and the live table */
        return rc;
    }
    return LUT_OK;                           /* read + validated; the live table is untouched */
}

u32 lut3d_look_commit(void)
{
    if (!g_lut3d_ready) return LUT_WHY_INIT;
    g_lut3d_card_why = (u8)LUT_OK;
    g_lut3d_card_ok = 1u;
    g_lut3d_str = 4u;                        /* 100%: the film's own table                      */
    g_lut3d_str_sets++;
    lut3d_str_refresh();
    return lut3d_menu_apply(1u, 1u);         /* arms the section on every known slot            */
}

u32 lut3d_look_apply(u32 look)
{
    u32 rc = lut3d_look_load(look);
    if (rc != LUT_OK) return rc;
    return lut3d_look_commit();
}

/* --------------------------------------------------------------------------- navv68 v2: factory */
/* The FACTORY slot: turn the live section off, then take the 4-byte site back.  Both operations
 * use the pointer/word this payload already owns:
 *   - the section is the r0 the relay captured on its last entry (g_lut3d_live_sec), NEVER a
 *     hard-coded base -- 2026-12-14 hardware proved the hard-coded bases are not the finder's;
 *   - the site word is restored with gx9_code_write(), and the 8-byte trampoline is deliberately
 *     LEFT IN PLACE (the P0 rule: another core may still hold the old branch in its I-cache; wiping
 *     it is the dangerous operation).  With the site restored no path reaches it.
 * Order: stop writing (on=0) -> zero flags/mode -> clean+DSB -> restore site.  A relay entry that
 * slips in between sees on=0 and only forwards apply, so it cannot repaint the section. */
u32 lut3d_live_stop(void)
{
    /* B: do NOT touch LUT_SITE.  g_lut3d_factory makes the next relay entry write flags/mode 0
     * and clean the section, exactly like the fixed-image path.  The task performs no code write,
     * so the 2-byte-aligned site can never be seen half-written by the other core. */
    if (!g_patched) return LUT_REL_READBK;
    g_lut3d_factory = 1u;
    g_lut3d_on = 1u;
    g_lut3d_sel = 0u;
    return LUT_OK;
}

/* Back from factory to a look: drop the factory flag; the next relay entry paints the live pack.
 * The hook is installed once by entry (B invariant); the task never installs/restores it. */
u32 lut3d_live_start(void)
{
    if (!g_patched) return LUT_REL_READBK;
    g_lut3d_factory = 0u;
    g_lut3d_on = 1u;
    return LUT_OK;
}

u32 lut3d_live_sec(void)      { return g_lut3d_live_sec; }
u32 lut3d_hook_installed(void){ return g_patched ? 1u : 0u; }

/* --------------------------------------------------------------------------- hook install */
u32 lut3d_hook_install(void)
{
    u8 stub[LUT_STUB_LEN], bl[4], bw[4];
    u32 sitea, siteb, wa = 0, wb = 0, i, ok;

    /* navv68 v2: NO fallback to lut3d_init().  That function reads a:\\NOVALUT.BIN and
     * a:\\NOVAUI.CFG and captures the hard-coded slots' original headers -- exactly the machinery
     * this build deleted.  The caller MUST call lut3d_ram_init() first; if it forgot, refuse here
     * (fail-closed) instead of silently opening the card from the middle of a hook install. */
    if (!g_lut3d_ready) return g_why = (u8)LUT_WHY_INIT;

    /* (a) site A: the dispatcher's `bl 0x0403E990` and its two neighbours. */
    sitea = p_peek32(LUT_SITE);
    if (p_peek32(LUT_SITE - 6u) != 0x40E4F241u) return g_why = (u8)LUT_WHY_SITE;  /* movw r0,#0x14E4 */
    if (p_peek16(LUT_SITE - 2u) != 0x4420u) return g_why = (u8)LUT_WHY_SITE;      /* add r0,r4       */
    if (p_peek16(LUT_SITE + 4u) != 0x4658u) return g_why = (u8)LUT_WHY_SITE;      /* mov r0,fp       */

    /* (a2) site B: the fixed-image path's `b.w 0x0403E990`, its POP neighbour and the branch
     * target right after it.  A wrong word here means the firmware moved: refuse, write nothing.
     * navv61: SKIPPED BY DEFAULT.  The fixed-image/playback path keeps its factory bytes; the
     * operator's 2026-12-13 "grid lines in playback" flight is why (see lut_hook.h).  A card that
     * spells LUTSITE2=1 restores navv50's two-site behaviour for a bench run. */
    if (g_site2_on) {
        siteb = p_peek32(LUT_SITE2);
        if (p_peek32(LUT_SITE2 - 4u) != LUT_SITE2_PREV) return g_why = (u8)LUT_WHY_SITE2;
        if (p_peek16(LUT_SITE2 + 4u) != LUT_SITE2_NEXT) return g_why = (u8)LUT_WHY_SITE2;
    }

    /* (b) the trampoline slot: 0xFF, or OUR OWN trampoline from a previous flight (adopted). */
    if (p_peek32(LUT_STUB) != 0xFFFFFFFFu && !stub_is_ours())
        return g_why = (u8)LUT_WHY_SLOT;

    /* (c) build and encode both sites; prove each branch decodes back before writing. */
    lut3d_stub_bytes(stub);
    if (ro_u32(stub) != LUT_STUB_W0 || ((ro_u32(stub + 4) & 1u) == 0u))
        return g_why = (u8)LUT_WHY_BLOB;
    if (enc_bl(LUT_SITE, LUT_STUB, bl)) return g_why = (u8)LUT_WHY_ENC;
    wa = ro_u32(bl);
    if (dec_branch(LUT_SITE, wa) != (LUT_STUB | 0u)) return g_why = (u8)LUT_WHY_ENC;
    if (g_site2_on) {
        if (enc_bw(LUT_SITE2, LUT_STUB, bw)) return g_why = (u8)LUT_WHY_ENC;
        wb = ro_u32(bw);
        if (dec_branch(LUT_SITE2, wb) != (LUT_STUB | 0u)) return g_why = (u8)LUT_WHY_ENC;
    }

    /* (d) each site is ORIG, or already OUR branch word (adopted).  Never write foreign bytes. */
    /* navv61: with site B disabled the ONLY acceptable value there is the factory word -- a foreign
     * word is not ours to touch, and ours from a previous flight is restored by this flight's
     * release only if we own it.  Refusing here is fail-closed: nothing is written. */
    if (sitea != LUT_SITE_ORIG && sitea != wa) return g_why = (u8)LUT_WHY_SITE;
    if (!g_site2_on && p_peek32(LUT_SITE2) != LUT_SITE2_ORIG) return g_why = (u8)LUT_WHY_SITE2;
    if (g_site2_on && siteb != LUT_SITE2_ORIG && siteb != wb) return g_why = (u8)LUT_WHY_SITE2;

    /* (e) write the trampoline, read it back. */
    gx9_code_write(LUT_STUB, stub, LUT_STUB_LEN);
    for (i = 0; i < LUT_STUB_LEN; i++)
        if (p_peek8(LUT_STUB + i) != stub[i]) return g_why = (u8)LUT_WHY_READBK;

    /* (f) patch site A, then site B, read each back; a partial write restores both originals. */
    gx9_code_write(LUT_SITE, bl, 4u);
    if (p_peek32(LUT_SITE) != wa) {
        u8 orig[4];
        wr_u32(orig, LUT_SITE_ORIG);
        gx9_code_write(LUT_SITE, orig, 4u);
        return g_why = (u8)LUT_WHY_VERIFY;
    }
    if (g_site2_on) {
        gx9_code_write(LUT_SITE2, bw, 4u);
        if (p_peek32(LUT_SITE2) != wb) {
            u8 orig[4];
            wr_u32(orig, LUT_SITE_ORIG);
            gx9_code_write(LUT_SITE, orig, 4u);
            wr_u32(orig, LUT_SITE2_ORIG);
            gx9_code_write(LUT_SITE2, orig, 4u);
            return g_why = (u8)LUT_WHY_VERIFY;
        }
        g_patched2 = 1u;
    }
    g_patched = 1u;
    g_hook_ok = 1u;
    (void)ok;
    return g_why = LUT_OK;
}

/* --------------------------------------------------------------------------- release */
static u32 restore_sections(void)
{
    u32 k, i, bad = 0;
    if (!g_touched) return 1u;
    for (k = 0; k < 2u; k++) {
        u8 *sec = slot_sec(k, 0u);
        if (!sec_ok((u32)(void *)sec)) { bad++; continue; }
        p_poke8((u32)(void *)(sec + 0x04), (u8)g_orig[k][0].flags);
        p_poke16((u32)(void *)(sec + 0x06), (u16)g_orig[k][0].value);
        p_poke32((u32)(void *)(sec + 0x08), g_orig[k][0].mode);
        for (i = 0; i < 8u; i++) p_poke8((u32)(void *)(sec + LUT3D_SIG_OFF + i), g_orig[k][0].sig[i]);
        if (p_peek32((u32)(void *)(sec + 0x08)) != g_orig[k][0].mode) bad++;
    }
    g_touched = 0u;
    g_lut3d_on = 0u;
    return bad ? 0u : 1u;
}

/* ---- navv22: read-back of the section mode, and the UNINSTALL leftover restore ------------------
 * The report after a release wants the section's mode word as it is NOW and as it was captured at
 * init; the uninstall card wants the standard "off" state even though this flight never ran
 * lut3d_init().  Both are pure reads/writes of the known slot 0 of each kind, the same two slots
 * restore_sections() owns. */
u32 lut3d_section_mode(u32 kind)
{
    u8 *sec;
    if (kind > 1u) return 0u;
    sec = slot_sec(kind, 0u);
    if (!sec_ok((u32)(void *)sec)) return 0u;
    return p_peek32((u32)(void *)(sec + 0x08));
}

/* navv35 F3: the truth the log prints.  A compile-time constant (the old lutflags=/lutmode=) can
 * never answer "did the firmware consume the section?"; a read of the slot the relay writes can. */
u32 lut3d_section_flags(u32 kind)
{
    u8 *sec;
    if (kind > 1u) return 0u;
    sec = slot_sec(kind, 0u);
    if (!sec_ok((u32)(void *)sec)) return 0u;
    return (u32)p_peek8((u32)(void *)(sec + 0x04));
}

u32 lut3d_section_unit(u32 kind)
{
    u8 *sec;
    if (kind > 1u) return 0u;
    sec = slot_sec(kind, 0u);
    if (!sec_ok((u32)(void *)sec)) return 0u;
    return p_peek32((u32)(void *)sec);
}

u32 lut3d_orig_mode(u32 kind)
{
    /* navv26: navv21 renamed the ready flag to g_lut3d_ready; navv22's body said g_ready. */
    if (kind > 1u || !g_lut3d_ready) return 0u;
    return g_orig[kind][0].mode;
}

u32 lut3d_hook_restore_leftover(void)
{
    u8 bl[4];
    u32 word = 0, k, ok = 1u;
    if (enc_bl(LUT_SITE, LUT_STUB, bl) == 0) word = ro_u32(bl);
    if (p_peek32(LUT_SITE) == LUT_SITE_ORIG) {
        /* the hook was never installed on this camera: the sections are the OPERATOR's LUT state,
         * not ours -- put nothing back and switch nothing off. */
        g_rel = (u8)LUT_REL_OK;
        return LUT_REL_OK;
    }
    if (word && p_peek32(LUT_SITE) == word) {
        u8 orig[4];
        wr_u32(orig, LUT_SITE_ORIG);
        gx9_code_write(LUT_SITE, orig, 4u);
        if (p_peek32(LUT_SITE) != LUT_SITE_ORIG) {
            gx9_code_write(LUT_SITE, orig, 4u);
            ok = (p_peek32(LUT_SITE) == LUT_SITE_ORIG) ? 1u : 0u;
        }
        g_patched = 0u;
    } else {
        return LUT_REL_NOTOURS;                 /* somebody else's bytes: never touch them */
    }
    /* the hook WAS ours: the previous flight may have written the sections, so the standard
     * "no 3D LUT" state is flags/value/mode 0 on both known slots. */
    for (k = 0; k < 2u; k++) {
        u8 *sec = slot_sec(k, 0u);
        if (!sec_ok((u32)(void *)sec)) { ok = 0u; continue; }
        lut3d_disable(sec);
        if (p_peek32((u32)(void *)(sec + 0x08)) != 0u) ok = 0u;
    }
    g_rel = (u8)(ok ? LUT_REL_OK : LUT_REL_READBK);
    g_hook_ok = 0u;
    g_touched = 0u;
    return ok ? LUT_REL_OK : LUT_REL_READBK;
}

u32 lut3d_hook_release(void)
{
    u8 orig[4], bl[4], bw[4];
    /* navv61: site B is opt-in.  When it was never patched, "nothing to restore there" must read as
     * OK, not as LUT_REL_NOTOURS (which would make a clean one-site release log a failure). */
    u32 wa = 0, wb = 0, oka = 1u, okb = 1u, ours_a = 0u, ours_b = 1u;

    if (!g_patched && !g_patched2) {
        (void)restore_sections();
        g_rel = (u8)LUT_REL_NONE;
        g_hook_ok = 0u;
        return LUT_REL_NONE;
    }
    if (enc_bl(LUT_SITE, LUT_STUB, bl) == 0) wa = ro_u32(bl);
    if (g_site2_on && enc_bw(LUT_SITE2, LUT_STUB, bw) == 0) wb = ro_u32(bw);
    if (g_patched && p_peek32(LUT_SITE) == wa) {
        ours_a = 1u;
        wr_u32(orig, LUT_SITE_ORIG);
        gx9_code_write(LUT_SITE, orig, 4u);
        oka = (p_peek32(LUT_SITE) == LUT_SITE_ORIG) ? 1u : 0u;
        if (!oka) {                                  /* one retry, like the other modules */
            gx9_code_write(LUT_SITE, orig, 4u);
            oka = (p_peek32(LUT_SITE) == LUT_SITE_ORIG) ? 1u : 0u;
        }
    }
    if (g_site2_on && g_patched2 && p_peek32(LUT_SITE2) == wb) {
        ours_b = 1u;
        wr_u32(orig, LUT_SITE2_ORIG);
        gx9_code_write(LUT_SITE2, orig, 4u);
        okb = (p_peek32(LUT_SITE2) == LUT_SITE2_ORIG) ? 1u : 0u;
        if (!okb) {
            gx9_code_write(LUT_SITE2, orig, 4u);
            okb = (p_peek32(LUT_SITE2) == LUT_SITE2_ORIG) ? 1u : 0u;
        }
    } else if (g_site2_on && g_patched2) {
        ours_b = 0u;
    }
    g_patched = 0u;
    g_patched2 = 0u;
    g_hook_ok = 0u;
    (void)restore_sections();
    if (!oka || !okb) g_rel = (u8)LUT_REL_READBK;
    else if (!ours_a || !ours_b) g_rel = (u8)LUT_REL_NOTOURS;
    else g_rel = (u8)LUT_REL_OK;
    return g_rel;
}
