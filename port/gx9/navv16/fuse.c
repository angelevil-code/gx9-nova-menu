/* fuse.c -- navv16: the dual-slot crash fuse + append-only failure ledger (see fuse.h for the
 * contract, the on-card layout and every policy branch).
 *
 * The one rule this file is built around: never let "a write we detected as failed" become "a card
 * that is permanently refused".  Every commit is a single 128 B image with the active slot copied
 * through, every commit is read back byte for byte (and p_file_write() now folds fs_close()'s
 * return code into its verdict), and a CORRUPT record is reset -- not charged as three crashes.
 *
 * freestanding: no libc, no VFP, no dynamic memory.  The CRC is a bitwise loop with optnone for the
 * same measured alignment reason as navv15 (see crc32_ieee below).
 */
#include "fuse.h"

static u16 f_boot, f_fail, f_stage;
static u32 f_seq;
static u32 f_slot;                 /* 0/1 active slot, 0xFF = none */
static u32 f_slot_ok;
static u32 f_probe_rc, f_writes, f_last_rc;
static u32 f_log_fail, f_log_rows, f_log_rc;
static u32 f_reset_done, f_corrupt, f_pending;
static u32 f_log_has_charge;
static u32 f_log_n;
static u8  f_slotbuf[FUSE_SLOT_LEN];
static u8  f_log[FUSE_LOG_MAX];
static u8  f_out[FUSE_LOG_MAX];

/* ---- little-endian accessors (the A7 is little-endian; the layout is pinned byte for byte by
 * ---- the Python suites, so the code spells the offsets out instead of casting) ---- */
static u16 f_rd16(const u8 *p) { return (u16)((u16)p[0] | ((u16)p[1] << 8)); }
static u32 f_rd32(const u8 *p)
{
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}
static void f_wr16(u8 *p, u32 v)
{
    p[0] = (u8)(v & 0xFFu);
    p[1] = (u8)((v >> 8) & 0xFFu);
}
static void f_wr32(u8 *p, u32 v)
{
    p[0] = (u8)(v & 0xFFu);
    p[1] = (u8)((v >> 8) & 0xFFu);
    p[2] = (u8)((v >> 16) & 0xFFu);
    p[3] = (u8)((v >> 24) & 0xFFu);
}
static void f_zero(u8 *p, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) p[i] = 0u;
}
static void f_copy(u8 *d, const u8 *s, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) d[i] = s[i];
}
static u32 f_max(u32 a, u32 b) { return (a > b) ? a : b; }

/* ---- CRC-32/ISO-HDLC (zlib): reflected, poly 0xEDB88320, init/final xor 0xFFFFFFFF.
 * ---- optnone is load-bearing: at -O1 clang folds this into a 256-entry .rodata table whose
 * ---- 16-byte alignment moves the whole .text section start away from 0x00A13000+8 (measured on
 * ---- navv15; the build refuses on entry != 0x00A13008). ---- */
__attribute__((optnone))
static u32 crc32_ieee(const u8 *p, u32 n)
{
    u32 c = 0xFFFFFFFFu;
    u32 i, k;
    for (i = 0; i < n; i++) {
        c ^= (u32)p[i];
        for (k = 0; k < 8u; k++) {
            if (c & 1u) c = (c >> 1) ^ 0xEDB88320u;
            else        c >>= 1;
        }
    }
    return c ^ 0xFFFFFFFFu;
}

/* ===========================================================================
 * 1  the 64 B record slot
 * ========================================================================= */
static void f_slot_pack(u8 *p, u32 seq, u16 boot, u16 fail, u16 stage)
{
    f_zero(p, FUSE_SLOT_LEN);
    f_wr32(p + 0x00, FUSE_MAGIC);
    f_wr16(p + 0x04, FUSE_VERSION);
    f_wr16(p + 0x06, boot);
    f_wr16(p + 0x08, fail);
    f_wr16(p + 0x0a, stage);
    f_wr32(p + 0x0c, seq);
    f_wr32(p + 0x10, crc32_ieee(p, 0x10u));
    /* written last: a torn slot that does not reach +0x40 keeps 0 here and fails validation */
    f_wr32(p + FUSE_SLOT_SEAL, crc32_ieee(p, FUSE_SLOT_SEAL));
}

