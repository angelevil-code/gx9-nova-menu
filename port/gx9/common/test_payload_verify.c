/* ============================================================================
 * port/gx9/common/test_payload_verify.c -- ARM-side test driver for payload_verify.c
 *
 * This object is NOT part of any shipped payload.  test_payload_verify_unicorn.py compiles it
 * together with payload_verify.c at 0x00B00000, loads the flat image into unicorn, and calls
 *
 *     payload_verify_test_main(sealed_sample, total_len) -> bitmask
 *
 * with a REAL sealed payload (kit/payload_seal.py applied to out/GX9LDR_HOOKDRAW.BIN) planted at
 * that address.  Every mutation is applied to the sample, checked, and restored, so the caller's
 * bytes are unchanged when this returns -- which is itself one of the assertions.
 *
 * Bit i set = check i passed.  A cleared bit is a failed check; the Python side names them and
 * fails the run.  Using a bitmask instead of printing keeps the driver's own footprint tiny and
 * makes partial failure visible (the camera can only return numbers anyway).
 * ==========================================================================*/
#include "payload_verify.h"

#define PV_T_BIT(n) (1u << (n))

/* byte-wise access (same convention as payload_verify.c: no alignment requirement) */
static unsigned t_get32(const void *b, unsigned off)
{
    const unsigned char *p = (const unsigned char *)b + off;
    return (unsigned)p[0] | ((unsigned)p[1] << 8) | ((unsigned)p[2] << 16) | ((unsigned)p[3] << 24);
}

static unsigned t_get16(const void *b, unsigned off)
{
    const unsigned char *p = (const unsigned char *)b + off;
    return (unsigned)p[0] | ((unsigned)p[1] << 8);
}

static void t_put16(void *b, unsigned off, unsigned v)
{
    unsigned char *p = (unsigned char *)b + off;
    p[0] = (unsigned char)(v & 0xFFu);
    p[1] = (unsigned char)((v >> 8) & 0xFFu);
}

static void t_put32(void *b, unsigned off, unsigned v)
{
    unsigned char *p = (unsigned char *)b + off;
    p[0] = (unsigned char)(v & 0xFFu);
    p[1] = (unsigned char)((v >> 8) & 0xFFu);
    p[2] = (unsigned char)((v >> 16) & 0xFFu);
    p[3] = (unsigned char)((v >> 24) & 0xFFu);
}

/* run payload_verify and OR bit n when it returns `want` */
#define PV_T_EXPECT(n, args, want) do { if (payload_verify args == (want)) mask |= PV_T_BIT(n); } while (0)

