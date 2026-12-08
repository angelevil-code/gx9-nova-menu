#!/bin/sh
# build_nav_store.sh -- one command for the persistent menu settings: compile the host test, run it,
#                       and prove the module is payload-legal (freestanding, no libc).
#
#   sh port/gx9/navlib/build_nav_store.sh
#
# Steps (each gates the next):
#   1. scan nav_store.c for libc / dynamic memory (a source-level gate, fails loud rather than late)
#   2. host build: nav_store.c + test_nav_store.c -> out/test_nav_store.exe
#      (the five card calls come from test_nav_store.c, i.e. the SAME plat.h prototypes the payload
#       links against -- the test cannot pass on a signature the camera would not accept)
#   3. run the assertions: real files under out/card/, real bytes compared, exit code checked
#   4. ARM freestanding compile, twice:
#        a) with plat.h      (what this module includes by default)
#        b) with plat_gx9.h  (the payload's platform header, -DNAV_STORE_PLAT_GX9=1)
#      and an llvm-nm audit: the ONLY undefined symbols may be the four card calls.  A link that
#      needs memcpy/memset/__aeabi_* would mean the module is not payload-legal; that fails here.
#
# HARD CONSTRAINT: this script writes ONLY under port/gx9/navlib/out/.  It touches no artefact in
# out/, no other port/gx9 directory, and never links anything into a payload: the module's owner
# (the menu integration) is a separate, later step.
#
# Notes for this box (same as build_novanav.sh): include paths stay RELATIVE (this Windows clang
# does not resolve -I/d/... paths); ld.lld next to clang is an MSYS shim script that cannot be
# exec'd by clang, so the .exe is named explicitly with --ld-path; sources are LF.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
GX9=$(cd "$HERE/.." && pwd)
NOVA=$(cd "$GX9/../.." && pwd)
. "$NOVA/tools/env.sh"

cd "$HERE"
OUT=out
mkdir -p "$OUT"
INC_SRC="-I../../../repo/developer/src"          # plat.h = the p_* contract
BAD=0
pass() { echo "  [PASS] $*"; }
fail() { echo "  [FAIL] $*"; BAD=$((BAD + 1)); }

echo "build_nav_store.sh: sources"
echo "  nav_store.h      $(wc -l < nav_store.h | tr -d ' ') lines  sha256=$(sha256sum nav_store.h | cut -c1-16)"
echo "  nav_store.c      $(wc -l < nav_store.c | tr -d ' ') lines  sha256=$(sha256sum nav_store.c | cut -c1-16)"
echo "  test_nav_store.c $(wc -l < test_nav_store.c | tr -d ' ') lines  sha256=$(sha256sum test_nav_store.c | cut -c1-16)"

# --- 1. source gate -------------------------------------------------------------------------
# The pattern is run against a canary first: a gate that cannot fail is worse than no gate.
echo "build_nav_store.sh: [1/6] source gate"
LIBPAT='#include[[:space:]]*<(stdio|stdlib|string|malloc|memory)\.h>|\b(memcpy|memset|strlen|strcpy|strcmp|malloc|free|printf)[[:space:]]*\('
printf '#include <stdio.h>\nvoid f(void){ memcpy(0, 0, 0); }\n' > "$OUT/gate-canary.c"
if grep -qE "$LIBPAT" "$OUT/gate-canary.c"; then
  pass "the source gate is not vacuous (it catches its own canary)"
else
  fail "the source gate does not even catch a canary -- it would never catch anything"
fi
if grep -nE "$LIBPAT" nav_store.c > "$OUT/source-gate.txt" 2>&1; then
  fail "nav_store.c references libc (see out/source-gate.txt)"
else
  pass "nav_store.c has no libc call and no dynamic memory"
fi

# --- 2. host build --------------------------------------------------------------------------
echo "build_nav_store.sh: [2/6] host build"
ldpath="$NOVA/tools/llvm/bin/ld.lld.exe"
if command -v cygpath >/dev/null 2>&1; then ldpath=$(cygpath -m "$ldpath"); fi
if clang -O1 -g -Wall -Wextra -Werror $INC_SRC --ld-path="$ldpath" \
        nav_store.c test_nav_store.c -o "$OUT/test_nav_store.exe"; then
  pass "host build -> out/test_nav_store.exe"
else
  fail "host build"
  echo "build_nav_store.sh: stopping (nothing to run)" >&2
  exit 1
fi

# --- 3. run the assertions ------------------------------------------------------------------
echo "build_nav_store.sh: [3/6] host assertions"
rm -rf "$OUT/card"
if NAV_CARD="$OUT/card" "$OUT/test_nav_store.exe" > "$OUT/test_nav_store.log" 2>&1; then
  sed 's/^/  /' "$OUT/test_nav_store.log"
  pass "host assertions: $(grep -E '^[0-9]+ assertions' "$OUT/test_nav_store.log" | tr '\n' ' ')"
else
  sed 's/^/  /' "$OUT/test_nav_store.log"
  fail "host assertions (see out/test_nav_store.log)"
  echo "build_nav_store.sh: stopping" >&2
  exit 1
fi
echo "  card after the test: $OUT/card/$(ls "$OUT/card" | tr '\n' ' ')"
echo "  --- final card file ---"
sed 's/^/  | /' "$OUT/card/NOVAUI.CFG"