static u32 f_slot_valid(const u8 *p)
{
    if (f_rd32(p + 0x00) != FUSE_MAGIC) return 0u;
    if (f_rd16(p + 0x04) != FUSE_VERSION) return 0u;
    if (f_rd16(p + 0x0a) > (u16)FUSE_STAGE_MAX) return 0u;
    if (f_rd32(p + 0x10) != crc32_ieee(p, 0x10u)) return 0u;
    if (f_rd32(p + FUSE_SLOT_SEAL) != crc32_ieee(p, FUSE_SLOT_SEAL)) return 0u;
    return 1u;
}

/* navv15's 64 B file: same fields, ver 1, CRC over the same 0x10 bytes.  It was scanned by the red
 * team as the "old record"; reading it (instead of treating every upgrade as CORRUPT) means a card
 * that already earned fail=3 stays fused across the upgrade.  It is never written. */
static u32 f_legacy_valid(const u8 *p)
{
    if (f_rd32(p + 0x00) != FUSE_MAGIC) return 0u;
    if (f_rd16(p + 0x04) != 1u) return 0u;
    if (f_rd16(p + 0x0a) > (u16)FUSE_STAGE_MAX) return 0u;
    if (f_rd32(p + 0x10) != crc32_ieee(p, 0x10u)) return 0u;
    return 1u;
}

/* ===========================================================================
 * 2  the record file (128 B, dual slot): read + commit
 * ========================================================================= */
/* Returns FUSE_RC_OK / FRESH / CORRUPT / READERR and loads the in-memory record. */
static u32 f_read_record(void)
{
    u8 buf[FUSE_LEN];
    int n;
    u32 ok0, ok1, i;

    f_corrupt = 0u;
    f_slot = 0xFFu;
    f_slot_ok = 0u;

    n = p_file_read(FUSE_PATH, buf, FUSE_LEN);
    if (n == -2) {                       /* -2 = the open failed: no file at all */
        f_boot = 0u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = 0u;
        return FUSE_RC_FRESH;
    }
    if (n < 0) return FUSE_RC_READERR;   /* -3 = the file exists but the read failed */
    if (n == (int)FUSE_LEGACY_LEN && f_legacy_valid(buf)) {
        f_boot = f_rd16(buf + 0x06);
        f_fail = f_rd16(buf + 0x08);
        f_stage = f_rd16(buf + 0x0a);
        f_seq = f_rd32(buf + 0x0c);
        f_slot_ok = 0u;                  /* migrate to v2 on the next commit */
        return FUSE_RC_OK;
    }
    if (n != (int)FUSE_LEN) { f_corrupt = 1u; return FUSE_RC_CORRUPT; }

    ok0 = f_slot_valid(buf);
    ok1 = f_slot_valid(buf + FUSE_SLOT_B);
    if (!ok0 && !ok1) { f_corrupt = 1u; return FUSE_RC_CORRUPT; }

    /* take the valid slot with the larger seq; a tie goes to slot A (deterministic) */
    if (ok0 && ok1) {
        u32 s0 = f_rd32(buf + 0x0c);
        u32 s1 = f_rd32(buf + FUSE_SLOT_B + 0x0c);
        i = (s1 > s0) ? FUSE_SLOT_B : FUSE_SLOT_A;
    } else {
        i = ok1 ? FUSE_SLOT_B : FUSE_SLOT_A;
    }
    f_slot = (i == FUSE_SLOT_B) ? 1u : 0u;
    f_slot_ok = 1u;
    f_copy(f_slotbuf, buf + i, FUSE_SLOT_LEN);
    f_boot = f_rd16(buf + i + 0x06);
    f_fail = f_rd16(buf + i + 0x08);
    f_stage = f_rd16(buf + i + 0x0a);
    f_seq = f_rd32(buf + i + 0x0c);
    return FUSE_RC_OK;
}

/* Write the current in-memory record.  The active slot is copied through untouched and the new
 * record goes into the INACTIVE slot; both==1 writes the same fresh record into both slots (the
 * RESET/CORRUPT case).  The whole 128 B image is read back and compared before the commit counts. */
