/* navsub.h -- every address, size, CFG key and log token the navsub payload touches.
 *
 * ONE EXPERIMENT
 *   reports/sub-zero-revive-2026-12-09.md (A grade) proved that the level-2 gate treats a page-0
 *   row's `sub` (the u32 at row+4) as an ABSOLUTE POINTER to a value table, and that a synthetic
 *   24-byte table {value,state==4,type==1,0} + 0xFFFF terminator makes item 0x7C (4K PHOTO)
 *   really commit.  This payload performs exactly that experiment on the camera, one step per log
 *   line, and restores every byte it changed.
 *
 * THE GATE (A: 0x0413C7F2 / 0x0413C810 / 0x0413F890, out/gx9_dec/03_program.bin)
 *   0x0413C7F2(table,item)  walks 8 B rows id-state-type-sub; returns row+4 (the u32 sub) on a
 *                           hit, 0 on the 0xFFFF terminator.  No validation, no bounds.
 *   0x0413C810(sub,value)   walks the value table as u16 value at +0 and returns 1 only when
 *                           value matches AND the state byte (+2) is exactly 4.  0xFFFF at +0 is
 *                           the ONLY terminator; there is no length and no upper bound.
 *   0x0413F890(level,table,item,value) -- Thumb entry 0x0413F891 -- only level 2 does
 *                           lookup(table,item) -> available(sub,value).  Level-2 does NOT check
 *                           the row state.  Failure returns 1 and writes no field.
 *
 * THE TABLE (A)
 *   24 B = entry0 {0,4,1,0} + entry1 {3,4,1,0} + terminator {0xFFFF,0,0,0}, 8-byte aligned.
 *   value 0 is the "net change = 0" first flight; value 3 is the objective probe: the 0x7C case
 *   body (0x0426E92E) sends 1 and 7 to screen-command branches and every OTHER value to the
 *   setter 0x0401E3A6, which stores bit0 of the value into bit9 of 0x03EAF088 and 0x0613B5A0.
 *   Value 1 therefore CANNOT be the objective read-back (A-level branch at 0x0426E930), which is
 *   why CFG SUBVAL selects one of the two table values: 0 -> value 0, 1 -> value 3.
 *
 * WHERE THE TABLE LIVES (B+ for the 4 KB page permission, A for "not recomputed")
 *   0x03E9F200: a 32-byte FF hole inside the program segment (the same 1 MiB segment as the
 *   settings block 0x03EAF000 that the case bodies write).  The report proved the menu model is
 *   memcpy'd once at boot and that no runtime path rewrites page-0 sub, so a write here stays
 *   for this power cycle only; a reboot restores it from the ROM template.
 *   NOT TOUCHED: 0x03E9F098 is the family's near-stub slot and 0x03EAF000 is the settings block.
 *
 * THE WRITE POINT (A)
 *   page 0 row table 0x05EB08E0, row 22 = {id=0x7C, state=4, type=1, sub=0} at 0x05EB0990.
 *   The field written is 0x05EB0994 (the u32 sub), original value 0.
 *
 * THE READ-BACK (A run offline, B on hardware)
 *   eep+0x88 = 0x03EAF088 bit9 is the stable destination.  mirror+0x3910 = 0x0613B5A0 bit9 is a
 *   DERIVED field: running the real dispatch chain under unicorn showed the refresh chain clear
 *   it 17 times while the eep bit stayed.  So the hard criterion is eep bit9; mirror is logged,
 *   restored to its baseline bit, and never used to decide PASS/FAIL.
 *
 * SAFETY
 *   SUB0=0 (default) is a READ-ONLY baseline: ns_store32() is never entered (the write path is
 *   guarded in entry() AND at the top of every write-capable function), and the unicorn test
 *   audits zero writes in 0x03E00000..0x0A000000 for every SUB0=0 scenario.
 *   SUB0=1 is fail-closed: row/id/state/sub, eep bit9, the hole's contents and the pre-gate must
 *   all pass before the first write; any later mismatch jumps to the recovery path and logs
 *   abort=step_N.  G_BLOCK is saved/restored around the one dispatcher call.
 */
#pragma once

/* --------------------------------------------------------------------------- card contract
 * Same card and same log name as navprobe2/navset, so the operator's card layout does not change;
 * only the BIN is replaced.  The CFG falls back to HOOKDRAW.CFG exactly like the other payloads. */
#define NS_LOG_PATH     "a:\\NOVAHOLD.LOG"
#define NS_CFG_PATH     "a:\\NOVAHOLD.CFG"
#define NS_CFG_ALT      "a:\\HOOKDRAW.CFG"

/* --------------------------------------------------------------------------- the synthetic table (A) */
#define NS_HOLE         0x03E9F200u     /* program-segment FF hole: recommended by the report     */
#define NS_HOLE_LEN     32u             /* write 32 B of 0xFF first: any u16 is a terminator      */
#define NS_TBL_LEN      24u             /* 2 entries + terminator                                 */
#define NS_TBL_ENTRIES  2u
#define NS_TERM         0xFFFFu
#define NS_STATE_ON     0x04u
#define NS_TYPE_VAL     0x01u
#define NS_VAL0         0x0000u         /* entry 0: net change 0                                  */
#define NS_VAL1         0x0003u         /* entry 1: bit0=1, not 1/7 -> writes eep bit9=1          */
/* entry n as two little-endian words (value | state<<16 | type<<24, then 0) */
#define NS_ENTRY_W(v)   (((u32)(v) & 0xFFFFu) | (NS_STATE_ON << 16) | (NS_TYPE_VAL << 24))
#define NS_ENTRY0_W0    NS_ENTRY_W(NS_VAL0)     /* 0x01040000 */
#define NS_ENTRY1_W0    NS_ENTRY_W(NS_VAL1)     /* 0x01040003 */
#define NS_TBL_ALIGN    8u              /* +4 u32 must be 4-aligned; 8 is the safest              */

