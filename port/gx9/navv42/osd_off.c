/* osd_off.c -- navv4: turn the camera's OSD plane off while our frozen frame stays up.
 *
 * Contract and evidence: osd_off.h and reports/osd-deep-2026-12-08.md.  This file is freestanding:
 * no libc, no firmware call except the three the replay needs (visibility builder, applier, lock 13),
 * and no write outside v[8] (LCD output only) and the 28-byte trampoline / 4 applier bytes that the
 * install owns.
 *
 * Layout of the loader-slot padding (STUB_SLOT is 0x03E9F098, 104 B):
 *   0x03E9F098 + 0..47   NOVAHOLD's swap trampoline, written by navanav's install()
 *   0x03E9F0C8 + 0..27   this file's visibility trampoline (stubv.S), written only when OSDOFF=1
 *   0x03E9F0E4 + 0..27   0xFF, untouched
 * So OSDOFF=0 never writes a byte here and the v3 swap path is exactly unchanged.
 */
#include "plat_gx9.h"
#include "osd_off.h"
#include "smp_sync.h"

/* ---- firmware facts (bytes/addresses verified in reports/osd-deep-2026-12-08.md) ---- */
#define OSD_APPLIER      0x0407F9AAu   /* push {r4,lr}; sub sp,#0x138; mov r4,r0             */
#define OSD_CONT         0x0407F9AEu   /* mov r4,r0 (the 5th byte after the 4 displaced)     */
#define OSD_APPLIER_ORIG 0xB0CEB510u   /* bytes 10 B5 CE B0, little endian                   */
#define OSD_STUBV        0x03E9F0C8u   /* right after NOVAHOLD's 48 B swap trampoline         */
#define OSD_STUBV_LEN    28u
#define OSD_STUBV_HOOK   0x18u         /* the one literal in the trampoline                   */
#define OSD_SLOT_END     0x03E9F100u
#define OSD_LOADER_W0    0x03E9F000u   /* the slot that must still start with the loader stub */
#define OSD_BUILDER      0x0406C2B2u   /* AVIO plane visibility builder: (out, mask, force)   */
#define OSD_LOCK_ACQ     0x0406C278u   /* spinlock 0x13 acquire                               */
#define OSD_LOCK_REL     0x0406C6D6u   /* spinlock 0x13 release                               */
#define OSD_LOCK_ID      0x13u
#define OSD_SHADOW       0x05EE5DE4u   /* per-output display shadow block, stride 0x400       */
#define OSD_REG_UI       0x190u        /* UI plane mode: our frame; must never move           */
#define OSD_REG_UI_SRC   0x120u        /* UI plane source: our front buffer                   */
#define OSD_REG_OSD0     0x1CCu        /* OSD plane A control word (bit0 = enable)            */
#define OSD_REG_OSD1     0x20Cu        /* OSD plane B control word (bit0 = enable)            */

#define OSD_MAGIC        0x4F534446u   /* "OSDF" */
#define THUMB(fn)        (((u32)(void *)(fn)) | 1u)

extern const u8 stubv_blob[], stubv_blob_end[];

typedef void (*osd_apply_fn)(u32 *v);
typedef void (*osd_lock_fn)(u32 id, u32 *ctx);
typedef void (*osd_build_fn)(u32 out, u32 mask, u32 force);

static struct {
    u32 magic;
    u32 status;                 /* OSD_* code of the last install/replay                    */
    u32 calls;                  /* filter entries while installed                          */
    u32 cleared;                /* v[8] forced 0 (LCD)                                     */
    u32 rejected;               /* bad pointer / output > 1                                */
    u32 skipped_blank;          /* v[1] == 0: output is being blanked                      */
    u8  installed;
    u8  armed;
    u8  adopt;                  /* the site already held OUR B.W (a previous flight)       */
    u8  have[2];                /* last_v[] valid per output                               */
    u8  menu;                   /* navv38: installed in MENU-SCOPED mode (hide on demand)  */
    u8  both;                   /* navv38: the filter also clears v[9] (OSD plane B)       */
    u8  v8;                     /* navv42: the filter forces v[8] off (OSDV8, default 1)   */
    u32 switches;               /* navv38: hide/show transitions that verified OK          */
    u32 fixes;                  /* navv42: re-assertions of the off state (log osdfix=)     */
    u32 site;                   /* the applier word read at install (log osdsite=)         */
    u32 patch;                  /* the B.W word this module installs (0 = never built)     */
    u32 rel;                    /* restore verdict (log osdrel=: OSD_REL_*)                */
    u32 last_v[2][11];          /* the firmware's own record, for replay                   */
} g;

