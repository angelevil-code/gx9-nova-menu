/* mute_key.h -- navv5's key-publisher mute (CFG MUTEKEY=0/1).
 *
 * WHY THIS EXISTS (the measured problem)
 *   The camera stops presenting frames whenever it processes a key: 23.4-24.3 fps idle,
 *   1.66-11.85 fps while a key is being handled.  Our payload costs 0.8-2.3 % of a frame; the other
 *   97 % is the firmware's own key path, which freezes the display around whatever it does with the
 *   key record.  The key-record publisher -- the function at 0x041B4EE4 -- is that path's entry.
 *
 * WHAT IT DOES (and the ONLY bytes it may change)
 *   Four bytes, once, at one function entry:
 *
 *     0x041B4EE4  30 b5 85 b0   push {r4,r5,lr} ; sub sp,#0x14     (the firmware's prologue)
 *                01 20 70 47   movs r0,#1 ; bx lr                  (ours: return 1 immediately)
 *
 *   Its only two callers reach it with a `bl` and branch on the result:
 *     0x041B5CA0  bl 0x041B4EE4 / 0x041B5CA4 cbz r0,0x041B5CAE
 *   so a return value of 1 takes the SUCCESS arm (`strb r5,[r4]`; `str r5,[r4,#0x2c]`, i.e. the
 *   firmware clears its own busy latch 0x05ECAC8C), while 0 would take the rollback arm, which
 *   re-copies key+0x50 into key+0xA4 on every tick.  Returning 1 is therefore the safe answer: the
 *   firmware believes the publish happened and unwinds by itself.
 *
 *   NOT touched, ever: the key word 0x062191A8 (read only -- we must still see the keys),
 *   the key record key+0x50 / key+0xA4, the key task, the busy latch, the touch constructor, the
 *   raw-ADC path.  No trampoline: the site is a function ENTRY, so a 4-byte overwrite is the whole
 *   patch and the original 4 bytes are the whole undo.
 *
 * FAIL-CLOSED (this is a write into firmware code, so every gate is a refusal, not a warning)
 *   install() writes NOT ONE BYTE unless all of these hold:
 *     * the caller can still read the measured key word (MUTEKEY=1 requires KEYADDR 0x062191A8 --
 *       muting a camera whose keys we cannot see would leave the operator with neither);
 *     * the site word is the firmware's prologue 0xB085B530;
 *     * the halfword BEFORE the site is a return (`pop ...,pc`): nothing falls through into it;
 *     * the two words AFTER the site are the analysed continuation (mov r5,r0 / movs r4,#0 /
 *       movs r2,#1 / movs r0,#6);
 *     * the function's tail call word is the analysed one (bl 0x0421ACF4);
 *     * its only key-task caller is still `bl site` + `cbz r0,...`: the "return 1 = success arm"
 *       argument depends on that shape, so it is checked, not assumed.
 *   After the write: dcache_clean(site,4) -> icache_invalidate_all() -> read back 01 20 70 47, with
 *   one retry; a read-back that still fails restores the original 4 bytes and reports it.
 *
 *   release() restores the original 4 bytes ONLY while the site still holds our exact patch word
 *   (someone else's bytes are never overwritten), then cleans + invalidates and reads back.  It is
 *   the first thing every way out of the hold does: HOLD expiry, KEY_BACK, frame exhaustion and an
 *   install-failure rollback in entry().
 *
 * Evidence: reports/swallow-study-2026-12-09.md (749 lines) and out/swallow-study/verify_sites.py
 * (22/22 PASS on OUR 03_program.bin, base 0x03E80000): K1.1-K1.4 the site/neighbour/tail words,
 * K4.1 the two callers, K5.1-K5.4 the caller's success arm and the busy latch 0x05ECAC8C.
 * navv5/verify_mutekey_site.py re-derives every one of those bytes from the image this build used.
 *
 * The runtime status codes are LOG codes (mute=0x4x), not errno; 0 and 1 are the "installed" values
 * the card log prints for "never patched" and "patched".
 */
#ifndef MUTE_KEY_H
#define MUTE_KEY_H

