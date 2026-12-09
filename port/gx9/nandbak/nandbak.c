/* nandbak.c -- read-only factory-partition backup for the DC-GX9 (MC282, v1.5).
 *
 * WHAT IT DOES
 *   NANDBAK=1 on the card -> for each partition in NB_PLAN (postboot3, the four EEPROM copies,
 *   ninsho_db, eep_net_a/b, wifi_info, nfc_info) call the firmware's OWN logical read
 *
 *       int nand_read_logical(u32 logical_addr, void *dst, u32 len)   @ 0x041FFECE  (Thumb)
 *
 *   compute the IEEE CRC32 of what came back, keep the first 64 bytes, and (FULL=1, default) also
 *   write the raw bytes to one 8.3 file per partition on the card.  The log carries, per block:
 *   name, logical address, length, CRC32 and the 64-byte head -- never the whole block.
 *
 * WHY IT IS SAFE
 *   * It is the only firmware entry in the NAND address window that this image contains, and it is
 *     a READ.  There is no NAND program/erase entry, no camera-memory store, no code patch: the
 *     image has no p_poke*, no probe_store32, no 0x041FFFA4 (logical erase) and no 0x041FFB1A (the
 *     controller command writer that erase calls).  check_nandbak.py asserts the absence by
 *     scanning the symbols AND the machine code; test_nandbak.py proves it at run time with a
 *     write hook over the whole firmware window (0 writes, always).
 *   * fail-closed: every step is bounded.  A non-zero return from the read function, an out-of-range
 *     card request, or the time budget -> one log line and straight to the release path (close the
 *     file, footer, flush, return).  There is no retry loop and no wait on the camera.
 *   * no screen, no hook, no camera RAM: the payload does not install anything and returns.
 *
 * WHAT A FLIGHT LOOKS LIKE
 *   entry(from the card-mount callback) -> init -> read CFG -> header (flush #1) ->
 *   NANDBAK!=1 ? SKIP : settle -> per block: read in 4 KiB chunks, CRC32, head[64], optional file
 *   -> footer (flush #2) -> return.  Two truncate-writes, so a camera reset in the middle still
 *   leaves the header and the plan on the card.
 *
 * LAYOUT: out/GX9LDR_NANDBACKUP.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
 */
#include "plat_gx9.h"
#include "nandbak.h"

/* --------------------------------------------------------------------------- state */
typedef struct {
    u32 nandbak, full, offset, len;
    u32 hold_ms, settle_ms;
    u32 keys, file;
} cfg_t;

static cfg_t cfg;
static char cfgbuf[NB_CFGBUF];
static char logb[NB_LOGBUF];
static u32  logn, logovf, logflushes, logfail;
static u32  why;

static u8  buf[NB_CHUNK];                 /* the read granule (never holds a whole partition) */
static u8  head[NB_HEADLEN];              /* the first 64 bytes of the block being read       */
static u32 headn, crcnow, gotnow, msnow, rcnow;

/* --------------------------------------------------------------------------- the one entry
 * Called through the ODD address: the code at 0x041FFECE is Thumb, so a C function pointer must
 * carry the Thumb bit (PAYLOAD-RULES 9).  -fno-inline keeps this a single call site, which is what
 * the static scan counts: exactly one word in the NAND window, and it is 0x041FFECF. */
static int nb_nand_read(u32 logical, void *dst, u32 len)
{
    return ((int (*)(u32, void *, u32))NAND_READ_FN)(logical, dst, len);
}

/* --------------------------------------------------------------------------- tiny log buffer */
typedef struct { char *p; u32 n; } sbuf;

static void sb_c(sbuf *s, char c)
{
    if (s->n) { s->p[0] = c; s->p++; s->n--; }
}

static void sb_s(sbuf *s, const char *z)
{
    u32 i = 0;
    while (z[i] && s->n) { s->p[0] = z[i]; s->p++; s->n--; i++; }
}

static void sb_d(sbuf *s, u32 v)
{
    char t[11];
    u32 i = 0;
    if (!v) { sb_c(s, '0'); return; }
    while (v && i < 10u) { t[i] = (char)('0' + (v % 10u)); v /= 10u; i++; }
    while (i) { i--; sb_c(s, t[i]); }
}

