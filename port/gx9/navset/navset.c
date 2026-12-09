/* navset.c -- GX9 native-settings closed loop: read a value, write another one through the
 * firmware's OWN commit dispatcher, read it back, put the old value back.
 *
 * WHY THIS EXISTS
 *   reports/l2-commit-2026-12-09.md located the GX9 level-2 commit path statically:
 *   p_call(0x04270043,0,0,0,0) reads G_BLOCK (0x0613B0E0: page/item/value/level/table) and, for
 *   level 2, page 0, dispatches to 0x0426E066, whose item-0x0C case body writes the new value
 *   through 0x040163CE.  That report never ran on hardware.  This payload is the decisive
 *   experiment: one page, one item, one value change, and a read-back that proves whether the
 *   firmware really accepted it.
 *
 * WHAT IT DOES (in this order, every step logged and flushed)
 *   A. always (L2SET=0 and L2SET=1 alike):
 *      1. dump G_BLOCK's 0x2C bytes and decode page/item/value/level/table;
 *      2. dump page 0's row table (0x05EB08E0, 0x100 bytes) and decode all 32 rows (+values);
 *      3. three level-0 reads: item 0x0C (Aspect Ratio), item 0x03 (Quality) and page 0 row 0's
 *         id as read from the row table.  Each one pokes page=0,item,value=0,level=0,
 *         table=0x05EB08E0, calls the dispatcher and prints G_BLOCK afterwards.
 *   B. only with L2SET=1 (the card must say so -- default is 0):
 *      4. v0 = the current Aspect Ratio, read from mirror+0x48C (the firmware's own destination,
 *         see navset.h);
 *      5. v1 = another value of that row's value table whose state is 4 (picked from the table,
 *         never hard-coded);
 *      6. write v1 with level=2 and table=0x05EB08E0, then print G_BLOCK;
 *      7. re-read: mirror first (v1p), then one level-0 read for the requested evidence;
 *         the criterion is v1p == v1;
 *      8. restore v0 (level 2) and re-read; if the first restore does not take, retry once;
 *         the criterion is v0p == v0;
 *      9. l2ok = (v1p == v1) && (v0p == v0).  Every failure still walks the whole path; nothing
 *         returns early, so the log shows the complete picture.
 *
 * WHAT IT MUST NEVER DO
 *   * L2SET=0: not one level-1 or level-2 dispatcher call.  The code path is structurally
 *     unreachable (closed_loop() returns first) and the unicorn test counts the calls.
 *   * L2SET=1: one page (0), one item (0x0C), at most three level-2 calls (write v1, restore v0,
 *     one retry), and G_BLOCK is put back from the pre-run snapshot on every exit path.
 *   * no screen takeover: no hook, no framebuffer, no OSD, no code patch.  This image does not
 *     contain 0x0480A442 / 0x03E9F098 / 0x03E9F0C8 and links no cache routine.
 *   * fail-closed: a dispatcher-prologue gate, a page-0 row/sub gate and a "v0 is a state-4 value"
 *     gate must all pass before the first level-2 call.  A failure is a log line, never a guess.
 *   * bounded: settle is clamped to 60 s, every loop is bounded, no loop waits on the camera.
 *
 * THE ONE THING THE RECIPE GOT WRONG (measured, not assumed)
 *   The level-0 branch does not put "the current value" into G_VAL.  For page 0 it calls
 *   0x0413EE8C, which validates the menu cursor (0x05EC1A96) against G_TBL and stores the resulting
 *   ROW ID into G_ITEM (0x0613B0E2) and sets G_LEVEL=1; G_VAL is untouched.  Running the real
 *   dispatcher under unicorn with the real firmware bytes shows exactly that (v0 stays 0x0000,
 *   G_ITEM becomes the cursor row).  So the run also logs G_VAL and G_ITEM separately, and the
 *   closed loop's value read-back uses mirror+0x48C -- the field the commit body itself writes.
 *
 * LAYOUT: out/GX9LDR_NAVSET.BIN, GXLD header + entry at 0x00A13008 (Thumb), r0 = loader_status.
 */
