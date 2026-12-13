/* ui_i18n.c -- the two i18n entry points gfx.c calls, for an English-only payload.
 *
 * gfx.c:161-226 calls tr() on every string and i18n_glyph() for code points the built-in fonts do
 * not hold.  Upstream i18n.c implements both, but it also includes feat.h/natmenu.h and needs the
 * card file a:\NOVALANG.BIN plus cfg/lang and the camera language byte -- none of which this
 * payload has or needs.
 *
 * The behaviour here is exactly i18n.c's with no NOVALANG.BIN loaded:
 *   i18n.c:41  `const char *tr(const char *en) { if (!nents || !en || !*en) return en; ... }`
 *              with nents == 0 -> the English string comes back unchanged.
 *   i18n.c:57  `const glyph *i18n_glyph(...) { ... for (...) { const pack_t *p = &packs[i]; if (!p->n) continue; ... } return 0; }`
 *              with every pack n == 0 -> 0, so gfx.c draws the '?' fallback for non-ASCII letters.
 * Both are English/Latin-1 in this page, so nothing falls back in practice.
 */
#include "i18n.h"

const char *tr(const char *en) { return en; }

const glyph *i18n_glyph(const font *f, unsigned cp, const u8 **blob)
{
    (void)f; (void)cp; (void)blob;
    return 0;
}
