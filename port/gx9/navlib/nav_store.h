/* nav_store.h -- the four persistent NOVA UI settings of the GX9 payload, kept on the card.
 *
 * WHY THIS FILE EXISTS
 *   On the GX9 the NOVA menu already draws (Chinese, full screen) and the selection already moves
 *   (real hardware).  The next step is to CHANGE a value and still have it after a power cycle.
 *   A menu value therefore needs one place that owns three facts: its range, how to read it back
 *   from a:\NOVAUI.CFG, and how to write it back WITHOUT destroying the keys that file already
 *   carries -- `LANG=zh` (read by port/gx9/nova_ui/i18n_pack.c) lives in the same file, and
 *   p_file_write() truncates (PAYLOAD-RULES rule 8), so a naive save would silently delete it.
 *
 * WHAT THIS IS NOT
 *   - not a menu: no drawing, no keys, no repaint, no timing.  It owns no UI code at all.
 *   - not a loader: it never decides WHEN the card may be written.  The caller decides (menu close,
 *     idle, "no key for N seconds", ...) with the same rules the rest of the payload uses.
 *   - not the owner of LANG / NOVALANG.BIN: another module's key, preserved byte for byte.
 *
 * ITEMS (the index order is the file order and the menu order)
 *   0 LANG_IDX    0..19  default 0    index into the 20 UI languages
 *   1 MENU_STYLE  0..1   default 0
 *   2 S9_GUIDE    0..1   default 1
 *   3 ACCENT      0..3   default 0
 *
 * FILE FORMAT  a:\NOVAUI.CFG  (8.3), the format the existing CFG already uses:
 *   one KEY=VALUE per line, '#' starts a comment, unknown keys and comments are kept verbatim,
 *   ASCII case-insensitive key names, values are decimal.  Our four keys are added/replaced; every
 *   other byte of the file survives a save.
 *
 * LIFECYCLE (all five calls are O(file size) worst case, bounded, non-blocking)
 *     nav_store_load();                       once, early; before it the defaults are already in effect
 *     v = nav_store_get(i);                   any time
 *     nav_store_set(i, v);                    on a key press -- memory only, dirty goes to 1
 *     if (nav_store_dirty()) nav_store_save();   when the caller decides the card may be written
 *
 * FAIL-CLOSED CONTRACT (never crashes the payload, never loses another module's key)
 *   no file / unreadable / larger than 1 KiB / damaged line / value out of range
 *       -> that item keeps its DEFAULT; load() never returns an error and never throws data away.
 *   nav_store_save() fails (-1) on a write error, on a read-back mismatch, or when the rewritten
 *       file would not fit in the 1 KiB buffer.  A failed save writes nothing, leaves the in-memory
 *       values untouched and leaves dirty at 1 -- the caller may retry later, unchanged.
 *   nav_store_set() ignores an out-of-range index or value instead of clamping: the table in
 *       nav_store.c owns the range, so a menu that wraps with nav_store_max() below cannot drift.
 *
 * WHAT THE CALLER MUST KNOW
 *   - call load() once before the first get(); get() before load() returns the defaults.
 *   - not reentrant: the two 1 KiB buffers are static (deliberate: a save must not eat the payload's
 *     stack budget).  Call it from one task only -- the NOVA UI/menu task, like the rest of the menu.
 *   - save() reads the whole file, rewrites it and reads it back.  Keep other modules from writing
 *     a:\NOVAUI.CFG between load() and save(); nothing in this build does.
 *   - the file must stay <= 1 KiB.  If it does not, load() falls back to defaults and save() refuses
 *     (-1) rather than truncating a file it could not hold: an unreadable file is not ours to cut.
 */
#pragma once

/* ---- item indices, the card path, and the one-line summary of the range table ---- */
#define NAV_STORE_N       4u
#define NAV_STORE_LANG    0u   /* LANG_IDX    0..19  default 0 */
#define NAV_STORE_STYLE   1u   /* MENU_STYLE  0..1   default 0 */
#define NAV_STORE_GUIDE   2u   /* S9_GUIDE    0..1   default 1 */
#define NAV_STORE_ACCENT  3u   /* ACCENT      0..3   default 0 */
#define NAV_STORE_PATH    "a:\\NOVAUI.CFG"   /* 8.3 -- never a long name (PAYLOAD-RULES 6) */

/* 4 个设置项：0 语言(0..19) 1 菜单样式(0..1) 2 S9辅助线(0..1) 3 强调色(0..3) */
void nav_store_load(void);                     /* 从卡上读，缺省安全 */
unsigned nav_store_get(unsigned idx);          /* 当前值 */
void nav_store_set(unsigned idx, unsigned v);  /* 改值（内存） */
int  nav_store_dirty(void);                    /* 有未保存改动 */
int  nav_store_save(void);                     /* 返回 0 成功；失败不改内存 */

/* ---- evidence for the on-card log / the bench, same idea as i18n_stats[6]:
 * ---- {loads, load_failures, saves, save_failures, bytes_written} ---- */
extern volatile unsigned nav_store_stats[5];

/* ---- convenience for the menu rows (NOT part of the file-format contract): a row that wraps
 * ---- "next" with nav_store_max(i) can never hand set() a value it would ignore. ---- */
static inline unsigned nav_store_max(unsigned idx)
{
    if (idx == NAV_STORE_LANG)  return 19u;
    if (idx == NAV_STORE_STYLE) return 1u;
    if (idx == NAV_STORE_GUIDE) return 1u;
    if (idx == NAV_STORE_ACCENT) return 3u;
    return 0u;
}
static inline unsigned nav_store_def(unsigned idx)
{
    if (idx == NAV_STORE_GUIDE) return 1u;
    return 0u;
}
