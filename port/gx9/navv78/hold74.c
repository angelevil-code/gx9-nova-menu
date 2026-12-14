/* hold74.c -- see hold74.h.  navv74: the long-press switcher WITHOUT a kernel task.
 *
 * TWO HALVES
 *   entry():  hold74_config()  ->  hold74_preload()  ->  hold74_prepare()  ->  hold74_start()
 *             the only file I/O, the only card access, the only C in this module.
 *   relay:    lut_relay.S, once per firmware apply: read the key word, run the FSM, switch the
 *             live table pointer (three stores), persist the selection (three stores + 1 line
 *             clean + DSB) and publish the 32-byte telemetry block (one line clean + DSB).
 *
 * THERE IS NO acre_tsk / dly_tsk / task stack / task body IN THIS FILE.  The 2026-12-14 hardware
 * bisect (cards A/C with the 10 ms task: dead Wi-Fi; card B without it: stable) is the reason this
 * file exists at all.
 *
 * The packs, pointers, serials and selection cells are plain RAM the relay reads by symbol name;
 * see hold74.h for the shared-global contract.
 */
#include "hold74.h"
#include "lut_hook.h"
#include "lut3d_lite.h"
#include "tel68.h"

/* ---- preloaded looks ---------------------------------------------------------------------- */
u16 g_hold_pack[HOLD_LOOKS_MAX][LUT3D_PACKED_U16] __attribute__((aligned(4)));
u32 g_hold_ptr[HOLD_LOOKS_MAX];         /* &g_hold_pack[n] -- what the relay copies            */
u32 g_hold_serial[HOLD_LOOKS_MAX];      /* the nonce'd serial the relay must publish           */
u32 g_hold_cell1[HOLD_LOOKS_MAX];       /* selection record word 1: slot|~slot|crc|0xA5        */

/* ---- gesture state, shared with lut_relay.S ---------------------------------------------- */
volatile u32 g_hold_ms = HOLD_MS_DEFAULT;
volatile u8  g_hold_cycle = 1u;
volatile u8  g_hold_looks = HOLD_LOOKS_MAX;
volatile u32 g_hold_mask;
volatile u32 g_hold_keybits = HOLD_KEY_FN2;
volatile u8  g_hold_cur;
volatile u8  g_hold_lvl = 1u;           /* 1 at start: a key already held when the FSM arms is
                                         * treated as consumed -- no switch at boot          */
volatile u8  g_hold_consumed = 1u;
volatile u8  g_hold_armed;
volatile u32 g_hold_t0;
volatile u32 g_hold_keys;
volatile u32 g_hold_releases;
volatile u32 g_hold_hits;
volatile u32 g_hold_switches;
volatile u32 g_hold_swfail;
volatile u32 g_hold_nocycle;
volatile u32 g_hold_frames;
volatile u32 g_hold_maxhold;
volatile u8  g_hold_telleft = (u8)HOLD74_TEL_PERIOD;
volatile u8  g_tel_dirty;               /* 1 = the relay must publish the telemetry block       */

/* ---- entry-side bookkeeping --------------------------------------------------------------- */
static u32 g_ok;                        /* bit n = g_hold_pack[n] holds a valid look            */
static u32 g_loaded;
static u32 g_clamped;
static u32 g_sites;                     /* 1 = the 12-byte hook is installed (look OR factory)  */
static u32 g_prepared;
static u32 g_started;

/* ===========================================================================
 * configuration (entry)
 * =========================================================================== */
void hold74_config(u32 hold_ms, u32 cycle, u32 looks, u32 key_bits)
{
    g_clamped = 0u;
    if (hold_ms < HOLD_MS_MIN) { hold_ms = HOLD_MS_MIN; g_clamped = 1u; }
    if (hold_ms > HOLD_MS_MAX) { hold_ms = HOLD_MS_MAX; g_clamped = 1u; }
    g_hold_ms = hold_ms;
    g_hold_cycle = cycle ? 1u : 0u;
    if (looks == 0u) looks = 1u;
    if (looks > HOLD_LOOKS_MAX) looks = HOLD_LOOKS_MAX;
    g_hold_looks = (u8)looks;
    g_hold_keybits = key_bits ? key_bits : HOLD_KEY_FN2;
}

u32 hold74_config_bad(void) { return g_clamped; }
u32 hold74_key_bits(void)   { return g_hold_keybits; }

/* ===========================================================================
 * preload (entry; the ONLY file I/O in this module)
 * =========================================================================== */
u32 hold74_preload(u32 looks)
{
    u32 i, rc, n = 0u;
    u32 serial[HOLD_LOOKS_MAX];

    if (looks == 0u) looks = 1u;
    if (looks > HOLD_LOOKS_MAX) looks = HOLD_LOOKS_MAX;
    g_hold_looks = (u8)looks;
    g_ok = 0u;
    g_loaded = 0u;
    g_hold_mask = 0u;

    for (i = 0; i < HOLD_LOOKS_MAX; i++) {
        g_hold_ptr[i] = (u32)g_hold_pack[i];
        g_hold_serial[i] = 0u;
        g_hold_cell1[i] = 0u;
        serial[i] = 0u;
    }

    for (i = 0; i < looks; i++) {
        rc = lut3d_look_preload(i, g_hold_pack[i], &serial[i]);
        if (rc == LUT_OK) { g_ok |= (1u << i); n++; }
    }
    /* navv37's first-boot-after-insert race: if the first pass loaded NOTHING, retry just the
     * failures once.  A partial pass is not retried -- the slots that did load are enough to run,
     * and a second pass would only lengthen the mount window. */
    if (n == 0u) {
        for (i = 0; i < looks; i++) {
            if (g_ok & (1u << i)) continue;
            rc = lut3d_look_preload(i, g_hold_pack[i], &serial[i]);
            if (rc == LUT_OK) { g_ok |= (1u << i); n++; }
        }
    }
    g_loaded = n;
    g_hold_mask = g_ok;

    /* The serial each loaded look must publish: the file's own 32-bit serial passed through this
     * flight's nonce -- the same lut3d_nonce_apply() navv68's commit called at switch time, moved
     * to entry because the relay cannot call C.  The nonce exists to defeat the firmware's
     * "signature unchanged -> do not upload" gate; the delivery card's look files carry distinct
     * serials, so the twelve published signatures stay distinct and a switch always repaints. */
    for (i = 0; i < looks; i++) {
        if (!(g_ok & (1u << i))) continue;
        g_hold_serial[i] = lut3d_live_serial_prepare(serial[i]);
    }
    return n;
}

