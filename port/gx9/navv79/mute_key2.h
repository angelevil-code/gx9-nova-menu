/* mute_key2.h -- navv7 improvement 2: MUTEKEY=2, the SELECTIVE key filter.
 *
 * WHY (the third-party finding, cross-checked against our own address work)
 *   MUTEKEY=1 makes the key-record publisher 0x041B4EE4 return 1 immediately: the camera stops
 *   freezing the display around every press, but it also stops acting on EVERY key -- including the
 *   shutter half-press and AE-LOCK.  The DC-GX9 v1.5 (fw 0x0151) report hooks 0x041B5C2C instead,
 *   the `bl 0x041B5150` the key task runs before it decides to publish, and AFTER the call clears
 *   only the direction/SET/back bits of the record.  The published IPC message then omits those
 *   keys while the shutter / AE-LOCK / power bits keep reaching the firmware.
 *
 *   The address cross-check that makes it ours: the record the publisher copies is 0x062191F8 =
 *   0x062191A8 + 0x50, i.e. the first word of the key+0x50 record we located independently
 *   (novanav's DEF_KEYADDR is the word at 0x062191A8), and 0x041B4EE4's one and only caller in the
 *   key task copies exactly that record at 0x041B5CA0 (see README.md 2.1 for the instruction-level
 *   trace).  The hook therefore filters the record BETWEEN "the firmware built it" and "the
 *   publisher memcpy'd it".  Our own decode reads 0x062191A8, a different word, and is unaffected.
 *
 * THE MECHANISM (one 4-byte site + one 8-byte thunk, both reversible)
 *   0x041B5C2C  ff f7 90 fa   bl 0x041B5150            (the firmware's key-record builder call)
 *               -><the B.W to the thunk, computed at install time>
 *   0x03E9F0E4  00 4b 18 47   ldr r3,[pc,#0]; bx r3     (the thunk; 8 B of the loader slot's
 *                <handler|1>                              padding, right after the OSDOFF stub)
 *   The thunk enters gx9_mute2_entry (mute_key2.S), which calls 0x041B5150 with the SAME arguments,
 *   clears the swallowed bits in the record (gx9_mute2_clear below, IRQ-locked) and returns to
 *   0x041B5C30 exactly as the displaced BL would have.
 *
 * THE MASK
 *   The bits to swallow are CFG MUTE_MASK, defaulting to the six key masks the payload already has
 *   (KEY_UP | KEY_DOWN | KEY_PREV | KEY_NEXT | KEY_SET | KEY_BACK).  KEY_AFAE (AF/AE lock), the
 *   shutter and the power bits are NOT in that default; an operator who spells MUTE_MASK= by hand
 *   gets exactly what they wrote (the effective mask is printed as mutemask=).
 *
 * FAIL-CLOSED (this rewrites firmware code, so every gate is a refusal, not a warning)
 *   install() writes NOT ONE BYTE unless
 *     * MUTE_MASK is non-zero (an empty filter would install a call for nothing);
 *     * the record literal at 0x041B5F04 is 0x062191A8, and the three words around the site are
 *       the analysed ones (0x0050F101 / 0x25006AE0 / 0xE02ABB90): the site is only unique in
 *       context -- `ff f7 90 fa` itself occurs FOUR times in 03_program.bin, and only this one
 *       decodes to a BL whose target is 0x041B5150;
 *     * 0x041B5150 still starts with the analysed prologue 0x5FF0E92D;
 *     * the site is ORIG (0xFA90F7FF), or OUR exact B.W from an earlier flight (ADOPTED), or --
 *       when the bytes are anything else -- OTHER: refuse and log the word (mutest=);
 *     * the 8-byte thunk area is 0xFF or already our own `00 4b 18 47` instruction word.
 *   After each write the bytes are READ BACK; a mismatch restores the original site word and
 *   reports it.  release() writes the original 4 bytes back ONLY while the site still holds OUR
 *   B.W, never over somebody else's bytes, and never wipes the thunk (a core that still has the old
 *   B.W in its I-cache must land in executable bytes; see navanav.c slot_is_our_stub()).
 *
 * STATUS CODES are log codes (mute=0x4x), not errno: 2 is the "installed" value the card log prints.
 * 0x48-0x4F are navv7's; 0x41-0x47 stay MUTEKEY=1's (mute_key.h).
 */
