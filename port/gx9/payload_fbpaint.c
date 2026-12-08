/* Paint the GX9 scanout buffers directly (NOVA's own method: write the memory
 * the display is reading, then clean the cache -- no flip API exists).
 *
 * Addresses (reports/surface-hunt.md + reports/osd-publish.md, three independent
 * derivations, incl. the firmware's own front_of at 0x047F40E0):
 *   SCR_LCD 0x07F98248 -> +0x2c -> surface record 0x07F98198
 *     +0x08 w=0x0500(1280) +0x0a h=0x02D0(720) +0x0c stride=0x1400(5120)
 *     +0x0e front index=1  +0x10 bufA 0x19DB0800  +0x14 bufB 0x19A2C800
 *   physical (mask 0x10000000) -> A 0x09DB0800, B 0x09A2C800
 * The firmware repaints every frame, so we repaint for 15 s: the screen will
 * flicker between the stock UI and our band, which is the success signal.
 * RAM only; power cycle restores everything. */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN    0x04209A2Du
#define FS_WRITE   0x04209C29u
#define FS_CLOSE   0x04209BDDu
#define OS_SLEEP   0x041B2F35u
#define DCACHE     0x0432688Cu   /* ARM mode: even on purpose */

#define BUF_A      0x09DB0800u
#define BUF_B      0x09A2C800u
#define STRIDE     5120u
#define ROWS       120u
#define FRAME      (STRIDE * 720u)
#define MAGENTA    0xFF00FFFFu   /* 0xRRGGBBAA */
#define WHITE      0xFFFFFFFFu

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }
static void x_sleep(u32 ms) { ((void (*)(u32))OS_SLEEP)(ms); }
static void x_dcache(u32 addr, u32 len) { ((void (*)(u32,u32))DCACHE)(addr, len); }

static void paint(u32 base)
{
    for (u32 row = 0; row < ROWS; row++) {
        volatile u32 *p = (volatile u32 *)(base + row * STRIDE);
        for (u32 x = 0; x < 1280u; x++)
            p[x] = ((x >> 5) + (row >> 5)) & 1u ? MAGENTA : WHITE;
    }
}

int entry(u32 status)
{
    (void)status;
    fs_file f;
    if (x_open(&f, "A:\\GX9PAINT.LOG", 1, 1) == 0) {
        const char *m = "PAINT start A=09DB0800 B=09A2C800\n";
        u32 n = 0; char line[64];
        while (m[n]) { line[n] = m[n]; n++; }
        x_write(&f, line, n);
        x_close(&f);                       /* one truncate-write, then stay closed */
    }
    for (u32 i = 0; i < 300u; i++) {       /* ~15 s at 50 ms */
        paint(BUF_A);
        paint(BUF_B);
        x_dcache(BUF_A, FRAME);
        x_dcache(BUF_B, FRAME);
        x_sleep(50);
    }
    return 0;
}
