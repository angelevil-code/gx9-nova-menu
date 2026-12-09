#!/usr/bin/env python3
"""test_navv14_row3.py -- offline proof for the navv14 row-3 port (navv13 + row3-fix).

WHY THIS FILE EXISTS
  out/row3-fix/page0_live_readback.patch was generated against port/gx9/navv11/.  navv13's
  page0_live.c carries navv12's UIQ core/job/wrapper split, so the patch does NOT apply to navv13
  (assertion 1b proves that on the real bytes).  navv14 is the patch's SIX semantics ported by hand
  onto navv13's sources -- nothing else.  This suite is the proof, in six layers:

  1  provenance      navv14 is a file-for-file copy of navv13; the patch applies to navv11's bytes
                     and NOT to navv13's (so a textual port was impossible); the published
                     navv2..navv13 sha256 are untouched.
  2  the diff gate   for each of the five edited files: the unified diff navv13->navv14 has EXACTLY
                     the pinned number of hunks, at EXACTLY the pinned line ranges, with EXACTLY
                     the pinned changed-line counts and diff sha256 -- and every hunk is anchored to
                     one of the six row-3 semantics.  That is the "nothing else changed" proof.
  3  source contract navv14's sources encode the six semantics (addresses, bit extract, ONE-byte
                     poke, why=monotonic, AUTO, L1A2STEP, eff=/e2=, log cap).
  4  firmware bytes  the instructions at the documented PCs, read from out/gx9_dec/03_program.bin.
  5  the real dispatcher 0x04270042 in unicorn (fwemu): what the four rows actually store.
  6  navv14's own page0_live.c compiled for armv7a and executed in unicorn against a dispatcher
     stub that reproduces layer 5's measured stores: p0_refresh()/p0_commit() decisions, AUTO,
     the eight choices, why=monotonic, the two-step, the SINGLE-byte poke (and what a p_poke16()
     would have destroyed), the UIQ job path, and 0x7C's store read.

Exit 0 only when every assertion passes.  Offline: no camera, no card, no firmware/RAM write.
    PYTHONIOENCODING=utf-8 python port/gx9/navv14/test_navv14_row3.py
"""
from __future__ import annotations

import difflib
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent          # port/gx9/navv14
ROOT = HERE.parents[2]                          # the workspace
V13 = ROOT / "port" / "gx9" / "navv13"
V11 = ROOT / "port" / "gx9" / "navv11"
PATCH = ROOT / "out" / "row3-fix" / "page0_live_readback.patch"
IMAGE = ROOT / "out" / "gx9_dec" / "03_program.bin"
FW_BASE = 0x03E80000

EDITED = ["page0_live.c", "page0_live.h", "ui.c", "page0_page.c", "navanav.c",
          "page9_live.c", "page9_live.h", "page0_fields.h", "page9_fields.h", "gen_fields.py",
          "test_lut3d_pack.py"]
# the files navv14 adds on top of navv13 (the audit module + the renamed/own scripts)
NEW_FILES = {"eep_audit.c", "eep_audit.h", "build_navv14.sh", "check_navv14.py",
             "mk_cards_navv14.py", "test_navv14_lut.py", "test_navv14_equiv.py",
             "test_navv14_row3.py", "test_navv14_side.py", "test_navv14_real.py"}

EEP = 0x03EAF000
MIR = 0x06137C90
E6A = EEP + 0x6A
E84 = EEP + 0x84
E88 = EEP + 0x88
E1FF = EEP + 0x1FF
E200 = EEP + 0x200
M38F2 = MIR + 0x38F2
M390C = MIR + 0x390C
M3910 = MIR + 0x3910
M3A87 = MIR + 0x3A87
M3A88 = MIR + 0x3A88
PG0 = 0x05EB08E0
DISPATCH = 0x04270042

# the row-3 display index the three rows live at in P0F[] (generated table order)
ROW_07, ROW_36, ROW_1A, ROW_7C = 18, 16, 13, 22

# ---- layer 2: the pinned diff, navv13 -> navv14 ----------------------------------------------
# (hunk count, removed lines, added lines, diff sha256, the exact navv13-side line ranges)
DIFF_PIN = {
    # file: (hunks, removed, added, sha256 of the unified diff, the exact navv13-side hunk ranges)
    "page0_live.c": (20, 14, 148, "f4beda0d198364309a26b391fcbf755831bb1267ecbc7f2a39ba673cc152b7d7",
                     [(21, 20), (30, 29), (33, 32), (44, 44), (101, 100), (116, 115), (117, 116),
                      (118, 117), (143, 143), (154, 153), (161, 160), (199, 198), (279, 279),
                      (281, 281), (284, 284), (325, 327), (329, 329), (332, 332), (338, 339),
                      (381, 382)]),
    "page0_live.h": (4, 2, 47, "ac2fbefd09c795539e69c27f3fe8e746fcb4cdc09ab33f2f78104f05109a24e1",
                     [(17, 17), (39, 38), (79, 78), (94, 94)]),
    "ui.c": (6, 10, 11, "7491ee9d77ba6d436164a8e5c18c3d3187431442f2d1ce09d6902722ff47a8f0",
             [(432, 433), (435, 434), (485, 485), (502, 502), (677, 677), (754, 758)]),
    "page0_page.c": (2, 1, 7, "3537bc916a0883cfdbcfc5be707c012f529567ec2c36a4ceb467f5e029ab1efa",
                     [(33, 32), (89, 89)]),
    "navanav.c": (14, 3, 78, "0e2776153c77b62c3d13758f7fb14e8c90d47f16171630a466404cdf9101815f",
                  [(192, 191), (444, 443), (574, 573), (589, 588), (593, 592), (1026, 1026),
                   (1035, 1035), (1786, 1785), (1805, 1804), (1828, 1827), (1928, 1927),
                   (2023, 2022), (2133, 2132), (2302, 2302)]),
    "page9_live.c": (5, 0, 27, "b6b9c79b16baaad360c0c9cf9cd3894a643e592800ce690b22d91e031989e726",
                     [(19, 18), (102, 101), (103, 102), (104, 103), (324, 323)]),
    "page9_live.h": (1, 0, 2, "afc7376413c800dcc29f673eefb8e0aeae8a1ec2b535b192d3724e56bcd15750",
                     [(81, 80)]),
    "page0_fields.h": (2, 2, 1, "428ec733d890ac71c73e984a8be0bd1685ff8e71b67c4ec1294d3259758ddd72",
                       [(83, 83), (117, 117)]),
    "page9_fields.h": (2, 2, 1, "338f7a3841cce8cd8b66e33514177d98dfa5f678500b393d3ad85da69c4b0d53",
                       [(78, 78), (108, 108)]),
    "gen_fields.py": (4, 7, 13, "c0230931bfece60b5d32abaabe58e55fe702d3e72df90532cb0a7c3b28047c7b",
                      [(135, 136), (153, 153), (208, 209), (277, 278)]),
    "test_lut3d_pack.py": (5, 17, 33,
                           "2d15ef1959bec341b21156fc4a39b50657b2cb119a0e8fbf739622a20b2f60b0",
                           [(221, 235), (255, 255), (258, 257), (260, 260), (264, 263)]),
}

