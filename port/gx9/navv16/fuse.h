/* fuse.h -- navv16: the crash-loop fuse, rebuilt after reports/redteam-fuse-2026-12-09.md.
 *
 * WHY NAVV15's FUSE WAS REPLACED (the four defects this file exists to remove)
 *   A3b/A3c  navv15 kept its whole state in ONE 64 B file and wrote it with p_file_write(), whose
 *            write-mode open TRUNCATES (PAYLOAD-RULES 8, measured on the real camera).  A write that
 *            the payload itself detected and refused therefore still destroyed the last good record:
 *            the card was left 0 B, the NEXT boot read CORRUPT, treated it as fail=3 and wrote
 *            stage=3 -- a permanent refusal caused by one I/O accident.  A3c was worse: the first
 *            flight had already painted the menu (composed=1) and only the READY write failed; the
 *            second boot was fused forever.
 *   A8       the ARMED write had no provable flush: fs_close()'s return value was discarded and the
 *            read-back went through the same FS cache.  A lost ARMED write made the fuse silently
 *            useless.
 *   #4       DRAW=0 is a legal configuration that never paints the first frame, so it never wrote
 *            READY; three normal power cycles self-locked the card with zero crashes.
 *   CORRUPT  one bad byte was charged as three crashes, permanently.
 *
 * THE THREE PIECES OF PERSISTENT STATE (all on the card, never in camera NVRAM)
 *   1 A:\GX9BOOT.RUN   128 B = two 64 B slots (A at +0x00, B at +0x40).  Each slot:
 *        +0x00 u32 magic   "GX9F" = 0x46395847
 *        +0x04 u16 ver     2      (navv15 wrote ver 1 in a 64 B file; ver 1 is still READ, never written)
 *        +0x06 u16 boot    saturating boot counter
 *        +0x08 u16 fail    the persisted failure count (a cache of the ledger, see 2)
 *        +0x0a u16 stage   0 none / 1 ARMED / 2 READY / 3 REFUSED / 4 SAFE (3/4 are legacy read-only)
 *        +0x0c u32 seq     one per committed record, monotone
 *        +0x10 u32 crc32   IEEE (zlib) over +0x00..+0x0f
 *        +0x14..+0x3b zero
 *        +0x3c u32 seal    IEEE over +0x00..+0x3b, written LAST.  A write torn anywhere before
 *                          +0x40 leaves this word zero and the slot is invalid, so a prefix that
 *                          happens to include magic/CRC can never masquerade as a complete record.
 *      READ: validate both slots, take the valid one with the larger seq (tie -> A).  One torn or
 *      zeroed slot therefore costs nothing as long as the other is intact.
 *      WRITE: rewrite the 128 B image with the new record in the INACTIVE slot and the active slot
 *      copied through untouched; then read all 128 B back and compare both slots before the commit
 *      counts.  fs_close()'s return code is part of the verdict (A8).
 *      HONEST LIMIT (also in README 2.3): this FS has no fs_sync and fs_open(mode=1) truncates, so
 *      the 128 B rewrite itself is not atomic.  A power loss inside the first 64 B can still lose
 *      BOTH slots; the difference from navv15 is what happens next: CORRUPT is no longer fail=3.
 *      It costs exactly one flight with no hooks (safe) and immediately resets the file to a fresh
 *      record, so the following boot works.  No permanent refusal marker is ever written.
 *   2 A:\GX9FAIL.LOG   append-only ledger, 16 B rows:
 *        +0x00 u32 seq     the ARMED record's seq this row charges (or the reset's new seq)
 *        +0x04 u16 code    0x0001 = "armed but never reached READY"; 0xFFFF = RESET marker
 *        +0x06 u16 pad     0
 *        +0x08 u32 crc32   IEEE over +0x00..+0x07
 *        +0x0c u32 zero
 *      The ledger is read+rewritten (the FS cannot append in place), and every append is read back
 *      before it counts.  An append that fails does NOT count a failure and does NOT install: the
 *      fuse fails safe to "no hooks this flight", never to "permanently refuse".
 *      A flight is charged at most once per ARMED seq: the seq in the row makes the charge
 *      idempotent, so a boot that refuses at IDGATE (or dies before arming) cannot charge the same
 *      crash twice.
 *   3 A:\GX9FUSE.RESET  the human's reset.  Its CONTENT is irrelevant; if it opens, the next
 *      installing flight rewrites both slots as a fresh record (fail=0, stage=0, seq++), appends a
 *      code=0xFFFF row to the ledger and renames the file to A:\GX9FUSE.RESET.DONE (copy + delete;
 *      this FS has no fs_rename).  Every fuse refusal prints the instruction line
 *        refuse=fuse reset=put GX9FUSE.RESET on card
 *
 * THE DECISION (all in memory until a commit is proven)
 *   fail = max( record.fail + (stage==ARMED ? 1 : 0), ledger failures since the last RESET row )
 *   fail >= 3 -> refuse=fuse why=0x31, ZERO card writes, ZERO firmware writes.
 *   The ARMED term is the previous flight's unproven charge; the ledger term is the long-lived
 *   evidence, so a lost/edited record alone cannot erase a fuse that the ledger still proves.
 *   A RESET row (0xFFFF) starts a new epoch for the ledger term.
 *
 * POLICY SUMMARY
 *   file absent               -> FRESH: boot=0 fail=0 stage=none seq=0; install is allowed.
 *   read error (not "absent") -> READERR: no install THIS flight, no writes, no permanent marker.
 *   both slots invalid/short  -> CORRUPT: no install THIS flight, rewrite BOTH slots fresh, append
 *                                a RESET row; the NEXT flight installs normally.  Never fail=3.
 *   stage ARMED               -> this boot charges one failure (idempotent per seq).
 *   stage READY               -> no charge (a successful first frame); fail is NOT cleared -- only
 *                                an explicit RESET clears, as design C requires.
 *   DRAW=0                    -> the fuse is SKIPPED entirely (fuse=skipped why=nodraw): a
 *                                configuration that never paints a frame has no observable READY,
 *                                so it must not participate (defect #4).
 *   FUSE=0                    -> this module's file functions are never called (not even a read).
 *
 * WHAT IS *NOT* CLAIMED
 *   * Not anti-tamper: CRC catches accidents; anyone who can rewrite the slot can recompute it.
 *   * Not a cross-card counter: another card is another budget (3 per card), documented.
 *   * Not a proof of durability: fs_close() is still the only flush this FS offers and the real
 *     card's fs_close semantics remain unproven on hardware (A8 stays "unproven", see README 8).
 *   * Not a whole-flight fuse: only [ARMED, first composed frame) is counted (A9/A13 remain).
 */
