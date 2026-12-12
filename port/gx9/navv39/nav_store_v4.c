/* nav_store_v4.c -- navlib/nav_store.c, included verbatim, plus the navv4 adopt/commit layer.
 *
 * The base module is not copied: it is INCLUDED, so there is one implementation of the file format,
 * the range table and the read-back-verified write.  Everything below the marker is the navv4
 * addition; the build's static check pins the include line and the sha256 of the included file.
 * Why the addition is needed (defect B) is in nav_store_v4.h; the short version:
 *   - the page's defaults are (Language=1, ...), the store's are (0,0,1,0);
 *   - v3 kept them apart on a card without NOVAUI.CFG, so the first save wrote LANG_IDX=0;
 *   - navv4 adopts the page values as the baseline (not dirty) and forces exactly one save when an
 *     explicit SET confirm happens on such a card.
 */
#include "../navlib/nav_store.c"

/* ===========================================================================
 * navv4 additions
 * ========================================================================= */

static int g_nofile = 1;        /* 1 until a load found a readable file (also on a read error)   */
static int g_force_save;        /* a commit on a file-less card asked for ONE write               */

void nav_store_load_v4(void)
{
    nav_store_load();
    /* stats[1] counts loads that got nothing usable: no file, a read error, or a file larger than
     * the 1 KiB buffer.  All three mean "the card is not holding values we can cite", i.e. the page
     * must be adopted into the store rather than the other way round. */
    g_nofile = (nav_store_stats[1] != 0u);
    g_force_save = 0;
}

int nav_store_no_file(void)
{
    return g_nofile;
}

void nav_store_adopt(unsigned idx, unsigned v)
{
    ensure();
    if (idx >= NAV_STORE_N) return;
    if (v > (unsigned)k_max[idx]) return;        /* fail-closed: never adopt a value we would reject */
    g_val[idx] = (unsigned char)v;
    g_saved[idx] = (unsigned char)v;             /* baseline: adopting is NOT a change */
}

void nav_store_commit(unsigned idx, unsigned v)
{
    ensure();
    if (idx >= NAV_STORE_N) return;
    if (v > (unsigned)k_max[idx]) return;
    if (g_nofile) {
        /* The card has nothing to cite, so even "the value did not move" must still be written:
         * that is the only way the next open can show the same value the operator saw. */
        g_val[idx] = (unsigned char)v;
        g_force_save = 1;
        return;
    }
    g_val[idx] = (unsigned char)v;               /* dirty is (g_val != g_saved), as in the base */
}

int nav_store_pending(void)
{
    ensure();
    return g_force_save || nav_store_dirty();
}

int nav_store_save_v4(void)
{
    int r = nav_store_save();
    if (r == 0) {
        g_nofile = 0;                            /* the file exists now: later commits compare to it */
        g_force_save = 0;
    }
    return r;
}