int payload_verify_test_main(const void *sealed, unsigned total_len)
{
    unsigned mask = 0u;
    unsigned hdr = t_get32(sealed, 4);
    unsigned tr = hdr;
    unsigned save32, savew;   /* 32-bit words saved for restore */
    unsigned char save8;

    /* 0. the real sample: header says what it is, file is header+trailer, verdict is PASS */
    if (total_len == hdr + PV_TRAILER_SIZE && t_get32(sealed, 0) == PV_GXLD_MAGIC &&
        payload_verify(sealed, hdr, total_len) == PV_OK)
        mask |= PV_T_BIT(0);
    /* 1. idempotent: a second run is still PASS (verify keeps no state) */
    PV_T_EXPECT(1, (sealed, hdr, total_len), PV_OK);
    /* 2. one byte flipped at the very end of the code -> CRC */
    save8 = ((unsigned char *)sealed)[hdr - 1u];
    ((unsigned char *)sealed)[hdr - 1u] ^= 0x01u;
    PV_T_EXPECT(2, (sealed, hdr, total_len), PV_ERR_CRC);
    ((unsigned char *)sealed)[hdr - 1u] = save8;
    /* 3. one byte flipped in the middle of the code -> CRC */
    save8 = ((unsigned char *)sealed)[hdr / 2u];
    ((unsigned char *)sealed)[hdr / 2u] ^= 0x80u;
    PV_T_EXPECT(3, (sealed, hdr, total_len), PV_ERR_CRC);
    ((unsigned char *)sealed)[hdr / 2u] = save8;
    /* 4. one byte short (trailer truncated) -> length */
    PV_T_EXPECT(4, (sealed, hdr, total_len - 1u), PV_ERR_LENGTH);
    /* 5. image only, no trailer -> old format (policy value 1, not a hard failure) */
    PV_T_EXPECT(5, (sealed, hdr, hdr), PV_NO_TRAILER);
    /* 6. not a GXLD image (case flip of the magic) */
    save8 = ((unsigned char *)sealed)[3];
    ((unsigned char *)sealed)[3] = (unsigned char)(save8 ^ 0x20u);
    PV_T_EXPECT(6, (sealed, hdr, total_len), PV_ERR_MAGIC);
    ((unsigned char *)sealed)[3] = save8;
    /* 7. trailer magic destroyed -> indistinguishable from an unsealed image -> 1 */
    save8 = ((unsigned char *)sealed)[tr + 1u];
    ((unsigned char *)sealed)[tr + 1u] = (unsigned char)(save8 ^ 0x01u);
    PV_T_EXPECT(7, (sealed, hdr, total_len), PV_NO_TRAILER);
    ((unsigned char *)sealed)[tr + 1u] = save8;
    /* 8. ABI */
    savew = t_get16(sealed, tr + 0x06u);
    t_put16((void *)sealed, tr + 0x06u, savew + 1u);
    PV_T_EXPECT(8, (sealed, hdr, total_len), PV_ERR_ABI);
    t_put16((void *)sealed, tr + 0x06u, savew);
    /* 9. firmware mismatch is fatal when flag bit0 demands an exact match */
    save32 = t_get32(sealed, tr + 0x08u);
    savew = t_get32(sealed, tr + 0x14u);
    t_put32((void *)sealed, tr + 0x08u, save32 + 1u);
    t_put32((void *)sealed, tr + 0x14u, PV_FLAG_FW_EXACT);
    PV_T_EXPECT(9, (sealed, hdr, total_len), PV_ERR_FW_VER);
    /* 10. ... and only advisory without bit0 */
    t_put32((void *)sealed, tr + 0x14u, 0u);
    PV_T_EXPECT(10, (sealed, hdr, total_len), PV_OK);
    t_put32((void *)sealed, tr + 0x08u, save32);
    t_put32((void *)sealed, tr + 0x14u, savew);
    /* 11. an undefined flag bit is a fail-closed condition, never ignored */
    save32 = t_get32(sealed, tr + 0x14u);
    t_put32((void *)sealed, tr + 0x14u, save32 | 0x80000000u);
    PV_T_EXPECT(11, (sealed, hdr, total_len), PV_ERR_FLAGS);
    t_put32((void *)sealed, tr + 0x14u, save32);
    /* 12. trailer format version */
    savew = t_get16(sealed, tr + 0x04u);
    t_put16((void *)sealed, tr + 0x04u, 2u);
    PV_T_EXPECT(12, (sealed, hdr, total_len), PV_ERR_FORMAT);
    t_put16((void *)sealed, tr + 0x04u, savew);
    /* 13. reserved word */
    save32 = t_get32(sealed, tr + 0x18u);
    t_put32((void *)sealed, tr + 0x18u, 1u);
    PV_T_EXPECT(13, (sealed, hdr, total_len), PV_ERR_RESERVED);
    t_put32((void *)sealed, tr + 0x18u, save32);
    /* 14. trailer pad byte */
    save8 = ((unsigned char *)sealed)[tr + 0x20u];
    ((unsigned char *)sealed)[tr + 0x20u] = 1u;
    PV_T_EXPECT(14, (sealed, hdr, total_len), PV_ERR_RESERVED);
    ((unsigned char *)sealed)[tr + 0x20u] = save8;
    /* 15. CRC field */
    save32 = t_get32(sealed, tr + 0x10u);
    t_put32((void *)sealed, tr + 0x10u, save32 ^ 1u);
    PV_T_EXPECT(15, (sealed, hdr, total_len), PV_ERR_CRC);
    t_put32((void *)sealed, tr + 0x10u, save32);
    /* 16. caller's size word disagrees with the image */
    PV_T_EXPECT(16, (sealed, hdr + 1u, total_len), PV_ERR_LENGTH);
    /* 17. NULL base */
    PV_T_EXPECT(17, ((const void *)0, 0u, 0u), PV_ERR_ARG);
    /* 18. shorter than the loader's own minimum */
    PV_T_EXPECT(18, (sealed, hdr, 11u), PV_ERR_ARG);
    /* 19. the checker checks itself */
    if (payload_verify_selftest() == 0)
        mask |= PV_T_BIT(19);
    /* 20. more bytes than the loader can ever deliver (>1 MiB) is refused outright */
    PV_T_EXPECT(20, (sealed, hdr, PV_LOADER_MAX + 1u), PV_ERR_TOO_BIG);
    /* 21..31 unused; returning only the bits above keeps the contract obvious */

    return (int)mask;
}