static void sb_hx(sbuf *s, u32 v, u32 digits)
{
    const char *hexd = "0123456789ABCDEF";
    u32 i;
    for (i = 0; i < digits; i++) {
        u32 sh = (digits - 1u - i) * 4u;
        sb_c(s, hexd[(v >> sh) & 0xFu]);
    }
}

static void sb_h8(sbuf *s, u32 v) { sb_hx(s, v, 8u); }
static void sb_h4(sbuf *s, u32 v) { sb_hx(s, v, 4u); }
static void sb_h2(sbuf *s, u32 v) { sb_hx(s, v, 2u); }

static void sb_bytes(sbuf *s, const u8 *p, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) sb_h2(s, p[i]);
}

static void lg_begin(sbuf *s)
{
    s->p = logb + logn;
    s->n = (logn + 1u < NB_LOGBUF) ? (NB_LOGBUF - 1u - logn) : 0u;
}

static void lg_end(sbuf *s)
{
    logn = (u32)(s->p - logb);
    if (logn >= NB_LOGBUF) { logn = NB_LOGBUF - 1u; logovf = 1u; }
}

/* truncate-write the whole log so far (PAYLOAD-RULES 8: mode 1 truncates, so the file always
 * holds exactly the complete log up to this point) */
static void log_flush(void)
{
    u32 w;
    if (!logn) return;
    logflushes++;
    w = nb_log_write(NB_LOG_PATH, (const u8 *)logb, logn);
    if (w != logn) logfail = 1u;
}

/* --------------------------------------------------------------------------- card config
 * Same grammar as every other payload on this card: 8.3 name, '#' comment, keys case-insensitive,
 * "KEY=" / "KEY =" / "KEY ".  Out-of-range values are IGNORED (the row does not count as a key),
 * which is why the card is validated by port/gx9/check_card_cfg.py before it is given to anyone. */
static int c_upper(int c) { return (c >= 'a' && c <= 'z') ? c - 'a' + 'A' : c; }

static u32 key_match(const char *s, u32 i, const char *k)
{
    u32 n = 0;
    for (;;) {
        int c;
        if (!k[n]) {
            c = (int)(unsigned char)s[i + n];
            if (c == 0 || c == '=' || c == ' ' || c == '\t' || c == '\r' || c == '\n') return n;
            return 0;
        }
        if (c_upper((int)(unsigned char)s[i + n]) != k[n]) return 0;
        n++;
    }
}

static u32 parse_u32(const char *s, u32 i, int *ok)
{
    u32 v = 0, any = 0, hex = 0;
    int d;
    while (s[i] == ' ' || s[i] == '\t') i++;
    if (s[i] == '0' && (s[i + 1] == 'x' || s[i + 1] == 'X')) { hex = 1; i += 2; }
    for (;;) {
        int c = (int)(unsigned char)s[i];
        d = -1;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (hex && c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (hex && c >= 'A' && c <= 'F') d = c - 'A' + 10;
        if (d < 0) break;
        v = v * (hex ? 16u : 10u) + (u32)d;
        any = 1; i++;
    }
    *ok = (int)any;
    return v;
}

static u32 cfg_num(const char *b, u32 i, u32 k, u32 lo, u32 hi, u32 *out)
{
    u32 j = i + k;
    int ok = 0;
    u32 v;
    while (b[j] == ' ') j++;
    if (b[j] == '=') j++;
    while (b[j] == ' ') j++;
    v = parse_u32(b, j, &ok);
    if (!ok || v < lo || v > hi) return 0;
    *out = v;
    return 1;
}

static void cfg_default(void)
{
    cfg.nandbak = 0u;          /* DISARMED unless the card says NANDBAK=1                       */
    cfg.full = 1u;             /* also write the raw partition to its own file                  */
    cfg.offset = 0u;           /* 0 = the whole plan; anything else = one block                 */
    cfg.len = 0u;
    cfg.hold_ms = DEF_HOLD_MS;
    cfg.settle_ms = DEF_SETTLE_MS;
    cfg.keys = 0u; cfg.file = 0u;
}

static int cfg_parse(u32 n)
{
    u32 i, k;
    int got = 0;
    cfgbuf[n] = 0;
    i = 0;
    while (cfgbuf[i]) {
        while (cfgbuf[i] == ' ' || cfgbuf[i] == '\t') i++;
        if (cfgbuf[i] == '#' || cfgbuf[i] == '\r' || cfgbuf[i] == '\n' || cfgbuf[i] == 0) {
            while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
            if (cfgbuf[i]) i++;
            continue;
        }
        if ((k = key_match(cfgbuf, i, "NANDBAK")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.nandbak)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "FULL")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.full)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "OFFSET")) != 0) {
            if (cfg_num(cfgbuf, i, k, NAND_LO, NAND_HI - 1u, &cfg.offset)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "LEN")) != 0) {
            if (cfg_num(cfgbuf, i, k, 1u, 0x01000000u, &cfg.len)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "HOLD")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 60000u, &cfg.hold_ms)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "SETTLE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 60000u, &cfg.settle_ms)) { cfg.keys++; got = 1; }
        }
        while (cfgbuf[i] && cfgbuf[i] != '\n') i++;
        if (cfgbuf[i]) i++;
    }
    return got;
}

