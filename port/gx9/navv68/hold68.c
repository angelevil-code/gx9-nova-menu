/* hold68.c -- see hold68.h.  One task, one key word read per tick, twelve packs in RAM.
 *
 * WHY THE TABLE IS NOT READ WHEN THE KEY IS HELD
 *   navv46's root cause was a 10 ms task doing card I/O while entry() was still inside the mount
 *   worker; navv43's was a card read inside the display exchange callback.  Both are "file I/O in
 *   a context that must not block".  So this module has exactly two halves:
 *
 *     entry():  hold68_preload()  -> 12 x p_file_read into g_pack[]           (I/O, once)
 *     task:     hold68_tick()     -> key read + section write + firm apply    (no I/O, ever)
 *
 *   The suite counts p_fopen/fs_* calls during a whole simulated session: the task's share is 0.
 * =========================================================================== */
#include "hold68.h"
#include "tel68.h"
#include "lut_hook.h"
#include "lut3d_lite.h"

/* ---- preloaded looks ---------------------------------------------------------------------- */
static u16 g_pack[HOLD_LOOKS_MAX][LUT3D_PACKED_U16] __attribute__((aligned(4)));
static u32 g_serial[HOLD_LOOKS_MAX];
static u8  g_why[HOLD_LOOKS_MAX];
static u32 g_ok;                       /* bit n = g_pack[n] holds a valid look                 */
static u32 g_loaded;
static u32 g_looks = HOLD_LOOKS_MAX;

/* ---- gesture state ------------------------------------------------------------------------ */
static u32 g_hold_ms = HOLD_MS_DEFAULT;
static u32 g_hold_clamped;
static u32 g_cycle = 1u;
static u32 g_key_bits = HOLD_KEY_FN2;   /* HOLDKEY: fn2 (default) / afae / disp / custom      */

static u32 g_cur;                      /* the slot now live (look or factory)                  */
static u32 g_sites;                    /* 1 = LUT_SITE patched, 0 = factory (site restored)    */
static u32 g_off;                      /* 1 = factory slot: section flags/mode 0               */
static u32 g_lvl = 1u;                 /* level memory; 1 at start = "a press was already seen"
                                        * so a key held while the task starts is ignored until
                                        * the user lets go (never switch on boot)              */
static u32 g_consumed = 1u;            /* this press already produced its one action           */
static u32 g_t0;                       /* p_ticks() of the edge                                 */
static u32 g_armed;

/* ---- counters (RAM only; the card log is written by entry(), never by the task) ----------- */
static u32 g_presses, g_releases, g_hits, g_switches, g_swfail, g_nocycle;
static u32 g_key_reads;
static u32 g_commit_rc;

/* ---- the task ----------------------------------------------------------------------------- */
static u8 g_stack[HOLD_STACK] __attribute__((aligned(8)));
static T_CTSK g_ct;
static u32 g_task_id, g_acre_rc, g_booted, g_started;

/* ===========================================================================
 * configuration (entry)
 * =========================================================================== */
void hold68_config(u32 hold_ms, u32 cycle, u32 looks, u32 key_bits)
{
    g_hold_clamped = 0u;
    if (hold_ms < HOLD_MS_MIN) { hold_ms = HOLD_MS_MIN; g_hold_clamped = 1u; }
    if (hold_ms > HOLD_MS_MAX) { hold_ms = HOLD_MS_MAX; g_hold_clamped = 1u; }
    g_hold_ms = hold_ms;
    g_cycle = cycle ? 1u : 0u;
    if (looks == 0u) looks = 1u;
    if (looks > HOLD_LOOKS_MAX) looks = HOLD_LOOKS_MAX;
    g_looks = looks;
    g_key_bits = key_bits ? key_bits : HOLD_KEY_FN2;
}

/* ===========================================================================
 * preload (entry; the ONLY file I/O in this module)
 * =========================================================================== */
