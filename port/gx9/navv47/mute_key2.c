/* mute_key2.c -- navv7: MUTEKEY=2, the selective key filter (contract and evidence: mute_key2.h).
 *
 * This file owns exactly two writes:
 *   the 8-byte thunk at 0x03E9F0E4 (once per install; never wiped afterwards):
 *       00 4b 18 47            ldr r3,[pc,#0] ; bx r3
 *       <gx9_mute2_entry | 1>  the handler literal (rewritten in place on every install)
 *   the 4-byte BL at 0x041B5C2C     (B.W to the thunk; undone by release)
 * and one runtime read-modify-write of the firmware's own 0x062191F8 record, performed by the thunk
 * (gx9_mute2_clear).  It never writes the key word 0x062191A8, the record's other bytes, the
 * publisher 0x041B4EE4, the key manager 0x05ECAC60 or any trampoline other than its own thunk.
 *
 * The two writes go through smp_sync.c (IRQ_LOCK ... store ... DCCMVAC/ICIALLUIS/BPIALLIS ...
 * IRQ_RESTORE), so the other Cortex-A7 core cannot keep executing the old BL.
 */
#include "mute_key2.h"
#include "mute_key.h"      /* MUTE_KEYADDR: the one word we must still be able to read */
#include "smp_sync.h"

#define MUTE2_MAGIC 0x4D555432u         /* "MUT2" */

static struct {
    u32 magic;
    u32 status;         /* MUTE2_OK / MUTE2_WHY_*                                      */
    u32 orig;           /* the ANALYSED original BL: release always restores THIS      */
    u32 sitew;          /* the site word as READ (log mutest=; may be OUR B.W)         */
    u32 patch;          /* the B.W this module installs (0 = never built)              */
    u32 mask;           /* the bits to swallow (log mutemask=)                         */
    u32 verified;       /* 1 = thunk AND site read back (log muteq=)                   */
    u32 released;       /* 1 = release put the original BL back (log mutel=)           */
    u32 write_events;   /* code writes performed at the site (install + release)       */
    u32 fired;          /* thunk entries                                               */
    u32 cleared;        /* entries that really changed the record word                 */
    u32 skipped;        /* entries refused (wrong pointer / not installed)             */
    u8  installed;      /* 1 = the site holds OUR B.W right now                        */
    u8  adopt;          /* the site already held our B.W when install ran              */
} g;

static u32 ro_u32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

/* Thumb-2 B.W T4, the same encoder navanav.c / osd_off.c use. */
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

/* Decode a Thumb-2 BL or B.W (T4) at `at` (word read from memory) and return its target, or 0.
 * The two differ only in the second halfword's top bits -- BL = 11, B.W = 10 -- and share the same
 * offset layout; this module WRITES a B.W and READS the firmware's BL, so both must decode.
 * This is a real decode: the site gate is "the instruction there is a BL to 0x041B5150", not just
 * "the four bytes match", because `ff f7 90 fa` occurs four times in 03_program.bin. */
static u32 dec_bl(u32 word, u32 at)
{
    u32 h1 = word & 0xFFFFu, h2 = (word >> 16) & 0xFFFFu;
    u32 s, i10, j1, j2, i11, i1, i2, off;
    if ((h1 >> 11) != 0x1Eu) return 0u;   /* 11110: BL/B.W prefix */
    s = (h1 >> 10) & 1u; i10 = h1 & 0x3FFu;
    if ((h2 >> 14) != 3u && (h2 >> 14) != 2u) return 0u;   /* BL (11) or B.W (10) */
    if (((h2 >> 12) & 1u) != 1u) return 0u;                /* bit12 is fixed 1 in both */
    j1 = (h2 >> 13) & 1u; j2 = (h2 >> 11) & 1u; i11 = h2 & 0x7FFu;
    i1 = (~(j1 ^ s)) & 1u;
    i2 = (~(j2 ^ s)) & 1u;
    off = (s << 24) | (i1 << 23) | (i2 << 22) | (i10 << 12) | (i11 << 1);
    if (s) off |= 0xFE000000u;            /* sign-extend the 25-bit offset */
    return at + 4u + off;
}

/* navv19: the exact B.W word THIS image writes at MUTE2_SITE.  idgate.c checks 5 accepts the site's
 * original OR this word, so a flight that did not exit cleanly can be adopted instead of refused
 * with why=0x35 (the real camera's battery-pull bug).  Pure arithmetic, no memory access. */
u32 mute_key2_patch(void)
{
    u8 bw[4];
    if (enc_bw(MUTE2_SITE, MUTE2_THUNK, bw) != 0) return 0u;
    return ro_u32(bw);
}

