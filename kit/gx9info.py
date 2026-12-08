#!/usr/bin/env python3
"""gx9info -- Panasonic Lumix UPD container tool (GX9 / GX80 / GX8 / GM5 / GM1 ...).

Commands
--------
  info     <bin>                     header + section table
  verify   <bin>                     container invariants + plaintext-section digests
  sections <bin> --out DIR           extract raw (still encrypted) sections
  decrypt  <bin> --key HEX --out DIR decrypt every encrypted section, verify SHA-256
  selftest [--gm5 PATH] [--gm1 PATH] self-checks (FIPS vector, real-firmware decrypt)

Environment can supply the key instead of --key: GX9_FW_KEY=<32 hex chars>.

Why a key is needed: the GX9 package encrypts each section with 5-round
AES-128-CBC under a per-model key that lives only in the camera's RAM.  Without
that key the container can be parsed and verified, but not read.  See
reports/gx9-key-runbook.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aes5  # noqa: E402
import upd as U  # noqa: E402

DEFAULT_GM5 = os.environ.get(
    "GM5_BIN",
    os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "..", "nova-work", "gm5", "GM5__V11.bin")))
DEFAULT_GM1 = os.environ.get(
    "GM1_BIN",
    os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "..", "nova-work", "gm1", "GM1__V11.bin")))
GM5_KEY = "f630c6cfad87f78031327ba55193fa4c"
GM1_KEY = "350481b566d22d5b89dc46775e644622"


def cmd_info(a):
    img = U.UpdImage.open(a.bin)
    s = U.summary(img)
    print(f"file      : {s['file']}")
    print(f"size      : {s['size']:,} bytes  sha256 {s['sha256']}")
    print(f"model     : {s['model']}   firmware {s['fw']}   hashMode={s['hash_mode']} encMode={s['enc_mode']}")
    print(f"sections  : {s['sections']}  ({s['encrypted']} encrypted, {s['plaintext']} plaintext)")
    print()
    print(f"{'#':>2} {'name':<12} {'file off':>10} {'size':>10} {'load':>10} {'t':>2} {'iv':<32} digest")
    for sec in img.sections:
        print(f"{sec.index:>2} {sec.name:<12} {sec.file_off:#10x} {sec.size:#10x} "
              f"{sec.load_addr:#10x} {sec.type:>2} {sec.iv.hex():<32} {sec.sha256.hex()[:16]}…")
    return 0


def cmd_verify(a):
    img = U.UpdImage.open(a.bin)
    ok, checks = img.verify()
    for cid, good, detail in checks:
        print(f"[{'PASS' if good else 'FAIL'}] {cid:22s} {detail}")
    total = len(checks)
    good = sum(1 for c in checks if c[1])
    print(f"\n{good}/{total} checks passed -> {'OK' if ok else 'FAILED'}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"file": a.bin, "ok": ok,
                       "checks": [{"id": c[0], "ok": c[1], "detail": c[2]} for c in checks]},
                      f, ensure_ascii=False, indent=1)
    return 0 if ok else 1


def cmd_sections(a):
    img = U.UpdImage.open(a.bin)
    os.makedirs(a.out, exist_ok=True)
    for sec in img.sections:
        p = os.path.join(a.out, f"{sec.index:02d}_{sec.name}.bin")
        with open(p, "wb") as f:
            f.write(img.raw_bytes(sec))
        print(f"{p}  {sec.size:#x} bytes  type={sec.type}")
    return 0


def _key(a):
    k = a.key or os.environ.get("GX9_FW_KEY")
    if not k:
        raise SystemExit("need --key <32 hex chars> (or GX9_FW_KEY); see reports/gx9-key-runbook.md")
    k = k.strip().lower()
    if len(k) != 32:
        raise SystemExit(f"key must be 32 hex chars, got {len(k)}")
    return bytes.fromhex(k)


def cmd_decrypt(a):
    img = U.UpdImage.open(a.bin)
    key = _key(a)
    os.makedirs(a.out, exist_ok=True)
    ok = fail = 0
    for sec in img.sections:
        if sec.size == 0:
            open(os.path.join(a.out, f"{sec.index:02d}_{sec.name}.bin"), "wb").close()
            continue
        try:
            pt = img.decrypt_section(sec, key)
            ok += 1
            tag = "MATCH"
            with open(os.path.join(a.out, f"{sec.index:02d}_{sec.name}.bin"), "wb") as f:
                f.write(pt)
        except U.UpdError as e:
            fail += 1
            tag = "FAIL "
            print(f"  ! {e}")
        print(f"{sec.index:>2} {sec.name:<12} {sec.size:#10x} {tag}")
    print(f"\n{ok}/{ok + fail} sections decrypted and SHA-256 verified")
    return 0 if fail == 0 else 1


def cmd_selftest(a):
    ok = True
    print("== 5-round AES-128-CBC core")
    ok &= aes5.selftest()

    for label, path, key in (("GM5", a.gm5, GM5_KEY), ("GM1", a.gm1, GM1_KEY)):
        print(f"\n== real firmware: {label} ({path})")
        if not os.path.exists(path):
            print("  SKIP: file not present")
            continue
        img = U.UpdImage.open(path)
        vok, checks = img.verify()
        good = sum(1 for c in checks if c[1])
        print(f"  container verify: {good}/{len(checks)} -> {'OK' if vok else 'FAILED'}")
        ok &= vok
        n = 0
        for sec in img.sections:
            if sec.size == 0:
                continue
            if not sec.encrypted:
                continue
            try:
                img.decrypt_section(sec, bytes.fromhex(key))
                n += 1
            except U.UpdError:
                print(f"  FAIL {sec.name}")
                ok = False
        print(f"  encrypted sections decrypted + SHA-256 verified: {n}")
    print(f"\nselftest -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("info"); q.add_argument("bin"); q.set_defaults(func=cmd_info)
    q = sub.add_parser("verify"); q.add_argument("bin"); q.add_argument("--json"); q.set_defaults(func=cmd_verify)
    q = sub.add_parser("sections"); q.add_argument("bin"); q.add_argument("--out", required=True); q.set_defaults(func=cmd_sections)
    q = sub.add_parser("decrypt"); q.add_argument("bin"); q.add_argument("--key"); q.add_argument("--out", required=True); q.set_defaults(func=cmd_decrypt)
    q = sub.add_parser("selftest"); q.add_argument("--gm5", default=DEFAULT_GM5); q.add_argument("--gm1", default=DEFAULT_GM1); q.set_defaults(func=cmd_selftest)

    a = p.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
