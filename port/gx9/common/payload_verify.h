/* ============================================================================
 * port/gx9/common/payload_verify.h -- pre-load self-check for a:\\GX9LDR.BIN
 *
 * WHY
 *   The flashed GX9 stub (loader_gx9.S) validates exactly two things: the file is at least
 *   12 bytes and starts with "GXLD".  Everything after that executes unverified.  The payload
 *   itself, however, runs before it does anything: the stub reaches the entry with `blx`, so
 *   `return` from the payload goes to the stub's .Ldone, which restores the caller's r0..r6/lr
 *   and tail-branches to the original firmware callee 0x0407C8EE.  A payload that refuses to
 *   run therefore lands on the stock firmware path with zero flash writes.
 *
 *   This header is the in-payload half of the trailer written by kit/payload_seal.py; the two
 *   implement the same 40-byte trailer, the same check order and the same verdict codes, so a
 *   PC verdict and a camera verdict can be compared field by field.
 *
 * INTEGRATION (three lines in a payload's entry point; field notes and the full recipe are in
 * reports/payload-integrity-2026-12-09.md)
 *
 *     #include "common/payload_verify.h"
 *
 *     int entry(loader_status *st)                     // r0 = 0x03E9F100
 *     {
 *         const unsigned *hdr = (const unsigned *)GX9_PAYLOAD_BASE;   // 0x00A13000
 *         if (payload_verify(hdr, hdr[1], st->bytes_read) != 0)
 *             return 0;                                // -> stub .Ldone -> stock firmware
 *         ... payload body ...
 *     }
 *
 *   `hdr[1]` is the GXLD size word the loader read; `st->bytes_read` is how many bytes actually
 *   came off the card.  Neither is guesswork: both are already in the loader_status struct that
 *   the stub passes in r0 (port/gx9/sdk/gx9.h: {open_rc, bytes_read, ret, tries, user[4]}).
 *
 * POLICY: `return 1` means "no trailer" (a pre-trailer payload).  A payload that *requires*
 *   sealing must treat 1 as a failure; a payload that merely wants corruption detection may run.
 *   The stub cannot tell an unsealed file from a sealed one whose trailer was destroyed, so this
 *   is a deliberate caller decision, not something this code can decide.
 *
 * COST: no libc, no dynamic memory, no file I/O, no writes to the image; byte loads only (works
 *   with -mno-unaligned-access), one 64-byte CRC nibble table in .rodata.
 * ==========================================================================*/
#ifndef GX9_PAYLOAD_VERIFY_H
#define GX9_PAYLOAD_VERIFY_H

/* --- trailer geometry (must match kit/payload_seal.py) ------------------------------------ */
#define PV_GXLD_MAGIC      0x444C5847u   /* "GXLD" little-endian: 47 58 4C 44 */
#define PV_SEAL_MAGIC      0x53395847u   /* "GX9S" little-endian: 47 58 39 53 */
#define PV_TRAILER_SIZE    40u           /* 0x00..0x1F fields + 8 zero pad */
#define PV_FIELDS_SIZE     0x20u         /* what the field table describes */
#define PV_FMT             1u
#define PV_LOADER_MAX      0x00100000u   /* loader_gx9.S PAYLOAD_MAX: fs_read is capped here */

/* --- flags --------------------------------------------------------------------------------- */
#define PV_FLAG_FW_EXACT   0x00000001u   /* trailer.fw_ver must equal PAYLOAD_FW_EXPECTED  */
#define PV_FLAG_READONLY   0x00000002u   /* payload declares: no flash writes              */
#define PV_FLAG_KNOWN      (PV_FLAG_FW_EXACT | PV_FLAG_READONLY)

/* --- what this payload was built against ---------------------------------------------------
 * PAYLOAD_ABI_EXPECTED: 1 = r0 points at loader_status, entry at image+8, Thumb.
 * PAYLOAD_FW_EXPECTED : the firmware version word (GX9 V1.5 = 0x0151, reports/loader-hook.md).
 * Override per payload: -DPAYLOAD_FW_EXPECTED=0x0152.  Deliberately compile-time: a runtime
 * argument would let a caller switch the requirement off. */
#ifndef PAYLOAD_ABI_EXPECTED
#define PAYLOAD_ABI_EXPECTED 1u
#endif
#ifndef PAYLOAD_FW_EXPECTED
#define PAYLOAD_FW_EXPECTED  0x0151u
#endif

/* --- verdict codes (negative = concrete failure; 0 and 1 are not failures of the checker) --- */
#define PV_OK              0
#define PV_NO_TRAILER      1    /* old format / trailer unreadable: caller policy decides */
#define PV_ERR_ARG        (-1)  /* base NULL, or fewer than 12 bytes available          */
#define PV_ERR_MAGIC      (-2)  /* not a GXLD image                                     */
#define PV_ERR_LENGTH     (-3)  /* truncated, junk after the trailer, size-word clash   */
#define PV_ERR_CRC        (-4)  /* CRC-32 mismatch: the image is not what was sealed    */
#define PV_ERR_FORMAT     (-5)  /* trailer fmt is not 1                                 */
#define PV_ERR_ABI        (-6)  /* trailer abi != PAYLOAD_ABI_EXPECTED                  */
#define PV_ERR_FW_VER     (-7)  /* bit0 demands an exact fw match and the words differ  */
#define PV_ERR_FLAGS      (-8)  /* undefined flag bits set: fail closed                 */
#define PV_ERR_TOO_BIG    (-9)  /* more than the loader's 1 MiB window was handed over  */
#define PV_ERR_RESERVED   (-10) /* reserved field or trailer pad is not zero            */

/* --- parsed trailer ----------------------------------------------------------------------- */
typedef struct {
    unsigned fmt;
    unsigned abi;
    unsigned fw_ver;
    unsigned payload_len;   /* == the GXLD size word at image+4 */
    unsigned crc;
    unsigned flags;
    unsigned reserved0;
    unsigned reserved1;
    unsigned pad_lo;
    unsigned pad_hi;
} payload_seal_info;

/* Locate and parse the trailer.  Does NOT apply policy (CRC/ABI/flags).  0 = parsed,
 * PV_NO_TRAILER = none, negative = malformed/truncated.  Useful for logging why a payload
 * refused, or for honouring PV_FLAG_READONLY.  `out` may be NULL. */
int payload_seal_read(const void *base, unsigned avail_len, payload_seal_info *out);

/* The verdict.  `len_in_header` is the GXLD size word (image+4); `avail_len` is how many bytes
 * were actually read.  0 = run, 1 = no trailer (policy), negative = do not run. */
int payload_verify(const void *base, unsigned len_in_header, unsigned avail_len);

/* Verdict codes are numbers, not strings: the object deliberately carries no writable data and
 * no string table (a -fPIC "return a message" helper costs 48 B of .data.rel.ro plus relocations,
 * and payloads that skip the __data_load -> __data_start copy would break on it).  Log `rc` as a
 * signed decimal; the table is the block above and the report repeats it. */

/* Self-check of the checker: CRC KAT, a synthetic sealed image, and one corruption per verdict.
 * Returns the number of failed checks (0 = everything passed).  Compiled in by default; a
 * production payload may pass -DPAYLOAD_VERIFY_NO_SELFTEST to drop it. */
int payload_verify_selftest(void);

#endif /* GX9_PAYLOAD_VERIFY_H */
