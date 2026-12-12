ENTRY(nova_entry)
/* probe.ld -- wrapper that links the probe with the REAL GX9 payload script.
 *
 * The probe must be laid out by the same script the NOVA payload will use, so
 * any drift in the anchor or the hole assertions is caught here.  lld resolves
 * INCLUDE relative to the current directory, so build_probe.sh cd's into this
 * folder before linking.
 */
INCLUDE ../nova_payload_gx9.ld