#include "plat_gx9.h"
#include "navset.h"

/* --------------------------------------------------------------------------- types */
typedef struct { u32 probe, l2set, settle_ms, keys, file; } cfg_t;
typedef struct { u32 id, state, type, sub; } row_t;
typedef struct { char *p; u32 n; } sbuf;

/* --------------------------------------------------------------------------- state */
static cfg_t cfg;
static char cfgbuf[CFGBUF];

static char logb[LOGBUF];
static u32  logn;               /* bytes used                                                    */
static u32  logovf;             /* the log buffer ran out                                        */
static u32  logflushes;
static u32  logfail;
static u32  why = WHY_OK;

static u8  gb_pre[G_SAVE];      /* G_BLOCK before the first poke: the restore source             */
static u32 gb_restored;

static u32 rd_n;
static u32 rd_val[MAX_READS], rd_item[MAX_READS], rd_lv[MAX_READS];
static u32 rd_ok[MAX_READS], rd_nz[MAX_READS];

static u32 l2_attempted, l2_calls, l2_take, l2_restore, l2_ok;

/* ===========================================================================
 * log buffer: append-only, bounded, never trusts its input
 * ========================================================================= */
static void sb_s(sbuf *s, const char *z)
{
    u32 i = 0;
    while (z[i]) {                       /* PAYLOAD-RULES 2: indexed loop, never *p++ = *s++ */
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = z[i]; s->p++; s->n--; i++;
    }
}

static void sb_d(sbuf *s, u32 v)
{
    char t[12]; u32 k = 0, i;
    if (!v) t[k++] = '0';
    while (v) { t[k++] = (char)('0' + v % 10u); v /= 10u; }
    for (i = k; i > 0; i--) {
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = t[i - 1u]; s->p++; s->n--;
    }
}

static void sb_hx(sbuf *s, u32 v, u32 digits)
{
    static const char hx[] = "0123456789ABCDEF";
    u32 sh = (digits - 1u) * 4u;                             /* 8 -> 28,24,...,0 */
    for (;;) {
        if (!s->n) { logovf = 1u; return; }
        s->p[0] = hx[(v >> sh) & 15u]; s->p++; s->n--;
        if (!sh) break;
        sh -= 4u;
    }
}

static void sb_h8(sbuf *s, u32 v) { sb_hx(s, v, 8u); }
static void sb_h4(sbuf *s, u32 v) { sb_hx(s, v, 4u); }
static void sb_h2(sbuf *s, u32 v) { sb_hx(s, v, 2u); }

static void lg_begin(sbuf *s)
{
    s->p = logb + logn;
    s->n = (logn + 1u < LOGBUF) ? (LOGBUF - 1u - logn) : 0u;
}

static void lg_end(sbuf *s)
{
    logn = (u32)(s->p - logb);
    if (logn >= LOGBUF) { logn = LOGBUF - 1u; logovf = 1u; }
}

/* truncate-write the whole log so far (PAYLOAD-RULES 8: mode 1 truncates, so every write leaves
 * the file holding exactly the complete log up to this point) */
static void log_flush(void)
{
    u32 w;
    if (!logn) return;
    logflushes++;
    w = navset_log_write(NAVSET_LOG_PATH, (const u8 *)logb, logn);
    if (w != logn) logfail = 1u;
}

/* ===========================================================================
 * card config: 8.3 name, '#' comment, keys case-insensitive, "KEY=" / "KEY =" / "KEY "
 * ========================================================================= */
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

static u32 cfg_num(const char *buf, u32 i, u32 k, u32 lo, u32 hi, u32 *out)
{
    u32 j = i + k;
    int ok = 0;
    u32 v;
    while (buf[j] == ' ') j++;
    if (buf[j] == '=') j++;
    while (buf[j] == ' ') j++;
    v = parse_u32(buf, j, &ok);
    if (!ok || v < lo || v > hi) return 0;
    *out = v;
    return 1;
}

