/* ============================================================================
 * port/gx9/payload_ramdiff.c -- GX9 multi-state RAM dump payload ("差分 dump")
 *
 * WHAT THIS IS
 *   The payload that sits in a:\GX9LDR.BIN.  The flashed loader stub copies that
 *   file to 0x00A13000, checks the "GXLD" magic (bytes 0..3), cleans the caches
 *   and calls  entry = base + 8  (Thumb) with r0 = loader_status (0x03E9F100).
 *   Everything below is code that runs *inside the loader call*, i.e. during the
 *   card-mount event of the firmware, before the rest of the system is told the
 *   card is ready (reports/loader-hook.md 1.3).  That timing is the whole point:
 *   the dump is sampled at the same point of the same event in every state, so
 *   event-local noise cancels in the differential.
 *
 * PROTOCOL  (all names are 8.3 -- a:\GX9RAM.BIN already proved 8.3 on this camera;
 *            GX9RAM<N>.BIN / GX9RAM<N>R.BIN / GX9RAM<N>D.BIN are <= 8 chars base)
 *
 *   card file              effect
 *   ---------------------  ---------------------------------------------------
 *   a:\STATE.TXT  absent   one read-only open, then return.  Nothing is written.
 *                 "0"      CANARY: write a:\GX9TRIG.TXT (32 B), read no RAM.
 *                          This is the T0 test "does a card mount while the
 *                          camera is running run the loader at all?" -- if the
 *                          file appears, runtime states (playback/menu/video)
 *                          are reachable; if it does not, only boot-time
 *                          states are (see reports/diff-dump.md 2).
 *                 "1".."8" dump to a:\GX9RAM<N>.BIN
 *                 "1R".."8R" second run of the same state -> a:\GX9RAM<N>R.BIN
 *                          (run-to-run noise floor, reports/diff-dump.md 5.4)
 *                 "<N>D"   DEEP plan (base blocks + mirror/menu overflow) ->
 *                          a:\GX9RAM<N>D.BIN; unverified ranges, opt-in
 *                 "<N>P"   deep + repeat
 *   a:\GX9RAM<N>[R|D|P].BIN  GXRM v1: 16 B header + per block (addr u32,len u32,
 *                          len bytes).  Layout identical to out/ramdump/GX9RAM.BIN
 *                          except for the header word at +12 (see FORMAT below).
 *   a:\GX9RAM<N>[R|D|P].RUN  trip file, written BEFORE the first RAM read
 *   a:\GX9RAM<N>[R|D|P].LOG  one line written only on success:
 *                          "GXRM2 st=.. fl=.. blk=../.. byt=.. try=.. st=0"
 *   a:\GX9RAM<N>[R|D|P].ERR  same line with st=1 if the dump stopped early
 *                          (never truncated into the .LOG, see step 6 below)
 *
 * FORMAT (little endian, identical to out/ramdump/GX9RAM.BIN except +12)
 *   +0  'G','X','R','M'            +4  version  = 1 (u32)
 *   +8  block_count  (u32)         +12 meta     (u32)
 *       meta = 0x53 'S' tag << 24 | state << 16 | flags << 8 | tries
 *       flags bit0 = DEEP plan, bit1 = repeat run.  meta == 0 means "unlabelled"
 *       (this is what the old payload left there: it wrote plan_crc = 0 and never
 *       filled it in -- out/ramdump/GX9RAM.BIN has +12 == 0).
 *   +16 per block: addr u32 | len u32 | len bytes of RAM
 *   Port/gx9/diff_analyze.py reads both the labelled and the old unlabelled dump;
 *   port/gx9/analyze_ramdump.py still parses this file (it only prints +12).
 *
 * FAIL-SAFE RULES (project red lines: only read RAM, only write the card)
 *   - RAM is only ever read.  The only writes are FAT files on the card.
 *   - No flash / EEPROM access, no 0x70 opcode, no 0x40000000, no RAM write.
 *   - Marker absent  -> exactly ONE read-only open; no create/write/delete.
 *   - Marker garbage -> return without touching anything else.
 *   - Trip file is created BEFORE the first RAM read.  If a read hits an
 *     unmapped page the camera may reboot with the card still inserted; on the
 *     next mount the trip file makes the payload return immediately, so one bad
 *     address can never become an endless reboot loop.  Retry = delete the .RUN
 *     file on a PC.
 *   - The marker itself is NOT deleted: the old design deleted it to break the
 *     reboot loop, which needs fs_remove (0x040E5AA2).  The trip file does the
 *     same job using only fs_open/fs_read/fs_write/fs_close -- the calls the
 *     task guarantees.  Consequence: with STATE.TXT still on the card every
 *     mount re-enters the payload, sees the trip file and returns at once (one
 *     read-only open, no RAM read, no write).
 *   - A state that has already been attempted is skipped: this keeps a bad
 *     block from being retried by itself, and lets the operator decide (delete
 *     .RUN) when to try again.
 *   - Every fs_* return value is checked; a short write is retried from where it
 *     stopped; any error stops the dump and is recorded in .ERR (st=1; .LOG is
 *     only ever written on success, so a failed final write cannot destroy a
 *     previous result).
 *   - No long blocking: no dly_tsk, no polling loop.  Worst case is the time to
 *     write the plan (~432 KiB base / ~2.6 MiB deep).
 *
 * BUILD (tools/llvm; the .ld is the existing port/gx9/payload_ramdump.ld)
 *   clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -Os -ffreestanding \
 *         -fno-builtin -fno-stack-protector -fno-asynchronous-unwind-tables \
 *         -c port/gx9/payload_ramdiff.c -o ramdiff.o
 *   ld.lld -T port/gx9/payload_ramdump.ld ramdiff.o -o ramdiff.elf
 *   llvm-objcopy -O binary ramdiff.elf ramdiff.raw
 *   (then prepend the 8-byte "GXLD" + 0 loader header -> out/GX9LDR_RAMDIFF.BIN)
 *   See reports/diff-dump.md 7 for the exact commands and the checks that run on
 *   the resulting image (entry at +8, first image word, call targets, no 0x70).
 * ==========================================================================*/

