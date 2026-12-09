/* ============================================================================
 * port/gx9/common/payload_verify.c -- the in-payload half of the GX9S trailer check
 *
 * Compiled for a payload with the same flags every other GX9 payload object uses:
 *
 *   clang --target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib
 *         -fPIC -fno-builtin -fno-inline -mfloat-abi=soft -mno-unaligned-access
 *         -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections
 *         -Wall -Wextra -c payload_verify.c
 *
 * Constraints this file obeys (they are not style preferences -- the payload runs from RAM in
 * the boot path, before anything of ours owns the machine):
 *   * no libc, no headers beyond this one: no memcpy/string calls, no division, no floating point
 *   * no dynamic memory, no file I/O, no writes anywhere (verify is pure; the selftest writes only
 *     its own static buffer)
 *   * byte loads only, so -mno-unaligned-access cannot bite and the image may sit at any alignment
 *   * little-endian field order, matching kit/payload_seal.py
 *
 * Size (measured, clang 23.1.7, flags above): see reports/payload-integrity-2026-12-09.md.
 * The CRC-32 nibble table is 16 words = 64 B of .rodata.
 *
 * CRC-32: reflected IEEE 802.3 (poly 0xEDB88320), init/final 0xFFFFFFFF -- bit-identical to
 * Python's zlib.crc32.  Known-answer vector used by both suites: crc32("123456789")=0xCBF43926.
 * ==========================================================================*/
#include "payload_verify.h"

/* --- byte-wise little-endian field access ------------------------------------------------ */
static unsigned pv_get32(const void *base, unsigned off)
{
    const unsigned char *b = (const unsigned char *)base + off;
    return (unsigned)b[0] | ((unsigned)b[1] << 8) | ((unsigned)b[2] << 16) | ((unsigned)b[3] << 24);
}

static unsigned pv_get16(const void *base, unsigned off)
{
    const unsigned char *b = (const unsigned char *)base + off;
    return (unsigned)b[0] | ((unsigned)b[1] << 8);
}

/* --- CRC-32/IEEE, nibble table ------------------------------------------------------------ */
static const unsigned pv_crc_tab[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu,
    0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu,
    0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu
};

static unsigned pv_crc32(const void *base, unsigned len)
{
    const unsigned char *b = (const unsigned char *)base;
    unsigned c = 0xFFFFFFFFu;
    unsigned i;
    for (i = 0; i < len; i++) {
        c ^= (unsigned)b[i];
        c = (c >> 4) ^ pv_crc_tab[c & 0xFu];
        c = (c >> 4) ^ pv_crc_tab[c & 0xFu];
    }
    return c ^ 0xFFFFFFFFu;
}

/* --- trailer location ---------------------------------------------------------------------
 * The trailer must sit exactly where the GXLD size word says, and the file must end exactly
 * there.  "Last 40 bytes" alone would downgrade a truncated sealed image to "no trailer", which
 * a permissive caller would then run -- the size word survives truncation whenever the head
 * does, so use it.
 *
 *   size word < 12                 -> pre-size-field payload           PV_NO_TRAILER
 *   size word > avail_len          -> truncated image                 PV_ERR_LENGTH
 *   size word == avail_len         -> old format, no trailer          PV_NO_TRAILER
 *   avail_len - size word != 40    -> truncated trailer / junk        PV_ERR_LENGTH
 *   no "GX9S" at size word         -> old format + trailing bytes     PV_NO_TRAILER
 */
int payload_seal_read(const void *base, unsigned avail_len, payload_seal_info *out)
{
    unsigned hdr;

    if (base == (const void *)0 || avail_len < 12u)
        return PV_ERR_ARG;
    if (pv_get32(base, 0) != PV_GXLD_MAGIC)
        return PV_ERR_MAGIC;
    hdr = pv_get32(base, 4);
    if (hdr < 12u)
        return PV_NO_TRAILER;
    if (hdr > avail_len)
        return PV_ERR_LENGTH;
    if (hdr == avail_len)
        return PV_NO_TRAILER;
    if (avail_len - hdr != PV_TRAILER_SIZE)
        return PV_ERR_LENGTH;
    if (pv_get32(base, hdr) != PV_SEAL_MAGIC)
        return PV_NO_TRAILER;

    {
        /* fields, offsets from the start of the trailer */
        unsigned fmt = pv_get16(base, hdr + 0x04u);
        unsigned abi = pv_get16(base, hdr + 0x06u);
        unsigned fw = pv_get32(base, hdr + 0x08u);
        unsigned plen = pv_get32(base, hdr + 0x0Cu);
        unsigned crc = pv_get32(base, hdr + 0x10u);
        unsigned flags = pv_get32(base, hdr + 0x14u);
        unsigned r0 = pv_get32(base, hdr + 0x18u);
        unsigned r1 = pv_get32(base, hdr + 0x1Cu);
        unsigned plo = pv_get32(base, hdr + 0x20u);
        unsigned phi = pv_get32(base, hdr + 0x24u);
        if (plen != hdr)
            return PV_ERR_LENGTH;
        if (out != (payload_seal_info *)0) {
            out->fmt = fmt; out->abi = abi; out->fw_ver = fw; out->payload_len = plen;
            out->crc = crc; out->flags = flags; out->reserved0 = r0; out->reserved1 = r1;
            out->pad_lo = plo; out->pad_hi = phi;
        }
    }
    return PV_OK;
}