/* --- the runtime filter: the thunk calls this with r0 = the record pointer the firmware passed --- */
u32 gx9_mute2_clear(u32 rec)
{
    u32 st, w, keep;

    if (g.magic != MUTE2_MAGIC || !g.installed) { g.skipped++; return 0u; }
    if (rec != MUTE2_RECORD) { g.skipped++; return 0u; }   /* never a foreign word */
    g.fired++;

    st = irq_lock();
    w = p_peek32(MUTE2_RECORD);
    keep = ~g.mask;
    if ((w & g.mask) != 0u) {
        p_poke32(MUTE2_RECORD, w & keep);
        g.cleared++;
    }
    irq_restore(st);
    return 1u;
}

static u32 thunk_is_ff(void)
{
    u32 i;
    for (i = 0; i < MUTE2_THUNK_LEN; i++) if (p_peek8(MUTE2_THUNK + i) != 0xFFu) return 0u;
    return 1u;
}

unsigned mute_key2_install(u32 keyaddr, u32 mask)
{
    u32 i, patch, thunk[2];
    u8 bw[4];

    g.status = MUTE2_OK;
    g.installed = 0u;
    g.adopt = 0u;
    g.verified = 0u;
    g.released = 0u;
    g.orig = MUTE2_ORIG;
    g.sitew = 0u;
    g.patch = 0u;
    g.mask = mask;
    g.write_events = 0u;
    g.fired = g.cleared = g.skipped = 0u;

    /* (0) the same gate MUTEKEY=1 has, and then "an empty filter has nothing to do".
     *     Muting the camera's menu keys while being unable to read them ourselves (KEYADDR=0 or a
     *     different word) would leave the operator with neither menu; refuse before any site read. */
    if (keyaddr != MUTE_KEYADDR) { g.status = MUTE2_WHY_KEYADDR; return g.status; }
    if (!mask) { g.status = MUTE2_WHY_MASK; return g.status; }

    /* (a) the context that makes the site UNIQUE and that proves which pointer it is handed.
     *     Nothing has been written yet. */
    if (p_peek32(MUTE2_RECLIT) != MUTE2_RECLIT_W
        || p_peek32(MUTE2_PREV) != MUTE2_PREV_W
        || p_peek32(MUTE2_NEXT) != MUTE2_NEXT_W
        || p_peek32(MUTE2_NEXT2) != MUTE2_NEXT2_W
        || p_peek32(MUTE2_CALLEE) != MUTE2_CALLEE_W) {
        g.status = MUTE2_WHY_NEIGH;
        return g.status;
    }

    /* (b) encode the B.W and prove it decodes back to the thunk BEFORE it is written */
    if (enc_bw(MUTE2_SITE, MUTE2_THUNK, bw) != 0) { g.status = MUTE2_WHY_ENC; return g.status; }
    if (dec_bl(ro_u32(bw), MUTE2_SITE) != MUTE2_THUNK) { g.status = MUTE2_WHY_ENC; return g.status; }
    patch = ro_u32(bw);

    /* (c) the site three ways (navv6's P0-2 shape):
     *     ORIG      -> the analysed BL to 0x041B5150 -> normal install;
     *     OUR_PATCH -> a previous flight's B.W (or a release that did not land) -> ADOPT it;
     *     OTHER     -> refuse and let the log name the word (mutest=).  Never write over it. */
    g.sitew = p_peek32(MUTE2_SITE);
    if (g.sitew == MUTE2_ORIG) {
        if (dec_bl(g.sitew, MUTE2_SITE) != MUTE2_TARGET) { g.status = MUTE2_WHY_SITE; return g.status; }
    } else if (g.sitew == patch) {
        /* navv19: a previous flight left OUR B.W here.  Adopt it and remember the ANALYSED original
         * as the release target (g.orig stays MUTE2_ORIG), so the next release really restores it.
         * navv18 stored the site word in g.orig, which made release a no-op that left us patched. */
        g.adopt = 1u;
    } else {
        g.status = MUTE2_WHY_SITE;
        return g.status;
    }

    /* (d) the thunk area: 0xFF (first flight) or our own instruction word from an earlier one.  A
     *     foreign word there is somebody else's code: refuse (navanav's slot gate rejects it too). */
    if (!thunk_is_ff() && p_peek32(MUTE2_THUNK) != MUTE2_THUNK_INSN) {
        g.status = MUTE2_WHY_SLOT;
        return g.status;
    }

    /* (e) write the thunk with THIS image's handler literal, read it back.  Two aligned word stores
     *     (atomic on ARMv7) through the SMP door, so a core executing the old thunk cannot see a
     *     half-written literal. */
    thunk[0] = MUTE2_THUNK_INSN;
    thunk[1] = ((u32)(void *)gx9_mute2_entry) | 1u;
    gx9_code_write_words(MUTE2_THUNK, thunk, 2u);
    g.write_events++;
    if (p_peek32(MUTE2_THUNK) != thunk[0] || p_peek32(MUTE2_THUNK + MUTE2_THUNK_HOOK) != thunk[1]) {
        g.status = MUTE2_WHY_READBK;      /* the site is not patched yet: nothing to undo */
        return g.status;
    }

    /* (f) patch the BL, read it back.  A mismatch puts the original BL back unconditionally: we are
     *     the ones who just wrote this site. */
    g.patch = patch;
    gx9_code_write(MUTE2_SITE, bw, MUTE2_SITE_LEN);
    g.write_events++;
    if (p_peek32(MUTE2_SITE) != patch) {
        u8 orig[4];
        orig[0] = (u8)g.orig; orig[1] = (u8)(g.orig >> 8);
        orig[2] = (u8)(g.orig >> 16); orig[3] = (u8)(g.orig >> 24);
        gx9_code_write(MUTE2_SITE, orig, MUTE2_SITE_LEN);
        g.write_events++;
        g.status = (p_peek32(MUTE2_SITE) == g.orig) ? MUTE2_WHY_READBK : MUTE2_WHY_RESTORE;
        g.patch = 0u;
        return g.status;
    }

    g.magic = MUTE2_MAGIC;
    g.installed = 1u;
    g.verified = 1u;
    g.status = MUTE2_OK;
    return MUTE2_OK;
}

