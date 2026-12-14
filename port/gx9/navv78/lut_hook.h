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
/* navv35 F1: the firmware's per-unit copy of the signature it last UPLOADED.  The gate
 * 0x0403E87E compares the section's signature against this (per unit, 8 bytes each); if they are
 * "equal" it returns WITHOUT uploading -- that is the silent "wrote it 450 times but the picture
 * never moved" window (reports/lut-boot-timing-2026-12-12.md 3.3 H3).  A-level: `0x0403E8A8
 * ldr r3,[pc,#0x3e8]` -> literal 0x06359738.  Fixed firmware RAM, read-only for us. */
#define LUT_SIG_SHADOW      0x06359738u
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
#define LUT_WHY_SITE2       0x6Bu    /* the second (fixed-image) apply site is not what we analysed */
#define LUT_WHY_RUNG        0x6Cu    /* navv21: a strength rung outside 0..4                        */
#define LUT_WHY_LOOK        0x6Du    /* navv39: a film-grid look index outside 0..11                */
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
/* navv37 (defect 2): re-read a:\\NOVALUT.BIN and rebuild the rung's pack.  Only meaningful after
 * lut3d_init(); returns 1 when the card table is now valid.  navanav entry() calls it in a bounded
 * loop when the FIRST read failed (the first-boot-after-insert race), never on the success path. */
u32  lut3d_card_reload(void);
u32  lut3d_card_serial(void);
/* navv35 F1: the serial that will actually be written (card/rung high byte UNCHANGED, low 24 bits
 * carry this flight's nonce), the exact 8 signature bytes the relay would store for `sel`, and
 * what lut3d_init() read from LUT_SIG_SHADOW[unit] BEFORE the nonce was chosen (zeros when the
 * address was not sane).  These are for the log/tests, not for the relay. */
u32  lut3d_serial_of(u32 sel);
void lut3d_sig_bytes_of(u32 sel, u8 out[8]);
void lut3d_shadow_bytes(u32 unit, u8 out[8]);
u32  lut3d_shadow_ok(void);
u32  lut3d_nonce(void);                /* this flight's nonce seed (0 while F1 is not armed)    */
u32  lut3d_nonce_steps(void);          /* +1 iterations the shadow-collision rule needed        */
/* navv35 F1 arming: call BEFORE lut3d_init().  on=1 (an AWAY flight, i.e. the delivery card)
 * reads the firmware shadow and gives the card serial a per-flight low-24 nonce that is different
 * from both shadows.  on=0 keeps navv31's exact serial (and opens no shadow read), which is what
 * makes every AWAY=0 flight byte-identical to navv31 -- report requirements 1 and 3. */
void lut3d_set_nonce(u32 on);
u32  lut3d_nonce_on(void);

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

/* ---- navv39: the film grid's apply ------------------------------------------------------------
 * Read a:\NOVALU<look>.BIN (same 2948-byte format as NOVALUT.BIN), validate it, make it the card
 * table at rung 4 and write it to the live section through lut3d_menu_apply(1,1).  LUT_OK on
 * success; LUT_WHY_LOOK (index outside 0..11), LUT_WHY_FILE / LUT_WHY_SIZE / LUT_WHY_TABLE (the
 * look's file) or LUT_WHY_INIT.  A failure changes NO section and NO table: the picture keeps the
 * look that is already live, which is what the hint row then says. */
u32  lut3d_look_apply(u32 look);
/* navv43 P0-4: the two halves, for a caller that must put a deadline between them.  load() is the
 * only one that touches the card; commit() only RAM + the two live sections. */
u32  lut3d_look_load(u32 look);
u32  lut3d_look_commit(void);

/* ---- navv68: A TABLE THAT IS ALREADY IN RAM ------------------------------------------------
 * The hold task must switch look without touching the card and WITHOUT writing a section itself.
 * entry() preloads every look's 729 packed nodes into its own .bss through lut3d_look_preload();
 * the task's switch only swaps the pack/serial the relay reads; the relay (called by the camera's
 * own apply on the next frame) writes the LIVE section it was handed in r0.
 *
 *   lut3d_ram_init()     one-time setup with NO card access: identity table + the nonce's shadow
 *                        read + ready.  (lut3d_init() opens a:\\NOVALUT.BIN and a:\\NOVAUI.CFG --
 *                        correct for the menu path, unnecessary and unwanted here.)
 *   lut3d_look_preload() READ + VALIDATE a:\\NOVALU<look>.BIN into `packed` and return its card
 *                        serial.  This is the I/O half; call it from entry(), never from a task.
 *   lut3d_live_commit()  make a preloaded pack the relay's live table at rung 4 and rebuild the
 *                        nonce'd serial.  RAM ONLY: it writes no section and calls no firmware.
 *                        The next relay entry writes whatever section the hook was given.
 */
