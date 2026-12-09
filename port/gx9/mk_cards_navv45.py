#!/usr/bin/env python3
"""mk_cards_navv45.py -- refresh the four GX9 desktop cards (navv4/navv5) from out/.

What a card is (the novahold contract): a:\\GX9LDR.BIN + a:\\NOVAHOLD.CFG + a:\\NOVALANG.BIN
(+ 怎么用.txt for the operator).  This tool replaces ONLY GX9LDR.BIN:

  * NOVAHOLD.CFG and 怎么用.txt are left BYTE-IDENTICAL (their sha256 is recorded before and
    checked after; the operator's text and key values are not this tool's business),
  * NOVALANG.BIN must stay 49,584 B / dfa9ce19... (navv4/v5 add no string),
  * every CFG is validated with port/gx9/check_card_cfg.py (PASS required),
  * the card BIN must hash equal to the out/ artefact it was copied from.

The old BIN's sha256/size is printed so the report can say what was replaced.

usage: python port/gx9/mk_cards_navv45.py [--desktop DIR] [--dry-run]
exit 0 = four cards refreshed and validated.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # the card names and 怎么用.txt are CJK

ROOT = Path(__file__).resolve().parents[2]
LANG_LEN = 49584
LANG_SHA = "dfa9ce19c0d38803149c3951204ea0859a4bf109d15763a3e3311e809a808d20"

# desktop dir, out/ artefact
CARDS = [
    ("GX9卡-navv4-OSDOFF0", "out/GX9LDR_NAVV4.BIN"),
    ("GX9卡-navv4-OSDOFF1", "out/GX9LDR_NAVV4.BIN"),
    ("GX9卡-navv5-全开", "out/GX9LDR_NAVV5.BIN"),
    ("GX9卡-navv5-只静音", "out/GX9LDR_NAVV5.BIN"),
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def one(desk: Path, name: str, rel: str, dry: bool) -> bool:
    d = desk / name
    art = ROOT / rel
    print(f"=== {name}  <- {rel}")
    if not d.is_dir():
        print(f"  ✗ missing card directory {d}")
        return False
    if not art.exists():
        print(f"  ✗ missing artefact {art} -- build it first")
        return False
    binp = d / "GX9LDR.BIN"
    cfgp = d / "NOVAHOLD.CFG"
    langp = d / "NOVALANG.BIN"
    txtp = d / "怎么用.txt"
    ok = True
    for p in (cfgp, langp, txtp):
        if not p.exists():
            print(f"  ✗ missing {p.name}")
            ok = False
    if not ok:
        return False
    old_sha, old_len = (sha(binp), binp.stat().st_size) if binp.exists() else ("(none)", 0)
    cfg_sha, txt_sha, lang_sha = sha(cfgp), sha(txtp), sha(langp)
    print(f"  old GX9LDR.BIN {old_len:,} B sha256={old_sha}")
    print(f"  keep NOVAHOLD.CFG sha256={cfg_sha}")
    print(f"  keep 怎么用.txt   sha256={txt_sha}")
    if not (langp.stat().st_size == LANG_LEN and lang_sha == LANG_SHA):
        print(f"  ✗ NOVALANG.BIN is {langp.stat().st_size:,} B {lang_sha} -- want {LANG_LEN:,} B {LANG_SHA}")
        return False
    if not dry:
        shutil.copyfile(art, binp)
    new_sha = sha(art)
    got_sha = sha(binp)
    print(f"  new GX9LDR.BIN {art.stat().st_size:,} B sha256={new_sha}")
    print(f"  card BIN == out artefact: {got_sha == new_sha}")
    if got_sha != new_sha:
        return False
    if sha(cfgp) != cfg_sha or sha(txtp) != txt_sha or sha(langp) != lang_sha:
        print("  ✗ a file other than GX9LDR.BIN changed")
        return False
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-B", str(ROOT / "port/gx9/check_card_cfg.py"), str(cfgp)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    tail = [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout.strip() else ""
    print(f"  check_card_cfg: {'PASS' if r.returncode == 0 else 'FAIL'}  {tail}")
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        return False
    print()
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--desktop", default=str(Path(os.path.expanduser("~")) / "Desktop"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    desk = Path(args.desktop)
    print(f"desktop {desk}\n")
    bad = sum(0 if one(desk, name, rel, args.dry_run) else 1 for name, rel in CARDS)
    print("PASS -- four cards refreshed; CFG/怎么用.txt untouched; CFG checker PASS"
          if bad == 0 else f"FAIL -- {bad} card(s) not refreshed")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