# --- 4. payload legality ----------------------------------------------------------------
echo "build_nav_store.sh: [4/6] ARM freestanding compile + symbol audit"
CF_ARM="--target=armv7a-none-eabi -march=armv7a -mthumb -O1 -ffreestanding -nostdlib -fno-builtin -fno-inline -fdata-sections -ffunction-sections -mfloat-abi=soft -mno-unaligned-access -Wall -Wextra -Wno-unused-variable"

if clang $CF_ARM $INC_SRC -c nav_store.c -o "$OUT/nav_store_arm.o"; then
  pass "nav_store.c compiles for armv7a-none-eabi (plat.h)"
else
  fail "ARM compile with plat.h"
fi
if clang $CF_ARM $INC_SRC -I../nova_ui -I../sdk -DNAV_STORE_PLAT_GX9=1 -c nav_store.c -o "$OUT/nav_store_arm_gx9.o"; then
  pass "nav_store.c compiles for armv7a-none-eabi (plat_gx9.h, payload header)"
else
  fail "ARM compile with plat_gx9.h"
fi

for o in nav_store_arm.o nav_store_arm_gx9.o; do
  syms=$(llvm-nm -u "$OUT/$o" 2>/dev/null | awk '{print $NF}' | sort | tr '\n' ' ')
  if [ "$syms" = "p_fclose p_file_write p_fopen p_fread " ]; then
    pass "$o undefined symbols = the four card calls only ($syms)"
  else
    fail "$o undefined symbols are not the four card calls: '$syms'"
  fi
  size=$(llvm-size "$OUT/$o" | awk 'NR==2 {print ".text "$1" B, .data "$2" B, .bss "$3" B"}')
  echo "  $o: $size"
done

# .bss is what a save costs the payload at rest: two 1 KiB file buffers + 64 B of state.
# The gate is what the header promises, so a buffer that grows without the header growing fails.
bss=$(llvm-size "$OUT/nav_store_arm.o" | awk 'NR==2 {print $3}')
if [ "$bss" -le 2112 ]; then
  pass ".bss $bss B = two 1 KiB file buffers + bookkeeping (<= 2112)"
else
  fail ".bss $bss B is above the 2 KiB + 64 B budget the header promises"
fi

# --- 4b. link test: does the module actually plug into the platform layer? ----------------------
# The real port/gx9/novanav/plat_gx9.c is compiled (read only, its object lands in OUR out/) and
# linked with nav_store.o under --no-undefined.  If a card call had a different name or the module
# needed anything else from the firmware, this is where it fails -- not in the payload link.
echo "build_nav_store.sh: [5/6] link test against the real platform layer"
printf 'void nav_store_load(void); int nav_store_save(void); unsigned nav_store_get(unsigned);\nvoid entry(void){ nav_store_load(); (void)nav_store_get(0u); (void)nav_store_save(); }\n' > "$OUT/link_probe.c"
if clang $CF_ARM $INC_SRC -I../novanav -I../sdk -c ../novanav/plat_gx9.c -o "$OUT/plat_for_link.o" \
   && clang $CF_ARM -c "$OUT/link_probe.c" -o "$OUT/link_probe.o" \
   && ld.lld -e entry --no-undefined "$OUT/link_probe.o" "$OUT/nav_store_arm.o" "$OUT/plat_for_link.o" -o "$OUT/linktest.elf"; then
  pass "nav_store.o + plat_gx9.o link with --no-undefined ($(llvm-size "$OUT/linktest.elf" | awk 'NR==2 {print $1" B text"}'))"
else
  fail "link against port/gx9/novanav/plat_gx9.c"
fi

# --- 5. memory safety -------------------------------------------------------------------------
# Same test, same 200 fuzz files, but every access checked.  A truncated CFG must not make the
# module read one byte past its buffer -- on the camera that is not "a bad value", it is a reset.
echo "build_nav_store.sh: [6/6] memory safety (ASan + UBSan, host build only)"
asan=$(ls "$NOVA"/tools/llvm/bin/libclang_rt.asan_dynamic-x86_64.dll 2>/dev/null | head -1)
if [ -n "$asan" ] && clang -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer $INC_SRC \
        --ld-path="$ldpath" nav_store.c test_nav_store.c \
        -o "$OUT/test_nav_store_asan.exe" 2> "$OUT/asan-build.log"; then
  cp "$asan" "$OUT/"
  rm -rf "$OUT/card_asan"
  if NAV_CARD="$OUT/card_asan" "$OUT/test_nav_store_asan.exe" > "$OUT/test_nav_store_asan.log" 2>&1; then
    pass "ASan+UBSan clean: $(grep -E '^[0-9]+ assertions' "$OUT/test_nav_store_asan.log" | tr '\n' ' ')"
  else
    fail "ASan+UBSan reported a problem (see out/test_nav_store_asan.log)"
    tail -30 "$OUT/test_nav_store_asan.log" | sed 's/^/  /'
  fi
else
  echo "  [SKIP] no ASan runtime next to clang; the assertions above still ran, the fuzz run is"
  echo "         uninstrumented. Nothing is claimed about memory safety in this build."
fi

echo ""
if [ "$BAD" -ne 0 ]; then
  echo "build_nav_store.sh: [FAIL] $BAD gate(s) failed" >&2
  exit 1
fi
echo "build_nav_store.sh: [PASS] all gates -- nav_store is payload-legal and its host assertions hold"
echo "  artefact: port/gx9/navlib/out/  (nothing outside navlib was written)"
