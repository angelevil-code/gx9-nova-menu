/* navanav.c -- navv79: navv74's ONE live-view hook + LONG-PRESS Fn2 -> NEXT LOOK, NO KERNEL TASK,
 * the look-name plate that is only drawn in the LIVE VIEW, and the twelve-slot name table.
 * ===========================================================================
 * WHAT NAVV79 CHANGES HERE: nothing in code.  The name table in toast79.c grows to twelve entries
 * (eleven looks + OFF, slots 9/10 = E100 / C800T); this file only carries the renamed T79_/toast79_
 * symbols.  The hook/relay/FSM half is navv74's and the TOASTGATE half is navv78's, untouched.
 * ===========================================================================
 * WHAT NAVV78 ADDED HERE (three small things; the hook/relay/FSM half is navv74's, untouched)
 *   1  TOASTGATE=1|0  (default 1)  a card key, parsed like every other TOAST key and handed to
 *      toast79_config().  1 = the plate is drawn only while the firmware's UI-screen cell reads
 *      0x1001; 0 = navv77's "always paint" escape hatch.
 *   2  the log line now carries tgate=, tscreen=0x%04X (the cell read in entry context) and, from
 *      the previous flight's telemetry, tscr=0x%04X and terase=<n>.  Those two are the point: after
 *      a flight that visited the menu, tscr tells you what the criterion REALLY was on that camera
 *      (0x1001 = the relay never ran outside the live view; anything else = the gate fired).
 *   3  the telemetry block's two reserved words (0x00B2F200 +24/+28) now carry tscr/terase; the
 *      relay publishes them, the entry reads them (tel68_entry_read, 7 words).
 * ---------------------------------------------------------------------------
 * WHAT THIS FILE IS
 *
 *   2026-12-14 hardware, three cards, one variable:
 *       A  hook + 10 ms task + section write    finder never loaded, then the camera froze
 *       C  hook + 10 ms task, no section write  the same failure
 *       B  hook only (NO task, NO acre_tsk)     Wi-Fi up, stable, no freeze
 *   The bisect says the 10 ms, priority-125 task -- not the hook, not the section write -- is what
 *   breaks the bring-up.  navv74 therefore deletes the task: no acre_tsk(), no dly_tsk(), no task
 *   stack, no task body.  The key FSM moved into the LUT apply relay (lut_relay.S), which the
 *   camera already calls on the apply path (~every live-view frame).  See hold74.h.
 *
 *   The hook shape is navv65's, the one the 2026-12-14 hardware showed colours the finder:
 *
 *       one 4-byte BL + one 8-byte trampoline  ->  relay writes the RUNTIME section
 *
 *   WHAT IS LEFT (and nothing else):
 *     1  payload_verify() + init_mem()      the GX9S trailer self-check (navv6)
 *     2  guard_ro()                         navv47's seven-site classification, READ-ONLY
 *     3  cfg_load()                         LUTMODE / LUTSEL0 / LUTHOLD / LUTCYCLE / LOOKS
 *     4  hold_run()                         preload 12 looks -> prepare the FSM's RAM -> point the
 *                                           relay at the boot look -> install the ONE hook ->
 *                                           arm the FSM.  No task is created.
 *     5  log_entry()                        one line to a:\NOVAHOLD.LOG (incl. tgate/tscreen/tscr/terase)
 *
 *   WHAT IS GONE: the task (acre_tsk/dly_tsk/stack), the task's fs access, every menu/page/UI/OSD/
 *   MUTE module, every direct section write, every direct call to 0x0403E990, the second LUT site,
 *   every pixel store.
 *
 *   THE MODES (a:\NOVAHOLD.CFG):
 *     LUTMODE=0   install LUT_SITE + relay + the FSM in the relay   <- THE DELIVERY (default)
 *     LUTMODE=2   do nothing                                        <- the zero-action card
 *     anything else -> REFUSED why=0xE0 (1/3 were the direct-write modes; hardware says they do
 *                      not colour the finder, so this build refuses to pretend)
 *     LUTSEL0=0..11   the look armed at boot (LUTSEL is accepted as the old spelling)
 *     LUTHOLD=600     long-press threshold, ms (clamped 100..10000)
 *     LUTCYCLE=1      1 = a long press switches; 0 = it only counts in RAM
 *     LOOKS=12        how many slots to preload/cycle (1..12)
 *     HOLDKEY=fn2|afae|disp|0xMASK   which bit of 0x062191A8 is the gesture
 *
 *   NOTHING HERE RUNS ON A CAMERA YET AS A BUILD.  The hook/relay half is navv65's hardware-proven
 *   LUTMODE=0 shape; the FSM-in-relay half is offline (unicorn) only.  The report marks 未证.
 * =========================================================================== */
#include "plat_gx9.h"
#include "sites.h"             /* FUNNEL/STUB_SLOT... -- constants only, no module is linked   */
#include "mute_key.h"          /* MUTE_SITE / MUTE_SITE_ORIG / MUTE_PATCH -- constants only     */
#include "mute_key2.h"         /* MUTE2_SITE / MUTE2_ORIG / MUTE2_THUNK     -- constants only   */
#include "ui_queue.h"          /* UI_RECV_SITE / UI_RECV_ORIG / UI_RELAY_ADDR -- constants only */
#include "osd_off.h"           /* OSD_APPLIER_ADDR only (the module itself is NOT linked)       */
#include "lut_hook.h"          /* the hook, the relay's live pack, the section writer           */
#include "lut3d_lite.h"        /* LUT3D_SEC_OFF (only for the log's description)                */
#include "hold74.h"
#include "toast79.h"            /* the long-press FSM's RAM, its preload and its live source     */
#include "tel68.h"             /* the RAM telemetry block (written by the relay, read at entry) */
#include "../common/payload_verify.h"

/* ===========================================================================
 * card paths and the log
 * =========================================================================== */
/* navv77: the double-entry gate.  The loader can call entry() twice; init_mem() clears .bss, so a
 * .bss flag cannot stop it.  The gate word lives in RAM (right after the telemetry block). */
