#!/bin/sh
# build-sim.sh -- build and RUN the upstream PC simulator (repo/developer/host/sim.c) on this
# Windows/MSYS box, from a real NOVA source tree, and run the host-only logic tests for the GX9
# patches.  Never writes to repo/.
#
#   sh port/gx9/sim/build-sim.sh                 # GX9 patched tree (build/gx9/tree) + logic tests
#   sh port/gx9/sim/build-sim.sh --upstream      # pristine repo/developer, simulator only
#   sh port/gx9/sim/build-sim.sh --all           # both variants
#   sh port/gx9/sim/build-sim.sh --src DIR       # any prepared tree
#   sh port/gx9/sim/build-sim.sh --no-run        # build only, no screenshots / tests
#
# Why the extra glue (read nova-work/gx9-nova/GX9-nova-main/LESSONS.md, "The PC simulator build
# script is stale"):
#   * readme_shots.py's SRC list still matches src/, so we keep it and add host-stubs.c for the
#     symbols feat.c now imports from files the simulator does not compile (c24_fix_extra,
#     g9cs_*, nova_fs_ok, nova_card_events).  Adding expo.c/g9_camset.c would duplicate symbols.
#   * the sources contain Thumb/ARM inline asm (dmb/dsb/mcr, clobber "r0"); that is valid on the
#     AArch64 machine the simulator was written on and invalid on x86_64, so hostify.py rewrites
#     only the asm template of a *copy* of the tree.
#   * there is no `cc` on this box: tools/env.sh's clang (llvm-mingw) is used, with
#     -fuse-ld=lld.exe because tools/llvm/bin/ld.lld is a wrapper script Windows cannot exec.
#
# Outputs (all under out/sim/, nothing else):
#   bin/sim-<variant>.exe, bin/fwid-test-m{15,12,13}.exe, bin/memmode-test.exe, bin/ramdump-test.exe,
#   bin/{unhook,tcb,boot-blockers,romdesc}-test.exe, bin/fwdisp-test-{gx9,gx80}.exe
#   screens/*.png (+ contact sheet), logs/*.log, work/<variant>/ (the hostified source copy),
#   work/gx9/gen/*.h (the host-executable source text lifted by gen-host-probes.py)
# Exit codes: 0 = everything built and passed, 2 = bad usage, 3 = simulator build/run failed,
#             4 = a logic test failed (including the deep probes of patches 31/32/33/34 + rom_desc).
#
# Deep probes (--all / --gx9): gen-host-probes.py copies the *verbatim* source text of the parts of
# unhook.h / fw.c / fwdisp.c / pstyle.c that are pure arithmetic or pure memory reads into
# out/sim/work/gx9/gen/*.h; the probes compile and run that text against the GX9 plaintext
# (out/gx9_dec, read-only) and recorded RAM (out/ram_snap).  ARM code bytes are NOT executed.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
cd "$ROOT"
[ -f "$ROOT/tools/env.sh" ] || { echo "build-sim: $ROOT does not look like nova-gx9" >&2; exit 2; }
NOVA_QUIET=1 . "$ROOT/tools/env.sh"
PY=${PY:-python}
OUT="$ROOT/out/sim"
BIN="$OUT/bin"; SCREENS="$OUT/screens"; LOGS="$OUT/logs"; WORKROOT="$OUT/work"

VARIANT=all
SRCDIR=""
RUN=1
while [ $# -gt 0 ]; do
    case "$1" in
        --upstream)  VARIANT=upstream ;;
        --gx9)       VARIANT=gx9 ;;
        --all)       VARIANT=all ;;
        --src)       shift; SRCDIR=${1:-} ;;
        --no-run)    RUN=0 ;;
        -h|--help)   awk 'NR>1 && /^set -eu$/{exit} NR>1' "$0"; exit 0 ;;
        *) echo "build-sim: unknown option '$1'" >&2; exit 2 ;;
    esac
    shift
done
[ -n "$SRCDIR" ] || SRCDIR="$ROOT/build/gx9/tree"
[ -d "$SRCDIR/src" ] || { echo "build-sim: '$SRCDIR' has no src/ (not a NOVA tree)" >&2; exit 2; }

