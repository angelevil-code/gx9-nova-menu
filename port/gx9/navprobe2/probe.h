/* probe.h -- every address and size navprobe2 touches, and why (one place, so the static checker
 * can assert the image really contains exactly these and no display-path constant).
 *
 * v2 (2026-12-09) adds three things to the v1 read-only probe:
 *   * the write-order fix for the My Menu row: sub -> state/type -> id, each step its own aligned
 *     32-bit store followed by a dcache_clean of the 32-byte line, then dsb sy + one more clean;
 *   * a delayed re-check 500 ms after the write (dly_tsk, never a busy wait) that re-reads the 8
 *     bytes and rewrites at most twice if the camera's MenuRefreshStates put state or id back;
 *   * the persistence check (sections PRE_* / MRS_* / P15_* below): four code sites are read BEFORE
 *     any install action and classified 0 = ORIG / 1 = one of our patch words / 2 = other, because
 *     upstream NOVA's unhook.h says the power switch does not clear RAM.
 *
 * Provenance of every number is in reports/property-channel-2026-12-09.md (C2/C3/C4), in the
 * menu-model work handed over 2026-12-09 (page registry, page tables, the My Menu empty-slot area)
 * and in reports/gx9-memory-map.md.  The value table's rows were re-read from
 * out/ramdump/GX9RAM.BIN (the 0x05EB0000 320 KiB hardware dump) while this payload was written.
 *
 * READ-ONLY BY DEFAULT.  The only camera-memory stores in this image are the 8 bytes of the
 * optional My Menu experiment (INJECT=1, default 0); probe_plat.c exposes exactly ONE store
 * helper (probe_store32), and check_navprobe2.py asserts the image contains exactly one `str`
 * site that can reach a camera address and that it is called from the two row helpers only.  With
 * INJECT=0 that code is not even entered (the first statement of inject_apply() returns, and its
 * only call site is guarded by cfg.inject), and test_navprobe2_unicorn.py proves zero writes to the
 * camera window.
 */
#pragma once

/* --------------------------------------------------------------------------- card contract */
/* 8.3 names, same card and same log name as novahold/navv5: the operator's card does not change,
 * only the BIN.  The CFG falls back to HOOKDRAW.CFG exactly like every other payload here. */
#define PROBE_LOG_PATH  "a:\\NOVAHOLD.LOG"
#define PROBE_CFG_PATH  "a:\\NOVAHOLD.CFG"
#define PROBE_CFG_ALT   "a:\\HOOKDRAW.CFG"

/* --------------------------------------------------------------------------- dump regions
 * The runtime menu block is a whole-block memcpy of the ROM template at 0x0472E69C (167,292 B =
 * 0x28D7C) into 0x05EB0000 -- the boot record {src=0x0472E69C, dst=0x05EB0000, len=0x28D7C} of
 * 0x03E80100's record 0.  That is why the template offset of a region is simply
 * (region_addr - 0x05EB0000): every region below is a slice of that one copy. */
#define TPL_ADDR        0x0472E69Cu     /* the template inside the loaded program segment      */
#define TPL_BASE_ADDR   0x05EB0000u     /* where the block lives in RAM (offset 0 of the copy) */
#define MENU_BLOCK_LEN  0x00028D7Cu     /* 167,292 B: the length the boot record copies        */
#define MENU_BLOCK_END  (TPL_BASE_ADDR + MENU_BLOCK_LEN)

