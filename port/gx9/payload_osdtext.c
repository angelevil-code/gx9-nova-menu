/* GX9 OSD object payload -- "OSD text object" probe + fail-closed injector.
 *
 * WHY THIS IS A PROBE BY DEFAULT (see reports/osd-object-inject.md 5):
 *   The dump proves a 24-element intrusive doubly-linked list of 0x28-byte records at
 *   0x07F93DC0..0x07F94158 (head field 0x07F93DB4, links at node+0x1C next / node+0x20
 *   prev, plus a second backwards chain through node+0x18).  It also proves the 16-byte
 *   "text descriptor" {style, hdr, f2, f3} in three places, but *none* of those three is a
 *   member of that list: a list node's tail words are already taken by the links.  So the
 *   list we can reach is NOT the structure that owns the text, and blindly splicing a text
 *   object into it would (a) make the walker read a text pointer as a link and (b) expose
 *   an address outside the heap to the firmware's free().
 *   The payload therefore OBSERVES by default and only INJECTS when built with
 *   -DOSD_INSERT=1 *and* every structural precondition below is verified.
 *
 * Build (see port/gx9/test_osdtext.py):
 *   clang --target=armv7a-none-eabi -mthumb -mcpu=cortex-a7 -mfloat-abi=soft -O1
 *         -fno-inline -ffreestanding -fno-builtin -nostdlib -fno-pic -mno-unaligned-access
 *         -Wall -Wextra -DOSD_INSERT=0 -c payload_osdtext.c
 *   ld.lld -T osdtext.ld --entry=entry payload_osdtext.o ; llvm-objcopy -O binary
 *
 * Iron rules honoured: RAM only; no flash, no 0x70 port, no 0x40000000; every write
 * address is whitelisted before it is written; read-back after write; any anomaly ->
 * zero writes + a RESULT line in the log.
 */
typedef unsigned int   u32;
typedef unsigned short u16;
typedef unsigned char  u8;
typedef struct { u8 raw[0x20]; } fs_file;

/* firmware file API (same addresses every other GX9 payload uses) */
#define FS_OPEN   0x04209A2Du
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu

static int x_open (fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file *, const char *, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file *, const void *, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file *))FS_CLOSE)(f); }

static u32 rd32(u32 a) { return *(volatile u32 *)(void *)a; }
static u16 rd16(u32 a) { return *(volatile u16 *)(void *)a; }
#if OSD_INSERT
static void wr32(u32 a, u32 v) { *(volatile u32 *)(void *)a = v; }
static void wr16(u32 a, u16 v) { *(volatile u16 *)(void *)a = v; }
#endif

#define LOG_PATH "a:\\GX9OSD.LOG"
#define PRG_PATH "a:\\GX9OSD.PRG"

/* The only RAM window this payload reads: inside the block 0x07C00000+0x400000 that
 * out/ramdump/GX9RAM3.BIN captured, so these addresses are known-mapped DDR. */
#define WIN_LO     0x07F70000u
#define WIN_HI     0x08040000u

#define MAXOBJ     32u
#define REC_SIZE   0x28u
#define OFF_FLAGS  0x04u
#define OFF_SELF   0x14u
#define OFF_CHAIN  0x18u   /* backwards single-linked chain (hash/predecessor hook) */
#define OFF_NEXT   0x1Cu   /* list_head.next  -> &next->next  */
#define OFF_PREV   0x20u   /* list_head.prev  -> &prev->next  */

#define STYLE_PTR  0x046220B8u   /* shared by all three live text descriptors */
#define TXT_FLAGS  0x00004000u   /* same flags word as the live clock text object */

/* Our own storage: the planner's free tail 0x00B33000..0x00C40000
 * (out/gx9_memplan.json: payload ends 0x00B09BAC, stub 0x00B1EF00, PC window ..0x00B33000).
 * 0x00A20000 is NOT free -- it is inside NOVA.BIN's span -- so it is not used. */
#define OUR_NODE   0x00B34000u
#define OUR_DESC   0x00B34040u
#define OUR_TEXT   0x00B34200u
#define OUR_LIMIT  0x00B34400u

#ifndef OSD_INSERT
#define OSD_INSERT 0
#endif
#ifndef OSD_FIXUP
#define OSD_FIXUP  0          /* also fix old_first->prev (that writes an existing object) */
#endif

