/* fuse.h -- navv49: the boot-attempt fuse.  A 32-byte handshake in RAM, OUTSIDE every load
 * window, and zero card writes.
 *
 * WHY RAM AND NOT THE CARD (reports/fuse-2026-12-13.md 1)
 *   navv15/navv16 wrote the counter to a FAT file and both were withdrawn: this FS has no fsync and
 *   no rename, fs_open(mode=1) truncates the whole file, so a counter written to the card has a
 *   torn-write direction -- the crash it is meant to survive can destroy it, and a damaged counter
 *   used to refusal-lock the card (reports/navv17-decision.md).  navv24 tried RAM at
 *   0x03E9F100 and was withdrawn for a different, measurable reason: that address is INSIDE the
 *   flashed program segment [0x03E80000, 0x047F0000), so if the boot chain reloads that segment
 *   the counter is zeroed on every boot and the fuse is equivalent to disabled
 *   (reports/navv24-2026-12-11.md).  Luminol (S5, MIT) puts its S5BootGuard in the tail hole
 *   AFTER the loaded .data end -- an address the image reload cannot reach -- and its fuse works.
 *
 *   navv49 does the same, with the strongest available bound: the record lives at
 *   FUSE_RAM_ADDR = 0x00B2F000, which is ABOVE the loader's whole 1 MiB read window
 *   [0x00A13000, 0x00B13000), INSIDE the payload slot [0x009F0000, 0x00B33000) and outside the
 *   program segment.  The loader cannot write it even if fs_read filled its whole 1 MiB buffer.
 *   All three facts are compile-time asserts below; fusemap.py re-derives them from the linked
 *   image for the report.
 *
 * THE HANDSHAKE (Luminol's shape, the clear point moved to where it belongs)
 *   "bad boot" is NOT "the camera reset" (we have no shutdown hook, and a normal power-off looks
 *   exactly like a reset from here).  It is:
 *
 *       the boot REACHED THE POINT OF NO RETURN (install(), i.e. the first firmware write)
 *       and did NOT come back to prove itself -- neither a clean release (sites restored and
 *       read back) nor FUSE_OK_MS / FUSE_OK_FRAMES of a live flight.
 *
 *   claim  (entry, immediately before install()):   fail++ ; state=CLAIMED ; flush
 *   prove  (hook_swap after the window, or nova_release_finish): fail=0 ; state=PROVEN ; flush
 *   gate   (entry, before anything else):           fail >= FUSE_LIMIT -> FUSED
 *
 *   Sequence with FUSE_LIMIT=3: boot 1 claims fail=1 and resets; boot 2 sees fail=1, claims 2 and
 *   resets; boot 3 sees fail=2, claims 3 and resets; boot 4 sees fail=3 and installs NOTHING.
 *   Three resets, the fourth boot is stock -- exactly the requested N=3.  Any flight that proves
 *   itself clears the counter, so three unrelated short power-offs cannot accumulate without the
 *   camera actually failing to survive them; and the counter only charges at install(), not on
 *   every boot (a SAFE/IDGATE/PROBE refusal never claims).
 *
 * WHY THE CLEAR POINT IS NOT "entry returned"
 *   Luminol clears consecutive_fail when entry() returns 0.  On this payload entry() returns
 *   right after the hooks are installed and the first frame is painted -- the 2026-12-13
 *   boot-loop reset happened about one second LATER, i.e. after such a clear.  The clear here is
 *   post-install: FUSE_OK_MS (30 s) AND FUSE_OK_FRAMES (120 exchanges), or a complete release.
 *
 * RECOVERY (the hole Luminol has: a safe_mode with no way out)
 *   1 a:\\NOVAFUSE.OK  -- the operator creates the file on a PC (any non-empty content).  It is
 *      consumed (truncated) when honoured, so a forgotten token cannot re-arm future fuses.
 *   2 Fn2+SET held while switching on -- sampled once at entry, no wait, no card needed.
 *   Either one clears fail and lets the flight continue normally.
 *
 * CARD I/O
 *   The counter NEVER touches the card: no p_file_* in the claim/prove/gate paths (check49 asserts
 *   that on the source and on the disassembly, and test F4 asserts zero card I/O for a boot that
 *   does not reach the fused notice).  The ONLY card access in the fused state is:
 *     - p_file_read("a:\\NOVAFUSE.OK")        the recovery token (read only)
 *     - p_file_read("a:\\NOVAFUSE.TXT")       idempotence check for the notice
 *     - p_file_write("a:\\NOVAFUSE.TXT")      the notice, written ONCE (skipped when identical)
 *   Nothing else.  A normal (non-fused) flight does no fuse-related card I/O at all.
 *
 * WHAT THIS DOES NOT PROVE (reports/fuse-2026-12-13.md 4)
 *   That GX9 DRAM survives a reset / soft power-off.  The payload cannot prove that by itself; it
 *   MEASURES it: the record's seq/total are logged on every boot that finds a valid record
 *   (`fuse=kept<N>`), and a second canary at FUSE_CAN_WIN_ADDR (inside the loader read window)
 *   vs FUSE_CAN_TAIL_ADDR (outside it) says whether the reload reaches the tail.  The bench
 *   procedure is in the report.
 */