mkdir -p "$BIN" "$SCREENS" "$LOGS" "$WORKROOT"

# ---------------------------------------------------------------- toolchain
# There is no `cc` on this box; tools/env.sh put llvm-mingw's clang on PATH.  Probe it, because
# clang's default linker driver looks for `ld.lld` (a shell wrapper) and fails on Windows.
TMPPROBE="$OUT/.probe"; mkdir -p "$TMPPROBE"
probe() {                                   # probe <cc> [extra flags]
    _cc=$1; shift
    printf 'int main(void){return 0;}\n' > "$TMPPROBE/t.c"
    "$_cc" "$@" -o "$TMPPROBE/t.exe" "$TMPPROBE/t.c" >/dev/null 2>&1
}
CC=""; LDFLAGS=""
for c in "${CC_ENV:-}" cc clang gcc; do
    [ -n "$c" ] || continue
    command -v "$c" >/dev/null 2>&1 || continue
    if probe "$c"; then CC=$c; break; fi
    if probe "$c" -fuse-ld=lld.exe; then CC=$c; LDFLAGS="-fuse-ld=lld.exe"; break; fi
done
[ -n "$CC" ] || { echo "build-sim: no working C compiler (tried cc/clang/gcc, with -fuse-ld=lld.exe)" >&2; exit 2; }
CCVER=$("$CC" --version 2>/dev/null | head -1)
echo "build-sim: cc=$CC  $CCVER  ldflags='$LDFLAGS'"

# the simulator's source list, unchanged from readme_shots.py (LESSONS: keep it, add stubs)
SIM_SRC="host/sim.c host/nm_mock.c host-stubs.c src/gfx.c src/menu.c src/pages.c src/feat.c \
src/looks.c src/assets.c src/lut3d.c src/cube.c src/opengate.c src/ui.c src/can.c src/filmdb.c \
src/lutc.c src/g9menu.c src/s9menu.c src/i18n.c"

# screens to render: name<TAB>script   (syntax: see the comment at the top of host/sim.c)
SCREEN_LIST="home:M1 b2
film-shelf:S b30
video:T1 M1
exposure:T2 M1
interface:T5 M1
tools:T6 M1"

# patch -> (file, marker) for the patches this project owns; a marker is a distinctive
# identifier that only the patched source contains.
PATCHES="20-memmode-semantics.patch:src/fw.c:GX9_MEMMODE_WORD
30-fwid-gx9.patch:src/fwid.h:FWID_GX9_ID
31-unhook-gx9.patch:src/unhook.h:UNHOOK_GX9_TAB
32-fwdisp-gx9.patch:src/fwdisp.c:FWDISP_GX9
33-tcb-gx9.patch:src/unhook.h:TCB_STRIDE
34-boot-blockers.patch:src/fw.c:KEY_WORD_GX9
35-gx9-only-guard.patch:src/unhook_tab.inc:NOVA_GX9_TARGET_ONLY
pstyle_romdesc_gx9.patch:src/pstyle.c:PS_DESC_TABLE
36-ramdump.patch:src/ramdump.c:RAMDUMP_PLAN"

