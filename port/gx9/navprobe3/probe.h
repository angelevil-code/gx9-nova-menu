/* probe.h -- every address and size navprobe3 touches, and why (one place, so the static checker
 * can assert the image really contains exactly these and no display-path constant).
 *
 * v3 (2026-12-09) replaces v2's "write an 8-byte row into page 0x15" with the camera's own path:
 *   * page 0x15 (0x05EB9660) is My Menu, and it is REBUILT at the end of every MenuRefreshStates by
 *     0x041386CC(1) from the 23 x u16 list at 0x0613B9F4 and six source page tables.  Writing
 *     a row into 0x05EB9660 therefore dies on the next menu open (A-level call edge
 *     0x0413E9D2 movs r0,#1 ; 0x0413E9D4 bl 0x041386CC).
 *   * the minimal, honest write is 2 bytes: 0x0613B9F4 = 0x0019.  The builder then copies the REAL
 *     page 0 row ({id 0x19, state 4, type 1, sub 0x05EB5240}) into My Menu slot 0 -- no invented
 *     pointer, no invented state.
 *   * everything else v3 reads is new evidence for that model: the list, the page 0x15 view, the
 *     G_BLOCK twin at 0x0613B0E0 and the call-edge bytes themselves.
 *
 * Provenance of every number is in reports/menu-draw-2026-12-09.md (sections 4/5: the builder, the
 * call edge, the six source tables, the alias 0x99->0x36, the real page-0 row), in
 * reports/property-channel-2026-12-09.md (C2/C3/C4), and in out/ramdump/GX9RAM.BIN (the hardware
 * dump: 23 x 0xFFFF at 0x0613B9F4, 23 zero slots + {F7,4,1,0} at 0x05EB9660, page-0 row 9 =
 * 19 00 04 01 40 52 EB 05).  Every one of those three facts was re-read from the dump while this
 * payload was written.
 *
 * READ-ONLY BY DEFAULT.  The only camera-memory stores in this image are the 2 bytes of the
 * optional My Menu LIST experiment (MYMENU=1, default 0); probe_plat.c exposes exactly ONE store
 * helper (probe_store16, one `strh`), and check_navprobe3.py asserts the image contains exactly one
 * store site that can reach a camera address and that it is reached from the two list helpers only.
 * With MYMENU=0 that code is not entered (the first statement of mymenu_try() returns and its only
 * call sites are guarded by cfg.mymenu), and test_navprobe3_unicorn.py proves zero writes to the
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

/* --------------------------------------------------------------------------- v3: the My Menu LIST
 * WHY THE LIST AND NOT PAGE 0x15
 *   Page 0x15 (0x05EB9660) is My Menu: 23 slots of 8 bytes (plus the live 0xF7 row and the 0xFFFF
 *   terminator).  It is not edited by hand -- the firmware REBUILDS all 23 slots at the end of every
 *   MenuRefreshStates (0x0413E53A) with 0x041386CC(1):
 *
 *     for i in 0..22:
 *         key = *(u16 *)(0x0613B9F4 + 2*i);                  // the user's My Menu list
 *         if (key == 0xFFFF) { slot[i] = {id 0, state 1}; continue; }
 *         for t in 0..5:                                    // page 0/9/1/2/3/0x13 tables
 *             for row in table: if row.id == alias(key) && available(row) && row.state == 4:
 *                 slot[i] = *row (all 8 bytes); break;
 *     FUN_0413cace(0xF7, param_1 ? 4 : 1, 0x05EB9660);
 *
 *   So an 8-byte row written into an empty slot is overwritten by {0,1} on the next menu open
 *   (A-level: 0x0413E9D2 movs r0,#1; 0x0413E9D4 bl 0x041386CC is in MenuRefreshStates' tail).
 *   Writing the LIST instead makes the firmware itself copy the real row -- including the real sub,
 *   which is the part a hand-written row would have to invent.
 *
 * THE THREE GATES (MYMENU=1 only; any failure is a refusal and ZERO writes)
 *   0. the four persistence sites are ORIG                      -> 0x47 (same as v2)
 *   1. the 23-item list is empty (all 0xFFFF)                   -> 0x41  (head 4 items logged apart)
 *   2. id 0x0019 exists in page 0's table 0x05EB08E0            -> 0x42  (index recorded)
 *   3. the list still reads back as gate 1 saw it               -> 0x43
 *   4. the 2-byte write reads back                              -> 0x44
 *   REVERT ownership: the current item must still be 0x0019     -> 0x45
 *
 * THE WRITE AND ITS CLEAN
 *   0x0613B9F4 is not 32-byte aligned (0x14 mod 0x20), and the GX9 dcache_clean is a clean-by-MVA
 *   loop, so the payload cleans the ENCLOSING aligned 64-byte window (0x0613B9C0, 0x40) -- that
 *   covers both a 32-byte and a 64-byte cache line and never passes an unaligned MVA. */