static void cfg_default(void)
{
    cfg.probe = 1u;              /* card-compat marker; this payload has no inert probe mode   */
    cfg.l2set = 0u;              /* THE switch: the closed loop is OFF unless the card says 1  */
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
        if ((k = key_match(cfgbuf, i, "L2SET")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.l2set)) { cfg.keys++; got = 1; }
        } else if ((k = key_match(cfgbuf, i, "PROBE")) != 0) {
            if (cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.probe)) { cfg.keys++; got = 1; }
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
    int n = p_file_read(NAVSET_CFG_PATH, cfgbuf, CFGBUF - 1u);
    if (n > 0) { cfg.file = 1u; (void)cfg_parse((u32)n); return; }
    n = p_file_read(NAVSET_CFG_ALT, cfgbuf, CFGBUF - 1u);
    if (n > 0) { cfg.file = 2u; (void)cfg_parse((u32)n); }
}

static void cfg_clamp(void)
{
    if (cfg.settle_ms > MAX_SETTLE_MS) { cfg.settle_ms = MAX_SETTLE_MS; why = WHY_CFG; }
}

/* ===========================================================================
 * THE ONLY CODE THAT WRITES G_BLOCK
 * recipe() writes the five fields in the recipe's order (page, item, value, level, table).
 * It is called from read_item() (level 0), commit_value() (level 2) and restore_gblock() only;
 * check_navset.py asserts that from the disassembly.
 * ========================================================================= */
static void recipe(u32 page, u32 item, u32 value, u32 level, u32 table)
{
    p_poke8 (G_PAGE,  (u8)(page & 0xFFu));
    p_poke16(G_ITEM,  (u16)(item & 0xFFFFu));
    p_poke16(G_VAL,   (u16)(value & 0xFFFFu));
    p_poke8 (G_LEVEL, (u8)(level & 0xFFu));
    p_poke32(G_TBL,   table);
}

/* THE ONLY firmware call in this image (p_call's single call site).  FW_DISPATCH | 1 keeps the
 * Thumb bit (PAYLOAD-RULES 9). */
static u32 menu_call(void)
{
    return p_call(FW_DISPATCH | 1u, 0u, 0u, 0u, 0u);
}

/* page 0, one item, one new value: this is the whole write surface. */
static void commit_value(u32 value)
{
    recipe(0u, ITEM_ASPECT, value, 2u, PG0_TABLE);
    (void)menu_call();
}

/* ===========================================================================
 * the read-only part: page 0's table, three level-0 reads, and the evidence lines
 * ========================================================================= */
static u32 find_row(u32 item, row_t *out)
{
    u32 i;
    for (i = 0; i < PG0_ROWS; i++) {
        u32 a = PG0_TABLE + 8u * i;
        u32 id = p_peek16(a);
        if (id == ROW_END) break;
        if (id == item) {
            out->id = id;
            out->state = p_peek8(a + 2u);
            out->type = p_peek8(a + 3u);
            out->sub = p_peek32(a + 4u);
            return 1u;
        }
    }
    return 0u;
}

static u32 value_rows(u32 sub)
{
    u32 k;
    if (!sub) return 0u;
    for (k = 0; k < MAX_VALS; k++) if (p_peek16(sub + 8u * k) == VAL_END) return k;
    return MAX_VALS;
}

/* 1 when the value table has a row with this id AND state 4; *state gets the state byte. */
static u32 val_state4(u32 sub, u32 id, u32 *state)
{
    u32 k;
    if (!sub) return 0u;
    for (k = 0; k < MAX_VALS; k++) {
        u32 a = sub + 8u * k;
        u32 vid = p_peek16(a);
        if (vid == VAL_END) return 0u;
        if (vid == id) {
            u32 st = p_peek16(a + 2u) & VAL_STATE_MASK;
            if (state) *state = st;
            return 1u;
        }
    }
    return 0u;
}

