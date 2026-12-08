/* romdesc-test.c -- host verification of the rom_desc patch (GX9 Photo Style descriptor table).
 *
 * src/pstyle.c carries the GX9 0x3b x 0x18 descriptor table as a static array so the restore path
 * never has to read the firmware image.  The table must therefore be *exactly* the firmware's own
 * bytes: 0x3b rows of {index, A, B, C, D, ev} at 0x044CB6B4 in out/gx9_dec/03_program.bin
 * (link base 0x03e80000, so the file offset is 0x0064B6B4).
 *
 * gen-host-probes.py copies the initializer verbatim out of pstyle.c; this probe re-reads the
 * plaintext (read-only) and compares all 59 x 24 bytes.  It also asserts the row count and that the
 * index column is 0..58, and proves the comparison is not vacuous by flipping one byte.
 *
 * usage: romdesc-test [out/gx9_dec dir] [--gate-selftest]     exit 0 = every check passed.
 */
#include "hostprobe.h"
#include "romdesc_gen.h"

#define PROG_BASE 0x03e80000u

int main(int argc, char **argv)
{
    int gate = gate_requested(argc, argv);
    const char *dir = "out/gx9_dec";
    for (int i = 1; i < argc; i++) if (argv[i][0] != '-') dir = argv[i];

    printf("romdesc-test: the GX9 0x3b x 0x18 descriptor table at %#010x (src/pstyle.c vs the plaintext)\n", (unsigned)PS_DESC_TABLE);
    printf("    table: %d rows x 6 words = %d words\n", (int)PS_DESC_ROWS, (int)PS_DESC_ROWS * 6);
    printf("    plaintext: %s/03_program.bin (read-only)\n", dir);

    check(PS_DESC_ROWS == 0x3b, "PS_DESC_ROWS == 0x3b (%d)", (int)PS_DESC_ROWS);
    check(PS_DESC_TABLE == 0x044cb6b4u, "PS_DESC_TABLE == %#010x", (unsigned)PS_DESC_TABLE);
    check((int)(sizeof(rom_desc) / sizeof(rom_desc[0])) == (int)PS_DESC_ROWS * 6,
          "the initializer has exactly %d words (got %d)", (int)PS_DESC_ROWS * 6, (int)(sizeof(rom_desc) / sizeof(rom_desc[0])));

    unsigned int off = PS_DESC_TABLE - PROG_BASE;
    check(off == 0x0064b6b4u, "file offset = %#010x (link base %#x)", off, PROG_BASE);

    char path[512];
    snprintf(path, sizeof path, "%s/03_program.bin", dir);
    size_t len = 0;
    unsigned char *img = read_file(path, &len);
    check(img != 0 && len == 0x970000u, "read %s (%u B)", path, (unsigned)len);
    if (img) {
        check(off + (unsigned)sizeof(rom_desc) <= len, "the %u table bytes are inside the section", (unsigned)sizeof(rom_desc));

        /* -- one check per row (24 bytes), plus the whole-table byte comparison -- */
        int rows_ok = 0, idx_ok = 0;
        for (int row = 0; row < (int)PS_DESC_ROWS; row++) {
            const unsigned char *p = img + off + 0x18 * row;
            int ok = 1;
            for (int k = 0; k < 6; k++) if (rd32le(p + 4 * k) != rom_desc[row * 6 + k]) ok = 0;
            if ((unsigned int)rom_desc[row * 6] == (unsigned int)row) idx_ok++;
            if (ok) rows_ok++;
            else printf("    row %2d: table { %08x %08x %08x %08x %08x %08x } != image { %08x %08x %08x %08x %08x %08x }\n",
                        row, rom_desc[row * 6], rom_desc[row * 6 + 1], rom_desc[row * 6 + 2], rom_desc[row * 6 + 3], rom_desc[row * 6 + 4], rom_desc[row * 6 + 5],
                        rd32le(p), rd32le(p + 4), rd32le(p + 8), rd32le(p + 12), rd32le(p + 16), rd32le(p + 20));
        }
        check(rows_ok == (int)PS_DESC_ROWS, "all %d rows match the image word for word (%d/%d)", (int)PS_DESC_ROWS, rows_ok, (int)PS_DESC_ROWS);
        check(idx_ok == (int)PS_DESC_ROWS, "the index column is 0..58 in every row (%d/%d)", idx_ok, (int)PS_DESC_ROWS);

        /* the byte-level statement: 59*24 bytes, nothing more and nothing less */
        {
            unsigned char flat[0x3b * 0x18];
            for (int i = 0; i < (int)(sizeof flat / 4); i++) {
                unsigned int w = rom_desc[i];
                flat[4 * i] = (unsigned char)w;
                flat[4 * i + 1] = (unsigned char)(w >> 8);
                flat[4 * i + 2] = (unsigned char)(w >> 16);
                flat[4 * i + 3] = (unsigned char)(w >> 24);
            }
            check(!memcmp(flat, img + off, sizeof flat), "rom_desc[%d][6] is byte-identical to 03_program.bin[%#x..+%#x]",
                  (int)PS_DESC_ROWS, off, (unsigned)sizeof flat);

            /* mutation: one flipped image byte must break the comparison (and the row check) */
            unsigned char save = img[off + 0x18 * 3 + 5];
            img[off + 0x18 * 3 + 5] ^= 0x01;
            int detected = memcmp(flat, img + off, sizeof flat) != 0;
            int row_detected = rd32le(img + off + 0x18 * 3 + 4) != rom_desc[3 * 6 + 1];
            check(detected && row_detected, "mutation: one flipped byte at row 3 is detected by both comparisons");
            img[off + 0x18 * 3 + 5] = save;
            check(!memcmp(flat, img + off, sizeof flat), "mutation restored: the table matches again");
        }
        free(img);
    }

    summary("romdesc-test");
    return gate_finish(gate);
}
