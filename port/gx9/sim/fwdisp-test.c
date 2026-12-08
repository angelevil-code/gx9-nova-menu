/* fwdisp-test.c -- host verification of patch 32 (the GX9 card dispatcher's firmware branch).
 *
 * fwdisp_entry() itself cannot run here: it copies an ARM stub to 0x00B1EF00, cleans the caches with
 * `mcr p15` and calls the payload entry through it.  What *can* run is the whole decision it makes
 * first -- "which firmware is this, and which payload/geometry does it select".  gen-host-probes.py
 * copies the body of fwdisp_entry() verbatim from the tree, stops it right before its cache_sync(),
 * and this probe maps the stub slot at its camera address so the parameter block is built in real
 * memory by the real statements.
 *
 * Two binaries:
 *   fwdisp-test-gx9   (-DFWDISP_GX9)  the GX9 tree's dispatcher: 15 loads GX9 geometry, 12/13/other -> -199
 *   fwdisp-test-gx80  (-DFWDISP_GX9 absent)  the pristine repo/developer dispatcher: 12/13 load their
 *                    own geometry, 15/other -> -199
 *   ("the task's stub functions": fwid_detect() and uh_run() are settable here; the detection itself is
 *    patch 30 / fwid-test, the unhook is patch 31 / unhook-test.)
 *
 * usage: fwdisp-test-<variant> [--gate-selftest]     exit 0 = every check passed.
 */
#include "hostprobe.h"

#ifdef FWDISP_GX9
#include "fwdisp_gen_gx9.h"
#else
#include "fwdisp_gen_gx80.h"
#endif

#define PAR ((volatile disp_par *)(ULONG_PTR)(STUB_AT + PAR_OFF))

static int call(int fw, int uh_rc, u32 arg)
{
    memset((void *)(ULONG_PTR)STUB_AT, 0xee, PAR_OFF + sizeof(disp_par));   /* poison, so "untouched" is visible */
    probe_fw = fw; probe_uh_rc = uh_rc;
    return fwdisp_probe((void *)(ULONG_PTR)arg);
}

