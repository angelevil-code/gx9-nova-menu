#!/bin/sh
# NOVA-GX9 local build environment.   usage:  . tools/env.sh
#
# What this puts on PATH (see reports/toolchain.md for the full story):
#   tools/llvm/bin   clang / ld.lld / llvm-objcopy / llvm-nm / llvm-objdump
#                    = llvm-mingw-20261202 (clang 23.1.7 + lld 23.1.7), a self-contained
#                      cross LLVM: no admin install, no MSVC dependency, all backends incl. ARM.
#
# Why llvm-mingw and not the LLVM.LLVM winget package: the winget package is an NSIS
# installer that needs an interactive/UAC elevation and stalled in this session; the
# llvm-mingw zip is relocatable and identical in version (23.1.7). Both accept
# --target=armv7a-none-eabi. Nothing else in the project depends on the difference.
#
# Also exported:
#   PY       python (build.sh defaults to `python3`, which does not exist on this box)
#   NOVA_TOOLS / NOVA_LLVM   absolute paths for scripts

_nova_tools=$(cd "$(dirname "${BASH_SOURCE:-$0}")" && pwd)
export NOVA_TOOLS="$_nova_tools"
# NOVA_LLVM 可外部覆盖：仓库不发布 736 MB 的 llvm-mingw，干净克隆请自己装一份
# （clang + ld.lld + llvm-objcopy，需 ARM 后端），并 export NOVA_LLVM=/path/to/llvm
if [ -z "${NOVA_LLVM:-}" ]; then NOVA_LLVM="$_nova_tools/llvm"; fi
export NOVA_LLVM

case ":$PATH:" in
  *":$NOVA_LLVM/bin:"*) ;;
  *) PATH="$NOVA_LLVM/bin:$PATH" ;;
esac
export PATH

# python3 is absent on this Windows box; build.sh calls `$PY` and defaults it to python3.
export PY="${PY:-python}"

# Sanity check, loud but non-fatal (env.sh may be sourced by a wrapper that does not care).
if command -v clang >/dev/null 2>&1; then
  : "${NOVA_QUIET=1}"
  [ "$NOVA_QUIET" = 1 ] || clang --version | head -1
else
  echo "env.sh: clang not found under $NOVA_LLVM/bin — toolchain missing?" >&2
fi
