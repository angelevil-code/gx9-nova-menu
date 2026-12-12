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
/* navv20: the SECOND entry into the same apply.  0x0403F71E (the alternate fixed-image path,
 * avio+0x138 == 0xFF) ends with `pop.w {r4,r5,r6,lr}` then `b.w 0x0403E990` -- a TAIL CALL, so the
 * value in LR at apply is still 0x0403E07A, the return address of the `bl 0x0403F71E` at
 * 0x0403E076.  Reports: out/fuchaz-latest/repo/GX9-地址表-v0.md ("only two callers"), verified here
 * against out/gx9_dec/03_program.bin (reports/navv20-2026-12-11.md 1).  Both 4-byte branches are
 * patched to the SAME trampoline; the relay tells them apart by LR. */
#define LUT_SITE2           0x0403F7B6u   /* b.w 0x0403E990 (the fixed-image tail call)          */
#define LUT_SITE2_ORIG      0xB8EBF7FFu   /* bytes ff f7 eb b8                                  */
#define LUT_SITE2_PREV      0x4070E8BDu   /* pop.w {r4,r5,r6,lr} at site2-4 (a neighbour)       */
#define LUT_SITE2_NEXT      0x4C1Fu       /* ldr r4,[pc,#0x7c] at site2+4 (a branch target)     */
#define LUT_ALT_RET         0x0403E07Au   /* LR at apply on the fixed-image path                */
#define LUT_FIXED_SEC_LEN   0xC20u        /* what the fixed-image restore cleans                */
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

/* ---- navv32: LUTSLOT -- ONE card, several LUT files, switchable without a reboot ------------------
 * Every payload up to navv28 read exactly one fixed file name (a:\NOVALUT.BIN): "one look = one
 * card".  navv32 keeps that path when the card says nothing, and adds a SLOT on top of it:
 *
 *   LUTSLOT=0..7      which slot this flight opens.  LUTNAME0..LUTNAME7 rename the eight slots
 *                     (8.3 file names, upper-cased).  Both keys live in a:\NOVAHOLD.CFG, so the
 *                     slot is chosen before lut3d_init() opens anything.
 *   default names     slot 0 = NOVALUT.BIN, slots 1..7 = NOVALU0.BIN .. NOVALU6.BIN
 *   fallback          a slot whose file is absent/invalid falls back to a:\NOVALUT.BIN and says so
 *                     (lutfallback=1 in the log); with neither file there is no table (lutcard=0)
 *   signature         in slot mode the serial is the CONTENT hash (the CRC-32 the format already
 *                     carries over the 2916 node bytes), not the header's stored serial -- that is
 *                     what makes the firmware re-upload a different table after a slot switch.
 *                     A card that spells neither LUTSLOT nor LUTNAME keeps navv28's exact path
 *                     (header serial, no extra log field, no fallback), which is why navv28's own
 *                     suites still pass byte for byte on a card that does not use slots.
 *
 * lut3d_slot_set() reloads immediately: it reads the new file, rebuilds the strength rung and leaves
 * the section write to the caller (lut3d_menu_apply()), the same path a strength change uses.  It
 * does not touch the strength rung, so "LUTSTR + a slot switch" keeps the operator's mix.
 * Everything here is called from the menu task only; the frame path (the relay) reads only the two
 * prepared tables and a serial that is written before they are published, exactly as in navv21.
 */
#define LUT_SLOTS       8u
#define LUT_SLOT_NAME   12u     /* 8.3 file name + NUL                                  */

/* The card's eight slot names (call BEFORE lut3d_init(); an empty/unusable name keeps the
 * default). */
void lut3d_slot_name(u32 slot, const char *name);
/* This card is a multi-LUT card: open `slot` at boot (before lut3d_init()). */
void lut3d_slot_config(u32 slot);
u32  lut3d_slot(void);                 /* the slot in force (0..7)                             */
u32  lut3d_slot_cfg(void);             /* 1 = LUTSLOT/LUTNAME was configured (or the menu used it) */
u32  lut3d_slot_fallback(void);        /* 1 = the table in force came from NOVALUT.BIN because the
                                          requested slot file failed                          */
const char *lut3d_slot_file(void);     /* the 8.3 name actually read (no "a:\")                */
u32  lut3d_slot_serial(void);          /* the serial the table in force is signed with         */
/* Reload `slot` now.  LUT_OK, LUT_WHY_SLOTNUM (outside 0..7), LUT_WHY_INIT, or the file's own
 * LUT_WHY_FILE/SIZE/TABLE when neither the slot nor the fallback could be read.  A total failure
 * leaves the previous table, the previous slot and every section byte untouched. */