#ifndef MUTE_KEY2_H
#define MUTE_KEY2_H

#include "plat_gx9.h"

/* --- the one site (bytes read out of out/gx9_dec/03_program.bin, base 0x03E80000) -------------- */
#define MUTE2_SITE        0x041B5C2Cu   /* the key task's `bl 0x041B5150`                    */
#define MUTE2_ORIG        0xFA90F7FFu   /* ff f7 90 fa = bl 0x041B5150                       */
#define MUTE2_TARGET      0x041B5150u   /* what that BL calls: the key-record builder        */
#define MUTE2_CONT        0x041B5C30u   /* the instruction after the BL                      */
#define MUTE2_SITE_LEN    4u

/* the words that make the site unique (the 4-byte BL word alone occurs 4x in the image) */
#define MUTE2_PREV        0x041B5C28u   /* add.w r0,r1,#0x50  -> r0 = key+0x50               */
#define MUTE2_PREV_W      0x0050F101u
#define MUTE2_NEXT        0x041B5C30u   /* ldr r0,[r4,#0x2c] ; movs r5,#0                    */
#define MUTE2_NEXT_W      0x25006AE0u
#define MUTE2_NEXT2       0x041B5C34u   /* cbnz r0,<publish> ; b <check>                     */
#define MUTE2_NEXT2_W     0xE02ABB90u
#define MUTE2_CALLEE      0x041B5150u   /* push.w {r4-r11,lr} -- the function we keep calling*/
#define MUTE2_CALLEE_W    0x5FF0E92Du

/* the record (key + 0x50) and the literal that proves the site is handed that same pointer */
#define MUTE2_RECORD      0x062191F8u   /* key 0x062191A8 + 0x50: first word of the 0x54 B rec */
#define MUTE2_RECLIT      0x041B5F04u   /* the literal `ldr r1,[pc,#0x2dc]` at 0x041B5C24 reads */
#define MUTE2_RECLIT_W    0x062191A8u

/* --- the 8-byte thunk in the loader-slot padding (never wiped) --------------------------------- */
#define MUTE2_THUNK       0x03E9F0E4u   /* STUB_SLOT + 48 (swap) + 28 (OSDOFF)                */
#define MUTE2_THUNK_LEN   8u
/* 00 4b 18 47 = `ldr r3,[pc,#0]` ; `bx r3`, then the handler literal at +4.
 * (NOT `ldr.w pc,[pc,#0]`: that is architecturally fine but unicorn 2.1.4 mis-executes it -- the
 *  harness would not be testing what the camera runs.  r3 is caller-saved and the displaced BL
 *  clobbers r0-r3 anyway, so this is register-faithful as well as smaller to reason about.) */
#define MUTE2_THUNK_INSN  0x47184B00u
#define MUTE2_THUNK_HOOK  4u            /* offset of the handler literal inside the thunk     */

/* --- install / release ------------------------------------------------------------------------ */
/* keyaddr = the CFG key word the payload is reading keys from; mask = the bits to swallow when the
 * record is published.  The KEYADDR gate is the same one MUTEKEY=1 has: if we cannot see the keys
 * ourselves (0x062191A8), swallowing the camera's menu keys would leave the operator with NEITHER
 * the camera's menu nor ours, so it is refused with MUTE_WHY_KEYADDR before any site is read.
 * Returns MUTE2_OK only when the site and the thunk both read back; on any other return nothing is
 * left patched (the thunk may stay -- it is inert without the site's B.W). */
unsigned mute_key2_install(u32 keyaddr, u32 mask);