#ifndef FUSE_H
#define FUSE_H

#include "plat_gx9.h"           /* u8/u16/u32 + p_file_read/p_file_write */

/* ---- card paths (8.3 names, PAYLOAD-RULES 6) ------------------------------------------------- */
#define FUSE_PATH            "a:\\GX9BOOT.RUN"
#define FUSE_LOG_PATH        "a:\\GX9FAIL.LOG"
#define FUSE_RESET_PATH      "a:\\GX9FUSE.RESET"
#define FUSE_RESET_DONE_PATH "a:\\GX9FUSE.RESET.DONE"

/* ---- the record file: 128 B = two 64 B slots ------------------------------------------------ */
#define FUSE_SLOT_LEN    64u
#define FUSE_LEN         128u
#define FUSE_SLOT_A      0u
#define FUSE_SLOT_B      64u
#define FUSE_MAGIC       0x46395847u   /* "GX9F": 47 58 39 46 */
#define FUSE_VERSION     2u            /* 1 = navv15's legacy 64 B record (read-only) */
#define FUSE_LEGACY_LEN  64u
#define FUSE_SLOT_SEAL   0x3cu

/* ---- the card file's stage vocabulary (unchanged so logs stay comparable) -------------------- */
#define FUSE_STAGE_NONE     0u
#define FUSE_STAGE_ARMED    1u
#define FUSE_STAGE_READY    2u
#define FUSE_STAGE_REFUSED  3u        /* legacy only: navv16 never writes a terminal marker */
#define FUSE_STAGE_SAFE     4u        /* legacy only */
#define FUSE_STAGE_MAX      FUSE_STAGE_SAFE
#define FUSE_FAIL_LIMIT     3u

/* ---- fuse_probe() verdict ------------------------------------------------------------------- */
#define FUSE_RC_OK       0u            /* the record was read and is intact                       */
#define FUSE_RC_FRESH    1u            /* no record file (or an empty one): a brand-new card      */
#define FUSE_RC_CORRUPT  2u            /* present but neither slot usable; reset, install nothing */
#define FUSE_RC_READERR  3u            /* present but the read failed; install nothing, no writes */
#define FUSE_RC_RESET    4u            /* the RESET file needed a write that did not land         */

