/* planepin.h -- T147: keep the frozen frame (a) on the scan-out and (b) free of the
 * firmware's overlay layers.  Analysis: reports/t147-visibility-applier.md
 *
 * Two mechanisms, two hook sites, both entries of firmware functions (so every static
 * caller is covered -- verified by a 32-bit branch scan over all 9 decrypted segments):
 *
 *   1. plane source pin   site 0x0405F850  "AVIO_PLANE_SetGfxDisplaySource"-shaped setter
 *      The setter copies the caller's descriptor into a 0x44-byte record in the plane
 *      table.  Field [8] of the caller's struct is the scan-out address; the setter moves
 *      it to record +0x0c (0x05F8D890 + 0x0c for the UI plane).  We rewrite that field to
 *      the frozen front buffer F before the body reads it, so whatever the firmware
 *      computed, the plane scans out F.
 *
 *   2. visibility applier  site 0x0407F9AA  the per-output "apply visibility" entry
 *      It fans the 11-word record v[0..10] out into four sub-appliers.  v[4],v[5],v[6] are
 *      the mode words of the three overlay layers (0..3, 0 = off); v[7] is the UI-plane
 *      mode (0 = off).  We force the three overlay modes to 0 and, if the firmware produced
 *      v[7]==0, restore it from the firmware's own per-output mode table.
 *
 * Every constant below is a byte in the decrypted segments under out/gx9_dec, not a memory
 * of a report; the live GX9 log (out/hwlogs/20261206/L3-zh-NOVAHOLD.LOG, the "P ..." rows)
 * reads the same words at run time, which is the only reason these sites are trusted
 * enough to patch.
 *
 * PAYLOAD-RULES compliance: RAM only, no flash, no 0x70, no 0x40000000; the hook bodies do
 * bounded work (<= 64 reads/writes, no I/O, no loops over memory); every write to firmware
 * code happens only after the original 4 bytes AND the continuation AND the caller's branch
 * match the values below, and any mismatch means "write nothing" (fail-closed).
 */
#pragma once

typedef unsigned char      u8;
typedef unsigned short     u16;
typedef unsigned int       u32;

/* ---------------------------------------------------------------------------
 * 1. hook sites.  Displacement is exactly one Thumb-2 B.W (4 bytes), which covers
 *    the two 16-bit instructions of `vis` and the single 32-bit push of `src`.
 * ------------------------------------------------------------------------- */
/* applier entry 0x0407F9AA:  10 b5        push {r4,lr}
 *                             ce b0        sub  sp,#0x138
 *                             04 46        mov  r4,r0      <- continuation, not displaced
 * u32 == 0xB0CEB510 == live log "P VISFN=0xB0CEB510,0x21984604" (that word is
 * 0x10b5/0xceb0/0x0446/0x9821 -> push, sub, mov r4,r0, ldr r1,[sp,#0x84]). [O] */
#define PP_VIS_ENTRY     0x0407F9AAu
#define PP_VIS_ORIG      0xB0CEB510u
#define PP_VIS_CONT      0x0407F9AEu    /* u16 == 0x4604 (mov r4,r0)                     */
#define PP_VIS_CONT_W0   0x4604u

/* setter entry 0x0405F850:    2d e9 f0 4f  push.w {r4-r11,lr}
 *                             b5 b0        sub   sp,#0xd4     <- continuation
 * u32 == 0x4FF0E92D == live log "P PLANE=0x4FF0E92D,0x4604B0B5" (b5 b0 04 46 =
 * sub sp,#0xd4 / mov r4,r0). [O] */
#define PP_SRC_ENTRY     0x0405F850u
#define PP_SRC_ORIG      0x4FF0E92Du
#define PP_SRC_CONT      0x0405F854u    /* u16 == 0xB0B5 (sub sp,#0xd4)                  */
#define PP_SRC_CONT_W0   0xB0B5u

/* the applier's only static caller: 0x0406C368  u32 == 0xFB1FF013  (bl 0x0407F9AA)
 * == live log "P VISSITE=0xFB1FF013,0x4005F80B". [O]
 * Branch scan over 03_program/05_postboot1/06_postboot2/07..09: the applier entry has
 * exactly 1 32-bit branch and 0 literal function pointers; the setter entry has 2
 * (0x047F2032, 0x047F328C, both postboot1) and 0 literal pointers.  Patching the ENTRY
 * therefore covers the whole static call surface of both. [O] */
#define PP_BUILDER_CALL  0x0406C368u
#define PP_BUILDER_W0    0xFB1FF013u