static u32 f_commit(u32 both)
{
    u8 img[FUSE_LEN];
    u8 got[FUSE_LEN];
    u32 target, i;
    int n;

    f_zero(img, FUSE_LEN);
    if (!both && f_slot_ok && f_slot <= 1u) {
        f_copy(img + (f_slot ? FUSE_SLOT_B : FUSE_SLOT_A), f_slotbuf, FUSE_SLOT_LEN);
        target = f_slot ^ 1u;
    } else {
        target = 0u;
    }
    f_slot_pack(img + (target ? FUSE_SLOT_B : FUSE_SLOT_A),
                f_seq, f_boot, f_fail, f_stage);
    if (both) {
        f_slot_pack(img + (target ? FUSE_SLOT_A : FUSE_SLOT_B),
                    f_seq, f_boot, f_fail, f_stage);
    }

    f_writes++;
    n = p_file_write(FUSE_PATH, img, FUSE_LEN);
    if (n != (int)FUSE_LEN) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    n = p_file_read(FUSE_PATH, got, FUSE_LEN);
    if (n != (int)FUSE_LEN) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    for (i = 0; i < FUSE_LEN; i++) {
        if (got[i] != img[i]) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    }
    /* The read-back is not paranoia: p_file_write now folds fs_close()'s return in, but a card can
     * still drop the bytes between close and the next mount.  This at least proves the FS hands the
     * same image back; it is NOT a power-loss proof (README 2.3). */
    f_slot = target;
    f_slot_ok = 1u;
    f_copy(f_slotbuf, img + (target ? FUSE_SLOT_B : FUSE_SLOT_A), FUSE_SLOT_LEN);
    f_last_rc = FUSE_WR_OK;
    return FUSE_WR_OK;
}

/* ===========================================================================
 * 3  the append-only failure ledger (A:\GX9FAIL.LOG)
 * ========================================================================= */
static u32 f_row_valid(const u8 *p)
{
    if (f_rd32(p + 0x0c) != 0u) return 0u;
    if (f_rd16(p + 0x06) != 0u) return 0u;
    if (f_rd32(p + 0x08) != crc32_ieee(p, 0x08u)) return 0u;
    return 1u;
}

static void f_row_pack(u8 *p, u32 seq, u16 code)
{
    f_zero(p, FUSE_LOG_ROW);
    f_wr32(p + 0x00, seq);
    f_wr16(p + 0x04, code);
    f_wr16(p + 0x06, 0u);
    f_wr32(p + 0x08, crc32_ieee(p, 0x08u));
    f_wr32(p + 0x0c, 0u);
}

/* Read the ledger and recompute (rows since the last RESET row, has this record's seq been charged). */
static u32 f_read_log(void)
{
    int n;
    u32 i;
    u16 code;

    f_log_n = 0u;
    f_log_rows = 0u;
    f_log_fail = 0u;
    f_log_has_charge = 0u;
    f_log_rc = FUSE_RC_OK;

    n = p_file_read(FUSE_LOG_PATH, f_log, FUSE_LOG_MAX);
    if (n == -2) { f_log_rc = FUSE_RC_FRESH; return FUSE_RC_FRESH; }
    if (n < 0) { f_log_rc = FUSE_RC_READERR; return FUSE_RC_READERR; }
    /* a torn final row is dropped (it was never a complete append); the complete rows stay */
    f_log_n = ((u32)n / FUSE_LOG_ROW) * FUSE_LOG_ROW;

    for (i = 0; i + FUSE_LOG_ROW <= f_log_n; i += FUSE_LOG_ROW) {
        const u8 *p = f_log + i;
        if (!f_row_valid(p)) continue;
        code = f_rd16(p + 0x04);
        if (code == FUSE_LOG_RESET) {
            f_log_fail = 0u;
            f_log_has_charge = 0u;
        } else if (code == FUSE_LOG_ARMED) {
            f_log_rows++;
            f_log_fail++;
            if (f_rd32(p + 0x00) == f_seq) f_log_has_charge = 1u;
        }
    }
    return FUSE_RC_OK;
}

/* Append one row.  Returns 1 on a read-back-proven append, 0 otherwise.  A full ledger is compacted
 * (the last RESET row + the three most recent rows are kept) instead of refusing forever. */
