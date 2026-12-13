/* fuse.c -- navv49: the RAM boot-attempt fuse (contract and evidence: fuse.h).
 *
 * FILE I/O POLICY, enforced by check49 and test_navv49_fuse.py F13:
 *   - fuse_boot() / fuse_claim() / fuse_proven() / fuse_tick() contain NO card call at all.
 *     These are the only fuse functions reachable from a normal flight.
 *   - fuse_recover() / fuse_notice() are reachable ONLY from the fused branch of entry(), i.e.
 *     after the gate already said "install nothing".  They use p_file_read (token, notice) and at
 *     most one p_file_write (the notice, idempotent; or the token truncation after a recovery).
 *
 * Every access to the record goes through a volatile pointer at FUSE_RAM_ADDR and every update is
 * followed by plat_flush() (= dcache_clean over those 32 B).  Without the clean a dirty line could
 * be the only copy when the camera resets, which is precisely the case the counter exists for.
 */
#include "fuse.h"

#define RF ((volatile fuse_ram_t *)FUSE_RAM_ADDR)

/* ---- this boot's classification (log accessors) --------------------------------------------- */
static u32 g_seen;        /* 1 = a valid record was found at boot                              */
static u32 g_fail_seen;   /* fail count read at boot                                           */
static u32 g_total_seen;  /* total boots recorded before this one                              */
static u32 g_canwin;      /* the in-window canary survived                                     */
static u32 g_cantail;     /* the out-of-window canary survived                                 */
static u32 g_recovered;   /* the operator cleared the fuse on this boot                        */
static u32 g_proven_once; /* this flight proved itself (-> log fuse=ok)                        */
static u32 g_tick_ok;     /* ... and it was the LIVENESS window that proved it, not a release  */

/* ---- this boot's claim ---------------------------------------------------------------------- */
static u32 g_claimed;     /* 1 = fuse_claim() ran in this boot (the handshake is live)          */
static u32 g_claim_ms;    /* p_ticks() at that claim                                           */
static u32 g_claim_fail;  /* the fail value it wrote                                           */

static void rf_flush(void)
{
    plat_flush((void *)FUSE_RAM_ADDR, FUSE_REC_LEN);
}

static u32 can_peek(u32 addr)
{
    return (*(volatile const u32 *)addr == FUSE_CAN_MAGIC) ? 1u : 0u;
}

static void can_poke(u32 addr)
{
    *(volatile u32 *)addr = FUSE_CAN_MAGIC;
    plat_flush((void *)addr, 4u);
}

u32 fuse_crc32(const void *p, u32 n)
{
    const u8 *b = (const u8 *)p;
    u32 c = 0xFFFFFFFFu, i, k;
    for (i = 0; i < n; i++) {
        c ^= (u32)b[i];
        for (k = 0; k < 8u; k++)
            c = (c & 1u) ? (0xEDB88320u ^ (c >> 1u)) : (c >> 1u);
    }
    return c ^ 0xFFFFFFFFu;
}

static u32 rf_valid(void)
{
    if (RF->magic != FUSE_MAGIC) return 0u;
    if (RF->crc != fuse_crc32((const void *)FUSE_RAM_ADDR, 28u)) return 0u;
    if (RF->state > FUSE_ST_FUSED) return 0u;
    if (RF->fail > 0x1000u) return 0u;                 /* a wild word cannot pass magic+crc+caps */
    return 1u;
}

static void rf_store(u32 fail, u32 total, u32 state, u32 seq, u32 claim_ms, u32 flags)
{
    RF->magic = FUSE_MAGIC;
    RF->fail = fail;
    RF->total = total;
    RF->state = state;
    RF->seq = seq;
    RF->claim_ms = claim_ms;
    RF->flags = flags;
    RF->crc = fuse_crc32((const void *)FUSE_RAM_ADDR, 28u);   /* last: a torn write fails the crc */
    rf_flush();
}

