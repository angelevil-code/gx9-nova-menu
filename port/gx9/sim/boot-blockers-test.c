/* boot-blockers-test.c -- host verification of patch 34 (GX9 boot blockers: the key-scan word probe
 * and the USB monitor mailbox).
 *
 * Three layers, all without a camera:
 *
 *  A. mailbox constants -- the arithmetic the patch is built on.  src/fw.c puts the monitor block at
 *     loader_status + 0x40 and the USB mailbox at block + 0x40; the GX9 loader slot is
 *     program+0x1F000 = 0x03E9F000 and our loader stub keeps loader_status at slot+0x100
 *     (port/gx9/loader_gx9.S).  The 0x80-byte block must sit in the slot's 4 KiB FF hole.
 *     The 5 _Static_assert lines are extracted verbatim into mailbox_gen.h, so compiling this probe
 *     is itself part of the check; this file re-derives the same numbers and verifies the hole in the
 *     real plaintext (out/gx9_dec/03_program.bin, read-only).
 *     "assembly-level grep, not executed": the two constants are parsed out of the loader's assembly
 *     source and must satisfy LOADER_STATUS == SLOT_BASE + 0x100.
 *
 *  B. the key-word probe state machine -- src/fw.c's key_mask_shape_ok() and key_word_probe()
 *     (sentinel -> wait -> two samples -> shape check -> fallback) plus the wait-loop retry block and
 *     the two consumer statements that gate the DISP. safe start, all copied verbatim.  The periodic
 *     key writer is modelled in dly_tsk(): it writes the next sample of a recorded or synthetic
 *     sequence into the real word at KEY_WORD_GX9 (a mapped page).  Inputs: RAM sequences recorded on
 *     the camera (out/ram_snap/live/*), synthetic key-mask sequences built from the K_* masks in
 *     src/plat.h, and forged bad sequences.  Only "enable" for a writer-owned key-mask shape, and
 *     never a safe start / -100 from an unverified word.
 *
 *  C. the -100 reachability check -- nova_entry()'s GX80 safe-start guard is inside an #else arm;
 *     this probe walks the preprocessor nesting of the real fw.c and asserts it is NOT compiled for
 *     a model-15 (GX9) build (build-sim.sh additionally greps the preprocessed output).
 *
 * usage: boot-blockers-test [src/fw.c] [--gate-selftest]     exit 0 = every check passed.
 */
#include "hostprobe.h"
#include "mailbox_gen.h"
#include "boot_gen.h"

/* ---------------------------------------------------------------- the periodic key writer model */
#define W_NONE   0            /* the address has no writer: the sentinel survives */
#define W_ALWAYS 1            /* a writer owns the word: one sample per dly_tsk() call */
#define W_ONCE   2            /* the writer dies after the first sample */
static const u32 *W_SEQ;
static int W_N, W_I, W_MODE, W_WRITES;

static void dly_tsk(u32 ticks)
{
    (void)ticks;
    if (W_MODE == W_NONE || W_N < 1) return;
    u32 v = W_SEQ[W_I < W_N ? W_I : W_N - 1];
    if (W_MODE == W_ONCE && W_WRITES >= 1) return;
    *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = v;
    W_WRITES++;
    if (W_I < W_N - 1) W_I++;
}

/* boot_led() is the camera's indicator: here it just records which stage was reported */
static int LED_stage = -1, LED_calls;
static void boot_led(int stage) { LED_stage = stage; LED_calls++; }

static void wsetup_at(const u32 *seq, int n, int mode, u32 init)
{
    W_SEQ = seq; W_N = n; W_I = 0; W_MODE = mode; W_WRITES = 0;
    *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = init;          /* whatever RAM held before the probe */
}
static void wsetup(const u32 *seq, int n, int mode) { wsetup_at(seq, n, mode, 0x5a5a5a5au); }

static u32 wprobe(void) { return key_word_probe(KEY_WORD_GX9); }
static u32 wword(void) { return *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9; }

/* --------------------------------------------- recorded RAM sequences (out/ram_snap/live) */
static int load_snap(const char *block, unsigned int off, u32 *out, int max)
{
    char path[512];
    int n = 0;
    for (int i = 0; i < max; i++) {
        snprintf(path, sizeof path, "out/ram_snap/live/s%04d/%s.bin", i, block);
        FILE *f = fopen(path, "rb");
        if (!f) break;                                     /* end of the recording */
        fclose(f);
        size_t len = 0;
        unsigned char *b = read_file(path, &len);
        if (!b) break;
        if (off + 4 <= len) out[n++] = rd32le(b + off);
        free(b);
    }
    return n;
}