# ---------------------------------------------------------------- tree snapshot
prepare() {                                 # prepare <variant> <srcdir>
    v=$1; s=$2
    W="$WORKROOT/$v"
    rm -rf "$W"; mkdir -p "$W"
    cp -r "$s/src" "$s/sdk" "$s/host" "$W/" || { echo "build-sim: copy from $s failed" >&2; return 1; }
    [ -f "$s/build.sh" ] && cp "$s/build.sh" "$W/"
    cp "$HERE/host-stubs.c" "$W/host-stubs.c"
    # marker check before hostify (hostify only touches inline asm, markers stay intact)
    {
        echo "== tree snapshot: $v from $s"
        echo "   files: $(find "$W/src" -name '*.c' -o -name '*.h' | wc -l) src, $(ls "$W/host" | wc -l) host"
        echo "== patch markers"
        echo "$PATCHES" | while IFS=: read -r p f m; do
            [ -n "$p" ] || continue
            if [ -f "$W/$f" ] && grep -q "$m" "$W/$f" 2>/dev/null; then
                echo "   present  $p  ($f: $m)"
            else
                echo "   ABSENT   $p  ($f: $m)"
            fi
        done
        echo "== 36-ramdump: applied to this snapshot?  (patch 36 adds src/ramdump.c)"
        if [ -f "$W/src/ramdump.c" ]; then
            echo "   already in the tree"
        elif [ -f "$ROOT/port/gx9/patches/36-ramdump.patch" ] && grep -q KEY_WORD_GX9 "$W/src/fw.c" 2>/dev/null; then
            cp "$W/src/fw.c" "$W/fw.c.pre36"
            ( cd "$W" && patch -p1 --batch --forward < "$ROOT/port/gx9/patches/36-ramdump.patch" ) >/dev/null 2>&1 || true
            if [ -f "$W/src/ramdump.c" ] && grep -q ramdump_run "$W/src/fw.c" 2>/dev/null; then
                echo "   applied into the snapshot (src/ramdump.c + fw.c call)"
                rm -f "$W/fw.c.pre36"
            else
                echo "   NOT applied (context does not match this tree); snapshot restored"
                mv "$W/fw.c.pre36" "$W/src/fw.c"; rm -f "$W/src/ramdump.c" "$W/src/ramdump.h"
            fi
        else
            echo "   not attempted: patch 36 not in port/gx9/patches/, or this tree lacks the 34 context"
        fi
    } > "$LOGS/patch-status-$v.log" 2>&1
    cat "$LOGS/patch-status-$v.log"
    "$PY" "$HERE/hostify.py" "$W" > "$LOGS/hostify-$v.log" 2>&1 || {
        echo "build-sim: hostify failed, see $LOGS/hostify-$v.log" >&2; return 1; }
    tail -1 "$LOGS/hostify-$v.log"
}

# ---------------------------------------------------------------- simulator
build_sim() {                               # build_sim <variant>
    v=$1; W="$WORKROOT/$v"
    echo "build-sim: compiling the simulator from $W"
    ( cd "$W" && $CC -O2 -w -DCUBE_HOST $LDFLAGS -Isrc -Isdk -o "$BIN/sim-$v.exe" $SIM_SRC ) \
        > "$LOGS/build-$v.log" 2>&1 || {
        echo "build-sim: simulator build FAILED, see $LOGS/build-$v.log" >&2
        tail -20 "$LOGS/build-$v.log" >&2
        return 1
    }
    echo "build-sim: $BIN/sim-$v.exe  $(wc -c < "$BIN/sim-$v.exe") B"
}

run_screens() {                             # run_screens <variant>
    v=$1; W="$WORKROOT/$v"
    mkdir -p "$W/shots"
    : > "$LOGS/sim-run-$v.log"
    printf '%s\n' "$SCREEN_LIST" > "$W/screens.txt"
    while IFS=: read -r name script; do
        [ -n "$name" ] || continue
        if ( cd "$W" && "$BIN/sim-$v.exe" shots "$script !$name" ) >> "$LOGS/sim-run-$v.log" 2>&1; then
            echo "ok $name"
        else
            echo "build-sim: sim failed on '$name' (script '$script')" >&2
            echo "FAILED $name" >> "$LOGS/sim-run-$v.log"
        fi
    done < "$W/screens.txt"
    "$PY" "$HERE/ppm2png.py" "out/sim/work/$v/shots" out/sim/screens "$v-" \
        home film-shelf video exposure interface tools > "$LOGS/ppm2png-$v.log" 2>&1 || true
    tail -3 "$LOGS/ppm2png-$v.log"
}

