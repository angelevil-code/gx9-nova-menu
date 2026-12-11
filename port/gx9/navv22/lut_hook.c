/* lut_hook.c -- see lut_hook.h.  Freestanding; integer only; no file I/O on the hook path. */
#include "lut_hook.h"
#include "lut3d_lite.h"
#include "smp_sync.h"

/* --------------------------------------------------------------------------- constants */
#define LUT_SITE_CONT_DELTA LUT_CONT_DELTA

/* --------------------------------------------------------------------------- state */
static u8  g_ready;                 /* identity table generated, originals captured            */
static u8  g_card_ok;               /* a:\NOVALUT.BIN parsed and validated                     */
static u8  g_card_why;              /* LUT_OK / LUT_WHY_FILE / LUT_WHY_SIZE / LUT_WHY_TABLE     */
static u8  g_on;                    /* menu: LUT on                                             */
static u8  g_sel;                   /* menu: 0 = identity, 1 = card                             */
static u8  g_touched;               /* menu wrote at least one live section                     */
static u8  g_patched;               /* the site currently holds OUR BL                          */
static u8  g_hook_ok;               /* a LUT hook is armed in this flight                       */
static u8  g_why;                   /* last install code                                        */
static u8  g_rel;                   /* last release code                                        */

u32 lut3d_relay(u8 *sec);           /* defined below; its address is the trampoline literal     */

static u32 g_serial[2] = { 0x4E564C31u, 0u };   /* "NVL1" identity; card file's serial        */
static u32 g_menu_writes, g_relay_frames, g_relay_writes;

static u16 g_pack[2][LUT3D_PACKED_U16];         /* 0 identity, 1 card, prepared at init       */
static u8  g_id_lut[LUT3D_NODES * 3];
static u8  g_file[LUT_FILE_LEN];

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

/* decode a BL's target address (only used to recognise OUR patch / adopt it) */
static u32 dec_bl(u32 at, u32 word)
{
    u32 h1 = word & 0xFFFFu, h2 = (word >> 16) & 0xFFFFu;
    u32 s = (h1 >> 10) & 1u;
    u32 j1 = (h2 >> 13) & 1u, j2 = (h2 >> 11) & 1u;
    u32 i1 = (~(j1 ^ s)) & 1u, i2 = (~(j2 ^ s)) & 1u;
    u32 imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FFu) << 12) | ((h2 & 0x7FFu) << 1);
    if (s) imm |= 0xFE000000u;                 /* sign-extend the 25-bit offset from bit 24 */
    /* two's complement on 32 bits is already the signed value */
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

u32 lut3d_ready(void) { return g_ready ? 1u : 0u; }
u32 lut3d_card_ok(void) { return g_card_ok ? 1u : 0u; }
u32 lut3d_card_reason(void) { return g_card_why; }
u32 lut3d_card_serial(void) { return g_serial[1]; }
u32 lut3d_hook_active(void) { return g_hook_ok ? 1u : 0u; }
u32 lut3d_hook_why(void) { return g_why; }
u32 lut3d_hook_rel(void) { return g_rel; }
u32 lut3d_relay_frames(void) { return g_relay_frames; }
u32 lut3d_relay_writes(void) { return g_relay_writes; }
u32 lut3d_menu_writes(void) { return g_menu_writes; }
void lut3d_menu_state(u32 *on, u32 *sel) { *on = g_on; *sel = g_sel; }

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

static u32 parse_card(void)
{
    u32 i, nodes, crc, want;
    if (p_file_read(LUT_FILE_PATH, g_file, (u32)sizeof g_file) != (int)LUT_FILE_LEN) return LUT_WHY_FILE;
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
    for (i = 0; i < LUT3D_PACKED_U16; i++)
        g_pack[1][i] = ro_u16(g_file + LUT_FILE_HDR + 2u * i);
    if (!lut3d_packed_valid(g_pack[1])) return LUT_WHY_TABLE;
    g_serial[1] = ro_u32(g_file + 24);
    return LUT_OK;
}

void lut3d_init(void)
{
    if (g_ready) return;
    lut3d_identity_lut(g_id_lut);
    lut3d_pack(g_pack[0], g_id_lut);
    g_serial[0] = 0x4E564C31u;
    g_card_why = (u8)parse_card();
    g_card_ok = (g_card_why == LUT_OK) ? 1u : 0u;
    capture_orig();
    g_ready = 1u;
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
    if (!g_ready) lut3d_init();
    if (!g_ready) return LUT_WHY_INIT;
    if (sel > 1u) sel = 0u;
    if (sel == 1u && !g_card_ok) return LUT_WHY_NOCARD;
    g_on = on ? 1u : 0u;
    g_sel = (u8)sel;
    for (k = 0; k < 2u; k++) {
        u8 *sec = slot_sec(k, 0u);
        if (!sec_ok((u32)(void *)sec)) continue;
        if (g_on) lut3d_apply_packed(sec, g_pack[g_sel], g_serial[g_sel]);
        else lut3d_disable(sec);
        g_touched = 1u;
        g_menu_writes++;
    }
    /* idx 1 of each kind is left alone: it is the camera's own shadow slot; the probe logs it. */
    return LUT_OK;
}

