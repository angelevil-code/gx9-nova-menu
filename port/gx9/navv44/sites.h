/* sites.h -- every firmware address this payload touches, with the evidence that makes it usable.
 *
 * The mechanism is upstream NOVA's (repo/developer/src/disp.c:73,166-177,286-305): ownership of the
 * screen is not "repaint faster", it is "make the buffer exchange a no-op". The swap funnel is the
 * only place every exchange goes through, so that is the hook site:
 *
 *   hook(surface, idxp):
 *       *idxp = <the front index already in the surface record>   (no exchange)
 *       eglWaitClient()                                           (drain the GPU queue, as the swap would)
 *       return 1  ->  the trampoline returns 1 without running the funnel at all
 *   =>  the firmware believes the swap happened; the scan-out address never changes;
 *      the screen keeps showing one buffer (F) and stops flickering.
 *
 * A patch site is only ever written after its 4 original bytes AND its neighbours match the
 * values below; any mismatch => verdict=REFUSE and not one byte is written (PAYLOAD-RULES 5).
 * The swap literal is a hard-coded address with a read-back assert, NOT a formula: see
 * reports/swap-hook-constants.md 1.2 (the formula Align4(site+4)+0x100 gives 0x0480A548, which
 * reads 0x07DF5710 -- wrong; the literal really is at 0x0480A544).
 *
 * Annotated: [O] directly observed (reproducible with hook_evidence.py), [D] mechanically derived.
 */
#pragma once

/* ---------------------------------------------------------------------------
 * 1. the hook site: the swap funnel (postboot1, RAM 0x047F0000..0x04C30000)
 * ------------------------------------------------------------------------- */
/*   0480a442  404a        ldr  r2,[pc,#0x100]      -> the literal at 0x0480A544 = 0x07DF5BFC
 *   0480a444  70b5        push {r4,r5,r6,lr}        <- 4-byte patch covers these two instructions
 *   0480a446  143a        subs r2,#0x14             -> 0x07DF5BE8 = display state
 *   0480a448  0c46        mov  r4,r1                 (r4 = idxp: the out-parameter)
 *   0480a44a  0546        mov  r5,r0                 (r5 = EGLSurface)
 *   0480a44c  0146        mov  r1,r0
 *   0480a44e  5068        ldr  r0,[r2,#4]             (display handle)
 *   0480a450  eff749fc    bl   0x047F9CE6            <- eglSwapBuffers (EGL dispatch table 0x04BC4400)
 *   0480a454  2846        mov  r0,r5
 *   0480a456  fff75bfd    bl   0x04809F10            (driver submit, cmd 0xE010 -> new front index)
 *   0480a45a  2060        str  r0,[r4]                (*idxp = new index)
 *   0480a45c  0120        movs r0,#1                  (the funnel always returns 1)
 *   0480a45e  70bd        pop  {r4,r5,r6,pc}
 * Uniqueness: `40 4a 70 b5` occurs exactly ONCE in the whole 4,456,448 B postboot1 [O]
 * (reports/swap-hook-constants.md 1.1). The 12-byte signature
 * `40 4a 70 b5 14 3a 0c 46 05 46 01 46` is also unique [O]. */
#define FUNNEL           0x0480A442u
#define FUNNEL_ORIG      0xB5704A40u    /* [O] u32 @0x0480A442 = 40 4a 70 b5            */
#define FUNNEL_CONT      0x0480A446u    /* continuation after the two displaced insns    */
#define FUNNEL_PREV      0x0480A43Eu    /* [O] u16 = 0xE8BD (pop.w ..., function boundary) */
#define FUNNEL_LIT_ADDR  0x0480A544u    /* [O] the word the displaced ldr reads          */
#define FUNNEL_LIT_VALUE 0x07DF5BFCu    /* [O] display state + 0x14 (read-back asserted)  */

#define EGL_SWAP_BUFFERS 0x047F9CE6u    /* [O] EGL dispatch table entry at 0x04BC4400:
                                         *     {name "eglSwapBuffers" @0x04B4C559, fn 0x047F9CE7} */