int main(int argc, char **argv)
{
    int gate = gate_requested(argc, argv);
    const u32 arg = 0x0d000000u;
    u32 n = 0;
    (void)n;

#ifdef FWDISP_GX9
    printf("fwdisp-test: GX9 tree dispatcher (patch 32), STUB_AT=%#010x PAR_OFF=%#x\n", (unsigned)STUB_AT, (unsigned)PAR_OFF);
#else
    printf("fwdisp-test: pristine repo/developer dispatcher (the GX80 branch), STUB_AT=%#010x PAR_OFF=%#x\n", (unsigned)STUB_AT, (unsigned)PAR_OFF);
#endif
    if (!map_pages(STUB_AT, 0x2000u)) {
        printf("fwdisp-test: FAILED (cannot map the dispatch stub slot at its camera address)\n");
        return gate_finish(gate);
    }

    /* ------------------------------------------------ accepted firmware: the full parameter block */
    {
#ifdef FWDISP_GX9
        int rc = call(15, 0, arg);
        check(rc == 0, "fw=15 -> fwdisp_entry returns 0 (proceeds to load)");
        check(PAR->magic == 0x444c5847u, "disp_par.magic = 'GXLD' (%#010x)", PAR->magic);
        check(PAR->dst == GX9_PAYLOAD_BASE && PAR->dst == 0x00a13000u, "dst = %#010x (memplan payload_base)", PAR->dst);
        check(PAR->entry == GX9_PAYLOAD_ENTRY, "entry = %#010x (payload + 9, the Thumb bit set)", PAR->entry);
        check(PAR->max == 0x100000u, "max = %#x (the loader's 1 MiB limit)", PAR->max);
        check(PAR->arg == arg, "arg = %#010x (the loader's argument is passed through)", PAR->arg);
        check(PAR->fs_open == (FWID_FS_GX9[0] | 1u) && PAR->fs_read == (FWID_FS_GX9[1] | 1u) && PAR->fs_close == (FWID_FS_GX9[2] | 1u),
              "fs_open/read/close = %#x/%#x/%#x (Thumb bit set)", PAR->fs_open, PAR->fs_read, PAR->fs_close);
        check(!strcmp((const char *)PAR->path, "a:\\NOVA15.BIN"), "path = \"%s\"", PAR->path);
        check(PAR->dst + PAR->max <= GX9_SLOT_END, "dst+max stays below the memplan slot_end %#x", GX9_SLOT_END);
#else
        int rc = call(12, 0, arg);
        check(rc == 0, "fw=12 -> fwdisp_entry returns 0 (proceeds to load)");
        check(PAR->magic == 0x444c5847u, "disp_par.magic = 'GXLD' (%#010x)", PAR->magic);
        check(PAR->dst == 0x800000u && PAR->entry == 0x800009u, "fw=12 geometry: dst = %#010x, entry = %#010x", PAR->dst, PAR->entry);
        check(PAR->fs_open == (FWID_FS_V12[0] | 1u) && PAR->fs_read == (FWID_FS_V12[1] | 1u) && PAR->fs_close == (FWID_FS_V12[2] | 1u),
              "fw=12 file API = FWID_FS_V12 (%#x/%#x/%#x)", PAR->fs_open, PAR->fs_read, PAR->fs_close);
        check(!strcmp((const char *)PAR->path, "a:\\NOVA12.BIN"), "path = \"%s\"", PAR->path);

        rc = call(13, 0, arg);
        check(rc == 0, "fw=13 -> fwdisp_entry returns 0 (proceeds to load)");
        check(PAR->dst == 0x800000u && PAR->entry == 0x800009u, "fw=13 geometry: dst = %#010x, entry = %#010x", PAR->dst, PAR->entry);
        check(PAR->fs_open == (FWID_FS_V13[0] | 1u) && PAR->fs_read == (FWID_FS_V13[1] | 1u) && PAR->fs_close == (FWID_FS_V13[2] | 1u),
              "fw=13 file API = FWID_FS_V13 (%#x/%#x/%#x)", PAR->fs_open, PAR->fs_read, PAR->fs_close);
        check(!strcmp((const char *)PAR->path, "a:\\NOVA13.BIN"), "path = \"%s\"", PAR->path);
#endif
    }

    /* ------------------------------------------------ unknown firmware: -199, nothing touched */
    {
        int fws[5] = { 0, 14, 99, -1, 16 };
        int all = 1;
        for (int i = 0; i < 5; i++) {
            int rc = call(fws[i], 0, arg);
            if (rc != -199) { all = 0; printf("    fw=%d -> %d (want -199)\n", fws[i], rc); }
        }
        check(all, "fw in {0,14,99,-1,16} -> -199 (stay out)");
        check(PAR->magic == 0xeeeeeeeeu && PAR->dst == 0xeeeeeeeeu,
              "an unknown firmware writes nothing (the parameter block is still the poison pattern)");
#ifdef FWDISP_GX9
        check(call(12, 0, arg) == -199, "GX9 dispatcher: fw=12 -> -199 (the GX9 card carries only the GX9 payload)");
        check(call(13, 0, arg) == -199, "GX9 dispatcher: fw=13 -> -199");
#else
        check(call(15, 0, arg) == -199, "GX80 dispatcher: fw=15 -> -199 (0xa0080 is not a GX9 site)");
#endif
    }

    /* ------------------------------------------------ a live NOVA task: load nothing, return 1 */
    {
#ifdef FWDISP_GX9
        int rc = call(15, -1, arg);
#else
        int rc = call(12, -1, arg);
#endif
        check(rc == 1, "uh_run() < 0 (a journalled NOVA task is alive, card re-inserted) -> 1, nothing loaded");
        check(PAR->magic == 0xeeeeeeeeu, "the uh_run() short-circuit also leaves the parameter block untouched");
    }

    /* ------------------------------------------------ constant sanity (patch 32's own geometry) */
#ifdef FWDISP_GX9
    check(STUB_AT == 0x00b1ef00u, "STUB_AT = %#010x (memplan dispatch stub, above the journal)", (unsigned)STUB_AT);
    check(STUB_AT >= GX9_PAYLOAD_BASE + 0x100000u, "the stub is outside the loader's 1 MiB payload window");
    check(STUB_AT + PAR_OFF + sizeof(disp_par) <= GX9_SLOT_END, "stub + parameters fit below slot_end %#x", GX9_SLOT_END);
    check(STUB_AT + 0x100u <= GX9_LOADER_SLOT || STUB_AT >= GX9_LOADER_SLOT + 0x120u, "the stub does not overwrite the running loader stub");
    check(GX9_LOADER_STATUS == 0x03e9f100u, "GX9_LOADER_STATUS = %#010x (the same constant patch 34 uses)", GX9_LOADER_STATUS);
#else
    check(STUB_AT == 0x0090ff00u, "STUB_AT = %#010x (above the journal, below the PC tools at 0x910000)", (unsigned)STUB_AT);
    check(STUB_AT + PAR_OFF + sizeof(disp_par) <= 0x910000u, "stub + parameters fit below 0x910000");
#endif
    check(PAR_OFF == 0xc0u, "PAR_OFF = %#x (parameters after the stub)", (unsigned)PAR_OFF);

    summary("fwdisp-test");
    return gate_finish(gate);
}