u32 hold68_preload(u32 looks)
{
    u32 i, rc, n = 0u;

    if (looks == 0u) looks = 1u;
    if (looks > HOLD_LOOKS_MAX) looks = HOLD_LOOKS_MAX;
    g_looks = looks;
    g_ok = 0u;
    g_loaded = 0u;

    for (i = 0; i < g_looks; i++) {
        rc = lut3d_look_preload(i, g_pack[i], &g_serial[i]);
        g_why[i] = (u8)rc;
        if (rc == LUT_OK) { g_ok |= (1u << i); n++; }
    }
    /* navv37's first-boot-after-insert race: if the first pass loaded NOTHING, retry just the
     * failures once.  A partial pass is not retried -- the slots that did load are enough to
     * run, and a second pass would only lengthen the mount window. */
    if (n == 0u) {
        for (i = 0; i < g_looks; i++) {
            if (g_ok & (1u << i)) continue;
            rc = lut3d_look_preload(i, g_pack[i], &g_serial[i]);
            g_why[i] = (u8)rc;
            if (rc == LUT_OK) { g_ok |= (1u << i); n++; }
        }
    }
    g_loaded = n;
    return n;
}

/* ===========================================================================
 * the switch (task context; RAM-only pack swap; no I/O, no section store)
 * =========================================================================== */
/* Apply one slot.  A slot whose NOVALU<n>.BIN was not loaded is the FACTORY slot:
 *   - look:    RAM swap + (re)install the 12-byte hook if the factory path removed it;
 *   - factory: zero the live section's flags/mode through the relay's captured pointer, then
 *              restore the 4-byte site (the 8-byte trampoline stays inert).
 * Both are "switch" operations; neither reads the card. */
static u32 hold68_apply_slot(u32 slot)
{
    u32 rc;
    if (g_ok & (1u << slot)) {
        rc = lut3d_live_commit(g_pack[slot], g_serial[slot]);
        if (rc == LUT_OK) rc = lut3d_live_start();
        if (rc == LUT_OK) { g_sites = 1u; g_off = 0u; }
    } else {
        rc = lut3d_live_stop();
        if (rc == LUT_OK) { g_sites = 1u; g_off = 1u; }   /* B: hook stays installed */
    }
    g_commit_rc = rc;
    return rc;
}

/* The next LOADED slot after g_cur, wrapping.  A card with < 2 loaded looks produces no switch
 * (there is no "next"), and that is counted (g_nocycle) rather than silently rewriting the same
 * table. */
/* Every slot is a cycle position: a loaded look, or the FACTORY slot (missing file).  The
 * factory slots are NOT skipped -- that is the whole point of "delete a look file and that slot
 * becomes factory".  With fewer than two slots there is nowhere to go; count it and stay. */
static u32 hold68_switch_next(void)
{
    u32 step, next, rc;

    if (g_looks < 2u) { g_nocycle++; return HOLD_WHY_NOLOAD; }
    step = 1u;
    next = g_cur + step;
    if (next >= g_looks) next -= g_looks;           /* no division: the payload is freestanding */
    rc = hold68_apply_slot(next);
    if (rc != LUT_OK) { g_swfail++; return HOLD_WHY_COMMIT; }
    g_cur = next;
    g_switches++;
    sel68_store(next);                              /* fixed RAM, 3 stores + DSB; NO fs          */
    tel68_switch();
    return HOLD_OK;
}

/* ===========================================================================
 * arm + start (entry)
 * =========================================================================== */
u32 hold68_arm(u32 look)
{
    u32 rc;

    if (!g_looks) return HOLD_WHY_INIT;
    if (look >= g_looks) return HOLD_WHY_LOOK;
    g_cur = look;
    g_armed = 0u;
    rc = hold68_apply_slot(look);            /* look -> hook up; factory -> hook down          */
    if (rc != LUT_OK) return rc;
    g_armed = 1u;
    return LUT_OK;
}

