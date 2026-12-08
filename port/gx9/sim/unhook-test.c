/* unhook-test.c -- host verification of patch 31 (GX9 warm-restart unhook table) and of the
 * journal/TCB window predicates patch 33 shares with it.
 *
 * The camera half of unhook.h (uh_write / uh_run) stores to absolute firmware addresses under the
 * ARM interrupt lock and invalidates caches with `mcr p15`: it cannot run here and is NOT executed.
 * What *can* run is every decision uh_run() makes before it writes:
 *
 *   1. the GX9 geometry and the window predicates (uh_persistent / uh_nova / uh_target /
 *      uh_nova_ptr_site) -- pure arithmetic, taken verbatim from src/unhook.h;
 *   2. the 16-site table itself -- checked byte for byte against the GX9 plaintext
 *      (out/gx9_dec/*.bin, read-only): every UNHOOK_GX9_ADDR[i] must land in exactly one
 *      plaintext section and hold exactly UNHOOK_GX9_O[i], read the way uh_rd() reads it
 *      (two little-endian halfwords);
 *   3. the independent audit trail port/gx9/gen_unhook_gx9.py left in out/unhook_sites_gx9.tsv
 *      (16 OK rows: address, original word, GX80 instruction).  The table is not compared with
 *      itself: the TSV is a separate artifact generated from the same plaintext by another script.
 *
 * One deliberate mutation (flip a bit in a copy of the plaintext) proves the comparison is not
 * vacuous: the probe must report the mismatch.
 *
 * usage: unhook-test [out/gx9_dec dir] [--gate-selftest]   exit 0 = every check passed.
 */
#include "hostprobe.h"
#include "unhook_gen.h"

typedef struct { const char *name; unsigned int base, size; unsigned char *img; size_t len; } sec_t;

/* the GX9 plaintext sections and their link bases: the same four rows gen_unhook_gx9.py uses
 * (port/gx9/gen_unhook_gx9.py, G9_SEC).  Sizes are asserted below, so a truncated image is caught. */
static sec_t SEC[4] = {
    { "03_program.bin",   0x03e80000u, 0x00970000u, 0, 0 },
    { "05_postboot1.bin", 0x00c40000u, 0x00440000u, 0, 0 },
    { "06_postboot2.bin", 0x01080000u, 0x00740000u, 0, 0 },
    { "09_postboot5.bin", 0x01800000u, 0x001c0000u, 0, 0 },
};

/* exactly one section must contain [addr, addr+4) */
static int find_sec(unsigned int addr, int *idx, unsigned int *off)
{
    int hits = 0;
    for (int i = 0; i < 4; i++) {
        if (addr >= SEC[i].base && addr + 4 <= SEC[i].base + SEC[i].size) {
            *idx = i; *off = addr - SEC[i].base; hits++;
        }
    }
    return hits;
}

/* the consumer's read shape (uh_rd): two halfwords, little endian */
static unsigned int rd_uh(unsigned int addr, int *ok)
{
    int i; unsigned int o;
    if (find_sec(addr, &i, &o) != 1 || o + 4 > SEC[i].len) { *ok = 0; return 0; }
    *ok = 1;
    return rd16le(SEC[i].img + o) | rd16le(SEC[i].img + o + 2) << 16;
}

/* a Thumb-2 BL encoder, so the cold-boot guard can be fed a real NOVA hook word:
 * the guard only writes to a postboot site when the word there is a B.W/BL whose target lands in
 * the NOVA slot (uh_nova() + uh_target()).  Round-trip through uh_target() proves the decoder. */
