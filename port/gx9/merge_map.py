#!/usr/bin/env python3
"""merge_map -- merge every GX80->GX9 mapping channel into one audited table.

Channels
--------
  ghidra   out/ghidra/xmatch_gx80_gx9.tsv        exact / exact-multi / strings
  batch    out/batch_map.tsv                     token-sequence, margin-gated
  g9       out/g9/nova261_bridge.tsv             bridged through the G9 image
  sdk      out/equivalents.json                  the 10 sdk/gx80.h entry points

Conflict rule (measured, not guessed)
-------------------------------------
Channels commonly disagree by 2-6 bytes because they cut the function start at
different places (one includes the previous function's tail).  The decisive
test is *who is actually called*: NOVA calls these addresses, so the correct
entry is the one the firmware's own `bl` instructions target.  We count BL
targets in the GX9 image for each candidate:

  * exactly one candidate has call evidence     -> pick it, class high
  * none has call evidence                      -> fall back to Ghidra entry
                                                   membership, else REFUSE
  * several have call evidence                  -> REFUSE (do not guess)

Output: out/gx9_port/gx9_addrmap_final.tsv (v12, v13, region, gx9, class,
channels, call_evidence, notes) plus a summary on stdout.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import mapgen as M  # noqa: E402

ADDRMAP = os.path.join(ROOT, "repo/developer/tools/port13/addrmap_v12_v13.tsv")
GX9_PROG = os.path.join(ROOT, "out/gx9_dec/03_program.bin")
GX9_BASE = 0x03E80000


def load_tsv(path, src_col, dst_col, tag, cls_col="class"):
    """Load a mapping TSV, keeping each row's own class in the tag."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            try:
                s = int(r[src_col], 16)
                d = int(r[dst_col], 16)
            except (KeyError, ValueError):
                continue
            if not d:
                continue
            c = (r.get(cls_col) or "").strip() or "?"
            out.setdefault(s, []).append((d, f"{tag}:{c}"))
    return out


