/* lut_hook.h -- navv13: the GX9 real-time 3D LUT engine.
 *
 * THREE PIECES
 *   1  TABLE + SECTION (lut3d_lite.c)   NOVA's parity-sub-lattice packer, the section writer
 *      (flags 0x07 / value 0 / mode 7 / signature) and the off switch.
 *   2  THE HOOK (this file)            one 4-byte BL at 0x0403F31E (the single `bl 0x0403E990`
 *      apply call site, reports/adopt-or-avoid-2026-12-09.md 138) -> an 8-byte trampoline in the
 *      free tail of the loader-slot page (0x03E9F0EC) -> lut3d_relay() in this payload, which
 *      copies the prepared 2916-byte table into the section, sets flags/value/mode/signature and
 *      then calls the firmware's own apply (0x0403E990) with the ORIGINAL return address still in
 *      LR.  The hook does integer stores only: no file I/O, no floating point, no blocking call,
 *      no allocation.
 *   3  MENU STATE                      on/off + which prepared table.  The Looks page owns the
 *      two rows; a confirm calls lut3d_menu_apply(), which updates the state AND writes the live
 *      kind-0/kind-1 slot-0 section immediately (that is what the LUTPROBE card reads back).
 *      With the hook active the relay re-applies the same table on every firmware push.
 *
 * FAIL-CLOSED
 *   install(): the site word and its two neighbours must be the analysed bytes, the trampoline
 *   slot must be 0xFF (or our own previous trampoline), the BL must encode AND decode back to the
 *   slot, and the written site/trampoline are read back.  Any mismatch returns a LUT_WHY_* code
 *   and leaves the site as it found it (a previous OUR patch is adopted by restoring/refreshing,
 *   never by writing over foreign bytes).
 *   relay(): a disabled/unready LUT or a non-aligned section pointer returns immediately, so the
 *   firmware's own apply runs untouched ("as if not installed").
 *   release(): the site is restored only when it still holds OUR BL; the 8-byte trampoline is
 *   NEVER wiped (the P0 rule: another core may still hold the old branch in its I-cache), and the
 *   section is put back to the flags/value/mode/signature captured at init.
 *
 * Every instruction-byte write goes through gx9_code_write() (smp_sync.c): IRQ-locked stores +
 * DCCMVAC + ICIALLUIS/ICIALLU + BPIALLIS/BPIALL + DSB/ISB and a read-back by the caller.
 */
#ifndef LUT_HOOK_H
#define LUT_HOOK_H

#include "plat_gx9.h"

/* ---- firmware facts (all A-level: reports/lut-debug-2026-12-09.md, reports/lut-audit-2026-12-09.md) */
#define LUT_SITE            0x0403F31Eu   /* bl 0x0403E990; r0 = image + 0x14E4                 */
#define LUT_SITE_ORIG       0xFB37F7FFu   /* bytes ff f7 37 fb                                  */
#define LUT_SITE_CONT       0x0403F322u   /* the instruction after the BL (mov r0, fp)           */
#define LUT_APPLY           0x0403E990u   /* the firmware's LUT apply                            */
#define LUT_CONT_DELTA      0x992u        /* LUT_SITE_CONT - LUT_APPLY                           */
#define LUT_STUB            0x03E9F0ECu   /* STUB_SLOT + 84: the last 20 B of the loader page    */
#define LUT_STUB_LEN        8u
#define LUT_STUB_W0         0xF000F8DFu   /* ldr.w pc,[pc,#0]  (Thumb-2 T2, literal at slot+4)   */
#define LUT_SEC_OFF         0x14E4u
#define LUT_IMG0_BASE       0x0738D028u   /* kind 0 table, 8 slots                               */
#define LUT_IMG1_BASE       0x0739D888u   /* kind 1/2/3 table, 164 slots (reports/lut-audit #6)  */
#define LUT_IMG_STRIDE      0x210Cu       /* image size (0x843*4)                                */

/* card file: a:\NOVALUT.BIN -- 32-byte header + 729 packed nodes (2916 B) in hardware order.
 * Header (little endian): magic "NVLUTBIN" (8), u16 version 1, u16 hdr_size 32, u32 nodes 729,
 * u32 mode 7, u32 flags 7, u32 serial, u32 crc32 of the 2916 node bytes. */
#define LUT_FILE_PATH       "a:\\NOVALUT.BIN"
#define LUT_FILE_LEN        (32u + 2916u)
#define LUT_FILE_HDR        32u