#define ENTRY_GATE_ADDR   0x00B2F300u
#define ENTRY_GATE_MAGIC  0x3145564Eu   /* "NVE1" */

#define CFG_PATH   "a:\\NOVAHOLD.CFG"     /* the same card contract novahold/navv50 used */
#define SEL_MIG_PATH "a:\\NOVASEL.DAT"    /* entry-only one-time migration; task never reads */
#define LOG_PATH   "a:\\NOVAHOLD.LOG"

/* verdicts (the log's last word). */
#define VD_LUT      0u   /* the one hook is installed and the hold task runs              */
#define VD_NONE     2u   /* LUTMODE=2: the card asked for nothing                        */
#define VD_REFUSE   3u   /* refused before any firmware byte was written (see why=)      */
#define VD_FAIL     5u   /* the hook refused to install: nothing else was done           */
#define VD_OFF      7u   /* the selected slot is the FACTORY slot: no hook, no table     */

/* guard states -- navv47's encoding, kept so an operator's existing notes still read */
#define GUARD_CLEAN    0u
#define GUARD_LEFTOVER 1u
#define GUARD_FOREIGN  2u
#define GUARD_N        7u

#define WHY_GUARD_SITE 0x2Au   /* a guarded site holds a word that is neither factory nor ours */

/* ===========================================================================
 * state
 * =========================================================================== */
typedef struct {
    u32 lutmode;      /* 0 = hook+relay+task (the only working shape), 2 = nothing         */
    u32 lutsel0;      /* 0..LOOKS-1: the look armed at boot (LUTSEL0, else old LUTSEL)      */
    u32 hold_ms;      /* LUTHOLD, clamped to 100..10000                                     */
    u32 cycle;        /* LUTCYCLE: 1 = a hit switches, 0 = a hit only counts                */
    u32 looks;        /* LOOKS: how many slots to preload/cycle (1..12)                     */
    u32 holdkey;      /* 0=fn2 1=afae 2=disp 3=custom (the log's name)                      */
    u32 keybits;      /* the mask actually observed on 0x062191A8                          */
    u32 lutb;         /* parsed for old cards, IGNORED: this build patches ONE site only    */
    u32 selmig;       /* SELMIG=1: one-time read of a:\NOVASEL.DAT into the RAM cell        */
    u32 clamp;        /* 1 = LUTHOLD was outside the window and was clamped                 */
    u32 nkeys;        /* bytes of CFG that parsed                                           */
    /* navv77's name plate (toast79.c) + navv78's TOASTGATE */
    u32 toast;        /* TOAST: 1 window-at-release, 2 always (default), 3 off              */
    u32 toastms;      /* TOASTMS: the mode-1 window length (default 8000)                   */
    u32 toastfont;    /* TOASTFONT: 5 = 5x7 (default), 3 = 3x5                              */
    u32 toastpos;     /* TOASTPOS: 1 top-centre (default), 2 bottom-right, 3 bottom-left    */
    u32 toastevery;   /* TOASTEVERY: 1 = every exchange (default), 2 = every 2nd            */
    u32 toastscale;   /* TOASTSCALE: 1 = font pixels as-is, 2 = 2x2 blocks (default)        */
    u32 toastbg;      /* TOASTBG: 1 solid (default) / 0 glyph+alpha0 / 2 alpha 0x60         */
    u32 toastgate;    /* TOASTGATE: 1 = live view only (default), 0 = always paint          */
    u32 toastclamp;   /* 1 = a TOAST/TOASTGATE value was outside its range and was clamped  */
} cfg_t;

typedef struct {
    u32 seal;         /* payload_verify verdict (0 = sealed, 1 = legacy exact)   */
    u32 guard;        /* GUARD_*                                                */
    u32 stale;        /* sites that are OURS (would have been restored)         */
    u32 gwhy;         /* WHY_GUARD_SITE when guard == GUARD_FOREIGN             */
    u32 gsite;        /* the first foreign site                                 */
    u32 gsitew;       /* its word                                               */
    u32 sites;        /* firmware code sites patched: 1 = look, 0 = factory     */
    u32 loaded;       /* how many of a:\\NOVALU<n>.BIN preloaded                 */
    u32 mask;         /* bit n = slot n preloaded                                */
    u32 sel;          /* the look armed at boot                                  */
    u32 arm;          /* hold74_prepare() code (0 = LUT_OK)                      */
    u32 selfile;      /* 1 = a valid selection was found in RAM (or migrated)    */
    u32 selbad;       /* 1 = the migration file existed but was not valid        */
    u32 telok;        /* 1 = the previous flight left a valid telemetry block    */
    u32 ptasks;       /* previous flight's relay-entry (frame) count            */
    u32 pkeys;        /* previous flight's key edges                            */
    u32 psw;          /* previous flight's successful switches                    */
    u32 phold;        /* previous flight's longest hold (ms)                      */
    u32 plast;        /* previous flight's last telemetry timestamp               */
    u32 pscr;         /* previous flight's last UI-screen value the gate read     */
    u32 perase;       /* previous flight's erase count                            */
    u32 off;          /* 1 = the selected slot is the factory slot               */
    u32 why;          /* navv74's own refusal reason (0xEx)                      */
    u32 verdict;
} st_t;

static cfg_t cfg;
static st_t st;
static u8 g_logbuf[512];
static u8 g_cfgbuf[2048];

/* ===========================================================================
 * tiny formatter (navv50's sbuf helpers, unchanged; no libc)
 * =========================================================================== */
typedef struct { char *p; u32 n; } sbuf;
static void sb_s(sbuf *s, const char *z)
{
    u32 i = 0;
    while (z[i] && s->n) { s->p[0] = z[i]; s->p++; s->n--; i++; }
}
static void sb_d(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0 && s->n; i--) { s->p[0] = t[i - 1]; s->p++; s->n--; }
}
static void sb_x8(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    int sh;
    for (sh = 28; sh >= 0; sh -= 4) { if (!s->n) return; s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--; }
}
static void sb_x2(sbuf *s, u32 v)
{
    static const char hx[] = "0123456789ABCDEF";
    if (!s->n) return; s->p[0] = hx[(v >> 4) & 15u]; s->p++; s->n--;
    if (!s->n) return; s->p[0] = hx[v & 15u]; s->p++; s->n--;
}