/* ------------------------------------------------------------------ formatting */
static char *put_s(char *p, const char *s)
{
    u32 i = 0;
    while (s[i] != 0) { p[i] = s[i]; i++; }
    return p + i;
}
static char *put_hex(char *p, u32 v, u32 digits)
{
    static const char H[] = "0123456789abcdef";
    u32 i;
    for (i = 0; i < digits; i++)
        p[i] = H[(v >> ((digits - 1u - i) * 4u)) & 0xFu];
    return p + digits;
}
static char *put_dec(char *p, u32 v)
{
    char t[10];
    u32 n = 0, i;
    if (v == 0u) { *p++ = '0'; return p; }
    while (v != 0u && n < 10u) { t[n] = (char)('0' + (v % 10u)); n++; v /= 10u; }
    for (i = 0; i < n; i++) p[i] = t[n - 1u - i];
    return p + n;
}
static char *put_nl(char *p) { *p++ = '\n'; return p; }
static void emit(fs_file *f, char *b, char *e) { x_write(f, b, (u32)(e - b)); }

/* Crash-proof stage marker: rewritten (truncated) at every stage, PAYLOAD-RULES rule 8. */
static void stage(const char *tag, u32 a, u32 b)
{
    fs_file pf;
    char l[96];
    char *p = put_s(l, "STAGE ");
    p = put_s(p, tag);
    if (a != 0u) { *p++ = ' '; p = put_hex(p, a, 8); }
    if (b != 0u) { *p++ = ' '; p = put_hex(p, b, 8); }
    p = put_nl(p);
    if (x_open(&pf, PRG_PATH, 1, 1) != 0) return;
    x_write(&pf, l, (u32)(p - l));
    x_close(&pf);
}

static int in_win(u32 a) { return (a >= WIN_LO && a < WIN_HI) ? 1 : 0; }

/* ------------------------------------------------------------------ the scan */
/* A record: +0x00 key (a heap pointer), +0x04 0x1000NNNN, +0x08..+0x10 zero,
 *           +0x14 == +0x00.  Scanned from the real dump: exactly 24 of them exist in the
 *           whole 15 MB dump, all on one 0x28 grid. */
static u32 find_recs(u32 *obj, u32 cap)
{
    u32 a, n = 0;
    for (a = WIN_LO; a + REC_SIZE <= WIN_HI; a += 4u) {
        u32 key = rd32(a);
        u32 flg = rd32(a + OFF_FLAGS);
        if ((flg >> 24) != 0x10u) continue;
        if ((flg & 0x00FFFFFFu) >= 0x100u) continue;
        if (key < 0x04000000u || key >= 0x06000000u) continue;
        if (rd32(a + OFF_SELF) != key) continue;
        if (rd32(a + 8u) != 0u || rd32(a + 0x0Cu) != 0u || rd32(a + 0x10u) != 0u) continue;
        if (n < cap) obj[n] = a;
        n++;
    }
    return n;
}

static int is_rec(const u32 *obj, u32 n, u32 a)
{
    u32 i;
    for (i = 0; i < n; i++) if (obj[i] == a) return 1;
    return 0;
}

/* A list element is either one of the records above or the container node that sits in
 * the middle of the list (0x07F917C8: {0x049E78E0, 0x24, 0x34, 0, 1, 0x24, ...}).  What
 * they share is that +0x1C / +0x20 are link words and +0x00 points OUTSIDE this window;
 * the list head field's container (0x07F93DB0) is the only node-shaped thing whose +0x00
 * points INSIDE the window (at the previous header in the header pool 0x07F93C98..). */
static int is_elem(u32 node)
{
    u32 key;
    if (!in_win(node)) return 0;
    if (!in_win(rd32(node + OFF_NEXT))) return 0;
    if (!in_win(rd32(node + OFF_PREV))) return 0;
    key = rd32(node);
    if (key == 0u) return 0;           /* 0x07F93D98: the head field's container */
    if (in_win(key)) return 0;
    return 1;
}

/* Locate the list head field H (the one link word that is not a record), then walk the
 * circular list from H and verify the full doubly-linked algebra. */
