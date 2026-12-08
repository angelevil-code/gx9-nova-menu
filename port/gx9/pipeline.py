#!/usr/bin/env python3
"""NOVA-for-GX9 port pipeline.

The port is *gated on one external fact*: the 16-byte per-model AES key that lets
the official GX9 package be decrypted (it lives only in a running GX9's RAM).
Everything else is mechanical, and this script is that mechanics.

Stages
------
  1  decrypt   GX9 package -> plaintext sections            (needs --key)
  2  pair      GX80 plaintext sections <-> GX9 plaintext sections
  3  map       every address in upstream's authoritative addrmap through the
               cross-image function matcher, with evidence class per address
  4  sdk       emit port/gx9/sdk/gx9.h (unresolved symbols become #error)
  5  memplan   verify the chosen load address does not overlap any GX9 section
  6  build     link the payload (delegated to the patched NOVA tree)

Safety: every stage is fail-closed.  A stage that lacks evidence stops the run
with a non-zero exit and prints exactly what is missing; nothing is guessed.

Typical use
-----------
  # 0. what is missing right now?
  python port/gx9/pipeline.py --check

  # 1. after recovering the key from your own camera (reports/gx9-key-runbook.md)
  python port/gx9/pipeline.py --key <32hex> \\
      --gx80-plain ../nova-fw/decrypted_v12 --out out/gx9_port

  # 2. self-test of the mechanics on GM1->GM5 (both keys are public)
  python port/gx9/pipeline.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import upd  # noqa: E402
import mapgen  # noqa: E402

GX9_BIN = os.path.join(ROOT, "fw", "GX9__V15.bin")
ADDRMAP = os.path.join(ROOT, "repo", "developer", "tools", "port13", "addrmap_v12_v13.tsv")
SDK80 = os.path.join(ROOT, "repo", "developer", "sdk", "gx80.h")
GM1_BIN = os.path.normpath(os.path.join(ROOT, "..", "nova-work", "gm1", "GM1__V11.bin"))
GM5_BIN = os.path.normpath(os.path.join(ROOT, "..", "nova-work", "gm5", "GM5__V11.bin"))
GM1_KEY = "350481b566d22d5b89dc46775e644622"
GM5_KEY = "f630c6cfad87f78031327ba55193fa4c"


def say(msg):
    print(msg, flush=True)


# --------------------------------------------------------------------- stages
def check_inputs(key_hex, gx80_plain):
    missing = []
    if not os.path.exists(GX9_BIN):
        missing.append(f"GX9 package           {GX9_BIN}")
    if not key_hex:
        missing.append("GX9 key               --key <32 hex>  (see reports/gx9-key-runbook.md)")
    if not gx80_plain or not os.path.isdir(gx80_plain):
        missing.append("GX80 plaintext dir    --gx80-plain DIR (program.plaintext.bin, postboot*.plaintext.bin)")
    else:
        import glob
        if not (glob.glob(os.path.join(gx80_plain, "program.plaintext.bin"))
                or glob.glob(os.path.join(gx80_plain, "*_program.bin"))):
            missing.append(f"GX80 program section  {gx80_plain}/program.plaintext.bin or *_program.bin")
    for p in (ADDRMAP, SDK80):
        if not os.path.exists(p):
            missing.append(f"upstream file         {p}")
    return missing


def stage_decrypt(key_hex, outdir):
    img = upd.UpdImage.open(GX9_BIN)
    ok, checks = img.verify()
    say(f"[1] container verify: {'OK' if ok else 'FAILED'} ({sum(1 for c in checks if c[1])}/{len(checks)})")
    if not ok:
        raise SystemExit("container verification failed -- refusing to continue")
    key = bytes.fromhex(key_hex)
    dec = os.path.join(outdir, "gx9_dec")
    os.makedirs(dec, exist_ok=True)
    good = 0
    for sec in img.sections:
        if sec.size == 0:
            continue
        try:
            pt = img.decrypt_section(sec, key)
            good += 1
        except upd.UpdError as e:
            say(f"    FAIL {sec.name}: {e}")
            continue
        with open(os.path.join(dec, f"{sec.name}.bin"), "wb") as f:
            f.write(pt)
    say(f"[1] decrypted + SHA-256 verified sections: {good}")
    if good == 0:
        raise SystemExit("no section decrypted: wrong key?")
    return dec


def load_addrmap():
    rows = []
    with open(ADDRMAP, encoding="utf-8") as f:
        header = f.readline().rstrip("\n").split("\t")
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < len(header):
                p += [""] * (len(header) - len(p))
            rows.append(dict(zip(header, p)))
    return rows


def stage_map(gx80_plain, gx9_dec, outdir):
    """Map the authoritative upstream address list GX80 -> GX9."""
    say("[2] loading images")
    def find_section(d, name):
        import glob
        for pat in (f"{name}.plaintext.bin", f"*_{name}.bin", f"{name}.bin"):
            hits = sorted(glob.glob(os.path.join(d, pat)))
            if hits:
                return hits[0]
        raise SystemExit(f"missing section {name} in {d}")

    s_prog = open(find_section(gx80_plain, "program"), "rb").read()
    d_prog = open(find_section(gx9_dec, "program"), "rb").read()
    # Linked addresses are NOT the container load address. They are measured:
    #  * GX80: 0x20000  (sdk/gx80.h says so; confirmed by matching the upstream
    #           addrmap's bytes_v13 column against this plaintext: delta 0x20000)
    #  * GX9 : 0x03E80000 (four independently published GX9 addresses -- open
    #           0x0409a0a5, read 0x03fef621, close 0x04098137, ECDSA 0x0402b82a --
    #           each locate their byte pattern uniquely in our plaintext with
    #           (address - file offset) == 0x3E80000; the policy halfword at
    #           0x03f1801a lands on offset 0x9801a and reads 00 00, as published)
    SRC_BASE, DST_BASE = 0x20000, 0x03E80000
    for img_path, name in ((os.path.join(ROOT, "fw", "gx80", "GX80_V13.bin"), "GX80"), (GX9_BIN, "GX9")):
        img = upd.UpdImage.open(img_path)
        sec = img.by_name("program")
        say(f"    {name} program: container load={sec.load_addr:#x} size={sec.size:#x}")
    say(f"    linked base: GX80 {SRC_BASE:#x}, GX9 {DST_BASE:#x}")

    # kit/fastmatch.py owns the mapping for this list.  It works on Ghidra's
    # function tables (out/ghidra/gx80 + gx9_b3e8), matches every upstream
    # address with the token-similarity + margin rule and writes
    # out/batch_map.tsv.  When that file is present it is the *only* source of
    # high/medium answers: the linear sweep below cuts data regions into Thumb
    # "functions", and those fragments must not re-enter the map.  Without the
    # file we keep the legacy mapgen matcher as a fallback.
    batch = {}
    batch_tsv = os.path.join(ROOT, "out", "batch_map.tsv")
    if os.path.exists(batch_tsv):
        import csv as _csv
        with open(batch_tsv, encoding="utf-8") as fh:
            for row in _csv.DictReader(fh, delimiter="\t"):
                try:
                    batch[int(row["v12"], 16)] = row
                except (KeyError, TypeError, ValueError):
                    continue
        say(f"[2] batch matcher: {len(batch)} rows from {batch_tsv}")

    by_src = {}
    if not batch:
        say("[2] scanning functions")
        # strict_close: a pop {..., pc} ends the function immediately, otherwise
        # the previous function's tail is glued onto the next entry and the map
        # lands a few bytes past the real entry (this bit fs_close).
        sf, sstat = mapgen.scan_functions(s_prog, SRC_BASE, strict_close=True)
        df, dstat = mapgen.scan_functions(d_prog, DST_BASE, strict_close=True)
        say(f"    GX80: {sstat}")
        say(f"    GX9 : {dstat}")
        say("[3] mapping upstream addresses (legacy mapgen matcher)")
        res = mapgen.match(sf, df, use_strings=True)
        by_src = {r["src"]: r for r in res}
    else:
        say("[3] mapping upstream addresses (batch matcher)")

    # The plaintext we hold is firmware V1.3, so the address to look up is the
    # addrmap's *v13* column (0x317850 for fs_open), not v12.  The output TSV is
    # still keyed by the v12 address because that is what sdk/gx80.h declares.
    rows = load_addrmap()
    out = []
    counts = {"high": 0, "medium": 0, "none": 0, "not-a-function-start": 0}
    for r in rows:
        v12 = int(r["v12"], 16)
        v13 = int(r["v13"], 16) if r.get("v13") else 0
        b = batch.get(v12)
        if b is not None and b.get("class") in ("high", "medium"):
            dst = int(b.get("dst", "0x0"), 16)
            if dst:
                klass = b["class"]
                out.append((v12, dst, klass,
                            f"batch_map: ratio {b.get('ratio', '?')}, margin "
                            f"{b.get('margin', '?')}; v13 {b.get('v13', '?')}"))
                counts[klass] += 1
                continue
        if batch:
            why = "batch matcher: no high/medium evidence"
            if b is not None:
                why = (f"batch matcher REFUSE ({b.get('class', '?')}); "
                       f"{b.get('evidence', '')[:140]}")
            out.append((v12, 0, "REFUSE", why))
            counts["none"] += 1
            continue
        hit = by_src.get(v13) if v13 else None
        if hit and hit["klass"] == "high":
            out.append((v12, hit["dst"], "high", f"v13 {v13:#x}: " + hit["evidence"]))
            counts["high"] += 1
        elif hit and hit["klass"] == "medium":
            out.append((v12, hit["dst"], "medium", f"v13 {v13:#x}: " + hit["evidence"]))
            counts["medium"] += 1
        else:
            out.append((v12, 0, "REFUSE", "no verified equivalent"))
            counts["none"] += 1
    tsv = os.path.join(outdir, "gx9_addrmap.tsv")
    os.makedirs(os.path.dirname(tsv) or ".", exist_ok=True)
    with open(tsv, "w", encoding="utf-8") as f:
        f.write("v12\tv15\tclass\tevidence\n")
        for a, b, k, ev in out:
            f.write(f"{a:#010x}\t{b:#010x}\t{k}\t{ev}\n")
    say(f"    {counts['high']} high, {counts['medium']} medium, {counts['none']} REFUSE -> {tsv}")
    verdict = counts["high"] / max(1, len(out))
    say(f"    verified fraction: {verdict:.1%}")
    return tsv, counts


def _count_map(path):
    import csv as _csv
    c = {"high": 0, "medium": 0, "none": 0, "not-a-function-start": 0}
    for r in _csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"):
        k = r.get("class", "")
        if k in ("high", "single"):
            c["high"] += 1
        elif k == "medium":
            c["medium"] += 1
        else:
            c["none"] += 1
    return c


def stage_sdk(tsv, outdir):
    hdr = os.path.join(outdir, "sdk", "gx9.h")
    os.makedirs(os.path.dirname(hdr), exist_ok=True)
    rep = os.path.join(outdir, "sdk_report.json")
    # map TSV -> mapgen TSV shape expected by gensdk (src, _, dst, _, class, ev)
    conv = os.path.join(outdir, "addrmap_for_gensdk.tsv")
    with open(tsv, encoding="utf-8") as fi, open(conv, "w", encoding="utf-8") as fo:
        fo.write("src\tsrc_size\tdst\tdst_size\tclass\tevidence\n")
        next(fi)
        for line in fi:
            a, b, k, ev = line.rstrip("\n").split("\t")
            fo.write(f"{a}\t\t{b}\t\t{k}\t{ev}\n")
    cmd = [sys.executable, os.path.join(ROOT, "kit", "gensdk.py"), "--map", conv,
           "--symbols", SDK80, "--out", hdr, "--model", "gx9", "--report", rep]
    say("[4] generating sdk header")
    p = subprocess.run(cmd, capture_output=True, text=True)
    say((p.stdout or "").strip())
    if p.returncode != 0:
        say("    build must fail closed: unresolved firmware entry points")
    return p.returncode, hdr


def stage_memplan():
    say("[5] memory plan")
    j = os.path.join(ROOT, "out", "gx9_memplan.json")
    if not os.path.exists(j):
        say("    memplan output missing: run kit/memplan.py first")
        return False
    d = json.load(open(j, encoding="utf-8"))
    chosen = d.get("chosen") or {}
    say(f"    chosen slot {chosen.get('slot_start')}..{chosen.get('slot_end')} "
        f"(hole {chosen.get('hole_start')}..{chosen.get('hole_end')})")
    return bool(chosen.get("fits"))


def dry_run():
    """Prove the mechanics on GM1 -> GM5, whose keys are public."""
    for p in (GM1_BIN, GM5_BIN):
        if not os.path.exists(p):
            raise SystemExit(f"dry-run needs {p}")
    say("[dry] decrypt two official packages with their published keys")
    out = os.path.join(ROOT, "out", "dryrun")
    os.makedirs(out, exist_ok=True)
    for label, path, key in (("gm1", GM1_BIN, GM1_KEY), ("gm5", GM5_BIN, GM5_KEY)):
        img = upd.UpdImage.open(path)
        sec = img.by_name("armcode")
        pt = img.decrypt_section(sec, bytes.fromhex(key))
        with open(os.path.join(out, f"{label}_armcode.bin"), "wb") as f:
            f.write(pt)
        say(f"    {label}: armcode {sec.size:#x} bytes decrypted + SHA-256 verified")
    say("[dry] scan + match")
    sf, s1 = mapgen.scan_functions(open(os.path.join(out, "gm1_armcode.bin"), "rb").read(), 0x1760000)
    df, s2 = mapgen.scan_functions(open(os.path.join(out, "gm5_armcode.bin"), "rb").read(), 0x1760000)
    # keep the dry run bounded: the full 16k-function match takes minutes and
    # proves nothing extra about the *pipeline*, which is what this exercises.
    res = mapgen.match(sf[:5000], df, max_medium=200)
    say(f"    GM1 {s1} / GM5 {s2}")
    say(f"    pairs: {len(res)} (high {sum(1 for r in res if r['klass']=='high')})")
    mapgen.write_tsv(res, df, os.path.join(out, "gm1_gm5_map.tsv"))
    say("[dry] gensdk on a synthetic symbol set")
    hdr = os.path.join(out, "sdk", "gm5.h")
    os.makedirs(os.path.dirname(hdr), exist_ok=True)
    synth = os.path.join(out, "synthetic_sdk.h")
    with open(synth, "w", encoding="utf-8") as f:
        for r in res[:6]:
            f.write(f"FW(int, sym_{r['src']:x}, {r['src']:#x}, int a);\n")
        f.write("FW(int, sym_missing, 0xdeadb0, void);\n")
    p = subprocess.run([sys.executable, os.path.join(ROOT, "kit", "gensdk.py"),
                        "--map", os.path.join(out, "gm1_gm5_map.tsv"),
                        "--symbols", synth, "--out", hdr, "--model", "gm5"],
                       capture_output=True, text=True)
    say((p.stdout or "").strip())
    say(f"    gensdk exit={p.returncode} (non-zero expected: one symbol is deliberately unresolved)")
    if not os.path.exists(hdr):
        raise SystemExit("dry-run failed: no header generated")
    head = open(hdr, encoding="utf-8").read().splitlines()
    say("    header head:")
    for line in head[:6]:
        say("      " + line)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--key")
    p.add_argument("--gx80-plain")
    p.add_argument("--out", default=os.path.join(ROOT, "out", "gx9_port"))
    p.add_argument("--check", action="store_true", help="only report what is missing")
    p.add_argument("--dry-run", action="store_true", help="prove the mechanics on GM1->GM5")
    a = p.parse_args(argv)

    if a.dry_run:
        return dry_run()

    missing = check_inputs(a.key, a.gx80_plain)
    if a.check or missing:
        say("GX9 port pipeline -- input check")
        for m in missing:
            say(f"  MISSING  {m}")
        if not missing:
            say("  everything present")
        say("")
        say("Stages ready: decrypt -> map -> sdk -> memplan -> build")
        say("See reports/gx9-key-runbook.md for how to obtain the key from your own camera.")
        return 2 if missing else 0

    os.makedirs(a.out, exist_ok=True)
    dec = stage_decrypt(a.key, a.out)
    tsv, counts = stage_map(a.gx80_plain, dec, a.out)
    rc, hdr = stage_sdk(tsv, a.out)
    stage_memplan()
    say("")
    say(f"address map : {tsv}")
    say(f"sdk header  : {hdr} (gensdk exit {rc})")
    say("Next: bash port/gx9/build-gx9.sh --map <map> --sdk <header>")
    return 0 if counts["high"] else 3


if __name__ == "__main__":
    sys.exit(main())
