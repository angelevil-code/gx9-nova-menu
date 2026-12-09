/* nandbak.h -- every address, length and rule the factory-partition backup payload uses.
 *
 * PROVENANCE (all of it re-derived in this directory, none of it copied from the third party):
 *
 *  0x041FFECE  the firmware's logical NAND read, `int f(u32 logical_addr, void *dst, u32 len)`,
 *              returning 0 on success and -1 on failure.  The 4 bytes at that address in our own
 *              decrypted image are `2d e9 f0 47` = `push.w {r4-r10, lr}`.  The listing, the
 *              argument registers and the return value are in README.md 2 and are asserted by
 *              check_nandbak.py (the disassembly) and test_nandbak.py (the whole contract).
 *
 *              ADDRESS SPACE.  The project's GX9 convention (reports/g9-crosswalk.md 3.3, four
 *              public addresses matched uniquely) is
 *
 *                  VA = 0x03E80000 + (offset inside out/gx9_dec/03_program.bin)
 *
 *              so 0x041FFECE is program.bin offset 0x37FECE, which is where the bytes above live.
 *              The UPD section's load_addr (0x00080000) is NOT part of that sum: 0x041FFECE with
 *              load_addr added lands on `b5f9 0200 ff f7 a6 ff`, which is not this function.  The
 *              four known-good addresses in g9-crosswalk.md use the same rule.
 *
 *              THUMB BIT.  The code at 0x041FFECE is Thumb, so a C function pointer must be the
 *              ODD address 0x041FFECF (PAYLOAD-RULES 9: calling an even address switches to ARM
 *              state and the camera dies).  The report prints both and never confuses them.
 *
 *  logical address of a partition = (UPD load_addr - 0x00C40000) + 0x40000000
 *              (the third party's formula, re-derived here from reports/gx9_toc.json: the
 *              subtraction removes postboot1's base 0x00C40000, the addition maps the whole
 *              postboot/EEPROM area to the NAND logical window).  Six of the third party's values
 *              reproduce exactly from our own table (postboot3, eep_ow_a/b, eep_adj, eep_fix,
 *              ninsho_db), which is why the four they did NOT give (eep_net_a/b, wifi_info,
 *              nfc_info) can be computed with the same rule.
 *
 *  the read function's own bounds: logical in [0x40000000, 0x470C0000) and logical+len <=
 *              0x470C0000.  Both constants appear as literals at 0x04200130 / 0x04200134 and are
 *              checked at 0x041FFEF2 / 0x041FFEFC of the listing.
 *
 * READ-ONLY.  This image contains NO camera-memory store at all: there is no p_poke*, no
 * probe_store32, no code patch, no NAND command/erase entry.  The only mutating calls are fs_*
 * (the SD card) and the read function above.  check_nandbak.py asserts it; test_nandbak.py proves
 * it under unicorn with a write hook over the whole firmware window.
 */
#pragma once

/* --------------------------------------------------------------------------- card contract */
/* 8.3 names: the card the operator already uses (novahold/navv5/navprobe), unchanged. */
#define NB_LOG_PATH   "a:\\NOVAHOLD.LOG"
#define NB_CFG_PATH   "a:\\NOVAHOLD.CFG"
#define NB_CFG_ALT    "a:\\HOOKDRAW.CFG"
/* one raw file per partition, 8.3, card root (no mkdir: fs_* has no directory call here) */
#define NB_SINGLE_FILE "a:\\NBSINGLE.BIN"

/* --------------------------------------------------------------------------- the one entry */
/* code address (even, Thumb) and the pointer we actually branch to (odd) */
#define NAND_READ_CODE 0x041FFECEu
#define NAND_READ_FN   0x041FFECFu

/* the logical window the read function accepts (its own literals, listing 0x041FFEF2/0x041FFEFC) */
#define NAND_LO        0x40000000u
#define NAND_HI        0x470C0000u

/* --------------------------------------------------------------------------- the self-check */
/* Official v1.5 postboot3: IEEE CRC32 0x989B8927.  We reproduce it offline from
 * out/gx9_dec/07_postboot3.bin (131,072 B) before the flight; on the camera the same block must
 * produce the same value or the log says match=0 and the report has to explain why. */
