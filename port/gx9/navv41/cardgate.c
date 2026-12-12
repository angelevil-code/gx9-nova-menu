/* cardgate.c -- navv17: the read-only SAFE gate (see cardgate.h).
 *
 * This file deliberately contains NO writer and NO persistent state.  The only filesystem call is
 * p_file_read(); the only verdict is "present / absent".  A power cut during any other card write
 * (NOVAHOLD.LOG, NOVAUI.CFG) cannot change this verdict, because neither file is this one.
 */
#include "cardgate.h"

u32 card_file_present(const char *path)
{
    u8 one = 0u;
    int n = p_file_read(path, &one, 1u);
    /* -2 = fs_open failed: no such file.  Everything else (a byte, 0 bytes, -3 = the file exists
     * but the read failed) counts as PRESENT.  Losing a human's stop file to one transient read
     * error would be fail-open, which is the wrong direction for a stop. */
    return (n == -2) ? 0u : 1u;
}
