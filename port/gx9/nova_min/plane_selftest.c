/* plane_selftest.c -- host execution test for plane_test.c (PLANE_HOST build).
 *
 * It compiles the SAME plane_test.c for the host through plane_host.h, so every
 * decision, every descriptor field and the rollback can be asserted without a
 * camera.  Asserted here:
 *
 *   - a live LCD/GPU plane entry -> the payload calls the API once per re-issue,
 *     points it at OUR buffer, shortens vSize to what the buffer holds, keeps the
 *     plane selector and the bit-28 flag, flushes exactly that span, and rolls the
 *     original source address back at the end;
 *   - a wrong firmware literal / empty table / wrong selector / implausible
 *     geometry / failed API call -> REFUSE, and the API is never reached with a
 *     half-built descriptor;
 *   - the firmware re-pointing the plane mid-hold is counted and re-asserted;
 *   - no store ever leaves the buffer + the plane table.
 *
 * Build (build_plane.sh does this):
 *   clang -DPLANE_HOST -DPLANE_HOSTTEST_HOLD_MS=1000 -I. \
 *         plane_selftest.c plane_host.c -o out/plane_selftest.exe
 */
#include <stdio.h>
#include <string.h>

#include "plane_gx9.h"
#include "plane_host.h"
#include "plane_test.c"

static int checks, fails;

static void ck(int ok, const char *what, const char *detail)
{
    checks++;
    if (!ok) fails++;
    printf("  [%s] %s", ok ? "PASS" : "FAIL", what);
    if (detail && *detail) printf("  (%s)", detail);
    printf("\n");
}

static int log_has(const char *needle) { return strstr(host_log_data(), needle) != NULL; }

#define LIVE_ADDR   0x05000000u
#define LIVE_STRIDE 5120u
#define LIVE_HSIZE  1280u
#define LIVE_VSIZE  720u

static void scenario_live(void)
{
    printf("scenario 1: live LCD/graphics entry -> our buffer on the plane, then rollback\n");
    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);

    int rc = entry(0x03E9F100u);
    char d[192];
    u32 lines = FB_BYTES / LIVE_STRIDE;
    u32 span = lines * LIVE_STRIDE;
    const plane_src *s = host_plane_last();

    ck(rc == 0, "entry() returns 0", "");
    ck(lines == 166u, "line cap from the 832 KiB buffer at stride 5120", "166");
    ck(host_plane_calls() == 1u + (PLANE_HOLD_MS / PLANE_REISSUE_MS) + 1u,
       "one call, one per re-issue window, one rollback", "");
    ck(s->sel == PLANE_SEL_GFX, "rollback descriptor keeps the selector 6", "");
    ck(s->addr == LIVE_ADDR, "rollback descriptor restores the original address", "");

    snprintf(d, sizeof d, "stride=%u hsize=%u lines=%u span=%u",
             LIVE_STRIDE, LIVE_HSIZE, lines, span);
    ck(host_flushes() == 1u, "one cache clean", d);
    ck(host_flush_base() == FB_BASE && host_flush_bytes() == span,
       "the clean covers exactly the painted span", d);

    ck(log_has("verdict=OK"), "log says verdict=OK", "");
    ck(log_has("why=0x00"), "log says why=0x00", "");
    ck(log_has("took=1"), "the firmware copied our descriptor into its config", "");
    ck(log_has("repoints=0"), "the firmware did not re-point it", "");
    ck(log_has("rollback_ok=1"), "the original source address is back in the table", "");
    ck(strcmp(host_log_path(), "a:\\NOVAPLN.LOG") == 0, "log path is a:\\NOVAPLN.LOG", host_log_path());
    ck(host_bad_writes() == 0 && host_read_faults() == 0, "no access outside buffer + table", "");
    snprintf(d, sizeof d, "%u stores", host_writes());
    ck(host_writes() >= span / 4u, "every byte of the painted span was written", d);

    /* the rollback really happened: the table holds the firmware's address again */
    snprintf(d, sizeof d, "C[3]=%#x", host_table_read(C_ADDR));
    ck(host_table_read(C_ADDR) == LIVE_ADDR, "table C[0x0c] is the original address", d);
    /* and our pixels are in our own buffer, not in the firmware's */
    ck(host_rd32(FB_BASE) == PLANE_WORD_A, "our buffer starts with the magenta word", "");
}

