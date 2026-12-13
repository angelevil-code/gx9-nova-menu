/* idgate.h -- navv15: the pre-install identity gate (reports/muyky-audit-2026-12-09.md P0-3).
 *
 * WHY IT EXISTS
 *   Everything up to navv14 decides "may I patch this camera?" from the FOUR SITE WORDS alone.
 *   That is necessary but not sufficient: the same four Thumb words can exist in a different
 *   Panasonic model's image at the same addresses by coincidence of layout, and our payload would
 *   happily patch it.  Muyky's gx9_fw_identity_ok() (v5.2 :1795) adds the two cheap, independent
 *   identity facts: the firmware version word and the model string.  This module does the same,
 *   plus the site words for the sites this flight is actually going to patch.
 *
 * THE FOUR CHECKS, IN ORDER (the first one that fails is the log's why=)
 *   1  FW VERSION WORD    u16 at 0x03F60002 in { 0x0151, 0x0154 }
 *      Evidence: reports/firmware-map-2026-12-09.md:100 and reports/firmware-delta-1.54.md:14.
 *      The byte is the one the 1.54 flash changes (0x51 -> 0x54), which is why the task spells the
 *      set as {0x51, 0x54}: read as the u16 it is 0x0151 / 0x0154.  Both are accepted on purpose --
 *      1.51 is the stock image (what out/gx9_dec/03_program.bin holds) and 1.54 is OUR flashed
 *      image (what a real flight runs).  Accepting only one of them would refuse either every
 *      offline test or every real camera.
 *
 *   2  MODEL STRING       "DC-GX9\0\0" at 0x03F1C020 (8 bytes, two u32s)
 *      WHERE IT IS (searched, not guessed -- reports/navv15-2026-12-09.md 2.3):
 *        segment  [03] program        file out/gx9_dec/03_program.bin
 *        offset   0x9C020             (file offset inside that segment)
 *        address  0x03F1C020          (segment base 0x03E80000 + offset)
 *        context  0x03F1C000 "Panasonic" / 0x03F1C020 "DC-GX9" / 0x03F1C030 "GX9__"
 *        count    exactly ONE occurrence in the whole 9,895,936 B program segment; zero in
 *                 postboot1..5 and zero in every other decoded segment except 14_eep_fix.bin,
 *                 which is an EEPROM data copy (not code, never executed).
 *      The gate reads the exact address instead of scanning 10 MB at boot: for THIS firmware
 *      "the string exists at its unique address" and "the string exists" are the same statement,
 *      and the exact form also rejects a copy planted elsewhere.
 *
 *   3  INSTALLER HOOK      u32 at 0x0407D030 in { 0xFC5DF7FF, 0xFFE6F621 }
 *      THIS ONE IS SPECIAL, AND THE REASON IS IN THE FIRMWARE ITSELF.  0x0407D030 is the card-mount
 *      hook the INSTALLER patches (bl 0x0407C8EE -> bl 0x03E9F000): stock 1.51 holds
 *      `ff f7 5d fc` = 0xFC5DF7FF, and our 1.54 holds `21 f6 e6 ff` = 0xFFE6F621 because THAT IS THE
 *      INSTRUCTION THAT CALLS THIS PAYLOAD (reports/firmware-delta-1.54.md:15-17,
 *      reports/firmware-map-2026-12-09.md:100).  Requiring the stock word -- the value the task
 *      lists -- would make every flight on our own camera refuse, so the gate accepts both known
 *      words and refuses anything else.  This site is not installed BY this payload; it is checked
 *      as an identity marker, not as a patch target.
 *
 *   4  PATCH SITE WORDS    each site this flight is going to patch must hold one of exactly TWO
 *      known 32-bit little-endian words:
 *        the ORIGINAL analysed instruction, or THIS flight's own hook word (the B.W/BL it is about
 *        to write).  For the swap funnel that is 0x0480A442 404a70b5 -> 0xB5704A40 / <patch>;
 *        MUTE2 0x041B5C2C fff790fa -> 0xFA90F7FF / <patch>; UIRECV 0x03F6D5B4 adf22ffc ->
 *        0xFC2FF2AD / <patch>.
 *      "Only the ones this flight patches" is the task's rule, and it matters: a bank that is not
 *      going to be written must not be able to refuse the flight.
 *
 *      WHY TWO VALUES (navv19, reports/navv19-2026-12-11.md): a flight that did not exit cleanly
 *      (power cut, battery pull) leaves OUR hook word at the site.  Requiring only the original
 *      made the NEXT insertion refuse with why=0x35 (IDG_WHY_SITE) -- the real camera did exactly
 *      that, and the operator had to pull the battery.  Accepting our own word lets install()'s
 *      three-state logic ADOPT the site (and recycle the stub, cleaned=1); release restores the
 *      original only when the site still holds OUR word.  A word that is neither is still refused
 *      (fail-closed): adoption is not "accept anything".
 *
 * WHAT "REFUSE" MEANS HERE: the caller returns from entry() before install(), i.e. before the first
 * firmware write.  Nothing in this module writes anything.
 */
