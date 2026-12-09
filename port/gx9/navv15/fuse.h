/* fuse.h -- navv15: the crash-loop fuse (reports/muyky-audit-2026-12-09.md P0-1).
 *
 * WHY IT EXISTS
 *   Every payload up to navv14 installs its hooks whenever the card carries A:\GX9LDR.BIN.  There is
 *   no "do not install this time" input at all: a payload that hangs the camera on install hangs it
 *   again on the next boot, and the owner's only way out is to reflash.  The camera-side kernel that
 *   runs us (port/gx9/loader_gx9.S:19) loads any card it finds, so the ONLY reliable place for a
 *   crash counter is the card itself -- which also means a different card is a different counter
 *   (documented; see README 4).
 *
 *   The state machine is the one Muyky's gx9_ldr.c uses (v5.2 :1741-1794 / :1767-1793 / :1825-1930,
 *   summarised in the audit report 4.2): a 64-byte file on the card records the boot count, the
 *   failure count and the stage.  A boot that ARMS but never reaches READY (the payload crashed, or
 *   the camera lost power) costs one failure; three failures and the payload installs NOTHING until
 *   somebody deletes the file.
 *
 * FILE LAYOUT (64 B, little-endian; the card file is the only persistent state)
 *   +0x00  u32  magic      "GX9F" = 0x46395847 (bytes 47 58 39 46)
 *   +0x04  u16  ver        1
 *   +0x06  u16  boot_count saturating at 0xFFFF
 *   +0x08  u16  fail_count saturating at 0xFFFF
 *   +0x0a  u16  stage      0 none / 1 ARMED / 2 READY / 3 REFUSED / 4 SAFE
 *   +0x0c  u32  seq        number of state writes attempted (monotone, wraps at 2^32)
 *   +0x10  u32  crc32      IEEE 802.3 (zlib) over bytes +0x00..+0x0f
 *   +0x14  ..   reserved 0x00 (written every time, never read)
 *
 *   WHY THE OFFSETS ARE NOT THE SKETCH'S OFFSETS.  The task sketch wrote
 *   "+0x00 magic + u16 ver / +0x04 boot / +0x06 fail / +0x08 stage / +0x0a u32 seq /
 *    +0x0c u32 crc32 (over the first 0x0c bytes)".  That is arithmetically impossible twice over:
 *   a 4-byte magic at +0x00 leaves no room for a u16 ver at +0x04 (that IS boot_count), and a u32
 *   seq at +0x0a spans +0x0a..+0x0d, which overlaps crc32 at +0x0c.  The layout above keeps the
 *   sketch's field ORDER and puts the CRC over everything that is not the CRC, which is the only
 *   self-consistent packing of the same fields.  The test suite pins the bytes, and README 2.1 shows
 *   the two arithmetic collisions.
 *
 * POLICY (fail-closed, and the reason for every branch)
 *   * file absent                 -> fresh: boot 0, fail 0, stage none.
 *   * short file / bad magic / bad ver / bad CRC / stage > 4
 *                                 -> CORRUPT: treated as fail_count = 3 (do not install).
 *   * stage ARMED (last flight armed but never reached READY)
 *                                 -> fail_count++.
 *   * stage READY                 -> fail_count = 0.
 *   * fail_count >= 3             -> REFUSED: write stage 3, install nothing.
 *   * otherwise                   -> arm: boot_count++, stage ARMED, write + READ BACK; only if the
 *                                    file really holds ARMED does the caller install anything.
 *   * first menu frame composed   -> READY, fail_count 0, write back.
 *
 *   The read-back in fuse_write() is the "fail-closed if the card cannot be written" rule: a card
 *   whose write is silently dropped (read-only adapter, full filesystem, damaged FAT) makes the
 *   flight refuse BEFORE the first byte of firmware is patched, instead of installing a hook that
 *   nobody would ever be able to account for.
 */
#ifndef FUSE_H
#define FUSE_H