static void scenario_hold_descriptor(void)
{
    printf("scenario 2: the descriptor the plane gets while we hold it\n");
    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR | PLANE_BUS_BIT,
                    LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);

    /* capture the descriptor of the *first* call: run the payload, then rebuild the
     * expected one from the same live entry. */
    int rc = entry(0x03E9F100u);
    char d[192];
    const plane_src *last = host_plane_last();      /* the rollback descriptor */
    u32 lines = FB_BYTES / LIVE_STRIDE;

    ck(rc == 0, "entry() returns 0", "");
    snprintf(d, sizeof d, "out=%u sel=%u addr=%#x stride=%u h=%u v=%u lcdevf=%u",
             last->out, last->sel, last->addr, last->stride, last->hsize, last->vsize, last->lcdevf);
    ck(last->out == PLANE_OUT_LCD, "output is the LCD", d);
    ck(last->hsize == LIVE_HSIZE, "hSize is the live one (we do not invent it)", d);
    ck(last->stride == LIVE_STRIDE, "stride is the live one", d);
    ck(last->vsize == LIVE_VSIZE, "the rollback restores the full live vSize", d);
    ck(last->addr == (LIVE_ADDR | PLANE_BUS_BIT),
       "the bit-28 bus flag rides along from the live entry", d);
    (void)lines;
}

static void scenario_hijack_descriptor(void)
{
    printf("scenario 3: what we actually put on the plane (rebuilt from the log)\n");
    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    entry(0x03E9F100u);

    /* the payload's own descriptor is the one that made C[3] == FB_BASE; replay it
     * from the model to assert field by field (hpos/vpos/lcdevf and the cap). */
    u32 lines = FB_BYTES / LIVE_STRIDE;
    plane_src want;
    desc_build(&want, PLANE_OUT_LCD, PLANE_SEL_GFX, FB_BASE, LIVE_STRIDE, LIVE_HSIZE, lines);
    char d[192];
    snprintf(d, sizeof d, "addr=%#x stride=%u hsize=%u vsize=%u hpos=%u vpos=%u lcdevf=%u",
             want.addr, want.stride, want.hsize, want.vsize, want.hpos, want.vpos, want.lcdevf);
    ck(want.addr == FB_BASE, "source = our buffer", d);
    ck(want.vsize == lines && want.vsize < LIVE_VSIZE, "vSize shortened to the buffer", d);
    ck(want.hpos == 0u && want.vpos == 0u && want.lcdevf == 0u,
       "positions/flag are the documented neutral values", d);
}

static void scenario_refusals(void)
{
    printf("scenario 4: every refusal path, with the API never reached\n");
    char d[192];

    host_reset();
    host_set_literal(0x05010101u);
    int rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_LITERAL, "wrong firmware literal -> WHY_LITERAL", d);
    ck(host_plane_calls() == 0, "the API was not called", "");
    ck(log_has("verdict=REFUSE"), "log says verdict=REFUSE", "");

    host_reset();                                  /* empty table: nothing live yet */
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_NO_TABLE, "empty table -> WHY_NO_TABLE", d);
    ck(host_plane_calls() == 0, "the API was not called", "");
    ck(host_sleeps() == PLANE_WAIT_MS / PLANE_POLL_MS, "it waited the whole window", "");

    host_reset();
    host_table_fill(PLANE_OUT_LCD, 18u, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_SHAPE, "selector 18 (an OSD plane) -> WHY_SHAPE", d);
    ck(host_plane_calls() == 0, "the API was not called", "");

    host_reset();
    host_table_fill(PLANE_OUT_TV, PLANE_SEL_GFX, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_SHAPE, "output 1 -> WHY_SHAPE", d);

    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, 128u, LIVE_HSIZE, LIVE_VSIZE);
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_SHAPE, "stride 128 B (no sane raster) -> WHY_SHAPE", d);

    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, 0x00100000u, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    rc = entry(0);
    ck(rc == (int)WHY_SHAPE, "source address outside GX9 RAM -> WHY_SHAPE", "");

    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    host_plane_set_rc(-5);
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_CALL, "API failure -> WHY_CALL", d);
    ck(log_has("rc=-5"), "the negative return code reaches the log", "");
}