#define MNU_ADDR        0x05EB0000u     /* block head + page 0's row table (+0x800)            */
#define MNU_LEN         0x00001000u
#define PGT_ADDR        0x05EB2000u     /* page 9's row table (its rows point into 0x05EB1F80) */
#define PGT_LEN         0x00000400u
#define VTB_ADDR        0x05EB23C0u     /* image-quality value table: 22 x {u16 id,u16 flags,u32 ptr} */
#define VTB_LEN         0x00000200u
#define SUB_ADDR        0x05EB1F80u     /* the sub-table the +0x2000 rows' sub pointers name    */
#define SUB_LEN         0x00000100u
/* the four windows the menu-model handover asks for (2026-12-09), all inside the block copy */
#define REGA_ADDR       0x05EB0530u     /* page registry A, 11 pages                            */
#define REGA_LEN        0x00000080u
#define REGB_ADDR       0x05EB0590u     /* page registry B, 8 pages                             */
#define REGB_LEN        0x00000060u
#define PT0E_ADDR       0x05EB08E0u     /* page 0's table as the model names it (32 rows)       */
#define PT0E_LEN        0x00000200u
#define MYM_ADDR        0x05EB9660u     /* page 0x15: 23 all-zero slots + {0xF7,4,1,0} + 0xFFFF  */
#define MYM_LEN         0x00000100u
#define MIR_ADDR        0x06137C90u     /* C4: settings-mirror base twin (GX80 0x01F5D0C8)      */
#define MIR_LEN         0x00000040u

/* the 0x400-byte page table inside MNU and the page table at +0x2000, as (ram, template offset) */
#define PG0_ADDR        0x05EB0800u
#define PG0_TPL_OFF     0x00000800u
#define PG1_TPL_OFF     0x00002000u

/* --------------------------------------------------------------------------- G_BLOCK scan
 * GX80's menu-global block is {u8 page @+0, u16 item @+2, u16 value @+4, u8 level @+0xa,
 * u32 table @+0xc, 0x28 bytes saved/restored} (repo/developer/src/natmenu.c:13).  The GX9 twin's
 * address is the ONE unknown left by the static work, so the probe scans for that shape:
 *   u16 @+0 == 0        the page byte is 0 (and its padding byte is 0 too -- the strict reading of
 *                       "page == 0", which is what keeps the hit list short: the loose u8 rule
 *                       finds 1392 hits inside the 320 KiB menu dump alone, this one finds 4)
 *   u16 @+2 <  0x200    item id
 *   u8  @+0xa <= 3      level (0 nothing / 1 list / 2 value list / 3 ...)
 *   u32 @+0xc in 0x05EB0000..0x05EC0000  (the "table points to 0x05EBxxxx" reading: on GX80 the
 *                       same field is page_table(pidx), i.e. a ROW ADDRESS inside the page-table
 *                       area at the very start of the block, so for page 0 it must be 0x05EB08xx.
 *                       A wider 0x05EB0000..0x05F00000 window was measured offline and rejected:
 *                       the block's own rows then match 1390+ times and the hit list stops being
 *                       a candidate list.  The wide reading is still COUNTED (wide= in the log)
 *                       so a negative result can be interpreted.)
 * The `value` at +4 is recorded but NOT bounded: it is an index into the row's value list on
 * GX80, but that mapping is exactly what this flight is meant to confirm, so the filter must not
 * presuppose it. */
#define GB_PAGE         0x00u
#define GB_ITEM         0x02u
#define GB_VALUE        0x04u
#define GB_LEVEL        0x0Au
#define GB_TABLE        0x0Cu
#define GB_SAVE         0x28u           /* the 0x28 bytes natmenu saves/restores                 */
#define GB_ITEM_MAX     0x200u

#define SCAN_LO_DEF     0x05E00000u     /* the range this flight is asked to cover               */
#define SCAN_HI_DEF     0x06400000u
#define SCAN_STEP       4u
#define MENU_LO         MNU_ADDR                    /* 0x05EB0000                                */
#define MENU_HI         (MNU_ADDR + 0x00050000u)    /* 0x05F00000: covers the whole 0x28D7C block */
#define PROBE_TBL_HI    0x05EC0000u     /* "table -> 0x05EBxxxx": the candidate rule's window      */
/* Priority segment: the GX80 analogue of G_BLOCK sits 0x2CB8 above its settings-mirror base
 * (0x01F5FD80 - 0x01F5D0C8).  Applying the same delta to the GX9 mirror candidate gives
 * 0x0613A948, i.e. inside 0x06130000..0x06140000, which is also where a hardware dump
 * (out/ramdump/GX9RAM.BIN, blocks 0x0613B000 and 0x061FDC00) shows live structures.  That window
 * is therefore scanned FIRST so that its hits, if any, are inside the 16 recorded ones. */