static u32 f_append_log(u32 seq, u16 code)
{
    u8 row[FUSE_LOG_ROW];
    u8 got[FUSE_LOG_MAX];
    u32 keep_from = 0u, out_n, i, k;
    int n;

    if (f_log_rc == FUSE_RC_READERR) return 0u;
    if (f_log_n + FUSE_LOG_ROW > FUSE_LOG_MAX) {
        /* find the last valid RESET row */
        for (i = 0u; i + FUSE_LOG_ROW <= f_log_n; i += FUSE_LOG_ROW) {
            if (f_row_valid(f_log + i) && f_rd16(f_log + i + 0x04) == FUSE_LOG_RESET)
                keep_from = i;
        }
        /* keep at most the 3 most recent rows after it */
        if (f_log_n - keep_from > 3u * FUSE_LOG_ROW)
            keep_from = f_log_n - 3u * FUSE_LOG_ROW;
        f_log_n -= keep_from;
        for (i = 0u; i < f_log_n; i++) f_log[i] = f_log[i + keep_from];
    }
    out_n = f_log_n;
    for (i = 0u; i < out_n; i++) f_out[i] = f_log[i];
    f_row_pack(row, seq, code);
    for (k = 0u; k < FUSE_LOG_ROW; k++) f_out[out_n + k] = row[k];
    out_n += FUSE_LOG_ROW;

    n = p_file_write(FUSE_LOG_PATH, f_out, out_n);
    if (n != (int)out_n) return 0u;
    n = p_file_read(FUSE_LOG_PATH, got, FUSE_LOG_MAX);
    if (n < 0 || (u32)n != out_n) return 0u;
    for (i = 0u; i < out_n; i++) {
        if (got[i] != f_out[i]) return 0u;
    }
    for (i = 0u; i < out_n; i++) f_log[i] = f_out[i];
    f_log_n = out_n;
    f_log_rows++;
    if (code == FUSE_LOG_RESET) {
        f_log_fail = 0u;
        f_log_has_charge = 0u;
    } else {
        f_log_fail++;
        if (seq == f_seq) f_log_has_charge = 1u;
    }
    return 1u;
}

/* ===========================================================================
 * 4  the RESET file: rewrite both slots, append 0xFFFF, rename to .DONE
 * ========================================================================= */
static u32 f_do_reset(void)
{
    u8 content[128];
    u8 chk[128];
    u32 seq = 1u;
    int n, m;

    n = p_file_read(FUSE_RESET_PATH, content, (u32)sizeof content);
    if (n < 0) n = 0;                     /* -2 impossible here; -3: content is irrelevant */

    /* the new seq is "one past whatever the old record said", when it is readable */
    if (f_read_record() == FUSE_RC_OK && f_seq < 0xFFFFFFFFu) seq = f_seq + 1u;

    f_boot = 0u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = seq;
    f_slot = 0xFFu; f_slot_ok = 0u;
    if (f_commit(1u) != FUSE_WR_OK) return FUSE_WR_FAIL;     /* both slots = fresh record */
    if (!f_append_log(f_seq, FUSE_LOG_RESET)) return FUSE_WR_LOG;

    /* "rename" = copy the bytes to .DONE, prove the copy, then remove the original.  This FS has no
     * fs_rename.  If any step fails the RESET file stays in place so the next boot retries. */
    m = p_file_write(FUSE_RESET_DONE_PATH, content, (u32)((n > 0) ? n : 0));
    if (m < 0) return FUSE_WR_FAIL;
    m = p_file_read(FUSE_RESET_DONE_PATH, chk, (u32)sizeof chk);
    if (m < 0 || m != ((n > 0) ? n : 0)) return FUSE_WR_FAIL;
    if (p_file_remove(FUSE_RESET_PATH) < 0) return FUSE_WR_FAIL;
    return FUSE_WR_OK;
}

/* ===========================================================================
 * 5  public API
 * ========================================================================= */