/* ===========================================================================
 * Thumb-2 encoders/decoders -- copied from navv50/navanav.c (enc_bw:1260, dec_bw:1284,
 * dec_bl:1459) because the read-only guard needs exactly the same classification arithmetic.
 * They are pure functions; none of them touches memory.
 * =========================================================================== */
static u32 ro_u32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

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
               | (((~(((o >> 22) & 1u) ^ ((o >> 24) & 1u))) & 1u) << 11)
               | ((o >> 1) & 0x7FFu));
    out[0] = (u8)h1; out[1] = (u8)(h1 >> 8); out[2] = (u8)h2; out[3] = (u8)(h2 >> 8);
    return 0;
}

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

static u32 dec_bw(const u8 *p, u32 at)
{
    u16 h1 = (u16)((u16)p[0] | ((u16)p[1] << 8));
    u16 h2 = (u16)((u16)p[2] | ((u16)p[3] << 8));
    u32 s, i1, i2, j1, j2, imm;
    if ((h1 & 0xF800u) != 0xF000u) return 0xFFFFFFFFu;
    if ((h2 & 0xD000u) != 0x9000u) return 0xFFFFFFFFu;
    s = (h1 >> 10) & 1u;
    j1 = (h2 >> 13) & 1u;
    j2 = (h2 >> 11) & 1u;
    i1 = 1u - (j1 ^ s);
    i2 = 1u - (j2 ^ s);
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((u32)(h1 & 0x3FFu)) << 12) | (((u32)(h2 & 0x7FFu)) << 1);
    if (imm & (1u << 24)) imm -= (1u << 25);
    return (at + 4u + imm) & 0xFFFFFFFFu;
}

static u32 dec_bl(const u8 *p, u32 at)
{
    u16 h1 = (u16)((u16)p[0] | ((u16)p[1] << 8));
    u16 h2 = (u16)((u16)p[2] | ((u16)p[3] << 8));
    u32 s, i1, i2, j1, j2, imm;
    if ((h1 & 0xF800u) != 0xF000u) return 0xFFFFFFFFu;
    if ((h2 & 0xD000u) != 0xD000u) return 0xFFFFFFFFu;
    s = (h1 >> 10) & 1u;
    j1 = (h2 >> 13) & 1u;
    j2 = (h2 >> 11) & 1u;
    i1 = 1u - (j1 ^ s);
    i2 = 1u - (j2 ^ s);
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | (((u32)(h1 & 0x3FFu)) << 12) | (((u32)(h2 & 0x7FFu)) << 1);
    if (imm & (1u << 24)) imm -= (1u << 25);
    return (at + 4u + imm) & 0xFFFFFFFFu;
}

/* ===========================================================================
 * THE READ-ONLY GUARD  (navv47's table + navv47's phase 1; phase 2 deleted)
 * ===========================================================================
 * The seven sites are the seven places THIS PROJECT has ever patched.  Classifying all seven --
 * not just the LUT pair -- is what makes the log answer the question an operator actually asks
 * after a bad flight ("is the camera's memory back to factory?").  It is pure reads: seven
 * `ldr`s, seven compares, one log line.  Nothing below issues a store, and test_navv65_pure.py
 * measures that on the memory bus (a whole-image snapshot diff, not a source reading).
 *
 *   0 = the analysed original          -> clean
 *   1 = OURS (the exact word a version of this project writes, or a branch that lands inside a
 *       window only this project uses)  -> a leftover; counted in stale=, LEFT IN PLACE
 *   2 = somebody else's               -> guard=2 + gsite=/gword=, LEFT IN PLACE
 *
 * WHY LEAVING IT IS CORRECT HERE: this payload installs one LUT site and restores it on release.
 * A leftover at the funnel/OSD/MUTE/UI sites is not this flight's state to repair, and navv47's
 * write-back is exactly what misfired on the camera (stale=4 after a battery pull).  Reporting
 * beats rewriting when the report is the only thing the version is for.
 * =========================================================================== */
static u32 guard_site(u32 i)
{
    switch (i) {
    case 0: return FUNNEL;
    case 1: return OSD_APPLIER_ADDR;
    case 2: return MUTE_SITE;
    case 3: return MUTE2_SITE;
    case 4: return LUT_SITE;
    case 5: return LUT_SITE2;
    default: return UI_RECV_SITE;
    }
}

/* osd_off.c:21 (OSD_APPLIER_ORIG).  osd_off.c is NOT linked in this payload -- the OSD takeover
 * module is the thing this version exists to remove -- so the constant is restated here with its
 * provenance instead of pulling a whole module in for four bytes.  That is the only literal in
 * this file that is not read from a header; the other six come from their modules' own headers. */
#define OSD_APPLIER_ORIG 0xB0CEB510u

static u32 guard_orig(u32 i)
{
    switch (i) {
    case 0: return FUNNEL_ORIG;
    case 1: return OSD_APPLIER_ORIG;
    case 2: return MUTE_SITE_ORIG;
    case 3: return MUTE2_ORIG;
    case 4: return LUT_SITE_ORIG;
    case 5: return LUT_SITE2_ORIG;
    default: return UI_RECV_ORIG;
    }
}

/* the exact 4-byte word a version of THIS project writes at guarded site i, or 0 when it cannot
 * be encoded (0 never widens the test -- guard_class() then relies on the window rule alone). */
