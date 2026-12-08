#!/usr/bin/env python3
"""bench_flight.py -- prepare an SD card for one bench flight, and only the files that flight needs.

Why this exists
---------------
Each flight swaps one payload on the card.  Copying over yesterday's card is not enough, because:

  * a stale CFG is *read by the payload* -- e.g. a `HOOKDRAW.CFG` with DRAW=1 left over from L2 makes
    the L1 run paint the screen, and L1's whole acceptance criterion is "the screen does not change";
  * a stale .LOG is *read by me* -- the round's verdict must come from the log that this flight wrote,
    not from one left on the card by an earlier run.

So the card root must contain exactly the files of the package being flown, and nothing else of ours.

What it touches
---------------
Only a fixed allowlist of GX9 artifacts at the card ROOT.  It never descends into a directory, so the
camera's own `DCIM/`, `PRIVATE/`, `MISC/` etc. are untouched by construction.  Anything it does not
recognise is reported and LEFT ALONE (never silently deleted).

Usage
-----
    python port/gx9/bench_flight.py --card E:/ --package card-L1 --list
    python port/gx9/bench_flight.py --card E:/ --package card-L1 --apply
    python port/gx9/bench_flight.py --card E:/ --package card-L1 --apply --keep-log

--list   show what is on the card and what would change (default if neither --list nor --apply)
--apply  do it; without this flag nothing is deleted or written
--keep-log  do not delete existing .LOG files (only useful when you are deliberately collecting them)
"""
import argparse
import hashlib
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BENCH = os.path.join(ROOT, "out", "bench")

# Our artifacts, by exact 8.3 name at the card root.  Order of precedence for "which package owns it".
CFG_NAMES = {"HOOKDRAW.CFG", "NOVAUI.CFG", "NOVAHOLD.CFG", "NVADDR.TXT"}
LOG_SUFFIXES = (".LOG",)
DUMP_PREFIXES = ("GX9RAM",)                # GX9RAM.BIN / GX9RAM3.BIN / GX9RAM_full.BIN ...
PAYLOAD_NAMES = {"GX9LDR.BIN"}
LANG_NAMES = {"NOVALANG.BIN"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def classify(name):
    up = name.upper()
    if up in PAYLOAD_NAMES:
        return "payload"
    if up in LANG_NAMES:
        return "lang"
    if up in CFG_NAMES:
        return "cfg"
    if up.endswith(LOG_SUFFIXES) and up.startswith("GX9"):
        return "log"
    if up.endswith(".LOG"):
        return "log"
    if any(up.startswith(p) for p in DUMP_PREFIXES) and up.endswith(".BIN"):
        return "dump"
    return None


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--card", required=True, help="card root, e.g. E:/ or /e")
    ap.add_argument("--package", required=True, help="folder under out/bench, e.g. card-L1")
    ap.add_argument("--apply", action="store_true", help="really delete/copy (default: dry run)")
    ap.add_argument("--list", action="store_true", help="only list")
    ap.add_argument("--keep-log", action="store_true")
    a = ap.parse_args(argv[1:])

    card = a.card.replace("\\", "/").rstrip("/")
    if not os.path.isdir(card):
        print(f"[FAIL] card root not found: {card}")
        print("       plug the card in and pass its drive letter, e.g. --card E:/")
        return 2

    pkg = os.path.join(BENCH, a.package)
    if not os.path.isdir(pkg):
        print(f"[FAIL] no such package: {os.path.relpath(pkg, ROOT)}")
        print("       available:", ", ".join(sorted(d for d in os.listdir(BENCH)
                                                    if os.path.isdir(os.path.join(BENCH, d)))))
        return 2
    want = sorted(f for f in os.listdir(pkg) if os.path.isfile(os.path.join(pkg, f)))
    want_up = {f.upper() for f in want}

    have = sorted(f for f in os.listdir(card) if os.path.isfile(os.path.join(card, f)))
    ours = [(f, classify(f)) for f in have]
    ours = [(f, k) for f, k in ours if k]
    foreign = [f for f in have if not classify(f)]

    print(f"card   : {card}")
    print(f"package: out/bench/{a.package}  ({len(want)} file(s))")
    for f in want:
        print(f"   需要  {f:16s} {os.path.getsize(os.path.join(pkg, f)):>9,} B  {sha(os.path.join(pkg, f))[:16]}")
    print(f"\n卡根现有 {len(have)} 个文件，其中属于我们的 {len(ours)} 个：")
    for f, k in ours:
        keep = f.upper() in want_up
        print(f"   {'保留' if keep else '删除'}  {f:16s} [{k}]  {os.path.getsize(os.path.join(card, f)):>9,} B")
    if foreign:
        print(f"\n非我们创建的文件（{len(foreign)} 个，一律不动）：")
        for f in foreign[:12]:
            print(f"   保持  {f}")
        if len(foreign) > 12:
            print(f"   ... 另有 {len(foreign) - 12} 个")

    # stale = ours, not in this package, and (unless --keep-log) not a log we want to keep
    stale = []
    for f, k in ours:
        if f.upper() in want_up:
            continue
        if k == "log" and a.keep_log:
            continue
        stale.append(f)
    missing = [f for f in want if f not in have]

    print()
    if stale:
        print(f"将删除 {len(stale)} 个残留：{', '.join(stale)}")
    if missing:
        print(f"将写入 {len(missing)} 个：{', '.join(missing)}")
    else:
        print("包内文件都已在卡上（内容可能不同，会重新覆盖）")

    if not a.apply or a.list:
        print("\n（dry run：没有删除也没有写入。确认无误后加 --apply）")
        return 0

    for f in stale:
        os.remove(os.path.join(card, f))
        print(f"  已删除 {f}")
    for f in want:
        shutil.copy2(os.path.join(pkg, f), os.path.join(card, f))
        got = sha(os.path.join(card, f))
        print(f"  已写入 {f:16s} {got[:16]}")

    print("\n复核：卡根现在属于我们的文件")
    bad = 0
    for f in sorted(os.listdir(card)):
        p = os.path.join(card, f)
        if not os.path.isfile(p) or not classify(f):
            continue
        if f.upper() in want_up:
            same = sha(p) == sha(os.path.join(pkg, f))
            print(f"  {'OK  ' if same else 'DIFF'} {f:16s} {sha(p)[:16]}")
            bad += 0 if same else 1
        else:
            print(f"  EXTRA {f:16s}  (不属于本轮的包)")
            bad += 1
    if bad:
        print(f"\n[FAIL] {bad} 处不一致 —— 不要上机")
        return 1
    print("\n[OK] 卡根正好是这一轮需要的文件，可以上机")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