#ifndef FUSE_H
#define FUSE_H

#include "plat_gx9.h"

/* ---- policy -------------------------------------------------------------------------------- */
#define FUSE_LIMIT       3u          /* consecutive unproven boots -> the next boot installs nothing */
#define FUSE_OK_MS       30000u      /* a flight proves itself after 30 s ...                       */
#define FUSE_OK_FRAMES   120u        /* ... with at least 120 exchanges through the hook            */

/* ---- the record: 32 B, word aligned, OUTSIDE every load window ------------------------------ */
#define FUSE_MAGIC       0x3146564Eu /* "NVF1" little-endian: N V F 1                              */
#define FUSE_VER         1u          /* carried inside the magic; kept for the log                 */
#define FUSE_RAM_ADDR    0x00B2F000u /* > 0xA13000 + 1 MiB, < slot_end 0xB33000                    */
#define FUSE_REC_LEN     32u

#define FUSE_ST_FREE     0u          /* no valid record (cold RAM): first boot of a session        */
#define FUSE_ST_CLAIMED  1u          /* installed, not proved yet                                  */
#define FUSE_ST_PROVEN   2u          /* installed and survived the window / released cleanly        */
#define FUSE_ST_FUSED    3u          /* fail >= FUSE_LIMIT: this boot installs nothing              */

/* ---- the two canaries of the DRAM experiment (read-only measurement, see fuse.c) ------------ */
#define FUSE_CAN_MAGIC    0x314E5643u   /* "CVN1"                                                  */
#define FUSE_CAN_WIN_ADDR 0x00B12000u   /* INSIDE the loader's 1 MiB read window                   */
#define FUSE_CAN_TAIL_ADDR 0x00B2E000u  /* OUTSIDE it, 4 KiB below the record                      */

/* ---- boot verdicts ------------------------------------------------------------------------- */
#define FUSE_V_FLY       0u          /* install normally                                           */
#define FUSE_V_FUSED     1u          /* install nothing; entry returns V_FUSE                      */

/* ---- recovery + notice paths (8.3 names) ---------------------------------------------------- */
#define FUSE_TOKEN_PATH   "a:\\NOVAFUSE.OK"
#define FUSE_NOTICE_PATH  "a:\\NOVAFUSE.TXT"
#define FUSE_TOKEN_MAGIC  "NVOK"     /* optional: any non-empty content is honoured              */

/* ---- recovery gesture: Fn2 (KEY_BACK 0x80) + SET (0x1000) held at power-on ------------------- */
#define FUSE_KEY_ADDR    0x062191A8u
#define FUSE_KEY_CHORD   0x00001080u

/* ---- the layout is what the offsets say ----------------------------------------------------- */
typedef struct {
    u32 magic;
    u32 fail;          /* consecutive unproven boots                                     */
    u32 total;         /* boots that reached install() in this record's life            */
    u32 state;         /* FUSE_ST_*                                                     */
    u32 seq;           /* write sequence; proves the record survived a reload           */
    u32 claim_ms;      /* p_ticks() at the claim (boot-relative: forensic, not a clock) */
    u32 flags;         /* bit0 = the window canary was present when this boot read it,
                          bit1 = the tail canary was present (the DRAM experiment)    */
    u32 crc;           /* crc32 (IEEE) over bytes 0..27                                 */
} fuse_ram_t;
_Static_assert(sizeof(fuse_ram_t) == FUSE_REC_LEN, "the record must stay 32 B");
_Static_assert(__builtin_offsetof(fuse_ram_t, crc) == 28u, "crc must stay at +28");