static u32 guard_patch(u32 i)
{
    u8 b[4];
    switch (i) {
    case 0:                                             /* B.W  FUNNEL      -> STUB_SLOT        */
        if (enc_bw(FUNNEL, STUB_SLOT, b)) return 0u;
        return ro_u32(b);
    case 1:                                             /* B.W  OSD applier -> STUB_SLOT_OSD    */
        if (enc_bw(OSD_APPLIER_ADDR, STUB_SLOT_OSD, b)) return 0u;
        return ro_u32(b);
    case 2: return MUTE_PATCH;                          /* inline `movs r0,#1 ; bx lr`          */
    case 3:                                             /* B.W  MUTE2_SITE  -> MUTE2_THUNK      */
        if (enc_bw(MUTE2_SITE, MUTE2_THUNK, b)) return 0u;
        return ro_u32(b);
    case 4: {                                           /* BL   LUT_SITE    -> LUT_STUB         */
        u32 w = 0u;
        (void)lut3d_site_word(&w);
        return w;
    }
    case 5:                                             /* B.W  LUT_SITE2   -> LUT_STUB         */
        if (enc_bw(LUT_SITE2, LUT_STUB, b)) return 0u;
        return ro_u32(b);
    default:                                            /* BL   UI_RECV_SITE -> UI_RELAY_ADDR   */
        if (enc_bl(UI_RECV_SITE, UI_RELAY_ADDR, b)) return 0u;
        return ro_u32(b);
    }
}

/* 1 = the branch target is inside a window only this project puts code in:
 *   [STUB_SLOT, STUB_SLOT_END)   104 B of loader-stub padding (the project's trampolines)
 *   [UI_RELAY_ADDR, +12)         12 B of all-FF program padding (ui_queue.h:48)
 * A branch into one of those is one of ours, from this build or an older one. */
static u32 guard_window(u32 t)
{
    if (t >= STUB_SLOT && t < STUB_SLOT_END) return 1u;
    if (t >= UI_RELAY_ADDR && t < UI_RELAY_ADDR + 12u) return 1u;
    return 0u;
}

/* 0 = the analysed original, 1 = OURS, 2 = somebody else's.  Read-only. */
static u32 guard_class(u32 site, u32 orig, u32 patch)
{
    u8 w[4];
    u32 cur = p_peek32(site), t;
    if (cur == orig) return 0u;
    if (patch != 0u && cur == patch) return 1u;
    w[0] = (u8)cur; w[1] = (u8)(cur >> 8); w[2] = (u8)(cur >> 16); w[3] = (u8)(cur >> 24);
    t = dec_bw(w, site);
    if (t != 0xFFFFFFFFu && guard_window(t)) return 1u;
    t = dec_bl(w, site);
    if (t != 0xFFFFFFFFu && guard_window(t)) return 1u;
    return 2u;
}

/* THE GUARD.  No store, no file, no call -- 28 B of stack for nothing but the loop counter. */
static void guard_ro(void)
{
    u32 i, c, ours = 0u;
    st.guard = GUARD_CLEAN;
    st.stale = 0u;
    st.gwhy = 0u;
    st.gsite = 0u;
    st.gsitew = 0u;
    for (i = 0; i < GUARD_N; i++) {
        u32 site = guard_site(i);
        c = guard_class(site, guard_orig(i), guard_patch(i));
        if (c == 1u) { ours++; continue; }
        if (c == 2u && st.guard != GUARD_FOREIGN) {
            st.guard = GUARD_FOREIGN;
            st.gwhy = WHY_GUARD_SITE;
            st.gsite = site;
            st.gsitew = p_peek32(site);
        }
    }
    st.stale = ours;
    if (ours && st.guard == GUARD_CLEAN) st.guard = GUARD_LEFTOVER;
}

/* ===========================================================================
 * card config -- a:\NOVAHOLD.CFG, four LUT keys, nothing else.
 * ===========================================================================
 * Deliberately NOT navv50's 100-key parser: this payload has no UI to configure.  The grammar is
 * the same ('#' comment, KEY=VALUE, decimal or 0x hex, case-insensitive, CR/LF), so an existing
 * card's file still parses; every key this version does not know is simply ignored.
 * =========================================================================== */
static int c_lower(int c) { return (c >= 'A' && c <= 'Z') ? c - 'A' + 'a' : c; }

static u32 cfg_keyeq(const u8 *p, u32 n, const char *k)
{
    u32 i;
    for (i = 0; i < n; i++) {
        if (!k[i]) return 0u;
        if (c_lower((int)p[i]) != c_lower((int)k[i])) return 0u;
    }
    return k[n] == 0 ? 1u : 0u;
}

static u32 g_cfg_have;               /* 1 = a:\NOVAHOLD.CFG was read whole                       */
static u32 g_cfg_clip;               /* 1 = the file was longer than the buffer (not a config)   */

static void cfg_read(void)
{
    int n = p_file_read(CFG_PATH, g_cfgbuf, (u32)sizeof g_cfgbuf);
    g_cfg_have = 0u;
    g_cfg_clip = 0u;
    cfg.nkeys = 0u;
    /* one spare byte stays reserved for the NUL: a file that fills the buffer could be a CLIPPED
     * config, and a clipped config is not a configuration (navv41's rule).  Unlike navv41 this
     * payload does not refuse the flight -- a clipped config only means the card's keys were not
     * read, and LUTMODE=0/LUTSEL=0 is both the safest and the intended default.  It says so. */
    if (n <= 0) return;
    if ((u32)n >= (u32)sizeof g_cfgbuf - 1u) { g_cfg_clip = 1u; return; }
    g_cfgbuf[n] = 0;
    g_cfg_have = 1u;
    cfg.nkeys = (u32)n;                                        /* bytes that parsed           */
}

