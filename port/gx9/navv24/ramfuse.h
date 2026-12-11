/* ramfuse.h -- navv24: the crash fuse that lives in RAM, not on the FAT card.
 *
 * WHY THIS VERSION EXISTS (reports/brand-sweep-2026-12-11.md 3.2, Luminol on the S5)
 *   navv15/16/17 all tried to keep a crash counter on the SD card.  This filesystem has no fsync
 *   and no rename, and fs_open(mode=1) truncates the whole file, so every "small persistent
 *   counter" design has a torn-write direction: the counter can be destroyed by the very crash it
 *   is meant to survive, and the card then refuses forever (the operator has to pull the battery
 *   and reformat).  Luminol (same brand, S5) keeps `consecutive_fail` in RAM at 0x07202000 and
 *   never touches the card: MAX_FAILS=2 -> safe mode.
 *
 * WHERE THE TWO SLOTS ARE
 *   loader_status at 0x03E9F100 (32 B) is the block the flashed loader stub fills in on every
 *   card mount (port/gx9/loader_gx9.S, port/gx9/sdk/gx9.h:19):
 *
 *       +0x00  u32 open_rc     written by the stub
 *       +0x04  u32 bytes_read  written by the stub
 *       +0x08  u32 ret         written by the stub
 *       +0x0C  u32 tries       written by the stub
 *       +0x10  u32 user[0]     <-- ramfuse fail_count   (the stub never touches it)
 *       +0x14  u32 user[1]     <-- ramfuse boot_ok      (the stub never touches it)
 *       +0x18  u32 user[2]     unused
 *       +0x1C  u32 user[3]     unused
 *
 *   `tries` counts EVERY boot (the stub increments it before it even opens the card file), so it
 *   cannot be the failure counter: a missing/corrupt payload would be counted as a crash.  user[0]
 *   and user[1] are the two words nobody writes.  They are WORDS, not bytes: a byte write and a
 *   word read could disagree about the other 24 bits, and this block is written by the stub with
 *   32-bit stores.
 *
 * THE HANDSHAKE (identical in shape to Luminol's consecutive_fail / boot_ok)
 *   gate (before any hook is installed, only for a HOOK=1 flight):
 *       fail >= 2                     -> REFUSE, install nothing  (`refuse=ramfuse fail=N`)
 *       boot_ok != MAGIC              -> fail++   (the previous flight claimed the slot and
 *                                                  never reached the success marker)
 *       boot_ok == MAGIC              -> fail = 0 (the previous flight DID finish)
 *       boot_ok = 0                   (this flight claims the slot)
 *   success (hooks installed AND the first frame painted, end of entry()):
 *       boot_ok = MAGIC, fail = 0
 *
 *   Sequence: attempt 1 crash -> attempt 2 crash -> attempt 3 REFUSED.  A successful attempt
 *   resets the counter; a "battery pull" (this block reads back all zero) also resets it.
 *
 * RAM ONLY
 *   This module calls plat_flush() (dcache_clean over the 32-byte block) and NOTHING else.  It
 *   contains no p_file_read / p_file_write / p_file_remove / fs_* call, and it names no card file.
 *   The static checker (check_navv24.py) asserts both the source and the linked disassembly.
 *
 * WHAT IS *NOT* PROVEN -- read this before trusting the fuse on a camera
 *   0x03E9F100 is inside the `program` segment (runtime base 0x03E80000, file offset 0x1F100),
 *   which the third-stage loader reloads into RAM at power-on.  The 1.54 delta
 *   (reports/firmware-delta-1.54.md) shows that block's contents are part of the flashed image
 *   (`0x03E9F100..+0x11F` = 00 in our image, FF in stock).  If the loader reloads the program
 *   segment on a soft power-off/on -- which is what a 3-stage loader chain is for -- then this
 *   block is re-initialised to 00 on EVERY boot and the counter can only survive another card
 *   mount *within the same power session*.  The `kept=` log field measures exactly this on the
 *   bench: boot to a successful menu (writes boot_ok=MAGIC), power the camera off and on, and look
 *   at the next log.  kept=1: the block survived (the fuse works).  kept=0: it was cleared (the
 *   fuse is, across a power cycle, equivalent to disabled).  Hardware has NOT been run.
 */
#ifndef RAMFUSE_H
#define RAMFUSE_H

#include "plat_gx9.h"           /* u32, loader_status, plat_flush */
#include "gx9.h"                /* loader_status { ... user[4] } */

/* ---- geometry: the two free user words of the block the stub writes at 0x03E9F100 ------------ */
#define RAMFUSE_LS_ADDR    0x03E9F100u   /* loader_status (port/gx9/loader_gx9.S 59)          */
#define RAMFUSE_LS_LEN     32u           /* the whole status block (the stub zero-image size)  */
#define RAMFUSE_FAIL_OFF   0x10u         /* user[0] -> fail_count                             */
#define RAMFUSE_OK_OFF     0x14u         /* user[1] -> boot_ok                                */

/* "NVOK" little-endian: bytes 4E 56 4F 4B.  Not 0 and not 0xFF, so neither a zeroed block (cold
 * RAM / power cycle) nor an erased one can be mistaken for "the last flight reached success". */
#define RAMFUSE_BOOT_OK    0x4B4F564Eu
#define RAMFUSE_LIMIT      2u            /* two crashed attempts, the third is refused         */

/* gate results */
#define RAMFUSE_GO         0u
#define RAMFUSE_REFUSE     1u            /* fail_count >= RAMFUSE_LIMIT                        */
#define RAMFUSE_BADADDR    2u            /* r0 was not 0x03E9F100: fail-closed, touch nothing  */

/* ---- layout proof at build time (the offsets above are what the struct says) ---------------- */
_Static_assert(sizeof(loader_status) == RAMFUSE_LS_LEN, "loader_status must be 32 B");
_Static_assert(__builtin_offsetof(loader_status, user) == RAMFUSE_FAIL_OFF,
               "user[0] must be loader_status+0x10");
_Static_assert(__builtin_offsetof(loader_status, user[1]) == RAMFUSE_OK_OFF,
               "user[1] must be loader_status+0x14");

/* Bind the status pointer the loader stub passed in r0.  Returns 1 when it is 0x03E9F100 (the
 * only address this module will ever write); 0 otherwise, and then every accessor is inert. */
u32  ramfuse_bind(u32 status_addr);
u32  ramfuse_active(void);

/* The pre-install gate.  Reads fail/ok, applies the handshake above and leaves the block holding
 * (boot_ok=0, fail=claim) when it returns RAMFUSE_GO.  Returns RAMFUSE_REFUSE / RAMFUSE_BADADDR
 * without writing one byte on those paths. */
u32  ramfuse_gate(void);

/* Read-only peek at the same two words, for the log when another gate (SAFE/IDGATE) refuses first:
 * the operator still gets to see what the RAM fuse WOULD have decided.  Zero writes. */
void ramfuse_peek(void);

/* Write the success marker: boot_ok=MAGIC, fail=0.  RAM only. */
void ramfuse_mark_success(void);

/* The values the gate saw / left, for the log. */
u32  ramfuse_fail(void);       /* fail_count after the gate's increment (0 if never bound)      */
u32  ramfuse_kept(void);       /* 1 = boot_ok was MAGIC when the gate read it                   */

/* The operator sentence.  Identical to the one on the card: no new punctuation, no N substitution
 * (the limit is a constant 2).  Used by the log; see the README for why the SCREEN cannot show it
 * in this version (the gate is before every hook install, so the payload never owns the display). */
const char *ramfuse_paused_msg(void);

#endif /* RAMFUSE_H */