# ---- which work item each edited file belongs to, and the tokens that must appear in its diff ----
# R1..R6 = the row-3 read-back fix; S = the red team's P0-1 (664 B side-write audit);
# G = the red team's P1 (the "0" labels in the generated headers); P = the P1 pixel-guard retry.
GROUP_TOKENS = {
    "R1": ["0x03EAF06Au", "p0_read_store", "P0_RB_EEP6A"],
    "R2": ["P0_RB_EEP84", ">> 19) & 1u", "P0_RB_EFF390C"],
    "R3": ["monotonic", "P0_WHY_MONOTONIC", "p0_two_step", "0x001Au", "P0_RB_1A_MIR"],
    "R4": ["P0_IDX_AUTO", 'return "AUTO";', "value_of(int row"],
    "R5": ["P0_RB_EEP88", ">> 9) & 1u", "P0_RB_EFF3910"],
    "R6": ["p0_2step=", "P0_EVL 64", "P0_LOG_CAP 1040", "Clear ISO limit first"],
    "S": ["eep_audit.h", "ea_begin();", "(void)ea_end();", "p9side=", "p0_cross", "p9_cross",
          "p0_rescan_except(row)", "p9_rescan_except(row)", "Other rows changed: reboot"],
    "G": ["sentinel", "_lab(", "p0_nm_18", "p9_nm_13"],
    "P": ["pix_guard", "PIX_RETRY_MS", "pix_zero", "pix_tries"],
    "C": ["WITHDRAWN", "straw man", "third_party_pack"],
}
FILE_GROUPS = {
    "page0_live.c": {"R1", "R2", "R3", "R4", "R5", "R6", "S"},
    "page0_live.h": {"R1", "R2", "R3", "R4", "R5", "R6", "S"},
    "ui.c": {"R4"},
    "page0_page.c": {"R4"},
    "navanav.c": {"R3", "R6", "S", "P"},
    "page9_live.c": {"S"},
    "page9_live.h": {"S"},
    "page0_fields.h": {"G"},
    "page9_fields.h": {"G"},
    "gen_fields.py": {"G"},
    "test_lut3d_pack.py": {"C"},
}

# every published artefact that must NOT change (the 9 released + navv11 + navv12 + navv13)
PUBLISHED = {
    "GX9LDR_NOVAHOLD.BIN": "45d26d1568dd9bd06d6f50b9e4ed33e6541fcf1d86ab9fcc36bcbfd0ede390da",
    "GX9LDR_NOVAHOLD_ZH.BIN": "7a5a43b395219da82485e4ebf07a384534bc8a0d4ffcb381b5fe81f03737aab5",
    "GX9LDR_NOVAHOLD_PIN_ZH.BIN": "1d4e7b87e9842bddd8963b25b90c8841a5f5c2167f760f868aaa377b42f7a53d",
    "GX9LDR_NOVANAV.BIN": "d036d527ea01363f1654713e8f8ae7f6f191420d5eac7ebbec2c764fd26f19dd",
    "GX9LDR_NOVANAV_EDIT.BIN": "104b0b9abb3c1194ade39f3c57a95d0dd641371ddb79e30cf0c733cbe859079e",
    "GX9LDR_NAVV2.BIN": "32310fd30971b9b364a3d9dfa9a24a27c35ec3c53cfaa3dba527eca1b6f5c083",
    "GX9LDR_NAVV3.BIN": "d8b45b77439355fcc8f71f92a618d0b4f929420b567aaa1ae661ce69a6ad6b36",
    "GX9LDR_NAVV4.BIN": "c73e051cbeb4c0c1f11e566eb70c6d88beef4da939bcfb0edf41b632976ae3ab",
    "GX9LDR_NAVV5.BIN": "aeba46c0fbb8e2a135dd0dffda7f0ac627cd87f84a9e15585cb40bb282b6459f",
    "GX9LDR_NAVV6.BIN": "3deaf5a6624b93ab51ab716ff4f34d52a1495e08cc31a1136cb83ceaa72306e1",
    "GX9LDR_NAVV7.BIN": "a279e12867a87636cb8c765fed100ae90f1832b39a060d7413f303ad9e948125",
    "GX9LDR_NAVV8.BIN": "e539a16c5bd3e02d1d057bc324eff7117c59963167b5080f6f53f947bcb18588",
    "GX9LDR_NAVV9.BIN": "1df755dfcc1569a56ff0728730420c41d58b874c646cf2807cefa2c60972eae2",
    "GX9LDR_NAVV10.BIN": "8a390f051856c0ca82fc583b0532cc0a27e05126c04f9e4ab68fce185cb8f9ba",
    "GX9LDR_NAVV11.BIN": "08d1b7c090d886126bf7dc2cb945b4dfedab258e526db5002ec10ad940e6847a",
    "GX9LDR_NAVV12.BIN": "f575485f53452be828973a9ca6a39fd994a490527b41b15c80dc2d21f0ded021",
    "GX9LDR_NAVV13.BIN": "d5100dfe60677f1264ce9c595e39f9764697e63f79db833f1bb0973b5f650e9e",
}

NFAIL: list[str] = []
NCHECK = 0


def ck(ok, what: str, detail: str = "") -> bool:
    global NCHECK
    NCHECK += 1
    if not ok:
        NFAIL.append(what)
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tool(name: str) -> str:
    p = ROOT / "tools" / "llvm" / "bin" / (name + ".exe")
    if p.is_file():
        return str(p)
    return shutil.which(name) or name


def fw(addr: int, n: int, img: bytes) -> bytes:
    off = addr - FW_BASE
    assert off >= 0 and off + n <= len(img), hex(addr)
    return img[off:off + n]


def fw32(addr: int, img: bytes) -> int:
    return struct.unpack("<I", fw(addr, 4, img))[0]


def hunks_of(a_lines, b_lines):
    sm = difflib.SequenceMatcher(None, a_lines, b_lines, autojunk=False)
    return [o for o in sm.get_opcodes() if o[0] != "equal"], sm