# ---------------------------------------------------------------- logic tests
build_logic() {                             # build_logic <variant>
    v=$1; W="$WORKROOT/$v"
    rc=0
    : > "$LOGS/build-logic-$v.log"
    echo "build-sim: logic tests from $W/src (the real patched sources)"
    # 1) fwid_detect(): one binary per model, because the header has one #if branch per family
    if grep -q FWID_GX9_ID "$W/src/fwid.h" 2>/dev/null; then
        for m in 15 12 13; do
            $CC -O1 -w -DCUBE_HOST $LDFLAGS -DFWID_MODEL=$m -I "$W/src" \
                -o "$BIN/fwid-test-m$m.exe" "$HERE/fwid-test.c" >> "$LOGS/build-logic-$v.log" 2>&1 || {
                echo "build-sim: fwid-test m$m build FAILED" >&2; rc=1; }
        done
    else
        echo "build-sim: no FWID_GX9_ID in this tree (upstream header): fwid tests skipped"
    fi
    # 2) memmode: link the patched fw.c object and call the real p_arena_free()
    if $CC -c -O1 -w -DCUBE_HOST -ffunction-sections -fdata-sections -I "$W/src" -I "$W/sdk" \
           -o "$W/fw.o" "$W/src/fw.c" >> "$LOGS/build-logic-$v.log" 2>&1 ; then
        $CC -O1 -w -DCUBE_HOST $LDFLAGS -I "$W/src" -o "$BIN/memmode-test.exe" \
            "$HERE/memmode-test.c" "$W/fw.o" "$HERE/link-stubs.c" >> "$LOGS/build-logic-$v.log" 2>&1 || {
            echo "build-sim: memmode-test link FAILED, see $LOGS/build-logic-$v.log" >&2; rc=1; }
    else
        echo "build-sim: fw.c does not compile on the host, see $LOGS/build-logic-$v.log" >&2; rc=1
    fi
    # 3) ramdump: only if patch 36 is in this tree (it brings src/ramdump.c)
    if [ -f "$W/src/ramdump.c" ] && [ -f "$ROOT/out/ramdump_plan.tsv" ]; then
        $CC -O1 -w $LDFLAGS -DRAMDUMP_HOST_TEST -I "$W/src" -o "$BIN/ramdump-test.exe" \
            "$HERE/ramdump-test.c" "$W/src/ramdump.c" >> "$LOGS/build-logic-$v.log" 2>&1 || {
            echo "build-sim: ramdump-test build FAILED" >&2; rc=1; }
    else
        echo "build-sim: patch 36 (src/ramdump.c) not in this tree, or out/ramdump_plan.tsv missing: ramdump test skipped"
    fi
    # 4) deep probes: patches 31 / 32 / 33 / 34 + rom_desc, from verbatim source text
    build_deep "$v" || rc=1
    return $rc
}

# ---------------------------------------------------------------- deep probes (31/32/33/34, rom_desc)
# gen-host-probes.py lifts the host-executable half of the patches (window predicates, TCB arithmetic,
# the key-word probe state machine, the fwdisp branch, rom_desc) verbatim out of $SRCDIR.  The probes
# then run that text on this box: no camera, no ARM, no writes to repo/ or build/gx9/tree.
build_deep() {                              # build_deep <variant>
    DW="$WORKROOT/$1"; DGEN="$DW/gen"
    blog="$LOGS/build-logic-$1.log"
    echo "build-sim: deep probes (31/32/33/34 + rom_desc) -- extracting host code from $SRCDIR/src"
    rm -rf "$DGEN"
    "$PY" "$HERE/gen-host-probes.py" --src "$SRCDIR" --out "$DGEN" --ref "$ROOT/repo/developer" \
        > "$LOGS/gen-probes.log" 2>&1 || {
        echo "build-sim: gen-host-probes FAILED, see $LOGS/gen-probes.log" >&2
        tail -8 "$LOGS/gen-probes.log" >&2
        return 1
    }
    echo "   $(grep -c 'guard OK' "$LOGS/gen-probes.log") extraction guard(s) OK, $(ls "$DGEN"/*.h | wc -l) generated header(s)"
    drc=0
    for t in unhook tcb boot-blockers romdesc; do
        $CC -O1 -w -DCUBE_HOST $LDFLAGS -I "$DGEN" -I "$SRCDIR/src" -I "$SRCDIR/sdk" \
            -o "$BIN/$t-test.exe" "$HERE/$t-test.c" >> "$blog" 2>&1 || {
            echo "build-sim: $t-test build FAILED, see $blog" >&2; drc=1; }
    done
    # the dispatcher: one binary for the GX9 tree's fwdisp.c, one for the pristine GX80 reference
    if [ -f "$DGEN/fwdisp_gen_gx80.h" ]; then
        $CC -O1 -w -DCUBE_HOST $LDFLAGS -I "$DGEN" -I "$SRCDIR/src" -I "$ROOT/repo/developer/src" \
            -o "$BIN/fwdisp-test-gx80.exe" "$HERE/fwdisp-test.c" >> "$blog" 2>&1 || {
            echo "build-sim: fwdisp-test-gx80 build FAILED, see $blog" >&2; drc=1; }
    else
        echo "build-sim: no repo/developer reference: fwdisp-test-gx80 skipped"
    fi
    $CC -O1 -w -DCUBE_HOST -DFWDISP_GX9 $LDFLAGS -I "$DGEN" -I "$SRCDIR/src" -I "$SRCDIR/sdk" \
        -o "$BIN/fwdisp-test-gx9.exe" "$HERE/fwdisp-test.c" >> "$blog" 2>&1 || {
        echo "build-sim: fwdisp-test-gx9 build FAILED, see $blog" >&2; drc=1; }
    return $drc
}