#define GATE_CRC       0x989B8927u
#define GATE_IDX       0u                       /* postboot3 is the first block we read       */

/* --------------------------------------------------------------------------- the plan
 * logical = (load_addr - 0x00C40000) + 0x40000000, straight out of reports/gx9_toc.json.
 * len = the section's own size (the partition sizes agree: nine are 128 KiB, ninsho_db is 640 KiB).
 * `file` is what FULL=1 writes; the log always carries name/logical/len/crc32/head. */
typedef struct {
    const char *name;
    u32 logical;
    u32 len;
    const char *file;
} nb_blk;

#define NB_NBLK 10u

static const nb_blk NB_PLAN[NB_NBLK] = {
    /* --- the gate + the four EEPROM copies (OV/ADJ/FIX) ------------------------------- */
    { "postboot3", 0x40B80000u, 0x00020000u, "a:\\NBPOST3.BIN" },  /* 0x017C0000 */
    { "eep_ow_a",  0x40DA0000u, 0x00020000u, "a:\\NBEEPOA.BIN" },  /* 0x019E0000 */
    { "eep_ow_b",  0x40DC0000u, 0x00020000u, "a:\\NBEEPOB.BIN" },  /* 0x01A00000 */
    { "eep_adj",   0x40DE0000u, 0x00020000u, "a:\\NBEEPADJ.BIN" }, /* 0x01A20000 */
    { "eep_fix",   0x40E00000u, 0x00020000u, "a:\\NBEEPFIX.BIN" }, /* 0x01A40000 */
    /* --- identity / authentication database ------------------------------------------- */
    { "ninsho_db", 0x42440000u, 0x000A0000u, "a:\\NBNINSHO.BIN" }, /* 0x03080000, 640 KiB */
    /* --- network identity (third party did not give these four; computed here) --------- */
    { "eep_net_a", 0x42520000u, 0x00020000u, "a:\\NBNETA.BIN" },   /* 0x03160000 */
    { "eep_net_b", 0x42540000u, 0x00020000u, "a:\\NBNETB.BIN" },   /* 0x03180000 */
    { "wifi_info", 0x42560000u, 0x00020000u, "a:\\NBWIFI.BIN" },   /* 0x031A0000 */
    { "nfc_info",  0x42580000u, 0x00020000u, "a:\\NBNFC.BIN" },    /* 0x031C0000 */
};

/* --------------------------------------------------------------------------- sizes */
#define NB_CHUNK      4096u        /* read + write granule (the ramdump payload proved 8 KiB; 4 KiB
                                    * is a multiple of the 512-byte sector the reader uses)      */
#define NB_LOGBUF     8192u
#define NB_HEADLEN    64u          /* bytes of each block that go into the log (not the whole block) */
#define NB_CFGBUF     512u         /* the card CFG is capped at 512 B by the firmware/checker       */

/* --------------------------------------------------------------------------- config */
#define DEF_SETTLE_MS 1000u        /* the NAND driver is up (fs_open on a: already works), but a
                                    * short settle keeps us off the very first ticks of the callback */
#define DEF_HOLD_MS   60000u       /* the flight's time budget; the checker's HOLD range is 0..60000 */
#define DEF_LEN       0x00020000u  /* OFFSET given without LEN: one 128 KiB partition              */

/* refusal / status codes (logged as why=0x..) */
#define WHY_OK        0x00u
#define WHY_DISARM    0x31u        /* NANDBAK != 1: nothing was read                              */
#define WHY_RANGE     0x32u        /* OFFSET/LEN unusable: the whole plan is used instead          */
#define WHY_READ      0x33u        /* the read function returned non-zero: flight aborted          */
#define WHY_BUDGET    0x34u        /* the time budget ran out: flight stopped between blocks       */
#define WHY_GATE      0x35u        /* postboot3 CRC differs from 0x989B8927 (a finding, not a stop) */

/* --------------------------------------------------------------------------- platform layer */
u32 nb_log_write(const char *path, const u8 *src, u32 len);
int nb_bak_open(const char *path);
int nb_bak_write(const u8 *src, u32 len);
void nb_bak_close(void);