/* another value of the same table whose state is 4 (the task's "另一个 state==4 的 value"). */
static u32 pick_other(u32 sub, u32 v0, u32 *v1, u32 *n4)
{
    u32 k, have = 0u, n = 0u;
    for (k = 0; k < MAX_VALS; k++) {
        u32 a = sub + 8u * k;
        u32 id = p_peek16(a);
        u32 st;
        if (id == VAL_END) break;
        st = p_peek16(a + 2u) & VAL_STATE_MASK;
        if (st == VAL_STATE_ON) {
            n++;
            if (id != v0 && !have) { *v1 = id; have = 1u; }
        }
    }
    if (n4) *n4 = n;
    return have;
}

static void log_hex_block(u32 addr, u32 len)
{
    sbuf s;
    u32 o, i;
    for (o = 0; o < len; o += 32u) {
        u32 n = len - o;
        if (n > 32u) n = 32u;
        lg_begin(&s);
        sb_s(&s, "[hex] "); sb_h8(&s, addr + o); sb_s(&s, ":");
        for (i = 0; i < n; i++) { sb_s(&s, " "); sb_h2(&s, p_peek8(addr + o + i)); }
        sb_s(&s, "\n");
        lg_end(&s);
    }
}

static void log_gblock(const char *tag)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] gblock "); sb_s(&s, tag);
    sb_s(&s, "="); sb_h8(&s, G_BLOCK);
    sb_s(&s, " len="); sb_h8(&s, G_SAVE);
    sb_s(&s, "\n");
    lg_end(&s);
    log_hex_block(G_BLOCK, G_SAVE);
    lg_begin(&s);
    sb_s(&s, "[set] gb "); sb_s(&s, tag);
    sb_s(&s, " page="); sb_h2(&s, p_peek8(G_PAGE));
    sb_s(&s, " item="); sb_h4(&s, p_peek16(G_ITEM));
    sb_s(&s, " value="); sb_h4(&s, p_peek16(G_VAL));
    sb_s(&s, " level="); sb_d(&s, p_peek8(G_LEVEL));
    sb_s(&s, " table="); sb_h8(&s, p_peek32(G_TBL));
    sb_s(&s, "\n");
    lg_end(&s);
}

/* page 0's row table, then one decoded line per row (with the row's value count) */
static u32 log_page0(void)
{
    sbuf s;
    u32 i, rows = 0u, term = 0u;    lg_begin(&s);
    sb_s(&s, "[set] page0="); sb_h8(&s, PG0_TABLE);
    sb_s(&s, " len="); sb_h8(&s, PG0_LEN);
    sb_s(&s, " rows="); sb_d(&s, PG0_ROWS);
    sb_s(&s, "\n");
    lg_end(&s);
    log_hex_block(PG0_TABLE, PG0_LEN);
    for (i = 0; i < PG0_ROWS; i++) {
        u32 a = PG0_TABLE + 8u * i;
        u32 id = p_peek16(a);
        u32 st = p_peek8(a + 2u);
        u32 ty = p_peek8(a + 3u);
        u32 sub = p_peek32(a + 4u);
        u32 nv;
        if (id == ROW_END) { term = 1u; break; }
        nv = sub ? value_rows(sub) : 0u;
        rows++;
        lg_begin(&s);
        sb_s(&s, "[set] row i="); sb_d(&s, i);
        sb_s(&s, " id="); sb_h4(&s, id);
        sb_s(&s, " st="); sb_d(&s, st);
        sb_s(&s, " ty="); sb_d(&s, ty);
        sb_s(&s, " sub="); sb_h8(&s, sub);
        sb_s(&s, " nv="); sb_d(&s, nv);
        sb_s(&s, "\n");
        lg_end(&s);
    }
    /* the 33rd record must be the 0xFFFF terminator: without it the table is not the one the
     * model (and the hardware dump) describes, and the closed loop must not run */
    if (p_peek16(PG0_TABLE + 8u * PG0_ROWS) == ROW_END) term = 1u;
    lg_begin(&s);
    sb_s(&s, "[set] page0_done rows="); sb_d(&s, rows);
    sb_s(&s, " term="); sb_d(&s, term);
    sb_s(&s, "\n");
    lg_end(&s);
    return term;
}

