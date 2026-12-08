/* osdplane.c -- GX9: keep the camera's interactive OSD planes A/B/C off while our
 * payload owns the frozen frame, and put them back on the way out.
 *
 * Evidence: reports/osd-plane-off.md (all instruction addresses are runtime = container
 * + 0x3E00000; program segment base 0x03E80000, postboot1 base 0x047F0000).
 *
 * What this does NOT do:
 *   - it never touches v[7] (the UI plane).  On this SoC the UI plane is the plane
 *     that scans out our buffer (display block +0x120 = 0x19DB0800 = OSD1 = F,
 *     measured in out/ramdump/A1-liveview.BIN).  v[7]=0 blanks us together with the
 *     camera OSD -- that is the "black ourselves out" risk.
 *   - it does not write the display shadow block directly (no cache races, and the
 *     firmware's own leaf does the write anyway).
 *   - it does not touch flash, 0x70 commands or 0x40000000.
 *
 * Integration contract (the lead decides how to wire it):
 *   op_plat_peek8/32, op_plat_poke32, op_plat_code_patch, op_plat_sync
 *   op_stub  -- the 28-byte near trampoline from osdplane_stub.S, linked at
 *               0x03E9F0C8 (inside the loader-hook padding).  install() refuses to
 *               patch anything if it is not exactly there.
 *
 * Freestanding: no libc, no memset/memcpy, no 64-bit division.
 */

#include <stdint.h>
#include <stddef.h>

/* ---- firmware facts (bytes verified against out/gx9_dec/03_program.bin) ---- */
#define OP_APPLIER      0x0407F9AAu   /* push {r4,lr}; sub sp,#0x138; mov r4,r0 */
#define OP_CONT         0x0407F9AEu   /* mov r4,r0  (the 5th byte after the 4 displaced) */
#define OP_LOCK_ACQ     0x0406C278u   /* spinlock 0x13 acquire (cpsid i + ldrex/strex) */
#define OP_LOCK_REL     0x0406C6D6u   /* spinlock 0x13 release */
#define OP_UI_MODE      0x05EC4144u   /* u32 per output: firmware's own UI-plane mode (1..3) */
#define OP_STUB_ADDR    0x03E9F0C8u   /* .stubv in osdplane_stub.ld */
#define OP_STUB_LIT_OFF 0x18u         /* the one literal word inside the stub */

#define OP_MAGIC        0x4F534450u   /* "OSDP" */

/* ---- platform (map these to the payload's existing helpers) ---- */
extern uint8_t  op_plat_peek8(uint32_t addr);
extern uint32_t op_plat_peek32(uint32_t addr);
extern void     op_plat_poke32(uint32_t addr, uint32_t val);
extern void     op_plat_code_patch(uint32_t addr, const uint8_t *bytes, uint32_t len);
extern void     op_plat_sync(void);   /* dcache clean + icache invalidate + dsb/isb */

/* ---- near trampoline (osdplane_stub.S) ---- */
extern void op_stub(void);

/* ---- hook body, called by the stub with r0 = v[0..10] on the caller's stack ---- */
void op_vis_filter(uint32_t *v);

typedef void (*op_lock_fn)(uint32_t id, uint32_t *ctx);
typedef int  (*op_apply_fn)(uint32_t *v);

/* ---- state ---- */
static struct {
    uint32_t magic;
    uint32_t calls;        /* hook entries (armed only) */
    uint32_t forced;       /* records where A/B/C really had to be cleared */
    uint32_t rejected;     /* bad pointer / unknown output */
    uint8_t  installed;
    uint8_t  armed;
    uint8_t  have[2];      /* saved_v[] valid per output */
    uint32_t saved_v[2][11];   /* the firmware's own record, for replay on exit */
} g;

/* ---- Thumb-2 B.W encoder (link = 0), same bit layout as the firmware's own BL ---- */
static int op_encode_bw(uint32_t at, uint32_t to, uint8_t out[4])
{
    int32_t off = (int32_t)((to & ~1u) - (at + 4u));
    uint32_t o, s, i1, i2;
    uint16_t h1, h2;
    if (off < -0x1000000 || off > 0xFFFFFE) return -1;      /* B.W range is +-16 MiB */
    o  = (uint32_t)off;
    s  = (o >> 24) & 1u;
    i1 = (o >> 23) & 1u;
    i2 = (o >> 22) & 1u;
    h1 = (uint16_t)(0xF000u | (s << 10) | ((o >> 12) & 0x3FFu));
    h2 = (uint16_t)(0x9000u | (((~i1 ^ s) & 1u) << 13) | (((~i2 ^ s) & 1u) << 11) | ((o >> 1) & 0x7FFu));
    out[0] = (uint8_t)h1; out[1] = (uint8_t)(h1 >> 8);
    out[2] = (uint8_t)h2; out[3] = (uint8_t)(h2 >> 8);
    return 0;
}

static int op_bytes_eq(uint32_t addr, const uint8_t *b, uint32_t n)
{
    uint32_t i;
    for (i = 0; i < n; i++) if (op_plat_peek8(addr + i) != b[i]) return 0;
    return 1;
}

