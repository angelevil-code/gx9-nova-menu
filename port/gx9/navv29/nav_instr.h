/* nav_instr.h -- navv29: the READ-ONLY "did the stills chain push the LUT section?" instrument.
 *
 * THE QUESTION THIS MODULE ANSWERS (reports/gx9-mirror-builder-2026-12-12.md)
 *   GX9 splits the 3D-LUT section into a PRODUCER (0x041C7E80, per develop job) and a CONSUMER
 *   (apply 0x0403E990 -> committer 0x0403E87E -> bank 0x040466C4 / staging 0x04046828), and the
 *   consumer is statically only reachable from the display/AVIO chain.  The open question is
 *   H4: does a stills develop chain EVER push its section to the hardware anyway, through a
 *   runtime path the static call graph cannot see?
 *
 *   The only way to answer it is on a real camera, so this module is a METER, not a feature:
 *   with CFG LUTINSTR=1 it counts the three consumer entries and records what they were handed.
 *   It never writes a firmware byte except the three 4-byte branch words that ARE the probes
 *   (installed and restored through gx9_code_write), and the hook bodies write only the module's
 *   own RAM words.  LUTINSTR=0 is navv26 byte for byte (no read, no write, no log field, no row).
 *
 * THE THREE PROBES (all A-level addresses, reports/gx9-mirror-builder-2026-12-12.md 3.1/3.3)
 *   0x0403E990  apply        r0 = section (image+0x14E4)      -> ap_calls, unit, flags/value/mode/sig
 *   0x04046828  staging      r0 = descriptor, [r0] = unit     -> up_calls, unit
 *   0x040466C4  bank control r0 = descriptor, [r0] = unit     -> bnk_calls, unit/value, r0/r1
 *
 * WHY THE COUNTERS ALONE ARE NOT ENOUGH (measured, out/hwlog-2026-12-12-navv26-totalcard.log)
 *   The display chain runs CONTINUOUSLY while the menu holds the frame (frames=410/27.4 s), so
 *   ap/up/bnk all keep climbing during live view whether a photo happens or not.  A raw
 *   "after > before" would therefore be a false positive on every flight.  The instrument also
 *   keeps the counts BY UNIT (a stills section is unit=1: 0x041C7E80 normalises record kind to
 *   0/1) and keeps the DISTINCT apply LRs, so the judgement is:
 *     any unit=1 count moves, or a new apply LR appears -> the stills section did reach the
 *                                                          consumer (H2/H4 refuted)
 *     only unit=0 counts move and the LR set is unchanged -> only live-view traffic (H4 holds)
 *
 * READ-ONLY, PROVEN THREE WAYS
 *   1 static (check_navv29.py R-group): every store in nav_instr_relay.S either targets a symbol of
 *     this module's own BSS block (payload window) or is the 2-register stack save whose bytes are
 *     overwritten by the displaced `push` before the first firmware instruction runs; no bl/blx/
 *     svc/mcr, no write through r0/r4-r11.
 *   2 runtime reference-vs-patched (test_navv29_instr.py): the REAL firmware prologue is executed
 *     with and without the patch and every register + SP + LR + the stack/section memory compare
 *     bit-identical at the continuation address.
 *   3 whole-flight store audit (test_navv29_instr.py): with LUTINSTR=1 the only firmware stores a
 *     flight makes are the three probe branch words; the snapshot writes only the card file.
 *
 * TRAMPOLINE SLOTS: 0x03E9F0C8/+0D0/+0D8 = STUB_SLOT+48..+71, i.e. the 28-byte OSDOFF slot.
 *   => LUTINSTR=1 requires OSDOFF=0 (install refuses with NI_WHY_OSD otherwise, and the flight
 *   continues).  A previous instrument flight's trampolines are ADOPTED, never wiped (P0 rule);
 *   a previous OSDOFF flight's stub makes this install refuse (one power cycle clears it).
 */