static int walk_list(const u32 *obj, u32 n, u32 *order, u32 *head, u32 *first, u32 *cnt)
{
    u32 i, cur, h = 0, f, steps;

    if (n == 0u) return 0;

    /* pass 1: the first "next" that does not land on an element is the head field */
    cur = obj[0] + OFF_NEXT;
    for (i = 0; i < MAXOBJ + 2u; i++) {
        u32 node;
        if (cur < WIN_LO || cur >= WIN_HI) return 0;
        node = cur - OFF_NEXT;
        if (!is_elem(node)) { h = cur; break; }
        cur = rd32(node + OFF_NEXT);
    }
    if (h == 0u) return 0;

    f = rd32(h);
    if (f < WIN_LO || f >= WIN_HI) return 0;
    if (!is_elem(f - OFF_NEXT)) return 0;
    if (!is_elem(rd32(h + 4u) - OFF_NEXT)) return 0;

    /* pass 2: walk from the head; must close on itself within MAXOBJ steps */
    steps = 0;
    cur = f;
    for (i = 0; i < MAXOBJ; i++) {
        u32 node;
        if (cur < WIN_LO || cur >= WIN_HI) return 0;
        node = cur - OFF_NEXT;
        if (!is_elem(node)) return 0;
        order[steps] = node;
        steps++;
        cur = rd32(node + OFF_NEXT);
        if (cur == h) cur = f;          /* last element points at the head field */
        if (cur == f) break;
    }
    if (steps == 0u || cur != f) return 0;

    /* the back links must mirror the forward walk exactly (this is what makes the list
     * safe to splice: a wrong H would show up here, not on the camera) */
    for (i = 0; i < steps; i++) {
        u32 want = (i == 0u) ? h : (order[i - 1u] + OFF_NEXT);
        if (rd32(order[i] + OFF_PREV) != want) return 0;
    }

    *head = h;
    *cnt = steps;
    *first = f - OFF_NEXT;
    return 1;
}

/* ASCII body of a UTF-16 text buffer, for the log (best effort) */
static char *put_txt(char *p, u32 hdr, u32 maxbytes)
{
    u32 len = rd32(hdr + 4u), i;
    if (len > maxbytes) len = maxbytes;
    *p++ = '"';
    for (i = 0; i + 1u < len; i += 2u) {
        u16 c = rd16(hdr + 8u + i);
        if (c == 0u) break;
        if (c == 0x202Au || c == 0x202Cu) continue;          /* bidi wrappers */
        *p++ = (c >= 0x20u && c < 0x7Fu) ? (char)c : '?';
    }
    *p++ = '"';
    return p;
}