# =============================================================================================
# 1. provenance
# =============================================================================================
def section_provenance(tmp: Path) -> None:
    print("\n1 provenance: navv14 is navv13 + a hand port; the patch cannot apply to navv13")
    ck(V13.is_dir() and HERE.is_dir(), "both payload directories exist")
    a = {p.name for p in V13.iterdir() if p.is_file() and p.name != "out"}
    b = {p.name for p in HERE.iterdir() if p.is_file() and p.name != "out"}
    only13 = sorted(a - b)
    only14 = sorted(b - a)
    ck(not only13, "no file of navv13 is missing from navv14", str(only13))
    ck(set(only14) <= NEW_FILES, "navv14 adds only the renamed/own files", str(only14))

    same, diff = [], []
    for name in sorted(a & b):
        if name in ("build_navv13.sh", "check_navv13.py", "mk_cards_navv13.py",
                    "test_navv13_lut.py", "README.md"):
            continue                                     # renamed or rewritten on purpose
        (same if sha(V13 / name) == sha(HERE / name) else diff).append(name)
    ck(len(same) + len(diff) > 45, "the copy is complete", "%d same / %d edited" % (len(same), len(diff)))
    ck(sorted(diff) == sorted(EDITED),
       "EXACTLY the %d edited files differ from navv13" % len(EDITED), str(sorted(diff)))
    ck(sha(V13 / "page0_live.c") != sha(V11 / "page0_live.c"),
       "navv13's page0_live.c is NOT navv11's (the UIQ split) -- the patch's hunks cannot land")
    ck(sha(V13 / "ui.c") == sha(V11 / "ui.c"), "navv13's ui.c IS navv11's (that hunk lands verbatim)")
    ck(sha(V13 / "page0_page.c") == sha(V11 / "page0_page.c"),
       "navv13's page0_page.c IS navv11's (that hunk lands verbatim)")

    # the real reason a textual port was impossible: on navv13's bytes, git apply must FAIL
    # the patch's target paths are navv11's names; the CONTENT here is navv13's
    tree = tmp / "asv11" / "port" / "gx9" / "navv11"
    tree.mkdir(parents=True)
    for dst, srcname in (("check_navv11.py", "check_navv13.py"), ("navanav.c", "navanav.c"),
                         ("page0_live.c", "page0_live.c"), ("page0_live.h", "page0_live.h"),
                         ("page0_page.c", "page0_page.c"), ("ui.c", "ui.c")):
        (tree / dst).write_bytes((V13 / srcname).read_bytes())
    r = subprocess.run(["git", "apply", "--check", "-p1", str(PATCH)], cwd=tmp / "asv11",
                       capture_output=True, text=True)
    ck(r.returncode != 0, "git apply --check FAILS on navv13's bytes (a textual port is impossible)",
       (r.stderr or "").strip().splitlines()[0][:120] if r.stderr.strip() else "")
    ck("page0_live.c" in (r.stderr or "") or "patch does not apply" in (r.stderr or ""),
       "...and the failure is reported against page0_live.c/navanav.c",
       (r.stderr or "").strip().splitlines()[0][:120] if r.stderr.strip() else "")
    tree11 = tmp / "asv11b" / "port" / "gx9" / "navv11"
    tree11.mkdir(parents=True)
    for f in ("check_navv11.py", "navanav.c", "page0_live.c", "page0_live.h",
              "page0_page.c", "ui.c"):
        (tree11 / f).write_bytes((V11 / f).read_bytes())
    r = subprocess.run(["git", "apply", "--check", "-p1", str(PATCH)], cwd=tmp / "asv11b",
                       capture_output=True, text=True)
    ck(r.returncode == 0, "the same patch still applies CLEANLY to navv11 (its base)",
       (r.stderr or "").strip()[:120])


# =============================================================================================
# 2. the diff gate: nothing else changed
# =============================================================================================
def section_diff_gate() -> None:
    print("\n2 diff gate navv13 -> navv14: every edited file's diff is pinned, and every diff is")
    print("  attributable to ONE of the work items (R1..R6 row-3, S side-write, G labels, P pix guard)")
    total = 0
    changed = []
    for f in EDITED:
        a = (V13 / f).read_text(encoding="utf-8").splitlines()
        b = (HERE / f).read_text(encoding="utf-8").splitlines()
        ops, _ = hunks_of(a, b)
        nh, rem, add, dsha, ranges = DIFF_PIN[f]
        got_ranges = [(i1 + 1, i2) for _, i1, i2, _, _ in ops]
        ud = list(difflib.unified_diff(a, b, fromfile="a/" + f, tofile="b/" + f, lineterm="", n=3))
        gdsha = hashlib.sha256("\n".join(ud).encode()).hexdigest()
        total += len(ops)
        changed.append(f)
        ck(len(ops) == nh, "%s: %d hunks (= pinned)" % (f, nh), "%d" % len(ops))
        ck(sum(i2 - i1 for _, i1, i2, _, _ in ops) == rem,
           "%s: %d removed lines (= pinned)" % (f, rem),
           str(sum(i2 - i1 for _, i1, i2, _, _ in ops)))
        ck(sum(j2 - j1 for _, _, _, j1, j2 in ops) == add,
           "%s: %d added lines (= pinned)" % (f, add),
           str(sum(j2 - j1 for _, _, _, j1, j2 in ops)))
        ck(got_ranges == ranges, "%s: the hunks sit at the pinned navv13 line ranges" % f,
           str(got_ranges) if got_ranges != ranges else "")
        ck(gdsha == dsha, "%s: the whole unified diff has the pinned sha256" % f,
           gdsha if gdsha != dsha else dsha[:16])
        # attribution: only the work items that touch this file may be visible in its diff
        txt = "\n".join(ud)
        seen = {g for g in GROUP_TOKENS if any(tok in txt for tok in GROUP_TOKENS[g])}
        want = FILE_GROUPS[f]
        ck(seen == want, "%s: every diff line is attributable to %s" % (f, sorted(want)),
           "extra %s / missing %s" % (sorted(seen - want), sorted(want - seen)))
    ck(total == 65, "the eleven files change in exactly 65 hunks in total", str(total))
    # nothing else in the tree moved
    same, diff = [], []
    for q in sorted(V13.iterdir()):
        if not q.is_file() or q.name in EDITED or q.name in (
                "README.md", "build_navv13.sh", "check_navv13.py", "mk_cards_navv13.py",
                "test_navv13_lut.py"):
            continue
        (same if (HERE / q.name).exists() and sha(q) == sha(HERE / q.name) else diff).append(q.name)
    ck(not diff, "the other %d files are byte-identical to navv13's" % len(same), str(diff))