/* Put the original BL back if (and only if) the site holds OUR B.W.  1 = the site now reads the
 * original word, 0 = it does not (see the MUTE2_WHY_* codes).  Safe when nothing is installed. */
unsigned mute_key2_release(void);

/* called from the thunk (mute_key2.S) with r0 = the record pointer the firmware passed.  Returns 1
 * when the word was (or already is) clean, 0 when the call was ignored (not installed / not the
 * verified record address).  Never touches anything outside MUTE2_RECORD. */
u32 gx9_mute2_clear(u32 rec);

/* the thunk's entry (mute_key2.S): never returns normally -- it resumes the key task at
 * MUTE2_CONT after calling the displaced BL's target.  Declared for taking its address. */
extern u32 gx9_mute2_entry(u32 rec, u32 state);

/* --- what the card log prints (mute=, mutest=, muteq=, mutel=, mutemask=, mute2f=, mute2c=) ---- */
unsigned mute_key2_installed(void);
unsigned mute_key2_original(void);     /* the site's 4 bytes as READ before the patch (mutest=)   */
unsigned mute_key2_readback_ok(void);  /* 1 = site+thunk read back (muteq=)                       */
unsigned mute_key2_released_ok(void);  /* 1 = release put the original BL back (mutel=)           */
unsigned mute_key2_mask(void);         /* the effective mask (mutemask=)                          */
unsigned mute_key2_fired(void);        /* thunk entries (mute2f=)                                 */
unsigned mute_key2_cleared(void);      /* entries that really cleared a bit (mute2c=)             */
unsigned mute_key2_skipped(void);      /* entries refused: wrong record pointer / not installed   */
unsigned mute_key2_write_events(void); /* code writes at the site: install + release (log mute2w=) */
unsigned mute_key2_adopted(void);      /* 1 = the site already held our B.W when install ran      */
/* navv22 (UNINSTALL=1): put MUTE2_ORIG back if the site holds THIS build's B.W.  1 = the site now
 * reads the original (already-original included); 0 = foreign word, untouched. */
unsigned mute_key2_restore_leftover(void);

/* navv19: the exact B.W word this image writes at MUTE2_SITE.  idgate.c's check 5 accepts the
 * site's original OR this word, so a stale flight (power cut) is ADOPTED, not refused with why=0x35.
 * Pure arithmetic: reads nothing, writes nothing.  0 = the encoder refused (cannot happen for the
 * constants above; the gate then falls back to original-only, fail-closed). */
u32 mute_key2_patch(void);

/* navanav's slot gate: 1 = the 8 bytes at MUTE2_THUNK are 0xFF or our own instruction word.  The
 * handler literal is compared too when `installed` is true (it is written by this module). */
unsigned mute_key2_slot_matches(void);
unsigned mute_key2_thunk_bytes_are_ff(void);

/* --- status codes (log mute=) ----------------------------------------------------------------- */
#define MUTE2_OK            2u    /* installed and verified (after release: restored)            */
#define MUTE2_WHY_MASK      0x48u /* MUTEKEY=2 with an empty effective mask: nothing to filter    */
#define MUTE2_WHY_KEYADDR   0x47u /* MUTEKEY=2 but KEYADDR != 0x062191A8: we could not see keys  */
#define MUTE2_WHY_SITE      0x49u /* the site is neither the analysed BL nor OUR B.W             */
#define MUTE2_WHY_NEIGH     0x4Au /* the context (record literal / neighbour / callee) changed   */
#define MUTE2_WHY_SLOT      0x4Bu /* the 8-byte thunk area is neither 0xFF nor ours              */
#define MUTE2_WHY_ENC       0x4Cu /* the B.W could not be encoded or did not decode back         */
#define MUTE2_WHY_READBK    0x4Du /* thunk or site read-back mismatch (the site was restored)    */
#define MUTE2_WHY_RESTORE   0x4Eu /* release could not put the original BL back                  */
#define MUTE2_WHY_FOREIGN   0x4Fu /* release found neither our patch nor the original: untouched */

#endif /* MUTE_KEY2_H */