#ifndef NAV_INSTR_H
#define NAV_INSTR_H

#include "plat_gx9.h"

/* ---- the three probe sites: instruction words + neighbours (out/gx9_dec/03_program.bin) ------ */
#define NI_APPLY            0x0403E990u   /* push {r4,lr} ; sub sp,#0x20                  */
#define NI_APPLY_ORIG       0xB088B510u   /* bytes 10 b5 88 b0                            */
#define NI_APPLY_PREV       0x81F0E8BDu   /* 0x0403E98C: pop.w {r4,r5,r6,r7,r8,pc}         */
#define NI_APPLY_NEXT       0x68004604u   /* 0x0403E994: mov r4,r0 ; ldr r0,[r0]          */
#define NI_APPLY_CONT       0x0403E994u

#define NI_UPLOAD           0x04046828u   /* 729 nodes -> staging 0x05EEE9FC               */
#define NI_UPLOAD_ORIG      0x43F0E92Du   /* bytes 2d e9 f0 43: push.w {r4-r8,sb,lr}      */
#define NI_UPLOAD_PREV      0x477060C8u   /* 0x04046824: ... ; bx lr (previous function)   */
#define NI_UPLOAD_NEXT      0x21004E33u   /* 0x0404682C: ldr r6,[pc,...] ; movs r1,#0     */
#define NI_UPLOAD_CONT      0x0404682Cu

#define NI_BANK             0x040466C4u   /* bank control word: unit in [r0]               */
#define NI_BANK_ORIG        0x68028881u   /* bytes 81 88 02 68: ldrh r1,[r0,#4]; ldr r2,[r0] */
#define NI_BANK_PREV        0x47708288u   /* 0x040466C0: ... ; bx lr                       */
#define NI_BANK_NEXT        0x4A84B17Au   /* 0x040466C8: cbz r2,#.. ; ldr r2,[pc,...]      */
#define NI_BANK_CONT        0x040466C8u

/* ---- the near trampolines (8 B each: ldr.w pc,[pc,#0] + literal), in the loader-slot page ---- */
#define NI_STUB_BASE        0x03E9F0C8u   /* STUB_SLOT + 48: the OSDOFF slot                */
#define NI_STUB0            (NI_STUB_BASE + 0u)
#define NI_STUB1            (NI_STUB_BASE + 8u)
#define NI_STUB2            (NI_STUB_BASE + 16u)
#define NI_STUB_N           3u
#define NI_STUB_LEN         8u
#define NI_STUB_SPAN        24u
#define NI_STUB_REGION_LEN  28u           /* the OSDOFF slot this block borrows             */
#define NI_STUB_W0          0xF000F8DFu   /* ldr.w pc,[pc,#0]  (same word the LUT stub uses)*/

/* ---- the image pools the snapshot reads (A, reports/gx9-mirror-builder-2026-12-12.md 2.2) ---- */
#define NI_POOL0_BASE       0x0738D028u   /* kind 0: 8 slots                               */
#define NI_POOL0_N          8u
#define NI_POOL1_BASE       0x0739D888u   /* kind 1/2/3 and >=9: 164 slots                 */
#define NI_POOL1_N          8u            /* the first eight; the pool is shared           */
#define NI_POOL8_BASE       0x074F0438u   /* kind 8: one slot                              */
#define NI_POOL8_N          1u
#define NI_IMG_STRIDE       0x210Cu
#define NI_SEC_OFF          0x14E4u
#define NI_SIG_OFF          0xB70u
#define NI_STAGING          0x05EEE9FCu   /* the 729-node staging buffer                   */
#define NI_STAGING_LEN      64u

/* ---- the CFG switch / card file ------------------------------------------------------------- */
#define NI_LOG_PATH         "a:\\NAVINSTR.LOG"
#define NI_LOG_CAP          12288u        /* the whole journal is re-written on every press */
#define NI_LOG_BLOCK_MAX    3200u         /* one snapshot block is ~2.4 KiB                */