int payload_verify(const void *base, unsigned len_in_header, unsigned avail_len)
{
    payload_seal_info si;
    int rc;

    if (base == (const void *)0 || avail_len < 12u)
        return PV_ERR_ARG;
    if (pv_get32(base, 0) != PV_GXLD_MAGIC)
        return PV_ERR_MAGIC;
    /* The loader never hands over more than 1 MiB (fs_read is capped there), so this only fires
     * for a PC-side/model caller.  It exists so the C verdict and kit/payload_seal.py agree on
     * such a file instead of the camera silently reading a trailer-less prefix. */
    if (avail_len > PV_LOADER_MAX)
        return PV_ERR_TOO_BIG;
    /* The caller's view of the image length and the image's own size word must agree; a stale
     * or truncated header struct is itself a reason not to run. */
    if (pv_get32(base, 4) != len_in_header)
        return PV_ERR_LENGTH;

    rc = payload_seal_read(base, avail_len, &si);
    if (rc != PV_OK)
        return rc;                      /* PV_NO_TRAILER (1) or a concrete structural error */

    /* Structural checks before the only O(n) step.  Order is the contract with the PC tool. */
    if (si.fmt != PV_FMT)
        return PV_ERR_FORMAT;
    if (si.reserved0 != 0u || si.reserved1 != 0u || si.pad_lo != 0u || si.pad_hi != 0u)
        return PV_ERR_RESERVED;
    if (si.abi != PAYLOAD_ABI_EXPECTED)
        return PV_ERR_ABI;
    if ((si.flags & ~PV_FLAG_KNOWN) != 0u)
        return PV_ERR_FLAGS;            /* undefined bits: fail closed, never guess */
    if ((si.flags & PV_FLAG_FW_EXACT) != 0u && si.fw_ver != PAYLOAD_FW_EXPECTED)
        return PV_ERR_FW_VER;
    if (pv_crc32(base, si.payload_len) != si.crc)
        return PV_ERR_CRC;
    /* PV_FLAG_READONLY is a declaration for the caller, not something this function can enforce;
     * read it with payload_seal_read() if the payload's own policy depends on it. */
    return PV_OK;
}

/* (No payload_verify_strerror: clang re-synthesises the if-chain as a 12-entry jump table of
 * absolute pointers in .data.rel.ro -- 48 B plus relocations -- and a payload that does not run
 * the __data_load -> __data_start copy would take a bad pointer.  The verdict is a number; the
 * code table lives in payload_verify.h and in the report.  This keeps the whole object
 * read-only: no writable data, no relocation except the intra-object calls.) */

/* ============================================================================
 * payload_verify_selftest -- prove the checker itself, on the camera's compiler and flags
 *
 * 19 checks; returns the number that failed (0 = all good).  It builds a 72-byte sealed image in
 * its own static buffer (8-byte GXLD head + 24-byte body + 40-byte trailer), verifies it, then
 * breaks one field at a time -- CRC, length, magic, fmt, ABI, flags, fw, reserved, pad, NULL.
 * The CRC known-answer vector is checked first: without it the synthetic trailer would only be
 * testing the CRC against itself.
 * ==========================================================================*/
#ifndef PAYLOAD_VERIFY_NO_SELFTEST

#define PV_ST_BODY   24u
#define PV_ST_IMAGE  (8u + PV_ST_BODY)          /* 32 */
#define PV_ST_TOTAL  (PV_ST_IMAGE + PV_TRAILER_SIZE)  /* 72 */

static unsigned char pv_st_buf[PV_ST_TOTAL + 8u];

static void pv_put16(unsigned char *b, unsigned v)
{
    b[0] = (unsigned char)(v & 0xFFu);
    b[1] = (unsigned char)((v >> 8) & 0xFFu);
}

static void pv_put32(unsigned char *b, unsigned v)
{
    b[0] = (unsigned char)(v & 0xFFu);
    b[1] = (unsigned char)((v >> 8) & 0xFFu);
    b[2] = (unsigned char)((v >> 16) & 0xFFu);
    b[3] = (unsigned char)((v >> 24) & 0xFFu);
}