/* ===========================================================================
 * prepare (entry): the FSM's tables, the tick-cell validation, the live source
 * =========================================================================== */
static u32 tick_ok(void)
{
    /* Fail-closed: the three instruction words that make the cell address a FACT.  If the firmware
     * moved, entry installs no hook at all (the camera behaves as if the card carried no payload)
     * instead of letting the relay read a random word as a millisecond counter. */
    if (p_peek16(HOLD74_TICK_FN) != HOLD74_TICK_PUSH) return 0u;
    if (p_peek16(HOLD74_TICK_FN + 6u) != HOLD74_TICK_LDR) return 0u;
    if (p_peek32(HOLD74_TICK_LIT) != HOLD74_TICK_CELL) return 0u;
    return 1u;
}

u32 hold74_prepare(u32 look)
{
    u32 i;

    if (!tick_ok()) return HOLD_WHY_TICK;
    if (!g_hold_looks) return HOLD_WHY_INIT;
    if (look >= g_hold_looks) return HOLD_WHY_LOOK;

    /* the selection records: the same 8 bytes sel68_store() used to write from the task, now one
     * word of a precomputed table the relay indexes by slot (the CRC8 is not evaluated in the
     * render path). */
    for (i = 0; i < g_hold_looks; i++) g_hold_cell1[i] = sel68_cell_word1(i);

    g_hold_cur = (u8)look;
    g_hold_lvl = 1u;                    /* ignore a key already held at boot, see hold74.h     */
    g_hold_consumed = 1u;
    g_hold_armed = 0u;
    g_hold_t0 = 0u;
    g_hold_keys = 0u;
    g_hold_releases = 0u;
    g_hold_hits = 0u;
    g_hold_switches = 0u;
    g_hold_swfail = 0u;
    g_hold_nocycle = 0u;
    g_hold_frames = 0u;
    g_hold_maxhold = 0u;
    g_hold_telleft = (u8)HOLD74_TEL_PERIOD;

    /* THE LIVE SOURCE.  A loaded look points the relay at the preloaded pack + its nonce'd
     * serial; a missing file is the FACTORY slot, where the relay writes flags/mode 0.  Setting
     * this BEFORE lut3d_hook_install() matters: the first relay entry must never read a zero
     * pointer. */
    if (g_ok & (1u << look)) {
        g_lut3d_live_pack = (u32)g_hold_pack[look];
        g_lut3d_live_serial = g_hold_serial[look];
        g_lut3d_factory = 0u;
    } else {
        g_lut3d_factory = 1u;
    }
    g_lut3d_on = 1u;
    g_lut3d_repaint = 1u;               /* the first apply must not take the write-once skip    */
    g_sites = 1u;
    g_prepared = 1u;
    return LUT_OK;
}

/* ===========================================================================
 * start (entry, after the hook is installed): telemetry + let the FSM run
 * =========================================================================== */
void hold74_start(void)
{
    if (g_started) return;
    g_started = 1u;
    /* the ordering is deliberate: the telemetry block is valid and empty BEFORE the FSM is armed,
     * so a flight that dies in the first frames still leaves a readable block ("frames=0"). */
    tel68_task_start();
    g_hold_armed = 1u;
}

u32 hold74_prepared(void) { return g_prepared; }

/* ===========================================================================
 * state accessors
 * =========================================================================== */
u32 hold74_loaded(void)        { return g_loaded; }
u32 hold74_mask(void)          { return g_ok; }
u32 hold74_cur(void)           { return g_hold_cur; }
u32 hold74_keys(void)          { return g_hold_keys; }
u32 hold74_releases(void)      { return g_hold_releases; }
u32 hold74_hits(void)          { return g_hold_hits; }
u32 hold74_switches(void)      { return g_hold_switches; }
u32 hold74_swfail(void)        { return g_hold_swfail; }
u32 hold74_nocycle(void)       { return g_hold_nocycle; }
u32 hold74_frames(void)        { return g_hold_frames; }
u32 hold74_maxhold(void)       { return g_hold_maxhold; }
u32 hold74_hold_ms(void)       { return g_hold_ms; }
u32 hold74_cycle(void)         { return g_hold_cycle; }
u32 hold74_hold_clamped(void)  { return g_clamped; }
u32 hold74_sites(void)         { return g_sites; }
/* whether the FACTORY slot is live is the relay's own flag: a switch can move it, so this
 * accessor must not return the boot-time snapshot. */
u32 hold74_off(void)           { return g_lut3d_factory ? 1u : 0u; }
const u16 *hold74_pack(u32 look) { return look < HOLD_LOOKS_MAX ? g_hold_pack[look] : 0; }
u32 hold74_serial(u32 look)    { return look < HOLD_LOOKS_MAX ? g_hold_serial[look] : 0u; }
u32 hold74_cell1(u32 look)     { return look < HOLD_LOOKS_MAX ? g_hold_cell1[look] : 0u; }
