/* whitelist.c -- navv18: the measured write whitelist for camera pages 0 and 9.
 *
 * The table is DATA, copied from out/sidebar-whitelist/whitelist.json (summary.per_page["0"] and
 * ["9"], cross-checked row by row against the report's tables A/B/C/D/E).  It is deliberately
 * small and explicit: a future row is admitted by re-running build.py, not by editing a heuristic.
 *
 * Source counts: 38 measured write paths = 13 CLEAN-with-restore (whitelist) + 3 SIDEBAR
 * (blacklist) + 22 ABORT (7 page-9 waitbench + 2 unproven 0x0007 + 13 page-0 preview) = 38.
 * WHITELIST_STRICT=1 removes 0x0022 from page 9 -> 12 open rows.
 */
#include "whitelist.h"

/* one entry per row that is NOT simply "preview".  Everything absent is WL_PREVIEW. */
typedef struct {
    u8 page;
    u16 item;
    u8 klass;
} wl_row;

static const wl_row WL[] = {
    /* ---- page 0: the six CLEAN rows with a verified write-back (whitelist.json) ------------- */
    { WL_PAGE0, 0x0016u, WL_OK },   /* Color Space              mirror+0x9C  eep+0x9C  */
    { WL_PAGE0, 0x0029u, WL_OK },   /* i.Resolution             mirror+0xA0  eep+0xA0  */
    { WL_PAGE0, 0x0018u, WL_OK },   /* Red-Eye Removal          mirror+0x7C  eep+0x7C  */
    { WL_PAGE0, 0x0090u, WL_OK },   /* Item 0x0090              mirror+0x1FE eep+0x1FE */
    { WL_PAGE0, 0x0017u, WL_OK },   /* Long Shtr NR             mirror+0x7C bit27     */
    { WL_PAGE0, 0x007Eu, WL_OK },   /* Diffraction Compensation mirror+0x88 bit11     */
    /* ---- page 9: the seven CLEAN rows --------------------------------------------------------- */
    { WL_PAGE9, 0x0029u, WL_OK },   /* i.Resolution                                                    */
    { WL_PAGE9, 0x00A4u, WL_OK },   /* Item 0x00A4              mirror+0x67  eep+0x67  */
    { WL_PAGE9, 0x007Eu, WL_OK },   /* Diffraction Compensation (shared word with page 0)              */
    { WL_PAGE9, 0x0035u, WL_OK },   /* Flkr Decrease            mirror+0x105 eep+0x105 */
    { WL_PAGE9, 0x002Du, WL_OK },   /* Picture Mode             mirror+0x84 bit4       */
    { WL_PAGE9, 0x0022u, WL_OK },   /* Wind Cut                 mirror+0x9E  eep+0x9E  */
    { WL_PAGE9, 0x007Fu, WL_OK },   /* Wind Noise Canceller     mirror+0x1CF eep+0x1CF */
    /* ---- blacklist: measured SIDEBAR, write-back does NOT undo (report section 2/5.3) -------- */
    { WL_PAGE0, 0x000Au, WL_BLACK },/* Metering Mode: clears 0x061381FA/FB/201 (3 B), residual 3 B */
    { WL_PAGE0, 0x001Au, WL_BLACK },/* ISO Limit Set: shadow 0x03EAF066/0x0613B57E -> 0x2B, 4 B  */
    { WL_PAGE9, 0x000Au, WL_BLACK },/* same case body as page 0's 0x000A (3 B, identical bytes)   */
    /* ---- waitbench: page 9's ABORT rows whose value landed but whose tail is unmodelled ----- */
    { WL_PAGE9, 0x0027u, WL_WAIT }, /* Mic Level Disp.  (abort 0x041B4CBC = compiler NEON bzero)  */
    { WL_PAGE9, 0x005Bu, WL_WAIT }, /* Item 0x005B      (closes with the handle stub; a stub is
                                     *                   OUR code, not the firmware's)            */
    { WL_PAGE9, 0x007Bu, WL_WAIT }, /* Snap Movie       (the abort8 A- row)                       */
    { WL_PAGE9, 0x0025u, WL_WAIT }, /* Continuous AF                                              */
    { WL_PAGE9, 0x0019u, WL_WAIT }, /* i.Dynamic                                                  */
    { WL_PAGE9, 0x002Au, WL_WAIT }, /* Ex. Tele Conv.                                             */
    { WL_PAGE9, 0x0006u, WL_WAIT }, /* Digital Zoom                                               */
    /* ---- unproven: 0x0007, both pages (row state=2; writing 1 reads back 4, 2 reads back 5) -- */
    { WL_PAGE0, 0x0007u, WL_UNPROV },
    { WL_PAGE9, 0x0007u, WL_UNPROV },
};

