#!/bin/sh
# build_nav_pages.sh -- host test of the navigation page model (port/gx9/navlib/nav_pages.c).
#
# This module is data only: it is NOT linked into a payload and does not touch the camera, so the
# build is a plain host compile.  The script builds the model twice and runs both:
#
#   1. the default build      -- carries the real upstream help paragraphs (longest 146 bytes)
#   2. -DNAV_HELP_CAP=40      -- strict build: every string the module can return is <= 40 bytes,
#                               the long help texts simply report as "no help"
#
# Options (environment):
#   CC=<compiler>      force the compiler (default: cc, gcc, clang, then LLVM's clang on Windows)
#   NAV_KEEP=1         keep the build directory and print its path (default: temp dir, removed)
#   CFLAGS="..."       replace the default "-std=c99 -O2 -Wall -Wextra -Werror -pedantic"
#
# Exit status: 0 = both builds compiled and both test runs passed, 1 = anything failed.
set -u

cd "$(dirname "$0")" || exit 1
SRC_DIR=$(pwd)
OUT=${TMPDIR:-/tmp}/navpages.$$
SUFFIX=""
case "$(uname -s 2>/dev/null)" in
    MINGW*|MSYS*|CYGWIN*) SUFFIX=".exe" ;;
esac

# ------------------------------------------------------------------ compiler
if [ -z "${CC:-}" ]; then
    for c in cc gcc clang clang-18 clang-17; do
        if command -v "$c" >/dev/null 2>&1; then CC=$c; break; fi
    done
fi
if [ -z "${CC:-}" ] && [ -x "/c/Program Files/LLVM/bin/clang.exe" ]; then
    CC="/c/Program Files/LLVM/bin/clang.exe"
fi
if [ -z "${CC:-}" ]; then
    echo "build_nav_pages.sh: no C compiler found (set CC=/path/to/cc)" >&2
    exit 1
fi

CFLAGS=${CFLAGS:--std=c99 -O2 -Wall -Wextra -Werror -pedantic}
mkdir -p "$OUT" || exit 1
cleanup() { [ "${NAV_KEEP:-0}" = "1" ] || rm -rf "$OUT"; }
trap cleanup EXIT INT TERM

echo "compiler: $CC"
echo "sources : $SRC_DIR/nav_pages.c $SRC_DIR/test_nav_pages.c"
echo "build   : $OUT"
echo

build_and_run() {           # $1 = output name, $2 = extra flags (may be empty)
    out="$OUT/$1$SUFFIX"
    # shellcheck disable=SC2086
    if ! "$CC" $CFLAGS $2 -I"$SRC_DIR" -o "$out" \
            "$SRC_DIR/nav_pages.c" "$SRC_DIR/test_nav_pages.c"; then
        echo "BUILD FAILED: $1 ($2)" >&2
        return 1
    fi
    echo "---- $1 $2 ----"
    "$out"
    rc=$?
    if [ $rc -ne 0 ]; then
        echo "TEST FAILED: $1 (exit $rc)" >&2
        return 1
    fi
    echo
    return 0
}

status=0
build_and_run test_nav_pages "" || status=1
build_and_run test_nav_pages_strict "-DNAV_HELP_CAP=40" || status=1

if [ $status -ne 0 ]; then
    echo "RESULT: FAILED" >&2
    exit 1
fi

echo "RESULT: ok -- both builds passed."
[ "${NAV_KEEP:-0}" = "1" ] && echo "kept: $OUT"
exit 0
