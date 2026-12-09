/* fuse.c -- navv15: the crash-loop fuse (see fuse.h for the whole contract and the file layout).
 *
 * This file owns exactly one thing: the 64-byte card file A:\GX9BOOT.RUN.  It never touches
 * firmware memory, never composes a frame and never logs; that is why it can be called from the
 * first half of entry() without weakening the "zero writes before the gates" property.
 *
 * A note on the two file calls: p_file_read()/p_file_write() are plat_gx9.c's implementations of
 * NOVA's fw.c contract (fs_open/read/write/close).  p_file_write() opens with (mode 1, access 1)
 * which TRUNCATES, writes and CLOSES -- the close is the fsync this card filesystem has to offer
 * (gx9.h has no fs_sync entry).  A close that did not land would be invisible through the
 * write() return value alone, which is exactly why every write below is followed by a fresh
 * read-back instead of trusting the return value.
 */
#include "fuse.h"

static u8  frec[FUSE_LEN];           /* the record image                              */
static u32 f_boot, f_fail, f_stage, f_seq;
static u32 f_probe_rc, f_writes, f_last_rc;

/* ---- little-endian accessors.  The payload runs on a little-endian A7, but the layout is pinned
 * ---- by the Python tests byte by byte, so the code spells it out instead of casting. ---- */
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

/* ---- CRC-32/ISO-HDLC (the zlib crc32): reflected, poly 0xEDB88320, init/final xor 0xFFFFFFFF.
 * ---- Written as a bitwise loop on purpose: no 1 KiB table, no libc symbol the freestanding build
 * ---- does not link.
 * ----
 * ---- optnone IS LOAD-BEARING, not a style choice: at -O1 clang folds this loop into a 256-entry
 * ---- lookup table in a 16-byte-aligned .rodata..L.crctable, which raises the ALIGNMENT OF THE
 * ---- WHOLE .text OUTPUT SECTION to 16 -- and the linker then starts .text at 0x00A13010 instead of
 * ---- 0x00A13008, so `entry` no longer sits at the address the loader calls (base+8, the GXLD
 * ---- header is 8 B).  The build refuses on entry != 0x00A13008; this attribute is why it stays
 * ---- put.  (Measured: without it the first 8 bytes of the image become padding.) ---- */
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
 * the record itself
 * ========================================================================= */
static void fuse_pack(u8 *p)
{
    u32 i;
    for (i = 0; i < FUSE_LEN; i++) p[i] = 0u;
    f_wr32(p + 0x00, FUSE_MAGIC);
    f_wr16(p + 0x04, FUSE_VERSION);
    f_wr16(p + 0x06, f_boot);
    f_wr16(p + 0x08, f_fail);
    f_wr16(p + 0x0a, f_stage);
    f_wr32(p + 0x0c, f_seq);
    f_wr32(p + 0x10, crc32_ieee(p, 0x10u));
    /* +0x14..+0x3f are already zero from the loop above */
}

/* Is a 64-byte image a valid record?  Every field the file claims is judged, and a stage outside
 * 0..4 is corruption too: a bogus stage must not be able to look like "not ARMED" and skip the
 * accounting in fuse_probe(). */
static u32 fuse_valid(const u8 *p)
{
    if (f_rd32(p + 0x00) != FUSE_MAGIC) return 0u;
    if (f_rd16(p + 0x04) != FUSE_VERSION) return 0u;
    if (f_rd16(p + 0x0a) > (u16)FUSE_STAGE_MAX) return 0u;
    if (f_rd32(p + 0x10) != crc32_ieee(p, 0x10u)) return 0u;
    return 1u;
}

/* Write the current record, then read it back and compare all FUSE_LEN bytes.
 * FUSE_WR_OK means "the card really holds these bytes now". */
static u32 fuse_write(void)
{
    u8 want[FUSE_LEN];
    u8 got[FUSE_LEN];
    int n;
    u32 i;

    fuse_pack(want);
    f_writes++;
    n = p_file_write(FUSE_PATH, want, FUSE_LEN);
    if (n != (int)FUSE_LEN) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    /* The read-back is not paranoia: this card's fs_write has no fsync, and a write-protected
     * adapter or a full filesystem can accept the open and then drop the data.  A flight that
     * cannot prove the ARMED bytes are on the card must not install a hook. */
    n = p_file_read(FUSE_PATH, got, FUSE_LEN);
    if (n != (int)FUSE_LEN) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    for (i = 0; i < FUSE_LEN; i++) {
        if (got[i] != want[i]) { f_last_rc = FUSE_WR_FAIL; return FUSE_WR_FAIL; }
    }
    f_last_rc = FUSE_WR_OK;
    return FUSE_WR_OK;
}