u32  lut3d_slot_set(u32 slot);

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
#define LUT_WHY_SITE2       0x6Bu    /* the second (fixed-image) apply site is not what we analysed */
#define LUT_WHY_RUNG        0x6Cu    /* navv21: a strength rung outside 0..4                        */
#define LUT_WHY_SLOTNUM     0x6Du    /* navv32: a LUT slot outside 0..7                             */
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

/* ---- navv21: LUT STRENGTH --------------------------------------------------------------------
 * The GX9 firmware has no strength field (reports/upstream-port-2026-12-11.md 1.4/3: the whole
 * reason navv13 could only print " *").  A rung is therefore a TABLE, not a setting: the mix is
 * computed with upstream NOVA's own arithmetic (lut9.c = repo/developer/src/lutc.c, byte-exact) and
 * packed with the same lut3d_pack() the card table uses.  The result lands in g_lut3d_pack[1] --
 * the slot the relay and lut3d_menu_apply() already read -- so a strength change then uses the
 * EXISTING write path; no new hook, no new firmware address.
 *
 *   0..3 -> identity + (rung/4) x (card - identity)     (lut9_strength, 0/25/50/75 %)
 *   4    -> the card table itself, byte for byte        (100 %, exactly what navv20 writes)
 *
 * The default is rung 4, so a card that never stored a rung behaves like navv20.  The rung is read
 * from a:\NOVAUI.CFG at lut3d_init() (lut_cfg.c) and written back by the menu. */
u32  lut3d_strength(void);             /* the rung in force, 0..4                              */
u32  lut3d_strength_pct(void);         /* ... in lutc.c's units, 0/25/50/75/100                */
u32  lut3d_strength_src(void);         /* 0 = built-in default (100%), 1 = read from the card   */
u32  lut3d_strength_sets(void);        /* how many times set() rebuilt the table               */
/* Rebuild the effective table for `rung` and return LUT_OK.  LUT_WHY_RUNG (outside 0..4),
 * LUT_WHY_NOCARD (no usable a:\NOVALUT.BIN), LUT_WHY_INIT.  Does NOT write a section: the caller
 * uses lut3d_menu_apply() for that, exactly like the two rows above it. */
u32  lut3d_strength_set(u32 rung);
/* The table lut3d_menu_apply(sel) would write: sel 0 = identity, sel 1 = card at the current rung.
 * Exposed so the suite can judge the bytes without a firmware apply. */
const u16 *lut3d_pack_table(u32 sel);

/* navv20: what the relay may do.  engine=1 writes the table (LUTHOOK=1); lr_probe=1 keeps an
 * 8-entry ring of the distinct LR values seen at apply (LUTPROBE=1).  engine=0 + lr_probe=1 is the
 * OBSERVE-ONLY probe: the relay writes NO section on either path and only records/forwards.
 * Call before install(). */
void lut3d_relay_config(u32 engine, u32 lr_probe);

/* The hook.  install() returns LUT_OK or a LUT_WHY_* code; release() a LUT_REL_* code. */
u32  lut3d_hook_install(void);
u32  lut3d_hook_release(void);
u32  lut3d_hook_active(void);
u32  lut3d_hook_why(void);             /* last install code                                     */
u32  lut3d_hook_rel(void);             /* last release code (LUT_REL_*)                          */
u32  lut3d_relay_frames(void);         /* relay entries                                          */
u32  lut3d_relay_writes(void);         /* sections written by the relay (dispatcher path, apbl=) */
u32  lut3d_relay_apfix(void);          /* fixed-image sections reset by the relay (apfix=)       */
u32  lut3d_probe_only(void);           /* 1 = observe-only relay (LUTPROBE=1, LUTHOOK=0)         */
u32  lut3d_lr_count(void);             /* distinct LR values recorded, 0..8                      */
u32  lut3d_lr_at(u32 i);               /* LR value (bit 0 cleared), 0 = the dispatcher path      */
u32  lut3d_menu_writes(void);          /* sections written by a menu confirm                     */
u32  lut3d_stub_bytes(u8 out[LUT_STUB_LEN]);   /* the trampoline with THIS build's relay literal */
/* 1 = 0x03E9F0EC is 0xFF (free) or holds a trampoline of OUR shape (any relay literal inside this
 * payload's 1 MiB window).  navanav's slot adoption calls this so a leftover LUT stub from a
 * previous flight never makes the SWAP hook refuse to install. */
u32  lut_hook_slot_matches(void);
u32  lut3d_site_word(u32 *word);               /* the BL this build would install                */
u32  lut3d_site2_word(u32 *word);              /* the B.W this build would install at site2      */
u32  lut3d_relay(u8 *sec);                     /* lut_relay.S: the trampoline target (exposed)   */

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