/* --------------------------------------------------------------------------- hook install */
u32 lut3d_hook_install(void)
{
    u8 stub[LUT_STUB_LEN], bl[4];
    u32 site, word, i, ok;

    if (!g_ready) lut3d_init();
    if (!g_ready) return g_why = (u8)LUT_WHY_INIT;

    /* (a) the call site and its two neighbours must be the analysed bytes. */
    site = p_peek32(LUT_SITE);
    if (p_peek32(LUT_SITE - 6u) != 0x40E4F241u) return g_why = (u8)LUT_WHY_SITE;  /* movw r0,#0x14E4 */
    if (p_peek16(LUT_SITE - 2u) != 0x4420u) return g_why = (u8)LUT_WHY_SITE;      /* add r0,r4       */
    if (p_peek16(LUT_SITE + 4u) != 0x4658u) return g_why = (u8)LUT_WHY_SITE;      /* mov r0,fp       */

    /* (b) the trampoline slot: 0xFF, or OUR OWN trampoline from a previous flight (adopted). */
    if (p_peek32(LUT_STUB) != 0xFFFFFFFFu && !stub_is_ours())
        return g_why = (u8)LUT_WHY_SLOT;

    /* (c) build and encode; prove the BL decodes back to the slot before writing. */
    lut3d_stub_bytes(stub);
    if (ro_u32(stub) != LUT_STUB_W0 || ((ro_u32(stub + 4) & 1u) == 0u))
        return g_why = (u8)LUT_WHY_BLOB;
    if (enc_bl(LUT_SITE, LUT_STUB, bl)) return g_why = (u8)LUT_WHY_ENC;
    word = ro_u32(bl);
    if (dec_bl(LUT_SITE, word) != LUT_STUB) return g_why = (u8)LUT_WHY_ENC;

    /* (d) the site is ORIG, or already OUR BL (adopted).  Never write over foreign bytes. */
    if (site != LUT_SITE_ORIG && site != word) return g_why = (u8)LUT_WHY_SITE;

    /* (e) write the trampoline, read it back.  The literal is the only byte that moves between
     * builds, so an adopted slot keeps pointing at our relay. */
    gx9_code_write(LUT_STUB, stub, LUT_STUB_LEN);
    for (i = 0; i < LUT_STUB_LEN; i++)
        if (p_peek8(LUT_STUB + i) != stub[i]) return g_why = (u8)LUT_WHY_READBK;

    /* (f) patch the BL, read it back; a partial write is undone with the original word. */
    gx9_code_write(LUT_SITE, bl, 4u);
    if (p_peek32(LUT_SITE) != word) {
        u8 orig[4];
        wr_u32(orig, LUT_SITE_ORIG);
        gx9_code_write(LUT_SITE, orig, 4u);
        return g_why = (u8)LUT_WHY_VERIFY;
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
    g_on = 0u;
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

u32 lut3d_orig_mode(u32 kind)
{
    if (kind > 1u || !g_ready) return 0u;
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
    u8 orig[4];
    u32 ok;
    if (!g_patched) {
        (void)restore_sections();
        g_rel = (u8)LUT_REL_NONE;
        g_hook_ok = 0u;
        return LUT_REL_NONE;
    }
    {
        u8 bl[4];
        u32 word = 0;
        if (enc_bl(LUT_SITE, LUT_STUB, bl) == 0) word = ro_u32(bl);
        if (p_peek32(LUT_SITE) != word) {
            g_rel = (u8)LUT_REL_NOTOURS;
            g_hook_ok = 0u;
            (void)restore_sections();
            return LUT_REL_NOTOURS;
        }
    }
    wr_u32(orig, LUT_SITE_ORIG);
    gx9_code_write(LUT_SITE, orig, 4u);
    ok = (p_peek32(LUT_SITE) == LUT_SITE_ORIG) ? 1u : 0u;
    if (!ok) {                                       /* one retry, like the other modules */
        gx9_code_write(LUT_SITE, orig, 4u);
        ok = (p_peek32(LUT_SITE) == LUT_SITE_ORIG) ? 1u : 0u;
    }
    g_patched = 0u;
    g_hook_ok = 0u;
    (void)restore_sections();
    g_rel = ok ? (u8)LUT_REL_OK : (u8)LUT_REL_READBK;
    return ok ? LUT_REL_OK : LUT_REL_READBK;
}

/* --------------------------------------------------------------------------- relay */
/* Entered by the trampoline (`ldr.w pc,[pc,#0]`) with:
 *   r0 = section pointer (image + 0x14E4)
 *   LR = LUT_SITE_CONT | 1 (set by the original BL at 0x0403F31E)
 * It writes the prepared table (or nothing when the menu says OFF), then calls the firmware's own
 * apply with the ORIGINAL return address still in LR, so apply's `pop {r4,pc}` lands exactly where
 * the displaced BL would have returned.  r0 is returned unchanged (the continuation overwrites it
 * with `mov r0, fp`, so this is also what the original code left there for that one instruction).
 *
 * NO file I/O, no floating point in this function: the table is prepared in RAM at install time.
 * A non-aligned / out-of-window section pointer takes the pass-through path, so a bad argument can
 * only mean "the firmware's own apply runs", never "we wrote somewhere else". */
__attribute__((noinline, used))
u32 lut3d_relay(u8 *sec)
{
    u32 cont;
    __asm__ volatile ("mov %0, lr" : "=r"(cont));
    g_relay_frames++;
    if (g_ready && g_on && sec_ok((u32)(void *)sec)) {
        lut3d_apply_packed(sec, g_pack[g_sel], g_serial[g_sel]);
        g_relay_writes++;
    }
    ((void (*)(u8 *))((((cont & ~1u) - LUT_SITE_CONT_DELTA)) | 1u))(sec);
    return (u32)(void *)sec;
}