static unsigned int bl_encode(unsigned int a, unsigned int target)
{
    int off = (int)(target - (a + 4));
    unsigned int s = off < 0, i1 = (unsigned int)(off >> 23) & 1, i2 = (unsigned int)(off >> 22) & 1;
    unsigned int j1 = ((~i1) & 1) ^ s, j2 = ((~i2) & 1) ^ s;
    unsigned int imm10 = (unsigned int)(off >> 12) & 0x3ff, imm11 = (unsigned int)(off >> 1) & 0x7ff;
    unsigned int h1 = 0xf000u | (s << 10) | imm10;
    unsigned int h2 = 0xd000u | (j1 << 13) | (j2 << 11) | imm11;      /* BL (not BLX) */
    return h1 | (h2 << 16);
}

static unsigned int tsv_u32(const char *s) { return (unsigned int)strtoul(s, 0, 0); }

int main(int argc, char **argv)
{
    int gate = gate_requested(argc, argv);
    const char *dir = "out/gx9_dec";
    for (int i = 1; i < argc; i++) if (argv[i][0] != '-') dir = argv[i];

    printf("unhook-test: patch 31 (GX9 unhook table) + the window predicates (data level, no ARM)\n");
    printf("    table: UNHOOK_GX9_N=%u  source: build/gx9/tree/src/unhook_tab.inc (verbatim)\n", (unsigned)UNHOOK_GX9_N);
    printf("    plaintext: %s/*.bin (read-only)\n", dir);

    /* ---------------------------------------------------------------- the plaintext */
    char path[512];
    for (int i = 0; i < 4; i++) {
        snprintf(path, sizeof path, "%s/%s", dir, SEC[i].name);
        SEC[i].img = read_file(path, &SEC[i].len);
        check(SEC[i].img != 0 && SEC[i].len == SEC[i].size,
              "%-18s %u B (link base %#010x, declared %#x)", SEC[i].name,
              (unsigned)SEC[i].len, SEC[i].base, SEC[i].size);
    }
    if (g_fails) { summary("unhook-test"); return gate_finish(gate); }

    /* ------------------------------------------------- table shape / audit trail */
    check(UNHOOK_GX9_N == 16, "UNHOOK_GX9_N == 16");
    {
        int mono = 1, inrange = 1, distinct = 1;
        for (int i = 0; i < (int)UNHOOK_GX9_N; i++) {
            if (UNHOOK_GX9_IDX[i] >= 68) inrange = 0;
            if (i && UNHOOK_GX9_IDX[i] <= UNHOOK_GX9_IDX[i - 1]) mono = 0;
            for (int j = 0; j < i; j++) if (UNHOOK_GX9_IDX[i] == UNHOOK_GX9_IDX[j]) distinct = 0;
        }
        check(inrange,  "every UNHOOK_GX9_IDX[i] is a GX80 table index (0..67)");
        check(mono,     "UNHOOK_GX9_IDX[] is strictly increasing (table order == audit order)");
        check(distinct, "the 16 indices are distinct");
    }

    /* --------------------------------------- 16 sites: window, alignment, original bytes */
    int hits_total = 0, word_ok = 0;
    for (int i = 0; i < (int)UNHOOK_GX9_N; i++) {
        unsigned int a = UNHOOK_GX9_ADDR[i], o = UNHOOK_GX9_O[i];
        int idx = -1; unsigned int off = 0;
        int hits = find_sec(a, &idx, &off);
        int ok = 0; unsigned int w = rd_uh(a, &ok);
        int postboot = UH_POSTBOOT(a) ? 1 : 0;
        int sec_is_pb = (idx == 1 || idx == 2 || idx == 3);

        check(hits == 1, "[%2d] %#010x resolves to exactly one plaintext section", i, a);
        check(uh_persistent(a) == 1, "[%2d] %#010x is in a persistent image window (uh_persistent)", i, a);
        check((a & 1u) == 0, "[%2d] %#010x is halfword aligned (uh_write: word store, or two halfwords high-first)", i, a);
        check(!(a >= UH_NOVA_LO && a < UH_NOVA_HI), "[%2d] %#010x is outside the NOVA slot %#x..%#x", i, a, UH_NOVA_LO, UH_NOVA_HI);
        check(postboot == sec_is_pb, "[%2d] %#010x UH_POSTBOOT=%d matches its section (%s)", i, a, postboot, SEC[idx < 0 ? 0 : idx].name);
        check(ok && w == o, "[%2d] %#010x holds %#010x (table O[%d] = %#010x, read as two halfwords)", i, a, w, i, o);
        if (ok && w == o) word_ok++;
        if (hits == 1) hits_total++;
    }
    check(word_ok == (int)UNHOOK_GX9_N, "16/16 original words match the GX9 plaintext");
    check(hits_total == (int)UNHOOK_GX9_N, "16/16 sites resolve to exactly one section");

    /* ----------------------------------------------- window predicates, boundaries */
    check(uh_persistent(UH_PROG_LO) == 1 && uh_persistent(UH_PROG_HI - 4) == 1, "prog window [%#x,%#x) is half-open at both ends", UH_PROG_LO, UH_PROG_HI);
    check(uh_persistent(UH_PROG_LO - 4) == 0 && uh_persistent(UH_PROG_HI) == 0, "prog window rejects %#x and %#x", UH_PROG_LO - 4, UH_PROG_HI);
    check(uh_persistent(UH_PB12_LO) == 1 && uh_persistent(UH_PB12_HI) == 0, "postboot1+2 window [%#x,%#x) is half-open", UH_PB12_LO, UH_PB12_HI);
    check(uh_persistent(UH_PB5_LO) == 1 && uh_persistent(UH_PB5_HI) == 0, "postboot5 window [%#x,%#x) is half-open", UH_PB5_LO, UH_PB5_HI);
    check(uh_persistent(UH_NOVA_LO) == 0 && uh_persistent(UH_NOVA_HI - 4) == 0, "the NOVA slot is NOT a persistent image range");
    check(uh_persistent(UH_PB12_HI) == 0 && uh_persistent(UH_PB12_HI + 4) == 0, "the gap %#x..%#x between postboot1+2 and postboot5 is not persistent", UH_PB12_HI, UH_PB5_LO);
    check(UH_POSTBOOT(UH_PB12_LO) && UH_POSTBOOT(UH_PB5_HI - 4) && !UH_POSTBOOT(UH_PROG_LO), "UH_POSTBOOT() covers both postboot ranges and not the program");

    /* --------------------------------------------------------- uh_nova / uh_target */
    check(uh_nova(UH_NOVA_LO) == 1 && uh_nova(UH_NOVA_HI - 4) == 1, "uh_nova: a plain pointer into the slot");
    check(uh_nova(UH_NOVA_LO - 4) == 0 && uh_nova(UH_NOVA_HI) == 0, "uh_nova: rejects a pointer outside the slot");
    check(uh_nova_ptr_site(0x01000000u, UH_NOVA_LO) == 1, "uh_nova_ptr_site: a firmware RAM word holding a slot pointer");
    check(uh_nova_ptr_site(0x00a00000u, UH_NOVA_LO) == 0, "uh_nova_ptr_site: rejects a site inside the slot itself");
    check(uh_nova_ptr_site(0x01000000u, UH_NOVA_HI) == 0, "uh_nova_ptr_site: rejects a value outside the slot");
    {
        int enc_ok = 1, dec_ok = 1, guard_ok = 1;
        unsigned int tgt[4] = { UH_NOVA_LO + 0x100u, 0x00a13000u, UH_NOVA_HI - 0x1000u, 0x00a00000u };
        unsigned int site[4] = { 0x00cbd47cu, 0x00c59628u, 0x00d2824eu, 0x00c42032u };
        for (int i = 0; i < 4; i++) {
            unsigned int w = bl_encode(site[i], tgt[i]);
            unsigned int back = uh_target(site[i], w);
            if (back != tgt[i]) dec_ok = 0;
            if (!uh_nova(w)) enc_ok = 0;
            /* the cold-boot postboot guard: uh_nova(w) && target-NOVA_LO < span */
            if (!(uh_nova(w) && back - UH_NOVA_LO < UH_NOVA_SPAN)) guard_ok = 0;
        }
        check(enc_ok,  "4 synthetic B.W/BL words at real postboot sites look like NOVA branches (uh_nova)");
        check(dec_ok,  "uh_target() decodes those synthetic branches back to their targets");
        check(guard_ok, "the cold-boot postboot guard accepts a real NOVA hook (4/4)");
    }
    {
        /* the firmware originals at those sites must NOT look like NOVA hooks, so a cold boot that
         * still holds original bytes is skipped by the guard (this is the guard's fail-safe). */
        int all_skip = 1;
        for (int i = 0; i < (int)UNHOOK_GX9_N; i++) {
            unsigned int a = UNHOOK_GX9_ADDR[i], o = UNHOOK_GX9_O[i];
            if (!UH_POSTBOOT(a)) continue;
            if (o >= UH_NOVA_LO && o < UH_NOVA_HI) { all_skip = 0; continue; }
            if (uh_nova(o) && uh_target(a, o) - UH_NOVA_LO < UH_NOVA_SPAN) all_skip = 0;
        }
        check(all_skip, "no postboot original word passes the cold-boot guard (it would be a false hook)");
    }

    /* ------------------------------- independent audit trail: out/unhook_sites_gx9.tsv */
    {
        size_t len = 0;
        unsigned char *buf = read_file("out/unhook_sites_gx9.tsv", &len);
        int ok_rows = 0, bad = 0, bl_checked = 0, bl_ok = 0;
        check(buf != 0, "read the generator's audit trail out/unhook_sites_gx9.tsv");
        if (buf) {
            int seen_idx[68] = { 0 };
            unsigned int tsv_a[68] = { 0 }, tsv_o[68] = { 0 }, tsv_g80a[68] = { 0 }, tsv_g80o[68] = { 0 };
            const char *tsv_insn[68];
            memset(tsv_insn, 0, sizeof tsv_insn);
            char *p = (char *)buf, *end = (char *)buf + len;
            while (p < end) {
                char *eol = strchr(p, '\n');
                if (!eol) eol = end;
                if (*eol) *eol = 0;
                if (p[0] >= '0' && p[0] <= '9') {                 /* a data row, not the header */
                    char *col[11]; int nc = 0;
                    char *q = p;
                    while (q < eol && nc < 11) {
                        char *tab = strchr(q, '\t');
                        col[nc++] = q;
                        if (!tab) break;
                        *tab = 0;
                        q = tab + 1;
                    }
                    if (nc >= 10 && !strcmp(col[7], "OK")) {
                        int idx = atoi(col[0]);
                        if (idx >= 0 && idx < 68) {
                            seen_idx[idx] = 1; ok_rows++;
                            tsv_a[idx] = tsv_u32(col[4]);
                            tsv_o[idx] = tsv_u32(col[5]);
                            tsv_g80a[idx] = tsv_u32(col[2]);   /* gx80_v13: the table's original word is the v1.3 one */
                            tsv_g80o[idx] = tsv_u32(col[3]);
                            tsv_insn[idx] = col[9];
                        }
                    }
                }
                p = eol + 1;
            }
            check(ok_rows == 16, "the TSV has exactly 16 status=OK rows (found %d)", ok_rows);
            for (int i = 0; i < (int)UNHOOK_GX9_N; i++) {
                int idx = UNHOOK_GX9_IDX[i];
                if (!seen_idx[idx]) { bad++; continue; }
                if (tsv_a[idx] != UNHOOK_GX9_ADDR[i] || tsv_o[idx] != UNHOOK_GX9_O[i]) bad++;
            }
            check(bad == 0, "all 16 table rows equal their independent TSV row (address + original word)");
            /* the GX80 side of the TSV carries the instruction; uh_target() must reproduce a BL target */
            for (int idx = 0; idx < 68; idx++) {
                const char *s;
                if (!seen_idx[idx] || !(s = strstr(tsv_insn[idx], "bl #0x"))) continue;
                unsigned int want = tsv_u32(s + 4);
                unsigned int got = uh_target(tsv_g80a[idx], tsv_g80o[idx]);
                bl_checked++;
                if (got == want) bl_ok++;
            }
            check(bl_checked >= 6 && bl_ok == bl_checked,
                  "uh_target() decodes every BL in the TSV (%d/%d) to the instruction's own target", bl_ok, bl_checked);
            free(buf);
        }
    }

    /* ------------------------------------------------------- journal header validation */
    {
        static unsigned char jb[0x200];
        volatile nj_hdr *j = (volatile nj_hdr *)jb;
        memset(jb, 0, sizeof jb);
        check(NJ_CAP == 244 && NJ_END - NJ_AT == 0x1700u, "journal geometry: 0x1700 B at %#x -> NJ_CAP=%u entries", NJ_AT, (unsigned)NJ_CAP);
        j->magic = NJ_MAGIC; j->inv = ~NJ_MAGIC; j->n = 3;
        check(uh_journal_valid(j, NJ_CAP) == 1, "uh_journal_valid: magic + inv + n<=cap");
        j->n = NJ_CAP + 1; check(uh_journal_valid(j, NJ_CAP) == 0, "uh_journal_valid: rejects n>cap");
        j->n = 0; j->inv = 0; check(uh_journal_valid(j, NJ_CAP) == 0, "uh_journal_valid: rejects a bad inv");
        j->inv = ~NJ_MAGIC; j->magic = 0; check(uh_journal_valid(j, NJ_CAP) == 0, "uh_journal_valid: rejects a bad magic");
        /* uh_journal_alive rejects non-TCB pointers without touching memory (no deref here) */
        j->task_fn = 0x1234;
        j->tcb = TCB_BASE - 4;                 check(uh_journal_alive(j) == 0, "uh_journal_alive: tcb below TCB_BASE -> 0");
        j->tcb = TCB_BASE + TCB_MAX * TCB_STRIDE; check(uh_journal_alive(j) == 0, "uh_journal_alive: tcb at the one-past-the-end pointer -> 0");
        j->tcb = TCB_BASE + 2;                 check(uh_journal_alive(j) == 0, "uh_journal_alive: unaligned/off-stride tcb -> 0");
        j->tcb = TCB_BASE + TCB_STRIDE + 4;    check(uh_journal_alive(j) == 0, "uh_journal_alive: stride+4 (not on a stride boundary) -> 0");
    }

    /* ----------------------------- the mutation check: the comparison is not vacuous */
    {
        unsigned int site0 = UNHOOK_GX9_ADDR[0];
        int i = -1; unsigned int o = 0;
        if (find_sec(site0, &i, &o) == 1) {
            unsigned char save = SEC[i].img[o];
            SEC[i].img[o] ^= 0x01;
            int ok = 0; unsigned int w = rd_uh(site0, &ok);
            check(ok && w != UNHOOK_GX9_O[0], "mutation: one flipped bit at %#010x is detected (%#010x != %#010x)", site0, w, UNHOOK_GX9_O[0]);
            SEC[i].img[o] = save;
            w = rd_uh(site0, &ok);
            check(ok && w == UNHOOK_GX9_O[0], "mutation restored: %#010x matches again", site0);
        } else {
            check(0, "mutation: site 0 did not resolve");
        }
        /* a fabricated site inside the NOVA slot must not be accepted as a persistent site */
        check(uh_persistent(UH_NOVA_LO + 0x1000u) == 0 && uh_persistent(UH_PROG_LO + 0x10u) == 1,
              "a fabricated site in the NOVA slot is not persistent (a program site is)");
    }

    for (int i = 0; i < 4; i++) free(SEC[i].img);
    summary("unhook-test");
    return gate_finish(gate);
}