/* ---- the three placement proofs, at build time ---------------------------------------------- */
_Static_assert(FUSE_RAM_ADDR >= 0x00A13000u + 0x00100000u,
               "fuse record inside the loader's 1 MiB read window");
_Static_assert(FUSE_RAM_ADDR + FUSE_REC_LEN <= 0x00B33000u, "fuse record past the payload slot end");
_Static_assert(FUSE_RAM_ADDR < 0x03E80000u || FUSE_RAM_ADDR >= 0x047F0000u,
               "fuse record inside the program segment [0x03E80000,0x047F0000)");

/* ---- the boot plan (entry-local, filled once) ------------------------------------------------ */
typedef struct {
    u32 verdict;       /* FUSE_V_*                                         */
    u32 fail;          /* fail count read from the record (0 if none)      */
    u32 total;         /* total boots recorded before this one             */
    u32 state;         /* state read from the record                       */
    u32 seq;           /* record write sequence read at boot               */
    u32 flags;         /* canary answers the record carried (fuse.c)      */
    u32 kept;          /* 1 = a valid record existed (the DRAM canary)     */
    u32 canwin;        /* 1 = the in-window canary survived                */
    u32 cantail;       /* 1 = the out-of-window canary survived            */
    u32 recovered;     /* 1 = the operator cleared the fuse on this boot    */
} fuse_boot_t;

/* classify this boot.  RAM only (reads the record + two canaries); NO card I/O. */
void fuse_boot(fuse_boot_t *b);

/* called only when b->verdict == FUSE_V_FUSED.  Returns 1 when the operator asked to clear
 * (token file / key chord); clears the record and consumes the token.  Card: one read (+ one
 * truncating write only when the token really was the reason). */
u32  fuse_recover(fuse_boot_t *b);

/* write the human notice a:\\NOVAFUSE.TXT (idempotent: a second fused boot with an identical
 * notice does not write).  This is the ONLY write the fused state can perform. */
void fuse_notice(const fuse_boot_t *b);

/* claim the attempt, immediately BEFORE install().  RAM only: fail++, state=CLAIMED, seq++,
 * two canaries, dcache clean over the record.  Returns the fail count it wrote. */
u32  fuse_claim(const fuse_boot_t *b, u32 now_ms);

/* prove the flight.  RAM only, idempotent, gated on this boot actually claiming.  Returns 1 the
 * first time it changes the record (so the log can say fuse=ok once). */
u32  fuse_proven(void);

/* per-exchange tick, called from hook_swap().  RAM only, two global loads + one compare in the
 * common case; proves the flight once FUSE_OK_MS and FUSE_OK_FRAMES are both reached. */
void fuse_tick(u32 armed_exchanges, u32 frames, u32 now_ms);

/* install() refused: roll the claim back (a refusal is not an unproven boot).  RAM only. */
void fuse_abort(const fuse_boot_t *b);

/* log accessors -- all 0 unless something happened on THIS boot (so an all-default flight prints
 * exactly navv46's line, which is what keeps the AWAY=0 equivalence byte for byte). */
u32  fuse_seen(void);          /* a valid record was found            */
u32  fuse_fail_seen(void);     /* fail count read at boot             */
u32  fuse_total_seen(void);    /* total boots before this one         */
u32  fuse_can_win(void);
u32  fuse_can_tail(void);
u32  fuse_recovered(void);     /* the operator cleared the fuse       */
u32  fuse_proven_once(void);   /* this flight proved itself           */
u32  fuse_tick_ok(void);       /* ... through the liveness window (not a release) */
u32  fuse_claim_fail(void);    /* the fail value the claim wrote      */

/* the CRC the tests recompute (also exposed so a test can forge a record) */
u32  fuse_crc32(const void *p, u32 n);

#endif /* FUSE_H */
