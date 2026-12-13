#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""read_sites.py -- read the 7 boot-guard sites of the running camera (READ ONLY).

Put the camera in service mode (card REMOVED, cold boot), plug USB, then:

    python private/guard-misjudge/scripts/read_sites.py --send

It sends only 0x5C block reads (usb_read.assert_read_only() runs on every frame
immediately before the transfer); there is no write opcode anywhere in this
file.  It prints one table:

    * each guarded site: the 4 bytes the FIRMWARE holds there right now
    * whether that equals guard_orig() / this build's patch / a branch into
      one of our trampoline windows (i.e. exactly what guard_class() would say)
    * the identification blocks: version word, 1.54 card-mount hook, loader stub,
      the two trampoline windows

and saves every 1 KiB block + a manifest JSON under
private/guard-misjudge/out/<timestamp>/ so the same evidence can be re-analysed
offline (--analyze-dir).

What the result decides
-----------------------
  all 7 == guard_orig()  -> the firmware really is the image we analysed; the
                            guard cannot be misjudging a firmware word, and any
                            stale>0 log came from a previous flight's RAM residue.
  any site != guard_orig() -> that site is the version drift; what guard_class()
                            decides about it is printed, including the word that
                            guard_put() would write back.

Usage
-----
    python private/guard-misjudge/scripts/read_sites.py                 # plan, no USB
    python private/guard-misjudge/scripts/read_sites.py --send          # the one-liner
    python private/guard-misjudge/scripts/read_sites.py --analyze-dir private/guard-misjudge/out/20261214T090000

Exit codes: 0 all reads done / 1 a site is not the expected firmware word
           (that is a FINDING, not a transport error) / 2 transport or refusal
           problem (stopped as the procedure requires), 3 plan only.
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import json
import os
import os.path as osp
import struct
import sys

HERE = osp.dirname(osp.abspath(__file__))
ROOT = osp.abspath(osp.join(HERE, "..", "..", ".."))
SRV_DIR = osp.join(ROOT, "private", "servicemode", "scripts")
sys.path.insert(0, SRV_DIR)

SERVICE_BASE = 0x80000000
BLOCK = 1024

STUB_SLOT = 0x03E9F098
STUB_SLOT_END = 0x03E9F100
UI_RELAY_ADDR = 0x04758020
UI_RELAY_END = UI_RELAY_ADDR + 12

# name, link address, guard_orig() as compiled into navv50, and the patch word
SITES = [
    ("FUNNEL",      0x0480A442, 0xB5704A40, 0x9E29F694),
    ("OSD_APPLIER", 0x0407F9AA, 0xB0CEB510, 0xBB8DF61F),
    ("MUTE_SITE",   0x041B4EE4, 0xB085B530, 0x47702001),
    ("MUTE2_SITE",  0x041B5C2C, 0xFA90F7FF, 0xBA5AF4E9),
    ("LUT_SITE",    0x0403F31E, 0xFB37F7FF, 0xFEE5F65F),
    ("LUT_SITE2",   0x0403F7B6, 0xB8EBF7FF, 0xBC99F65F),
    ("UI_RECV",     0x03F6D5B4, 0xFC2FF2AD, 0xF534F3EA),
]

# proven-on-hardware blocks first: if these fail, nothing else is attempted
SANITY = [
    ("program_head", 0x83E80000, "first 4 B = 74 f0 9f e5 (the reset stub)"),
    ("version",      0x83F60000, "halfword at +2: 0x0154 = our 1.54, 0x0151 = stock"),
    ("hook",         0x8407D000, "bytes at +0x30: 21 f6 e6 ff = our 1.54 hook"),
    ("loader",       0x83E9F000, "152 B stub + STUB_SLOT + loader_status"),
    ("ui_relay",     0x84758000, "UI_RELAY_ADDR window at +0x20 (12 B)"),
]


# ------------------------------------------------------------------ helpers
def blocks_for(addr: int) -> int:
    return addr & ~(BLOCK - 1)