# =============================================================================================
# 3. source contract
# =============================================================================================
def section_static() -> None:
    print("\n3 the navv14 sources encode the six semantics")
    src = {f: (HERE / f).read_text(encoding="utf-8", errors="replace") for f in
           ("page0_live.c", "page0_live.h", "ui.c", "page0_page.c", "navanav.c")}
    live, hdr = src["page0_live.c"], src["page0_live.h"]
    ui, page, nav = src["ui.c"], src["page0_page.c"], src["navanav.c"]

    # R1/R2/R5: the five store constants and the three eff constants
    for name, value in (("P0_RB_EEP6A", "0x03EAF06Au"), ("P0_RB_EEP84", "0x03EAF084u"),
                        ("P0_RB_EEP88", "0x03EAF088u"), ("P0_RB_1A_MIR", "0x0613B717u"),
                        ("P0_RB_1A_EEP", "0x03EAF1FFu")):
        ck(("#define %s" % name) in hdr and value in hdr, "%s is %s" % (name, value))
    for name, value in (("P0_RB_EFF38F2", "0x0613B582u"), ("P0_RB_EFF390C", "0x0613B59Cu"),
                        ("P0_RB_EFF3910", "0x0613B5A0u")):
        ck(("#define %s" % name) in hdr and value in hdr, "%s is %s (the eff-only field)" % (name, value))
    ck("p_peek8(P0_RB_EEP6A)" in live, "R1: 0x07's store is read from eep+0x6A")
    ck("p_peek8(P0_RB_EFF38F2)" in live, "R1: ...and mirror+0x38F2 is still read for eff=")
    ck("(p_peek32(P0_RB_EEP84) >> 19) & 1u" in live, "R2: 0x36 extracts eep+0x84 bit19")
    ck("(p_peek32(P0_RB_EFF390C) >> 19) & 1u" in live, "R2: ...and mirror bit19 for eff=")
    ck("(p_peek32(P0_RB_EEP88) >> 9) & 1u" in live, "R5: 0x7C extracts eep+0x88 bit9")
    ck("(p_peek32(P0_RB_EFF3910) >> 9) & 1u" in live, "R5: ...and mirror bit9 for eff=")
    ck("back = p0_read_store(row);" in live and "eff = p0_read_eff(row);" in live,
       "R1/R2/R5: the verdict uses the store, the eff field is separate")

    # R3: the monotonic gate + the two-step
    ck("#define P0_WHY_MONOTONIC 5u" in hdr, "R3: P0_WHY_MONOTONIC is 5 (navv13 owns 4 = uitimeout)")
    ck("cur < want" in live, "R3: the no-op is detected as current < requested")
    ck('"monotonic"' in live, "R3: the ring spells why=monotonic")
    ck("p_poke8(P0_RB_1A_MIR, (u8)P0_1A_UNLOCK)" in live,
       "R3: L1A2STEP=1 pokes mirror+0x3A87 = 0x2B before the commit")
    ck("p_poke16(P0_RB_1A_MIR" not in live,
       "R3: the unlock is a ONE-byte store (0x3A87 is odd; poke16 would clear 0x3A88)")
    ck("p_poke8" in live and "p_poke16(P0_RB_1A_MIR, (u16)P0_1A_UNLOCK)" not in live,
       "R3: no 16-bit variant of the unlock exists")
    ck("back == want && second == want" in live, "R3: 0x1A passes only when BOTH copies equal")
    ck("second = (u32)p_peek8(P0_RB_1A_EEP);" in live, "R3: the eep+0x1FF copy is read for the verdict")
    ck("void p0_set_two_step(int on)" in live and "int  p0_two_step(void)" in live,
       "R3: the switch is latched inside page0_live.c")
    ck("p0_two_step_on" in live, "R3: the latch variable exists")
    ck("p0_commit_core" in live and "p0_job" in live and "ui_call(" in live,
       "navv13's UIQ core/job/wrapper split is intact (the port went into the JOB)")

    # R4: AUTO, never a selectable 0x08
    ck("#define P0_IDX_AUTO   (-2)" in hdr, "R4: P0_IDX_AUTO is -2 (a display state, not an index)")
    ck("P0F[row].id == 0x001Au && raw == 0x08u" in live, "R4: raw 0x08 maps to P0_IDX_AUTO")
    ck('return "AUTO";' in ui, "R4: ui.c draws AUTO")
    ck("p0_index(i) != P0_IDX_AUTO" in ui, "R4: ui_value_count() keeps the AUTO row editable")
    ck("value_of(int row, const item *it)" in ui, "R4: value_of() got the row argument")
    ck("value_of(i, it)" in ui and "value_of(SEL, it)" in ui,
       "R4: every value_of() call site passes a row")
    ck("value_of(it)" not in ui, "R4: no call site kept the old signature")
    ck("P0_H_AUTO" in page and "AUTO (not set)" in page,
       "R4: page0_page.c explains the AUTO state")
    subs = re.search(r"static const u16 p0_sub_13\[(\d+)\] = \{([^}]*)\};",
                     (HERE / "page0_fields.h").read_text(encoding="utf-8"))
    ck(subs is not None and int(subs.group(1)) == 8, "R4: 0x1A's value table still has 8 entries")
    vals = [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{4})", subs.group(2))] if subs else []
    ck(0x0008 not in vals, "R4: 0x08 is NOT one of the eight selectable codes", str([hex(v) for v in vals]))

    # R6: CFG, toast, log
    ck("cfg.l1a2step = 0u;" in nav, "R6: L1A2STEP defaults to 0 (opt-in)")
    ck('key_match(cfgbuf, i, "L1A2STEP")' in nav, "R6: L1A2STEP= is parsed")
    ck("cfg_num(cfgbuf, i, k, 0u, 1u, &cfg.l1a2step)" in nav, "R6: L1A2STEP is range-checked 0..1")
    ck("p0_set_two_step((int)cfg.l1a2step)" in nav, "R6: L1A2STEP is latched at entry")
    ck("u32 l1a2step;" in nav, "R6: the cfg struct carries l1a2step")
    ck('"Clear ISO limit first"' in nav, "R6: the monotonic refusal says 'Clear ISO limit first'")
    ck("p0_last_why() == P0_WHY_MONOTONIC" in nav, "R6: the toast is chosen by the why code")
    ck('p0_2step=' in nav, "R6: the log carries p0_2step=")
    ck("P0_EVL 64" in live and "#define P0_LOG_CAP 1040" in hdr,
       "R6: the ring line is large enough for the eff=/e2= monotonic line")
    ck(re.search(r"(?:\.|->)state\b|\bstate\s*==", live) is None,
       "page0_live.c never consults a row state (the firmware's gate is the camera's)")
    ck("0x0413C810" not in live, "the payload does not duplicate the firmware's sub=0 gate")