/* 1 = the key is in the file and its value parsed */
static u32 cfg_get(const char *key, u32 *out)
{
    u32 i = 0;
    if (!g_cfg_have) return 0u;
    while (g_cfgbuf[i]) {
        u32 s = i, e, p, v = 0u, nd = 0u, hex = 0u;
        while (g_cfgbuf[s] == ' ' || g_cfgbuf[s] == '\t') s++;
        if (g_cfgbuf[s] != '#' && g_cfgbuf[s] != '\r' && g_cfgbuf[s] != '\n' && g_cfgbuf[s]) {
            e = s;
            while (g_cfgbuf[e] && g_cfgbuf[e] != '=' && g_cfgbuf[e] != '\r' && g_cfgbuf[e] != '\n') e++;
            if (g_cfgbuf[e] == '=') {
                p = e;
                while (p > s && (g_cfgbuf[p - 1u] == ' ' || g_cfgbuf[p - 1u] == '\t')) p--;
                if (p > s && cfg_keyeq(g_cfgbuf + s, p - s, key)) {
                    p = e + 1u;
                    while (g_cfgbuf[p] == ' ' || g_cfgbuf[p] == '\t') p++;
                    if (g_cfgbuf[p] == '0' && (g_cfgbuf[p + 1u] == 'x' || g_cfgbuf[p + 1u] == 'X')) {
                        hex = 1u; p += 2u;
                    }
                    while (g_cfgbuf[p]) {
                        int c = (int)g_cfgbuf[p];
                        u32 d = 0xFFFFFFFFu;
                        if (c >= '0' && c <= '9') d = (u32)(c - '0');
                        else if (hex && c >= 'a' && c <= 'f') d = (u32)(c - 'a' + 10);
                        else if (hex && c >= 'A' && c <= 'F') d = (u32)(c - 'A' + 10);
                        if (d == 0xFFFFFFFFu) break;
                        v = v * (hex ? 16u : 10u) + d;
                        nd++;
                        p++;
                    }
                    if (nd) { *out = v; return 1u; }
                }
            }
        }
        while (g_cfgbuf[i] && g_cfgbuf[i] != '\n') i++;
        if (g_cfgbuf[i]) i++;
    }
    return 0u;
}

/* HOLDKEY=fn2|afae|disp (or a 0x mask).  Name matching is deliberately small and local: the
 * generic cfg_get() only parses numbers, and adding a string parser to every key would change
 * the grammar navv65 established.  Unknown/garbled value -> fn2 (the documented default). */
static void cfg_holdkey(void)
{
    u32 i = 0;
    cfg.holdkey = 0u;
    cfg.keybits = HOLD_KEY_FN2;
    if (!g_cfg_have) return;
    while (g_cfgbuf[i]) {
        u32 s = i, e, p;
        while (g_cfgbuf[s] == ' ' || g_cfgbuf[s] == '\t') s++;
        if (g_cfgbuf[s] != '#' && g_cfgbuf[s] != '\r' && g_cfgbuf[s] != '\n' && g_cfgbuf[s]) {
            e = s;
            while (g_cfgbuf[e] && g_cfgbuf[e] != '=' && g_cfgbuf[e] != '\r' && g_cfgbuf[e] != '\n') e++;
            if (g_cfgbuf[e] == '=') {
                p = e;
                while (p > s && (g_cfgbuf[p - 1u] == ' ' || g_cfgbuf[p - 1u] == '\t')) p--;
                if (p > s && cfg_keyeq(g_cfgbuf + s, p - s, "HOLDKEY")) {
                    p = e + 1u;
                    while (g_cfgbuf[p] == ' ' || g_cfgbuf[p] == '\t') p++;
                    if (c_lower((int)g_cfgbuf[p]) == 'f' && c_lower((int)g_cfgbuf[p + 1u]) == 'n' &&
                        g_cfgbuf[p + 2u] == '2') {
                        cfg.holdkey = 0u; cfg.keybits = HOLD_KEY_FN2;
                    } else if (c_lower((int)g_cfgbuf[p]) == 'a' && c_lower((int)g_cfgbuf[p + 1u]) == 'f' &&
                               c_lower((int)g_cfgbuf[p + 2u]) == 'a' && c_lower((int)g_cfgbuf[p + 3u]) == 'e') {
                        cfg.holdkey = 1u; cfg.keybits = HOLD_KEY_AFAE;
                    } else if (c_lower((int)g_cfgbuf[p]) == 'd' && c_lower((int)g_cfgbuf[p + 1u]) == 'i' &&
                               c_lower((int)g_cfgbuf[p + 2u]) == 's' && c_lower((int)g_cfgbuf[p + 3u]) == 'p') {
                        cfg.holdkey = 2u; cfg.keybits = HOLD_KEY_DISP;
                    } else {
                        u32 v = 0u;
                        if (cfg_get("HOLDKEY", &v) && v) { cfg.holdkey = 3u; cfg.keybits = v; }
                    }
                    return;
                }
            }
        }
        while (g_cfgbuf[i] && g_cfgbuf[i] != '\n') i++;
        if (g_cfgbuf[i]) i++;
    }
}

/* TOASTFONT=5x7|3x5 (or 5 / 3).  String keys need their own matcher -- cfg_get() only parses
 * numbers.  Unknown value keeps 5x7.  (Same grammar as navv73's; copied, not shared, because this
 * payload must be able to explain its own parser.) */
static void cfg_toastfont(void)
{
    u32 i = 0;

    cfg.toastfont = T79_FONT_5X7;
    if (!g_cfg_have) return;
    while (g_cfgbuf[i]) {
        u32 s = i, e, p;
        while (g_cfgbuf[s] == ' ' || g_cfgbuf[s] == '\t') s++;
        if (g_cfgbuf[s] != '#' && g_cfgbuf[s] != '\r' && g_cfgbuf[s] != '\n' && g_cfgbuf[s]) {
            e = s;
            while (g_cfgbuf[e] && g_cfgbuf[e] != '=' && g_cfgbuf[e] != '\r' && g_cfgbuf[e] != '\n') e++;
            if (g_cfgbuf[e] == '=') {
                p = e;
                while (p > s && (g_cfgbuf[p - 1u] == ' ' || g_cfgbuf[p - 1u] == '\t')) p--;
                if (p > s && cfg_keyeq(g_cfgbuf + s, p - s, "TOASTFONT")) {
                    p = e + 1u;
                    while (g_cfgbuf[p] == ' ' || g_cfgbuf[p] == '\t') p++;
                    if (g_cfgbuf[p] == '3') cfg.toastfont = T79_FONT_3X5;
                    else if (g_cfgbuf[p] == '5') cfg.toastfont = T79_FONT_5X7;
                    return;
                }
            }
        }
        while (g_cfgbuf[i] && g_cfgbuf[i] != '\n') i++;
        if (g_cfgbuf[i]) i++;
    }
}

