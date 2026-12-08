/* negative_use.c -- fail-closed proof for the probe subset header.
 *
 * gx9_probe.h contains ONLY resolved entries.  The unresolved ones are absent,
 * so this file MUST fail to compile.  build_probe.sh asserts that it does, and
 * that the diagnostic is an undeclared identifier (not some unrelated error).
 */
#include "gx9_probe.h"

void must_not_compile(void)
{
    key_scan(0);        /* unresolved in gx9_probe.h on purpose */
}
