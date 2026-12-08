/* Write the YCbCr CLUT shadow blocks that the display engine consumes.
 *
 * Chain (reports/palette-consumer.md, verified 256/256 against a live dump):
 *   source 0x0467B88C --expand once at UI-task start--> live 0x06291CEC
 *   --> FUN_0407f7f8 (RGB->YCbCr) --> 7 shadow blocks at 0x05EE39E4 + n*0x400
 *   --> doorbell *(u32*)(0x05EBEFDC + 0x10 + 4n) = 1   (consumed, then cleared)
 * The init runs once, which is why writing the live table later had no effect.
 * Here we write the shadow blocks directly and ring the two doorbells that the
 * firmware actually uses (plane 0 and plane 1, fmt 0).
 *
 * word = (A6<<24) | (Y<<16) | (Cr<<8) | Cb      A6 = ((A+3)>>2) & 0xFF
 * magenta 0xFF00FF -> 0x40696A54 (precomputed and checked in the same formula)
 */
typedef unsigned int u32; typedef unsigned char u8;
typedef struct { u8 raw[0x20]; } fs_file;

#define FS_OPEN   0x04209A2Du
#define FS_WRITE  0x04209C29u
#define FS_CLOSE  0x04209BDDu

#define SHADOW   0x05EE39E4u
#define STRIDE   0x400u
#define DOORBELL 0x05EBEFDCu
#define MAGENTA  0x40696A54u

static int x_open(fs_file *f, const char *p, int m, int a)
{ return ((int (*)(fs_file*, const char*, int, int))FS_OPEN)(f, p, m, a); }
static int x_write(fs_file *f, const void *b, u32 n)
{ return ((int (*)(fs_file*, const void*, u32))FS_WRITE)(f, b, n); }
static int x_close(fs_file *f)
{ return ((int (*)(fs_file*))FS_CLOSE)(f); }

static void emit(const char *s, u32 v)
{
    fs_file f;
    if (x_open(&f, "a:\\GX9CLUT2.LOG", 1, 1) != 0) return;
    char line[40]; u32 n = 0;
    while (s[n]) { line[n] = s[n]; n++; }
    const char hx[] = "0123456789abcdef";
    line[n++] = ' ';
    for (u32 i = 8; i-- > 0; ) { line[n + i] = hx[v & 0xF]; v >>= 4; }
    n += 8; line[n++] = '\n';
    x_write(&f, line, n);
    x_close(&f);
}

int entry(u32 status)
{
    (void)status;
    emit("START doorbell_before", *(volatile u32 *)(DOORBELL + 0x10u));

    for (u32 plane = 0; plane < 2; plane++) {
        u32 blk = SHADOW + plane * 3u * STRIDE;      /* firmware filled blocks 0 and 3 */
        for (u32 i = 0; i < 256u; i++)
            *(volatile u32 *)(blk + i * 4u) = MAGENTA;
        emit("WROTE block", blk);
    }

    *(volatile u32 *)(DOORBELL + 0x10u) = 1u;        /* ring plane 0 */
    *(volatile u32 *)(DOORBELL + 0x1Cu) = 1u;        /* ring plane 1 (0x10 + 4*3) */
    emit("RANG doorbell_after", *(volatile u32 *)(DOORBELL + 0x10u));
    return 0;
}