#define EGL_WAIT_CLIENT  0x047F83AEu    /* gx9.h; upstream calls it to drain the GPU queue
                                         * instead of swapping (disp.c:172)              */
#define SUBMIT           0x04809F10u    /* driver submit (cmd 0xE010), called by the funnel */

/* self-checks that need no patching (reports/swap-hook-constants.md 1.3-1.5) */
#define CHK_INDEXWRITE   0x047F420Au    /* u16 == 0xB538; the funnel's only caller; writes S+0x0e */
#define CHK_INDEXWRITE2  0xB538u
#define CHK_VIS_CALL     0x0406C368u    /* [O] u32 == 0xFB1FF013 -> bl 0x0407F9AA (program)      */
#define CHK_VIS_CALL_W   0xFB1FF013u
#define CHK_VIS_BODY     0x0407F9AAu    /* [O] push {r4,lr}; sub sp,#0x338; mov r4,r0            */
#define CHK_SRC_FN       0x0405F850u    /* [O] push.w {r4-r11,lr}; sub sp,#0xd4 -> 2 args        */

/* ---------------------------------------------------------------------------
 * 2. the near stub slot -- a code hook needs a trampoline within B.W range (+-16 MiB)
 * ---------------------------------------------------------------------------
 * The payload lives at 0x00A13000, ~62 MiB below postboot1: a Thumb-2 B.W from the site to our
 * own image is OUT OF RANGE [D]. So the trampoline has to live near the site.
 *
 * 0x03E9F000 is the loader-hook slot the running firmware already contains (HANDOVER 2:
 * "loader 槽位 0x03E9F000, loader_status 0x03E9F100"). out/loader_gx9.bin is 288 B and its own
 * report (reports/loader-stub.md 0) says: a 256 B code window of which 152 B are used, plus the
 * 32 B loader_status image => 0x03E9F098..0x03E9F100 are padding of our own patch (the file is
 * 0xFF-filled there [O]). Borrowing that padding keeps the write inside a page the project already
 * owns instead of guessing at unexplored RAM.
 *
 * Distance site -> slot: 0x0480A442 - 0x03E9F098 = 0x9693AA (9.87 MB) < 16 MiB [D].
 *
 * navv7: the 104 bytes are now partitioned at FIXED offsets, and every trampoline that lands here
 * is adopted in place and never wiped (a core that still holds an old B.W must land in executable
 * bytes -- the P0 rule of reports/hook-safety-2026-12-09.md G2.12/G4.9):
 *   +0  .. +47   (48 B) the swap trampoline (stub.S), written by navanav install()
 *   +48 .. +75   (28 B) the OSDOFF visibility trampoline (stubv.S), only when OSDOFF=1
 *   +76 .. +83   ( 8 B) the MUTEKEY=2 thunk (mute_key2.c), only when MUTEKEY=2
 *   +84 .. +103  (20 B) untouched 0xFF padding
 * navv6 left +76..+103 0xFF, so a navv6 flight's slot is a subset of this layout. */
#define STUB_SLOT        0x03E9F098u
#define STUB_SLOT_LEN    104u           /* 0x03E9F098..0x03E9F0FF                    */
#define STUB_SLOT_END    0x03E9F100u    /* loader_status starts here                  */
#define STUB_SLOT_OSD    (STUB_SLOT + 48u)    /* 0x03E9F0C8: the OSDOFF stub              */
#define STUB_SLOT_THUNK  (STUB_SLOT + 76u)    /* 0x03E9F0E4: the MUTEKEY=2 thunk (8 B)    */
#define STUB_SLOT_FILL   0xFFu          /* free padding reads as 0xFF [O]             */
#define LOADER_SLOT      0x03E9F000u    /* first 8 bytes of out/loader_gx9.bin        */
#define LOADER_SLOT_W0   0xB088B57Fu    /* [O] 7f b5 88 b0                            */

