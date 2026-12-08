#!/usr/bin/env python3
"""SDK generator test: unresolved firmware entry points must fail the build.

This is the guard that stops a half-finished GX9 port from producing a payload
that jumps to a wrong address inside someone's camera.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GEN = os.path.join(ROOT, "kit", "gensdk.py")

fails = 0


def check(name, cond, detail=""):
    global fails
    if not cond:
        fails += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def run(map_tsv, syms, out, extra=()):
    with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as f:
        f.write("src\tsrc_size\tdst\tdst_size\tclass\tevidence\n")
        for line in map_tsv:
            f.write(line + "\n")
        mpath = f.name
    with tempfile.NamedTemporaryFile("w", suffix=".h", delete=False, encoding="utf-8") as f:
        for line in syms:
            f.write(line + "\n")
        spath = f.name
    p = subprocess.run([sys.executable, GEN, "--map", mpath, "--symbols", spath,
                        "--out", out, "--model", "gx9", *extra],
                       capture_output=True, text=True)
    return p


def main():
    outdir = tempfile.mkdtemp()
    out = os.path.join(outdir, "gx9.h")

    syms = [
        "FW(int, fs_open, 0x31777c, fs_file *f, const char *path, int mode, int access);",
        "FW(int, fs_read, 0x317888, fs_file *f, void *buf, u32 len);",
        "FW(int, missing_sym, 0x399999, void);",
    ]

    # Case A: one symbol absent from the map -> must exit non-zero and #error.
    p = run(["0x31777c\t\t0x351000\t\thigh\tunique body hash abc",
             "0x317888\t\t0x351100\t\thigh\tunique body hash def"], syms, out)
    check("unresolved symbol -> non-zero exit", p.returncode != 0, f"exit {p.returncode}")
    text = open(out, encoding="utf-8").read()
    check("unresolved symbol is a compile error", '#error "gx9 unresolved: missing_sym' in text)
    check("resolved symbols carry new addresses", "0x351000" in text and "0x351100" in text)

    # Case B: a 'medium' class row must NOT be accepted as a real address.
    p = run(["0x31777c\t\t0x351000\t\tmedium\ttoken similarity 0.95",
             "0x317888\t\t0x351100\t\thigh\tunique body hash def"], syms[:2], out)
    check("medium class rejected", p.returncode != 0, f"exit {p.returncode}")
    check("medium row keeps the build closed", "#error" in open(out, encoding="utf-8").read())

    # Case C: everything high -> exit 0 and a usable header.
    p = run(["0x31777c\t\t0x351000\t\thigh\tunique body hash abc",
             "0x317888\t\t0x351100\t\thigh\tunique body hash def"], syms[:2], out)
    check("complete map -> exit 0", p.returncode == 0, f"exit {p.returncode}")
    check("header is emitted", os.path.exists(out) and "0x351000" in open(out, encoding="utf-8").read())

    # Case D: the generated header must compile (only if the ARM toolchain is present).
    clang = os.path.join(ROOT, "tools", "llvm", "bin", "clang.exe")
    if not os.path.exists(clang):
        clang = os.path.join(ROOT, "tools", "llvm", "bin", "clang")
    if os.path.exists(clang):
        tu = os.path.join(outdir, "tu.c")
        with open(tu, "w", encoding="utf-8") as f:
            f.write('#include "gx9.h"\nint f(void){ return fs_open(0,0,0,0); }\n')
        p = subprocess.run([clang, "--target=armv7a-none-eabi", "-mthumb", "-c", "-O2",
                            "-I", outdir, tu, "-o", os.path.join(outdir, "tu.o")],
                           capture_output=True, text=True)
        check("generated header compiles", p.returncode == 0,
              (p.stderr or "").strip().splitlines()[-1] if p.returncode else "")
    else:
        print("[SKIP] ARM toolchain not installed")

    print(f"\n{'PASS' if fails == 0 else 'FAIL'} -- {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