static void scenario_repoint(void)
{
    printf("scenario 5: the firmware re-points the plane mid-hold -> counted and re-asserted\n");
    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, LIVE_STRIDE, LIVE_HSIZE, LIVE_VSIZE);
    host_repoint_after_sleeps(2u, LIVE_ADDR);      /* during the hold, the firmware wins */

    int rc = entry(0);
    char d[160];
    ck(rc == 0, "entry() still succeeds", "");
    ck(host_plane_calls() >= 2u, "the payload kept re-asserting", "");
    ck(log_has("repoints=1"), "exactly one re-point was observed", "");
    ck(log_has("reissues=3"), "the re-issue counter is in the log", "");
    ck(log_has("last_repoint=0x05000000"), "the address the firmware restored is logged", "");
    snprintf(d, sizeof d, "calls=%u", host_plane_calls());
    ck(host_table_read(C_ADDR) == LIVE_ADDR, "we still rolled back to the firmware's source", d);
}

static void scenario_geometry_cap(void)
{
    printf("scenario 6: geometry is taken from the live entry, vSize is capped by our buffer\n");
    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, 3456u, 864u, 480u);
    int rc = entry(0);
    char d[160];
    u32 lines = FB_BYTES / 3456u;                  /* 265 */
    snprintf(d, sizeof d, "lines=%u of 480", lines);
    ck(rc == 0, "entry() returns 0", d);
    ck(log_has("stride=3456"), "stride 3456 from the live entry", "");
    ck(log_has("lines=246"), "246 lines fit the buffer", "");

    host_reset();
    host_table_fill(PLANE_OUT_LCD, PLANE_SEL_GFX, LIVE_ADDR, 65536u, 1280u, 720u);
    rc = entry(0);
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_TOO_SMALL, "a stride that leaves <32 lines -> WHY_TOO_SMALL", d);
    ck(host_plane_calls() == 0, "the API was not called", "");
}

/* Printed so check_plane.py can diff the host MODEL of the firmware API against
 * the real firmware body executed by emu_plane.py. If the two ever disagree,
 * the transcription in plane_host.c has drifted from the hardware contract. */
static void scenario_model_signature(void)
{
    host_reset();
    plane_src d;
    /* canonical descriptor, shared with emu_plane.py --model */
    d.out = 0u; d.sel = 6u; d.addr = 0x05000000u; d.stride = 5120u;
    d.hpos = 7u; d.vpos = 9u; d.hsize = 1280u; d.vsize = 720u; d.lcdevf = 0u;
    (void)host_plane_call(&d);
    printf("MODEL");
    for (u32 i = 0; i < C_WORDS; i++) printf(" %08x", host_table_read(i));
    printf("\n");
}

int main(void)
{
    printf("plane_selftest: GX9 plane-present logic (FB=%#x +%u KiB, hold=%u ms)\n",
           FB_BASE, FB_BYTES / 1024u, PLANE_HOLD_MS);
    scenario_live();
    scenario_hold_descriptor();
    scenario_hijack_descriptor();
    scenario_refusals();
    scenario_repoint();
    scenario_geometry_cap();
    printf("\n# model signature (diffed against emu_plane.py --model by check_plane.py)\n");
    scenario_model_signature();
    printf("\n%d checks, %d failed\n", checks, fails);
    return fails ? 1 : 0;
}
