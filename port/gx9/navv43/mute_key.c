/* mute_key.c -- navv5: make the camera's key-record publisher return 1 without publishing.
 *
 * Contract, evidence and the fail-closed gate list: mute_key.h.  This file is freestanding: no
 * libc, no firmware call except the two cache routines, exactly ONE 4-byte site, and no write
 * anywhere else -- not the key word, not the key record, not the busy latch, not a trampoline slot.
 *
 * The patch is an ENTRY overwrite, which is what makes it reversible by construction: a 4-byte
 * prologue becomes a 4-byte `movs r0,#1 ; bx lr`, and the undo is the 4 bytes we read first.  There
 * is nothing to relocate and nothing to chain back into, so there is no trampoline and no second
 * write site to leak.
 */
#include "plat_gx9.h"
#include "mute_key.h"
#include "smp_sync.h"

#define MUTE_MAGIC 0x4D555445u          /* "MUTE" */

static struct {
    u32 magic;
    u32 status;         /* MUTE_OK or one of the MUTE_WHY_* codes                          */
    u32 orig;           /* the site's 4 original bytes, as read (log mutest=)              */
    u32 verified;       /* 1 = the patched word read back (log muteq=)                     */
    u32 released;       /* 1 = release put the original bytes back (log mutel=)            */
    u32 writes;         /* p_poke8 stores performed at the site (log/check only)          */
    u8  installed;      /* 1 = the site holds OUR patch word right now                     */
} g;

static void bytes_of(u32 w, u8 *p)
{
    p[0] = (u8)w; p[1] = (u8)(w >> 8); p[2] = (u8)(w >> 16); p[3] = (u8)(w >> 24);
}

/* Store `w` at MUTE_SITE, publish the new instruction to every core, read it back.  One retry: a
 * single lost write (or a stale line) must not turn into a half-patched function, and the caller
 * decides what a second failure means.  Returns 1 when the site reads `w`.
 *
 * navv7: the write and the publish now happen inside ONE IRQ_LOCK/IRQ_RESTORE window and the
 * publish is the SMP broadcast (DCCMVAC + ICIALLUIS + ICIALLU + BPIALLIS + BPIALL), not the local
 * ICIALLU-only helper navv6 used (smp_sync.h).  The byte stores themselves are unchanged, which is
 * why navv6's write-count assertions still hold. */
static u32 put_site(u32 w)
{
    u8 b[4];
    u32 tries;
    bytes_of(w, b);
    for (tries = 0; tries < 2u; tries++) {
        gx9_code_write(MUTE_SITE, b, MUTE_SITE_LEN);   /* IRQ-locked stores + SMP broadcast */
        g.writes += MUTE_SITE_LEN;
        if (p_peek32(MUTE_SITE) == w) return 1u;
    }
    return 0u;
}

unsigned mute_key_install(unsigned keyaddr)
{
    u32 ok;

    g.status = MUTE_OK;
    g.installed = 0u;
    g.verified = 0u;
    g.released = 0u;
    g.orig = 0u;
    g.writes = 0u;

    /* (0) THE GATE: muting the publisher is only allowed while we can still read the key word
     * ourselves.  MUTEKEY=1 with any other KEYADDR (0 included) would leave the operator with
     * neither the camera's key handling nor ours, so it is refused before the site is even read. */
    if (keyaddr != MUTE_KEYADDR) { g.status = MUTE_WHY_KEYADDR; return g.status; }

    /* (a) the site must be the function the study measured.  Not one byte has been written yet. */
    g.orig = p_peek32(MUTE_SITE);
    if (g.orig != MUTE_SITE_ORIG) { g.status = MUTE_WHY_SITE; return g.status; }
    /* (b) its neighbours: nothing falls through into the entry, and the continuation is the one
     *     analysed (so the prologue really is all we replace). */
    if (p_peek16(MUTE_PREV) != MUTE_PREV_HW || p_peek32(MUTE_NEXT) != MUTE_NEXT_W
        || p_peek32(MUTE_NEXT2) != MUTE_NEXT2_W || p_peek32(MUTE_TAIL) != MUTE_TAIL_W) {
        g.status = MUTE_WHY_NEIGH;
        return g.status;
    }
    /* (c) the caller's shape: `bl site` then `cbz r0,<rollback>`.  "Return 1" is only the safe
     *     answer while that is true -- with the branch inverted, 1 would take the rollback arm. */
    if (p_peek32(MUTE_CALLER) != MUTE_CALLER_W || p_peek16(MUTE_CALLER_CBZ) != MUTE_CALLER_CBZ_HW) {
        g.status = MUTE_WHY_CALLER;
        return g.status;
    }

    /* (d) the write itself: 01 20 70 47, flushed, read back (put_site retries once). */
    ok = put_site(MUTE_PATCH);
    g.verified = ok;
    if (!ok) {
        /* a site that will not take the patch must not be left half-written: put the original
         * bytes back (best effort, reported as the restore code if even that fails). */
        g.status = MUTE_WHY_READBK;
        if (!put_site(g.orig)) g.status = MUTE_WHY_RESTORE;
        return g.status;
    }

    g.magic = MUTE_MAGIC;
    g.installed = 1u;
    g.status = MUTE_OK;
    return MUTE_OK;
}

unsigned mute_key_release(void)
{
    u32 cur;

    if (!g.installed) return g.released;         /* nothing patched: nothing to undo, no write */
    cur = p_peek32(MUTE_SITE);
    if (cur == g.orig) {                         /* already the original: no write needed */
        g.installed = 0u;
        g.released = 1u;
        g.status = MUTE_OK;
        return 1u;
    }
    if (cur != MUTE_PATCH) {
        /* Someone else's bytes are at the site.  Overwriting them would be an unverified write
         * into firmware code, so the release refuses and says so (mutel=0). */
        g.installed = 0u;
        g.released = 0u;
        g.status = MUTE_WHY_FOREIGN;
        return 0u;
    }
    /* Only OUR exact patch word is restored, and only after a read-back says it took. */
    if (put_site(g.orig)) {
        g.installed = 0u;
        g.released = 1u;
        g.status = MUTE_OK;
        return 1u;
    }
    g.installed = 0u;
    g.released = 0u;
    g.status = MUTE_WHY_RESTORE;
    return 0u;
}

unsigned mute_key_installed(void) { return g.installed ? 1u : 0u; }
unsigned mute_key_original(void) { return g.orig; }
unsigned mute_key_readback_ok(void) { return g.verified ? 1u : 0u; }
unsigned mute_key_released_ok(void) { return g.released ? 1u : 0u; }

/* navv22: the UNINSTALL=1 card's half.  This flight never installed anything, so g.orig is 0; the
 * only safe undo is the analysed original bytes and only when the site still holds OUR exact patch
 * word.  Already-original = success (there is nothing to restore); a foreign word is left alone. */
unsigned mute_key_restore_leftover(void)
{
    if (p_peek32(MUTE_SITE) == MUTE_SITE_ORIG) return 1u;
    if (p_peek32(MUTE_SITE) != MUTE_PATCH) return 0u;
    if (put_site(MUTE_SITE_ORIG)) { g.released = 1u; return 1u; }
    return 0u;
}
