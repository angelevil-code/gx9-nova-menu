/* GX9 RAM dump payload -- loaded from a:\GX9LDR.BIN by the flashed loader.
 * Writes the plan's RAM blocks to a:\\GX9RAM.BIN  (header + per-block header + data).
 * Entry is at file offset 8 (the loader calls base+8 with r0 = loader_status). */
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

struct blk { u32 addr; u32 len; };
static const struct blk PLAN[] = {
    { 0x03ea2400u, 0x00000400u },  /* +0 */
    { 0x03eaf000u, 0x00003c00u },  /* +1024 */
    { 0x03eb5800u, 0x00000400u },  /* +16384 */
    { 0x05eb0000u, 0x00050000u },  /* +17408 */
    { 0x0612b000u, 0x00000400u },  /* +345088 */
    { 0x06137c00u, 0x00000800u },  /* +346112 */
    { 0x0613b000u, 0x00001400u },  /* +348160 */
    { 0x061fdc00u, 0x00012c00u },  /* +353280 */
    { 0x06219000u, 0x00000400u },  /* +430080 */
    { 0x0621a000u, 0x00000400u },  /* +431104 */
    { 0x06293c00u, 0x00000400u },  /* +432128 */
    { 0x0634fc00u, 0x00002000u },  /* +433152 */
    { 0x06352c00u, 0x00000400u },  /* +441344 */
};
#define NBLK (sizeof(PLAN)/sizeof(PLAN[0]))
#define CHUNK 8192u

static u32 crc32(const u8 *p, u32 n)
{
    u32 c = 0xFFFFFFFFu;
    for (u32 i = 0; i < n; i++) {
        c ^= p[i];
        for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
    }
    return ~c;
}

int entry(u32 status)
{
    (void)status;
    fs_file f;
    if (x_open(&f, "a:\\GX9RAM.BIN", 1, 1) != 0) return 0;

    u8 hdr[16];
    hdr[0]='G'; hdr[1]='X'; hdr[2]='R'; hdr[3]='M';
    hdr[4]=1;
    *(u32*)(hdr+8) = (u32)NBLK;
    *(u32*)(hdr+12) = 0;
    x_write(&f, hdr, 16);

    for (u32 i = 0; i < NBLK; i++) {
        u32 bh[2]; bh[0] = PLAN[i].addr; bh[1] = PLAN[i].len;
        x_write(&f, bh, 8);
        u32 done = 0;
        while (done < PLAN[i].len) {
            u32 n = PLAN[i].len - done;
            if (n > CHUNK) n = CHUNK;
            int w = x_write(&f, (const void*)(PLAN[i].addr + done), n);
            if (w <= 0) break;
            done += (u32)w;
        }
    }
    x_close(&f);
    return 0;
}

unsigned int payload_crc_placeholder;