/* --- the one site (all four words are [O]: read out of out/gx9_dec/03_program.bin) ------------- */
#define MUTE_SITE         0x041B4EE4u   /* the key-record publisher's entry point             */
#define MUTE_SITE_ORIG    0xB085B530u   /* 30 b5 85 b0 = push {r4,r5,lr}; sub sp,#0x14        */
#define MUTE_PATCH        0x47702001u   /* 01 20 70 47 = movs r0,#1; bx lr                    */
#define MUTE_SITE_LEN     4u

#define MUTE_PREV         0x041B4EE2u   /* the halfword immediately before the entry          */
#define MUTE_PREV_HW      0xBDF8u       /* f8 bd = pop {r3,r4,r5,r6,r7,pc}: a function boundary */
#define MUTE_NEXT         0x041B4EE8u
#define MUTE_NEXT_W       0x24004605u   /* 05 46 00 24 = mov r5,r0 ; movs r4,#0               */
#define MUTE_NEXT2        0x041B4EECu
#define MUTE_NEXT2_W      0x20062201u   /* 01 22 06 20 = movs r2,#1 ; movs r0,#6              */
#define MUTE_TAIL         0x041B4F16u
#define MUTE_TAIL_W       0xFEEDF065u   /* 65 f0 ed fe = bl 0x0421ACF4 (the function's tail)  */

#define MUTE_CALLER       0x041B5CA0u   /* the key task's call site                           */
#define MUTE_CALLER_W     0xF920F7FFu   /* ff f7 20 f9 = bl 0x041B4EE4                        */
#define MUTE_CALLER_CBZ   0x041B5CA4u
#define MUTE_CALLER_CBZ_HW 0xB118u      /* 18 b1 = cbz r0,0x041B5CAE (the rollback arm)       */

/* The key word the mute is allowed to exist with: the measured 0x062191A8 (navv4's DEF_KEYADDR).
 * MUTEKEY=1 with any other KEYADDR -- including KEYADDR=0 -- is refused with MUTE_WHY_KEYADDR. */
#define MUTE_KEYADDR      0x062191A8u

/* --- status codes (mute=) --------------------------------------------------------------------- */
#define MUTE_OK           0u     /* installed, verified and (after release) restored            */
#define MUTE_WHY_KEYADDR  0x47u  /* MUTEKEY=1 but KEYADDR != 0x062191A8: we could not see the keys */
#define MUTE_WHY_SITE     0x41u  /* the site word is not the firmware prologue 0xB085B530       */
#define MUTE_WHY_NEIGH    0x42u  /* a neighbour word is not the function the study analysed     */
#define MUTE_WHY_CALLER   0x43u  /* the caller is not `bl site` + `cbz r0,...` (success arm)    */
#define MUTE_WHY_READBK   0x44u  /* the patched word did not read back; the site was restored   */
#define MUTE_WHY_FOREIGN  0x45u  /* release found neither our patch nor the original: untouched */
#define MUTE_WHY_RESTORE  0x46u  /* release could not put the original 4 bytes back             */

/* Install the mute.  keyaddr = the CFG key word the payload is reading keys from.  Returns
 * MUTE_OK only when the site now reads 01 20 70 47 and every gate above held; on any other return
 * nothing is left patched. */
unsigned mute_key_install(unsigned keyaddr);

/* Restore the original 4 bytes if (and only if) the site still holds our patch word.  Returns 1
 * when the site reads the original word afterwards, 0 when it does not (see MUTE_WHY_FOREIGN /
 * MUTE_WHY_RESTORE).  Safe to call when nothing is installed: it then does nothing at all. */
unsigned mute_key_release(void);

/* --- what the card log prints (mute=, mutest=, muteq=, mutel=) --------------------------------- */
unsigned mute_key_installed(void);      /* 1 = the site holds our patch right now                */
unsigned mute_key_original(void);       /* the site's 4 bytes as READ before the patch (mutest=) */
unsigned mute_key_readback_ok(void);    /* 1 = the patched word read back (muteq=)               */
unsigned mute_key_released_ok(void);    /* 1 = release put the original 4 bytes back (mutel=)    */
/* navv22 (UNINSTALL=1): restore the publisher entry if the site still holds OUR patch word.
 * 1 = the site now reads MUTE_SITE_ORIG (already-original included); 0 = foreign word, untouched. */
unsigned mute_key_restore_leftover(void);

#endif /* MUTE_KEY_H */