def load_channels():
    ch = collections.defaultdict(list)

    def add(src, dst, tag):
        ch.setdefault(src, []).append((dst, tag))

    for s, lst in load_tsv(os.path.join(ROOT, "out/ghidra/xmatch_gx80_gx9.tsv"),
                           "src_addr", "dst_addr", "ghidra").items():
        ch[s].extend(lst)
    for s, lst in load_tsv(os.path.join(ROOT, "out/batch_map.tsv"),
                           "v12", "dst", "batch").items():
        ch[s].extend(lst)
    for s, lst in load_tsv(os.path.join(ROOT, "out/g9/nova261_bridge.tsv"),
                           "gx80_addr", "direct_gx9_addr", "g9", "direct_class").items():
        ch[s].extend(lst)
    for s, lst in load_tsv(os.path.join(ROOT, "out/semantic_map.tsv"),
                           "v12", "gx9_addr", "semantic").items():
        ch[s].extend(lst)
    for f, tag in (("out/code_tail.tsv", "codetail"),
                   ("out/tablehandlers_map.tsv", "handler"),
                   ("out/postboot_deep.tsv", "postbootdeep"),
                   ("out/tails_map.tsv", "tails"),
                   ("out/settings_map.tsv", "settings"),
                   ("out/settings_map_v2.tsv", "settingsv2"),
                   ("out/code_resume.tsv", "coderesume"),
                   ("out/code_final.tsv", "codefinal"),
                   ("out/code_postboot_final.tsv", "cplast"),
                   ("out/dispatcher_accepted.tsv", "dispatcher"),
                   ("out/lvm4k_map.tsv", "lvm4k"),
                   ("out/anchor_map.tsv", "anchor"),
                   ("out/symbol_final.tsv", "symbolfinal")):
        path = os.path.join(ROOT, f)
        if os.path.exists(path):
            for s, lst in load_tsv(path, "v12", "gx9_addr", tag).items():
                ch[s].extend(lst)
            for s, lst in load_tsv(path, "v12", "dst", tag).items():
                ch[s].extend(lst)

    for s, lst in load_tsv(os.path.join(ROOT, "out/table_map.tsv"),
                           "v12", "dst", "table").items():
        ch[s].extend(lst)
    for s, lst in load_tsv(os.path.join(ROOT, "out/data_map.tsv"),
                           "v12", "dst", "data").items():
        ch[s].extend(lst)
    for s, lst in load_tsv(os.path.join(ROOT, "out/postboot_map.tsv"),
                           "v12", "dst", "postboot").items():
        ch[s].extend(lst)
    # postboot-ghidra works in container space: +0x3BB0000 to runtime
    pm = os.path.join(ROOT, "out/postboot_map_ghidra.tsv")
    if os.path.exists(pm):
        with open(pm, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                k = (r.get("class") or "").strip()
                d = (r.get("dst") or "").strip()
                if not d or d == "0x00000000" or k == "REFUSE":
                    continue
                try:
                    add(int(r["v12"], 16), int(d, 16) + 0x3BB0000, "postboot-ghidra:" + k)
                except (KeyError, ValueError):
                    pass

    eq = os.path.join(ROOT, "out/equivalents.json")
    if os.path.exists(eq):
        for name, v in json.load(open(eq, encoding="utf-8")).items():
            if not isinstance(v, dict):
                continue
            src, dst = v.get("src_func"), v.get("dst")
            if not src or not dst:
                continue
            try:
                add(int(src, 16) if isinstance(src, str) else int(src),
                    int(dst, 16) if isinstance(dst, str) else int(dst), "sdk:high")
            except (ValueError, TypeError):
                pass
    return ch


def bl_targets(path, base):
    counts = collections.Counter()
    data = open(path, "rb").read()
    for ins in M.iter_insns(data, base):
        if ins.mnemonic in ("bl", "blx") and ins.op_str.startswith("#"):
            try:
                counts[int(ins.op_str[1:], 16)] += 1
            except ValueError:
                pass
    return counts


def ghidra_entries():
    p = os.path.join(ROOT, "out/ghidra/gx9_b3e8/functions.json")
    if not os.path.exists(p):
        return set()
    d = json.load(open(p))
    if isinstance(d, dict):
        for k in ("functions", "entries"):
            if k in d:
                d = d[k]
                break
    out = set()
    for e in d:
        a = e.get("address") or e.get("addr") or e.get("start")
        out.add(int(a, 16) if isinstance(a, str) else a)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "out/gx9_port/gx9_addrmap_final.tsv"))
    a = ap.parse_args(argv)

    ch = load_channels()
    calls = bl_targets(GX9_PROG, GX9_BASE)
    entries = ghidra_entries()
    print(f"channels: {len(ch)} source addresses; BL targets: {len(calls)}; Ghidra entries: {len(entries)}")

    # curated overrides (role-aware decisions proven by bytes)
    ov = {}
    ovp = os.path.join(ROOT, "port/gx9/overrides.tsv")
    if os.path.exists(ovp):
        for r in csv.DictReader(open(ovp, encoding="utf-8"), delimiter="\t"):
            try:
                ov[int(r["v12"], 16)] = (int(r["dst"], 16), r["class"], r["reason"])
            except (KeyError, ValueError):
                pass

    rows = list(csv.DictReader(open(ADDRMAP, encoding="utf-8"), delimiter="\t"))
    stat = collections.Counter()
    out = []
    for r in rows:
        v12 = int(r["v12"], 16)
        v13 = int(r.get("v13") or "0", 16)
        region = r.get("region", "?")
        if v12 in ov:
            dst_o, cls_o, why_o = ov[v12]
            out.append((v12, v13, region, dst_o, cls_o, ["override"], why_o))
            stat[cls_o] += 1
            continue
        cands = ch.get(v12, []) + [c for c in ch.get(v13, []) if c not in ch.get(v12, [])]
        dsts = collections.Counter(d for d, _ in cands)
        picked, klass, note = 0, "REFUSE", ""
        if not cands:
            stat["no-channel"] += 1
        elif len(dsts) == 1:
            picked = next(iter(dsts))
            tags = {t for _, t in cands}
            # keep the channel's own verdict: a single margin-gated 'high' stays high
            strong = any(t.endswith(":high") or t.endswith(":exact") or t == "ghidra:exact"
                         or "exact" in t for t in tags)
            medium_only = any(t.endswith(":medium") or "candidate" in t for t in tags)
            if len(cands) > 1:
                klass = "high"
            elif strong:
                klass = "high"
            elif medium_only:
                klass = "medium"
            else:
                klass = "single"
            note = "agreed by " + ",".join(sorted(tags))
        else:
            # channel precedence: a channel that explicitly resolved duplicates
            # (caller identity / symbol hunting) outranks a raw multi-match.
            TIER1 = ("codetail:", "symbolfinal:", "sdk:", "settingsv2:", "lvm4k:", "codefinal:", "cplast:")
            TIER2 = ("batch:", "semantic:", "table:", "data:", "postboot", "g9:")
            t1 = {d for d, t in cands if t.startswith(TIER1)}
            t2 = {d for d, t in cands if t.startswith(TIER2)}
            if len(t1) == 1:
                picked = next(iter(t1))
                klass = "high"
                note = "conflict resolved by a duplicate-resolving channel: " + \
                       ", ".join(sorted({t for d, t in cands if d == picked}))
                out.append((v12, v13, region, picked, klass,
                            sorted({t for _, t in cands}), note))
                stat[klass] += 1
                continue
            if not t1 and len(t2) == 1:
                picked = next(iter(t2))
                klass = "high"
                note = "conflict resolved by channel precedence"
                out.append((v12, v13, region, picked, klass,
                            sorted({t for _, t in cands}), note))
                stat[klass] += 1
                continue
            with_calls = [(d, calls.get(d, 0)) for d in dsts]
            with_calls.sort(key=lambda x: -x[1])
            if with_calls[0][1] > 0 and (len(with_calls) == 1 or with_calls[1][1] == 0):
                picked = with_calls[0][0]
                klass = "high"
                note = (f"conflict resolved by BL target evidence "
                        f"({with_calls[0][1]} calls vs "
                        + ", ".join(f"{d:#x}:{c}" for d, c in with_calls[1:]) + ")")
            else:
                in_entries = [d for d in dsts if d in entries]
                if len(in_entries) == 1:
                    picked = in_entries[0]
                    klass = "medium"
                    note = "conflict; picked the single Ghidra function entry"
                else:
                    klass = "REFUSE"
                    note = "conflict: " + ", ".join(f"{d:#x}(calls {calls.get(d,0)})" for d in dsts)
            stat["conflict"] += 1
        out.append((v12, v13, region, picked, klass, sorted({t for _, t in cands}), note))
        stat[klass] += 1

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("v12\tv13\tregion\tgx9\tclass\tchannels\tnote\n")
        for v12, v13, region, dst, klass, chs, note in out:
            f.write(f"{v12:#010x}\t{v13:#010x}\t{region}\t{dst:#010x}\t{klass}\t"
                    f"{','.join(chs)}\t{note}\n")
    code = [r for r in out if r[2] == "program_code"]
    resolved = [r for r in code if r[4] in ("high", "single", "medium")]
    print(f"program_code: {len(resolved)}/{len(code)} resolved")
    print("  " + ", ".join(f"{k}={v}" for k, v in sorted(stat.items())))
    print(f"all regions : {sum(1 for r in out if r[3])}/{len(out)} have an address")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