int entry(u32 status)
{
    char l[160];
    char *p;
    fs_file f;
    u32 obj[MAXOBJ];
    u32 order[MAXOBJ];
    u32 n, i, head = 0, first = 0, cnt = 0, desc = 0, nfail = 0;
    u32 writes = 0, readback = 0;
    u32 id = 0xFFFFFFFFu;

    (void)status;
    stage("A", 0, 0);

    if (x_open(&f, LOG_PATH, 1, 1) != 0) return 0;   /* no log -> no action at all */

    p = put_s(l, "GX9OSD 1\nMODE ");
#if OSD_INSERT
    p = put_s(p, "INSERT\n");
#else
    p = put_s(p, "PROBE\n");
#endif
    emit(&f, l, p);

    stage("B SCAN", WIN_LO, WIN_HI);
    n = find_recs(obj, MAXOBJ);

    p = put_s(l, "WIN ");
    p = put_hex(p, WIN_LO, 8); *p++ = ' ';
    p = put_hex(p, WIN_HI, 8); *p++ = ' ';
    p = put_s(p, "N ");
    p = put_dec(p, n);
    p = put_nl(p);
    emit(&f, l, p);

    if (n < 8u) {
        p = put_s(l, "RESULT NONE n=");
        p = put_dec(p, n); p = put_nl(p);
        emit(&f, l, p);
        x_close(&f);
        stage("Z NONE", n, 0);
        return 0;
    }
    if (n > MAXOBJ) nfail |= 1u;

    /* the grid must be dense: 0x28 stride, ascending */
    for (i = 1u; i < n; i++) {
        if (obj[i] != obj[i - 1u] + REC_SIZE) { nfail |= 2u; break; }
    }
    stage("C WALK", obj[0], n);

    if (!walk_list(obj, n, order, &head, &first, &cnt)) {
        nfail |= 4u;
    } else if (cnt < 8u || first != order[0]) {
        nfail |= 8u;
    }

    if (nfail != 0u) {
        p = put_s(l, "RESULT REJECT fail=");
        p = put_hex(p, nfail, 8);
        p = put_s(p, " n=");
        p = put_dec(p, n);
        p = put_nl(p);
        emit(&f, l, p);
        x_close(&f);
        stage("Z REJECT", nfail, 0);
        return 0;
    }

    {
        u32 nrec = 0;
        for (i = 0; i < cnt; i++) if (is_rec(obj, n, order[i])) nrec++;
        p = put_s(l, "ELEM ");
        p = put_dec(p, cnt);
        p = put_s(p, " RECIN ");
        p = put_dec(p, nrec);
        p = put_nl(p);
        emit(&f, l, p);
    }

    p = put_s(l, "H ");
    p = put_hex(p, head, 8);
    p = put_s(p, " FIRST ");
    p = put_hex(p, first, 8);
    p = put_s(p, " NEXT ");
    p = put_hex(p, rd32(head), 8);
    p = put_s(p, " PREV ");
    p = put_hex(p, rd32(head + 4u), 8);
    p = put_nl(p);
    emit(&f, l, p);

    for (i = 0; i < cnt; i++) {
        u32 o = order[i];
        p = put_s(l, "OBJ ");
        p = put_hex(p, o, 8); *p++ = ' ';
        p = put_hex(p, rd32(o), 8); *p++ = ' ';
        p = put_hex(p, rd32(o + OFF_FLAGS), 8); *p++ = ' ';
        p = put_hex(p, rd32(o + OFF_CHAIN), 8); *p++ = ' ';
        p = put_hex(p, rd32(o + OFF_NEXT), 8); *p++ = ' ';
        p = put_hex(p, rd32(o + OFF_PREV), 8);
        p = put_nl(p);
        emit(&f, l, p);
    }

    /* live text descriptors: any word equal to the shared style pointer, in-window */
    stage("D DESC", head, 0);
    {
        u32 a;
        for (a = WIN_LO; a + 0x10u <= WIN_HI; a += 4u) {
            u32 hdr, f2, f3, len;
            if (rd32(a) != STYLE_PTR) continue;
            hdr = rd32(a + 4u);
            f2  = rd32(a + 8u);
            f3  = rd32(a + 0x0Cu);
            desc++;
            p = put_s(l, "DESC ");
            p = put_hex(p, a, 8);
            p = put_s(p, " hdr=");
            p = put_hex(p, hdr, 8);
            p = put_s(p, " f2=");
            p = put_hex(p, f2, 8);
            p = put_s(p, " f3=");
            p = put_hex(p, f3, 8);
            if (in_win(hdr) && hdr + 8u <= WIN_HI) {
                len = rd32(hdr + 4u);
                p = put_s(p, " len=");
                p = put_dec(p, len);
                if (len != 0u && len < 0x200u && in_win(hdr + 8u + len - 1u)) {
                    p = put_s(p, " txt=");
                    p = put_txt(p, hdr, 0x1F4u);
                }
            }
            p = put_nl(p);
            emit(&f, l, p);
        }
    }
    if (desc == 0u) nfail |= 16u;

    /* our storage must still be untouched (zero, or erased-flash pattern) */
    {
        u32 w0 = rd32(OUR_NODE), w1 = rd32(OUR_NODE + 4u);
        u32 w2 = rd32(OUR_NODE + 8u), w3 = rd32(OUR_NODE + 0x0Cu);
        int free_ok = 0;
        if (w0 == 0u && w1 == 0u && w2 == 0u && w3 == 0u) free_ok = 1;
        if (w0 == 0xFFFFFFFFu && w1 == 0xFFFFFFFFu) free_ok = 1;
        if (free_ok == 0) nfail |= 32u;
        p = put_s(l, "SCRATCH ");
        p = put_hex(p, w0, 8); *p++ = ' ';
        p = put_hex(p, w1, 8); *p++ = ' ';
        p = put_hex(p, w2, 8); *p++ = ' ';
        p = put_hex(p, w3, 8); *p++ = ' ';
        p = put_s(p, free_ok == 1 ? "FREE" : "USED");
        p = put_nl(p);
        emit(&f, l, p);
    }

    /* next id = (smallest id in use) - 1: the ids descend 0x1f..0x03 in creation order
     * (0x03 is the newest record, and it is the one that is NOT a list member), so a new
     * object takes the next lower id.  Computed over the whole record grid, not the list. */
    for (i = 0; i < n; i++) {
        u32 v = rd32(obj[i] + OFF_FLAGS) & 0x00FFFFFFu;
        if (v < id) id = v;
    }
    if (id == 0u || id == 0xFFFFFFFFu) { nfail |= 32u; }
    else id--;

#if OSD_INSERT
    if (nfail == 0u) {
        u32 key = rd32(first);              /* clone a real key: the firmware can deref it */
        u32 node = OUR_NODE, d, k;
        u32 tlen = 16u;                     /* "NOVA GX9" UTF-16 = 16 bytes */
        u32 nxt;

        stage("E BUILD", node, key);

        /* text buffer: {u32 0, u32 len, UTF-16 ...} exactly like the live clock text */
        wr32(OUR_TEXT, 0u);
        wr32(OUR_TEXT + 4u, tlen + 4u);     /* U+202A + text + U+202C */
        wr16(OUR_TEXT + 8u, 0x202Au);
        for (k = 0; k < 8u; k++) {
            static const char S[8] = { 'N','O','V','A',' ','G','X','9' };
            wr16(OUR_TEXT + 10u + k * 2u, (u16)S[k]);
        }
        wr16(OUR_TEXT + 10u + tlen, 0x202Cu);

        /* text descriptor {style, hdr, flags, end}: built for inspection, NOT linked */
        wr32(OUR_DESC, STYLE_PTR);
        wr32(OUR_DESC + 4u, OUR_TEXT);
        wr32(OUR_DESC + 8u, TXT_FLAGS);
        wr32(OUR_DESC + 0x0Cu, OUR_TEXT + 8u + tlen + 4u);

        /* the node itself: a list member whose key is an existing glyph object */
        wr32(node + 0x00u, key);
        wr32(node + 0x04u, 0x10000000u | id);
        wr32(node + 0x08u, 0u);
        wr32(node + 0x0Cu, 0u);
        wr32(node + 0x10u, 0u);
        wr32(node + 0x14u, key);
        wr32(node + 0x18u, 0u);            /* not in a chain bucket */
        nxt = rd32(head);
        wr32(node + 0x1Cu, nxt);           /* next = old first */
        wr32(node + 0x20u, head);          /* prev = head field */
        wr32(node + 0x24u, 0u);

        /* read back our own block before touching the firmware */
        d = 0;
        if (rd32(node) != key)                            d |= 1u;
        if (rd32(node + 0x04u) != (0x10000000u | id))     d |= 2u;
        if (rd32(node + 0x1Cu) != nxt)                    d |= 4u;
        if (rd32(OUR_DESC) != STYLE_PTR)                  d |= 8u;
        if (rd32(OUR_TEXT + 4u) != tlen + 4u)             d |= 16u;
        if (d != 0u) {
            nfail |= 64u;
        } else {
            stage("F LINK", head, node + OFF_NEXT);
            wr32(head, node + OFF_NEXT);   /* the one and only firmware word */
            writes = 1u;
#if OSD_FIXUP
            wr32(nxt + 4u, node + OFF_NEXT);   /* keep the back link consistent */
            writes++;
#endif
            if (rd32(head) == node + OFF_NEXT) readback = 1u;
            else nfail |= 128u;
        }
    }
#endif

    if (nfail == 0u) {
        p = put_s(l, "RESULT OK n=");
        p = put_dec(p, cnt);
        p = put_s(p, " d=");
        p = put_dec(p, desc);
        p = put_s(p, " w=");
        p = put_dec(p, writes);
        p = put_s(p, " rw=");
        p = put_dec(p, readback);
        p = put_s(p, " id=");
        p = put_hex(p, id, 2);
    } else {
        p = put_s(l, "RESULT REJECT fail=");
        p = put_hex(p, nfail, 8);
        p = put_s(p, " n=");
        p = put_dec(p, cnt);
    }
    p = put_nl(p);
    emit(&f, l, p);
    x_close(&f);
    stage(nfail == 0u ? "Z OK" : "Z REJECT", nfail, writes);
    return 0;
}

/* the loader hands control to file+8; the 8-byte GXLD header is prepended by the build */
unsigned int payload_crc_placeholder;
