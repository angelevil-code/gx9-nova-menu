/* test_navv21_stub.c -- TEST ONLY: the card, as four words of RAM plus the two plat calls.
 *
 * Not part of any payload.  test_navv21_cfg.py maps a small "card" in unicorn memory and runs the
 * REAL lut_cfg.c and the REAL port/gx9/navlib/nav_store.c against it, so the two modules' shared
 * file a:\NOVAUI.CFG is judged by the bytes that end up on the "card", not by what either module
 * claims it did.
 *
 * CARD LAYOUT (all little endian, in the test's memory):
 *   0x30080000 u32  length, or 0xFFFFFFFF = no file
 *   0x30080004 u32  fault injection (see FAULT_*)
 *   0x30080008 u32  write-call counter
 *   0x30080010 ..   up to 4096 content bytes
 */
typedef unsigned int u32;
typedef unsigned char u8;

#define CARD_LEN   (*(volatile u32 *)0x30080000u)
#define CARD_FAULT (*(volatile u32 *)0x30080004u)
#define CARD_WRITES (*(volatile u32 *)0x30080008u)
#define CARD_DATA  ((volatile u8 *)0x30080010u)
#define CARD_MAX   4096u

#define FAULT_NONE        0u
#define FAULT_WRITE_SHORT 1u   /* p_file_write claims nothing: short/failed write            */
#define FAULT_WRITE_LOSS  2u   /* p_file_write "succeeds" but stores nothing (read-back case) */
#define FAULT_READ_ERROR  3u   /* p_file_read returns -3                                     */
#define FAULT_OPEN_ERROR  4u   /* p_file_read returns a generic open error (-2 is "no file") */

int p_file_read(const char *path, void *dst, u32 max)
{
    u32 i, n;
    (void)path;
    if (CARD_FAULT == FAULT_READ_ERROR) return -3;
    if (CARD_FAULT == FAULT_OPEN_ERROR) return -1;
    n = CARD_LEN;
    if (n == 0xFFFFFFFFu) return -2;                 /* no such file, exactly like plat_gx9.c */
    if (n > max) n = max;
    for (i = 0; i < n; i++) ((u8 *)dst)[i] = CARD_DATA[i];
    return (int)n;
}

int p_file_write(const char *path, const void *src, u32 len)
{
    u32 i;
    (void)path;
    CARD_WRITES++;
    if (CARD_FAULT == FAULT_WRITE_SHORT) return -3;
    if (len > CARD_MAX) return -3;
    if (CARD_FAULT == FAULT_WRITE_LOSS) { CARD_LEN = len; return (int)len; }  /* lies */
    for (i = 0; i < len; i++) CARD_DATA[i] = ((const u8 *)src)[i];
    CARD_LEN = len;
    return (int)len;
}

int p_file_remove(const char *path) { (void)path; CARD_LEN = 0xFFFFFFFFu; return 0; }

/* the sequential stream API nav_store.c reads with (plat.h p_fopen/p_fread/p_fclose) */
static u32 g_pos;
int p_fopen(const char *path)
{
    (void)path;
    if (CARD_FAULT == FAULT_READ_ERROR) return 1;
    if (CARD_LEN == 0xFFFFFFFFu) return 1;
    g_pos = 0;
    return 0;
}
int p_fread(void *dst, u32 len)
{
    u32 n = 0;
    if (CARD_FAULT == FAULT_READ_ERROR) return -3;
    while (n < len && g_pos < CARD_LEN) ((u8 *)dst)[n++] = CARD_DATA[g_pos++];
    return (int)n;
}
void p_fclose(void) { g_pos = 0; }


u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
unsigned short p_peek16(u32 a) { return *(volatile const unsigned short *)a; }
u8 p_peek8(u32 a) { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v) { *(volatile u32 *)a = v; }
void p_poke16(u32 a, unsigned short v) { *(volatile unsigned short *)a = v; }
void p_poke8(u32 a, u8 v) { *(volatile u8 *)a = v; }