typedef unsigned int  u32;
typedef unsigned char u8;

typedef struct { u8 raw[0x20]; } fs_file;          /* object filled by fs_open */

/* Firmware file API (port/gx9/sdk/gx9.h, Thumb entries -> call with |1).
 * The addresses are >16 MiB away from the payload, so every call goes through a
 * literal pool + blx (same pattern as port/gx9/payload_hello.S); using a function
 * pointer constant is what makes that happen. */
#define FS_OPEN_ADDR   0x04209A2Cu
#define FS_READ_ADDR   0x04209BEAu
#define FS_WRITE_ADDR  0x04209C28u
#define FS_CLOSE_ADDR  0x04209BDCu

/* 8.3 names (see the protocol table). */
#define MARKER_NAME  "a:\\STATE.TXT"
#define TRIG_NAME    "a:\\GX9TRIG.TXT"

#define CHUNK        8192u          /* bytes per fs_write; the FS wants moderate sizes */
#define META_TAG     0x53000000u    /* 'S' in byte 3 of the meta word (see FORMAT) */
#define HDR_MAGIC    0x4D525847u    /* "GXRM" little endian */
#define CANARY_MAGIC 0x43545847u    /* "GXTC" little endian */
#define BUILD_TAG    0x31464452u    /* "RDF1" little endian = ramdiff format 1 */

struct blk { u32 addr; u32 len; };

/* ---- plans -----------------------------------------------------------------
 * PLAN_BASE is out/ramdump_plan.tsv block for block (13 blocks, 442,368 B).
 * Every one of those ranges has either a real readback in out/ram_reads/ or is a
 * structure proven by the dump (TCB, menu live table, settings shadow).  It is
 * also the set the 4-state experiment in reports/diff-dump.md uses.
 *
 * PLAN_DEEP = base + two contiguous extensions that the RAM analysis asked for
 * (reports/ramdump-analysis.md 6.1 #2 and #3):
 *   block 4 grows 0x05EB0000..0x06000000  (menu live table upper overflow)
 *   block 5 becomes 0x06000000..0x0612B400 (settings mirror front;
 *                 0x1F6xxxx 62 literals + 0x1F5xxxx 11 literals live there)
 * Neither extension has a readback yet -> opt-in only ("<N>D"), abort risk is the
 * operator's call.  Same block count (13), so tooling that assumes 13 blocks
 * still lines up; the block headers differ, so the old plan CRC does not apply.
 */
