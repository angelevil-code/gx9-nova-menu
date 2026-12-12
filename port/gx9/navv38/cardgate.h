/* cardgate.h -- navv17: the only card-file gate that survived the crash-fuse removal.
 *
 * WHY THERE IS NO FUSE ON THIS CARD ANY MORE
 *   The A7 filesystem has no fsync and no rename, and fs_open(mode=1) truncates the whole file
 *   (PAYLOAD-RULES 8, measured on the real camera).  navv15's 64 B counter could be destroyed by
 *   ONE write the payload itself detected and refused; navv16's dual-slot record + append-only
 *   ledger fixed that direction and introduced another (a torn ledger rewrite could resurrect the
 *   pre-reset failures and refuse a healthy card).  Every "small persistent counter" design on
 *   this FS has a false-lock direction, because the one atomic primitive it needs does not exist.
 *   reports/navv17-decision.md has the analysis and the decision: the feature is CANCELLED.
 *
 * WHAT REPLACES IT
 *   Nothing persistent.  The only card-file check left is SAFE: A:\\GX9SAFE.TXT exists -> this
 *   flight installs nothing.  The file is a human instruction; this payload only ever OPENS it
 *   for reading, and the recovery is deleting the file.  It cannot be created by a torn write
 *   because the payload never writes it, so it cannot become a self-inflicted false lock.
 *
 * The idle read error rule: an open failure (-2) means "absent"; any other negative means the
 * file exists but could not be read, and that counts as PRESENT (fail-safe: a transient read
 * error must not silently disable the operator's stop).  This is the same rule navv16 applied.
 */
#ifndef CARDGATE_H
#define CARDGATE_H

#include "plat_gx9.h"           /* u32 + p_file_read */

#define CARD_SAFE_PATH "a:\\GX9SAFE.TXT"

/* 1 = the file is present (or present but unreadable); 0 = it is absent.  READ ONLY: this
 * function performs no open-for-write, no truncate, no append, no remove. */
u32 card_file_present(const char *path);

#endif /* CARDGATE_H */