/* ------------------------------------------------------ preprocessor-arm classifier for -100 */
/* Split `text` in place (newlines -> NUL) and return the line count; lines[] gets the pointers. */
static int split_lines(char *text, char **lines, int max)
{
    int n = 0;
    char *p = text;
    while (*p && n < max) {
        lines[n++] = p;
        char *e = strchr(p, '\n');
        if (!e) break;
        *e = 0;
        p = e + 1;
    }
    return n;
}

/* Find the line that contains `needle`; then walk upwards through the #if/#else/#endif nesting and
 * report the opening #if line and whether an #else was crossed.  Returns the hit line index or -1. */
static int arm_of_line(char **lines, int nlines, const char *needle,
                       int *if_line, int *else_line)
{
    int hit = -1, depth = 0;
    *if_line = -1; *else_line = -1;
    for (int i = 0; i < nlines; i++) if (strstr(lines[i], needle)) { hit = i; break; }
    if (hit < 0) return -1;
    for (int i = hit; i >= 0; i--) {
        char *s = lines[i];
        while (*s == ' ' || *s == '\t') s++;
        if (!strncmp(s, "#endif", 6)) depth++;
        else if (!strncmp(s, "#else", 5)) { if (depth) depth--; else if (*else_line < 0) *else_line = i; }
        else if (!strncmp(s, "#if", 3)) {
            if (depth) depth--;
            else { *if_line = i; break; }
        }
    }
    return hit;
}