static u32 ro_u32(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24); }

/* Thumb-2 B.W T4, the same encoder navanav.c uses for the swap funnel. */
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

/* navv7: one IRQ-locked SMP broadcast instead of the local ICIALLU-only helper.  The range is
 * exactly the 28 bytes this module wrote (the 28 bytes that follow belong to MUTEKEY=2's thunk). */
static void cache_sync(void) { gx9_code_sync(OSD_STUBV, OSD_STUBV_LEN); }

static u32 slot_all_ff(void)
{
    u32 i;
    for (i = 0; i < OSD_STUBV_LEN; i++) if (p_peek8(OSD_STUBV + i) != 0xFFu) return 0;
    return 1;
}

/* put the applier prologue back and read it back.  The ONLY writer of those bytes on the way
 * out; the caller decides whether writing is allowed. */
static u32 put_orig(void)
{
    u8 orig[4];
    u32 ok;
    orig[0] = (u8)OSD_APPLIER_ORIG; orig[1] = (u8)(OSD_APPLIER_ORIG >> 8);
    orig[2] = (u8)(OSD_APPLIER_ORIG >> 16); orig[3] = (u8)(OSD_APPLIER_ORIG >> 24);
    gx9_code_write(OSD_APPLIER, orig, 4u);       /* IRQ-locked stores + SMP broadcast (navv7) */
    ok = (p_peek32(OSD_APPLIER) == OSD_APPLIER_ORIG) ? 1u : 0u;
    if (!ok) {                                   /* one retry, then leave the pass-through stub */
        gx9_code_write(OSD_APPLIER, orig, 4u);
        ok = (p_peek32(OSD_APPLIER) == OSD_APPLIER_ORIG) ? 1u : 0u;
    }
    return ok ? OSD_REL_OK : OSD_REL_READBK;
}

/* restore the applier prologue only when the site still holds OUR B.W; OSD_REL_* verdict.
 * The trampoline is deliberately NOT touched here (P0-1/P0-3). */
static u32 restore_site(void)
{
    if (!g.patch) return OSD_REL_NONE;
    if (p_peek32(OSD_APPLIER) != g.patch) return OSD_REL_NOTOURS;  /* never over foreign bytes */
    return put_orig();
}

static void lock_acq(u32 *ctx) { ((osd_lock_fn)THUMB(OSD_LOCK_ACQ))(OSD_LOCK_ID, ctx); }
static void lock_rel(u32 *ctx) { ((osd_lock_fn)THUMB(OSD_LOCK_REL))(OSD_LOCK_ID, ctx); }

/* Replay one saved record through the patched entry.  armed=0 makes it a pass-through restore;
 * armed=1 makes the filter clear v[8]. */
static void replay(const u32 *v)
{
    u32 tmp[11], ctx = 0, i;
    for (i = 0; i < 11u; i++) tmp[i] = v[i];
    lock_acq(&ctx);
    ((osd_apply_fn)THUMB(OSD_APPLIER))(tmp);
    lock_rel(&ctx);
}

/* ---- the filter itself ---------------------------------------------------------------
 * Called from the trampoline with r0 = the 11-word visibility record.  It runs on the display
 * builder task with lock 0x13 held and IRQs off: no firmware call, no blocking, no division.
 * The firmware's record is saved BEFORE anything is modified so disarm() can replay the original.
 */