static const struct blk PLAN_BASE[13] = {
    { 0x03EA2400u, 0x00000400u },   /* settings WB rows                       */
    { 0x03EAF000u, 0x00003C00u },   /* settings shadow (current block)        */
    { 0x03EB5800u, 0x00000400u },   /* settings tail (0x3EB5AA0/AA6)          */
    { 0x05EB0000u, 0x00050000u },   /* menu live table (pages, sub tables)    */
    { 0x0612B000u, 0x00000400u },   /* settings mirror window                 */
    { 0x06137C00u, 0x00000800u },   /* settings mirror window                 */
    { 0x0613B000u, 0x00001400u },   /* settings mirror window                 */
    { 0x061FDC00u, 0x00012C00u },   /* TCB array ('THRD', stride 0x144)       */
    { 0x06219000u, 0x00000400u },   /* key word candidates                    */
    { 0x0621A000u, 0x00000400u },   /* key / mirror window                    */
    { 0x06293C00u, 0x00000400u },   /* pointer-table window                   */
    { 0x0634FC00u, 0x00002000u },   /* mode struct (mode_state.tsv words)     */
    { 0x06352C00u, 0x00000400u },   /* table window                           */
};

static const struct blk PLAN_DEEP[13] = {
    { 0x03EA2400u, 0x00000400u },
    { 0x03EAF000u, 0x00003C00u },
    { 0x03EB5800u, 0x00000400u },
    { 0x05EB0000u, 0x00150000u },   /* menu table + upper overflow to 0x06000000 */
    { 0x06000000u, 0x0012B400u },   /* settings mirror front to 0x0612B400       */
    { 0x06137C00u, 0x00000800u },
    { 0x0613B000u, 0x00001400u },
    { 0x061FDC00u, 0x00012C00u },
    { 0x06219000u, 0x00000400u },
    { 0x0621A000u, 0x00000400u },
    { 0x06293C00u, 0x00000400u },
    { 0x0634FC00u, 0x00002000u },
    { 0x06352C00u, 0x00000400u },
};

/* ---- helper prototypes (definitions go BELOW entry so that entry is the first
 * function emitted into .text and therefore sits at the link address 0x00A13008,
 * which is where the loader branches: base + 8. ---------------------------- */
static int  fs_open_x (fs_file *f, const char *p, int mode, int acc);
static int  fs_read_x (fs_file *f, void *b, u32 n);
static int  fs_write_x(fs_file *f, const void *b, u32 n);
static int  fs_close_x(fs_file *f);
static int  write_all (fs_file *f, const void *p, u32 n);
static int  write_ram (fs_file *f, u32 addr, u32 len);
static void make_name (char *out, int state, int suffix, const char *ext);
static u8  *put_dec   (u8 *p, u32 v);
static void log_run   (fs_file *g, int state, int deep, int rep,
                       u32 done, u32 total, u32 tries, u32 st, int err);

/* ---------------------------------------------------------------------------
 * entry -- called by the loader stub as (int (*)(u32))(base + 9), r0 = status.
 * Always returns 0; the loader stores it in loader_status+8 and ignores it.
 * --------------------------------------------------------------------------- */