int main(int argc, char **argv)
{
    int gate = gate_requested(argc, argv);
    const char *fwc = "build/gx9/tree/src/fw.c";
    for (int i = 1; i < argc; i++) if (argv[i][0] != '-') fwc = argv[i];

    printf("boot-blockers-test: patch 34 (key-word probe state machine + GX9 monitor mailbox)\n");
    if (!map_pages(KEY_WORD_GX9, 0x1000)) {
        printf("boot-blockers-test: FAILED (cannot map the key word page)\n");
        return gate_finish(gate);
    }

    /* ================================================= A. the mailbox constants */
    printf("-- A. monitor block / USB mailbox (constants + plaintext hole)\n");
    check(MB_LOADER_STATUS == 0x03e9f100u, "MB_LOADER_STATUS = %#010x (loader slot 0x03E9F000 + 0x100)", MB_LOADER_STATUS);
    check(MB_BLOCK == 0x03e9f140u, "MB_BLOCK = %#010x = loader_status + 0x40", MB_BLOCK);
    check(MB_ADDR == 0x03e9f180u, "MB_ADDR = %#010x = block + 0x40 (the +0x80 relation)", MB_ADDR);
    check(MB_ADDR - MB_LOADER_STATUS == 0x80u, "mailbox - loader_status = 0x80 (0x40 + 0x40)");
    check(MB_BLOCK_END == MB_BLOCK + 0x80u, "the cleared block is 0x80 B: %#010x..%#010x", MB_BLOCK, MB_BLOCK_END);
    check(MB_BLOCK_END <= 0x03ea0000u, "the block ends inside the 4 KiB loader slot (%#010x <= 0x03ea0000)", MB_BLOCK_END);
    check(MB_BLOCK >= MB_LOADER_STATUS + 0x20u, "the block does not overlap loader_status (+0x20 guard)");
    check(0x03e9f000u + 0x100u == MB_LOADER_STATUS, "the loader slot + 0x100 relation still holds");

    /* the slot really is a 4 KiB hole of FF in the GX9 plaintext (and the block lands inside it) */
    {
        size_t len = 0;
        unsigned char *img = read_file("out/gx9_dec/03_program.bin", &len);
        unsigned int prog_base = 0x03e80000u;
        check(img != 0 && len == 0x970000u, "read out/gx9_dec/03_program.bin (%u B, link base %#x)", (unsigned)len, prog_base);
        if (img) {
            int all_ff = 1;
            for (unsigned int o = 0x1f000; o < 0x20000; o++) if (img[o] != 0xff) { all_ff = 0; break; }
            check(all_ff, "the loader slot 0x03E9F000..0x03EA0000 is 4 KiB of FF in the image (a hole, not code)");
            int blk_ff = 1;
            for (unsigned int a = MB_BLOCK; a < MB_BLOCK_END; a++)
                if (img[a - prog_base] != 0xff) { blk_ff = 0; break; }
            check(blk_ff, "the 0x80-byte monitor block %#010x..%#010x is FF in the image", MB_BLOCK, MB_BLOCK_END);
            /* a deliberately wrong block (GX80 address) would NOT be in the hole: the check is not vacuous */
            check(!(0x003f140u >= prog_base && 0x003f140u < prog_base + 0x970000u), "the GX80 block 0x3F140 is not a GX9 program address");
            free(img);
        }
    }

    /* assembly-level grep (not executed): the loader's own constants */
    {
        size_t n = 0;
        char *s = (char *)read_file("port/gx9/loader_gx9.S", &n);
        unsigned int slot = 0, status = 0;
        int got_slot = 0, got_status = 0, got_pool = 0, got_org = 0;
        check(s != 0, "read port/gx9/loader_gx9.S (assembly source, grepped, not assembled)");
        if (s) {
            char *p = strstr(s, "#define SLOT_BASE");
            if (p) { slot = (unsigned int)strtoul(strchr(p, '0'), 0, 0); got_slot = 1; }
            p = strstr(s, "#define LOADER_STATUS");
            if (p) { status = (unsigned int)strtoul(strchr(p, '0'), 0, 0); got_status = 1; }
            got_pool = strstr(s, ".word   LOADER_STATUS") != 0 || strstr(s, ".word LOADER_STATUS") != 0;
            got_org = strstr(s, ".org    0x100, 0xFF") != 0 || strstr(s, ".org 0x100, 0xFF") != 0;
            check(got_slot && slot == 0x03e9f000u, "loader_gx9.S: SLOT_BASE = %#010x (program + 0x1F000)", slot);
            check(got_status && status == MB_LOADER_STATUS, "loader_gx9.S: LOADER_STATUS = %#010x == MB_LOADER_STATUS", status);
            check(got_slot && got_status && status == slot + 0x100u, "loader_gx9.S: LOADER_STATUS == SLOT_BASE + 0x100");
            check(got_pool, "loader_gx9.S: the literal pool holds LOADER_STATUS (.word LOADER_STATUS)");
            check(got_org, "loader_gx9.S: .org 0x100,0xFF puts the status block after the code+pool");
            free(s);
        }
        /* the camera-side _Static_assert lines are compiled into this probe via mailbox_gen.h */
        size_t n2 = 0;
        char *f = (char *)read_file(fwc, &n2);
        int mb_asserts = 0;
        if (f) {
            for (char *p = f; (p = strstr(p, "_Static_assert")); p++) {
                char *eol = strchr(p, '\n');
                if (!eol) break;
                char save = *eol; *eol = 0;
                if (strstr(p, "MB_")) mb_asserts++;
                *eol = save;
            }
        }
        check(mb_asserts == 5, "src/fw.c carries 5 MB_* _Static_assert guards (compiled into this probe): %d", mb_asserts);
        free(f);
    }

    /* ================================================= B. the key-word probe state machine */
    printf("-- B. key-word probe (sentinel -> wait -> two samples -> shape -> fallback)\n");
    {
        /* the shape predicate, on the K_* mask itself */
        unsigned int K_ALL = 0x0008bdfbu;
        check(key_mask_shape_ok(0) == 1, "shape: 0 (no key held) is a key mask");
        check(key_mask_shape_ok(K_ALL) == 1, "shape: the full mask %#x is a key mask", K_ALL);
        check(key_mask_shape_ok(K_DISP | K_MENU | K_FN1) == 1, "shape: K_DISP|K_MENU|K_FN1 is a key mask");
        check_reject(key_mask_shape_ok(K_ALL + 1u) == 0, "shape: a bit above the mask is rejected");
        check_reject(key_mask_shape_ok(0x80000000u) == 0, "shape: bit 31 is rejected");
        check_reject(key_mask_shape_ok(0xffffffffu) == 0, "shape: 0xFFFFFFFF is rejected");

        /* the sentinel is never a key mask: while the probe holds it, nothing can read it as DISP. */
        check_reject(key_mask_shape_ok(KEY_PROBE_BAD) == 0, "shape: the sentinel KEY_PROBE_BAD itself is rejected");

        /* -- recorded RAM sequences from the camera -- */
        static u32 rec_counter[200], rec_const[200];
        int nc = load_snap("05ec2c00", 0x70, rec_counter, 200);     /* 0x05EC2C70: a smoothly changing word */
        int nk = load_snap("0621a000", 0x1A8, rec_const, 200);      /* 0x0621A1A8: a constant word */
        check(nc >= 20, "loaded %d recorded samples of 0x05EC2C70 (out/ram_snap/live/*/05ec2c00.bin +0x70)", nc);
        check(nk >= 20, "loaded %d recorded samples of 0x0621A1A8 (out/ram_snap/live/*/0621a000.bin +0x1a8)", nk);

        if (nc >= 2) {
            u32 r;
            wsetup(rec_counter, nc, W_ALWAYS);
            r = wprobe();
            check_reject(r == 0, "recorded 0x05EC2C70 has a periodic writer but is NOT key-mask shaped -> probe 0");
            check(W_WRITES >= 1, "the writer model did write the word (%d write(s)); the probe did not just miss it", W_WRITES);
        }
        if (nk >= 2) {
            u32 r0 = rec_const[0], r;
            wsetup_at(rec_const, nk, W_NONE, r0);              /* the word holds the recorded value */
            r = wprobe();
            check_reject(r == 0, "recorded 0x0621A1A8 (constant %#010x, no writer) -> probe 0", r0);
            check(wword() == r0, "the probe restored the original word %#010x after the sentinel test", r0);
        }

        /* -- synthetic key-mask writer: the one case that may enable safe start -- */
        {
            static u32 good[2] = { 0u, 0u };
            good[0] = K_MENU; good[1] = K_DISP | K_MENU;
            wsetup(good, 2, W_ALWAYS);
            check(wprobe() == KEY_WORD_GX9, "a periodic writer of key masks (K_MENU then K_DISP|K_MENU) -> the address is verified");

            good[0] = 0u; good[1] = 0u;
            wsetup(good, 2, W_ALWAYS);
            check(wprobe() == KEY_WORD_GX9, "no key held (0 then 0) is a valid key mask too -> verified");
        }
        /* -- forged bad sequences: every one must fail closed -- */
        {
            static u32 b1[2] = { 0x80000000u, 0x80000000u };
            static u32 b2[2] = { 0u, 0x8bdfcu };
            static u32 b3[2] = { 0u, 0xffffffffu };
            static u32 b4[1] = { KEY_PROBE_BAD };              /* a writer that writes the sentinel itself */
            static u32 b5[1] = { K_DISP };                     /* a writer that dies after one real sample */
            wsetup(b1, 2, W_ALWAYS);
            check_reject(wprobe() == 0, "forged sequence: bit-31 words -> 0");
            wsetup(b2, 2, W_ALWAYS);
            check_reject(wprobe() == 0, "forged sequence: first sample is a key mask, the sampled one is not -> 0");
            wsetup(b3, 2, W_ALWAYS);
            check_reject(wprobe() == 0, "forged sequence: a key mask, then 0xFFFFFFFF (all ones) -> 0");
            wsetup(b4, 1, W_ALWAYS);
            check_reject(wprobe() == 0, "a writer that only ever writes the sentinel is indistinguishable from none -> 0");
            wsetup(b5, 1, W_ONCE);
            check(wprobe() == KEY_WORD_GX9, "a writer that dies after one key-mask sample still leaves a key mask -> verified");
            wsetup(0, 0, W_NONE);
            check_reject(wprobe() == 0, "no writer at all -> 0 (the sentinel survives)");
            check(wword() == 0x5a5a5a5au, "the no-writer case restored the pre-probe word (%#010x)", wword());
        }

        /* -- the wait-loop retry: 4 attempts, 120 ms apart, then disabled -- */
        {
            static u32 bad[2] = { 0xffffffffu, 0xffffffffu };
            nova_key_word = 0; key_probe_last = 0; key_probe_tries = 0; nova_boot.flags = 0;
            wsetup(bad, 2, W_ALWAYS);
            check(boot_retry_pump(0) == 0 && key_probe_tries == 1, "retry pump t=0: first attempt (tries=1)");
            check(boot_retry_pump(50) == 0 && key_probe_tries == 1, "retry pump t=50: 49 ms since the last attempt -> no retry (2 samples stay within one period)");
            check(boot_retry_pump(200) == 0 && key_probe_tries == 2, "retry pump t=200: second attempt (tries=2)");
            check(boot_retry_pump(400) == 0 && key_probe_tries == 3, "retry pump t=400: third attempt (tries=3)");
            check((nova_boot.flags & 3u) == 0u, "flags bits 0-1 still 0 (not verified, not disabled)");
            check(boot_retry_pump(600) == 0 && key_probe_tries == 4, "retry pump t=600: fourth and last attempt (tries=4)");
            check((nova_boot.flags & 3u) == 2u, "flags bits 0-1 = 2: the probe is disabled, safe start stays out");
            check(boot_retry_pump(900) == 0 && key_probe_tries == 4, "retry pump t=900: no more attempts after KEY_PROBE_TRIES");

            /* the same machine with a good writer verifies on the first pump */
            static u32 good[2] = { 0u, 0u };
            good[0] = K_MENU; good[1] = 0u;
            nova_key_word = 0; key_probe_last = 0; key_probe_tries = 0; nova_boot.flags = 0;
            wsetup(good, 2, W_ALWAYS);
            check(boot_retry_pump(0) == KEY_WORD_GX9 && (nova_boot.flags & 3u) == 1u,
                  "retry pump with a key-mask writer: verified on attempt 1, flags bits 0-1 = 1");
        }

        /* -- the consumers: only a verified address is read; a bad probe can never reach NB_SAFE -- */
        {
            u32 disp = 0;
            nova_key_word = 0;                                  /* a failed / not-yet-done probe */
            *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = K_DISP;  /* even if stale RAM holds DISP. */
            check(boot_safe_start(1000, 0, &disp) == 0, "unverified word + DISP. in RAM -> NOT a safe start (the address is never read)");
            check(S.raw_keys_boot == 0u, "unverified word: S.raw_keys_boot = 0 (the ?: short-circuits the read)");
            check(disp == 0u, "unverified word: the 1 s DISP. timer never starts (disp_since stays 0)");
            check(boot_safe_start(5000, 0, &disp) == 0 && nova_boot.stage != NB_SAFE,
                  "unverified word: a second scan 4 s later is still not a safe start (stage %u != %d)", nova_boot.stage, NB_SAFE);
            *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = 0xffffffffu;
            check(boot_safe_start(1000, 0, &disp) == 0, "unverified word + 0xFFFFFFFF in RAM -> still NOT a safe start");

            nova_key_word = KEY_WORD_GX9;
            *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = K_DISP | K_MENU;
            disp = 0;
            check(boot_safe_start(1000, 0, &disp) == 0, "verified word, first scan with DISP. held -> timer starts, no safe start yet");
            check(disp == 1000u, "verified word: disp_since = %u (the hold is timed from this scan)", disp);
            check(boot_safe_start(1500, disp, &disp) == 0, "verified word, 0.5 s held -> still waiting");
            check(boot_safe_start(2000, disp, &disp) == 1, "verified word, 1.0 s held -> safe start (the DISP. block is honoured)");
            check(nova_boot.stage == NB_SAFE, "verified word: stage == NB_SAFE (%d)", NB_SAFE);
            check(LED_calls >= 1 && LED_stage == NB_SAFE, "verified word: boot_led(%d) was called for the safe-start stage", LED_stage);

            *(volatile u32 *)(ULONG_PTR)KEY_WORD_GX9 = K_MENU;
            check(boot_safe_start(1000, 0, &disp) == 0 && disp == 0u, "verified word + only MENU held -> no safe start, timer stays 0");
        }
    }

    /* ================================================= C. -100 is not reachable in a model-15 build */
    printf("-- C. nova_entry()'s -100 guard is the GX80 arm only\n");
    {
        size_t n = 0;
        char *src = (char *)read_file(fwc, &n);
        check(src != 0, "read %s for the preprocessor-arm check", fwc);
        if (src) {
            enum { MAXL = 4000 };
            static char *lines[MAXL];
            int nl = split_lines(src, lines, MAXL);
            int if1 = -1, el1 = -1, hit1 = -1, if2 = -1, el2 = -1, hit2 = -1;
            hit1 = arm_of_line(lines, nl, "return -100;", &if1, &el1);
            check(nl > 100, "parsed %d source lines of fw.c", nl);
            check(hit1 >= 0, "found the `return -100` line in nova_entry()");
            check(hit1 >= 0 && el1 >= 0 && el1 < hit1, "-100 sits in an #else arm (line %d, #else at %d)", hit1, el1);
            check(if1 >= 0 && el1 > if1 && strstr(lines[if1], "FWID_GX9_ID") != 0,
                  "the enclosing #if is `#if NOVA_FW == FWID_GX9_ID` (%s)", if1 >= 0 ? lines[if1] : "?");
            /* the GX9 arm of that block (between #if and #else) must not mention the GX80 address */
            int arm_clean = (if1 >= 0 && el1 > if1) ? 1 : 0;
            for (int i = if1 + 1; i < el1; i++) if (strstr(lines[i], "0x01fc88bc")) arm_clean = 0;
            check(arm_clean, "the GX9 arm never mentions the GX80 key-scan address 0x01FC88BC");
            /* positive control for the classifier: a line known to be in the GX9 arm */
            hit2 = arm_of_line(lines, nl, "S.raw_keys_boot = nova_key_word", &if2, &el2);
            check(hit2 >= 0 && if2 >= 0 && el2 < 0 && strstr(lines[if2], "FWID_GX9_ID") != 0,
                  "classifier control: the GX9 key-word assignment is in the #if arm (no #else crossed)");
            free(src);
        }
    }

    summary("boot-blockers-test");
    return gate_finish(gate);
}
