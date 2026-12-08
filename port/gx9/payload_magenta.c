/* GX9 palette test: turn the WHOLE live OSD palette magenta.
 * Deliberately drastic so the effect is unmistakable without a "before" photo:
 * every one of the 256 live records becomes {0,0,0,0, 0x3F, 0xFF, 0x00, 0xFF}
 * (alpha6=0x3F, R=0xFF, G=0x00, B=0xFF).  RAM only; a power cycle restores it.
 *
 * Guards: the palette object at 0x062924EC must still point at 0x06291CEC before
 * anything is written.  If not, nothing is written and the log says REFUSE. */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN   0x04209A2Du
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu

#define LIVE_BASE   0x06291CECu
#define LIVE_STRUCT 0x062924ECu
#define STRIDE      8u
#define COUNT       256u

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }

static u32 put_hex(char *p, u32 v, int digits)
{
    static const char hx[] = "0123456789abcdef";
    for (int i = digits - 1; i >= 0; i--) { p[i] = hx[v & 0xF]; v >>= 4; }
    return (u32)digits;
}

int entry(u32 status)
{
    (void)status;
    fs_file f;
    if (x_open(&f, "a:\\GX9MAG.LOG", 1, 1) != 0) return 0;

    char line[64];
    u32 n = 0;
    char *p = line;
    const char *tag = "GX9 MAGENTA v1\n";
    for (u32 i = 0; i < 18; i++) line[n++] = tag[i];

    u32 obj = *(volatile u32 *)(LIVE_STRUCT + 0x10u);
    for (u32 i = 0; i < 6; i++) { p[i] = "OBJ "[i]; }
    n = 6; n += put_hex(line + 6, obj, 8); line[n++] = '\n';

    if (obj != LIVE_BASE) {
        const char *r = "REFUSE obj\n";
        for (u32 i = 0; i < 11; i++) line[n++] = r[i];
        x_write(&f, line, n);
    } else {
        for (u32 i = 0; i < COUNT; i++) {
            volatile u8 *rec = (volatile u8 *)(LIVE_BASE + i * STRIDE);
            rec[0] = 0; rec[1] = 0; rec[2] = 0; rec[3] = 0;
            rec[4] = 0x3F; rec[5] = 0xFF; rec[6] = 0x00; rec[7] = 0xFF;
        }
        const char *ok = "OK 256 recs\n";
        for (u32 i = 0; i < 11; i++) line[n++] = ok[i];
        x_write(&f, line, n);
    }
    x_close(&f);
    return 0;
}