u32 osd_vis_filter(u32 *v)
{
    u32 out, i;
    /* P0: after a release (or a failed install) g.installed is 0, so a core that still jumps here
     * passes the record through UNCHANGED -- returning 0 makes the trampoline continue into the
     * real applier.  That is the safe failure mode the header promises. */
    if (g.magic != OSD_MAGIC || !g.installed) return 0u;
    if (!v || ((u32)v & 3u)) { g.rejected++; return 0u; }
    out = v[0];
    if (out > 1u) { g.rejected++; return 0u; }
    if (v[1] == 0u) { g.skipped_blank++; return 0u; }   /* output being blanked: nothing to hide */
    g.calls++;
    for (i = 0; i < 11u; i++) g.last_v[out][i] = v[i];
    g.have[out] = 1u;
    if (!g.armed) return 0u;                            /* installed but not armed: pass through */
    if (out == 0u) {                                    /* LCD only; never v[7]/v[4..6]          */
        /* navv42: v[8] (+0x1CC bit0, OSD plane A -- where the focus grid is drawn) is our A-level
         * field; OSDV8=0 turns just this write off without removing the patch. */
        if (g.v8) v[8] = 0u;
        /* navv38: MENU-SCOPED mode clears the SECOND OSD plane as well.  OSDOFF=1 keeps navv4's
         * bytes exactly (v[9] untouched): the report's evidence only names v[8].  The menu mode
         * has to cover "whatever the camera paints on an OSD plane", and the firmware's own
         * all-planes-off helper (0x04068F02) also clears +0x20C bit0 -- v[9] writes that same
         * bit, so this is the firmware's own operation, restricted to the LCD output. */
        if (g.both) v[9] = 0u;
        g.cleared++;
    }
    return 1u;
}

unsigned osd_off_installed(void) { return g.installed ? 1u : 0u; }
unsigned osd_off_armed(void) { return (g.installed && g.armed) ? 1u : 0u; }
unsigned osd_off_status(void) { return g.status; }
unsigned osd_off_shadow(void) { return p_peek32(OSD_SHADOW + OSD_REG_OSD0); }
unsigned osd_off_site_word(void) { return g.site; }
unsigned osd_off_rel(void) { return g.rel; }

unsigned osd_off_slot_matches(void)
{
    const u8 *b = stubv_blob;
    u32 n = (u32)(stubv_blob_end - stubv_blob), i;
    if (n != OSD_STUBV_LEN) return 0u;
    for (i = 0; i < n; i++) {
        if (i >= OSD_STUBV_HOOK && i < OSD_STUBV_HOOK + 4u) continue;   /* filled at run time */
        if (p_peek8(OSD_STUBV + i) != b[i]) return 0u;
    }
    return 1u;
}

/* The fail path after a patch exists: disarm the filter and put the applier back. */
static void fail_after_patch(u32 status)
{
    g.armed = 0;
    if (g.have[0]) replay(g.last_v[0]);                 /* restore the OSD plane we may have cleared */
    g.status = status;
    g.rel = restore_site();         /* restore only OUR word; the trampoline is never wiped */
    g.installed = 0;
    g.armed = 0;
    g.menu = 0;
    g.both = 0;
    g.v8 = 0;
}

/* navv38: ONE install path, two modes.
 *   menu_mode = 0  OSDOFF=1: patch, capture, ARM and replay -- the plane goes off now and stays off
 *                  until disarm().  This is navv4's behaviour, byte for byte.
 *   menu_mode = 1  OSDMENU=1 (an AWAY flight): the same patch, the same capture, then the filter is
 *                  left DISARMED, so the camera's OSD plane is exactly as the camera drew it.  The
 *                  plane is only forced off between osd_off_menu_hide() and osd_off_menu_show().
 * `both` (menu mode only) also clears v[9], the second OSD plane; the legacy mode never does. */