/* ---------------------------------------------------------------------------
 * 2. where the stub bytes live.  The payload image (0x00A13000) is ~62 MiB from the
 *    sites, far outside a B.W (+-16 MiB), so the trampolines must sit near the sites.
 *    The loader-hook slot's 104 B of padding (0x03E9F098..0x03E9F100) is the one
 *    region this project already owns and has proven writable on the real camera
 *    (NOVAHOLD writes its 48 B swap stub at 0x03E9F098).
 *
 *     0x03E9F098 + 0x30  NOVAHOLD swap stub (48 B)      -> ends 0x03E9F0C8
 *     0x03E9F0C8 + 0x1C  planepin applier stub (28 B)   -> ends 0x03E9F0E4
 *     0x03E9F0E4 + 0x1C  planepin setter stub  (28 B)   -> ends 0x03E9F100  (slot end)
 *     = 48 + 28 + 28 = 104 B, the padding fills exactly.
 *
 * Stub layout (both 28 B, verified byte-for-byte by test_planepin_unicorn.py):
 *   push.w {r0-r3,r12,lr} / movs r1,#<which> / ldr.w r12,=hook / blx r12 /
 *   pop.w  {r0-r3,r12,lr} / <replay the displaced instructions> / b.w <site+4> / .word hook
 * The literal is at blob offset 0x18 in both stubs; install() writes hook|1 there
 * (PAYLOAD-RULES 9: a function pointer is always odd).
 *
 * The stubs are NOT position independent on purpose: assembling them at the fixed
 * address lets the replay+continuation be plain PC-relative code (no literal per
 * branch, 4 bytes saved per stub, which is what makes 48+28+28 fit exactly).  A blob
 * built for 0x03E9F0C8 is therefore only valid there; install() refuses any other base.
 * ------------------------------------------------------------------------- */
#define PP_STUB_V_BASE   0x03E9F0C8u
#define PP_STUB_S_BASE   0x03E9F0E4u
#define PP_STUB_LEN      28u
#define PP_STUB_HOOK_OFF 0x18u          /* the .word at blob+0x18 = hook|1            */
#define PP_STUB_SLOT     0x03E9F098u    /* whole borrowed padding (for the FF check)  */
#define PP_STUB_SLOT_LEN 104u
#define PP_FILL          0xFFu

/* ---------------------------------------------------------------------------
 * 3. the plane table the setter writes (0x44 B per slot).
 *    Base 0x05F8D7D0 comes from the setter itself: out==0 copies to lit+0xC0 =
 *    0x05F8D890 (the address the NOVAHOLD probe already reads as RO_PLANE_TAB), out==1
 *    to 0x05F8D890+0x110.  sel->slot index: 6->0, 18->1, 19->2, 20->3. [O]
 *      +0x04 out      +0x08 sel      +0x0c source address (bit 28 = bus handle)
 *      +0x14 stride/64 (+0x18 w, +0x1c h)  -- live: 0x50 / 864 / 480, stride 0x1400/64
 *    The caller's struct is the same five fields at +0,+4,+8,+0xc,+0x18,+0x1c. [O] */
#define PP_PLANE_TAB     0x05F8D890u
#define PP_PLANE_SLOT    0x44u
#define PP_PLANE_OFF_OUT 0x04u
#define PP_PLANE_OFF_SEL 0x08u
#define PP_PLANE_OFF_SRC 0x0Cu
#define PP_PLANE_OFF_SQ  0x14u
#define PP_PLANE_OFF_W   0x18u
#define PP_PLANE_OFF_H   0x1Cu
#define PP_SEL_GFX       6u
#define PP_SEL_MAP_FN    0x0405FC5Au    /* cmp #6/#0x12/#0x13/#0x14 -> 0/1/2/3         */
#define PP_BUS_BIT       0x10000000u

/* measured scan-out pair (T137/T138, HANDOVER 2, re-confirmed by the L1/L2/L3 logs) */
#define PP_FB_A          0x09DB0800u
#define PP_FB_B          0x09A2C800u

/* ---------------------------------------------------------------------------
 * 4. the applier record v[0..10] (the builder 0x0406C2B2 builds it on its own stack,
 *    0x2C bytes, and passes &v to 0x0407F9AA).  Field origins, from the builder's
 *    stores [O]:
 *      v[0]  = out (r5)                     v[1]  = mask bit7 (master/output on)
 *      v[2]  = mask bit4                    v[3]  = mask bit5
 *      v[4]  = f(mask bit0)   layer mode    v[5]  = mask bit1   layer mode
 *      v[6]  = mask bit2      layer mode    v[7]  = mask bit3 ? table : 0   UI-plane mode
 *      v[8]  = f(mask bit0)   (1 on out!=0) v[9]  = 0 always
 *      v[10] = 2 always
 *    and the fan-out inside 0x0407F9AA [O]:
 *      {out,0,v[1],v[2],v[3],0,v[10]} -> 0x040659AC
 *      {out,0,v[4],v[5],v[6]}         -> 0x040661B8   (three overlay layers)
 *      {out,0,v[7]}                   -> 0x040664F8   (UI plane mode)
 *      {out,0,v[8],v[9]}              -> 0x04066622
 *    The sub-appliers patch RAM shadow words (no calls inside them) [O]:
 *      block(out) = 0x05EE5DE4 + out*0x400
 *        +0x04c  layer A mode word   bits 0,0x10 = enable; 0x20,0x40,0x80 = attribute
 *        +0x0ac  layer B mode word
 *        +0x10c  layer C mode word
 *        +0x190  UI-plane mode word  bits 0,0x100 = enable; 0x200,0x400,0x800 = attribute
 *        +0x1cc  bit0 (v[8])         +0x20c  bit0 (v[9])
 *      mode 0 in the layer word clears all five bits => layer off.  That is why
 *      v[4]=v[5]=v[6]=0 is "overlay layers off", and why v[7] must not be 0.
 * ------------------------------------------------------------------------- */