/* --------------------------------------------------------------------------- page 0 row 0x7C (A) */
#define NS_PG0          0x05EB08E0u     /* page 0 row table: 32 x {u16 id,u8 state,u8 type,u32 sub} */
#define NS_ROW_7C       0x05EB0990u     /* row 22 = 0x05EB08E0 + 22*8                             */
#define NS_SUB_7C       0x05EB0994u     /* row+4: the u32 sub field (original 0)                  */
#define NS_ITEM_7C      0x007Cu
#define NS_ROW_STATE_ON 0x04u
#define NS_ROW_TYPE_VAL 0x01u

/* --------------------------------------------------------------------------- firmware entries (A) */
#define NS_GATE         0x0413F891u     /* Thumb entry of 0x0413F890(level,table,item,value)      */
#define NS_DISPATCH     0x04270043u     /* Thumb entry of 0x04270042 (reads G_BLOCK)              */
#define NS_FW_CONTEXT   2u              /* level 2 = commit                                       */

/* --------------------------------------------------------------------------- G_BLOCK (A) */
#define NS_GBLOCK       0x0613B0E0u
#define NS_GB_LEN       0x2Cu           /* GX9 length; GX80's 0x28 is wrong here                  */
#define NS_GB_PAGE      0x00u
#define NS_GB_ITEM      0x02u
#define NS_GB_VALUE     0x04u
#define NS_GB_LEVEL     0x0Au
#define NS_GB_TABLE     0x0Cu
#define NS_GB_LEVEL2    0x02u           /* level byte lives at +0xA = word2 byte 2 */
#define NS_GB_WORDS     (NS_GB_LEN / 4u)        /* 11 words: save/restore unit             */

/* --------------------------------------------------------------------------- read-back words (A/B) */
#define NS_EEP          0x03EAF088u     /* eep settings block +0x88: the HARD criterion           */
#define NS_MIR          0x0613B5A0u     /* mirror+0x3910 = 0x0613B5A0: derived, soft              */
#define NS_APPLY        0x061293F8u     /* what the success tail 0x41AFE5E stores (movs r0,#1;    */
                                        /* str r0,[base,#0x4ac]) -- a one-bit event latch         */
#define NS_BIT9         (1u << 9)

/* --------------------------------------------------------------------------- cache / barrier */
#define NS_DCACHE       0x0432688Cu     /* gx9.h dcache_clean(addr,len), ARM mode, even address   */
#define NS_DC_LINE      32u             /* the D-cache line both patch sites live in              */

/* --------------------------------------------------------------------------- bounds / defaults */
#define NS_LOGBUF       0x1800u         /* 6 KiB of text is ample; overflow is logged as ovf=    */
#define NS_CFGBUF       512u
#define NS_DEF_SETTLE   3000u           /* navprobe/navv5's proven "UI is up" delay               */
#define NS_MAX_SETTLE   60000u
#define NS_LOG_CHUNK    8192u

/* --------------------------------------------------------------------------- abort names
 * Logged as abort=<name>; every one of them goes through the recovery path first. */
#define NS_AB_NONE      0u
#define NS_AB_PRE_ROW   1u
#define NS_AB_PRE_SUB   2u
#define NS_AB_PRE_EEP   3u
#define NS_AB_PRE_APPLY 4u
#define NS_AB_HOLE      5u
#define NS_AB_PRE_OK    6u
#define NS_AB_STEP2     7u
#define NS_AB_STEP3     8u
#define NS_AB_STEP4     9u
#define NS_AB_STEP5     10u
#define NS_AB_STEP5G    11u
#define NS_AB_STEP6     12u
#define NS_AB_STEP7     13u

/* --------------------------------------------------------------------------- log tokens
 * The offline checker asserts every one of these is in the image; parse_navsub.py keys on them. */
#define NS_TOK_HEAD     "[sub] navsub=1"
#define NS_TOK_CFG      "[sub] cfg "
#define NS_TOK_SNAP     "[sub] snap "
#define NS_TOK_GB       "[sub] gb="
#define NS_TOK_HOLE     "[sub] hole="
#define NS_TOK_GATEPRE  "[sub] gate_pre="
#define NS_TOK_STEP2    "[sub] step2 "
#define NS_TOK_STEP3    "[sub] step3 "
#define NS_TOK_STEP4    "[sub] step4 "
#define NS_TOK_STEP5    "[sub] step5 "
#define NS_TOK_STEP6    "[sub] step6 "
#define NS_TOK_STEP7    "[sub] step7 "
#define NS_TOK_FAIL     "[sub] fail "
#define NS_TOK_REVERT   "[sub] revert "
#define NS_TOK_ABORT    "[sub] abort="
#define NS_TOK_DONE     "[sub] done="
#define NS_TOK_RO       "[sub] readonly="
#define NS_TOK_FOOT     "[sub] end"

/* --------------------------------------------------------------------------- the platform layer */
u32  p_peek32(u32 a);
u16  p_peek16(u32 a);
u8   p_peek8(u32 a);
u32  p_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3);
int  p_file_read(const char *path, void *dst, u32 max);
u32  ns_log_write(const char *path, const u8 *src, u32 len);
/* THE ONLY camera-memory store in this image.  Called from the write path only (see navsub.c);
 * check_navsub.py asserts it is the sole store helper and audits its call sites. */
void ns_store32(u32 addr, u32 v);