void lut3d_ram_init(void);
u32  lut3d_live_commit(const u16 *packed, u32 serial);
/* navv68 v2: the FACTORY slot.  stop() turns the captured live section off, then restores the
 * 4-byte site (the 8-byte trampoline stays inert).  start() reinstalls the 12 bytes and lets the
 * next apply repaint.  live_sec() is the r0 captured by the relay (0 before the first entry). */
u32  lut3d_live_sec(void);
u32  lut3d_live_stop(void);
u32  lut3d_live_start(void);
u32  lut3d_hook_installed(void);
u32  lut3d_look_preload(u32 look, u16 *packed, u32 *serial);

/* ---- navv74: THE LIVE TABLE IS A POINTER, AND THE RELAY IS THE ONLY WRITER ---------------- */
/* navv68 kept a two-entry double buffer (identity[0] / card[1]) and a switch copied 2 916 bytes
 * from the holding pack into g_lut3d_pack[1] (g_lut3d_live_commit()) so the relay's fixed source
 * saw it.  With the key FSM inside the relay there is no other context: the switch can simply
 * point the relay at the selected pack.  Three stores instead of a 2 916-byte copy, and no
 * concurrency because the relay itself is the only writer.  The relay reads exactly these two
 * globals (plus the on/factory/ready flags it already read):
 *
 *   g_lut3d_live_pack     address of a 4-byte-aligned u16[1458] pack (never 0 when on)
 *   g_lut3d_live_serial   the serial whose 8-byte signature the relay writes at sec+0xB70
 *
 * g_lut3d_repaint is a one-shot: set = 1 by any switch, the next relay entry that writes a section
 * clears it.  It exists so a switch can NEVER be swallowed by navv61's write-once fast path, even
 * if two look files happened to carry the same serial.  It costs 3 instructions per apply. */
extern u32 g_lut3d_live_pack;
extern u32 g_lut3d_live_serial;
extern u8  g_lut3d_repaint;
/* the relay's other flags, declared here so entry() can set the live source without a call */
extern u8  g_lut3d_on;                  /* 1 = paint the live table                            */
extern u8  g_lut3d_factory;             /* 1 = the factory slot: relay writes flags/mode 0     */
/* entry: the file's serial passed through this flight's nonce (the signature the gate must see). */
u32  lut3d_live_serial_prepare(u32 file_serial);

/* ---- navv61: THE SECOND APPLY SITE IS OFF BY DEFAULT -------------------------------------------
 * LUT_SITE2 (0x0403F7B6) is the ALTERNATE FIXED-IMAGE path.  On the 2026-12-13 hardware flight the
 * operator saw GRID LINES IN PLAYBACK after our LUT had been switching all session; the fixed-image
 * apply is the playback/still path, so patching it makes our engine touch a camera-native image
 * whose JPEG already carries the LUT, and whose UI/mesh is composited in the same buffer.
 * DEFAULT 0: only LUT_SITE (the live-view dispatcher) is patched; the fixed-image site keeps its
 * factory bytes and no relay runs there.  LUTSITE2=1 on the card restores navv50's two-site
 * behaviour for a bench experiment.
 * lut3d_site2_enable() must be called BEFORE lut3d_hook_install(). */
void lut3d_site2_enable(u32 on);
u32  lut3d_site2_enabled(void);
/* navv61: the write-once fast path.  navv61 gates it to AWAY flights; navv65 has no AWAY, so its
 * entry() enables it explicitly (the section is armed once and only rewritten when the camera's
 * apply changed flags/mode/signature).  Call before lut3d_hook_install(). */
void lut3d_fast_enable(u32 on);
/* navv61: relay fast path.  When the section already carries flags 7 / mode 7 / OUR 8-byte
 * signature, the relay skips the 2 916-byte node copy (and counts it).  The camera can still
 * change the section at any time; its flags/mode/signature then differ and the next apply rewrites
 * it, so the fast path cannot make the LUT go stale.  lut3d_relay_skips() is the number of copies
 * avoided; lut3d_relay_writes() stays the number actually performed. */
u32  lut3d_relay_skips(void);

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
u32  lut3d_lr_first(void);             /* navv35 F3: LR of the FIRST apply this flight saw       */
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
u32  lut3d_section_flags(u32 kind);    /* navv35 F3: the section's flags byte NOW (log truth)     */
u32  lut3d_section_unit(u32 kind);     /* navv35 F3: the section's unit word NOW (log truth)     */
u32  lut3d_hook_restore_leftover(void);

#endif /* LUT_HOOK_H */