#define PP_V_IDX_OUT     0u
#define PP_V_IDX_UI      7u
#define PP_V_IDX_L0      4u
#define PP_V_IDX_L1      5u
#define PP_V_IDX_L2      6u
#define PP_V_LEN         0x2Cu
#define PP_BLOCK_BASE    0x05EE5DE4u
#define PP_BLOCK_STRIDE  0x400u
#define PP_BLK_L0        0x04Cu
#define PP_BLK_L1        0x0ACu
#define PP_BLK_L2        0x10Cu
#define PP_BLK_UI        0x190u
#define PP_UI_MODE_TAB   0x05EC4144u    /* u32 per output: the firmware's own UI mode  */

/* ---------------------------------------------------------------------------
 * 5. the surface record (same source NOVAHOLD validated on the real camera:
 *    SCR_LCD 0x07F98248 + 0x2C -> &record; live log rec=0x07F98198).
 *      +0x04 EGLSurface  +0x08 w  +0x0a h  +0x0c stride  +0x0e idx  +0x10 bufA  +0x14 bufB
 * ------------------------------------------------------------------------- */
#define PP_SCR_LCD       0x07F98248u
#define PP_REC_OFF       0x2Cu
#define PP_REC_SURF      0x04u
#define PP_REC_W         0x08u
#define PP_REC_H         0x0Au
#define PP_REC_STRIDE    0x0Cu
#define PP_REC_IDX       0x0Eu
#define PP_REC_A         0x10u
#define PP_REC_B         0x14u
#define PP_MEAS_W        1280u          /* live: w=1280 h=720 stride=5120                */
#define PP_MEAS_H        720u
#define PP_MEAS_STRIDE   5120u

/* ---------------------------------------------------------------------------
 * 6. install / arm verdicts (0 = success, everything else = nothing was written)
 * ------------------------------------------------------------------------- */
enum {
    PP_OK = 0,
    PP_REF_ARM_FRONT,      /* arm(): front is not one of the two measured buffers      */
    PP_REF_ARM_REC,        /* latch(): record failed its shape checks                 */
    PP_REF_VIS_SITE,       /* applier entry / continuation not the analysed bytes     */
    PP_REF_SRC_SITE,       /* setter entry / continuation not the analysed bytes      */
    PP_REF_BUILDER,        /* 0x0406C368 no longer bls the applier entry             */
    PP_REF_STUB_ADDR,      /* blob is assembled for 0x03E9F0C8 only                  */
    PP_REF_STUB_SLOT,      /* the 56 B we borrow are neither 0xFF nor our own stubs   */
    PP_REF_BLOB,           /* the stub blob is not the shape the offsets claim        */
    PP_REF_ENC,            /* B.W encode/decode self-check failed                     */
    PP_REF_READBACK,       /* a write did not read back                               */
    PP_REF_SITE_TAKEN      /* the site is already patched by someone else             */
};

/* ---------------------------------------------------------------------------
 * 7. state (flat u32 array: the unicorn test reads it by index, no struct padding)
 * ------------------------------------------------------------------------- */
enum {
    PP_MAGIC, PP_ARMED, PP_TARGET, PP_FLAGS, PP_WHY,
    PP_VIS_CALLS, PP_VIS_FORCED, PP_VIS_UI_FORCED, PP_VIS_UI_SKIPPED, PP_VIS_BAD,
    PP_SRC_CALLS, PP_PIN_HITS, PP_PIN_SAME, PP_PIN_FOREIGN, PP_PIN_BAD,
    PP_INSTALLED, PP_CLEANED, PP_STUB_LEN_BLOB, PP_PIN_OTHER_OUT, PP_N
};
#define PP_MAGIC_V         0x4E495050u  /* 'PPIN' */
#define PP_FLAG_VIS_ON     1u           /* force the overlay layers off at the applier    */
/* The frozen frame is an LCD (output 0) record.  Output 1 is the second display output
 * (SCR_TV, the plane table's 0x05F8D9A0 slot family); pinning IT to the LCD's buffer would
 * show the wrong image there, so pinning out==1 is opt-in, not the default. */
#define PP_FLAG_PIN_OUT1   2u

extern volatile u32 pp_st[PP_N];

/* the hook the stubs call (which: 0 = applier record, 1 = setter descriptor) */
u32  planepin_hook(u32 p, u32 which);
/* arm/disarm.  arm() only accepts a measured front buffer; disarmed => total pass-through */
u32  planepin_arm(u32 front, u32 flags);
void planepin_disarm(void);
/* read-only convenience: read the record and arm on its front buffer */
u32  planepin_latch(void);
/* patch the two entries (idempotent; 0 = both patched, otherwise nothing is left patched) */
u32  planepin_install(void);
/* restore both entries and wipe the stubs back to 0xFF */
void planepin_uninstall(void);
const volatile u32 *planepin_state(void);