def in_window(t: int) -> bool:
    return STUB_SLOT <= t < STUB_SLOT_END or UI_RELAY_ADDR <= t < UI_RELAY_END


def window_name(t: int) -> str:
    if STUB_SLOT <= t < STUB_SLOT_END:
        return "STUB_SLOT"
    if UI_RELAY_ADDR <= t < UI_RELAY_END:
        return "UI_RELAY"
    return "-"


def enc_bw(at: int, to: int) -> int:
    off = (to & ~1) - (at + 4)
    o = off & 0xFFFFFFFF
    h1 = (0xF000 | (((o >> 24) & 1) << 10) | ((o >> 12) & 0x3FF)) & 0xFFFF
    h2 = (0x9000
          | ((~(((o >> 23) & 1) ^ ((o >> 24) & 1)) & 1) << 13)
          | ((~(((o >> 22) & 1) ^ ((o >> 24) & 1)) & 1) << 11)
          | ((o >> 1) & 0x7FF)) & 0xFFFF
    return h1 | (h2 << 16)


def dec_target(w: int, at: int, op: str) -> int | None:
    h1 = w & 0xFFFF
    h2 = (w >> 16) & 0xFFFF
    if (h1 & 0xF800) != 0xF000:
        return None
    mask = 0x9000 if op == "bw" else 0xD000
    if (h2 & 0xD000) != mask:
        return None
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = 1 - (j1 ^ s)
    i2 = 1 - (j2 ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if imm & (1 << 24):
        imm -= (1 << 25)
    return (at + 4 + imm) & 0xFFFFFFFF


def classify(cur: int, orig: int, patch: int, site: int) -> dict:
    if cur == orig:
        return {"verdict": "CLEAN", "why": "== guard_orig()"}
    if cur == patch:
        return {"verdict": "OURS(exact)", "why": "== this build's patch word"}
    for op in ("bw", "bl"):
        t = dec_target(cur, site, op)
        if t is not None and in_window(t):
            return {"verdict": "OURS(window)",
                    "why": f"{op.upper()} -> 0x{t:08X} ({window_name(t)}); "
                           f"guard_put() would write 0x{orig:08X}"}
    for op in ("bw", "bl"):
        t = dec_target(cur, site, op)
        if t is not None:
            return {"verdict": "REFUSE(foreign)",
                    "why": f"{op.upper()} -> 0x{t:08X} (outside both windows)"}
    return {"verdict": "REFUSE(foreign)", "why": "not orig, not patch, not a branch"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ analysis
def analyze_blocks(blocks: dict[int, bytes]) -> list[dict]:
    """blocks: service block address -> 1024 B."""
    rows = []
    for name, addr, orig, patch in SITES:
        svc = addr + SERVICE_BASE
        base = blocks_for(svc)
        blk = blocks.get(base)
        if blk is None:
            rows.append({"name": name, "addr": addr, "status": "MISSING"})
            continue
        off = svc - base
        cur = struct.unpack_from("<I", blk, off)[0]
        c = classify(cur, orig, patch, addr)
        rows.append({
            "name": name,
            "addr": f"0x{addr:08X}",
            "service": f"0x{addr + SERVICE_BASE:08X}",
            "block": f"0x{base:08X}",
            "off": f"0x{off:X}",
            "word": f"0x{cur:08X}",
            "orig": f"0x{orig:08X}",
            "patch": f"0x{patch:08X}",
            "verdict": c["verdict"],
            "why": c["why"],
        })
    return rows


def sanity_notes(blocks: dict[int, bytes]) -> list[str]:
    out = []
    b = blocks.get(0x83F60000)
    if b:
        ver = struct.unpack_from("<H", b, 2)[0]
        tag = {0x0154: "our 1.54 build", 0x0151: "stock 1.51",
               0x0152: "1.52", 0x0153: "1.53", 0x0155: "1.55"}.get(ver, "unknown")
        out.append(f"version word @0x83F60002 = 0x{ver:04X} ({tag})")
    b = blocks.get(0x8407D000)
    if b:
        hook = b[0x30:0x34]
        if hook == bytes([0x21, 0xF6, 0xE6, 0xFF]):
            t = dec_target(struct.unpack("<I", hook)[0], 0x0407D030, "bl")
            out.append(f"card-mount hook @0x8407D030 = 21 f6 e6 ff (bl 0x{t:08X}) -- OUR 1.54 hook")
        elif hook == bytes([0xFF, 0xF7, 0x5D, 0xFC]):
            out.append("card-mount hook @0x8407D030 = ff f7 5d fc (official bl 0x0407C8EE) -- "
                       "STOCK firmware, payload cannot be loaded")
        else:
            out.append(f"card-mount hook @0x8407D030 = {hook.hex(' ')} -- NEITHER known value")
    b = blocks.get(0x83E9F000)
    if b:
        stub = b[0:0x98]
        out.append(f"loader stub @0x83E9F000: first 8 B = {stub[:8].hex(' ')}"
                   f"  sha256(first 152 B) = {sha(stub)}")
        win = b[0x98:0x100]
        if all(x == 0xFF for x in win):
            out.append("STUB_SLOT 0x03E9F098..0x03E9F0FF = 104 x 0xFF  (no trampoline left)")
        else:
            out.append(f"STUB_SLOT 0x03E9F098..0x03E9F0FF = NOT empty, first 16 B "
                       f"{win[:16].hex(' ')}  (a trampoline is still resident)")
        st = b[0x100:0x120]
        out.append(f"loader_status @0x83E9F100 = {st.hex(' ')}")
    b = blocks.get(0x84758000)
    if b:
        win = b[0x20:0x2C]
        out.append(f"UI_RELAY 0x04758020..0x0475802B = {win.hex(' ')}"
                   f"  ({'all 0xFF (free)' if all(x == 0xFF for x in win) else 'occupied'})")
    b = blocks.get(0x83E80000)
    if b:
        out.append(f"program head @0x83E80000 = {b[:4].hex(' ')}"
                   f"  (expected 74 f0 9f e5 on a stock/1.54 program image)")
    return out


def report(blocks: dict[int, bytes], where: str) -> int:
    rows = analyze_blocks(blocks)
    print("=" * 96)
    print(f"boot-guard sites -- {where}")
    print("=" * 96)
    print(f"  {'site':12s} {'address':10s} {'service':10s} {'firmware word':13s} "
          f"{'guard_orig':11s} {'verdict':16s} why")
    n_clean = n_ours = n_foreign = n_missing = 0
    for r in rows:
        if r.get("status") == "MISSING":
            n_missing += 1
            print(f"  {r['name']:12s} 0x{r['addr']:08X}  (block not read)")
            continue
        v = r["verdict"]
        n_clean += v == "CLEAN"
        n_ours += v.startswith("OURS")
        n_foreign += v.startswith("REFUSE")
        print(f"  {r['name']:12s} {r['addr']:10s} {r['service']:10s} {r['word']:13s} "
              f"{r['orig']:11s} {v:16s} {r['why']}")
    print()
    for line in sanity_notes(blocks):
        print("  " + line)
    print()
    print(f"  CLEAN {n_clean}/7   OURS {n_ours}/7   REFUSE {n_foreign}/7   not read {n_missing}/7")
    print()
    if n_clean == 7:
        print("  VERDICT: the running firmware holds guard_orig() at ALL 7 sites.")
        print("           => guard_class() is CLEAN on a freshly booted camera; a stale>0 log")
        print("              on such a camera can only come from a previous flight's RAM residue.")
    elif n_ours:
        print("  VERDICT: at least one site holds a word the guard calls OURS.  If the camera was")
        print("           cold-booted with the card OUT, this is residue that survived the cold boot")
        print("           (unexpected) OR a previous flight ran with the card in.  Re-read after a")
        print("           battery-out >= 2 min, card out, before drawing any conclusion.")
    else:
        print("  VERDICT: at least one site is FOREIGN to the guard (it would REFUSE the flight).")
        print("           Compare that word with the 1.51 image (see NOTES.md section 3).")
    if n_missing:
        print("           (%d site block(s) were not read -- the result is incomplete)" % n_missing)
    return 0 if n_clean == 7 else 1


# ------------------------------------------------------------------ IO
def do_read(args) -> int:
    import srv_ram

    usb = srv_ram.load_usb_read(None)
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    out_dir = args.out_dir or osp.join(ROOT, "private", "guard-misjudge", "out", stamp)

    seen = set()
    todo = []
    for n, a, _ in SANITY:                     # already service addresses
        b = blocks_for(a)
        if b in seen:
            continue
        seen.add(b)
        todo.append((n, a, b))
    for n, a, _, _ in SITES:                   # link addresses
        b = blocks_for(a + SERVICE_BASE)
        if b in seen:
            continue
        seen.add(b)
        todo.append((n, a + SERVICE_BASE, b))

    print(f"read_sites: {len(todo)} block reads, all opcode 0x5C (read), out={out_dir}")
    for n, svc, b in todo:
        print(f"  {n:12s} service 0x{svc:08X}  (block 0x{b:08X})")
    if not args.send:
        print("\ndry run: nothing sent (add --send).")
        print("Before --send: card OUT, battery out >= 2 min, P mode, hold PLAYBACK + AF/AE LOCK +")
        print("RIGHT while switching on, then USB.  4da:2370 must be bound to WinUSB.")
        return 3

    dev = usb.open_camera()
    blocks: dict[int, bytes] = {}
    os.makedirs(out_dir, exist_ok=True)
    manifest = {"tool": "private/guard-misjudge/scripts/read_sites.py",
                "when": stamp, "camera_pid": "04da:2370", "opcode": "0x5C read block",
                "sites": [], "blocks": {}}
    fails = 0
    for n, svc, b in todo:
        try:
            data = srv_ram.send_block(usb, dev, svc)
        except Exception as e:                      # noqa: BLE001 - stop, do not retry
            fails += 1
            print(f"  FAILED {n} @0x{svc:08X}: {e}")
            if fails >= 2:
                print("  two failures -> stop (procedure rule 1); save what we have")
                break
            continue
        blocks[b] = data
        path = osp.join(out_dir, f"blk_{n}_{svc:#010x}.bin")
        with open(path, "wb") as f:
            f.write(data)
        manifest["blocks"][f"0x{svc:08X}"] = {"name": n, "path": osp.basename(path),
                                               "sha256": sha(data), "len": len(data)}
        print(f"  read   {n:12s} @0x{svc:08X}  sha256 {sha(data)[:16]}…  {len(data)} B")

    rc = report(blocks, f"service-mode read {stamp}")
    manifest["sites"] = analyze_blocks(blocks)
    manifest["sanity"] = sanity_notes(blocks)
    with open(osp.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1, ensure_ascii=False)
    print(f"\n  saved: {out_dir}  (blocks + manifest.json -- send this folder back)")
    if fails:
        return 2
    return rc


def do_analyze(args) -> int:
    blocks = {}
    for path in sorted(glob.glob(osp.join(args.analyze_dir, "blk_*.bin"))):
        base = osp.basename(path)
        try:
            svc = int(base.rsplit("_", 1)[1].split(".")[0], 16)
        except (IndexError, ValueError):
            continue
        with open(path, "rb") as f:
            blocks[blocks_for(svc)] = f.read()
    if not blocks:
        raise SystemExit(f"no blk_*.bin under {args.analyze_dir}")
    return report(blocks, f"offline re-analysis of {args.analyze_dir}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="actually read the camera")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--analyze-dir", default=None, help="re-analyse saved blocks, no USB")
    args = ap.parse_args(argv)
    if args.analyze_dir:
        return do_analyze(args)
    return do_read(args)


if __name__ == "__main__":
    sys.exit(main())
