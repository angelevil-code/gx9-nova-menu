/* ============================================================================
 * port/gx9/common/payload_verify_demo.c -- the three-line integration, as a real payload
 *
 * This is the shape every future payload should take (navv6 and later): verify, and on any
 * non-zero verdict do nothing and `return`.  The stub reached the entry with `blx`, so a bare
 * return lands on loader_gx9.S `.Ldone`, which restores the caller's r0..r6/lr and tail-branches
 * to the original firmware callee 0x0407C8EE -- the stock camera path, with no flash write and
 * no RAM left scribbled behind it.
 *
 * It is built as a genuine GXLD image by payload_verify_demo.ld (8-byte head, entry at +8) and
 * exercised by test_payload_verify_unicorn.py three ways:
 *
 *   sealed image, good CRC   entry marks 0x00E00000 = 0x600D, records rc=0, returns 0
 *   one flipped code byte    entry marks nothing, records rc=-4, returns 0  -> stock firmware
 *   no trailer (old format)  entry marks nothing, records rc=1,  returns 0  -> policy: refuse
 *
 * The marker address is RAM the harness maps; a real payload would write its own .LOG instead.
 * The `rc` record is what an operator reads back to tell "refused, and why" from "ran".
 * ==========================================================================*/
#include "payload_verify.h"

#define GX9_PAYLOAD_BASE 0x00A13000u   /* nova_payload_gx9.ld */
#define DEMO_MARKER      0x00E00000u   /* RAM, harness-mapped; NOT a firmware address */

/* only the one field this demo reads; the real payloads include sdk/gx9.h and get the same
 * layout ({open_rc, bytes_read, ret, tries, user[4]}) from loader_status */
typedef struct {
    unsigned open_rc;
    unsigned bytes_read;
    unsigned ret;
    unsigned tries;
} demo_loader_status;

int entry(void *status);

int entry(void *status)
{
    const unsigned *hdr = (const unsigned *)GX9_PAYLOAD_BASE;
    const demo_loader_status *st = (const demo_loader_status *)status;
    int rc;

    /* The stub already checked this; keeping the check makes the demo honest about what the
     * payload can assume (and what it cannot: nothing else about the image was validated). */
    if (hdr[0] != PV_GXLD_MAGIC)
        return 0;

    rc = payload_verify(hdr, hdr[1], st->bytes_read);
    if (rc != 0) {
        *(volatile unsigned *)(DEMO_MARKER + 4u) = (unsigned)rc;   /* why we refused */
        return 0;                                                  /* -> stub .Ldone -> stock */
    }

    *(volatile unsigned *)DEMO_MARKER = 0x600Du;                   /* "payload did its work" */
    return 0;
}