int entry(u32 status_ptr)
{
    fs_file f, g;
    u32 mbuf[8];                 /* marker content, u32-aligned scratch       */
    u32 st0 = 0, st1 = 0, st2 = 0;
    char nm[16];
    u32 tries = 0;
    int n, i, state = 0, deep = 0, rep = 0, canary = 0, suffix = 0;
    int in_slot;

    /* r0 is documented as loader_status (0x03E9F100).  Trust it only if it is
     * inside the loader slot: a wrong pointer must not make us read junk. */
    in_slot = (status_ptr >= 0x03E90000u && status_ptr < 0x03EA0000u);
    if (in_slot) {
        st0   = *(volatile u32 *)(status_ptr + 0x00u);   /* loader open_rc   */
        st1   = *(volatile u32 *)(status_ptr + 0x04u);   /* loader bytes_read */
        st2   = *(volatile u32 *)(status_ptr + 0x08u);   /* loader payload ret */
        tries = *(volatile u32 *)(status_ptr + 0x0Cu);   /* mount counter     */
    }

    /* ---- 1. marker.  Absent -> one read-only open, then nothing at all. ---- */
    if (fs_open_x(&f, MARKER_NAME, 2, 0) != 0) return 0;
    n = fs_read_x(&f, mbuf, 24);
    fs_close_x(&f);
    if (n <= 0 || n > 24) return 0;

    for (i = 0; i < n; i++) {
        u8 c = ((const u8 *)mbuf)[i];
        if (c >= '1' && c <= '8')      state = (int)(c - '0');
        else if (c == '0')             canary = 1;
        else if (c == 'D' || c == 'd') deep = 1;
        else if (c == 'R' || c == 'r') rep = 1;
    }
    if (state == 0 && !canary) return 0;      /* unreadable/garbage: do nothing */

    /* ---- 2. canary: proves the trigger, reads no RAM --------------------- */
    if (state == 0) {
        u32 rec[8];
        if (fs_open_x(&f, TRIG_NAME, 1, 1) != 0) return 0;
        rec[0] = CANARY_MAGIC;
        rec[1] = tries;
        rec[2] = st0;
        rec[3] = st1;
        rec[4] = st2;
        rec[5] = (u32)n;
        rec[6] = mbuf[0];
        rec[7] = BUILD_TAG;
        write_all(&f, rec, 32);                /* best effort; file exists anyway */
        fs_close_x(&f);
        return 0;
    }

    /* suffix: 0 = "", 1 = "R", 2 = "D", 3 = "P" (deep repeat) */
    suffix = (deep ? 2 : 0) + (rep ? 1 : 0);

    /* ---- 3. already attempted?  One read-only open, then return ---------- */
    make_name(nm, state, suffix, "RUN");
    if (fs_open_x(&g, nm, 2, 0) == 0) { fs_close_x(&g); return 0; }

    /* ---- 4. output file + header.  Failure here leaves no trip file, so a
     *         later mount retries safely (no RAM has been read yet). -------- */
    make_name(nm, state, suffix, "BIN");
    if (fs_open_x(&f, nm, 1, 1) != 0) return 0;
    {
        const struct blk *plan = deep ? PLAN_DEEP : PLAN_BASE;
        u32 hdr[4];
        u32 total = 0, done_blk = 0, bi;
        int ok = 1;

        hdr[0] = HDR_MAGIC;
        hdr[1] = 1u;                                   /* format version */
        hdr[2] = 13u;                                  /* block count    */
        hdr[3] = META_TAG | ((u32)state << 16) |
                 (((u32)deep | ((u32)rep << 1)) << 8) | (tries & 0xFFu);
        if (write_all(&f, hdr, 16) < 0) { fs_close_x(&f); return 0; }

        /* trip file BEFORE the first RAM read (reboot-loop breaker) */
        make_name(nm, state, suffix, "RUN");
        if (fs_open_x(&g, nm, 1, 1) != 0) { fs_close_x(&f); return 0; }
        write_all(&g, hdr + 3, 4);                     /* record tries/meta */
        fs_close_x(&g);


        /* ---- 5. the dump: read-only RAM -> card ------------------------- */
        for (bi = 0; bi < 13u; bi++) {
            u32 bh[2];
            bh[0] = plan[bi].addr;
            bh[1] = plan[bi].len;
            if (write_all(&f, bh, 8) < 0) { ok = 0; break; }
            if (write_ram(&f, plan[bi].addr, plan[bi].len) < 0) { ok = 0; break; }
            total += plan[bi].len;
            done_blk++;
        }
        fs_close_x(&f);

        /* ---- 6. result file: .LOG on success, .ERR on failure.  Never the
         *         same file for both: opening it truncates, so a failed final
         *         write must not destroy the previous content.  Both are best
         *         effort.  If even that fails, the .RUN trip file is the
         *         evidence that an attempt was made. ---------------------- */
        log_run(&g, state, deep, rep, done_blk, total, tries, ok ? 0u : 1u, ok ? 0 : 1);
    }
    return 0;
}

/* =========================== platform glue =============================== */

static int fs_open_x(fs_file *f, const char *p, int mode, int acc)
{
    return ((int (*)(fs_file *, const char *, int, int))
            (FS_OPEN_ADDR | 1u))(f, p, mode, acc);
}

static int fs_read_x(fs_file *f, void *b, u32 n)
{
    return ((int (*)(fs_file *, void *, u32))(FS_READ_ADDR | 1u))(f, b, n);
}

static int fs_write_x(fs_file *f, const void *b, u32 n)
{
    return ((int (*)(fs_file *, const void *, u32))(FS_WRITE_ADDR | 1u))(f, b, n);
}