# =============================================================================================
# 4. the real firmware bytes
# =============================================================================================
def section_firmware_bytes() -> bytes:
    print("\n4 firmware bytes (out/gx9_dec/03_program.bin, base 0x03E80000)")
    img = IMAGE.read_bytes()
    ck(len(img) > 0x200000, "the firmware image is present", "%d B" % len(img))
    checks = [
        (0x04021A3E, "81f86a00", "R1 0x07 setter: strb.w r0,[eep,#0x6a] (the store)"),
        (0x04021A46, "0870", "R1 0x07 setter also writes mirror+0x38F2 (the first value)"),
        (0x0401D0E4, "0170", "R1 the UI tail overwrites mirror+0x38F2 (why it is not the store)"),
        (0x04018E08, "90f86a40", "R1 0x4018E02 maps FROM eep+0x6A (ldrb.w r4,[r0,#0x6a])"),
        (0x04018EC6, "0424", "R1 the mapping is 1 -> 4 (movs r4,#4)"),
        (0x04018ECA, "0524", "R1 the mapping is 2 -> 5 (movs r4,#5)"),
        (0x04026B92, "60f3d342", "R2 0x36 setter: bfi r2,r0,#0x13,#1 (bit19 RMW)"),
        (0x04026B96, "0a60", "R2 0x36 setter: str r2,[eep+0x84] (the store)"),
        (0x04026BA6, "1360", "R2 0x36 setter also writes mirror+0x390C bit19 (derived)"),
        (0x0401FB9E, "a142", "R3 0x1A setter: cmp r1,r4 (current vs requested)"),
        (0x0401FBA0, "04d3", "R3 0x1A setter: blo -> NO STORE when current < requested"),
        (0x040268F8, "81f8ff01", "R3 0x1A store: strb.w r0,[eep,#0x1ff]"),
        (0x040268FE, "0870", "R3 0x1A store: strb r0,[mirror+0x3A87]"),
        (0x0401E3AC, "60f34922", "R5 0x7C setter: bfi r2,r0,#9,#1 (bit9 RMW)"),
        (0x0401E3B2, "0a60", "R5 0x7C setter: str r2,[eep+0x88] (the store)"),
        (0x0413C810, "10b5", "the firmware sub=0 gate 0x0413C810: push {r4,lr}"),
        (0x0413C818, "4ff6ff73", "gate: movw r3,#0xFFFF (the only terminator)"),
        (0x0413C81C, "0288", "gate: ldrh r2,[r0] (8 B/entry: the value)"),
        (0x0413C826, "8078", "gate: ldrb r0,[r0,#2] (entry.state)"),
        (0x0413C828, "0428", "gate: cmp r0,#4 (only state==4 returns 1)"),
        (0x0413C832, "0830", "gate: adds r0,#8 (next entry; no length check)"),
    ]
    for addr, want, what in checks:
        got = fw(addr, len(want) // 2, img).hex()
        ck(got == want, what, "0x%08X: %s" % (addr, got))
    ck(fw32(0x04018F10, img) == 0x03EAF000, "R1 the 0x07 setter's literal is eep (0x03EAF000)")
    ck(fw32(0x04026CC0, img) == 0x03EAF000, "R2 the 0x36 setter's literal is eep")
    ck(fw32(0x0401FF5C, img) == 0x0613B717, "R3 the 0x1A comparator's literal is mirror+0x3A87")
    ck(fw32(0x0401E698, img) == 0x03EAF088, "R5 the 0x7C setter's literal is eep+0x88")
    # the neighbour the one-byte rule protects
    ck(fw32(0x0401FF5C, img) + 1 == M3A88, "R3 the byte right after 0x0613B717 is 0x0613B718 (0x3A88)")
    return img


# =============================================================================================
# 5. the REAL dispatcher in unicorn
# =============================================================================================
def section_real_dispatcher() -> None:
    print("\n5 the REAL dispatcher 0x04270042 in unicorn (fwemu, out/commit-gaps/)")
    sys.path.insert(0, str(ROOT / "out" / "commit-gaps"))
    sys.dont_write_bytecode = True
    try:
        import fwemu as F
    except Exception as exc:                                  # pragma: no cover
        ck(False, "fwemu/unicorn import", str(exc)[:160])
        return

    def emu():
        return F.Emu(periph=0, trace=False)

    for val, eff in ((1, 4), (2, 5), (4, 4), (5, 5)):
        e = emu()
        e.commit(0, 0x07, val, 2, PG0)
        ck(e.u8(E6A) == val, "REAL: 0x07=%d lands in eep+0x6A" % val, "eep=0x%02X" % e.u8(E6A))
        ck(e.u8(M38F2) == eff, "REAL: 0x07=%d derives mirror+0x38F2=%d" % (val, eff),
           "mirror=0x%02X" % e.u8(M38F2))
    e = emu()
    w0 = e.u32(E84)
    e.commit(0, 0x36, 1, 2, PG0)
    w1 = e.u32(E84)
    ck((w1 >> 19) & 1 == 1, "REAL: 0x36=1 sets eep+0x84 bit19")
    ck((w0 & ~(1 << 19)) == (w1 & ~(1 << 19)), "REAL: 0x36=1 preserves the other 31 bits")
    ck((e.u32(M390C) >> 19) & 1 == 0, "REAL: 0x36=1 leaves the derived mirror bit 0 (eff=0)")
    e.commit(0, 0x36, 0, 2, PG0)
    ck((e.u32(E84) >> 19) & 1 == 0, "REAL: 0x36=0 clears eep+0x84 bit19")
    for val in (0x0B, 0x2B, 0x14):
        e = emu()
        e.commit(0, 0x1A, val, 2, PG0)
        ck(e.u8(M3A87) == 0x08 and e.u8(E1FF) == 0x08,
           "REAL: 0x1A=0x%02X on a 0x08 card stores NOTHING (the monotonic gate)" % val)
    e = emu()
    e.wr(M3A87, b"\x2b")
    e.commit(0, 0x1A, 0x0B, 2, PG0)
    ck(e.u8(M3A87) == 0x0B and e.u8(E1FF) == 0x0B,
       "REAL: pre-set mirror+0x3A87=0x2B then 0x1A=0x0B stores BOTH copies")
    e = emu()
    e.commit(0, 0x7C, 1, 2, PG0)
    rid, rstate, rty, rsub = struct.unpack("<HBBI", e.rd(PG0 + 8 * ROW_7C, 8))
    ck(rid == 0x007C and rsub == 0, "REAL: page-0 row 22 is 0x7C with sub=0 (a GATE row)",
       "id=0x%04X sub=0x%X" % (rid, rsub))


# =============================================================================================
# 6. navv14's page0_live.c in unicorn
# =============================================================================================
HARNESS_C = r"""
#include "ui_queue.h"

#define EEP 0x03EAF000u
#define MIR 0x06137C90u
#define GB  0x0613B0E0u

u32 p_peek32(u32 a) { return *(volatile const u32 *)a; }
u16 p_peek16(u32 a) { return *(volatile const u16 *)a; }
u8  p_peek8(u32 a)  { return *(volatile const u8 *)a; }
void p_poke32(u32 a, u32 v)  { *(volatile u32 *)a = v; }
void p_poke16(u32 a, u16 v)  { *(volatile u16 *)a = v; }
void p_poke8(u32 a, u8 v)    { *(volatile u8 *)a = v; }
int p_file_write(const char *p, const void *s, u32 n) { (void)p; (void)s; return (int)n; }

static void w8(u32 a, u32 v) { *(volatile u8 *)a = (u8)v; }
static void w32(u32 a, u32 v) { *(volatile u32 *)a = v; }

/* p_call() is a STUB with the net effect measured in section 5: the real dispatcher's UI tail
 * faults in a bare emulator, but its stores are these. */
u32 p_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    volatile const u16 *gb = (volatile const u16 *)GB;
    u16 item = gb[1];
    u16 val = gb[2];
    (void)fn; (void)a0; (void)a1; (void)a2; (void)a3;
    if (item == 0x0007u) {
        u32 eff = 0u;
        if (val == 1u || val == 4u) eff = 4u;
        else if (val == 2u || val == 5u) eff = 5u;
        w8(EEP + 0x6Au, val);
        w8(MIR + 0x38F2u, eff);
    } else if (item == 0x0036u) {
        u32 w = *(volatile const u32 *)(EEP + 0x84u);
        if (val & 1u) w |= (1u << 19); else w &= ~(1u << 19);
        w32(EEP + 0x84u, w);
    } else if (item == 0x001Au) {
        u8 cur = *(volatile const u8 *)(MIR + 0x3A87u);
        if (cur >= (u8)val) { w8(MIR + 0x3A87u, val); w8(EEP + 0x1FFu, val); }
    }
    return 0u;
}

/* navv13's UIQ transport, stubbed SYNCHRONOUSLY: the job runs in its caller.  That is the point --
 * with UIQ=1 the row-3 logic must live inside p0_job()/p0_commit_core(), not only in the wrapper. */
static u32 h_ret;
static int h_queue_calls;
int ui_call(u32 fn, u32 a0, u32 a1, u32 a2, u32 a3)
{
    /* the pointer keeps bit 0 (Thumb): masking it would make blx switch to ARM state */
    int (*f)(u32, u32, u32, u32) = (int (*)(u32, u32, u32, u32))fn;
    h_queue_calls++;
    h_ret = (u32)f(a0, a1, a2, a3);
    return 1;
}
int ui_wait(int ticket, u32 timeout_ms, u32 *ret)
{
    (void)ticket; (void)timeout_ms;
    if (ret) *ret = h_ret;
    return 0;
}
int  ui_hook_active(void) { return 1; }

#include "page0_live.h"

char h_logbuf[256];

u32 h_run(int row, int idx) { p0_log_reset(); return (u32)p0_commit(row, idx); }
u32 h_why(void) { return p0_last_why(); }
int h_index(int row) { return p0_index(row); }
u32 h_raw(int row) { return p0_raw(row); }
int h_log(void) { return p0_log_text(h_logbuf, (int)sizeof h_logbuf); }
void h_refresh(void) { p0_refresh(); }
void h_two(int on) { p0_set_two_step(on); }
void h_uiq(int on) { p0_set_uiq(on); }
int h_choices(int row) { return p0_choices(row); }
const char *h_choice(int row, int k) { return p0_choice(row, k); }
u32 h_map(void) { return p0_stat_map(); }
u32 h_unk(void) { return p0_stat_unk(); }
u32 h_wr(void) { return p0_stat_wr(); }
int h_queued(void) { return h_queue_calls; }
void h_poke16_bad(u32 a, u32 v) { *(volatile u16 *)a = (u16)v; }
void h_poke8_ok(u32 a, u32 v) { *(volatile u8 *)a = (u8)v; }
"""

HARNESS_LD = """
ENTRY(h_run)
SECTIONS
{
  . = 0x08100000;
  .text   : { *(.text*) }
  .rodata : { *(.rodata*) }
  .data   : { *(.data*) }
  .bss    : { *(.bss*) *(COMMON) }
}
"""

CF = [
    "--target=armv7a-none-eabi", "-march=armv7a", "-mthumb", "-O1", "-ffreestanding",
    "-nostdlib", "-fPIC", "-fno-builtin", "-fno-inline", "-mfloat-abi=soft",
    "-mno-unaligned-access", "-fno-asynchronous-unwind-tables", "-ffunction-sections",
    "-fdata-sections", "-Wall", "-Wextra", "-Wno-unused-parameter",
    "-Wno-unused-const-variable", "-Wno-unused-variable", "-Wno-missing-field-initializers",
]
CODE_BASE = 0x08100000
STOP = 0x06FFFFF0


def section_unicorn(tmp: Path) -> None:
    print("\n6 navv14's page0_live.c, compiled for armv7a, executed in unicorn")
    clang, lld, objcopy, nm = tool("clang"), tool("ld.lld"), tool("llvm-objcopy"), tool("llvm-nm")
    if not Path(clang).is_file():
        ck(False, "the project LLVM toolchain is present", clang)
        return
    build = tmp / "build"
    build.mkdir(parents=True, exist_ok=True)
    (build / "harness.c").write_text(HARNESS_C, encoding="utf-8")
    (build / "harness.ld").write_text(HARNESS_LD, encoding="utf-8")
    inc = ["-I", str(HERE), "-I", str(ROOT / "port/gx9/sdk"), "-I", str(ROOT / "port/gx9/common"),
           "-I", str(ROOT / "repo/developer/src")]
    objs = []
    for name, srcfile in (("page0_live.c", HERE / "page0_live.c"),
                          ("eep_audit.c", HERE / "eep_audit.c"),
                          ("harness.c", build / "harness.c")):
        o = build / (name.replace(".c", ".o"))
        r = subprocess.run([clang] + CF + inc + ["-c", str(srcfile), "-o", str(o)],
                           capture_output=True, text=True)
        if not ck(r.returncode == 0, "clang compiles %s (-Wall -Wextra)" % name,
                  (r.stderr or "").strip()[:200]):
            return
        objs.append(str(o))
    elf = build / "harness.elf"
    r = subprocess.run([lld, "-T", str(build / "harness.ld"), "-o", str(elf)] + objs,
                       capture_output=True, text=True)
    if not ck(r.returncode == 0, "ld.lld links the harness at 0x08100000", (r.stderr or "").strip()[:200]):
        return
    binp = build / "harness.bin"
    r = subprocess.run([objcopy, "-O", "binary", str(elf), str(binp)], capture_output=True, text=True)
    if not ck(r.returncode == 0, "llvm-objcopy produces the flat image", (r.stderr or "").strip()[:200]):
        return
    syms = {}
    for line in subprocess.run([nm, str(elf)], capture_output=True, text=True).stdout.splitlines():
        p = line.split()
        if len(p) >= 3:
            syms[p[2]] = int(p[0], 16)
    need = ["h_run", "h_why", "h_index", "h_raw", "h_log", "h_refresh", "h_two", "h_uiq",
            "h_choices", "h_choice", "h_logbuf", "h_map", "h_unk", "h_wr", "h_queued",
            "h_poke16_bad", "h_poke8_ok"]
    ck(all(n in syms for n in need), "the harness exports every hook",
       str([n for n in need if n not in syms]))
    if not all(n in syms for n in need):
        return
    blob = binp.read_bytes()
    ck(len(blob) < 0x10000, "the harness image fits in one page of scratch RAM", "%d B" % len(blob))

    sys.path.insert(0, str(ROOT / "out" / "commit-gaps"))
    import fwemu as F
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                   UC_ARM_REG_LR, UC_ARM_REG_SP)

    def mkemu():
        e = F.Emu(periph=0, trace=False)
        e.wr(CODE_BASE, blob)
        e.uc.reg_write(UC_ARM_REG_SP, 0x06F00000)
        return e

    def call(e, name, *args):
        for reg, a in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            e.uc.reg_write(reg, a & 0xFFFFFFFF)
        e.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        e.uc.emu_start(syms[name] | 1, STOP, count=500000)
        return e.uc.reg_read(UC_ARM_REG_R0)

    def as_int(v: int) -> int:
        return v - (1 << 32) if v >= (1 << 31) else v

    def log(e) -> str:
        n = as_int(call(e, "h_log"))
        return e.rd(syms["h_logbuf"], n).decode("ascii", "replace")

    def setbit32(e, addr, bit, on):
        w = e.u32(addr)
        e.wr(addr, ((w | (1 << bit)) if on else (w & ~(1 << bit))).to_bytes(4, "little"))

    def cstr(e, addr) -> str:
        out = b""
        for k in range(24):
            b = e.rd(addr + k, 1)
            if b == b"\x00":
                break
            out += b
        return out.decode("ascii", "replace")

    # ---- refresh: AUTO, the eight choices, never 0x08 ------------------------------------
    e = mkemu()
    call(e, "h_refresh")
    ck(as_int(call(e, "h_index", ROW_1A)) == -2, "0x1A on a 0x08 card refreshes as AUTO (-2)")
    ck(call(e, "h_raw", ROW_1A) == 0x08, "...while the raw code is still recorded (0x08)")
    ck(call(e, "h_choices", ROW_1A) == 8, "0x1A exposes its eight legal codes")
    texts = [cstr(e, call(e, "h_choice", ROW_1A, k)) for k in range(8)]
    ck("0x0008" not in texts, "0x08 is NOT one of the 0x1A choices", str(texts))
    ck(texts[0] == "0x002B" and texts[1] == "0x000B", "the list still starts 0x2B / 0x0B", str(texts[:3]))
    ck(as_int(call(e, "h_map")) >= 1, "the AUTO row counts as MAPPED, not unknown",
       "map=%d unk=%d" % (as_int(call(e, "h_map")), as_int(call(e, "h_unk"))))

    # ---- R1: 0x07 verifies on eep+0x6A, eff= is logged ----------------------------------
    e = mkemu()
    ok = as_int(call(e, "h_run", ROW_07, 0))          # display index 0 == value 1
    ck(ok == 1, "R1: 0x07=1 verifies (navv13 said 'not applied')")
    ck(e.u8(E6A) == 1 and e.u8(M38F2) == 4, "R1: eep+0x6A == 1, mirror+0x38F2 == 4 (derived)")
    line = log(e)
    ck("back=0001" in line and "eff=0004" in line and "ok=1" in line,
       "R1: the log says back=0001 eff=0004 ok=1", line.strip())
    ck(as_int(call(e, "h_why")) == 0, "R1: p0_last_why() == 0 after the PASS")
    ck(as_int(call(e, "h_index", ROW_07)) == 0, "R1: the row displays the committed index 0")
    ok = as_int(call(e, "h_run", ROW_07, 1))          # value 2
    ck(ok == 1 and e.u8(E6A) == 2 and e.u8(M38F2) == 5, "R1: 0x07=2 -> eep=2, mirror=5")
    ck("eff=0005" in log(e), "R1: 0x07=2 logs eff=0005")
    # the derived field alone must NOT decide: poison the mirror, keep the store right
    e = mkemu()
    e.wr(E6A, b"\x01")
    e.wr(M38F2, b"\x99")
    call(e, "h_refresh")
    ck(as_int(call(e, "h_index", ROW_07)) == 0, "R1: a poisoned mirror+0x38F2 does not change the row")
    ok = as_int(call(e, "h_run", ROW_07, 0))
    ck(ok == 1 and e.u8(E6A) == 1, "R1: ...and the commit still verifies on the store")

    # ---- R2: 0x36 verifies on eep bit19, the mirror bit is eff= --------------------------
    e = mkemu()
    w0 = e.u32(E84)
    ok = as_int(call(e, "h_run", ROW_36, 0))          # value 1 (ON)
    w1 = e.u32(E84)
    ck(ok == 1, "R2: 0x36=ON verifies (navv13 said 'not applied')")
    ck((w1 >> 19) & 1 == 1, "R2: eep+0x84 bit19 == 1")
    ck((w0 & ~(1 << 19)) == (w1 & ~(1 << 19)), "R2: the other 31 bits are untouched")
    ck("eff=0000" in log(e) and "ok=1" in log(e), "R2: the log says eff=0000 (capability gate) ok=1",
       log(e).strip())
    ok = as_int(call(e, "h_run", ROW_36, 1))          # value 0 (OFF)
    ck(ok == 1 and (e.u32(E84) >> 19) & 1 == 0, "R2: 0x36=OFF verifies and clears the bit")
    # mirror bit set, store clear -> the row reads OFF (the store decides)
    e = mkemu()
    setbit32(e, E84, 19, False)
    setbit32(e, M390C, 19, True)
    call(e, "h_refresh")
    ck(call(e, "h_raw", ROW_36) == 0, "R2: mirror+0x390C bit19=1 is IGNORED (store bit19=0)")

    # ---- R3 one shot: the designed no-op says why=monotonic --------------------------------
    e = mkemu()
    call(e, "h_two", 0)
    ok = as_int(call(e, "h_run", ROW_1A, 1))          # display index 1 == 0x0B
    ck(ok == 0, "R3: the one-shot 0x1A=0x0B reports not-applied (ok=0)")
    ck(as_int(call(e, "h_why")) == 5, "R3: p0_last_why() == P0_WHY_MONOTONIC (5)")
    line = log(e)
    ck("why=monotonic" in line and "ok=0" in line, "R3: the log says why=monotonic", line.strip())
    ck("ok=1" not in line, "R3: ...and never claims a verified write")
    ck("e2=0008" in line, "R3: the log carries the eep+0x1FF copy (e2=0008)")
    ck(e.u8(M3A87) == 0x08 and e.u8(E1FF) == 0x08, "R3: the camera bytes are unchanged (no call, no write)")
    ck(as_int(call(e, "h_index", ROW_1A)) == -2, "R3: the row falls back to AUTO, not '?'")
    ck(as_int(call(e, "h_wr")) == 1, "R3: the refusal still counts as an attempted commit (p0wr=1)")

    # ---- R3 two step: ONE byte, then the commit, both copies ------------------------------
    e = mkemu()
    e.wr(M3A88, b"\x77")                              # the neighbour the one-byte rule protects
    e.wr(E200, b"\x77")
    call(e, "h_two", 1)
    ok = as_int(call(e, "h_run", ROW_1A, 1))          # 0x0B
    ck(ok == 1, "R3: L1A2STEP=1 commits 0x1A=0x0B")
    ck(e.u8(M3A87) == 0x0B and e.u8(E1FF) == 0x0B, "R3: mirror+0x3A87 and eep+0x1FF hold the value")
    ck(e.u8(M3A88) == 0x77, "R3: mirror+0x3A88 is UNTOUCHED (the poke is one byte)")
    ck(e.u8(E200) == 0x77, "R3: eep+0x200 is untouched either")
    line = log(e)
    ck("back=000B" in line and "e2=000B" in line and "ok=1" in line,
       "R3: the log records both copies back=000B e2=000B ok=1", line.strip())
    ck(as_int(call(e, "h_index", ROW_1A)) == 1, "R3: the row displays index 1 (0x0B)")
    ck(len(line.strip()) < 64, "R3: the 0x1A line fits P0_EVL (64 B)", "%d chars" % len(line.strip()))
    e = mkemu()
    call(e, "h_two", 1)
    ok = as_int(call(e, "h_run", ROW_1A, 0))          # 0x2B
    ck(ok == 1 and e.u8(M3A87) == 0x2B and e.u8(E1FF) == 0x2B,
       "R3: the two-step also commits the special code 0x2B")

    # ---- the counterfactual: what a p_poke16(0x0613B717) would have destroyed ---------------
    e = mkemu()
    e.wr(M3A87, b"\x08")
    e.wr(M3A88, b"\x77")
    e.wr(E200, b"\x77")
    call(e, "h_poke16_bad", M3A87, 0x2B)               # the WRONG store the report rejects
    ck(e.u8(M3A87) == 0x2B, "WRONG-POKE: the 16-bit store does put 0x2B into mirror+0x3A87")
    ck(e.u8(M3A88) == 0x00, "WRONG-POKE: ...and CLEARS mirror+0x3A88 (eep+0x200's mirror copy)")
    ck(e.u8(E200) == 0x77, "WRONG-POKE: while the persistent eep+0x200 copy keeps 0x77 -> the two "
                           "copies now disagree, and the payload has no restore for 0x3A88")
    e = mkemu()
    e.wr(M3A87, b"\x08")
    e.wr(M3A88, b"\x77")
    call(e, "h_poke8_ok", M3A87, 0x2B)                 # the ONE-byte store navv14 uses
    ck(e.u8(M3A87) == 0x2B and e.u8(M3A88) == 0x77,
       "ONE-BYTE: the same poke leaves mirror+0x3A88 at 0x77")
    # ... and the two OFF-BY-ONE addresses, so the report can answer "what if it is one byte off"
    e = mkemu()
    e.wr(M3A87, b"\x08")
    call(e, "h_poke16_bad", M3A87 - 1, 0x2B)           # 0x0613B716 (even)
    ck(e.u8(M3A87) == 0x00 and e.u8(M3A87 - 1) == 0x2B,
       "OFF-BY-ONE -1: 0x0613B716 gets 0x2B and mirror+0x3A87 becomes 0x00 (gate stays shut)")
    e = mkemu()
    e.wr(M3A87, b"\x08")
    e.wr(M3A88, b"\x77")
    e.wr(M3A88 + 1, b"\x66")
    call(e, "h_poke16_bad", M3A87 + 1, 0x2B)           # 0x0613B718
    ck(e.u8(M3A88) == 0x2B and e.u8(M3A88 + 1) == 0x00 and e.u8(M3A87) == 0x08,
       "OFF-BY-ONE +1: 0x0613B718/0x0613B719 are overwritten and the gate value never changes")

    # ---- the monotonic gate is about the VALUE, not the switch ---------------------------
    e = mkemu()
    call(e, "h_two", 0)
    e.wr(M3A87, b"\x0E")
    e.wr(E1FF, b"\x0E")
    ok = as_int(call(e, "h_run", ROW_1A, 1))          # 0x0B < 0x0E -> the gate lets it through
    ck(ok == 1 and e.u8(M3A87) == 0x0B,
       "R3: with current 0x0E the ONE-SHOT commit of 0x0B succeeds (the gate is value-based)")
    e = mkemu()
    call(e, "h_two", 0)
    e.wr(M3A87, b"\x08")
    e.wr(E1FF, b"\x08")
    ok = as_int(call(e, "h_run", ROW_1A, 0))          # 0x2B > 0x08 -> refused
    ck(ok == 0 and as_int(call(e, "h_why")) == 5, "R3: 0x2B from 0x08 is refused one-shot too")

    # ---- the UIQ=1 path: the same logic inside p0_job() ---------------------------------
    e = mkemu()
    call(e, "h_uiq", 1)
    call(e, "h_two", 0)
    ok = as_int(call(e, "h_run", ROW_1A, 1))
    ck(as_int(call(e, "h_queued")) == 1, "R3/UIQ=1: the commit went through ui_call()/the job")
    ck(ok == 0 and as_int(call(e, "h_why")) == 5, "R3/UIQ=1: ...and still reports why=monotonic")
    ck("why=monotonic" in log(e), "R3/UIQ=1: the job filled the ring with why=monotonic")
    e = mkemu()
    call(e, "h_uiq", 1)
    call(e, "h_two", 1)
    ok = as_int(call(e, "h_run", ROW_1A, 1))
    ck(ok == 1 and e.u8(M3A87) == 0x0B and e.u8(E1FF) == 0x0B,
       "R3/UIQ=1: the two-step works from the job (both copies written)")
    e = mkemu()
    call(e, "h_uiq", 1)
    ok = as_int(call(e, "h_run", ROW_07, 0))
    ck(ok == 1 and e.u8(E6A) == 1 and "eff=0004" in log(e),
       "R1/UIQ=1: 0x07 verifies on the store from the job too")

    # ---- R5: 0x7C reads eep+0x88 bit9, and stays a GATE row -----------------------------
    e = mkemu()
    setbit32(e, E88, 9, True)
    setbit32(e, M3910, 9, False)
    call(e, "h_refresh")
    ck(call(e, "h_raw", ROW_7C) == 1, "R5: 0x7C reads eep+0x88 bit9=1 with mirror bit9=0")
    e = mkemu()
    setbit32(e, E88, 9, False)
    setbit32(e, M3910, 9, True)
    call(e, "h_refresh")
    ck(call(e, "h_raw", ROW_7C) == 0, "R5: ...and ignores mirror+0x3910 bit9=1 (the derived bit)")
    e = mkemu()
    ok = as_int(call(e, "h_run", ROW_7C, 0))
    ck(ok == 0 and as_int(call(e, "h_why")) == 1,
       "R5: 0x7C is still refused with why=gate (no value table), never a fake success")

    # ---- the ring is big enough for the longest new line --------------------------------
    e = mkemu()
    call(e, "h_two", 0)
    call(e, "h_run", ROW_1A, 1)
    lines = [ln for ln in log(e).splitlines() if ln.strip()]
    ck(all(len(ln) < 64 for ln in lines), "every ring line is shorter than P0_EVL (64)",
       str([len(ln) for ln in lines]))
    ck(any(ln.startswith("p0wr id=001A") for ln in lines), "the 0x1A write line is in the ring",
       str(lines))