static void cfg_load(void)
{
    int n = p_file_read(NB_CFG_PATH, cfgbuf, NB_CFGBUF - 1u);
    if (n > 0) { cfg.file = 1u; (void)cfg_parse((u32)n); return; }
    n = p_file_read(NB_CFG_ALT, cfgbuf, NB_CFGBUF - 1u);
    if (n > 0) { cfg.file = 2u; (void)cfg_parse((u32)n); }
}

/* A single-block request that is not fully usable is a card error, not something to guess at:
 * OFFSET outside the logical window, LEN 0, or OFFSET+LEN past the window -> whole plan. */
static void cfg_clamp(void)
{
    if (cfg.offset) {
        if (!cfg.len) cfg.len = DEF_LEN;
        if (cfg.offset + cfg.len > NAND_HI || cfg.offset + cfg.len < cfg.offset) {
            cfg.offset = 0u;
            cfg.len = 0u;
            why = WHY_RANGE;
        }
    } else {
        cfg.len = 0u;
    }
    if (cfg.hold_ms > 60000u) cfg.hold_ms = 60000u;
    if (cfg.settle_ms > 60000u) cfg.settle_ms = 60000u;
}

/* --------------------------------------------------------------------------- CRC32 (IEEE)
 * zlib.crc32 / the official v1.5 postboot3 value: reflected 0xEDB88320, init 0xFFFFFFFF, final
 * ones-complement.  Table driven (256 x u32 built at run time, so the image does not carry a 1 KiB
 * constant table and the algorithm stays the same eight-line loop). */
static u32 crctab[256];
static u32 crctab_ok;