#ifndef IDGATE_H
#define IDGATE_H

#include "plat_gx9.h"           /* u8/u16/u32 + p_peek8/16/32 */

/* ---- 1. the firmware version word ---------------------------------------- */
#define IDG_FWVER_ADDR   0x03F60002u
#define IDG_FWVER_151    0x0151u      /* stock 1.51: bytes 51 01 (out/gx9_dec/03_program.bin) */
#define IDG_FWVER_154    0x0154u      /* our flashed 1.54: bytes 54 01                        */

/* ---- 2. the model string ------------------------------------------------- */
#define IDG_MODEL_ADDR   0x03F1C020u
#define IDG_MODEL_W0     0x472D4344u  /* "DC-G" (LE) */
#define IDG_MODEL_W1     0x00003958u  /* "X9\0\0"    */

/* ---- 3. the installer's card-mount hook (identity marker, never a patch target) ---- */
#define IDG_LOADER_ADDR  0x0407D030u
#define IDG_LOADER_STOCK 0xFC5DF7FFu  /* stock 1.51: ff f7 5d fc = bl 0x0407C8EE */
#define IDG_LOADER_HOOK  0xFFE6F621u  /* our 1.54:   21 f6 e6 ff = bl 0x03E9F000 */

/* ---- 4. the sites this payload patches ---------------------------------- */
#define IDG_SWAP_ADDR    0x0480A442u
#define IDG_SWAP_ORIG    0xB5704A40u  /* 40 4a 70 b5 */
#define IDG_MUTE2_ADDR   0x041B5C2Cu
#define IDG_MUTE2_ORIG   0xFA90F7FFu  /* ff f7 90 fa */
#define IDG_UIRECV_ADDR  0x03F6D5B4u
#define IDG_UIRECV_ORIG  0xFC2FF2ADu  /* ad f2 2f fc */

/* why= codes.  These four values are the log's `why=` for a refused flight; `refuse=idgate` is the
 * single reason code among the navv15 fields (README 6).  0x33..0x36 are above every navv14 code
 * (0x11..0x28 mechanism, 0x31 fuse, 0x32 safefile). */
#define IDG_WHY_FW       0x33u        /* check 1: version word unknown                   */
#define IDG_WHY_STR      0x34u        /* check 2: "DC-GX9" is not where it must be       */
#define IDG_WHY_SITE     0x35u        /* check 4: a patch site is not its known original */
#define IDG_WHY_LOADER   0x36u        /* check 3: 0x0407D030 is neither known word       */

/* Returns 0 when the image is ours and every site this flight will patch holds either its known
 * original or this flight's own hook word; otherwise one of IDG_WHY_*.
 *   want_swap     the swap funnel will be patched (CFG HOOK=1 and this flight is installing)
 *   want_mute2    the key-record BL will be patched (CFG MUTEKEY=2)
 *   want_uirecv   the UI recv site will be patched (CFG UIHOOK=1)
 *   swap_patch    the B.W word install() will write at 0x0480A442 (0 = not known -> original only)
 *   mute2_patch   the B.W word mute_key2_install() will write at 0x041B5C2C (0 = original only)
 *   uirecv_patch  the BL word ui_install() will write at 0x03F6D5B4 (0 = original only)
 * A site whose flag is 0 is not even read; an accept word of 0 never widens the check. */
u32 idgate_check(u32 want_swap, u32 want_mute2, u32 want_uirecv,
                 u32 swap_patch, u32 mute2_patch, u32 uirecv_patch);

/* the word each check read at the last idgate_check(), for the tests.  Not in the log: the log
 * already has sitew= for the funnel, and the other three would be three fields nobody asked for. */
u32 idgate_seen(u32 which);       /* 0 fw word, 1 model w0, 2 model w1, 3 loader, 4 swap, 5 mute2, 6 uirecv */

#endif /* IDGATE_H */