void fuse_reset(void)
{
    u32 i;
    for (i = 0; i < FUSE_SLOT_LEN; i++) f_slotbuf[i] = 0u;
    for (i = 0; i < FUSE_LOG_MAX; i++) { f_log[i] = 0u; f_out[i] = 0u; }
    f_boot = 0u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = 0u;
    f_slot = 0xFFu; f_slot_ok = 0u;
    f_probe_rc = FUSE_RC_FRESH; f_writes = 0u; f_last_rc = FUSE_WR_OK;
    f_log_fail = 0u; f_log_rows = 0u; f_log_rc = FUSE_RC_FRESH; f_log_n = 0u;
    f_reset_done = 0u; f_corrupt = 0u; f_pending = 0u; f_log_has_charge = 0u;
}

u32 fuse_probe(u32 account)
{
    u32 rc, rc2;

    fuse_reset();

    /* ---- 1 the record and the ledger.  The ledger is read BEFORE any record reset so a reset is
     * ---- APPENDED to the old history instead of overwriting it. ---- */
    rc = f_read_record();
    if (rc == FUSE_RC_READERR) {
        f_probe_rc = FUSE_RC_READERR;
        return f_probe_rc;
    }
    rc2 = f_read_log();                      /* preserves the history for a later RESET row */

    /* ---- 2 the human's reset file.  Only an installing flight performs it (a probe-only flight
     * ---- must stay read-only); a failed reset means "no install this flight", never a fuse. */
    if (account && fuse_card_file_present(FUSE_RESET_PATH)) {
        rc2 = f_do_reset();
        if (rc2 != FUSE_WR_OK) {
            f_probe_rc = FUSE_RC_RESET;
            f_last_rc = rc2;
            return f_probe_rc;
        }
        f_reset_done = 1u;
        rc = f_read_record();                /* the fresh record just committed */
        if (rc == FUSE_RC_READERR) { f_probe_rc = FUSE_RC_READERR; return f_probe_rc; }
        if (rc == FUSE_RC_CORRUPT) { f_probe_rc = FUSE_RC_CORRUPT; return f_probe_rc; }
        rc2 = f_read_log();                  /* reload: the RESET row starts a new epoch */
    }

    /* ---- 3 corrupt record: one safe flight, then a fresh record.  NEVER fail=3, never a
     * ---- permanent marker, and the RESET row is appended to the existing history. ---- */
    if (rc == FUSE_RC_CORRUPT) {
        f_corrupt = 1u;
        if (account) {
            if (rc2 == FUSE_RC_READERR) { f_probe_rc = FUSE_RC_READERR; return f_probe_rc; }
            f_boot = 1u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = 1u;
            f_slot = 0xFFu; f_slot_ok = 0u;
            /* ORDER MATTERS: append the reset epoch BEFORE committing the fresh record.  If the
             * ledger cannot take the 0xFFFF row, the record is LEFT CORRUPT on purpose, so the
             * next boot re-enters this branch and retries -- instead of leaving a fresh record
             * next to three old failure rows (which would refuse forever without an explicit
             * RESET file).  A RESET row that lands before a failed commit is harmless: the next
             * boot simply appends another one. */
            if (!f_append_log(f_seq, FUSE_LOG_RESET)) {
                f_probe_rc = FUSE_RC_CORRUPT;
                f_last_rc = FUSE_WR_LOG;
                return f_probe_rc;
            }
            if (f_commit(1u) != FUSE_WR_OK) { f_probe_rc = FUSE_RC_CORRUPT; return f_probe_rc; }
        }
        f_probe_rc = FUSE_RC_CORRUPT;
        return f_probe_rc;
    }

    /* ---- 4 a ledger that exists but cannot be read: install nothing, rewrite nothing. ---- */
    if (rc2 == FUSE_RC_READERR && account) {
        f_probe_rc = FUSE_RC_READERR;
        return f_probe_rc;
    }

    /* ---- 5 the decision ----
     * record.fail is the persisted count; +1 for an ARMED record is the previous flight's crash
     * that this boot is charging; the ledger's failure rows since the last RESET are an independent
     * floor.  max() means a lost slot alone cannot clear a fuse the ledger still proves. */
    f_pending = 0u;
    if (f_stage == FUSE_STAGE_ARMED && f_fail < (u16)FUSE_FAIL_LIMIT && !f_log_has_charge)
        f_pending = 1u;
    f_fail = (u16)f_max((u32)f_fail + ((f_stage == FUSE_STAGE_ARMED) ? 1u : 0u), f_log_fail);
    if (f_boot < 0xFFFFu) f_boot++;

    f_probe_rc = FUSE_RC_OK;
    return f_probe_rc;
}