/* one level-0 read: poke page=0,item,value=0,level=0,table=page0 -> call -> print G_BLOCK.
 * The criterion the task asks for (G_VAL nonzero AND level becomes 1) is logged as nz/ok; the
 * structural proof (level 0 -> 1, i.e. the firmware consumed the job) is ok=1 by itself. */
static void read_item(u32 k, u32 item)
{
    sbuf s;
    u32 pre_v = p_peek16(G_VAL);
    u32 pre_i = p_peek16(G_ITEM);
    u32 pre_l = p_peek8(G_LEVEL);
    u32 v, i, l, ok, nz;
    recipe(0u, item, 0u, 0u, PG0_TABLE);
    (void)menu_call();
    v = p_peek16(G_VAL);
    i = p_peek16(G_ITEM);
    l = p_peek8(G_LEVEL);
    ok = (l == 1u) ? 1u : 0u;
    nz = (v != 0u) ? 1u : 0u;
    if (k < MAX_READS) {
        rd_val[k] = v; rd_item[k] = i; rd_lv[k] = l; rd_ok[k] = ok; rd_nz[k] = nz;
        if (k + 1u > rd_n) rd_n = k + 1u;
    }
    lg_begin(&s);
    sb_s(&s, "[set] rd k="); sb_d(&s, k);
    sb_s(&s, " item="); sb_h4(&s, item);
    sb_s(&s, " pre_val="); sb_h4(&s, pre_v);
    sb_s(&s, " pre_item="); sb_h4(&s, pre_i);
    sb_s(&s, " pre_lv="); sb_d(&s, pre_l);
    sb_s(&s, " val="); sb_h4(&s, v);
    sb_s(&s, " item_after="); sb_h4(&s, i);
    sb_s(&s, " level="); sb_d(&s, l);
    sb_s(&s, " table="); sb_h8(&s, p_peek32(G_TBL));
    sb_s(&s, " nz="); sb_d(&s, nz);
    sb_s(&s, " ok="); sb_d(&s, ok);
    /* the global the level-0 branch reads for "which row": printed so the item_after column is
     * explainable (it is NOT necessarily the item we poked -- see navset.h). */
    sb_s(&s, " cursor="); sb_h4(&s, p_peek16(CURSOR_ADDR + CURSOR_OFF));
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_rdsum(void)
{
    sbuf s;
    u32 i, l1 = 0u, nz = 0u, ok = 0u;
    for (i = 0; i < rd_n; i++) { if (rd_lv[i] == 1u) l1++; if (rd_nz[i]) nz++; if (rd_ok[i]) ok++; }
    lg_begin(&s);
    sb_s(&s, "[set] rdsum n="); sb_d(&s, rd_n);
    sb_s(&s, " level1="); sb_d(&s, l1);
    sb_s(&s, " valnz="); sb_d(&s, nz);
    sb_s(&s, " ok="); sb_d(&s, ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * the closed loop (L2SET=1 only)
 * ========================================================================= */
static void log_l2skip(u32 code, const char *txt)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2 skip=1 reason="); sb_s(&s, txt);
    sb_s(&s, " code=0x"); sb_h2(&s, code);
    sb_s(&s, " why=0x"); sb_h2(&s, WHY_SKIP);
    sb_s(&s, "\n");
    lg_end(&s);
    why = WHY_SKIP;
}

static void log_l2read(u32 item, u32 v0, u32 n4)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2read item="); sb_h4(&s, item);
    sb_s(&s, " v0="); sb_h4(&s, v0);
    sb_s(&s, " src=mirror+48C addr="); sb_h8(&s, ASP_FIELD);
    sb_s(&s, " n4="); sb_d(&s, n4);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2try(u32 item, u32 v1)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2try item="); sb_h4(&s, item);
    sb_s(&s, " v1="); sb_h4(&s, v1);
    sb_s(&s, " page=00 level=2 table="); sb_h8(&s, PG0_TABLE);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2write(u32 item, u32 v1)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2write item="); sb_h4(&s, item);
    sb_s(&s, " v1="); sb_h4(&s, v1);
    sb_s(&s, " page="); sb_h2(&s, p_peek8(G_PAGE));
    sb_s(&s, " item_field="); sb_h4(&s, p_peek16(G_ITEM));
    sb_s(&s, " value_field="); sb_h4(&s, p_peek16(G_VAL));
    sb_s(&s, " level="); sb_d(&s, p_peek8(G_LEVEL));
    sb_s(&s, " table="); sb_h8(&s, p_peek32(G_TBL));
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2back(u32 item, u32 v1p, u32 take, u32 lv0val, u32 lv0item, u32 lv0lv)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2back item="); sb_h4(&s, item);
    sb_s(&s, " v1p="); sb_h4(&s, v1p);
    sb_s(&s, " src=mirror+48C");
    sb_s(&s, " lv0val="); sb_h4(&s, lv0val);
    sb_s(&s, " lv0item="); sb_h4(&s, lv0item);
    sb_s(&s, " lv0lv="); sb_d(&s, lv0lv);
    sb_s(&s, " take="); sb_d(&s, take);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2restore(u32 item, u32 v0p, u32 tries, u32 ok)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2restore item="); sb_h4(&s, item);
    sb_s(&s, " v0p="); sb_h4(&s, v0p);
    sb_s(&s, " try="); sb_d(&s, tries);
    sb_s(&s, " ok="); sb_d(&s, ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2result(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2ok="); sb_d(&s, l2_ok);
    sb_s(&s, " take="); sb_d(&s, l2_take);
    sb_s(&s, " restore="); sb_d(&s, l2_restore);
    sb_s(&s, " calls="); sb_d(&s, l2_calls);
    sb_s(&s, " attempted="); sb_d(&s, l2_attempted);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_l2_off(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] l2 off=1 l2set=0 note=no_level2_call\n");
    lg_end(&s);
}

static void closed_loop(void)
{
    row_t row;
    u32 v0, v1 = 0u, n4 = 0u, v1p, v0p, tries, take, restok;

    if (!cfg.l2set) return;             /* THE structural guarantee: L2SET=0 cannot reach a write */

    if (!find_row(ITEM_ASPECT, &row)) { log_l2skip(L2R_ROW, "row_missing"); return; }
    if (row.state != VAL_STATE_ON)    { log_l2skip(L2R_ROW, "row_state"); return; }
    if (row.sub != ASP_SUB)           { log_l2skip(L2R_SUB, "sub"); return; }

    v0 = p_peek16(ASP_FIELD);
    {
        u32 st = 0u;
        if (!val_state4(row.sub, v0, &st) || st != VAL_STATE_ON) {
            log_l2skip(L2R_V0, "v0_not_state4");
            return;
        }
    }
    if (!pick_other(row.sub, v0, &v1, &n4) || n4 < 2u) {
        log_l2skip(L2R_NVAL, "no_other_value");
        return;
    }

    l2_attempted = 1u;
    log_l2read(row.id, v0, n4);
    log_flush();

    log_l2try(row.id, v1);
    log_flush();                        /* the plan is on the card even if the call never returns */
    commit_value(v1);
    l2_calls++;
    log_l2write(row.id, v1);
    log_flush();

    /* read back: the firmware's own field first, then the requested level-0 read */
    v1p = p_peek16(ASP_FIELD);
    read_item(3u, ITEM_ASPECT);
    take = (v1p == v1) ? 1u : 0u;
    log_l2back(row.id, v1p, take,
               (rd_n > 3u) ? rd_val[3] : 0u,
               (rd_n > 3u) ? rd_item[3] : 0u,
               (rd_n > 3u) ? rd_lv[3] : 0u);
    log_flush();

    /* restore: ALWAYS try, and retry once if the first attempt did not take.  Each attempt is
     * logged as it happens, so a flight that dies during the retry still shows the first result. */
    commit_value(v0);
    l2_calls++;
    v0p = p_peek16(ASP_FIELD);
    tries = 1u;
    restok = (v0p == v0) ? 1u : 0u;
    log_l2restore(row.id, v0p, tries, restok);
    log_flush();
    if (!restok) {
        commit_value(v0);
        l2_calls++;
        v0p = p_peek16(ASP_FIELD);
        tries = 2u;
        restok = (v0p == v0) ? 1u : 0u;
        log_l2restore(row.id, v0p, tries, restok);
        log_flush();
    }

    l2_take = take;
    l2_restore = restok;
    l2_ok = (take && restok) ? 1u : 0u;
    log_l2result();
    log_flush();
}

/* ===========================================================================
 * put G_BLOCK back exactly as the flight found it (page/item/value/level/table; the other
 * 0x2C-0x10 bytes were never written by this payload) and prove it by re-reading.
 * ========================================================================= */
static void log_restore_skipped(void)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] gblock_restore ok=1 same="); sb_d(&s, G_SAVE);
    sb_s(&s, "/"); sb_d(&s, G_SAVE);
    sb_s(&s, " skipped=1 note=no_poke\n");
    lg_end(&s);
}

static void restore_gblock(void)
{
    sbuf s;
    u32 i, same = 0u, ok = 1u;
    u32 page = gb_pre[0];
    u32 item = (u32)gb_pre[2] | ((u32)gb_pre[3] << 8);
    u32 value = (u32)gb_pre[4] | ((u32)gb_pre[5] << 8);
    u32 level = gb_pre[0xA];
    u32 table = (u32)gb_pre[0xC] | ((u32)gb_pre[0xD] << 8) |
                ((u32)gb_pre[0xE] << 16) | ((u32)gb_pre[0xF] << 24);
    recipe(page, item, value, level, table);
    if (p_peek8(G_PAGE) != page || p_peek16(G_ITEM) != item || p_peek16(G_VAL) != value ||
        p_peek8(G_LEVEL) != level || p_peek32(G_TBL) != table) ok = 0u;
    for (i = 0; i < G_SAVE; i++) if (p_peek8(G_BLOCK + i) == gb_pre[i]) same++;
    gb_restored = ok;
    lg_begin(&s);
    sb_s(&s, "[set] gblock_restore ok="); sb_d(&s, ok);
    sb_s(&s, " same="); sb_d(&s, same);
    sb_s(&s, "/"); sb_d(&s, G_SAVE);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * the log
 * ========================================================================= */
static void log_hdr(u32 t0)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] navset=1 v=1 gxld="); sb_h8(&s, p_peek32(0x00A13000u + 4u));
    sb_s(&s, "\n[set] when=entry t0="); sb_d(&s, t0);
    sb_s(&s, " l2set="); sb_d(&s, cfg.l2set);
    sb_s(&s, " settle="); sb_d(&s, cfg.settle_ms);
    sb_s(&s, "\n[set] cfg="); sb_d(&s, cfg.keys);
    sb_s(&s, " cfgfile="); sb_d(&s, cfg.file);
    sb_s(&s, " probe="); sb_d(&s, cfg.probe);
    sb_s(&s, " l2set="); sb_d(&s, cfg.l2set);
    sb_s(&s, " settle="); sb_d(&s, cfg.settle_ms);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n");
    lg_end(&s);
    lg_begin(&s);
    sb_s(&s, "[set] addr_gblock="); sb_h8(&s, G_BLOCK);
    sb_s(&s, "/"); sb_h8(&s, G_SAVE);
    sb_s(&s, "\n[set] addr_page0="); sb_h8(&s, PG0_TABLE);
    sb_s(&s, "/"); sb_h8(&s, PG0_LEN);
    sb_s(&s, "\n[set] addr_mirror="); sb_h8(&s, MIRROR);
    sb_s(&s, " asp_off="); sb_h8(&s, ASP_OFF);
    sb_s(&s, " asp_addr="); sb_h8(&s, ASP_FIELD);
    sb_s(&s, "\n[set] addr_dispatch="); sb_h8(&s, FW_DISPATCH);
    sb_s(&s, " prologue="); sb_h8(&s, DISP_PROLOGUE);
    sb_s(&s, "\n[set] addr_cursor="); sb_h8(&s, CURSOR_ADDR);
    sb_s(&s, " off="); sb_h8(&s, CURSOR_OFF);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_gate(u32 ok, u32 got)
{
    sbuf s;
    lg_begin(&s);
    sb_s(&s, "[set] gate dispatch="); sb_h8(&s, FW_DISPATCH);
    sb_s(&s, " want="); sb_h8(&s, DISP_PROLOGUE);
    sb_s(&s, " got="); sb_h8(&s, got);
    sb_s(&s, " match="); sb_d(&s, ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

static void log_footer(void)
{
    sbuf s;
    u32 i, same = 0u;
    for (i = 0; i < G_SAVE; i++) if (p_peek8(G_BLOCK + i) == gb_pre[i]) same++;
    lg_begin(&s);
    sb_s(&s, "[set] footer gblock_restore="); sb_d(&s, gb_restored);
    sb_s(&s, " same="); sb_d(&s, same);
    sb_s(&s, " ovf="); sb_d(&s, logovf);
    sb_s(&s, " logfail="); sb_d(&s, logfail);
    sb_s(&s, " flushes="); sb_d(&s, logflushes);
    sb_s(&s, " why=0x"); sb_h2(&s, why);
    sb_s(&s, "\n[set] log="); sb_s(&s, NAVSET_LOG_PATH);
    sb_s(&s, " bytes="); sb_d(&s, logn);
    sb_s(&s, "\n[set] done=1 l2set="); sb_d(&s, cfg.l2set);
    sb_s(&s, " l2ok="); sb_d(&s, l2_ok);
    sb_s(&s, "\n");
    lg_end(&s);
}

/* ===========================================================================
 * entry: the card loader calls 0x00A13008 (Thumb) with r0 = loader_status
 * ========================================================================= */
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
    u32 t0, i, gate_ok;

    (void)status;
    init_mem();
    logn = 0u; logovf = 0u; logflushes = 0u; logfail = 0u; why = WHY_OK;
    rd_n = 0u; l2_attempted = 0u; l2_calls = 0u; l2_take = 0u; l2_restore = 0u; l2_ok = 0u;
    gb_restored = 0u;
    t0 = p_ticks();

    cfg_default();
    cfg_load();
    cfg_clamp();

    log_hdr(t0);
    log_flush();                                      /* write 1: the header is on the card */

    if (cfg.settle_ms) dly_tsk(cfg.settle_ms);

    for (i = 0; i < G_SAVE; i++) gb_pre[i] = p_peek8(G_BLOCK + i);

    log_gblock("pre");
    gate_ok = (p_peek32(FW_DISPATCH) == DISP_PROLOGUE) ? 1u : 0u;
    log_gate(gate_ok, p_peek32(FW_DISPATCH));
    if (!log_page0()) { why = WHY_NODATA; }
    log_flush();                                      /* write 2: the evidence before any call */

    if (gate_ok && why != WHY_NODATA) {
        /* A. three level-0 reads (always) */
        read_item(0u, ITEM_ASPECT);
        read_item(1u, ITEM_QUALITY);
        read_item(2u, p_peek16(PG0_TABLE));           /* page 0 row 0's id, from the row table */
        log_rdsum();
        log_flush();

        /* B. the closed loop (L2SET=1 only) */
        if (cfg.l2set) {
            if (logfail) {                            /* no evidence channel -> no write */
                log_l2skip(0x45u, "log_not_writable");
                why = WHY_LOG;                        /* keep 0x34: the log is the reason */
            } else {
                closed_loop();
            }
        } else {
            log_l2_off();
        }
    } else if (!gate_ok) {
        why = WHY_GATE;
    }

    /* only touch G_BLOCK again if this flight really poked it: on an unrecognised firmware the
     * address/layout is not proven, and "restoring" could write five wrong fields. */
    if (gate_ok && why != WHY_NODATA) restore_gblock();
    else { gb_restored = 1u; log_restore_skipped(); }
    log_footer();
    log_flush();                                      /* the final, complete log               */
    return 0;                                         /* release: nothing was patched          */
}