static void hold68_task(u32 exinf)
{
    (void)exinf;
    g_booted = 1u;
    /* navv45: yield first.  A task created at priority 125 preempts entry() three instructions
     * after acre_tsk() on the real camera; dly_tsk() is the one act that hands the CPU back to
     * the mount worker, so the first sample happens a full period AFTER entry() returned.  This
     * body does no I/O at all, but the ordering is kept: it is the shape the hardware proved. */
    dly_tsk(HOLD_TICK_MS);
    for (;;) {
        hold68_tick();
        dly_tsk(HOLD_TICK_MS);
    }
}

void hold68_start(void)
{
    int id;

    if (g_started) return;
    g_started = 1u;
    g_ct.tskatr = TA_ACT;
    g_ct.exinf = 0u;
    g_ct.task = hold68_task;
    g_ct.itskpri = HOLD_PRIO;
    g_ct.stksz = (u32)sizeof g_stack;
    g_ct.stk = g_stack;
    tel68_task_start();               /* RAM-only: publish a fresh, valid telemetry block        */
    id = acre_tsk(&g_ct);
    g_acre_rc = (u32)id;
    g_task_id = (id > 0) ? (u32)id : 0u;
}

/* ===========================================================================
 * ONE TICK (task context)
 * ===========================================================================
 *   release  -> level 0, rearm; a short press has already ended here and did nothing
 *   press    -> level 1, record t0, count the edge; an action is not due yet
 *   still on -> if the action is not consumed and now - t0 >= LUTHOLD: consume + (switch)
 *
 * `g_lvl` starts at 1 and `g_consumed` at 1, so a key that happens to be held when the task
 * starts is treated as already-consumed: no switch at boot, and the next press needs a real
 * release first.  `g_consumed` is what makes "hold and keep holding" produce ONE switch: while
 * the key stays down the edge never repeats and the consumed flag never clears.
 * =========================================================================== */
void hold68_tick(void)
{
    u32 on, now;

    if (!g_armed) return;
    now = p_ticks();
    on = (p_peek32(HOLD_KEY_ADDR) & g_key_bits) ? 1u : 0u;
    g_key_reads++;
    tel68_tick(now);                    /* RAM-only, no fs                                     */

    if (!on) {
        if (g_lvl) { g_lvl = 0u; g_consumed = 0u; g_releases++; }
        return;
    }
    if (!g_lvl) {                       /* the 0 -> 1 edge: this is a NEW press               */
        g_lvl = 1u;
        g_t0 = now;
        g_consumed = 0u;
        g_presses++;
        tel68_key();
        return;
    }
    if (g_consumed) return;             /* this press already produced its one action          */
    if ((u32)(now - g_t0) >= g_hold_ms) {
        g_consumed = 1u;                /* before the switch: never re-enter it                */
        g_hits++;
        tel68_hold((u32)(now - g_t0));
        if (g_cycle) (void)hold68_switch_next();
    }
}

/* ===========================================================================
 * state accessors
 * =========================================================================== */
u32 hold68_loaded(void)        { return g_loaded; }
u32 hold68_mask(void)          { return g_ok; }
u32 hold68_cur(void)           { return g_cur; }
u32 hold68_presses(void)       { return g_presses; }
u32 hold68_releases(void)      { return g_releases; }
u32 hold68_hits(void)          { return g_hits; }
u32 hold68_switches(void)      { return g_switches; }
u32 hold68_swfail(void)        { return g_swfail; }
u32 hold68_nocycle(void)       { return g_nocycle; }
u32 hold68_commit_rc(void)     { return g_commit_rc; }
u32 hold68_task_id(void)       { return g_task_id; }
u32 hold68_acre_rc(void)       { return g_acre_rc; }
u32 hold68_task_booted(void)   { return g_booted; }
u32 hold68_hold_ms(void)       { return g_hold_ms; }
u32 hold68_hold_clamped(void)  { return g_hold_clamped; }
u32 hold68_key_reads(void)     { return g_key_reads; }
u32 hold68_key_bits(void)      { return g_key_bits; }
u32 hold68_sites(void)         { return g_sites; }
u32 hold68_off(void)           { return g_off; }
const u16 *hold68_look_pack(u32 look) { return look < HOLD_LOOKS_MAX ? g_pack[look] : 0; }