# The -100 guard of nova_entry() is the GX80 arm (#else).  Prove it at the preprocessor level: the
# model-15 (GX9) preprocessed fw.c must contain no `return -100` at all, and must contain the GX9
# key-word consumer.  This is the one check that runs the *preprocessor*, not a copy of the text.
precheck_deep() {                           # precheck_deep <variant>
    PW="$WORKROOT/$1"
    plog="$LOGS/preproc-gate-$1.log"
    PRE="$PW/fw.pre.i"
    : > "$plog"
    prc=0
    if $CC -E -w -DFWID_MODEL=15 -I "$SRCDIR/src" -I "$SRCDIR/sdk" -o "$PRE" "$SRCDIR/src/fw.c" >> "$plog" 2>&1; then
        n100=$(grep -c 'return -100' "$PRE" || true)
        nkw=$(grep -c 'raw_keys_boot = nova_key_word' "$PRE" || true)
        if [ "$n100" = 0 ]; then echo "   PASS  model-15 preprocessed fw.c has no 'return -100'"; else echo "   FAIL  model-15 preprocessed fw.c still has $n100 'return -100'"; prc=1; fi
        if [ "$nkw" = 1 ]; then echo "   PASS  model-15 preprocessed fw.c has the GX9 key-word consumer"; else echo "   FAIL  GX9 key-word consumer missing ($nkw)"; prc=1; fi
    else
        echo "   FAIL  cannot preprocess $SRCDIR/src/fw.c"
        prc=1
    fi
    echo "$( [ $prc = 0 ] && echo PASS || echo FAIL )" >> "$plog"
    return $prc
}

# run_one / gate_one are used by run_logic; LOGIC_LOG is the log they append to.
LOGIC_LOG=""
run_one() {                                 # run_one <label> <exe> [args...]
    _label=$1; _exe=$2; shift 2
    _t="$OUT/.$_exe.out"
    if ( cd "$ROOT" && "$BIN/$_exe.exe" "$@" ) > "$_t" 2>&1; then
        { echo "===== $_label"; cat "$_t"; } >> "$LOGIC_LOG"
        echo "build-sim: $_label  PASS ($(grep -c 'PASS' "$_t" || true) check(s))"
        rm -f "$_t"; return 0
    fi
    { echo "===== $_label -- FAILED"; cat "$_t"; } >> "$LOGIC_LOG"
    echo "build-sim: $_label  FAILED, see $LOGIC_LOG" >&2
    rm -f "$_t"; return 1
}
# the probes must be able to fail: --gate-selftest forces exit 1, so exit 0 here is a red flag
gate_one() {                                # gate_one <exe>
    _exe=$1
    _t="$OUT/.gate-$_exe.out"
    if ( cd "$ROOT" && "$BIN/$_exe.exe" --gate-selftest ) > "$_t" 2>&1; then
        { echo "===== gate $_exe (--gate-selftest) -- a probe that cannot fail"; cat "$_t"; } >> "$LOGIC_LOG"
        echo "build-sim: gate $_exe  FAILED: --gate-selftest exited 0 (the red path is not wired)" >&2
        rm -f "$_t"; return 1
    fi
    echo "===== gate $_exe (--gate-selftest -> exit 1, expected)" >> "$LOGIC_LOG"
    echo "build-sim: gate $_exe  ok (a forced failure exits 1)"
    rm -f "$_t"; return 0
}