static void cfg_load(void)
{
    u32 v, sel = 0u;

    cfg.lutmode = 0u;                 /* navv68's only working shape: one hook + relay + task   */
    cfg.lutsel0 = 0u;
    cfg.hold_ms = HOLD_MS_DEFAULT;
    cfg.cycle = 1u;
    cfg.looks = HOLD_LOOKS_MAX;
    cfg.holdkey = 0u;
    cfg.keybits = HOLD_KEY_FN2;
    cfg.lutb = 0u;
    cfg.toast = T79_MODE_ALWAYS;
    cfg.toastms = T79_MS_DEFAULT;
    cfg.toastfont = T79_FONT_5X7;
    cfg.toastpos = 1u;
    cfg.toastevery = 1u;
    cfg.toastscale = T79_SCALE_2;
    cfg.toastbg = T79_BG_SOLID;
    cfg.toastgate = T79_GATE_ON;       /* navv78: the live-view gate is the DEFAULT            */
    cfg.toastclamp = 0u;
    cfg.selmig = 0u;
    cfg.clamp = 0u;
    cfg_read();
    if (cfg_get("LUTMODE", &v)) cfg.lutmode = v;
    if (cfg_get("LUTSEL", &v)) sel = v;       /* the old spelling: accepted as the fallback  */
    if (cfg_get("LUTSEL0", &v)) sel = v;      /* LUTSEL0 wins when both are present          */
    cfg.lutsel0 = sel;
    if (cfg_get("LUTHOLD", &v)) {
        cfg.hold_ms = v;
        if (cfg.hold_ms < HOLD_MS_MIN) { cfg.hold_ms = HOLD_MS_MIN; cfg.clamp = 1u; }
        if (cfg.hold_ms > HOLD_MS_MAX) { cfg.hold_ms = HOLD_MS_MAX; cfg.clamp = 1u; }
    }
    if (cfg_get("LUTCYCLE", &v)) cfg.cycle = (v != 0u) ? 1u : 0u;
    if (cfg_get("LOOKS", &v)) cfg.looks = (v == 0u) ? 1u : (v > HOLD_LOOKS_MAX ? HOLD_LOOKS_MAX : v);
    if (cfg_get("LUTB", &v)) cfg.lutb = (v != 0u) ? 1u : 0u;   /* parsed, never used        */
    if (cfg_get("SELMIG", &v)) cfg.selmig = (v != 0u) ? 1u : 0u;
    if (cfg_get("TOAST", &v)) {
        if (v < 1u || v > 3u) { cfg.toast = T79_MODE_ALWAYS; cfg.toastclamp = 1u; }
        else cfg.toast = v;
    }
    if (cfg_get("TOASTMS", &v)) {
        cfg.toastms = v;
        if (cfg.toastms < T79_MS_MIN) { cfg.toastms = T79_MS_MIN; cfg.toastclamp = 1u; }
        if (cfg.toastms > T79_MS_MAX) { cfg.toastms = T79_MS_MAX; cfg.toastclamp = 1u; }
    }
    if (cfg_get("TOASTPOS", &v)) {
        if (v < 1u || v > 3u) { cfg.toastpos = 1u; cfg.toastclamp = 1u; }
        else cfg.toastpos = v;
    }
    if (cfg_get("TOASTEVERY", &v)) {
        if (v < 1u || v > 2u) { cfg.toastevery = 1u; cfg.toastclamp = 1u; }
        else cfg.toastevery = v;
    }
    if (cfg_get("TOASTSCALE", &v)) {
        if (v != T79_SCALE_1 && v != T79_SCALE_2) { cfg.toastscale = T79_SCALE_2; cfg.toastclamp = 1u; }
        else cfg.toastscale = v;
    }
    if (cfg_get("TOASTBG", &v)) {
        if (v > T79_BG_PANEL) { cfg.toastbg = T79_BG_SOLID; cfg.toastclamp = 1u; }
        else cfg.toastbg = v;
    }
    /* TOASTGATE=1 (default) paints only in the live view; 0 is the escape hatch that restores
     * navv77's "always paint" if the criterion ever turns out wrong on a camera. */
    if (cfg_get("TOASTGATE", &v)) {
        if (v > 1u) { cfg.toastgate = T79_GATE_ON; cfg.toastclamp = 1u; }
        else cfg.toastgate = v;
    }
    cfg_toastfont();
    cfg_holdkey();
}

/* ===========================================================================
 * navv74: preload the looks, prepare the relay's FSM, install the ONE hook, arm the FSM.
 * ===========================================================================
 * ORDER IS THE DELIVERY:
 *   1  the nonce is armed BEFORE lut3d_ram_init(), because init reads the firmware's signature
 *      shadow (0x06359738) and the per-look serials are built from it;
 *   2  the twelve looks are preloaded HERE (card I/O).  This is the only file I/O in the payload;
 *   3  hold74_prepare() builds the FSM's tables, validates sys_ticks() (fail closed) and points
 *      the relay at the boot look IN RAM.  It runs BEFORE the hook exists, so the first relay
 *      entry can never read a zero live pointer;
 *   4  ONE hook is installed: 4-byte BL at LUT_SITE + 8-byte trampoline at 0x03E9F0EC.  This is
 *      navv65's LUTMODE=0, the shape the 2026-12-14 hardware showed colours the finder;
 *   5  hold74_start() publishes the empty telemetry block and sets g_hold_armed.  NO TASK IS
 *      CREATED -- there is no acre_tsk() in this file, and the link has no kernel-create symbol.
 * A card that asks for the old direct-write modes (1/3) is REFUSED: hardware proved they write
 * sections the finder does not read, and this build contains no such code. */