static u32 install_mode(u32 menu_mode, u32 both, u32 v8)
{
    u32 blen = (u32)(stubv_blob_end - stubv_blob);
    u8 bw[4], want[4], tmp[OSD_STUBV_LEN];
    u32 hook, i, ui_mode, ui_src;

    g.status = OSD_OK;
    if (g.installed) return OSD_OK;

    /* (a) the applier's continuation and the loader slot must still be the firmware we analysed */
    if (p_peek8(OSD_CONT) != 0x04u || p_peek8(OSD_CONT + 1u) != 0x46u) {
        g.status = OSD_WHY_CONT; return g.status;
    }
    if (p_peek32(OSD_LOADER_W0) != 0xB088B57Fu) {        /* the swap hook owns the same slot */
        g.status = OSD_WHY_SLOT; return g.status;
    }

    /* (b) the embedded trampoline is the one stubv.S produced: 28 B, zero hook literal, and the
     * replay tail B.W must encode 0x03E9F0C8+0x12 -> 0x0407F9AE exactly. */
    if (blen != OSD_STUBV_LEN) { g.status = OSD_WHY_BLOB; return g.status; }
    if (ro_u32(stubv_blob + OSD_STUBV_HOOK) != 0u) { g.status = OSD_WHY_BLOB; return g.status; }
    if (enc_bw(OSD_STUBV + 0x12u, OSD_CONT, want) != 0) { g.status = OSD_WHY_BLOB; return g.status; }
    for (i = 0; i < 4u; i++) if (stubv_blob[0x12u + i] != want[i]) { g.status = OSD_WHY_BLOB; return g.status; }

    /* (c) B.W from the applier to the trampoline, proven to decode back, then the site three ways
     *     (P0-2): ORIG / OUR_PATCH (a previous flight's B.W -- ADOPT it; refusing would strand the
     *     applier patched for ever) / OTHER (refuse; osdsite= names the bytes). */
    if (enc_bw(OSD_APPLIER, OSD_STUBV, bw) != 0) { g.status = OSD_WHY_ENC; return g.status; }
    g.site = p_peek32(OSD_APPLIER);
    g.patch = (u32)bw[0] | ((u32)bw[1] << 8) | ((u32)bw[2] << 16) | ((u32)bw[3] << 24);
    if (g.site == OSD_APPLIER_ORIG) {
        g.adopt = 0u;
    } else if (g.site == g.patch) {
        g.adopt = 1u;
    } else {
        g.status = OSD_WHY_SITE;
        return g.status;
    }

    /* (d) the 28-byte trampoline: 0xFF, or verifiably OUR own from an earlier flight.  It is never
     * wiped (another core may still be jumping here) and rewriting it in place is safe because
     * the blob differs only in the one hook literal. */
    if (!slot_all_ff() && !osd_off_slot_matches()) {
        g.rel = restore_site();                  /* repair a site aimed at unusable bytes */
        g.status = OSD_WHY_SLOT;
        return g.status;
    }

    /* (e) write the trampoline with the hook literal, read the whole thing back */
    hook = ((u32)(void *)osd_vis_filter) | 1u;
    if (!(hook & 1u)) { g.status = OSD_WHY_ENC; return g.status; }
    for (i = 0; i < blen; i++) tmp[i] = stubv_blob[i];
    tmp[OSD_STUBV_HOOK + 0u] = (u8)hook;
    tmp[OSD_STUBV_HOOK + 1u] = (u8)(hook >> 8);
    tmp[OSD_STUBV_HOOK + 2u] = (u8)(hook >> 16);
    tmp[OSD_STUBV_HOOK + 3u] = (u8)(hook >> 24);
    for (i = 0; i < blen; i++) p_poke8(OSD_STUBV + i, tmp[i]);
    for (i = 0; i < blen; i++) if (p_peek8(OSD_STUBV + i) != tmp[i]) {
        g.rel = restore_site();                  /* adopted site: give it back, never wipe */
        g.status = OSD_WHY_STUB;
        return g.status;
    }
    if (p_peek32(OSD_STUBV + OSD_STUBV_HOOK) != hook) {
        g.rel = restore_site();
        g.status = OSD_WHY_STUB;
        return g.status;
    }
    cache_sync();

    /* (f) patch the applier, read it back; a mismatch puts the original bytes back (this module
     * just wrote the site, so undoing it unconditionally is correct here) */
    gx9_code_write(OSD_APPLIER, bw, 4u);         /* IRQ-locked stores + SMP broadcast (navv7) */
    if (p_peek32(OSD_APPLIER) != g.patch) {
        g.rel = put_orig();                      /* undo OUR OWN partial write */
        g.status = OSD_WHY_PATCH;
        return g.status;
    }

    g.magic = OSD_MAGIC;
    g.installed = 1u;
    g.armed = 0u;
    g.menu = (u8)(menu_mode & 1u);
    g.both = (u8)((menu_mode & 1u) & (both & 1u));
    g.v8 = (u8)(v8 & 1u);
    g.switches = 0u;
    g.calls = g.cleared = g.rejected = g.skipped_blank = 0u;
    g.have[0] = g.have[1] = 0u;

    /* (g) capture the firmware's own 11-word record: the applier only runs on a mask change, so
     * force the real builder once (force=1 ignores the mask argument and re-applies the cache).
     * The filter is still disarmed, so this pass only saves the record and changes nothing. */
    {
        u32 ctx = 0;
        lock_acq(&ctx);
        ((osd_build_fn)THUMB(OSD_BUILDER))(0u, 0u, 1u);
        lock_rel(&ctx);
    }
    if (!g.have[0]) {
        fail_after_patch(OSD_WHY_NOREC);
        return g.status;
    }

    ui_mode = p_peek32(OSD_SHADOW + OSD_REG_UI);
    ui_src = p_peek32(OSD_SHADOW + OSD_REG_UI_SRC);

    if (menu_mode) {
        /* (h') MENU-SCOPED: arm NOTHING.  The capture pass above ran through the patched entry with
         * the filter disarmed, so the firmware's own record reached its own applier and the plane is
         * where the camera put it.  What this mode needs is the ability to hide/show it later; the
         * inside of a menu transition is a firmware call, which is exactly why it cannot happen
         * here (install runs before the display chain is even up on some bodies). */
        if (p_peek32(OSD_SHADOW + OSD_REG_UI) != ui_mode ||
            p_peek32(OSD_SHADOW + OSD_REG_UI_SRC) != ui_src) {
            fail_after_patch(OSD_WHY_UI);               /* the capture pass moved OUR frame */
            return g.status;
        }
        g.status = OSD_OK;
        return OSD_OK;
    }

    /* (h) arm and replay the saved record through the patched entry.  Only then does v[8] reach
     * the firmware's own leaf and clear +0x1CC bit0. */
    g.armed = 1u;
    replay(g.last_v[0]);

    if ((p_peek32(OSD_SHADOW + OSD_REG_OSD0) & 1u) != 0u) {
        g.armed = 0u;
        replay(g.last_v[0]);                            /* pass-through: put the plane back */
        fail_after_patch(OSD_WHY_RESTORE);
        return g.status;
    }
    if (p_peek32(OSD_SHADOW + OSD_REG_UI) != ui_mode ||
        p_peek32(OSD_SHADOW + OSD_REG_UI_SRC) != ui_src) {
        g.armed = 0u;
        replay(g.last_v[0]);
        fail_after_patch(OSD_WHY_UI);
        return g.status;
    }
    g.status = OSD_OK;
    return OSD_OK;
}

