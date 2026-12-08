#!/usr/bin/env python3
"""gen_sdk_gx9.py -- build the GX9 SDK header (fail-closed).

What it does
------------
1. Parses `repo/developer/sdk/gx80.h`.  That file holds 15 firmware entry points
   in two forms: 11 `FW(ret, name, 0xADDR, args...);` macro lines and 4 raw
   `static ... (* const name)(...) = (cast)0xADDR;` lines (the ARM-mode cache /
   irq routines, whose address must stay even).
2. Adds the hard-coded entries that upstream NOVA keeps in its sources rather
   than in the SDK (reports/nova-port-spec.md §2.1): file system, message queue,
   key/touch/IP hooks, display, MF assist, HDMI, ...
3. Resolves every entry to a GX9 address:
      a. `out/equivalents.json` by NAME (primary, per the task rule), then
      b. the `high` rows of `out/gx9_port/gx9_addrmap_union.tsv` by v1.2 address.
   A disagreement between the two is not ignored: both candidates are checked
   against the decrypted GX9 program image (`out/gx9_dec/03_program.bin`,
   running base 0x03E80000).  If the preferred candidate points at 0x0000
   padding and the other one does not, the image wins and the override is
   recorded (this is exactly what happens for acre_tsk: equivalents says
   0x03fc281e = `movs r0,r0`, the union says 0x03fc2820 = `push {r4-r8,lr}`).
4. Writes:
      port/gx9/sdk/gx9.h        full header.  EVERY unresolved entry becomes an
                                unconditional `#error`, so any build that includes
                                it fails at compile time (the intended behaviour).
      port/gx9/sdk/gx9_probe.h  resolved-only subset for the probe payload.  It is
                                fail-closed by construction: unresolved entries are
                                ABSENT, so a use is an undeclared identifier.
      out/gx9_sdk_report.json   machine-readable provenance for the report.
   Exit status: 0 when everything resolved, 2 when anything is unresolved (the
   headers are still written so the build can show the #error list).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

# ----------------------------------------------------------------------------- catalog

FW_RE = re.compile(r"FW\(\s*([^,]+?)\s*,\s*(\w+)\s*,\s*(0x[0-9a-fA-F]+)")
FW_ARGS_RE = re.compile(r"FW\(\s*.*?,\s*0x[0-9a-fA-F]+\s*(?:,\s*(.*?))?\)\s*;")
RAW_RE = re.compile(r"\(\*\s*const\s+(\w+)\)")
RAW_SIG_RE = re.compile(r"static\s+(.+?)\s*\(\*\s*const\s+(\w+)\)\s*\((.*?)\)\s*=")
RAW_ADDR_RE = re.compile(r"(0x[0-9a-fA-F]+)\s*;\s*$")

# Hard-coded firmware entries that live in upstream src/, not in sdk/gx80.h.
# Refs are `file:line` relative to repo/developer/ (reports/nova-port-spec.md §2.1
# and the call sites themselves).  Signatures are transcribed from the call sites;
# `note` records the ABI evidence.
EXTRA = [
    # name            kind   v1.2 addr   ret        args
    dict(name="fs_remove",         kind="func", addr=0x2DA8A6, ret="int",  args="const char *path",
         ref="src/fw.c:128", note="cast call `(int (*)(const char *))(0x2da8a6|1)`"),
    dict(name="fs_seek",           kind="func", addr=0x317902, ret="long long", args="fs_file *f, int unused, long long off, int whence",
         ref="src/fw.c:132,143", note="returns new position as s64"),
    dict(name="ref_mpl",           kind="func", addr=0x33C68, ret="int", args="u32 pool, u32 *info, u32 a, u32 b",
         ref="src/fw.c:158", note="p_call(fn,3,(u32)r,0,0): fixed-pool query {wtskid,fmplsz,fblksz}"),
    dict(name="pget_mpl",          kind="func", addr=0x2EA1C, ret="int", args="u32 pool, u32 size, void **out, u32 a",
         ref="src/fw.c:161", note="p_call(fn,3,size,(u32)&p,0); never blocks"),
    dict(name="rel_mpl",           kind="func", addr=0x2F244, ret="int", args="u32 pool, void *p, u32 a, u32 b",
         ref="src/fw.c:164", note="p_call(fn,3,(u32)p,0,0)"),
    dict(name="msg_recv",          kind="func", addr=0x2B903E, ret="int", args="int msgid, void *buf, int timeout",
         ref="src/native.c:63", note="`int (*)(int, void *, int)`"),
    dict(name="msg_send",          kind="func", addr=0x2B8F1C, ret="int", args="u32, u32, u32, u32, u32, u32, u32, int",
         ref="src/native.c:130", note="`int (*)(u32,u32,u32,u32,u32,u32,u32,int)`"),
    dict(name="key_scan",          kind="func", addr=0x164F82, ret="u32", args="void *key",
         ref="src/tramp.S:18", note="replaces `bl 0x164f82`; r0 = firmware key struct"),
    dict(name="touch_scan",        kind="func", addr=0x3700F6, ret="int", args="void *rec, int arg",
         ref="src/tramp.S:74", note="replaces `bl 0x3700f6`; r0 = touch record, r1 = 0"),
    dict(name="ip_reg_lookup",     kind="func", addr=0xF7024, ret="void *", args="u32 type, u32 index",
         ref="src/tramp.S:29", note="replaces `bl 0xf7024`; r0 = type, r1 = index -> register image"),
    dict(name="ui_redraw",         kind="func", addr=0x2BD114, ret="void", args="void",
         ref="src/fw.c:26", note="UI redraw request (menu handler tail)"),
    dict(name="expo_ec_set",       kind="func", addr=0x366338, ret="void", args="u32 ec",
         ref="src/expo.c:21", note="EC setter, must run in the UI task"),
    dict(name="quality_set",       kind="func", addr=0x36C134, ret="void", args="u32 qid",
         ref="src/expo.c:22", note="quality setter, must run in the UI task"),
    dict(name="style_set",         kind="func", addr=0x392078, ret="int", args="u32 style, u32 apply",
         ref="src/native.c:142", note="setter(style, 0) mirrors + apply flag"),
    dict(name="quality_list",      kind="data", addr=0x1D2100C, ret="u32", args="quality_list_addr",
         ref="src/feat.c:223", note=".data value list of the quality menu item (NOT an entry point)"),
    dict(name="egl_wait_client",   kind="func", addr=0x98B31F, ret="u32", args="void",
         ref="src/disp.c:27", note="EGL sync point for the current GUI-thread context"),
    dict(name="lock13_acquire",    kind="func", addr=0x2B5781, ret="void", args="u32 id, u32 *ctx",
         ref="src/disp.c:23", note="spinlock 0x13, IRQs off"),
    dict(name="lock13_release",    kind="func", addr=0x2B5B21, ret="void", args="u32 id, u32 *ctx",
         ref="src/disp.c:24", note="spinlock 0x13 release"),
    dict(name="plane_set_source",  kind="func", addr=0xD027A, ret="int", args="u32 *src, u32 cb",
         ref="src/disp.c:22", note="AVIO_PLANE_SetGfxDisplaySource(struct *, cb)"),
    dict(name="mfa_open",          kind="func", addr=0x21795E, ret="int", args="int mode, int cause, int x, int y, int flag",
         ref="src/g9_afscope.c:4", note="(mode 1/2/3, cause 1..4, x, y, flag) -> 1 opened"),
    dict(name="mfa_close",         kind="func", addr=0x292CB2, ret="int", args="void",
         ref="src/g9_afscope.c:5", note="close + LV zoom off"),
    dict(name="mfa_state",         kind="func", addr=0x292BDC, ret="int", args="void",
         ref="src/g9_afscope.c:6", note="0 closed, 1 frame, 2 enlarged"),
    dict(name="mfa_raw",           kind="func", addr=0x292B34, ret="int", args="int mode, int x, int y, int flag",
         ref="src/g9_afscope.c:7", note="bare open, no gate"),
    dict(name="mfa_modesel",       kind="func", addr=0x292E6E, ret="int", args="int which",
         ref="src/g9_afscope.c:8", note="(1) -> 2 FULL / 3 PIP"),
    dict(name="mfa_mag",           kind="func", addr=0x28CB02, ret="void", args="int mag100",
         ref="src/g9_afscope.c:9", note="(mag x100) -> U 0x400cc + S+0x1b4"),
    dict(name="hdmi_request",      kind="func", addr=0x36B1A6, ret="int", args="u32 *cfg, int flag",
         ref="src/usbcam.h:231", note="HDMI manager output request -> transition 0x36b04a"),
    dict(name="vfmt_change",       kind="func", addr=0x2B6BEE, ret="int", args="const u32 *cfg, int flag",
         ref="src/usbcam.h:245", note="AVIO_ChangeVFmt_by_AVJ(cfg[12], 1)"),
    dict(name="memmode_word",      kind="data", addr=0x3C5B1F4, ret="u32", args="memmode_word_addr",
         ref="src/fw.c:287", note="current memory-mode word (0x18 = live view); NOT an entry point"),
]

PROGRAM_BASE = 0x03E80000          # evidence: reports/gx9-mapping-status.md §2
PROGRAM_IMAGE = "out/gx9_dec/03_program.bin"


# ----------------------------------------------------------------------------- helpers

def hx(v: int) -> str:
    return f"{v:#x}"


def load_equivalents(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for name, rec in data.items():
        try:
            dst = int(str(rec.get("dst", "0")), 16)
        except ValueError:
            continue
        out[name] = {
            "dst": dst,
            "record": rec,
            "src_func": rec.get("src_func"),
            "ratio": rec.get("ratio"),
            "margin": rec.get("margin"),
            "note": rec.get("note", ""),
        }
    return out


def load_union(path: Path) -> dict:
    """v1.2 address -> row dict (dst, klass, region, evidence)."""
    rows = {}
    if not path.exists():
        return rows
    with path.open(encoding="utf-8") as f:
        header = f.readline().rstrip("\n").split("\t")
        idx = {name: i for i, name in enumerate(header)}
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            try:
                src = int(parts[idx.get("v12", 0)], 16)
                dst = int(parts[idx.get("gx9", 2)], 16)
            except ValueError:
                continue
            rows[src] = {
                "dst": dst,
                "klass": parts[idx["class"]] if "class" in idx and len(parts) > idx["class"] else "",
                "region": parts[idx["region"]] if "region" in idx and len(parts) > idx["region"] else "",
                "evidence": parts[idx["evidence"]] if "evidence" in idx and len(parts) > idx["evidence"] else "",
            }
    return rows


class Validator:
    """Check a candidate GX9 address against the decrypted program image."""

    def __init__(self, image_path: Path, base: int):
        self.base = base
        self.data = b""
        if image_path.exists():
            self.data = image_path.read_bytes()
        try:
            import capstone  # type: ignore
            self.md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
        except Exception:
            self.md = None

    def check(self, dst: int) -> dict:
        info = {"addr": hx(dst), "checked": False}
        if not self.data:
            info["reason"] = "decrypted program image not available"
            return info
        off = (dst & ~1) - self.base
        if off < 0 or off + 4 > len(self.data):
            info["reason"] = f"outside {hx(self.base)}..{hx(self.base + len(self.data))}"
            return info
        info.update(checked=True, offset=hx(off), bytes=self.data[off:off + 4].hex())
        first_half = int.from_bytes(self.data[off:off + 2], "little")
        info["padding"] = first_half == 0x0000
        if self.md is not None:
            ins = next(self.md.disasm(self.data[off:off + 8], dst & ~1), None)
            if ins is not None:
                info["first_insn"] = f"{ins.mnemonic} {ins.op_str}".strip()
        return info


def scan_src_refs(src_root: Path, addr: int) -> list[str]:
    """Where the v1.2 literal appears in upstream sources (evidence, not a gate)."""
    if not src_root.exists():
        return []
    pat = re.compile(r"0x0*%x\b" % addr, re.IGNORECASE)
    hits = []
    for p in sorted(src_root.rglob("*")):
        if not p.is_file() or p.suffix not in {".c", ".h", ".S", ".inc"}:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for ln, line in enumerate(text.splitlines(), 1):
            if pat.search(line):
                hits.append(f"{p.relative_to(src_root.parent).as_posix()}:{ln}")
                break
    return hits


# ----------------------------------------------------------------------------- parse gx80.h

def parse_gx80(path: Path) -> list[dict]:
    entries = []
    for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = FW_RE.search(line)
        if m:
            ret, name, addr = m.group(1).strip(), m.group(2), m.group(3)
            am = FW_ARGS_RE.search(line)
            entries.append(dict(name=name, kind="fw", addr=int(addr, 16), ret=ret,
                                args=(am.group(1).strip() if am and am.group(1) else ""),
                                line=ln, raw=line, fmt="FW"))
            continue
        r = RAW_RE.search(line)
        a = RAW_ADDR_RE.search(line)
        if r and a:
            sm = RAW_SIG_RE.search(line)
            entries.append(dict(name=r.group(1), kind="raw", addr=int(a.group(1), 16),
                                ret=(sm.group(1).strip() if sm else ""),
                                args=(sm.group(3).strip() if sm else ""),
                                line=ln, raw=line, fmt="RAW"))
    return entries


# ----------------------------------------------------------------------------- resolve

def resolve_entry(entry: dict, eq: dict, union: dict, val: Validator) -> dict:
    name, addr = entry["name"], entry["addr"]
    out = dict(entry)
    out["gx80"] = hx(addr)
    out["gx9"] = None
    out["via"] = None
    out["evidence"] = ""
    out["reason"] = ""
    out["conflicts"] = []
    out["overridden"] = False

    cands = []
    if name in eq and eq[name]["dst"]:
        rec = eq[name]
        cands.append(dict(via="equivalents.json", dst=rec["dst"],
                          evidence=f"src_func {rec['src_func']} ratio {rec['ratio']} margin {rec['margin']}"))
    u = union.get(addr)
    if u and u["klass"] == "high" and u["dst"]:
        cands.append(dict(via="gx9_addrmap_union.tsv high", dst=u["dst"], evidence=u["evidence"]))

    # dedupe identical targets, keep first provenance
    seen, uniq = set(), []
    for c in cands:
        if c["dst"] not in seen:
            seen.add(c["dst"])
            uniq.append(c)

    if not uniq:
        if u:
            out["reason"] = f"union class {u['klass']} ({u['region']}): no GX9 equivalent"
        else:
            out["reason"] = "missing from union map and equivalents.json"
        out["validation"] = {}
        return out

    if len(uniq) == 1:
        c = uniq[0]
        v = val.check(c["dst"])
        out.update(validation=v)
        if v.get("padding"):
            out["reason"] = (f"{c['via']} points at 0x0000 padding ({c['dst']:#x}); "
                             f"refusing to emit an address into the middle of padding")
            return out
        out.update(gx9=c["dst"], via=c["via"], evidence=c["evidence"])
        return out

    # disagreement: validate both, let the image break the tie
    checks = [(c, val.check(c["dst"])) for c in uniq]
    for c, v in checks:
        out["conflicts"].append({"via": c["via"], "addr": hx(c["dst"]), "evidence": c["evidence"],
                                 "validation": v})
    if not all(v.get("checked") for _c, v in checks):
        # fail-closed: two sources disagree and we cannot look at the image to decide
        out["reason"] = ("two candidates disagree and the decrypted program image is "
                         "unavailable for a tie-break")
        return out
    pads = [c for c, v in checks if v.get("padding")]
    good = [c for c, v in checks if not v.get("padding")]
    if len(pads) == len(checks):
        out["reason"] = "both candidates point at 0x0000 padding"
        return out
    if len(good) == 1:
        # the image proves one candidate is padding: override the name-priority rule
        pick = good[0]
        out.update(gx9=pick["dst"], via=pick["via"], evidence=pick["evidence"],
                   validation=val.check(pick["dst"]), overridden=True)
        out["override_reason"] = (
            f"{pads[0]['dst']:#x} ({pads[0]['via']}) starts at 0x0000 padding; "
            f"{pick['dst']:#x} ({pick['via']}) starts at a real instruction")
        return out
    # both look like code: keep the documented priority (equivalents.json) and flag it
    pick = uniq[0]
    out.update(gx9=pick["dst"], via=pick["via"], evidence=pick["evidence"], validation=checks[0][1])
    out["conflict_unresolved"] = True
    return out


# ----------------------------------------------------------------------------- emit

def err_line(name: str, addr: int, reason: str) -> str:
    msg = f'gx9 unresolved: {name} (gx80 {hx(addr)}) -- {reason}'
    msg = msg.replace('"', "'").replace("\\", "/")
    return f'#error "{msg}"'


def emit_strict(src_lines: list[str], base_entries: list[dict], extra_entries: list[dict],
                results: dict, out_path: Path, sources: str) -> tuple[int, int]:
    """Rewrite sdk/gx80.h in place: keep every non-entry line (types, macros,
    comments), rewrite resolved entries, replace unresolved entries with #error,
    then append the hard-coded entries from src/."""
    by_line = {e["line"]: e for e in base_entries}
    lines = []
    resolved = unresolved = 0

    for ln, line in enumerate(src_lines, 1):
        e = by_line.get(ln)
        if e is None:
            lines.append(line)
            continue
        r = results[e["name"]]
        if r["gx9"] is None:
            unresolved += 1
            lines.append(err_line(e["name"], e["addr"], r["reason"]))
            continue
        resolved += 1
        dst = r["gx9"]
        if e["kind"] == "fw":
            m = FW_RE.search(line)
            new = line[:m.start(3)] + hx(dst) + line[m.end(3):]
            note = f"  /* was {hx(e['addr'])}; {r['via']}"
            if r.get("overridden"):
                bad = next((c["addr"] for c in r["conflicts"] if c["validation"].get("padding")), "?")
                note += f"; equivalents said {bad} = 0x0000 padding, rejected"
            note += " */"
            lines.append(new + note)
        else:  # raw pointer, ARM mode: address stays even, no |1
            m = RAW_ADDR_RE.search(line)
            new = line[:m.start(1)] + hx(dst) + line[m.end(1):]
            new += f"  /* was {hx(e['addr'])}; {r['via']}; ARM-mode, address kept even */"
            lines.append(new)

    lines += [
        "",
        "/* -------------------------------------------------------------------------",
        " * Entries upstream NOVA hard-codes in src/ instead of sdk/gx80.h.",
        " * refs: reports/nova-port-spec.md 2.1 + the call site named on each line.",
        " * ------------------------------------------------------------------------- */",
    ]
    for e in extra_entries:
        r = results[e["name"]]
        if r["gx9"] is None:
            unresolved += 1
            lines.append(err_line(e["name"], e["addr"], r["reason"]) + f"  /* {e['ref']} */")
            continue
        resolved += 1
        dst = r["gx9"]
        if e["kind"] == "data":
            lines.append(f"static u32 const {e['args']} __attribute__((unused)) = (u32)({hx(dst)});"
                         f"  /* data address, not an entry point; was {hx(e['addr'])}; "
                         f"{e['ref']}; {r['via']} */")
        else:
            lines.append(f"FW({e['ret']}, {e['name']}, {hx(dst)}, {e['args']});"
                         f"  /* was {hx(e['addr'])}; {e['ref']}; {r['via']} */")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        f"/* {resolved} resolved, {unresolved} unresolved from {sources}.\n"
        " * Generated by port/gx9/gen_sdk_gx9.py -- DO NOT EDIT.\n"
        " *\n"
        " * This header is the fail-closed contract: a build that includes it cannot produce a\n"
        " * payload while any firmware entry point is unmapped.  Unresolved entries below are\n"
        " * UNCONDITIONAL #error.  Do not weaken one into a stub; get the mapping instead.\n"
        " */\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return resolved, unresolved


def emit_probe(entries: list[dict], results: dict, out_path: Path) -> tuple[int, int]:
    """Resolved-only subset: unresolved entries are ABSENT, not stubbed."""
    lines = [
        "typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;",
        "typedef struct { u8 raw[0x20]; } fs_file;",
        "typedef struct { u32 tskatr; u32 exinf; void (*task)(u32 exinf); u32 itskpri; u32 stksz; void *stk; } T_CTSK;",
        "#define TA_ACT 2",
        "#ifndef GX9_FWX",
        "#define GX9_FWX(ret, name, addr, ...) static ret (* const name)(__VA_ARGS__) __attribute__((unused)) = "
        "(ret (*)(__VA_ARGS__))((addr) | 1)",
        "#define GX9_RAW(ret, name, addr, ...) static ret (* const name)(__VA_ARGS__) __attribute__((unused)) = "
        "(ret (*)(__VA_ARGS__))(addr)",
        "#endif",
        "",
    ]
    resolved = skipped = 0
    for e in entries:
        r = results[e["name"]]
        if r["gx9"] is None:
            skipped += 1
            continue
        resolved += 1
        if e["kind"] == "data":
            lines.append(f"static u32 const {e['args']} __attribute__((unused)) = (u32)({hx(r['gx9'])});"
                         f"  /* {e['name']}, data address, was {hx(e['addr'])} */")
        elif e["kind"] == "raw":
            lines.append(f"GX9_RAW({e['ret']}, {e['name']}, {hx(r['gx9'])}, {e['args']});"
                         f"  /* was {hx(e['addr'])}; {r['via']}; ARM-mode */")
        else:
            lines.append(f"GX9_FWX({e['ret']}, {e['name']}, {hx(r['gx9'])}, {e['args']});"
                         f"  /* was {hx(e['addr'])}; {r['via']} */")
    out_path.write_text(
        "/* GX9 PROBE SUBSET -- generated by port/gx9/gen_sdk_gx9.py; DO NOT USE FOR NOVA.\n"
        f" * {resolved} resolved entries; {skipped} unresolved entries are DELIBERATELY ABSENT.\n"
        " * Any use of an absent entry is an undeclared identifier (compile error), so this\n"
        " * header cannot be used to smuggle unresolved firmware addresses into a build.\n"
        " */\n"
        "#pragma once\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return resolved, skipped


# ----------------------------------------------------------------------------- main

def main(argv=None) -> int:
    here = Path(__file__).resolve().parent
    nova = here.parent.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gx80", default=str(nova / "repo/developer/sdk/gx80.h"))
    ap.add_argument("--equivalents", default=str(nova / "out/equivalents.json"))
    ap.add_argument("--union", default=str(nova / "out/gx9_port/gx9_addrmap_union.tsv"))
    ap.add_argument("--image", default=str(nova / PROGRAM_IMAGE))
    ap.add_argument("--image-base", default=hex(PROGRAM_BASE))
    ap.add_argument("--out", default=str(here / "sdk/gx9.h"))
    ap.add_argument("--probe-out", default=str(here / "sdk/gx9_probe.h"))
    ap.add_argument("--report", default=str(nova / "out/gx9_sdk_report.json"))
    a = ap.parse_args(argv)

    gx80_path = Path(a.gx80)
    if not gx80_path.exists():
        print(f"gen_sdk_gx9: missing {gx80_path}", file=sys.stderr)
        return 1

    eq = load_equivalents(Path(a.equivalents))
    union = load_union(Path(a.union))
    val = Validator(Path(a.image), int(a.image_base, 16))
    src_root = nova / "repo/developer/src"

    base_entries = parse_gx80(gx80_path)
    if not base_entries:
        print(f"gen_sdk_gx9: no FW()/raw entries found in {gx80_path}", file=sys.stderr)
        return 1

    extra_entries = []
    for e in EXTRA:
        rec = dict(e)
        rec["fmt"] = "EXTRA"
        rec["line"] = 0
        rec["raw"] = ""
        extra_entries.append(rec)

    entries = base_entries + extra_entries
    results = {}
    for e in entries:
        results[e["name"]] = resolve_entry(e, eq, union, val)

    # source evidence for the extras (the gx80.h entries point at the header itself)
    for e in extra_entries:
        results[e["name"]]["src_refs"] = scan_src_refs(src_root, e["addr"])

    resolved = [r for r in results.values() if r["gx9"] is not None]
    unresolved = [r for r in results.values() if r["gx9"] is None]
    conflicts = [r for r in results.values() if r["conflicts"]]
    overrides = [r for r in results.values() if r["overridden"]]

    sources = (f"repo/developer/sdk/gx80.h ({len(base_entries)} entries) + "
               f"{len(extra_entries)} hard-coded entries (reports/nova-port-spec.md 2.1)")
    src_lines = gx80_path.read_text(encoding="utf-8").splitlines()
    n_res, n_unres = emit_strict(src_lines, base_entries, extra_entries, results, Path(a.out), sources)
    n_probe, _ = emit_probe(entries, results, Path(a.probe_out))

    report = {
        "tool": "port/gx9/gen_sdk_gx9.py",
        "gx80_header": str(gx80_path),
        "equivalents": str(a.equivalents),
        "union_map": str(a.union),
        "image": a.image,
        "image_base": a.image_base,
        "totals": {
            "entries": len(entries),
            "from_gx80_h": len(base_entries),
            "hardcoded_extras": len(extra_entries),
            "resolved": len(resolved),
            "unresolved": len(unresolved),
            "conflicts": len(conflicts),
            "overrides": len(overrides),
        },
        "entries": [
            dict({k: r.get(k) for k in ("name", "kind", "gx80", "via", "evidence", "reason",
                                        "conflicts", "overridden", "override_reason", "validation",
                                        "src_refs", "line", "ref", "note")},
                 gx9=(hx(r["gx9"]) if r["gx9"] is not None else None))
            for r in results.values()
        ],
        "unresolved": [{"name": r["name"], "gx80": r["gx80"], "reason": r["reason"]} for r in unresolved],
    }
    rp = Path(a.report)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")

    print(f"GX9 SDK: {len(entries)} entries "
          f"({len(base_entries)} from sdk/gx80.h + {len(extra_entries)} hardcoded) -> {a.out}")
    print(f"  resolved {len(resolved)}, unresolved {len(unresolved)}, "
          f"conflicts {len(conflicts)}, overrides {len(overrides)}")
    print(f"  probe subset: {n_probe} resolved entries -> {a.probe_out}")
    if overrides:
        for r in overrides:
            print(f"  OVERRIDE {r['name']}: {r['override_reason']}")
    for r in resolved:
        print(f"    {r['name']:<18} {r['gx80']:>10} -> {hx(r['gx9']):>10}  {r['via']}")
    if unresolved:
        print(f"  UNRESOLVED ({len(unresolved)}) -- emitted as #error:")
        for r in unresolved:
            print(f"    {r['name']:<18} {r['gx80']:>10}  {r['reason']}")
    print(f"  report: {a.report}")
    return 0 if not unresolved else 2


if __name__ == "__main__":
    sys.exit(main())