/* ---- status codes (0x8x, distinct from every other module's code) --------------------------- */
#define NI_OK               0x00u
#define NI_WHY_SITE         0x81u         /* a probe site / neighbour is not the analysed word */
#define NI_WHY_SLOT         0x82u         /* 0x03E9F0C8..+0xE3 is neither 0xFF nor ours       */
#define NI_WHY_ENC          0x83u         /* the B.W does not encode/decode to the trampoline */
#define NI_WHY_RB           0x84u         /* a write did not read back                        */
#define NI_WHY_OSD          0x85u         /* OSDOFF=1 owns the slot this block needs          */
#define NI_REL_OK           0x00u
#define NI_REL_READBK       0x91u
#define NI_REL_NOTOURS      0x92u
#define NI_REL_NONE         0x93u

/* the only firmware words this module ever writes (the probes) and the four bytes it restores */
void  nav_instr_set_enabled(u32 on);          /* CFG LUTINSTR, latched before the page model */
void  nav_instr_set_osd(u32 on);              /* CFG OSDOFF, latched before install()        */
u32   nav_instr_enabled(void);
u32   nav_instr_ui_on(void);                  /* 1 = the menu's "Snapshot" row exists        */

u32   nav_instr_install(void);                /* NI_OK or NI_WHY_*; fail-closed, read back   */
u32   nav_instr_release(void);                /* restore the three probe words, read back    */
u32   nav_instr_active(void);                 /* 1 = installed by this flight                */
u32   nav_instr_why(void);                    /* last install code                           */

/* Restore a probe word a PREVIOUS navv29 flight left behind.  Called unconditionally (also on an
 * UNINSTALL card): it writes only when the site holds exactly THIS build's B.W word, so a clean
 * camera/flight is not touched and LUTINSTR=0 stays navv26's.  Returns a bit mask (1/2/4). */
u32   nav_instr_restore_leftover(void);
u32   nav_instr_leftover_mask(void);

/* 1 = 0x03E9F0C8..+0xE3 is 0xFF or our three trampolines, and +0xE4..+0xE7 is 0xFF.  navanav's
 * stub_slot_is_free() calls this so an instrument flight's leftovers never block the swap hook. */
u32   nav_instr_slot_matches(void);

/* One snapshot: append a ph=before / ph=after block to a:\NAVINSTR.LOG.  Returns NI_OK or the
 * negative p_file_* code widened to u32.  nav_instr_phase() says which phase it used. */
u32   nav_instr_snapshot(void);
u32   nav_instr_phase(void);                  /* 0 = before, 1 = after (the last snapshot)   */
u32   nav_instr_seq(void);                    /* snapshots taken in this flight              */
/* The flight header line (ph=boot) written once after a successful install. */
u32   nav_instr_boot_log(void);

/* the relays (nav_instr_relay.S): their addresses are the trampoline literals */
void  nav_instr_relay_apply(void);
void  nav_instr_relay_upload(void);
void  nav_instr_relay_bank(void);

/* live counter reads for the NOVAHOLD.LOG summary.  which: 0 apply / 1 upload / 2 bank.
 * nav_instr_u1(which) is the number of calls that carried a unit=1 (stills) section. */
u32   nav_instr_calls(u32 which);
u32   nav_instr_u1(u32 which);
u32   nav_instr_lr_count(void);
u32   nav_instr_lr_at(u32 i);

/* the trampoline bytes this build writes (exposed for the checker/tests) */
u32   nav_instr_stub_bytes(u32 which, u8 out[NI_STUB_LEN]);
/* the B.W word this build writes at a site (0 = does not encode) */
u32   nav_instr_site_word(u32 which);
/* the original 4 bytes of a site (which 0/1/2) */
u32   nav_instr_site_orig(u32 which);
u32   nav_instr_site_addr(u32 which);

#endif /* NAV_INSTR_H */