#define MYL_ADDR        0x0613B9F4u     /* the My Menu list: 23 x u16, 0xFFFF = empty            */
#define MYL_N           23u             /* 0x16 < i exits the builder loop => 23 items           */
#define MYL_BYTES       (MYL_N * 2u)    /* 46 = 0x2E                                             */
/* grab() copies 4 bytes per iteration, so its window must be a multiple of 4: read 48, use 46. */
#define MYL_READ        ((MYL_BYTES + 3u) & ~3u) /* 48: the list + the 2 bytes behind it        */
#define MYL_EMPTY       0xFFFFu
#define MYL_OUR_ID      0x0019u         /* the real page-0 row 0x05EB0928 (i.Dynamic)            */
#define MYL_ALIAS_IN    0x0099u         /* FUN_0413869c maps 0x99 -> 0x36; we write 0x19, so no  */
#define MYL_ALIAS_OUT   0x0036u
#define MYL_LINE_ADDR   0x0613B9C0u     /* MYL_ADDR & ~0x3F: the enclosing aligned 64 B window   */
#define MYL_LINE_LEN    0x00000040u
#define MYL_RECHECK_MS  500u            /* the prescribed re-check delay: dly_tsk, never a spin   */
#define MYL_REWRITE_MAX 1u              /* "rewrite once" if the firmware reset the list         */
#define MYL_WATCH_MS    6000u           /* MYMENU=1: the bounded window for the user's menu open */
#define MYL_WATCH_STEP  250u            /* poll slot 0 every 250 ms; early exit when it appears  */
#define MYL_WATCH_STEPS 100u            /* hard bound: no loop can outlive the clock             */
#define MYL_GATE_PREV   0x47u           /* refused: a persistence site is not clean              */
#define MYL_GATE_LIST   0x41u           /* refused: the list is not empty                        */
#define MYL_GATE_SRC    0x42u           /* refused: 0x0019 is not in page 0's table              */
#define MYL_GATE_CHG    0x43u           /* refused: the list changed between the read and write  */
#define MYL_GATE_WR     0x44u           /* refused: the write did not read back                  */
#define MYL_GATE_RB     0x45u           /* revert refused: the item is not ours any more         */

/* v3 read-only evidence around the list (all inside the settings-mirror neighbourhood) */
#define GB_ADDR         0x0613B0E0u     /* the GX80 G_BLOCK twin: page/item/value/level/table    */
#define GB_LEN          0x0000002Cu     /* 0x28 saved/restored + the 4-byte table field          */
#define BLD_ADDR        0x0413E9D2u     /* MenuRefreshStates tail: the call that rebuilds 0x15   */
#define BLD_N           6u              /* movs r0,#1 ; bl 0x041386CC (Thumb-2, memory order)    */
#define MYM_VIEW_LEN    0x000000C0u     /* 23 slots + the 0xF7 row = 24 rows, dumped before/after */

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

/* --------------------------------------------------------------------------- v3: page 0x15 view
 * The 23-slot page is 0xB8 bytes; with the live 0xF7 row it is 24 x 8 = 0xC0 bytes, which is the
 * view v3 logs at entry ("before") and at the end of an MYMENU=1 flight ("after").  The whole
 * 0x100-byte region is also part of the nine-region dump, so the page is compared against the ROM
 * template too (it is a slice of the block copy). */
#define P15_VIEW        0x05EB9660u     /* == MYM_ADDR, named for the view it is                */
#define P15_VIEW_LEN    MYM_VIEW_LEN


/* --------------------------------------------------------------------------- config defaults
 * The card pack (card/GX9卡-探针v3-安全/NOVAHOLD.CFG) spells these out; the defaults are the same. */
#define DEF_SETTLE_MS   3000u           /* navv5's own settle: the UI is up by then (the 320 KiB
                                         * hardware dump proves the block is already a faithful
                                         * copy of the template at this same entry point)          */
#define DEF_SAMPLES     3u
#define DEF_SAMPLE_MS   1000u
#define DEF_HOLD_MS     8000u           /* navv5's conservative hold; here a pure time budget       */
#define DEF_FRAMES      300u            /* accepted for card compatibility, inert (no hook)        */
#define DEF_WATCH_MS    MYL_WATCH_MS    /* MYMENU=1 only: how long the list stays set for the user */

/* refusal / status codes (logged as why=0x..) */
#define WHY_OK          0x00u
#define WHY_DISARM      0x31u           /* DUMPMENU=0: nothing was read                            */
#define WHY_RANGE       0x32u           /* SCANLO/SCANHI unusable, defaults restored               */
#define WHY_NODATA      0x33u           /* no sample completed (time budget), no hex written       */

/* the log writer's chunk: the RAM-dump payload proved 8 KiB fs_write chunks on this firmware */
#define PROBE_LOG_CHUNK 8192u

u32 probe_log_write(const char *path, const u8 *src, u32 len);
/* THE ONLY camera-memory store in this image (see probe_plat.c): one 16-bit store.  It is called
 * from mymenu_put() only -- once per write -- and mymenu_put() is called from mymenu_try() (the
 * install, and the one bounded re-write) and mymenu_restore() (the revert).  Two bytes at a time,
 * never anything else. */
void probe_store16(u32 addr, u16 v);