#define PRI_LO          0x06130000u
#define PRI_HI          0x06140000u

/* --------------------------------------------------------------------------- the My Menu experiment
 * Page 0x15 (0x05EB9660) holds 23 all-zero rows {u16 id, u8 state, u8 type, u32 sub}, one
 * {id=0xF7, state=4, type=1, sub=0} row and the 0xFFFF terminator; NM_MY_MAX in the upstream model
 * (natmenu.h:120) is 23.  The row-state updater 0x0413CACE refuses rows whose state is 0, so the
 * firmware never touches the empty slots by itself.  INJECT=1 (default 0) writes ONE row --
 * id 0x19 = i.Dynamic, state 4 (enabled), type 1, sub = the Dynamic value table the page-0 row 9
 * already carries (0x05EB0928+4) -- and REVERT=1 (default 1) puts the 8 original bytes back before
 * the payload returns.  The sub is COPIED, never invented: a made-up pointer would be a crash. */
#define INJ_LEN         0x00000008u
#define INJ_SUB_ROW     0x05EB0928u     /* page 0 table row 9 (0x05EB08E0 + 9*8)                */
#define INJ_SUB_OFF     0x00000004u     /* the row's {u32 sub}                                  */
#define INJ_ID          0x0019u         /* i.Dynamic in the upstream native-menu model          */
#define INJ_STATE       0x04u           /* NM_ST_ENABLED                                        */
#define INJ_TYPE        0x01u
#define INJ_CODE_PRE    0x41u           /* refused: the slot's first 8 bytes are not all zero    */
#define INJ_CODE_SUB    0x42u           /* refused: the copied sub is not inside the menu block  */
#define INJ_CODE_OWN    0x43u           /* refused: we already own/modified these 8 bytes        */
#define INJ_CODE_WR     0x44u           /* the write did not read back                            */
#define INJ_CODE_RB     0x45u           /* revert refused: the 8 bytes are not ours any more      */
#define INJ_CODE_PREV   0x47u           /* refused: a persistence site is not clean (see PRE_*)   */
#define INJ_STATE_OFF   0x00000002u     /* row state byte: MenuRefreshStates rewrites THIS byte   */
#define INJ_RECHECK_MS  500u            /* the delayed re-check after a write: dly_tsk, not a spin */
#define INJ_RETRY_MAX   2u              /* "rewrite at most 2 times" if state/id were changed      */
#define INJ_LINE_LEN    32u             /* the D-cache line the menu row lives in                 */
#define INJ_WSEQ_N      9u              /* 3 stores per write, at most 1 + INJ_RETRY_MAX writes   */

/* --------------------------------------------------------------------------- v2: did a patch survive?
 * WHY: upstream NOVA's unhook.h says the power switch does not clear RAM, so a patch our earlier
 * payload installed may still be there after a "cold" boot.  That would invalidate the project's
 * "power-off restores everything" assumption, which is why these reads happen BEFORE any install
 * action (they are also read when DUMPMENU=0: 16 bytes, not a dump).
 *
 * The four sites, their ORIGINAL 4 bytes and the words our own payloads write there.  Every ORIG
 * value below was read from the local image (out/gx9_dec/03_program.bin for the three program
 * addresses, out/gx9_dec/05_postboot1.bin for the funnel; the funnel value is also FUNNEL_ORIG in
 * port/gx9/novahold/sites.h).  reports/navprobe2-2026-12-09.md 2 carries the byte-level evidence. */