run_logic() {                               # run_logic <variant>
    v=$1
    log="$LOGS/logic-tests-$v.log"
    : > "$log"; rc=0
    LOGIC_LOG="$log"

    for m in 15 12 13; do
        if [ -f "$BIN/fwid-test-m$m.exe" ]; then run_one "fwid-test-m$m" "fwid-test-m$m" || rc=1; fi
    done
    if [ -f "$BIN/memmode-test.exe" ]; then run_one memmode-test memmode-test || rc=1; fi
    if [ -f "$BIN/ramdump-test.exe" ]; then run_one ramdump-test ramdump-test out/ramdump_plan.tsv || rc=1; fi

    if [ -f "$BIN/unhook-test.exe" ]; then
        run_one unhook-test unhook-test || rc=1
        run_one tcb-test tcb-test || rc=1
        run_one boot-blockers-test boot-blockers-test "$SRCDIR/src/fw.c" || rc=1
        run_one fwdisp-test-gx9 fwdisp-test-gx9 || rc=1
        if [ -f "$BIN/fwdisp-test-gx80.exe" ]; then run_one fwdisp-test-gx80 fwdisp-test-gx80 || rc=1; fi
        run_one romdesc-test romdesc-test || rc=1
        precheck_deep "$v" || rc=1
        for g in unhook-test tcb-test boot-blockers-test fwdisp-test-gx9 romdesc-test; do
            gate_one "$g" || rc=1
        done
        if [ -f "$BIN/fwdisp-test-gx80.exe" ]; then gate_one fwdisp-test-gx80 || rc=1; fi
    else
        echo "build-sim: deep probes were not built (see $LOGS/build-logic-$v.log)" >&2
        rc=1
    fi

    if [ $rc -ne 0 ]; then
        echo "build-sim: at least one logic test FAILED, see $log" >&2
    else
        echo "build-sim: logic tests: all PASS"
    fi
    return $rc
}

# ---------------------------------------------------------------- main
overall=0
for v in $([ "$VARIANT" = all ] && echo gx9 upstream || echo "$VARIANT"); do
    src="$SRCDIR"
    [ "$v" = upstream ] && src="$ROOT/repo/developer"
    echo "================ $v  ($src)"
    prepare "$v" "$src" || { overall=3; continue; }
    build_sim "$v" || { overall=3; continue; }
    [ "$RUN" = 1 ] || continue
    run_screens "$v"
    if [ "$v" = gx9 ]; then
        build_logic "$v" || overall=4
        run_logic "$v" || overall=4
    fi
done

# manifest: what was built from what
{
    echo "nova-gx9 PC simulator build -- $(date '+%Y-%m-%d %H:%M:%S %z')"
    echo "host: $(uname -s -r)  cc=$CC  $CCVER"
    echo "tree: $SRCDIR"
    echo
    for f in "$BIN"/*.exe; do [ -e "$f" ] && echo "bin  $(basename "$f")  $(wc -c < "$f") B  $(sha256sum "$f" 2>/dev/null | cut -c1-16)"; done
    for f in "$SCREENS"/*.png; do [ -e "$f" ] && echo "shot $(basename "$f")  $(wc -c < "$f") B"; done
} > "$OUT/MANIFEST.txt" 2>&1
rm -rf "$TMPPROBE"
echo "build-sim: done (exit $overall). products in out/sim/, log in out/sim/logs/"
exit $overall