unsigned osd_off_install(unsigned v8) { return install_mode(0u, 0u, v8); }

/* navv38: the MENU-SCOPED install.  Same gates, same patch, same capture; armed = 0 afterwards. */
unsigned osd_off_install_menu(unsigned both)
{
    if (g.installed) return (g.menu ? OSD_OK : OSD_WHY_SITE);
    return install_mode(1u, both, 1u);   /* v[8] always: OSDV8 only gates the session-wide mode */
}

/* ONE visibility pass under lock 0x13, exactly the recipe install() uses to capture the record:
 * force=1 makes the builder re-apply the camera's own cached mask, so the (patched) applier is
 * entered and the filter sees a freshly built 11-word record. */
static void one_pass(void)
{
    u32 ctx = 0;
    lock_acq(&ctx);
    ((osd_build_fn)THUMB(OSD_BUILDER))(0u, 0u, 1u);
    lock_rel(&ctx);
}

/* 1 = the LCD OSD plane A control word says "enabled". */
static u32 plane_on(void) { return (p_peek32(OSD_SHADOW + OSD_REG_OSD0) & 1u) ? 1u : 0u; }

/* navv38: hide the camera's OSD planes while our menu holds the screen.
 * Arm, then drive one pass; the filter zeroes v[8]/v[9] on the way through so the firmware's own
 * leaf clears the two control words.  If the pass did not reach that leaf (a builder that answered
 * from a cache), replay the captured record through the patched applier -- the path navv4 measured.
 * Returns OSD_OK only when +0x1CC bit0 is really 0. */
