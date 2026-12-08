#!/usr/bin/env python3
"""test_i18n_pack.py -- build and run the host test of the payload's REAL i18n layer.

    python port/gx9/nova_ui/test_i18n_pack.py

What it proves (18 assertions, all on the actual card file out/cjk/NOVALANG.BIN):
  * the NLNG directory -> LBLK block -> id table / text pool / glyph packs parse without overrun,
  * tr() returns the translation for a string that IS in the pack, and the *same pointer* for one
    that is not (numbers, film names, a changed English line must pass through),
  * i18n_glyph() serves only the packed fonts and only cp >= 0x100, honours upstream's
    F_MDB -> F_MD / F_XL -> F_LG borrowing, and returns 0 (draw '?') where no pack exists,
  * with the file absent everything degrades to exactly the English stub ui_i18n.c.

Why a host build rather than unicorn: the parsing is pure C over a byte buffer, and the project
already tests payload C this way (nova_min/build_min.sh step 5).  The C compiled here is the same
file the ARM build uses; only the four card primitives are re-implemented over stdio.

The ARM artefact itself is built by build_ui_zh.sh, whose static gates cover ABI/loadability,
upstream sha256, forbidden constants, the 1 MiB limit and the _end bound.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
ENV = os.path.join(ROOT, "tools", "env.sh")
OUT = os.path.join(ROOT, "out", "i18ntest")
EXE = os.path.join(OUT, "i18n_test.exe")
PACK = os.path.join(ROOT, "out", "cjk", "NOVALANG.BIN")


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, cwd=ROOT, **kw)


def main():
    if not os.path.exists(PACK):
        print(f"missing {PACK} -- build it with:\n"
              f"  python port/gx9/cjk/make_zh.py\n"
              f"  python port/gx9/cjk/mklang.py out/cjk/NOVALANG.BIN")
        return 2
    os.makedirs(OUT, exist_ok=True)

    # same host-link recipe as nova_min/build_min.sh: this box's ld.lld must be reached through a
    # Windows path (cygpath -m), otherwise clang fails with "Couldn't execute program ... ld.lld".
    lld = subprocess.run(["cygpath", "-m", os.path.join(ROOT, "tools", "llvm", "bin", "ld.lld.exe")],
                         capture_output=True, text=True).stdout.strip()
    ldarg = [f"--ld-path={lld}"] if lld else []

    # source the same environment the ARM builds use (puts clang/llvm on PATH)
    clang = os.path.join(ROOT, "tools", "llvm", "bin", "clang.exe")
    if not os.path.exists(clang):
        clang = "clang"

    cmd = [clang, "-O1", "-w",
           "-I", os.path.join(ROOT, "repo", "developer", "src"),
           "-I", HERE, *ldarg,
           os.path.join(HERE, "i18n_pack.c"),
           os.path.join(HERE, "i18n_pack_host.c"),
           "-o", EXE]
    r = sh(cmd)
    if r.returncode != 0:
        print("compile failed:\n" + (r.stderr or r.stdout))
        return 1

    rr = subprocess.run([EXE], capture_output=True, cwd=ROOT,
                        encoding="utf-8", errors="replace")
    out = (rr.stdout or "") + (rr.stderr or "")
    print(out.replace("\r\n", "\n").rstrip())
    return rr.returncode


if __name__ == "__main__":
    sys.exit(main())
