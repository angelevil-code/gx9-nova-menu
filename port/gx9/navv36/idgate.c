/* idgate.c -- navv15: the pre-install identity gate (see idgate.h for the evidence and the policy).
 *
 * navv19: checks 4/5/6 accept the site's ORIGINAL word or THIS flight's own hook word.  A stale
 * flight (power cut, battery pull) leaves our B.W at the site; refusing it forced a battery pull
 * on the real camera (verdict=REFUSE refuse=idgate why=0x00000035).  Anything else still refuses.
 *
 * Every read here is a fixed address.  That is the same risk model the payload already runs under:
 * navv14's install() reads the funnel, its literal, its caller and the loader slot before it writes
 * a byte, and the payload only ever runs on a GX9 program segment that is mapped at 0x03E80000.
 * The gate adds no new kind of access -- it reads four more words in a segment the flight is about
 * to patch anyway.
 */
#include "idgate.h"

static u32 ig_seen[7];

static void ig_note(u32 which, u32 v) { if (which < 7u) ig_seen[which] = v; }

__attribute__((used, retain)) u32 idgate_seen(u32 which)
{
    return (which < 7u) ? ig_seen[which] : 0u;
}

/* 1 when the site holds the analysed original or the word this flight is about to write.
 * patch == 0 means "not known": do not widen the check to a value nobody computed. */
static int ig_ok(u32 v, u32 orig, u32 patch)
{
    return (v == orig) || (patch != 0u && v == patch);
}

u32 idgate_check(u32 want_swap, u32 want_mute2, u32 want_uirecv,
                 u32 swap_patch, u32 mute2_patch, u32 uirecv_patch)
{
    u32 i;
    u32 v;

    for (i = 0; i < 7u; i++) ig_seen[i] = 0u;

    /* 1 ---------------------------------------------------------------- the version word
     * u16, both known images accepted (stock 1.51 and our flashed 1.54). */
    v = (u32)p_peek16(IDG_FWVER_ADDR);
    ig_note(0, v);
    if (v != IDG_FWVER_151 && v != IDG_FWVER_154) return IDG_WHY_FW;

    /* 2 ---------------------------------------------------------------- the model string
     * "DC-GX9\0\0" -- two words, so the NULs are part of the assertion and a 6-byte coincidence
     * ("DC-GX9" followed by something else) cannot pass. */
    v = p_peek32(IDG_MODEL_ADDR);
    ig_note(1, v);
    if (v != IDG_MODEL_W0) return IDG_WHY_STR;
    v = p_peek32(IDG_MODEL_ADDR + 4u);
    ig_note(2, v);
    if (v != IDG_MODEL_W1) return IDG_WHY_STR;

    /* 3 ---------------------------------------------------------------- the installer's hook
     * The instruction that CALLS this payload.  Stock (no loader) has the original BL; a flashed
     * camera has our loader hook.  Anything else is not an image we know. */
    v = p_peek32(IDG_LOADER_ADDR);
    ig_note(3, v);
    if (v != IDG_LOADER_STOCK && v != IDG_LOADER_HOOK) return IDG_WHY_LOADER;

    /* 4 ---------------------------------------------------------------- the patch sites
     * Only the sites this flight will write.  A site the card did not ask for is neither read nor
     * able to refuse the flight.  navv19: orig OR this flight's own hook word (see idgate.h); the
     * log still carries the raw word in seen[4..6] for the tests. */
    if (want_swap) {
        v = p_peek32(IDG_SWAP_ADDR);
        ig_note(4, v);
        if (!ig_ok(v, IDG_SWAP_ORIG, swap_patch)) return IDG_WHY_SITE;
    }
    if (want_mute2) {
        v = p_peek32(IDG_MUTE2_ADDR);
        ig_note(5, v);
        if (!ig_ok(v, IDG_MUTE2_ORIG, mute2_patch)) return IDG_WHY_SITE;
    }
    if (want_uirecv) {
        v = p_peek32(IDG_UIRECV_ADDR);
        ig_note(6, v);
        if (!ig_ok(v, IDG_UIRECV_ORIG, uirecv_patch)) return IDG_WHY_SITE;
    }
    return 0u;
}