int op_install(void)
{
    static const uint8_t want[4] = { 0x10, 0xB5, 0xCE, 0xB0 };  /* push {r4,lr}; sub sp,#0x138 */
    uint8_t patch[4];
    uint32_t i;

    if (g.installed) return 1;
    /* the stub must be linked exactly where the linker script says, or install refuses */
    if ((uint32_t)(void (*)(void))op_stub != OP_STUB_ADDR) return -1;
    /* displaced instructions must still be the firmware's, and the continuation too */
    if (!op_bytes_eq(OP_APPLIER, want, 4)) return -2;
    if (op_plat_peek8(OP_CONT) != 0x04 || op_plat_peek8(OP_CONT + 1) != 0x46) return -3;
    /* the stub literal must be untouched (0 = not installed by anyone) */
    if (op_plat_peek32(OP_STUB_ADDR + OP_STUB_LIT_OFF) != 0u) return -4;
    if (op_encode_bw(OP_APPLIER, (uint32_t)(void (*)(void))op_stub, patch) != 0) return -5;

    op_plat_poke32(OP_STUB_ADDR + OP_STUB_LIT_OFF, ((uint32_t)(void (*)(uint32_t *))op_vis_filter) | 1u);
    op_plat_sync();
    op_plat_code_patch(OP_APPLIER, patch, 4);                   /* B.W op_stub */
    for (i = 0; i < 4; i++) if (op_plat_peek8(OP_APPLIER + i) != patch[i]) {
        /* readback failed: put everything back, do not leave a half-installed hook */
        op_plat_code_patch(OP_APPLIER, (const uint8_t *)want, 4);
        op_plat_poke32(OP_STUB_ADDR + OP_STUB_LIT_OFF, 0u);
        op_plat_sync();
        return -6;
    }

    g.magic = OP_MAGIC;
    g.installed = 1;
    g.armed = 0;
    g.calls = g.forced = g.rejected = 0;
    g.have[0] = g.have[1] = 0;
    return 0;
}

void op_arm(void)
{
    if (g.installed) g.armed = 1;
}

/* Stop filtering.  replay != 0: push the last firmware record through the applier once
 * (under lock 13) so A/B/C come back immediately instead of waiting for the next
 * visibility change.  replay == 0 is the strictly safer "let the firmware fix it". */
void op_disarm(int replay)
{
    uint32_t out;
    g.armed = 0;
    if (!replay || !g.installed) return;
    for (out = 0; out < 2u; out++) {
        uint32_t tmp[11];
        uint32_t ctx = 0;
        uint32_t i;
        if (!g.have[out]) continue;
        for (i = 0; i < 11u; i++) tmp[i] = g.saved_v[out][i];
        ((op_lock_fn)OP_LOCK_ACQ)(0x13u, &ctx);
        ((op_apply_fn)OP_APPLIER)(tmp);       /* entry is our stub: pass-through when disarmed */
        ((op_lock_fn)OP_LOCK_REL)(0x13u, &ctx);
        g.have[out] = 0;
    }
}

void op_uninstall(void)
{
    static const uint8_t orig[4] = { 0x10, 0xB5, 0xCE, 0xB0 };
    uint8_t patch[4];
    if (!g.installed) return;
    if (op_encode_bw(OP_APPLIER, (uint32_t)(void (*)(void))op_stub, patch) == 0 &&
        op_bytes_eq(OP_APPLIER, patch, 4)) {
        op_plat_code_patch(OP_APPLIER, orig, 4);                /* only undo our own patch */
    }
    g.armed = 0;
    g.installed = 0;
    g.have[0] = g.have[1] = 0;
}

/* ---- the filter itself ---------------------------------------------------
 * Runs with lock 0x13 held and IRQs off, on the display/builder task.  Keep it short,
 * never block, never call into the firmware.
 * v = { out, master, PIC1, PIC2, A, B, C, UI-mode, ui-out1, x, type } (11 x u32)
 * Only v[4..6] are touched.  v[7] is left exactly as the firmware built it.
 */
void op_vis_filter(uint32_t *v)
{
    uint32_t out, i;
    if (g.magic != OP_MAGIC || !g.installed || !g.armed) return;
    if (v == 0 || ((uintptr_t)v & 3u)) { g.rejected++; return; }
    out = v[0];
    if (out > 1u) { g.rejected++; return; }       /* HDMI/EVF extra outputs: leave alone */
    if (v[1] == 0u) return;                        /* output being blanked: nothing to hide */
    g.calls++;
    for (i = 0; i < 11u; i++) g.saved_v[out][i] = v[i];
    g.have[out] = 1;
    if (v[4] | v[5] | v[6]) {
        v[4] = 0; v[5] = 0; v[6] = 0;              /* planes A/B/C: off (same as upstream NOVA) */
        g.forced++;
    }
}

/* ---- introspection for the payload log ---- */
uint32_t op_installed(void) { return g.installed; }
uint32_t op_armed(void)     { return g.armed; }
uint32_t op_calls(void)     { return g.calls; }
uint32_t op_forced(void)    { return g.forced; }
uint32_t op_rejected(void)  { return g.rejected; }
uint32_t op_saved_modes(uint32_t out)
{
    if (out > 1u || !g.have[out]) return 0xFFFFFFFFu;
    return (g.saved_v[out][4] & 0xFFu) | ((g.saved_v[out][5] & 0xFFu) << 8) |
           ((g.saved_v[out][6] & 0xFFu) << 16);
}