static void pv_st_build(void)
{
    unsigned char *b = pv_st_buf;
    unsigned i;
    for (i = 0; i < PV_ST_TOTAL; i++)
        b[i] = 0;
    /* GXLD head: magic, size word (the image only), entry at +8 */
    b[0] = 'G'; b[1] = 'X'; b[2] = 'L'; b[3] = 'D';
    pv_put32(b + 4, PV_ST_IMAGE);
    pv_put32(b + 8, 0x00A13009u);
    for (i = 12; i < PV_ST_IMAGE; i++)
        b[i] = (unsigned char)(i * 7u + 3u);
    /* trailer at PV_ST_IMAGE */
    b[PV_ST_IMAGE + 0] = 'G'; b[PV_ST_IMAGE + 1] = 'X';
    b[PV_ST_IMAGE + 2] = '9'; b[PV_ST_IMAGE + 3] = 'S';
    pv_put16(b + PV_ST_IMAGE + 0x04u, PV_FMT);
    pv_put16(b + PV_ST_IMAGE + 0x06u, PAYLOAD_ABI_EXPECTED);
    pv_put32(b + PV_ST_IMAGE + 0x08u, PAYLOAD_FW_EXPECTED);
    pv_put32(b + PV_ST_IMAGE + 0x0Cu, PV_ST_IMAGE);
    pv_put32(b + PV_ST_IMAGE + 0x10u, pv_crc32(b, PV_ST_IMAGE));
    /* flags/reserved/pad stay zero */
}

static void pv_st_set32(unsigned off, unsigned v) { pv_put32(pv_st_buf + off, v); }
static void pv_st_set16(unsigned off, unsigned v) { pv_put16(pv_st_buf + off, v); }

int payload_verify_selftest(void)
{
    unsigned fails = 0;
    const void *b = (const void *)pv_st_buf;
    unsigned tr = PV_ST_IMAGE;          /* trailer offset */

    /* 1-2: CRC known-answer vectors -- independent of everything below */
    if (pv_crc32("123456789", 9) != 0xCBF43926u)
        fails++;
    if (pv_crc32("", 0) != 0u)
        fails++;

    pv_st_build();
    /* 3: a well-formed sealed image passes */
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_OK)
        fails++;
    /* 4: one body byte flipped -> CRC */
    pv_st_buf[14] ^= 0x40u;
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_CRC)
        fails++;
    pv_st_buf[14] ^= 0x40u;
    /* 5: verify is pure -- the buffer it just read is back to passing */
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_OK)
        fails++;
    /* 6: old format (no trailer, exact length) */
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_IMAGE) != PV_NO_TRAILER)
        fails++;
    /* 7: truncated image (size word says more than was read) */
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_IMAGE - 1u) != PV_ERR_LENGTH)
        fails++;
    /* 8: trailer truncated */
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL - 1u) != PV_ERR_LENGTH)
        fails++;
    /* 9: caller's size word disagrees with the image */
    if (payload_verify(b, PV_ST_IMAGE + 4u, PV_ST_TOTAL) != PV_ERR_LENGTH)
        fails++;
    /* 10: not a GXLD image */
    pv_st_buf[0] = 'g';
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_MAGIC)
        fails++;
    pv_st_buf[0] = 'G';
    /* 11: trailer fmt */
    pv_st_set16(tr + 0x04u, 2u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_FORMAT)
        fails++;
    pv_st_set16(tr + 0x04u, PV_FMT);
    /* 12: ABI */
    pv_st_set16(tr + 0x06u, PAYLOAD_ABI_EXPECTED + 1u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_ABI)
        fails++;
    pv_st_set16(tr + 0x06u, PAYLOAD_ABI_EXPECTED);
    /* 13: fw mismatch is only fatal when bit0 demands it */
    pv_st_set32(tr + 0x08u, PAYLOAD_FW_EXPECTED + 1u);
    pv_st_set32(tr + 0x14u, PV_FLAG_FW_EXACT);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_FW_VER)
        fails++;
    pv_st_set32(tr + 0x14u, 0u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_OK)
        fails++;
    pv_st_set32(tr + 0x08u, PAYLOAD_FW_EXPECTED);
    /* 14: unknown flag bit */
    pv_st_set32(tr + 0x14u, 0x80000000u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_FLAGS)
        fails++;
    pv_st_set32(tr + 0x14u, 0u);
    /* 15: reserved word, then pad, then a corrupted CRC field, then NULL */
    pv_st_set32(tr + 0x18u, 1u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_RESERVED)
        fails++;
    pv_st_set32(tr + 0x18u, 0u);
    pv_st_set32(tr + 0x24u, 1u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_RESERVED)
        fails++;
    pv_st_set32(tr + 0x24u, 0u);
    pv_st_set32(tr + 0x10u, pv_get32(b, tr + 0x10u) ^ 1u);
    if (payload_verify(b, PV_ST_IMAGE, PV_ST_TOTAL) != PV_ERR_CRC)
        fails++;
    if (payload_verify((const void *)0, 0u, 0u) != PV_ERR_ARG)
        fails++;

    pv_st_build();                      /* leave the buffer in a known-good state */
    return (int)fails;
}

#endif /* PAYLOAD_VERIFY_NO_SELFTEST */