static void nb_crc_init(void)
{
    u32 i, k, c;
    if (crctab_ok) return;
    for (i = 0; i < 256u; i++) {
        c = i;
        for (k = 0; k < 8u; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
        crctab[i] = c;
    }
    crctab_ok = 1u;
}

static u32 nb_crc32(u32 c, const u8 *p, u32 n)
{
    u32 i;
    for (i = 0; i < n; i++) c = (c >> 8) ^ crctab[(c ^ (u32)p[i]) & 0xFFu];
    return c;
}

/* --------------------------------------------------------------------------- one block
 * returns 1 = read complete (files fine), 2 = read complete but the card file degraded,
 * 0 = the read function failed (flight must stop). */
static int read_block(const nb_blk *b)
{
    u32 done = 0, crc = 0xFFFFFFFFu, t0 = p_ticks();
    int st = 1;

    headn = 0u; gotnow = 0u; msnow = 0u; rcnow = 0;
    if (cfg.full) {
        if (!nb_bak_open(b->file)) st = 2;    /* the read is still worth doing; the log says so */
    }
    while (done < b->len) {
        u32 n = b->len - done;
        int rc;
        if (n > NB_CHUNK) n = NB_CHUNK;
        rc = nb_nand_read(b->logical + done, buf, n);
        if (rc != 0) {
            rcnow = (u32)rc;
            st = 0;
            break;
        }
        crc = nb_crc32(crc, buf, n);
        {
            u32 i;
            for (i = 0; i < n && headn < NB_HEADLEN; i++) {
                head[headn] = buf[i];
                headn++;
            }
        }
        if (st == 1) {
            if (nb_bak_write(buf, n) != (int)n) st = 2;
        }
        done += n;
    }
    nb_bak_close();
    crcnow = ~crc;
    gotnow = done;
    msnow = p_ticks() - t0;
    return st;
}

/* --------------------------------------------------------------------------- log lines */
static void log_addr_plan(void)
{
    sbuf s;
    u32 i, total = 0;
    for (i = 0; i < NB_NBLK; i++) total += NB_PLAN[i].len;
    lg_begin(&s);
    sb_s(&s, "[nand] plan blocks="); sb_d(&s, NB_NBLK);
    sb_s(&s, " bytes="); sb_h8(&s, total);
    sb_s(&s, " gate="); sb_s(&s, NB_PLAN[GATE_IDX].name);
    sb_s(&s, ":"); sb_h8(&s, NB_PLAN[GATE_IDX].logical);
    sb_s(&s, ":"); sb_h8(&s, NB_PLAN[GATE_IDX].len);
    sb_s(&s, ":"); sb_h8(&s, GATE_CRC);
    sb_s(&s, "\n");
    for (i = 0; i < NB_NBLK; i++) {
        sb_s(&s, "[nand] blk "); sb_d(&s, i + 1u); sb_s(&s, " name="); sb_s(&s, NB_PLAN[i].name);
        sb_s(&s, " logical="); sb_h8(&s, NB_PLAN[i].logical);
        sb_s(&s, " len="); sb_h8(&s, NB_PLAN[i].len);
        sb_s(&s, " file="); sb_s(&s, NB_PLAN[i].file + 3);   /* drop "a:\\" */
        sb_s(&s, "\n");
    }
    lg_end(&s);
}

static int hdr_done(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[nand] nandbak=1 v=1 gxld="); sb_h8(&s, p_peek32(0x00A13000u + 4u)); sb_s(&s, "\n");
    sb_s(&s, "[nand] when=entry verdict="); sb_s(&s, cfg.nandbak ? "ARM" : "SKIP");
    sb_s(&s, " patched=0 hooked=0 fn="); sb_h8(&s, NAND_READ_CODE);
    sb_s(&s, " call="); sb_h8(&s, NAND_READ_FN);
    sb_s(&s, " t0="); sb_d(&s, p_ticks());
    sb_s(&s, "\n[nand] cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
    sb_s(&s, " nandbak="); sb_d(&s, cfg.nandbak);
    sb_s(&s, " full="); sb_d(&s, cfg.full);
    sb_s(&s, " offset="); sb_h8(&s, cfg.offset);
    sb_s(&s, " len="); sb_h8(&s, cfg.len);
    sb_s(&s, " hold="); sb_d(&s, cfg.hold_ms);
    sb_s(&s, " settle="); sb_d(&s, cfg.settle_ms);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[nand] lim lo="); sb_h8(&s, NAND_LO);
    sb_s(&s, " hi="); sb_h8(&s, NAND_HI);
    sb_s(&s, " chunk="); sb_h4(&s, NB_CHUNK);
    sb_s(&s, " headlen="); sb_d(&s, NB_HEADLEN);
    sb_s(&s, "\n");
    lg_end(&s);
    return 0;
}

static void log_skip(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[nand] skip=1 reason=0x"); sb_h2(&s, WHY_DISARM);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[nand] done=1 blocks=0 ok=0 fail=0 read=0 why=0x"); sb_h2(&s, WHY_DISARM);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_read(u32 i, const nb_blk *b, int st)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[nand] read "); sb_d(&s, i + 1u);
    sb_s(&s, " name="); sb_s(&s, b->name);
    sb_s(&s, " ok="); sb_d(&s, st ? 1u : 0u);
    sb_s(&s, " crc32="); sb_h8(&s, crcnow);
    sb_s(&s, " got="); sb_h8(&s, gotnow);
    sb_s(&s, " ms="); sb_d(&s, msnow);
    if (!st) { sb_s(&s, " rc=0x"); sb_h8(&s, rcnow); }
    if (st == 2) sb_s(&s, " fwrite=degraded");
    sb_s(&s, "\n[nand] head "); sb_s(&s, b->name); sb_s(&s, "=");
    sb_bytes(&s, head, headn);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_gate(void)
{
    sbuf s;
    u32 match = (crcnow == GATE_CRC) ? 1u : 0u;
    lg_begin(&s);
    sb_s(&s, "[nand] gate name="); sb_s(&s, NB_PLAN[GATE_IDX].name);
    sb_s(&s, " want="); sb_h8(&s, GATE_CRC);
    sb_s(&s, " got="); sb_h8(&s, crcnow);
    sb_s(&s, " match="); sb_d(&s, match);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_done(u32 nblk, u32 ok, u32 fail, u32 total, u32 cut)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[nand] done=1 blocks="); sb_d(&s, nblk);
    sb_s(&s, " ok="); sb_d(&s, ok);
    sb_s(&s, " fail="); sb_d(&s, fail);
    sb_s(&s, " read="); sb_h8(&s, total);
    sb_s(&s, " full="); sb_d(&s, cfg.full);
    sb_s(&s, " cut="); sb_d(&s, cut);
    sb_s(&s, " ovf="); sb_d(&s, logovf);
    sb_s(&s, " logfail="); sb_d(&s, logfail);
    /* +1: this footer is followed by the flight's last truncate-write */
    sb_s(&s, " flushes="); sb_d(&s, logflushes + 1u);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[nand] log="); sb_s(&s, NB_LOG_PATH); sb_s(&s, " bytes="); sb_d(&s, logn);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* --------------------------------------------------------------------------- entry */
extern u8 __bss_start[], __bss_end[], __data_start[], __data_end[], __data_load[];

static void init_mem(void)
{
    u32 dbytes = (u32)(__data_end - __data_start);
    u32 bbytes = (u32)(__bss_end - __bss_start);
    u32 *d = (u32 *)__data_start;
    const u32 *src = (const u32 *)__data_load;
    u32 *b = (u32 *)__bss_start;
    u32 i;
    for (i = 0; i < dbytes / 4u; i++) d[i] = src[i];
    for (i = 0; i < bbytes / 4u; i++) b[i] = 0u;
    for (i = bbytes / 4u * 4u; i < bbytes; i++) ((u8 *)__bss_start)[i] = 0u;
}

__attribute__((section(".text.entry"), used))
int entry(u32 status)
{
    u32 t0, i, nblk, ok = 0u, fail = 0u, total = 0u, cut = 0u;
    nb_blk one;

    (void)status;
    init_mem();
    nb_crc_init();
    logn = 0u; logovf = 0u; logflushes = 0u; logfail = 0u; why = WHY_OK;
    headn = 0u; crcnow = 0u; gotnow = 0u; msnow = 0u; rcnow = 0u;

    cfg_default();
    cfg_load();
    cfg_clamp();
    t0 = p_ticks();

    hdr_done();
    log_addr_plan();
    log_flush();                                        /* write 1: header + plan are on the card */
    if (!cfg.nandbak) {                                 /* disarmed: read nothing at all          */
        why = WHY_DISARM;
        log_skip();
        log_flush();
        return 0;
    }
    if (cfg.settle_ms) dly_tsk(cfg.settle_ms);

    if (cfg.offset) {                                   /* one operator-specified block           */
        one.name = "single";
        one.logical = cfg.offset;
        one.len = cfg.len;
        one.file = NB_SINGLE_FILE;
        {
            int st = read_block(&one);
            log_read(0u, &one, st);
            if (st == 0) { fail = 1u; why = WHY_READ; }
            else { ok = 1u; total = gotnow; }
            nblk = 1u;
        }
    } else {
        nblk = NB_NBLK;
        for (i = 0; i < NB_NBLK; i++) {
            int st;
            if (cfg.hold_ms && (p_ticks() - t0) > cfg.hold_ms) { cut = 1u; why = WHY_BUDGET; break; }
            st = read_block(&NB_PLAN[i]);
            log_read(i, &NB_PLAN[i], st);
            if (st == 0) {
                fail = 1u;
                why = WHY_READ;
                break;                                  /* one failed read ends the flight          */
            }
            ok++;
            total += gotnow;
            if (i == GATE_IDX) {
                log_gate();
                if (crcnow != GATE_CRC && why == WHY_OK) why = WHY_GATE;
            }
        }
        if (ok == 0u && fail == 0u) why = WHY_BUDGET;    /* stopped before the first block          */
    }

    log_done(nblk, ok, fail, total, cut);
    log_flush();                                        /* write 2: everything                        */
    return 0;                                           /* release: nothing was installed             */
}