void fuse_boot(fuse_boot_t *b)
{
    u32 i;
    u8 *p = (u8 *)b;

    for (i = 0; i < (u32)sizeof *b; i++) p[i] = 0u;
    g_seen = g_fail_seen = g_total_seen = 0u;
    g_canwin = g_cantail = g_recovered = g_proven_once = g_tick_ok = 0u;
    g_claimed = g_claim_ms = g_claim_fail = 0u;

    if (rf_valid()) {
        b->kept = 1u;
        b->fail = RF->fail;
        b->total = RF->total;
        b->state = RF->state;
        b->seq = RF->seq;
        b->flags = RF->flags;
        b->canwin = can_peek(FUSE_CAN_WIN_ADDR);
        b->cantail = can_peek(FUSE_CAN_TAIL_ADDR);
        g_seen = 1u;
        g_fail_seen = b->fail;
        g_total_seen = b->total;
        g_canwin = b->canwin;
        g_cantail = b->cantail;
    } else {
        /* Cold RAM (first boot of a session / after a battery pull) or a torn record.  There is
         * deliberately NO "wild value = many failures" rule: a damaged record reads as "no
         * record", so it can never fuse the card on its own (reports/fuse-2026-12-13.md 1.4). */
        b->state = FUSE_ST_FREE;
    }
    b->verdict = (b->fail >= FUSE_LIMIT) ? FUSE_V_FUSED : FUSE_V_FLY;
}

u32 fuse_recover(fuse_boot_t *b)
{
    u8 tok[16];
    int n;
    u32 got = 0u;

    n = p_file_read(FUSE_TOKEN_PATH, tok, (u32)sizeof tok);
    if (n > 0) {
        got = 1u;
        /* one-shot token: truncate it, so a file left on the card cannot silently defuse every
         * future fuse.  Failure is not fatal (the notice still tells the operator to remove it). */
        (void)p_file_write(FUSE_TOKEN_PATH, tok, 0u);
    } else if ((p_peek32(FUSE_KEY_ADDR) & FUSE_KEY_CHORD) == FUSE_KEY_CHORD) {
        got = 1u;
    }
    if (!got) return 0u;

    rf_store(0u, b->total + 1u, FUSE_ST_PROVEN, RF->seq + 1u, 0u, 0u);
    b->fail = 0u;
    b->state = FUSE_ST_PROVEN;
    b->total = b->total + 1u;
    b->recovered = 1u;
    b->verdict = FUSE_V_FLY;
    g_recovered = 1u;
    return 1u;
}

/* "NOVA-GX9 FUSE: n=3/3 ..." built by hand: no printf, no libc (PAYLOAD-RULES).  Every writer is
 * bounded: the first version of this file used a 224-byte buffer for a 280-byte message and the
 * overflow smashed entry()'s return address -- the fused boot then jumped into .rodata.  The tests
 * F4/F14 (the notice is byte-stable and the fused boot returns V_FUSE) pin it. */
#define NOTICE_MAX 352u

static u32 put_s(char *d, u32 i, u32 max, const char *s)
{
    while (s[0] && i + 1u < max) { d[i++] = s[0]; s++; }
    return i;
}

static u32 put_d(char *d, u32 i, u32 max, u32 v)
{
    char t[10];
    u32 k = 0u;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + (v % 10u)); v /= 10u; }
    while (k && i + 1u < max) d[i++] = t[--k];
    return i;
}