static void hold_run(void)
{
    u32 rc, sel, file_sel = 0u, have;

    st.sites = 0u;
    st.loaded = 0u;
    st.mask = 0u;
    st.sel = 0u;
    st.arm = 0u;
    st.selfile = 0u;
    st.selbad = 0u;
    st.off = 0u;
    st.why = 0u;

    if (cfg.lutmode == 2u) { st.verdict = VD_NONE; return; }
    if (cfg.lutmode != 0u) {
        st.why = 0xE0u;                 /* 1/3 = the direct-write modes this build does not have */
        st.verdict = VD_REFUSE;
        return;
    }

    hold74_config(cfg.hold_ms, cfg.cycle, cfg.looks, cfg.keybits);
    toast79_config(cfg.toast, cfg.toastms, cfg.toastfont, cfg.toastpos, cfg.toastevery,
                   cfg.toastscale, cfg.toastbg, cfg.toastgate);
    lut3d_set_nonce(1u);                /* before ram_init: it reads the shadow and seeds serial */
    lut3d_ram_init();

    /* P0: the persisted choice wins over the CFG default.  It is read from the fixed RAM cell
     * 0x00B2F100 (no fs).  SELMIG=1 optionally reads the old NOVASEL.DAT ONCE and seeds the cell;
     * the task still never touches a file. */
    have = sel68_load(cfg.looks, &file_sel);
    if (!have && cfg.selmig) {
        u8 mb[8];
        u32 ms = 0u;
        int mn = p_file_read(SEL_MIG_PATH, mb, 8u);
        if (mn == 8 && sel68_parse(mb, cfg.looks, &ms)) {
            sel68_store(ms);
            sel68_note(1u, 0u);
            have = 1u;
            file_sel = ms;
        } else if (mn != -2) {
            sel68_note(0u, 1u);
        }
    }
    st.selfile = sel68_selfile();
    st.selbad = sel68_selbad();

    st.loaded = hold74_preload(cfg.looks);
    st.mask = hold74_mask();

    sel = (have == 1u) ? file_sel : cfg.lutsel0;
    if (sel >= cfg.looks) sel = 0u;
    st.sel = sel;

    /* The one site + the live source.  prepare() runs FIRST: it sets g_lut3d_live_pack /
     * g_lut3d_live_serial and the factory flag, so the first relay entry after the hook install
     * already has a valid table.  A missing file = the FACTORY slot: the hook is still installed
     * (B) and the relay writes flags/mode 0. */
    lut3d_site2_enable(0u);
    lut3d_fast_enable(1u);
    lut3d_relay_config(1u, 0u);
    rc = hold74_prepare(sel);
    st.arm = rc;
    if (rc != LUT_OK) { st.why = 0xE3u; st.verdict = VD_REFUSE; return; }
    /* install the 12 bytes ONCE, in entry, for BOTH look and factory.  Nothing writes a code site
     * afterwards; a factory slot is just g_lut3d_factory=1 so the relay writes flags/mode 0. */
    rc = lut3d_hook_install();
    if (rc != LUT_OK) { st.arm = rc; st.why = 0xE2u; st.verdict = VD_REFUSE; return; }

    st.sites = hold74_sites();
    st.off = hold74_off();

    /* navv77: the BOOT name.  No task exists, so this is the only chance to publish the look the
     * camera starts with (the factory slot publishes OFF).  The relay paints it on its first
     * exchange. */
    toast79_boot(sel, hold74_off(), p_ticks());
    hold74_start();                     /* telemetry block + g_hold_armed; NO task            */
    st.verdict = st.off ? VD_OFF : VD_LUT;
}

/* ===========================================================================
 * the log -- ONE line, one card write, written by entry() only.  Nothing in the render path writes
 * a file (the long-press events live in RAM counters + the 0x00B2F200 block; LUTCYCLE=0 note).
 * =========================================================================== */