static int fs_close_x(fs_file *f)
{
    return ((int (*)(fs_file *))(FS_CLOSE_ADDR | 1u))(f);
}

/* Write n bytes, retrying a short write from the byte where it stopped.
 * Returns 0 or -1 (never a partial success). */
static int write_all(fs_file *f, const void *p, u32 n)
{
    const u8 *b = (const u8 *)p;
    u32 done = 0;
    while (done < n) {
        int w = fs_write_x(f, b + done, n - done);
        if (w <= 0) return -1;
        done += (u32)w;
    }
    return 0;
}

/* Copy len bytes of RAM at addr to the card in CHUNK-sized pieces.  RAM is only
 * read; a short write resumes at addr + w. */
static int write_ram(fs_file *f, u32 addr, u32 len)
{
    while (len) {
        u32 n = (len > CHUNK) ? CHUNK : len;
        int w = fs_write_x(f, (const void *)addr, n);
        if (w <= 0) return -1;
        addr += (u32)w;
        len  -= (u32)w;
    }
    return 0;
}

/* Write the one-line result file a:\GX9RAM<state>[R|D|P].LOG.  Best effort:
 * the return value of every call is ignored on purpose (a broken card must not
 * turn a diagnostic into a fault). */
static void log_run(fs_file *g, int state, int deep, int rep,
                    u32 done, u32 total, u32 tries, u32 st, int err)
{
    char nm[16];
    u8 lb[80];
    u8 *p = lb;
    make_name(nm, state, (deep ? 2 : 0) + (rep ? 1 : 0), err ? "ERR" : "LOG");
    if (fs_open_x(g, nm, 1, 1) != 0) return;
    *p++ = 'G'; *p++ = 'X'; *p++ = 'R'; *p++ = 'M'; *p++ = '2'; *p++ = ' ';
    *p++ = 's'; *p++ = 't'; *p++ = '='; p = put_dec(p, (u32)state);
    *p++ = ' '; *p++ = 'f'; *p++ = 'l'; *p++ = '=';
    p = put_dec(p, (u32)(deep | (rep << 1)));
    *p++ = ' '; *p++ = 'b'; *p++ = 'l'; *p++ = 'k'; *p++ = '='; p = put_dec(p, done);
    *p++ = '/'; p = put_dec(p, 13u);
    *p++ = ' '; *p++ = 'b'; *p++ = 'y'; *p++ = 't'; *p++ = '='; p = put_dec(p, total);
    *p++ = ' '; *p++ = 't'; *p++ = 'r'; *p++ = 'y'; *p++ = '='; p = put_dec(p, tries & 0xFFu);
    *p++ = ' '; *p++ = 's'; *p++ = 't'; *p++ = '='; p = put_dec(p, st);
    *p++ = '\n';
    write_all(g, lb, (u32)(p - lb));
    fs_close_x(g);
}

/* Build "a:\GX9RAM<state>[R|D|P].<ext3>".  Caller supplies char[16].
 * Length: 9 prefix + 1 digit + 0..1 suffix + 1 dot + 3 ext + NUL = 15..16. */
static void make_name(char *out, int state, int suffix, const char *ext)
{
    static const char pre[] = "a:\\GX9RAM";
    int i = 0, k;
    while (pre[i]) { out[i] = pre[i]; i++; }
    out[i++] = (char)('0' + (state & 7));
    if (suffix == 1) out[i++] = 'R';
    else if (suffix == 2) out[i++] = 'D';
    else if (suffix == 3) out[i++] = 'P';
    out[i++] = '.';
    for (k = 0; k < 3; k++) out[i++] = ext[k];
    out[i] = 0;
}

/* Unsigned decimal without division (the GX9 core is not guaranteed to have a
 * hardware divider): find the largest power of ten, then subtract digit times. */
static u8 *put_dec(u8 *p, u32 v)
{
    static const u32 P10[10] = {
        1u, 10u, 100u, 1000u, 10000u, 100000u, 1000000u,
        10000000u, 100000000u, 1000000000u
    };
    int i = 9;
    while (i > 0 && v < P10[i]) i--;
    for (; i >= 0; i--) {
        u32 d = 0;
        while (v >= P10[i]) { v -= P10[i]; d++; }
        *p++ = (u8)('0' + d);
    }
    return p;
}

/* No writable globals on purpose: the image is pure code + const tables, so the
 * loader's dcache_clean(image_len) covers everything the payload reads. */