unsigned mute_key2_release(void)
{
    u32 cur;
    u8 orig[4];

    if (!g.installed) return g.released;          /* nothing patched: nothing to undo, no write */
    cur = p_peek32(MUTE2_SITE);
    if (cur == g.orig) {                          /* already the original: no write needed */
        g.installed = 0u;
        g.released = 1u;
        g.status = MUTE2_OK;
        return 1u;
    }
    if (cur != g.patch) {
        /* Somebody else's bytes are at the site: never overwrite an unverified word. */
        g.installed = 0u;
        g.released = 0u;
        g.status = MUTE2_WHY_FOREIGN;
        return 0u;
    }
    orig[0] = (u8)g.orig; orig[1] = (u8)(g.orig >> 8);
    orig[2] = (u8)(g.orig >> 16); orig[3] = (u8)(g.orig >> 24);
    gx9_code_write(MUTE2_SITE, orig, MUTE2_SITE_LEN);
    g.write_events++;
    g.installed = 0u;
    g.released = (p_peek32(MUTE2_SITE) == g.orig) ? 1u : 0u;
    g.status = g.released ? MUTE2_OK : MUTE2_WHY_RESTORE;
    return g.released;
}

unsigned mute_key2_installed(void) { return g.installed ? 1u : 0u; }
unsigned mute_key2_original(void) { return g.sitew; }
unsigned mute_key2_readback_ok(void) { return g.verified ? 1u : 0u; }
unsigned mute_key2_released_ok(void) { return g.released ? 1u : 0u; }
unsigned mute_key2_mask(void) { return g.mask; }
unsigned mute_key2_fired(void) { return g.fired; }
unsigned mute_key2_cleared(void) { return g.cleared; }
unsigned mute_key2_skipped(void) { return g.skipped; }
unsigned mute_key2_write_events(void) { return g.write_events; }
unsigned mute_key2_adopted(void) { return g.adopt ? 1u : 0u; }

/* navv22: the UNINSTALL=1 card's half.  The site is restored only when it still holds THIS build's
 * B.W; a foreign word is left untouched.  The thunk stays (it is inert without the site's B.W, and
 * the P0 rule forbids wiping bytes another core may still execute). */
unsigned mute_key2_restore_leftover(void)
{
    u32 cur = p_peek32(MUTE2_SITE);
    u8 orig[4];
    u32 patch = mute_key2_patch();
    if (cur == MUTE2_ORIG) return 1u;
    if (!patch || cur != patch) return 0u;
    orig[0] = (u8)MUTE2_ORIG; orig[1] = (u8)(MUTE2_ORIG >> 8);
    orig[2] = (u8)(MUTE2_ORIG >> 16); orig[3] = (u8)(MUTE2_ORIG >> 24);
    gx9_code_write(MUTE2_SITE, orig, MUTE2_SITE_LEN);
    g.write_events++;
    g.installed = 0u;
    g.patch = 0u;
    return (p_peek32(MUTE2_SITE) == MUTE2_ORIG) ? 1u : 0u;
}

unsigned mute_key2_thunk_bytes_are_ff(void) { return thunk_is_ff(); }

unsigned mute_key2_slot_matches(void)
{
    u32 hook;
    if (thunk_is_ff()) return 1u;                 /* free: the slot gate accepts 0xFF */
    if (p_peek32(MUTE2_THUNK) != MUTE2_THUNK_INSN) return 0u;
    hook = ((u32)(void *)gx9_mute2_entry) | 1u;
    /* the literal may belong to an earlier navv7 build; only require "a Thumb code pointer" when
     * the module is not the one that wrote it.  While installed it must be OUR literal (it is
     * rewritten in place by install()). */
    if (g.installed) return (p_peek32(MUTE2_THUNK + MUTE2_THUNK_HOOK) == hook) ? 1u : 0u;
    return 1u;
}
