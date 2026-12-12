/* film_cfg.h -- navv39: persist the selected look in a:\NOVAUI.CFG.
 *
 * WHY THIS MODULE EXISTS
 *   The film grid's SET applies a look and must survive a power cycle, exactly like nav_store's four
 *   settings (a:\NOVAUI.CFG) and lut_cfg's strength rung (the same file, LUTSTR).  This module owns
 *   ONE more key in that file:
 *
 *       LUTSEL=n       n = 0..11, the applied look's index (the grid highlights it on the next open)
 *       LUTSTR=4       the rung this module's apply always uses (100%: a film card shows the look
 *                      itself, not a mix of it and identity)
 *
 *   It is a separate module for the reason lut_cfg is separate from nav_store: each writes only its
 *   own keys and copies every other byte of the file -- the file also carries LANG=zh (read by the
 *   language pack), LANG_IDX/MENU_STYLE/S9_GUIDE/ACCENT (nav_store) and comments.  A save that wrote
 *   only our lines would delete them, because p_file_write() TRUNCATES (PAYLOAD-RULES rule 8).
 *
 * FILE FORMAT (identical to nav_store.c / lut_cfg.c)
 *   one KEY=VALUE per line, '#' comments, ASCII case-insensitive key names, decimal values, unknown
 *   keys and comments kept verbatim.
 *
 * FAIL-CLOSED CONTRACT
 *   - absent key / damaged line / value > 7 / no file -> read returns -1 and the caller keeps the
 *     default (look 0).
 *   - write reads the whole file (<= 1 KiB), substitutes only LOOK and LUTSTR, writes ONCE, reads
 *     back and compares byte for byte.  Any failure (-1) leaves the card as it was.
 *   - not reentrant: three 1 KiB .bss buffers, called from the menu task only.
 */
#ifndef FILM_CFG_H
#define FILM_CFG_H

#include "plat_gx9.h"

#define FILM_CFG_PATH   "a:\\NOVAUI.CFG"
#define FILM_LOOK_KEY   "LUTSEL"
#define FILM_LOOKS      12u         /* look index range 0..11                         */
#define FILM_RUNG       4u          /* LUTSTR written with every apply (4 = 100%)     */
#define FILM_CFG_BUF    1024u

/* 0..7 from the card, or -1 when the file/key/value is missing or unusable (reads only). */
int film_cfg_read_look(void);

/* 0 = the card now holds LOOK=look and LUTSTR=4 and every other byte survived; -1 = nothing written.
 * `look` outside 0..11 is refused (never invents a value the reader would reject). */
int film_cfg_write_look(unsigned look);

/* {loads, load_failures, saves, save_failures} -- for the bench / a future log field. */
extern volatile unsigned film_cfg_stats[4];

#endif /* FILM_CFG_H */