unsigned osd_off_menu_hide(void)
{
    if (!g.installed || !g.menu) return OSD_WHY_SITE;
    if (!g.armed) {
        g.armed = 1u;
        one_pass();
        if (plane_on() && g.have[0]) replay(g.last_v[0]);
        if (plane_on()) {
            g.armed = 0u;
            if (g.have[0]) replay(g.last_v[0]);         /* pass-through: put the plane back */
            g.status = OSD_WHY_MENU;
            return g.status;
        }
        g.switches++;
    }
    g.status = OSD_OK;
    return OSD_OK;
}

/* navv38: put the camera's OSD planes back.  Disarm FIRST, then drive one pass: the builder rebuilds
 * the record from the camera's own state, so the plane returns to whatever the camera wants right
 * now -- not to whatever it wanted when the menu opened.  A replay of the (refreshed) saved record
 * is the fallback.  Returns OSD_OK only when +0x1CC bit0 is really back. */
unsigned osd_off_menu_show(void)
{
    if (!g.installed || !g.menu) return OSD_OK;
    /* navv42: run from EITHER state.  The swap hook now DISARMS on the exit exchange
     * (osd_off_menu_disarm) so the camera's own next visibility pass restores the plane; a camera
     * that stops rebuilding while our page is up leaves the plane off, and this call -- the tick's
     * backstop -- must still drive the one pass that puts it back.  The old `if (g.armed)` guard
     * turned that backstop into a no-op exactly when it was needed.
     * `was` is what the caller asked for: a plane that this call brings back counts as a completed
     * transition, whether the disarm happened here or in the hook. */
    if (g.armed || plane_on() == 0u) {
        u32 was = g.armed;
        g.armed = 0u;
        one_pass();
        if (!plane_on() && g.have[0]) replay(g.last_v[0]);
        if (!plane_on()) {
            g.status = OSD_WHY_RESTORE;
            return g.status;
        }
        if (was) g.switches++;         /* a transition this call completed */
    }
    g.status = OSD_OK;
    return OSD_OK;
}

/* navv42: the exit half of the menu-scoped mode -- DISARM, and nothing else.
 * The contract that makes this legal from the display callback is that it does no firmware call:
 * it clears the one flag the trampoline tests, so the next visibility record the camera builds goes
 * to the camera's own applier unchanged and the OSD plane comes back from the camera's own state.
 * (osd_off_menu_show() does the same thing plus a forced builder pass, which is why IT is on the
 * watchdog task; this one needs no lock because a concurrent pass sees either the old or the new
 * value of a single aligned word and both are legal -- armed with the record already rebuilt just
 * clears the plane again, and the queued show() corrects that on the next tick.) */
void osd_off_menu_disarm(void)
{
    if (!g.installed || !g.menu) return;
    if (!g.armed) return;
    g.armed = 0u;
    /* The menu -> live-view transition is COMPLETE for our purposes the instant the filter stops
     * forcing the planes off; counting it here keeps osd_off_menu_switches() (log osdsw=) meaning
     * "hide/show transitions this flight completed", one per menu visit, no matter which side of the
     * task boundary performed it.  The plane itself comes back from the camera's own next pass. */
    g.switches++;
}

