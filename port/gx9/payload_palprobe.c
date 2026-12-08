/* Palette persistence probe: write magenta to all 256 live records, then read
 * the first record back at t=0 / t=2s / t=5s and log the bytes.
 *   - stays magenta  => our copy is right but the renderer reads something else
 *   - reverts        => the firmware re-expands the palette after us (timing) */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN    0x04209A2Du
#define FS_WRITE   0x04209C29u
#define FS_CLOSE   0x04209BDDu
#define OS_SLEEP   0x041B2F35u

#define LIVE_BASE   0x06291CECu
#define LIVE_STRUCT 0x062924ECu

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }
static void x_sleep(u32 ms)
{ ((void (*)(u32))OS_SLEEP)(ms); }

static u32 hex2(char *p, u8 v)
{
    static const char hx[] = "0123456789abcdef";
    p[0] = hx[v >> 4]; p[1] = hx[v & 0xF];
    return 2;
}
static u32 line_rec(char *p, const char *tag, u32 taglen, volatile u8 *rec)
{
    u32 n = 0;
    for (u32 i = 0; i < taglen; i++) p[n++] = tag[i];
    for (u32 i = 0; i < 8; i++) n += hex2(p + n, rec[i]);
    p[n++] = '\n';
    return n;
}

int entry(u32 status)
{
    (void)status;
    fs_file f;
    if (x_open(&f, "a:\\GX9PAL.LOG", 1, 1) != 0) return 0;

    char line[64];
    volatile u8 *rec1 = (volatile u8 *)(LIVE_BASE + 8u);

    u32 n = line_rec(line, "BEFORE ", 7, rec1);
    x_write(&f, line, n);

    if (*(volatile u32 *)(LIVE_STRUCT + 0x10u) != LIVE_BASE) {
        const char *r = "REFUSE obj\n";
        n = 0; for (u32 i = 0; i < 11; i++) line[n++] = r[i];
        x_write(&f, line, n);
        x_close(&f);
        return 0;
    }

    for (u32 i = 0; i < 256u; i++) {
        volatile u8 *rec = (volatile u8 *)(LIVE_BASE + i * 8u);
        rec[0] = 0; rec[1] = 0; rec[2] = 0; rec[3] = 0;
        rec[4] = 0x3F; rec[5] = 0xFF; rec[6] = 0x00; rec[7] = 0xFF;
    }

    n = line_rec(line, "T0     ", 7, rec1); x_write(&f, line, n);
    x_sleep(2000);
    n = line_rec(line, "T2000  ", 7, rec1); x_write(&f, line, n);
    x_sleep(3000);
    n = line_rec(line, "T5000  ", 7, rec1); x_write(&f, line, n);

    x_close(&f);
    return 0;
}