/* ---------------------------------------------------------------------------
 * 3. what the frozen frame is: the surface record behind the screen entry
 * ---------------------------------------------------------------------------
 * SCR_LCD 0x07F98248  +0x2c -> surface record S (0x18 B)
 *   S+0x04 surface handle (exactly what the swap funnel passes to eglSwapBuffers)
 *   S+0x08 u16 w 0x0500   S+0x0a u16 h 0x02D0   S+0x0c u16 stride 0x1400
 *   S+0x0e u16 front index 0/1   S+0x10 u32 bufA   S+0x14 u32 bufB  (bit 28 = bus handle)
 * front_of(): idx==1 -> +0x10 else +0x14 (the firmware's own 0x047F40E0 / disp.c:114).
 * Evidence: reports/surface-hunt.md 2.1/2.2, reports/osd-publish.md 4.1, out/surface_candidates.tsv.
 * This is also A3's answer: GX9 has no resolved SHADOW_D (0x01d93640, map REFUSE), so the
 * "current front" is read from the record; the plane table (0x05F8D890+0x0c) is the second,
 * independent source, and the payload logs both instead of trusting either blindly. */
#define RO_SCR_LCD       0x07F98248u
#define RO_SCR_TV        0x07F98280u    /* SCR_LCD + 0x38 (0x047F2E56: 0x07F982C8 - 0x48) */
#define SCR_REC_OFF      0x2Cu
#define RO_PLANE_TAB     0x05F8D890u    /* reports/plane-present.md 2.5: 4 slots x 0x44 B   */
#define PLANE_SLOT       0x44u

/* measured scan-out buffers (HANDOVER 2 "帧缓冲（物理）"; T137 wrote them, T138 rendered into
 * them with verdict=PRESENT). The record must name exactly this pair. */
#define FB_A             0x09DB0800u
#define FB_B             0x09A2C800u
#define FB_SPAN          0x384000u      /* 1280*720*4 = one buffer                    */
#define BUS_BIT          0x10000000u    /* bit 28 of the handle; masked before use    */

/* The pair the record must name, as data: the payload logs it, so the log says which pair it
 * demanded even if it REFUSEd. (The compiler folds the individual comparisons into transformed
 * immediates, so this table is also what makes both addresses visible in the image.) */
static const volatile u32 MEASURED_FB[2] = { FB_A, FB_B };   /* volatile: the log must really
                                                             * read the table, not a folded copy */

/* ---------------------------------------------------------------------------
 * 4. cache maintenance (ARM-mode routines: addresses stay EVEN, never |1)
 * ------------------------------------------------------------------------- */
#define FW_DCACHE_CLEAN     0x0432688Cu  /* gx9.h: dcache_clean(addr,len)              */
#define FW_DCACHE_CLEAN_INV 0x04326778u  /* map high (reports/nova-display-port.md 2.1)
                                          * clean+invalidate; used ONLY to drop stale
                                          * cached lines before READING a buffer the GPU
                                          * may have rewritten (disp.c:152 does the same). */
#define FW_ICACHE_INVAL_ALL 0x043269A0u  /* gx9.h: icache_invalidate_all(void)         */

/* ---------------------------------------------------------------------------
 * 5. A1 (not in this payload): the other two pieces of the three-piece set
 * ---------------------------------------------------------------------------
 * Swap suppression alone is known to be insufficient on GX80 (disp.c:220-227): plane A (the
 * histogram / level gauge) is a separate hardware layer ABOVE the UI plane and reappears on the
 * frozen frame unless the visibility applier is hooked as well, and the two plane-source write
 * points must pin the source to F. Addresses are resolved (see the CHK_* entries above plus
 * lock13 0x0406C278/0x0406C6D6 and the replay wrapper 0x0406C2B2), but the GX9 *record layout*
 * the applier programs (v[0..10]: out / master / PIC1 / PIC2 / A / B / C / UI-mode) is NOT
 * measured, so hooking it would be a guess. This payload therefore does swap inhibition only and
 * says so; the plane table probe (PL0..PL3) predicts whether plane A is active. */

/* 0x70, 0x40000000, any flash/UPD address: never materialised by this payload.
 * check_hookdraw.py asserts none of them appears in the image. */