u32 fuse_fail_limit_hit(void)
{
    if (f_probe_rc == FUSE_RC_CORRUPT) return 1u;
    if (f_probe_rc == FUSE_RC_READERR) return 1u;
    if (f_probe_rc == FUSE_RC_RESET) return 1u;
    return (f_fail >= (u16)FUSE_FAIL_LIMIT) ? 1u : 0u;
}

u32 fuse_arm(void)
{
    u16 st0;
    u32 seq0;
    u32 rc;
    if (f_probe_rc != FUSE_RC_OK) return FUSE_WR_FAIL;
    if (f_fail >= (u16)FUSE_FAIL_LIMIT) return FUSE_WR_FAIL;
    if (f_pending) {
        if (!f_append_log(f_seq, FUSE_LOG_ARMED)) {
            f_last_rc = FUSE_WR_LOG;
            return FUSE_WR_LOG;
        }
        f_pending = 0u;
    }
    st0 = f_stage;
    seq0 = f_seq;
    f_stage = FUSE_STAGE_ARMED;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    rc = f_commit(0u);
    if (rc != FUSE_WR_OK) {          /* the card still says st0: report what is on it */
        f_stage = st0;
        f_seq = seq0;
    }
    return rc;
}

u32 fuse_ready(void)
{
    u16 st0;
    u32 seq0;
    u32 rc;
    if (f_probe_rc != FUSE_RC_OK) return FUSE_WR_FAIL;
    st0 = f_stage;
    seq0 = f_seq;
    f_stage = FUSE_STAGE_READY;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    rc = f_commit(0u);
    if (rc != FUSE_WR_OK) {          /* READY did not land: the card still says ARMED */
        f_stage = st0;
        f_seq = seq0;
    }
    return rc;
}

/* Best effort after a FAILED arm commit: put the record back to stage=NONE so a later boot does not
 * charge a flight that never installed (design E, "or simply do not count it").  This also covers a
 * close-only failure, where the bytes may well be on the card even though the commit was refused. */
u32 fuse_disarm(void)
{
    u16 st0;
    u32 seq0;
    if (f_probe_rc != FUSE_RC_OK) return FUSE_WR_FAIL;
    st0 = f_stage;
    seq0 = f_seq;
    f_stage = FUSE_STAGE_NONE;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    if (f_commit(0u) != FUSE_WR_OK) {
        /* the card was not changed (or not provably changed): report the state that is on it */
        f_stage = st0;
        f_seq = seq0;
        return FUSE_WR_FAIL;
    }
    return FUSE_WR_OK;
}

void fuse_stage_set(u32 stage) { f_stage = (u16)stage; }

u32 fuse_boot(void)      { return f_boot; }
u32 fuse_fail(void)      { return f_fail; }
u32 fuse_stage(void)     { return f_stage; }
u32 fuse_seq(void)       { return f_seq; }
u32 fuse_slot(void)      { return f_slot; }
u32 fuse_probe_rc(void)  { return f_probe_rc; }
u32 fuse_writes(void)    { return f_writes; }
u32 fuse_last_rc(void)   { return f_last_rc; }
u32 fuse_log_fail(void)  { return f_log_fail; }
u32 fuse_log_rows(void)  { return f_log_rows; }
u32 fuse_log_rc(void)    { return f_log_rc; }
u32 fuse_reset_done(void) { return f_reset_done; }
u32 fuse_corrupt(void)   { return f_corrupt; }
u32 fuse_pending(void)   { return f_pending; }

u32 fuse_card_file_present(const char *path)
{
    /* one byte is enough: fs_open(2,0) succeeding is the whole test (a zero-length file still
     * returns 0 from fs_read).  A read ERROR (-3) also counts as present: losing the SAFE/RESET
     * file to one transient read would be fail-open. */
    u8 one = 0u;
    int n = p_file_read(path, &one, 1u);
    return (n == -2) ? 0u : 1u;
}
