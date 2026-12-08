/* selftest.c -- host-side execution test for min.c (MIN_HOST build).
 *
 * It compiles the SAME min.c for the host through min_host.h.  min_host.c maps
 * exactly the two framebuffers, so the test can assert:
 *   - the validation heuristic refuses blank / mismatched buffers;
 *   - on refusal not a single store lands in the framebuffers;
 *   - on success every store stays inside OSD0/OSD1 (no write faults);
 *   - exactly the top 48 rows x 720 px are painted magenta, the rest is untouched;
 *   - a failed card log is swallowed without affecting the draw.
 *
 * Build (build_min.sh does this):
 *   clang -DMIN_HOST -DOSD0_BASE=0x05000000u -DMIN_HOLD_MS=66u -DMIN_FRAME_MS=33u \
 *         -I. selftest.c min_host.c -o out/min_selftest.exe
 */
#include <stdio.h>
#include <string.h>

#include "osd_gx9.h"
#include "min_host.h"
#include "min.c"

#define EXPECT_FRAMES   ((MIN_HOLD_MS + MIN_FRAME_MS - 1u) / MIN_FRAME_MS)
#define WORDS_PER_BUF   (BOX_BYTES / 4u)
#define EXPECT_WRITES   (EXPECT_FRAMES * 2u * WORDS_PER_BUF)

static int checks, fails;

static void ck(int ok, const char *what, const char *detail)
{
    checks++;
    if (!ok) fails++;
    printf("  [%s] %s", ok ? "PASS" : "FAIL", what);
    if (detail && *detail) printf("  (%s)", detail);
    printf("\n");
}

static u32 ui_word(u32 addr)
{
    u32 idx = (addr - OSD0_BASE) / 4u;
    return (((idx * 37u) & 0x7FFFFFu) << 8) | 0xFFu;
}

static void fill_frames(u32 mode0, u32 mode1)
{
    host_fill_words(OSD0_BASE, OSD_FRAME / 4u, mode0);
    host_fill_words(OSD1_BASE, OSD_FRAME / 4u, mode1);
}

static void scenario_good(void)
{
    printf("scenario 1: pixel-like double buffer -> paint and flush\n");
    host_reset();
    fill_frames(HOST_FILL_UI, HOST_FILL_UI);

    int rc = entry(0x03E9F100u);
    char d[160];

    ck(rc == 0, "entry() returns 0", "");
    snprintf(d, sizeof d, "frames=%u writes=%u", EXPECT_FRAMES, host_writes());
    ck(host_writes() == EXPECT_WRITES, "exactly 2 buffers x 48 rows x 720 px per frame", d);
    ck(host_bad_writes() == 0 && host_read_faults() == 0, "no access outside the two framebuffers", "");
    snprintf(d, sizeof d, "min=%#x max=%#x", host_write_min(), host_write_max());
    ck(host_write_min() == OSD0_BASE, "lowest store is OSD0", d);
    ck(host_write_max() < OSD1_BASE + BOX_SPAN, "highest store stays inside OSD1", d);

    ck(host_rd32(OSD0_BASE) == OSD_WORD_MAGENTA, "OSD0 top-left is magenta", "");
    ck(host_rd32(OSD0_BASE + (BOX_ROWS - 1u) * OSD_STRIDE + (OSD_W - 1u) * 4u) == OSD_WORD_MAGENTA,
       "OSD0 last painted pixel is magenta", "");
    ck(host_rd32(OSD0_BASE + BOX_ROWS * OSD_STRIDE) == ui_word(OSD0_BASE + BOX_ROWS * OSD_STRIDE),
       "row BOX_ROWS is untouched", "");
    ck(host_rd32(OSD0_BASE + OSD_W * 4u) == ui_word(OSD0_BASE + OSD_W * 4u),
       "pixels beyond OSD_W in a painted row are untouched", "");
    ck(host_rd32(OSD1_BASE) == OSD_WORD_MAGENTA, "OSD1 top-left is magenta", "");

    ck(strstr(host_log_data(), "verdict=OK") != NULL, "log says verdict=OK", "");
    ck(strstr(host_log_data(), "why=0x00") != NULL, "log says why=0x00", "");
    ck(strcmp(host_log_path(), "a:\\NOVAMIN.LOG") == 0, "log path is a:\\NOVAMIN.LOG", host_log_path());
}

static void scenario_blank(void)
{
    printf("scenario 2: blank buffers -> refuse, zero OSD bytes written\n");
    host_reset();
    fill_frames(HOST_FILL_ZERO, HOST_FILL_ZERO);

    int rc = entry(0x03E9F100u);
    char d[64];
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_BLANK, "entry() refuses with WHY_BLANK", d);
    ck(host_writes() == 0, "not one framebuffer byte was written", "");
    ck(strstr(host_log_data(), "verdict=REFUSE") != NULL, "log says verdict=REFUSE", "");
    ck(strstr(host_log_data(), "why=0x00000004") != NULL, "log records why=0x04", "");
}

static void scenario_mismatch(void)
{
    printf("scenario 3: OSD1 holds a different picture -> refuse, zero writes\n");
    host_reset();
    fill_frames(HOST_FILL_UI, HOST_FILL_ALT);

    int rc = entry(0x03E9F100u);
    char d[64];
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == (int)WHY_DIFF, "entry() refuses with WHY_DIFF", d);
    ck(host_writes() == 0, "not one framebuffer byte was written", "");
    ck(strstr(host_log_data(), "why=0x00000005") != NULL, "log records why=0x05", "");
}

static void scenario_fs_fail(void)
{
    printf("scenario 4: card log open fails -> draw anyway, error swallowed\n");
    host_reset();
    fill_frames(HOST_FILL_UI, HOST_FILL_UI);
    host_fs_deny(1);

    int rc = entry(0x03E9F100u);
    char d[64];
    snprintf(d, sizeof d, "rc=%d", rc);
    ck(rc == 0, "entry() still succeeds", d);
    ck(host_writes() == EXPECT_WRITES, "the band was still painted", "");
    ck(host_opens() == 1 && host_log_len() == 0, "log open was attempted once and failed quietly", "");
}

int main(void)
{
    printf("NOVA-GX9 min-draw host selftest (OSD0=%#x, OSD1=%#x)\n", OSD0_BASE, OSD1_BASE);
    printf("geometry: %ux%u visible, stride %u, %u px band, %u frames per run\n",
           OSD_W, OSD_H, OSD_STRIDE, BOX_ROWS, EXPECT_FRAMES);
    scenario_good();
    scenario_blank();
    scenario_mismatch();
    scenario_fs_fail();
    printf("\n%d checks, %d failed\n", checks, fails);
    printf(fails ? "SELFTEST FAIL\n" : "SELFTEST PASS\n");
    return fails ? 1 : 0;
}
