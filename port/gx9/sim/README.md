# port/gx9/sim — PC simulator build + host logic tests for the GX9 patches

Runs the upstream NOVA PC simulator (`repo/developer/host/sim.c`) on this Windows/MSYS box and
executes the patched C logic that the simulator cannot reach.  Nothing here writes to `repo/`.

```sh
sh port/gx9/sim/build-sim.sh              # GX9 patched tree (build/gx9/tree) + host logic tests
sh port/gx9/sim/build-sim.sh --upstream   # pristine repo/developer, simulator only
sh port/gx9/sim/build-sim.sh --all        # both
sh port/gx9/sim/build-sim.sh --no-run     # build only
```

Products land in `out/sim/` (`bin/`, `screens/`, `logs/`, `work/<variant>/`).  The write-up with
numbers and limits is `reports/sim-build.md`.

## Why there is glue around the upstream build script

`repo/developer/host/readme_shots.py` compiles the portable core and is otherwise the reference.
Three things are needed on this box (see `nova-work/gx9-nova/GX9-nova-main/LESSONS.md`):

| file | job |
|---|---|
| `host-stubs.c` | the symbols `feat.c` imports from files the simulator does not compile (`c24_fix_extra`, `g9cs_*`, `nova_fs_ok`, `nova_card_events`). LESSONS' rule: keep the original SRC list, add stubs — do **not** pull in `expo.c`/`g9_camset.c` (duplicate symbols). |
| `hostify.py` | rewrites only the asm *template* of ARM inline asm (`dmb ish`, `mcr p15…`, clobber `"r0"`) in a **copy** of the tree; x86_64 clang rejects it. Inline-asm blocks that define code are left alone. |
| `fwid-test.c`, `memmode-test.c`, `link-stubs.c`, `ramdump-test.c` | host harnesses that compile the real patched sources (`src/fwid.h`, `src/fw.c`, `src/ramdump.c`) and exercise them without a camera. |
| `gen-host-probes.py`, `hostprobe.h` | the **deep probes**' generator and scaffolding: copies the host-executable half of patches 31/32/33/34 + rom_desc **verbatim** out of the tree (19 fail-closed guards) into `out/sim/work/<variant>/gen/*.h`, which the probes below compile and run. |
| `unhook-test.c`, `tcb-test.c`, `boot-blockers-test.c`, `fwdisp-test.c`, `romdesc-test.c` | the deep probes: 290 assertions over the 16 unhook sites vs `out/gx9_dec`, the TCB pool arithmetic, the key-word probe state machine (fed recorded RAM sequences from `out/ram_snap` and forged ones), the dispatcher's firmware branch, and the 354-word `rom_desc` table. |
| `ppm2png.py` | PPM → PNG + contact sheet (the simulator writes PPM on purpose). |

## Toolchain

There is no system `cc`/`gcc` here; `tools/env.sh` puts llvm-mingw clang on PATH (`tools/llvm/bin/cc.exe`,
clang 23.1.7).  Clang's default linker driver looks for `ld.lld` (a shell wrapper Windows cannot
exec), so the script probes for `-fuse-ld=lld.exe` and uses it when needed.

## Note on scope

The simulator replaces the camera platform layer (`fw.c` → `host/sim.c`), and the seven patches
live in that layer plus `fwdisp.c`/`pstyle.c`.  So the simulator proves *the patched tree still
builds and the UI renders*, not the patch behaviour.

The harnesses cover the behaviour that can run on a PC: fwid, memmode, ramdump, and the deep probes
of patches 31/32/33/34 + rom_desc.  They run the tree's own statements (extracted verbatim, with the
original file:line in each generated header), not a re-typed copy.  What stays unverified is ARM code
(`uh_write`/`uh_run` stores, the naked dispatcher stub, `cache_sync`) and every camera-side premise
(writability of `0x03E9F000`, a real key-scan writer at `0x062191A8`, the TCB pool at run time).
Details, assertion counts and the level of each check are in `reports/sim-deep.md` (patches 31-34 +
rom_desc) and `reports/sim-build.md` (build/screens/fwid/memmode/ramdump).

`sh port/gx9/sim/build-sim.sh --all` runs everything once; a single failed assertion makes it exit 4,
and every deep probe is additionally re-run with `--gate-selftest`, which must exit 1 (it proves the
red path is wired).  The model-15 preprocessed `fw.c` is also gated: it must contain no `return -100`.
