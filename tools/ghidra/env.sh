#!/bin/sh
# NOVA-GX9 decompilation environment.   usage:  . tools/ghidra/env.sh
#
# What this puts in the environment (see reports/ghidra.md for the full story):
#   JAVA_HOME   tools/ghidra/jdk                     = Microsoft OpenJDK 21.0.13.1 LTS
#   GHIDRA_HOME tools/ghidra/ghidra_12.1.4_PUBLIC    = Ghidra 12.1.4 PUBLIC
#   GHIDRA_HEADLESS_MAXMEM 6G                        heap for analyzeHeadless (default 2G)
#
# Then:
#   tools/ghidra/import.sh gx80 out/gx80_dec/03_program.bin 0x20000 0x20000 0x20088 T:0x20090
#   tools/ghidra/import.sh gx9  out/gx9_dec/03_program.bin  0x04000000 0x04000000 0x0400008c T:0x04000094

_hg=$(cd "$(dirname "${BASH_SOURCE:-$0}")" && pwd)
export NOVA_GHIDRA_ROOT="$_hg"
export JAVA_HOME="${NOVA_JAVA_HOME:-$_hg/jdk}"
export GHIDRA_HOME="${NOVA_GHIDRA_HOME:-$(ls -d "$_hg"/ghidra_*_PUBLIC 2>/dev/null | sort -V | tail -1)}"
export GHIDRA_HEADLESS_MAXMEM="${NOVA_GHIDRA_MAXMEM:-6G}"

case ":$PATH:" in
  *":$JAVA_HOME/bin:"*) ;;
  *) PATH="$JAVA_HOME/bin:$PATH" ;;
esac
export PATH

if [ -x "$JAVA_HOME/bin/java.exe" ] || [ -x "$JAVA_HOME/bin/java" ]; then
  : "${NOVA_QUIET=1}"
  [ "$NOVA_QUIET" = 1 ] || "$JAVA_HOME/bin/java.exe" -version 2>&1 | head -1
else
  echo "env.sh: no JDK at $JAVA_HOME — headless Ghidra will not run" >&2
fi
if [ -z "${GHIDRA_HOME:-}" ] || [ ! -x "$GHIDRA_HOME/support/analyzeHeadless" ]; then
  echo "env.sh: no analyzeHeadless under $_hg — Ghidra install missing?" >&2
fi