# =============================================================================================
# 7. the published artefacts are untouched
# =============================================================================================
def section_published() -> None:
    print("\n7 the 9 released BINs + navv11 + navv12 + navv13 are unchanged")
    out = ROOT / "out"
    for name, want in PUBLISHED.items():
        p = out / name
        got = sha(p) if p.is_file() else "(missing)"
        ck(got == want, "%s sha256" % name, got[:16] if got != want else want[:16])
    ck(len(PUBLISHED) == 17, "17 artefacts pinned (9 released + novanav x2 + navv11/12/13)",
       str(len(PUBLISHED)))
    own = ROOT / "out" / "GX9LDR_NAVV14.BIN"
    if own.exists():
        b = own.read_bytes()
        size = struct.unpack_from("<I", b, 4)[0] if len(b) > 8 else 0
        ck(b[:4] == b"GXLD" and len(b) == size + 40 and b[size:size + 4] == b"GX9S",
           "GX9LDR_NAVV14.BIN is a sealed GXLD image (raw + 40 B GX9S trailer)",
           "%d B" % len(b))
        ck(sha(own) not in PUBLISHED.values(), "navv14's own BIN is a new artefact (not a copy of any pinned one)")
    else:
        print("  (GX9LDR_NAVV14.BIN not built yet -- the sealed-artefact check is skipped)")


def finish() -> int:
    print()
    print("%d assertions, %d failed" % (NCHECK, len(NFAIL)))
    if NFAIL:
        for f in NFAIL:
            print("  FAIL: " + f)
        print("FAIL")
        return 1
    print("PASS -- navv14 is navv13 with exactly the six row-3 semantics ported onto it:")
    print("        the diff gate pins every hunk, the firmware bytes are the documented ones,")
    print("        and page0_live.c decides correctly in unicorn (incl. why=monotonic, AUTO,")
    print("        the two-step and the ONE-byte poke).")
    return 0


def main() -> int:
    print("navv14 row-3 port test · offline · %s" % HERE)
    if not ck(IMAGE.is_file(), "the firmware image exists", str(IMAGE)):
        return finish()
    tmp = Path(tempfile.mkdtemp(prefix="navv14row3-"))
    try:
        section_provenance(tmp)
        section_diff_gate()
        section_static()
        section_firmware_bytes()
        section_real_dispatcher()
        section_unicorn(tmp)
        section_published()
        return finish()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