/* return codes -- distinct from navanav's WHY_* (0x2x) and mute's (0x4x) on purpose */
#define LUT_OK              0u
#define LUT_WHY_INIT        0x60u
#define LUT_WHY_SITE        0x61u    /* the BL site or a neighbour is not what we analysed         */
#define LUT_WHY_SLOT        0x62u    /* 0x03E9F0EC is not 0xFF and not our own trampoline          */
#define LUT_WHY_BLOB        0x63u    /* the trampoline we would write is not the shape we claim     */
#define LUT_WHY_ENC         0x64u    /* the BL does not encode / decode back to the slot           */
#define LUT_WHY_READBK      0x65u    /* a written trampoline/site did not read back                */
#define LUT_WHY_VERIFY      0x66u    /* the patched site did not read back                         */
#define LUT_WHY_FILE        0x67u    /* a:\NOVALUT.BIN absent / short                             */
#define LUT_WHY_SIZE        0x68u    /* its header/length/CRC does not match the format            */
#define LUT_WHY_TABLE       0x69u    /* its 729 nodes are not a packed table                        */
#define LUT_WHY_NOCARD      0x6Au    /* menu asked for the card table and there is none            */
#define LUT_REL_OK          0x00u
#define LUT_REL_READBK      0x71u
#define LUT_REL_NOTOURS     0x72u
#define LUT_REL_NONE        0x73u

/* One section read (LUTPROBE, read only). */
typedef struct {
    u32 valid;                 /* 1 = the slot pointer was in RAM and 4-aligned                 */
    u32 unit;                  /* section + 0x000                                              */
    u32 flags;                 /* section + 0x004                                              */
    u32 value;                 /* section + 0x006 (u16)                                        */
    u32 mode;                  /* section + 0x008                                              */
    u32 sig0, sig1;            /* the 8 signature bytes as two words                           */
    u32 serial;                /* the compared bytes decoded (0..2 + u16@4)                    */
} lut_probe_t;

/* Boot-time preparation: fill the identity table, read a:\NOVALUT.BIN if present (validated),
 * capture the four known slots' original sections.  Reads only; the card is only opened when the
 * caller asked for the engine or the probe (so LUTHOOK=0/LUTPROBE=0 stays navv12). */
void lut3d_init(void);
u32  lut3d_ready(void);
u32  lut3d_card_ok(void);
u32  lut3d_card_reason(void);          /* LUT_OK or LUT_WHY_FILE/SIZE/TABLE                    */
u32  lut3d_card_serial(void);

/* Read the section of kind (0/1) index idx.  No write, no cache operation. */
void lut3d_probe(u32 kind, u32 idx, lut_probe_t *out);

/* Menu state and the immediate live write.  sel: 0 = built-in identity, 1 = a:\NOVALUT.BIN table.
 * Returns LUT_OK, LUT_WHY_INIT, LUT_WHY_NOCARD (sel=1 without a usable card table). */
u32  lut3d_menu_apply(u32 on, u32 sel);
void lut3d_menu_state(u32 *on, u32 *sel);

/* The hook.  install() returns LUT_OK or a LUT_WHY_* code; release() a LUT_REL_* code. */
u32  lut3d_hook_install(void);
u32  lut3d_hook_release(void);
u32  lut3d_hook_active(void);
u32  lut3d_hook_why(void);             /* last install code                                     */
u32  lut3d_hook_rel(void);             /* last release code (LUT_REL_*)                          */
u32  lut3d_relay_frames(void);         /* relay entries                                          */
u32  lut3d_relay_writes(void);         /* sections written by the relay                          */
u32  lut3d_menu_writes(void);          /* sections written by a menu confirm                     */
u32  lut3d_stub_bytes(u8 out[LUT_STUB_LEN]);   /* the trampoline with THIS build's relay literal */
/* 1 = 0x03E9F0EC is 0xFF (free) or holds a trampoline of OUR shape (any relay literal inside this
 * payload's 1 MiB window).  navanav's slot adoption calls this so a leftover LUT stub from a
 * previous flight never makes the SWAP hook refuse to install. */
u32  lut_hook_slot_matches(void);
u32  lut3d_site_word(u32 *word);               /* the BL this build would install                */
u32  lut3d_relay(u8 *sec);                     /* the trampoline target (exposed for the tests)   */

/* ---- navv22: the read-back report and the UNINSTALL=1 leftover restore --------------------------
 * lut3d_orig_mode(kind)  the mode word the section held at lut3d_init() (the value a normal release
 *                        restores); lut3d_section_mode(kind) is what it holds NOW.  The exit
 *                        report compares the two after lut3d_hook_release(), exactly like it
 *                        compares the 4 site bytes.
 * lut3d_hook_restore_leftover() is the UNINSTALL card's half: this flight never installed the
 * hook, so the module state is empty; if the SITE still holds this build's BL it is put back to
 * LUT_SITE_ORIG, and both known sections are switched off with lut3d_disable() (flags/value/mode
 * 0 = the standard "no 3D LUT" state).  Returns a LUT_REL_* code.  It never writes over a foreign
 * word, and it is a no-op when the site already holds LUT_SITE_ORIG. */
u32  lut3d_orig_mode(u32 kind);
u32  lut3d_section_mode(u32 kind);
u32  lut3d_hook_restore_leftover(void);

#endif /* LUT_HOOK_H */
