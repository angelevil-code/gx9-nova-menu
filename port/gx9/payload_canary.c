/* T0 canary: does the flashed loader run a card payload when the card is
 * inserted while the camera is already powered on?  The payload does one
 * observable thing: create a:\\GX9TRIG.TXT.  Boot with NO card, insert the card
 * while running, then check the card for this file. */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;
#define FS_OPEN   0x04209A2Du
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu
static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f) { return ((int (*)(fs_file*))FS_CLOSE)(f); }
int entry(u32 status)
{
    (void)status;
    fs_file f;
    if (x_open(&f, "A:\\GX9TRIG.TXT", 1, 1) != 0) return 0;
    const char *m = "T0 CANARY: payload ran\n";
    u32 n = 0; char line[40];
    while (m[n]) { line[n] = m[n]; n++; }
    x_write(&f, line, n);
    x_close(&f);
    return 0;
}