/* navv42: RE-ASSERT the off state without changing what the caller asked for.  The resident filter is
 * only as good as the applier's last run: a camera rebuild that happens between two of our passes
 * leaves the plane on until something drives a pass again.  This is that something -- one pass under
 * lock 0x13, plus the captured-record fallback, exactly the recipe osd_off_menu_hide() uses. */
unsigned osd_off_plane_fix(void)
{
    if (!g.installed) return OSD_WHY_SITE;
    if (!g.armed) return OSD_OK;                 /* not suppressing: nothing to re-assert */
    one_pass();
    if (plane_on() && g.have[0]) replay(g.last_v[0]);
    if (plane_on()) {
        g.status = OSD_WHY_RESTORE;
        return g.status;
    }
    g.fixes++;
    g.status = OSD_OK;
    return OSD_OK;
}

unsigned osd_off_menu_state(void)
{
    if (!g.installed || !g.menu) return 0u;
    return g.armed ? 2u : 1u;
}

unsigned osd_off_menu_switches(void) { return g.switches; }

void osd_off_disarm(int replay_records)
{
    u32 out, ctx = 0;
    if (!g.installed) return;
    g.armed = 0u;                                       /* the trampoline now passes records through */
    if (replay_records) {
        for (out = 0; out < 2u; out++) {
            if (!g.have[out]) continue;
            lock_acq(&ctx);
            ((osd_apply_fn)THUMB(OSD_APPLIER))(g.last_v[out]);   /* armed=0: restores the record */
            lock_rel(&ctx);
            g.have[out] = 0u;
        }
    }
    g.rel = restore_site();          /* only OUR word; the trampoline is never wiped (P0-1) */
    g.installed = 0u;
    g.armed = 0u;
    g.menu = 0u;
    g.both = 0u;
    g.v8 = 0u;
    g.status = OSD_OK;
}

/* ---- navv22: the exit report's OSD facts + the UNINSTALL=1 leftover restore --------------------- */
unsigned osd_off_applier_orig(void) { return OSD_APPLIER_ORIG; }
unsigned osd_off_applier_read(void) { return p_peek32(OSD_APPLIER); }
unsigned osd_off_plane_visible(void)
{
    return (p_peek32(OSD_SHADOW + OSD_REG_OSD0) & 1u) ? 1u : 0u;
}

/* put the applier back only when it still holds THIS build's B.W; original = nothing to do */
unsigned osd_off_restore_leftover(void)
{
    u8 bw[4];
    u32 patch;
    if (enc_bw(OSD_APPLIER, OSD_STUBV, bw) != 0) return OSD_REL_NONE;
    patch = (u32)bw[0] | ((u32)bw[1] << 8) | ((u32)bw[2] << 16) | ((u32)bw[3] << 24);
    if (p_peek32(OSD_APPLIER) == OSD_APPLIER_ORIG) return OSD_REL_OK;
    if (p_peek32(OSD_APPLIER) != patch) return OSD_REL_NOTOURS;
    g.patch = patch;
    g.rel = put_orig();
    g.installed = 0u;
    g.armed = 0u;
    g.menu = 0u;
    g.both = 0u;
    g.v8 = 0u;
    return (unsigned)g.rel;
}

/* One real builder pass, exactly like install()'s capture step, with the applier already back to
 * its original bytes.  The builder rewrites the shadow block from the camera's own state, which is
 * what puts an OSD plane left hidden by an interrupted flight back on the screen. */
unsigned osd_off_plane_restore(void)
{
    u32 ctx = 0;
    lock_acq(&ctx);
    ((osd_build_fn)THUMB(OSD_BUILDER))(0u, 0u, 1u);
    lock_rel(&ctx);
    return osd_off_plane_visible();
}