/* ===========================================================================
 * public API
 * ========================================================================= */
void fuse_reset(void)
{
    u32 i;
    for (i = 0; i < FUSE_LEN; i++) frec[i] = 0u;
    f_boot = 0u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = 0u;
    f_probe_rc = FUSE_RC_FRESH; f_writes = 0u; f_last_rc = FUSE_WR_OK;
}

u32 fuse_probe(void)
{
    int n;
    u32 rc;

    n = p_file_read(FUSE_PATH, frec, FUSE_LEN);
    if (n < 0) {
        /* no file (or no openable file): a brand-new card.  Nothing to account for. */
        rc = FUSE_RC_FRESH;
        f_boot = 0u; f_fail = 0u; f_stage = FUSE_STAGE_NONE; f_seq = 0u;
    } else if (n != (int)FUSE_LEN || !fuse_valid(frec)) {
        /* PRESENT BUT UNUSABLE -> conservative: pretend the last three flights all failed, so this
         * flight installs nothing.  A torn write, a wrong magic, a CRC mismatch and a short file
         * all land here; so does a file that was never written by us. */
        rc = FUSE_RC_CORRUPT;
        f_boot = 0u; f_fail = FUSE_FAIL_LIMIT; f_stage = FUSE_STAGE_NONE; f_seq = 0u;
    } else {
        rc = FUSE_RC_OK;
        f_boot = f_rd16(frec + 0x06);
        f_fail = f_rd16(frec + 0x08);
        f_stage = f_rd16(frec + 0x0a);
        f_seq = f_rd32(frec + 0x0c);
        /* ACCOUNTING FOR THE PREVIOUS FLIGHT, before this one is counted:
         *   ARMED  -> it armed and never reached READY: it crashed (or lost power). fail++.
         *   READY  -> it reached the menu: the counter is cleared.
         *   others -> nothing was armed, nothing to charge. */
        if (f_stage == FUSE_STAGE_ARMED) {
            if (f_fail < 0xFFFFu) f_fail++;
        } else if (f_stage == FUSE_STAGE_READY) {
            f_fail = 0u;
        }
    }
    if (f_boot < 0xFFFFu) f_boot++;      /* this boot, counted whether or not it will arm */
    f_probe_rc = rc;
    return rc;
}

u32 fuse_fail_limit_hit(void)
{
    if (f_probe_rc == FUSE_RC_CORRUPT) return 1u;
    return (f_fail >= FUSE_FAIL_LIMIT) ? 1u : 0u;
}

u32 fuse_arm(void)
{
    f_stage = FUSE_STAGE_ARMED;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    return fuse_write();
}

u32 fuse_ready(void)
{
    f_stage = FUSE_STAGE_READY;
    f_fail = 0u;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    return fuse_write();
}

u32 fuse_stage_force(u32 stage)
{
    f_stage = stage;
    if (f_seq < 0xFFFFFFFFu) f_seq++;
    return fuse_write();
}

void fuse_stage_set(u32 stage) { f_stage = stage; }

u32 fuse_boot(void)      { return f_boot; }
u32 fuse_fail(void)      { return f_fail; }
u32 fuse_stage(void)     { return f_stage; }
u32 fuse_seq(void)       { return f_seq; }
u32 fuse_probe_rc(void)  { return f_probe_rc; }
u32 fuse_writes(void)    { return f_writes; }
u32 fuse_last_rc(void)   { return f_last_rc; }

u32 fuse_card_file_present(const char *path)
{
    /* one byte is enough: fs_open(2,0) succeeding is the whole test (a zero-length file still
     * returns 0 from fs_read, and p_file_read only returns < 0 when the open failed). */
    u8 one = 0u;
    int n = p_file_read(path, &one, FUSE_SAFE_LEN);
    return (n >= 0) ? 1u : 0u;
}