/* ---- fuse_arm()/fuse_ready() verdict -------------------------------------------------------- */
#define FUSE_WR_OK       0u
#define FUSE_WR_FAIL     1u            /* record write/close/read-back failed                     */
#define FUSE_WR_LOG      2u            /* the failure ledger could not be appended                */
#define FUSE_WR_RESET    3u            /* the reset sequence did not complete                     */

/* ---- A:\GX9FAIL.LOG ------------------------------------------------------------------------- */
#define FUSE_LOG_ROW        16u
#define FUSE_LOG_MAX_ROWS   256u
#define FUSE_LOG_MAX        (FUSE_LOG_ROW * FUSE_LOG_MAX_ROWS)
#define FUSE_LOG_ARMED      0x0001u    /* a flight armed and never reached READY                  */
#define FUSE_LOG_RESET      0xFFFFu    /* explicit reset: the failure epoch starts here           */

/* ---- the SAFE file: content ignored, a successful open is the whole test -------------------- */
#define FUSE_SAFE_PATH  "a:\\GX9SAFE.TXT"
#define FUSE_SAFE_LEN   1u

/* zero the in-memory record.  entry() calls it right after init_mem(); a second entry() in one
 * power-on (the tests do this) must not inherit the first one. */
void fuse_reset(void);

/* Read A:\GX9BOOT.RUN and A:\GX9FAIL.LOG, account for the previous flight and load the decision
 * into memory.  `account` = 1 for an installing flight: it may perform the RESET-file sequence and
 * load the ledger; it still writes NOTHING for a plain probe/accounting pass (the ledger row is
 * appended by fuse_arm(), immediately before the ARMED commit, so SAFE/IDGATE refusals write
 * nothing).  `account` = 0 is a read-only probe (HOOK=0): no RESET handling, no ledger append,
 * no record rewrite.  Returns FUSE_RC_*. */
u32 fuse_probe(u32 account);

/* 1 when this flight must install nothing (fail >= 3, CORRUPT, READERR or a failed RESET). */
u32 fuse_fail_limit_hit(void);

/* persist stage=ARMED and the charged failure count.  Appends the previous ARMED seq's ledger row
 * (idempotent) first; if the ledger cannot be written, returns FUSE_WR_LOG and the caller installs
 * NOTHING.  A failed record commit returns FUSE_WR_FAIL, also with no install. */
u32 fuse_arm(void);

/* persist stage=READY after the first menu frame.  A failure here does not refuse the running
 * flight; it leaves ARMED on the card, so the next boot charges the flight (README 3.3). */
u32 fuse_ready(void);

/* best effort after a FAILED fuse_arm(): return the record to stage=NONE so the next boot does not
 * charge a flight that never installed.  A failed disarm changes nothing (the next boot then behaves
 * exactly as it would if this function did not exist). */
u32 fuse_disarm(void);

/* force a stage into the IN-MEMORY record only (the SAFE path sets stage=4 for the log; navv16
 * does not write a terminal marker, so a refusal still writes nothing). */
void fuse_stage_set(u32 stage);

/* read-outs for the log and the tests */
u32 fuse_boot(void);
u32 fuse_fail(void);              /* the effective count fail_eff (record + ledger + pending)   */
u32 fuse_stage(void);
u32 fuse_seq(void);
u32 fuse_slot(void);              /* 0/1 = the active slot, 0xFF = none                        */
u32 fuse_probe_rc(void);
u32 fuse_writes(void);            /* record commits attempted                                  */
u32 fuse_last_rc(void);
u32 fuse_log_fail(void);          /* ledger failure rows after the last RESET row              */
u32 fuse_log_rows(void);          /* valid rows in the ledger                                  */
u32 fuse_log_rc(void);            /* FUSE_RC_* verdict of the ledger read                      */
u32 fuse_reset_done(void);        /* 1 = this probe handled A:\GX9FUSE.RESET                   */
u32 fuse_corrupt(void);           /* 1 = this probe saw a corrupt record                       */
u32 fuse_pending(void);           /* 1 = stage ARMED with an unappended charge                 */

/* Does a card file open at all?  The content is not read.  A read error counts as PRESENT
 * (fail-safe: a transient read error must not make A:\GX9SAFE.TXT disappear). */
u32 fuse_card_file_present(const char *path);

#endif /* FUSE_H */