void fuse_notice(const fuse_boot_t *b)
{
    static char msg[NOTICE_MAX];      /* built here, not on the stack: fuse_notice is the deepest */
    char cur[NOTICE_MAX];             /* call of the fused path and the card-mount stack is small */
    u32 len, i, max = NOTICE_MAX;
    int n;

    len = put_s(msg, 0u, max, "NOVA-GX9 FUSE n=");
    len = put_d(msg, len, max, b->fail);
    len = put_s(msg, len, max, "/");
    len = put_d(msg, len, max, FUSE_LIMIT);
    len = put_s(msg, len, max, ": card paused after consecutive unproven boots; the camera is"
                                 " running STOCK firmware and this card installed nothing.\n");
    len = put_s(msg, len, max, "To restore: put a file named NOVAFUSE.OK in the card root (any"
                                 " text), or hold Fn2+SET at power-on. Then remove NOVAFUSE.OK.\n");

    n = p_file_read(FUSE_NOTICE_PATH, cur, (u32)sizeof cur);
    if (n == (int)len) {
        for (i = 0; i < len; i++) if ((u8)cur[i] != (u8)msg[i]) break;
        if (i == len) return;                                      /* idempotent: no second write */
    }
    (void)p_file_write(FUSE_NOTICE_PATH, msg, len);
}

u32 fuse_claim(const fuse_boot_t *b, u32 now_ms)
{
    u32 fail = b->fail + 1u;
    u32 seq = (b->kept ? RF->seq : 0u) + 1u;
    u32 total = b->total + 1u;

    if (fail > FUSE_LIMIT) fail = FUSE_LIMIT;        /* unreachable: the gate refuses first */
    /* the two canary answers this boot READ, kept durably for the bench (fuse.h flags) */
    rf_store(fail, total, FUSE_ST_CLAIMED, seq, now_ms,
             (g_canwin ? 1u : 0u) | (g_cantail ? 2u : 0u));
    /* The A/B canaries of the DRAM experiment: written here (the same moment the counter is
     * charged), read at the next boot.  See fuse.h. */
    can_poke(FUSE_CAN_WIN_ADDR);
    can_poke(FUSE_CAN_TAIL_ADDR);
    g_claimed = 1u;
    g_claim_ms = now_ms;
    g_claim_fail = fail;
    return fail;
}

u32 fuse_proven(void)
{
    u32 first;
    if (!g_claimed) return 0u;
    if (!rf_valid() || RF->state != FUSE_ST_CLAIMED) return 0u;
    rf_store(0u, RF->total, FUSE_ST_PROVEN, RF->seq + 1u, g_claim_ms, RF->flags);
    g_claimed = 0u;
    first = g_proven_once ? 0u : 1u;
    g_proven_once = 1u;
    return first;
}

/* The caller's install() refused: nothing was patched, so the attempt must not stay charged.
 * Restore the exact pre-claim record when there was one; otherwise invalidate the record (magic 0)
 * so the next boot reads "no record", exactly as before this boot claimed. */
void fuse_abort(const fuse_boot_t *b)
{
    if (!g_claimed) return;
    if (b->kept) {
        rf_store(b->fail, b->total, b->state, b->seq, 0u, b->flags);
    } else {
        RF->magic = 0u;
        RF->crc = fuse_crc32((const void *)FUSE_RAM_ADDR, 28u);
        rf_flush();
    }
    g_claimed = 0u;
}

void fuse_tick(u32 armed, u32 frames, u32 now_ms)
{
    if (!armed || !g_claimed) return;
    if (frames < FUSE_OK_FRAMES) return;
    if ((u32)(now_ms - g_claim_ms) < FUSE_OK_MS) return;
    if (fuse_proven()) g_tick_ok = 1u;
}

u32 fuse_seen(void) { return g_seen; }
u32 fuse_fail_seen(void) { return g_fail_seen; }
u32 fuse_total_seen(void) { return g_total_seen; }
u32 fuse_can_win(void) { return g_canwin; }
u32 fuse_can_tail(void) { return g_cantail; }
u32 fuse_recovered(void) { return g_recovered; }
u32 fuse_proven_once(void) { return g_proven_once; }
u32 fuse_tick_ok(void) { return g_tick_ok; }

/* the claim value is used by the log line written at the end of entry() */
u32 fuse_claim_fail(void) { return g_claim_fail; }
