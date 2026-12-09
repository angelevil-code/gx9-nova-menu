#!/usr/bin/env python3
"""test_parse_dump.py -- offline self-test of parse_dump.py, built from the GX9 ROM template.

The payload cannot run on a PC, so the log FORMAT is exercised from the other side: this script
manufactures logs in exactly the format out/GX9LDR_NAVPROBE.BIN writes, using the real ROM template
(out/gx9_dec/03_program.bin at 0x0472E69C) as the source of truth, and then asserts that the parser

  * restores every block byte for byte from the [hex] lines,
  * re-derives the template comparison itself (required windows identical, the live head differing),
  * decodes the 22-row value table and its flags distribution,
  * lists the G_BLOCK candidates and re-finds them by scanning the restored bytes,
  * validates the My Menu experiment (row content, the copied sub, the post dump, the revert),
  * catches every kind of corruption: a flipped hex byte, a lying cmp count, a truncated block, a
    template that really differs, a bogus injected id, a post dump that changed more than the row.

usage: python port/gx9/navprobe/test_parse_dump.py [--template out/gx9_dec/03_program.bin]
exit 0 = every assertion passed.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

import parse_dump as P                                                    # noqa: E402

PASS = 0
FAIL = 0
FAILS: list[str] = []


def ck(ok, what, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS %s" % what)
    else:
        FAIL += 1
        FAILS.append(what)
        print("  FAIL %s    %s" % (what, detail))
    return ok


def hexlines(addr: int, data: bytes, width: int = 32) -> list:
    out = []
    for o in range(0, len(data), width):
        c = data[o:o + width]
        out.append("[hex] %08X: %s" % (addr + o, " ".join("%02X" % b for b in c)))
    return out


def hx(b: bytes) -> str:
    return " ".join("%02X" % x for x in b)


def build_log(tpl: bytes, *, inject: bool = False, revert: bool = True,
              refuse: int | None = None, wrote_override: bytes | None = None,
              post_extra: dict | None = None) -> tuple:
    """The log NAVPROBE would write against a camera whose menu block is the copy of `tpl`.

    Returns (log bytes, expected {name: bytes}) so the test can compare against the exact bytes the
    payload would have seen, not against the template (the head is deliberately modified)."""
    menu = bytearray(tpl[0x0000:0x1000])
    blocks = {
        "menu":   (0x05EB0000, menu),
        "pgt2":   (0x05EB2000, bytearray(tpl[0x2000:0x2400])),
        "vtab":   (0x05EB23C0, bytearray(tpl[0x23C0:0x25C0])),
        "subt":   (0x05EB1F80, bytearray(tpl[0x1F80:0x2080])),
        "regA":   (0x05EB0530, bytearray(tpl[0x0530:0x05B0])),
        "regB":   (0x05EB0590, bytearray(tpl[0x0590:0x05F0])),
        "pt0e":   (0x05EB08E0, bytearray(tpl[0x08E0:0x0AE0])),
        "mymenu": (0x05EB9660, bytearray(tpl[0x9660:0x9760])),
    }
    mirror = bytes(((i * 37 + 11) & 0xFF) for i in range(0x40))

    # the live head always differs by a few bytes in reality; make that explicit and countable
    menu[0x7C] = 0x01
    menu[0x80] = 0x01
    for i, v in enumerate((0x79, 0x7F, 0x0B, 0x04, 0x79, 0xE1, 0x0B, 0x04)):
        menu[0x88 + i] = v
    # a synthetic G_BLOCK candidate the payload must also find, inside the dumped menu region
    struct.pack_into("<HH", menu, 0x300, 0, 0x0123)      # page 0, item 0x0123
    struct.pack_into("<H", menu, 0x304, 0x0007)          # value
    menu[0x30A] = 2                                      # level
    struct.pack_into("<I", menu, 0x30C, 0x05EB0800)      # table

    cmps = [("menu", 0x05EB0000, 0x0000, 0x0400),
            ("menu", 0x05EB0800, 0x0800, 0x0400),
            ("pgt2", 0x05EB2000, 0x2000, 0x0400)]

    def cmp_counts(bname: str, ram: int, off: int, ln: int):
        buf, base = blocks[bname][1], blocks[bname][0]
        a = ram - base
        same = sum(1 for i in range(ln) if buf[a + i] == tpl[off + i])
        return same, ln - same

    allc = {}
    for _n, (a, d) in blocks.items():
        for h in P.find_gblock(bytes(d), a):
            allc.setdefault(h["addr"], h)
    allc = [allc[a] for a in sorted(allc)]
    total_matches = len(allc) + 1          # + the candidate outside the dumped blocks

    out = []
    out.append("[probe] navprobe=1 v=2 gxld=00002C40")
    out.append("[probe] when=entry verdict=DUMPMENU patched=0 hooked=0 t0=0")
    out.append("[probe] cfg=8 cfgfile=1 probe=1 dumpmenu=1 hookreq=1 hook=0 draw=0 intact=0 "
               "repair=0 frames=300 hold=8000")
    out.append("[probe] settle=3000 samples=3 sample_ms=1000 inject=%d revert=%d why=0x00"
               % (1 if inject else 0, 1 if revert else 0))
    out.append("[probe] scan lo=05E00000 hi=06400000 step=4 segs=5 levelmax=3 itemmax=0200")
    out.append("[probe] layout page=0x00 item=0x02 value=0x04 level=0x0A table=0x0C save=0028 "
               "menu_len=00028D7C")
    for s, t in ((1, 3000), (2, 4000), (3, 5000)):
        out.append("[probe] sample=%d t=%d" % (s, t))
        for name, (addr, data) in blocks.items():
            out.append("[probe] rgn %s=%08X len=%08X fnv=%08X diff=0"
                       % (name, addr, len(data), P.fnv32(bytes(data))))
        out.append("[probe] rgn mirror=%08X len=%08X fnv=%08X diff=0"
                   % (0x06137C90, 0x40, P.fnv32(mirror)))
        for bname, ram, off, ln in cmps:
            same, diff = cmp_counts(bname, ram, off, ln)
            out.append("[probe] cmp %08X vs tpl: same=%d diff=%d len=%08X" % (ram, same, diff, ln))
        out.append("[probe] matches=%d detail=%d wide=0" % (total_matches, total_matches))
    for name, (addr, data) in blocks.items():
        out.append("[probe] block=%08X len=%08X name=%s" % (addr, len(data), name))
        out.extend(hexlines(addr, bytes(data)))
    out.append("[probe] block=%08X len=%08X name=mirror" % (0x06137C90, 0x40))
    out.extend(hexlines(0x06137C90, mirror))
    out.append("[probe] cmpdiffs=3 shown=3")
    out.append("[probe] cmpdiff 05EB0000 off=0000007C ram=01 tpl=00")
    out.append("[probe] seg i=0 lo=06130000 hi=06140000 hits=1")
    out.append("[probe] seg i=1 lo=05E00000 hi=05EB0000 hits=0")
    for h in allc:
        out.append("[probe] match addr=%08X page=%04X item=%04X value=%04X level=%d table=%08X"
                   % (h["addr"], h["page"], h["item"], h["value"], h["level"], h["table"]))
        out.append("[hex] %08X: %s" % (h["addr"], hx(h["raw"])))
    outside = (0x0613B47C, 0, 0, 0, 0, 0x05EB9E90)
    raw_out = bytes.fromhex("000000000000000001000000909EEB05" + "00" * 0x18)
    out.append("[probe] match addr=%08X page=%04X item=%04X value=%04X level=%d table=%08X"
               % outside)
    out.append("[hex] %08X: %s" % (outside[0], hx(raw_out)))

    # ---- the optional experiment
    patched = 0
    if inject or refuse is not None:
        pre = bytes(blocks["mymenu"][1][0:8])
        out.append("[inject] pre=05EB9660:%s" % "".join(" %02X" % b for b in pre))
        sub = struct.unpack_from("<I", tpl, 0x92C)[0]
        out.append("[inject] sub_src=05EB0928 sub=%08X" % sub)
        if refuse is not None:
            out.append("[inject] refuse=0x%02X reason=slot_not_zero" % refuse)
        else:
            wrote = bytearray([0x19, 0x00, 0x04, 0x01]) + struct.pack("<I", sub)
            if wrote_override is not None:
                wrote = bytearray(wrote_override)
            out.append("[inject] wrote=%s readback=%s match=1"
                       % ("".join(" %02X" % b for b in wrote), "".join(" %02X" % b for b in wrote)))
            patched = 1
            post = bytearray(blocks["mymenu"][1])
            post[0:8] = wrote
            if post_extra:
                for o, v in post_extra.items():
                    post[o] = v
            out.append("[probe] block=%08X len=%08X name=mymenu_post" % (0x05EB9660, 0x100))
            out.extend(hexlines(0x05EB9660, bytes(post)))
            if revert:
                out.append("[inject] revert=ok readback=%s"
                           % "".join(" %02X" % b for b in pre))
            else:
                out.append("[inject] revert=skipped readback=%s"
                           % "".join(" %02X" % b for b in wrote))
    out.append("[probe] samples_done=3 cut=0 patched=%d hooks=0" % patched)
    out.append("[probe] total_matches=%d detail=%d wide=0 m1=%d m2=%d m3=%d"
               % (total_matches, total_matches, total_matches, total_matches, total_matches))
    out.append("[probe] ovf=0 logfail=0 flushes=5 why=0x00")
    out.append("[probe] log=a:\\NOVAHOLD.LOG bytes=0")
    out.append("[probe] done=1")
    expected = {k: bytes(v[1]) for k, v in blocks.items()}
    return "\n".join(out).encode("latin-1") + b"\n", expected


def run_main(argv) -> tuple:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        rc = P.main(argv)
    return rc, buf.getvalue()


def write_log(path: Path, log: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(log)
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=str(ROOT / "out" / "gx9_dec" / "03_program.bin"))
    ap.add_argument("--keep", default=str(HERE / "out" / "selftest.log"),
                    help="where to write the manufactured log")
    a = ap.parse_args()

    tpl_path = Path(a.template)
    if not tpl_path.is_file():
        raise SystemExit("missing ROM template %s (the self-test needs out/gx9_dec/03_program.bin)"
                         % tpl_path)
    tpl = P.load_template(tpl_path)
    print("test_parse_dump: template %s (+%06X), %d B available"
          % (tpl_path.name, P.TPL_ADDR - P.TPL_BASE, len(tpl)))

    log, expect = build_log(tpl)
    keep = write_log(Path(a.keep), log)
    print("test_parse_dump: manufactured log %d B -> %s" % (len(log), keep))

    # ------------------------------------------------------------------ 1. restore
    print("\n1. restore: the [hex] lines must rebuild every block byte for byte")
    d = P.parse_log(log.decode("latin-1"), path=str(keep))
    ck(list(d.blocks) == [b[1] for b in P.BLOCKS],
       "A1 the nine blocks are found in order", "got %s" % [hex(x) for x in d.blocks])
    ck(d.blocks.get(0x05EB0000) == expect["menu"], "A2 05EB0000 restored byte for byte")
    ck(d.blocks.get(0x05EB2000) == expect["pgt2"], "A3 05EB2000 restored byte for byte")
    ck(d.blocks.get(0x05EB23C0) == expect["vtab"], "A4 05EB23C0 restored byte for byte")
    ck(d.blocks.get(0x05EB1F80) == expect["subt"], "A5 05EB1F80 restored byte for byte")
    ck(d.blocks.get(0x05EB0530) == expect["regA"], "A6 the page registry A is restored")
    ck(d.blocks.get(0x05EB0590) == expect["regB"], "A7 the page registry B is restored")
    ck(d.blocks.get(0x05EB08E0) == expect["pt0e"], "A8 page 0's 32-row table is restored")
    ck(d.blocks.get(0x05EB9660) == expect["mymenu"], "A9 the My Menu slot area is restored")
    ck(len(d.blocks.get(0x06137C90, b"")) == 0x40, "A10 the 0x40-byte mirror is restored")
    ck(len(d.matches) >= 2, "A11 the match lines are parsed", "got %d" % len(d.matches))
    ck(all(m.raw and len(m.raw) == P.GB_SAVE for m in d.matches),
       "A12 every match carries its 0x28 raw bytes")

    rep = P.analyse(d, tpl)
    win = {w["name"]: w for w in rep["windows"]}

    # ------------------------------------------------------------------ 2. template comparison
    print("\n2. template comparison: re-derived from the restored bytes, not trusted from the log")
    ck(win["pt1"]["diff"] == 0 and win["pt1"]["same"] == 0x400,
       "B1 page table +0x2000 is identical to the template (1024/1024)")
    ck(win["vtab"]["diff"] == 0 and win["vtab"]["same"] == 0x200,
       "B2 value table +0x23C0 is identical (512/512)")
    ck(win["subt"]["diff"] == 0 and win["subt"]["same"] == 0x100,
       "B3 sub-table +0x1F80 is identical (256/256)")
    ck(win["regA"]["diff"] == 0 and win["regB"]["diff"] == 0,
       "B4 both page registries are identical to the template")
    ck(win["mymenu"]["diff"] == 0, "B5 the My Menu slot area is identical (all slots empty)")
    head_diff = sum(1 for i in range(0x800) if expect["menu"][i] != tpl[i])
    ck(win["head"]["diff"] == head_diff,
       "B6 the live head differs by exactly the %d bytes the camera changed" % head_diff,
       "got %d" % win["head"]["diff"])
    ck(win["head"]["first_diffs"][0]["off"] == 0x7C,
       "B7 the first differing head offset is +0x7C", str(win["head"]["first_diffs"][:1]))
    ck(rep["menu_consistent"] is True,
       "B8 verdict: the menu block is consistent with the ROM template")
    ck(all(w["name"] != "mirror" for w in rep["windows"]),
       "B9 the mirror is not compared against the template (it is not part of the copy)")

    # ------------------------------------------------------------------ 3. value table
    print("\n3. value table: 22 rows of {u16 id, u16 flags, u32 ptr}, 0xFFFF-terminated")
    vt = rep["value_table"]
    ck(vt is not None and vt["count"] == 22, "C1 22 rows", "got %s" % (vt and vt["count"]))
    ck(vt["hist"] == {"0104": 21, "0102": 1}, "C2 flags distribution {0104: 21, 0102: 1}",
       str(vt["hist"]))
    ck(len(vt["selected"]) == 1 and vt["selected"][0]["id"] == "0007",
       "C3 exactly one selected row (flags 0102) and its id is 0x0007", str(vt["selected"]))
    ck(vt["selected"][0]["ptr"] == "05EB1AD0", "C4 the selected row's pointer is 05EB1AD0",
       str(vt["selected"][0]))

    # ------------------------------------------------------------------ 4. candidates
    print("\n4. G_BLOCK candidates: every recorded one re-checked, and the dumped bytes re-scanned")
    addrs = [m["addr"] for m in rep["matches"]]
    ck(any(m["addr"] == "05EB0300" and m["rule_ok"] for m in rep["matches"]),
       "D1 the injected candidate at 05EB0300 is listed and satisfies the rule", str(addrs))
    ck(any(m["addr"] == "0613B47C" for m in rep["matches"]),
       "D2 the candidate outside the dumped blocks is still listed")
    ck(rep["rescan_count"] == len(addrs) - 1,
       "D3 the independent re-scan finds exactly the in-block candidates",
       "rescan=%d recorded=%d" % (rep["rescan_count"], len(addrs)))
    ck(all(m["raw_ok"] for m in rep["matches"] if m["raw_ok"] is not None),
       "D4 every recorded candidate's 0x28 bytes match the restored block")
    ck(all(0x05EB0000 <= int(m["table"], 16) < 0x05EC0000 for m in rep["matches"]),
       "D5 every candidate's table points into 0x05EBxxxx")
    ck(rep["problems"] == [], "D6 a clean log produces no problems", str(rep["problems"]))

    # ------------------------------------------------------------------ 5. the My Menu experiment
    print("\n5. My Menu experiment: row content, the copied sub, the post dump, the revert")
    ilog, _ = build_log(tpl, inject=True, revert=True)
    write_log(Path(a.keep).with_name("selftest-inject.log"), ilog)
    i1 = P.analyse(P.parse_log(ilog.decode("latin-1"), path="inject"), tpl)
    j = i1["inject"]
    sub_tpl = struct.unpack_from("<I", tpl, 0x92C)[0]
    ck(j is not None and j["status"] == "applied", "G1 the injection is reported as applied",
       str(j))
    ck(j["sub"] == sub_tpl and j["sub_src"] == 0x05EB0928 and
       j["sub"] == struct.unpack_from("<I", bytes(j["wrote"]), 4)[0],
       "G2 the row's sub is the i.Dynamic table copied from page 0 row 9 (05EB0928)",
       "row=%08X tpl=%08X" % (j["sub"], sub_tpl))
    ck(bytes(j["wrote"])[0:4] == bytes([0x19, 0x00, 0x04, 0x01]),
       "G3 the row is {id 0x19, state 4, type 1}")
    ck(j["post_diff_only_row"] is True,
       "G4 the post dump differs from the pristine one only inside the 8-byte row",
       str(j.get("post_diff_runs")))
    ck(j["revert"] == "ok" and bytes(j["revert_rb"]) == bytes(j["pre"]),
       "G5 revert=ok puts the original 8 bytes back")
    ck(i1["problems"] == [], "G6 the injected log has no problems", str(i1["problems"]))

    r0 = P.analyse(P.parse_log(build_log(tpl, inject=True, revert=False)[0].decode("latin-1"),
                               path="rev0"), tpl)
    ck(r0["inject"]["revert"] == "skipped" and r0["problems"] == [],
       "G7 REVERT=0 (the row stays for the operator) parses cleanly", str(r0["problems"]))

    ref = P.analyse(P.parse_log(build_log(tpl, inject=True, refuse=0x41)[0].decode("latin-1"),
                                path="refuse"), tpl)
    ck(ref["inject"]["status"] == "refused" and ref["inject"]["refuse"] == 0x41 and
       ref["problems"] == [], "G8 a gate refusal is reported without being called a problem",
       str(ref["problems"]))

    bad_row = bytearray([0x20, 0x00, 0x04, 0x01]) + struct.pack("<I", sub_tpl)
    bad = P.analyse(P.parse_log(build_log(tpl, inject=True, wrote_override=bytes(bad_row))[0]
                                .decode("latin-1"), path="badid"), tpl)
    ck(any("expected" in p and "0019" in p for p in bad["problems"]),
       "G9 a written row with the wrong id is flagged", str(bad["problems"][:2]))

    extra = P.analyse(P.parse_log(build_log(tpl, inject=True, post_extra={0x40: 0xAA})[0]
                                  .decode("latin-1"), path="extra"), tpl)
    ck(any("beyond the 8-byte row" in p for p in extra["problems"]),
       "G10 a post dump that changed bytes outside the row is flagged",
       str(extra["problems"][:2]))

    fail = build_log(tpl, inject=True, revert=True)[0].replace(
        b"[inject] revert=ok", b"[inject] revert=fail")
    rf = P.analyse(P.parse_log(fail.decode("latin-1"), path="revfail"), tpl)
    ck(any("revert=fail" in p for p in rf["problems"]),
       "G11 revert=fail is reported as a problem", str(rf["problems"][:2]))

    # ------------------------------------------------------------------ 6. corruption
    print("\n6. corruption: the parser must catch what a bad card or a bad flight would produce")
    badh = bytearray(log)
    i = badh.index(b"[hex] 05EB0000:") + len(b"[hex] 05EB0000: ")
    badh[i:i + 2] = b"FF" if badh[i:i + 2] != b"FF" else b"00"
    r5 = P.analyse(P.parse_log(bytes(badh).decode("latin-1"), path="flip"), tpl)
    ck(any("fnv" in p for p in r5["problems"]),
       "E1 a flipped hex byte is caught by the block's fnv", str(r5["problems"][:2]))
    ck(any("cmp 05EB0000" in p for p in r5["problems"]),
       "E2 ... and by the re-derived template comparison", str(r5["problems"][:3]))

    lie = log.replace(b"[probe] cmp 05EB0800 vs tpl: same=1024 diff=0 len=00000400",
                      b"[probe] cmp 05EB0800 vs tpl: same=1000 diff=24 len=00000400")
    ck(lie != log, "E3 the lying-cmp log really differs")
    r6 = P.analyse(P.parse_log(lie.decode("latin-1"), path="lie"), tpl)
    ck(any("cmp 05EB0800" in p for p in r6["problems"]),
       "E4 a cmp line that lies about its counts is caught", str(r6["problems"][:2]))

    cut = log[:log.index(b"[hex] 05EB2000:") + 120]
    d7 = P.parse_log(cut.decode("latin-1"), path="cut")
    ck(any("log ends at" in p for p in d7.problems),
       "E5 a log truncated mid-dump is reported, not silently accepted", str(d7.problems[:2]))
    ck(0x05EB2000 not in d7.blocks, "E6 the truncated block is not half-restored as if it were whole")

    # a camera whose page table really differs: build the log from a modified template
    # (the cmp line for that window is dropped: the payload compares against ITS OWN template,
    #  which here is the modified one, so keeping the line would be a template-mismatch report
    #  rather than the "the camera's block differs" case this assertion is about)
    tpl2 = bytearray(tpl)
    tpl2[0x800] ^= 0x5A
    log2 = build_log(bytes(tpl2))[0].replace(
        b"[probe] cmp 05EB0800 vs tpl: same=1024 diff=0 len=00000400\n", b"")
    differ = write_log(Path(a.keep).with_name("selftest-differ.log"), log2)
    r8 = P.analyse(P.parse_log(log2.decode("latin-1"), path="differ"), tpl)
    ck(r8["menu_consistent"] is False, "E7 a page table that really differs is called DIFFERS")
    ck(any(w["name"] == "pt0" and w["diff"] == 1 for w in r8["windows"]),
       "E8 the window report names the byte that differs",
       str([(w["name"], w["diff"]) for w in r8["windows"]]))

    # ------------------------------------------------------------------ 7. CLI contract
    print("\n7. CLI: exit codes and --require-consistent")
    rc, _ = run_main([str(keep)])
    ck(rc == 0, "F1 a clean log exits 0", "rc=%d" % rc)
    rc, _ = run_main([str(keep), "--require-consistent"])
    ck(rc == 0, "F2 --require-consistent passes on a consistent log", "rc=%d" % rc)
    rc, out = run_main([str(differ), "--require-consistent"])
    ck(rc == 4, "F3 --require-consistent exits 4 when the block differs", "rc=%d" % rc)
    ck("MENU BLOCK: DIFFERS" in out, "F4 the report says so in words")
    norec = write_log(Path(a.keep).with_name("selftest-noblocks.log"), b"[probe] navprobe=1 v=2\n")
    rc, _ = run_main([str(norec)])
    ck(rc == 3, "F5 a log with no block lines exits 3", "rc=%d" % rc)
    rc, _ = run_main([str(keep), "--json"])
    ck(rc == 0, "F6 --json exits 0")
    rc, out = run_main([str(Path(a.keep).with_name("selftest-inject.log"))])
    ck(rc == 0 and "My Menu experiment" in out, "F7 the injected log reports the experiment")

    print("\ntest_parse_dump: %d passed, %d failed" % (PASS, FAIL))
    if FAILS:
        print("failed: " + ", ".join(FAILS))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