#include "plat_gx9.h"           /* u8/u16/u32 + p_file_read/p_file_write */

#define FUSE_PATH       "a:\\GX9BOOT.RUN"
#define FUSE_LEN        64u
#define FUSE_MAGIC      0x46395847u   /* "GX9F": 47 58 39 46                    */
#define FUSE_VERSION    1u

/* the card file's stage vocabulary (spec 1: 0=none 1=ARMED 2=READY 3=REFUSED 4=SAFE) */
#define FUSE_STAGE_NONE     0u
#define FUSE_STAGE_ARMED    1u
#define FUSE_STAGE_READY    2u
#define FUSE_STAGE_REFUSED  3u
#define FUSE_STAGE_SAFE     4u
#define FUSE_STAGE_MAX      FUSE_STAGE_SAFE
#define FUSE_FAIL_LIMIT     3u        /* fail_count >= this -> install nothing  */

/* fuse_probe() verdict */
#define FUSE_RC_OK      0u            /* the file was read and is intact        */
#define FUSE_RC_FRESH   1u            /* no file: a brand-new card              */
#define FUSE_RC_CORRUPT 2u            /* present but unusable -> fail_count = 3 */

/* fuse_write()/fuse_arm()/fuse_ready() verdict */
#define FUSE_WR_OK      0u
#define FUSE_WR_FAIL    1u            /* not written, or not read back intact   */

/* the SAFE file: its CONTENT is never read, only "fs_open() succeeded" matters
 * (reports/muyky-audit-2026-12-09.md 4.2 P0-2: "SD 卡根目录放一个 A:\GX9SAFE.TXT 就跳过载荷"). */
#define FUSE_SAFE_PATH  "a:\\GX9SAFE.TXT"
#define FUSE_SAFE_LEN   1u

/* zero the in-memory record.  entry() calls it right after init_mem(); the .bss is already zero,
 * but a second entry() in the same power-on (the tests do this) must not inherit the first one. */
void fuse_reset(void);

/* read the card file and account for the PREVIOUS flight (stage ARMED -> fail++, READY -> fail=0),
 * then count this boot in memory.  Writes nothing: the ARMED write happens in fuse_arm(), which the
 * caller invokes immediately before the first firmware write -- so a refusal at any later point of
 * entry() cannot leave a "boot" that never happened.  Returns FUSE_RC_*. */
u32 fuse_probe(void);

/* the refusal predicate: 1 when this flight must install nothing (corrupt file, or fail >= limit) */
u32 fuse_fail_limit_hit(void);

/* persist boot_count/stage=ARMED (both already counted by fuse_probe), read the file back and
 * compare all 64 bytes.  FUSE_WR_OK means the card REALLY holds the ARMED state. */
u32 fuse_arm(void);

/* persist stage=READY, fail_count=0.  Called after the first menu frame is on screen, never
 * before; a failure here does NOT refuse the running flight (the screen is already ours) -- it
 * leaves ARMED on the card, so the next boot counts one failure. */
u32 fuse_ready(void);

/* force a terminal stage (REFUSED / SAFE) into the file, best effort.  Does not change boot_count:
 * the flight did not arm.  Returns FUSE_WR_*. */
u32 fuse_stage_force(u32 stage);

/* set the in-memory stage without touching the card (used by the SAFE path when FUSE=0) */
void fuse_stage_set(u32 stage);

/* read-outs for the log and the tests */
u32 fuse_boot(void);
u32 fuse_fail(void);
u32 fuse_stage(void);
u32 fuse_seq(void);
u32 fuse_probe_rc(void);
u32 fuse_writes(void);          /* state writes attempted (arm/ready/force)     */
u32 fuse_last_rc(void);         /* last fuse_write() verdict                    */

/* Does a card file open at all?  The content is not read: the contract is "the file exists".
 * Uses p_file_read(..., 1) so a zero-byte file still counts (fs_open succeeded, fs_read returned 0). */
u32 fuse_card_file_present(const char *path);

#endif /* FUSE_H */