static void log_entry(void)
{
    sbuf s;
    u32 len;
    s.p = (char *)g_logbuf;
    s.n = (u32)sizeof g_logbuf - 1u;
    sb_s(&s, "FILMX v1 gxld=0x"); sb_x8(&s, p_peek32(0x00A13000u + 4u));
    sb_s(&s, " seal="); sb_d(&s, st.seal);
    sb_s(&s, " guard="); sb_d(&s, st.guard);
    sb_s(&s, " stale="); sb_d(&s, st.stale);
    if (st.guard == GUARD_FOREIGN) {
        sb_s(&s, " gwhy=0x"); sb_x2(&s, st.gwhy);
        sb_s(&s, " gsite=0x"); sb_x8(&s, st.gsite);
        sb_s(&s, " gword=0x"); sb_x8(&s, st.gsitew);
    }
    sb_s(&s, " sites="); sb_d(&s, st.sites);
    sb_s(&s, " lutmode="); sb_d(&s, cfg.lutmode);
    sb_s(&s, " lutsel0="); sb_d(&s, cfg.lutsel0);
    sb_s(&s, " looks="); sb_d(&s, cfg.looks);
    sb_s(&s, " loaded="); sb_d(&s, st.loaded);
    sb_s(&s, " lookmask=0x"); sb_x2(&s, (st.mask >> 8) & 0xFFu); sb_x2(&s, st.mask & 0xFFu);
    sb_s(&s, " hold="); sb_d(&s, cfg.hold_ms);
    sb_s(&s, " cycle="); sb_d(&s, cfg.cycle);
    sb_s(&s, " toast="); sb_d(&s, cfg.toast);
    sb_s(&s, " toastms="); sb_d(&s, cfg.toastms);
    sb_s(&s, " toastfont="); sb_d(&s, cfg.toastfont);
    sb_s(&s, " toastpos="); sb_d(&s, cfg.toastpos);
    sb_s(&s, " toastevery="); sb_d(&s, cfg.toastevery);
    sb_s(&s, " toastscale="); sb_d(&s, cfg.toastscale);
    sb_s(&s, " toastbg="); sb_d(&s, cfg.toastbg);
    sb_s(&s, " tgate="); sb_d(&s, cfg.toastgate);
    /* THE CRITERION, READ NOW.  tscreen is the cell's value in entry context; tscr (below) is the
     * LAST value the gate read during the previous flight -- that is the one that says what the
     * camera really does in the live view and in the menu. */
    {
        u32 sc = (u32)p_peek16(T79_UI_SCREEN);
        sb_s(&s, " tscreen=0x"); sb_x2(&s, (sc >> 8) & 0xFFu); sb_x2(&s, sc & 0xFFu);
    }
    if (cfg.toastclamp) sb_s(&s, " toastclamp=1");
    if (cfg.clamp) sb_s(&s, " holdclamp=1");
    if (g_cfg_clip) sb_s(&s, " cfgclip=1");
    if (cfg.lutb) sb_s(&s, " lutbign=1");       /* requested, ignored: one site only          */
    sb_s(&s, " keyaddr=0x"); sb_x8(&s, HOLD_KEY_ADDR);
    sb_s(&s, " keybad=0 holdkey=");
    if (cfg.holdkey == 1u) sb_s(&s, "afae");
    else if (cfg.holdkey == 2u) sb_s(&s, "disp");
    else if (cfg.holdkey == 3u) sb_s(&s, "custom");
    else sb_s(&s, "fn2");
    sb_s(&s, " holdbits=0x"); sb_x8(&s, cfg.keybits);
    sb_s(&s, " sel="); sb_d(&s, st.sel);
    sb_s(&s, " selfile="); sb_d(&s, st.selfile);
    sb_s(&s, " selbad="); sb_d(&s, st.selbad);
    sb_s(&s, " selw="); sb_d(&s, sel68_selw());
    sb_s(&s, " seltry="); sb_d(&s, sel68_seltry());
    sb_s(&s, " selmig="); sb_d(&s, cfg.selmig);
    if (st.telok) {
        sb_s(&s, " tasks="); sb_d(&s, st.ptasks);
        sb_s(&s, " keys="); sb_d(&s, st.pkeys);
        sb_s(&s, " sw="); sb_d(&s, st.psw);
        sb_s(&s, " holdms="); sb_d(&s, st.phold);
        sb_s(&s, " last="); sb_d(&s, st.plast);
        /* navv78: the gate's own evidence from the previous flight.  tgate=1 + tscr=0x1001 after a
         * menu visit means the relay never ran outside the live view (or never ran at all), not
         * that the gate failed -- see the report's failure list. */
        sb_s(&s, " tscr=0x"); sb_x2(&s, (st.pscr >> 8) & 0xFFu); sb_x2(&s, st.pscr & 0xFFu);
        sb_s(&s, " terase="); sb_d(&s, st.perase);
    } else {
        sb_s(&s, " pnone=1");
    }
    sb_s(&s, " off="); sb_d(&s, st.off);
    sb_s(&s, " arm=0x"); sb_x2(&s, st.arm & 0xFFu);
    if (st.why) { sb_s(&s, " why=0x"); sb_x2(&s, st.why & 0xFFu); }
    sb_s(&s, " site=0x"); sb_x8(&s, LUT_SITE);
    sb_s(&s, " stub=0x"); sb_x8(&s, LUT_STUB);
    /* navv74: the one shape difference to navv68, stated in the log so a card can never be
     * confused between the two: no kernel task exists, the FSM runs in the apply relay, and the
     * time base is the firmware tick cell the relay reads. */
    sb_s(&s, " task=none fsm=relay tick=0x"); sb_x8(&s, HOLD74_TICK_CELL);
    sb_s(&s, " verdict=");
    if (st.verdict == VD_LUT) sb_s(&s, "lut");
    else if (st.verdict == VD_NONE) sb_s(&s, "none");
    else if (st.verdict == VD_FAIL) sb_s(&s, "fail");
    else if (st.verdict == VD_OFF) sb_s(&s, "off");
    else sb_s(&s, "refuse");
    sb_s(&s, " when=install\n");
    len = (u32)((s.p) - (char *)g_logbuf);
    (void)p_file_write(LOG_PATH, g_logbuf, len);            /* swallow: PAYLOAD-RULES 5 */
}

/* ===========================================================================
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * =========================================================================== */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];
    for (i = 0; i < dbytes % 4u; i++)
        ((u8 *)__data_start)[dbytes / 4u * 4u + i] = ((const u8 *)__data_load)[dbytes / 4u * 4u + i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    /* navv6 PAYLOAD SELF-CHECK, unchanged from navv50: a damaged/trailing-byte image returns
     * before init_mem() and before any card or firmware access, which lands on the loader stub's
     * .Ldone -- the camera behaves exactly as if the card carried no payload. */
    const unsigned *gx = (const unsigned *)0x00A13000u;
    const loader_status *ls = (const loader_status *)status;
    int vrc = payload_verify(gx, gx[1], ls->bytes_read);
    if (vrc != PV_OK && !(vrc == PV_NO_TRAILER && ls->bytes_read == gx[1])) return 0;
    if (p_peek32(ENTRY_GATE_ADDR) == ENTRY_GATE_MAGIC &&
        p_peek32(ENTRY_GATE_ADDR + 4u) == (u32)~ENTRY_GATE_MAGIC) return 0;
    p_poke32(ENTRY_GATE_ADDR, ENTRY_GATE_MAGIC);
    p_poke32(ENTRY_GATE_ADDR + 4u, (u32)~ENTRY_GATE_MAGIC);
    init_mem();
    st.seal = (u32)vrc;

    /* 1) the guard FIRST -- before the card is read, exactly as navv50 ordered it.  Read-only. */
    guard_ro();
    /* 2) the card's LUT keys */
    cfg_load();
    /* 3) previous flight's RAM telemetry (read + log, then clear for this flight) */
    {
        u32 t[7];
        st.telok = tel68_entry_read(t);
        if (st.telok) {
            st.ptasks = t[0]; st.pkeys = t[1]; st.psw = t[2]; st.phold = t[3]; st.plast = t[4];
            st.pscr = t[5]; st.perase = t[6];
        }
        tel68_entry_reset();
    }
    /* 4) the only behaviour this payload has: preload, arm one look, start ONE task */
    hold_run();
    /* 5) one line of evidence */
    log_entry();
    return 0;
}