#define WL_N (sizeof WL / sizeof WL[0])

static int wl_strict_on;

void wl_set_strict(int on) { wl_strict_on = on ? 1 : 0; }
int  wl_strict(void) { return wl_strict_on; }

static int wl_find(int page, u16 item)
{
    u32 i;
    for (i = 0u; i < (u32)WL_N; i++) {
        if ((int)WL[i].page == page && WL[i].item == item) return (int)i;
    }
    return -1;
}

int wl_class(int page, u16 item)
{
    int k = wl_find(page, item);
    if (k < 0) return WL_PREVIEW;
    if (WL[k].klass == WL_OK && wl_strict_on && page == (int)WL_PAGE9 && item == 0x0022u)
        return WL_STRICT;
    return (int)WL[k].klass;
}

int wl_open(int page, u16 item) { return (wl_class(page, item) == WL_OK) ? 1 : 0; }

u32 wl_count(int page)
{
    u32 i, n = 0u;
    for (i = 0u; i < (u32)WL_N; i++) {
        if ((int)WL[i].page != page) continue;
        if (WL[i].klass == WL_OK && wl_open(page, WL[i].item)) n++;
    }
    return n;
}

u32 wl_class_count(int klass)
{
    u32 i, n = 0u;
    for (i = 0u; i < (u32)WL_N; i++) if (WL[i].klass == (u8)klass) n++;
    /* WL_OK's EFFECTIVE count is wl_count(page), not this raw table count: under
     * WHITELIST_STRICT=1 the 0x0022 row is still WL_OK in the table but is not open. */
    return n;
}

const char *wl_class_name(int klass)
{
    switch (klass) {
    case WL_OK:      return "whitelisted";
    case WL_BLACK:   return "blacklist";
    case WL_WAIT:    return "waitbench";
    case WL_UNPROV:  return "unproven";
    case WL_STRICT:  return "strict";
    default:         return "preview";
    }
}

/* The help line under the preview card.  Kept short: ui.c wraps at PV_W-28 = 188 px and shows at
 * most 6 lines at F_SM.  New English strings fall back to English on the zh pack, exactly like
 * navv10..navv17's camera-page strings (the pack predates those pages). */
const char *wl_help(int klass)
{
    switch (klass) {
    case WL_BLACK:   return "Not opened: this write changes other settings";
    case WL_WAIT:    return "Waitbench: write not proven yet, not opened";
    case WL_UNPROV:  return "Value encoding unproven: not opened";
    case WL_STRICT:  return "Strict mode: write-back is not byte-identical";
    default:         return "Preview only: this build opens no write here";
    }
}

/* The hint-row toast after SET->confirm on a refused row.  The two messages the milestone asks for
 * are the first two; the other classes get their own honest one. */
const char *wl_toast(int klass)
{
    switch (klass) {
    case WL_BLACK:   return "Changes other settings: not opened";
    case WL_WAIT:    return "Not bench-proven yet: not opened";
    case WL_UNPROV:  return "Value encoding unproven: not opened";
    case WL_STRICT:  return "Strict mode: not opened";
    default:         return "Not opened in this build";
    }
}
