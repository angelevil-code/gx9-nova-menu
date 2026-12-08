/* GX9 memory-map probe: walk upward from 0x07000000 and report which pages are
 * readable.  Each probe is LOGGED BEFORE the read and the log is flushed (close
 * then reopen), so if a read faults and the camera reboots, the last line on the
 * card is exactly the address that killed it.
 *
 * Only reads.  Log: a:\\GX9MAP.LOG */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN   0x04209A2Du
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }

static const char hx[] = "0123456789abcdef";
static u32 hex(char *p, u32 v, u32 digits)
{ for (u32 i = digits; i-- > 0; ) { p[i] = hx[v & 0xF]; v >>= 4; } return digits; }
static u32 txt(char *p, const char *s)
{ u32 n = 0; while (s[n]) { p[n] = s[n]; n++; } return n; }

/* append one line with a flush (close+reopen so it lands even if we die next) */
static void emit(const char *tag, u32 addr, u32 have, u32 val)
{
    fs_file f;
    if (x_open(&f, "a:\\GX9MAP.LOG", 1, 1) != 0) return;
    char line[48]; u32 n = 0;
    n += txt(line, tag); line[n++] = ' ';
    n += hex(line + n, addr, 8);
    if (have) { line[n++] = ' '; n += hex(line + n, val, 8); }
    line[n++] = '\n';
    x_write(&f, line, n);
    x_close(&f);
}

int entry(u32 status)
{
    (void)status;
    emit("PROBE START", 0x06400000u, 0, 0);
    for (u32 a = 0x06400000u; a < 0x0A000000u; a += 0x00100000u) {
        emit("TRY", a, 0, 0);                       /* flushed before the read */
        u32 v = *(volatile u32 *)a;                 /* may fault -> reboot      */
        emit("OK", a, 1, v);
    }
    emit("PROBE END", 0x0A000000u, 0, 0);
    return 0;
}