#define PRE_N           4u
#define PRE_FUNNEL      0x0480A442u     /* the swap funnel (postboot1) -- read-only here          */
#define PRE_PUB         0x041B4EE4u     /* the key-record publisher (program)                     */
#define PRE_APP         0x0407F9AAu     /* the plane-visibility applier (program)                 */
#define PRE_KEY         0x041B5C2Cu     /* the key-record builder BL (program)                    */
#define PRE_FUNNEL_ORIG 0xB5704A40u     /* 40 4a 70 b5                                            */
#define PRE_PUB_ORIG    0xB085B530u     /* 30 b5 85 b0                                            */
#define PRE_APP_ORIG    0xB0CEB510u     /* 10 b5 ce b0                                            */
#define PRE_KEY_ORIG    0xFA90F7FFu     /* ff f7 90 fa (bl 0x041B5150)                            */
/* The exact 4-byte words our payload family installs at those sites (all four are constants that
 * appear in the released/module sources; the B.W words are the output of the project's T4 encoder):
 *   funnel  : B.W 0x0480A442 -> 0x03E9F098   navv2..navv5 / novahold / novanav swap trampoline
 *   pub     : movs r0,#1; bx lr             navv5 MUTEKEY=1 (01 20 70 47)
 *   applier : B.W 0x0407F9AA -> 0x03E9F0C8  navv5 OSDOFF / planepin applier trampoline
 *   key     : B.W 0x041B5C2C -> 0x03E9F0E4  navv7 MUTEKEY=2 selective-filter thunk             */
#define PRE_FUNNEL_PATCH 0x9E29F694u    /* 94 f6 29 9e                                            */
#define PRE_PUB_PATCH    0x47702001u    /* 01 20 70 47                                            */
#define PRE_APP_PATCH    0xBB8DF61Fu    /* 1f f6 8d bb                                            */
#define PRE_KEY_PATCH    0xBA5AF4E9u    /* e9 f4 5a ba                                            */

/* --------------------------------------------------------------------------- v2: MenuRefreshStates
 * Upstream NOVA natmenu.h: MenuRefreshStates 0x2152CC rewrites every row's state byte (+2) each
 * time the menu opens.  The GX9 service address resolved for this payload is 0x0413E53A; its first
 * 4 bytes must still equal the image, otherwise this flight's model of the menu is stale. */
#define MRS_ADDR        0x0413E53Au     /* the GX9 MenuRefreshStates service entry               */
#define MRS_ORIG        0xF7F2B570u     /* 70 b5 f2 f7: 03_program.bin 0x0413E53A                 */

/* --------------------------------------------------------------------------- v2: page 0x15 context
 * The row area is 0x05EB9660..0x05EB975F (0x100 B, the mymenu block).  The 0x40 bytes before and
 * after the page are logged before and after the write so the row-state change can be compared
 * without inferring it from the full 32-byte hex dump. */
#define P15_PRE_ADDR    0x05EB9620u
#define P15_AFT_ADDR    0x05EB9760u
#define P15_CTX_LEN     0x00000040u


/* --------------------------------------------------------------------------- config defaults
 * The card pack (card/GX9卡-菜单探针/NOVAHOLD.CFG) spells these out; the defaults are the same. */
#define DEF_SETTLE_MS   3000u           /* navv5's own settle: the UI is up by then (the 320 KiB
                                         * hardware dump proves the block is already a faithful
                                         * copy of the template at this same entry point)          */
#define DEF_SAMPLES     3u
#define DEF_SAMPLE_MS   1000u
#define DEF_HOLD_MS     8000u           /* navv5's conservative hold; here a pure time budget       */
#define DEF_FRAMES      300u            /* accepted for card compatibility, inert (no hook)        */

/* refusal / status codes (logged as why=0x..) */
#define WHY_OK          0x00u
#define WHY_DISARM      0x31u           /* DUMPMENU=0: nothing was read                            */
#define WHY_RANGE       0x32u           /* SCANLO/SCANHI unusable, defaults restored               */
#define WHY_NODATA      0x33u           /* no sample completed (time budget), no hex written       */

/* the log writer's chunk: the RAM-dump payload proved 8 KiB fs_write chunks on this firmware */
#define PROBE_LOG_CHUNK 8192u

u32 probe_log_write(const char *path, const u8 *src, u32 len);
/* THE ONLY camera-memory store in this image (see probe_plat.c).  It is called from inj_write_row()
 * (3 stores, in the v2 order) and inj_restore_row() (2 stores, the safe reverse order) only; a
 * single 32-bit word at a time, never used to touch anything else. */
void probe_store32(u32 addr, u32 v);

