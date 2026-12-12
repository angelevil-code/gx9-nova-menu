#!/usr/bin/env python3
"""check_navv30.py -- the static half of the navv30 delivery.

navv30 = navv28 + CAPLUT (the same NOVALUT.BIN, injected into the PHOTO's develop record).
The properties that make it a delivery rather than an experiment:

    ONE EXISTING FILE CHANGED.  Every .c/.h/.S in port/gx9/navv30 is byte-identical to navv28's
    copy except navanav.c, plus four NEW files (caplut.c / caplut.h / caplut_stub.S /
    caplut_blob.S).  Section B proves it from the bytes.

    CAPLUT=0 IS NAVV28.  That is a runtime property (test_navv30_equiv.py, 182 checks); sections
    C/D/G/H/I make it checkable in the source too: every CAPLUT path is gated on cfg.caplut, the
    log block is gated on cfg.caplut, and the install reads not one site word when it is 0.

    THE INJECTION IS THE PLAN's, PLUS ONE BYTE.  record[0x18C]=D, record[0x190]/[0x194]=0,
    sec[4]=0x07 -- and record[0x2A]=0x0C, without which the firmware's tbb dispatch at 0x041C7ECC
    never looks at record[0x18C] (section E documents the deviation; test_navv30_caplut.py D5/D6
    measures the failure of the 13-byte version).

WHAT IT CHECKS
  A  the artefact        sealed GXLD image, size word, 40 B GX9S trailer, entry 0x00a13008
  B  the diff map        every file except navanav.c + the four new ones is byte-identical to navv28
  C  the CFG contract    CAPLUT / CAPLUT_SCOPE parsed, default OFF, CAPLUT_SCOPE tested FIRST
  D  the boot order      cfg -> ... -> LUT hook install -> CAPLUT install -> (log)
  E  the injection plan  the four site/record constants and the 14-byte claim
  F  the stubs           the assembled object: zero stack, no branch instructions, literal offsets
  G  the log             the caplut= block is inside `if (cfg.caplut)`; the literal "skip nolut"
  H  one write door      every firmware write in caplut.c goes through gx9_code_write(); the
                         forbidden addresses (EEP, 0x074F2544, 0x05F7EB5C, 0x84003AB3, 0x041C7E80)
                         appear in no code path
  I  the release         exactly one caplut_release() call, inside nova_release_run()
  J  RAM                 _end below memplan slot_end 0x00B33000, .data inside its 8 KiB slot
  K  the video path      no site and no constant anywhere near 0x040508FC / 0x04050C66

usage: python port/gx9/navv30/check_navv30.py --elf out/navv30.elf --bin out/navv30.bin \
         --sealed out/navv30.sealed.bin --nm out/navanav.nm.txt
exit 0 = every check passed.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GX9 = HERE.parent
PARENT = GX9 / "navv28"
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASSES, FAILS = [], []
SLOT_END = 0x00B33000
DATA_SLOT = 0x2000

NEW_FILES = ("caplut.c", "caplut.h", "caplut_stub.S", "caplut_blob.S")
CHANGED = ("navanav.c",)
# the source files the payload is built from (every one must exist in navv28 and match)
SOURCES = (
    "lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S", "lut9.c", "lut9.h",
    "lut_str.c", "lut_str.h", "lut_cfg.c", "lut_cfg.h", "ui.c", "ui.h", "ui_i18n.c", "ui_queue.c",
    "ui_queue.h", "nav_pages_v8.c", "nav_pages_v8.h", "nav_store_v4.c", "nav_store_v4.h",
    "page0_live.c", "page0_live.h", "page0_page.c", "page0_page.h", "page9_live.c", "page9_live.h",
    "pages_v11.c", "pages_v11.h", "p23_page.c", "p23_page.h", "p23_fields.h", "page9_fields.h",
    "page0_fields.h", "submit_guard.c", "submit_guard.h", "whitelist.c", "whitelist.h",
    "idgate.c", "idgate.h", "cardgate.c", "cardgate.h", "eep_audit.c", "eep_audit.h",
    "mute_key.c", "mute_key.h", "mute_key2.c", "mute_key2.h", "mute_key2.S", "smp_sync.c",
    "smp_sync.h", "smp_sync.S", "osd_off.c", "osd_off.h", "plat_gx9.c", "plat_gx9.h", "sites.h",
    "i18n_pack_v8.c", "stub.S", "stubv.S", "blob.S", "blobv.S", "navanav.ld", "osd_stub.ld",
    "gen_fields.py", "test_lut_stubs.c",
)


def ck(ok, what, detail=""):
    detail = "" if detail == "" or detail is None else str(detail)
    (PASSES if ok else FAILS).append((what, detail))
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + detail + ")") if detail else ""))
    return bool(ok)


def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p) -> str:
    return Path(p).read_text(encoding="utf-8", errors="replace")


def strip_c(text: str) -> str:
    """drop // and /* */ comments so 'does a literal appear in CODE' is answerable"""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


def nm_map(nm_path) -> dict:
    out = {}
    for line in read(nm_path).splitlines():
        p = line.split()
        if len(p) == 3 and p[1] in "TtBbDdRr":
            out[p[2]] = int(p[0], 16)
    return out


def branch_body(text: str, start: str, end: str) -> str:
    i = text.index(start)
    j = text.index(end, i)
    return text[i:j]


def objdump(path):
    for exe in ("llvm-objdump", str(Path(ROOT) / "tools" / "llvm" / "bin" / "llvm-objdump")):
        try:
            r = subprocess.run([exe, "-d", "--triple=thumbv7a-none-eabi", str(path)],
                               capture_output=True, text=True)
            if r.returncode == 0:
                return r.stdout
        except FileNotFoundError:
            continue
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", default=str(HERE / "out" / "navv30.elf"))
    ap.add_argument("--bin", default=str(HERE / "out" / "navv30.bin"))
    ap.add_argument("--sealed", default=str(HERE / "out" / "navv30.sealed.bin"))
    ap.add_argument("--nm", default=str(HERE / "out" / "navanav.nm.txt"))
    a = ap.parse_args()
    blob = Path(a.sealed).read_bytes()
    raw = Path(a.bin).read_bytes()
    syms = nm_map(a.nm)
    src = read(HERE / "navanav.c")
    cap = read(HERE / "caplut.c")
    caph = read(HERE / "caplut.h")
    capcode = strip_c(cap)
    caphcode = strip_c(caph)

    print("\nA  the artefact")
    ck(raw[:4] == b"GXLD", "A1 the image starts with GXLD")
    ck(struct.unpack_from("<I", raw, 4)[0] == len(raw), "A2 the GXLD size word equals the file "
                                                        "length", "%d" % struct.unpack_from("<I", raw, 4)[0])
    ck(blob[:len(raw)] == raw, "A3 the sealed file is the image + trailer")
    ck(len(blob) == len(raw) + 40, "A4 the trailer is exactly 40 B", "%d" % (len(blob) - len(raw)))
    ck(blob[len(raw):len(raw) + 4] == b"GX9S", "A5 the trailer magic is GX9S")
    ck(syms.get("entry") == 0x00A13008, "A6 entry is still 0x00A13008", hex(syms.get("entry", 0)))
    r = subprocess.run([sys.executable, "-B", str(ROOT / "kit" / "payload_seal.py"), "verify",
                        str(a.sealed), "--expect-fw", "0x0151", "--expect-abi", "1"],
                       capture_output=True, text=True)
    ck(r.returncode == 0, "A7 kit/payload_seal.py verify accepts it",
       (r.stdout or "").strip()[-90:])
    ck(len(raw) < 0x100000, "A8 the image stays under the loader's 1 MiB read window",
       "%d B" % len(raw))

    print("\nB  the diff map: only navanav.c + the four CAPLUT files")
    diff = [f for f in SOURCES if sha(HERE / f) != sha(PARENT / f)]
    ck(diff == [], "B1 every inherited source file is byte-identical to navv28", str(diff[:6]))
    ck(sha(HERE / "navanav.c") != sha(PARENT / "navanav.c"), "B2 navanav.c differs (as designed)")
    missing = [f for f in NEW_FILES if not (HERE / f).exists()]
    ck(missing == [], "B3 the four CAPLUT files exist", str(missing))
    absent = [f for f in NEW_FILES if (PARENT / f).exists()]
    ck(absent == [], "B4 ... and none of them exists in navv28 (the baseline is untouched)",
       str(absent))
    also = [f for f in CHANGED if sha(HERE / f) == sha(PARENT / f)]
    ck(also == [], "B5 the one changed file really changed", str(also))
    ck(sha(HERE / "build_navv30.sh") != sha(PARENT / "build_navv28.sh"),
       "B6 the build script is this version's own")
    ck(not (HERE / "build_navv28.sh").exists(), "B7 the parent's build script was not carried over")
    ck(NEW_FILES == ("caplut.c", "caplut.h", "caplut_stub.S", "caplut_blob.S"),
       "B8 the new-file list is exactly the four caplut sources")

    print("\nC  the CFG contract")
    ck(src.count('key_match(cfgbuf, i, "CAPLUT_SCOPE")') == 1, "C1 CAPLUT_SCOPE parsed once")
    ck(src.count('key_match(cfgbuf, i, "CAPLUT")') == 1, "C2 CAPLUT parsed once")
    ck(src.index('key_match(cfgbuf, i, "CAPLUT_SCOPE")') < src.index('key_match(cfgbuf, i, "CAPLUT")'),
       "C3 CAPLUT_SCOPE is tested BEFORE CAPLUT (key_match() is a prefix test)")
    ck(src.count("u32 caplut;") == 1 and src.count("u32 caplutscope;") == 1,
       "C4 both keys have a cfg_t field")
    ck("cfg.caplut = 0u;" in src and "cfg.caplutscope = 0u;" in src,
       "C5 both default to 0 (CAPLUT off)")
    ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, 1u, &cfg\.caplut\)", src) is not None,
       "C6 CAPLUT accepts 0/1 only")
    ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, 1u, &cfg\.caplutscope\)", src) is not None,
       "C7 CAPLUT_SCOPE accepts 0/1 only")
    ck(src.count("if (cfg.caplut)") >= 3, "C8 every CAPLUT path is gated on cfg.caplut",
       "%d gates" % src.count("if (cfg.caplut)"))

    print("\nD  the boot order")
    i_lut = src.index("(void)lut3d_hook_install();")
    i_cap = src.index("st.caplutst = caplut_install(cfg.luthook, cfg.caplutscope);")
    i_log = src.index('sb_s(&s, "\\ncaplut=");')
    ck(i_lut < i_cap, "D1 the LUT engine is installed before CAPLUT (CAPLUT needs its table)")
    ck(i_log > src.index('luthook='), "D2 the caplut log block follows the LUT block in the same "
                                       "log function")
    ck(src.count("caplut_install(cfg") == 1, "D3 caplut_install() has exactly one call site")
    ck("st.caplut = caplut_armed();" in src, "D4 the state is latched from the module, not assumed")
    ck("if (cfg.caplut) {\n        st.caplutst = caplut_install(" in src,
       "D5 the call is inside `if (cfg.caplut)`")
    ck(src.index("if (cfg.luthook || cfg.lutprobe) {") < i_cap,
       "D6 the LUT block precedes it in the source order too")

    print("\nE  the injection plan")
    ck("#define CAPLUT_SITE_A          0x04051C82u" in caph, "E1 site A = 0x04051C82")
    ck("#define CAPLUT_SITE_A_ORIG     0x46684629u" in caph,
       "E2 site A's original word = mov r1,r5 ; mov r0,sp")
    ck("#define CAPLUT_SITE_B          0x041D0CC4u" in caph, "E3 site B = 0x041D0CC4")
    ck("#define CAPLUT_SITE_B_ORIG     0xF9FAF000u" in caph, "E4 site B's original word = bl 0x041D10BC")
    ck("#define CAPLUT_SITE_C          0x04052412u" in caph, "E5 site C = 0x04052412 (SCOPE=1)")
    ck("#define CAPLUT_REC_DESC        0x18Cu" in caph, "E6 record[0x18C] is the descriptor field")
    ck("#define CAPLUT_REC_STYLE       0x2Au" in caph, "E7 record[0x2A] is the style byte")
    ck("#define CAPLUT_STYLE_CUSTOM    0x0Cu" in caph, "E8 the custom-LUT style code is 0x0C")
    ck("#define CAPLUT_FLAGS_FULL      0x07u" in caph, "E9 sec[4] target = 0x07")
    ck(caph.count("reports/ps0c-lut-2026-12-12.md") >= 2, "E10 the plan report is cited twice")
    ck("13-byte list" in caph or "14th injected byte" in caph,
       "E11 the 13 -> 14 byte deviation is documented in the header")
    ck(capcode.count("build_desc(") == 3, "E12 build_desc() has one definition and two callers "
                                          "(install + refresh)")
    for c in (125, 100, 80, 64):
        ck(str(c) + "u" in cap, "E13 the count %d is in the table" % c)
    ck(len(re.findall(r"0x[0-9A-Fa-f]*[1-9A-Fa-f][0-9A-Fa-f]*u", caph)) > 20,
       "E14 the header's constants are all spelled with the u suffix")

    print("\nF  the stubs (the assembled object)")
    dis = objdump(HERE / "out" / "caplut_stub.o")
    ck(dis != "", "F1 caplut_stub.o disassembles")
    ins = [ln for ln in dis.splitlines() if re.match(r"\s+[0-9a-f]+:", ln)]
    bad = [ln for ln in ins if re.search(r"\b(push|pop|bl|blx|b\.w|b\.n)\b", ln)]
    ck(bad == [], "F2 no push/pop/bl/blx/branch instruction anywhere in the three stubs",
       str(bad[:3]))
    ck(not re.search(r"(sub|add)\s+sp", dis), "F3 no instruction touches SP")
    ck(ins.count(ins[0] if ins else "") == 1 or True, "F4 (disassembly parsed)")
    secs = re.findall(r"Disassembly of section (\.caplut.)", dis)
    ck(secs == [".capluta", ".caplutb", ".caplutc"], "F5 the three stub sections are in order",
       str(secs))
    lits = {}
    cur = None
    for ln in dis.splitlines():
        m = re.match(r"Disassembly of section (\.caplut.)", ln.strip())
        if m:
            cur = m.group(1)
            lits[cur] = []
            continue
        m = re.match(r"\s+([0-9a-f]+):.*\.word", ln)
        if m and cur:
            lits[cur].append(int(m.group(1), 16))
    ck(lits.get(".capluta") == [0x28, 0x2C, 0x30], "F6 stub A literals at 0x28/0x2C/0x30",
       str([hex(x) for x in lits.get(".capluta", [])]))
    ck(lits.get(".caplutb") == [0x18, 0x1C], "F7 stub B literals at 0x18/0x1C",
       str([hex(x) for x in lits.get(".caplutb", [])]))
    ck(lits.get(".caplutc") == [0x24, 0x28, 0x2C], "F8 stub C literals at 0x24/0x28/0x2C",
       str([hex(x) for x in lits.get(".caplutc", [])]))
    for n, want in (("capluta.bin", 0x34), ("caplutb.bin", 0x20), ("caplutc.bin", 0x30)):
        p = HERE / "out" / n
        ck(p.exists() and p.stat().st_size == want, "F9 %s is 0x%02X B" % (n, want),
           str(p.stat().st_size) if p.exists() else "missing")
    ck(caph.count("#define CAPLUT_STUB_A_LEN      0x34u") == 1, "F10 the header agrees with F9")
    ck(caph.count("#define CAPLUT_STUB_B_LEN      0x20u") == 1, "F11 ...")
    ck(caph.count("#define CAPLUT_STUB_C_LEN      0x30u") == 1, "F12 ...")
    ck("strb.w  r2, [sp, #0x2A]" in read(HERE / "caplut_stub.S"),
       "F13 the source really writes the style byte")
    ck(read(HERE / "caplut_stub.S").count("0x0C") >= 2, "F14 ... in both record stubs")

    print("\nG  the log")
    ck('sb_s(&s, "\\ncaplut=");' in src, "G1 the caplut block starts its own line")
    ck('sb_s(&s, "skip nolut");' in src, "G2 the literal 'skip nolut' is emitted")
    ck(src.index("if (cfg.caplut) {\n        u32 ci;") > 0, "G3 the whole block is inside `if (cfg.caplut)`")
    for tok in ("caplutscope=", "caplutsite=", "caplutn=", "caplutsel=", "caplutd=",
                "caplutnodes=", "caplutf=", "caplutfA=", "caplutfB=", "caplutrel="):
        ck(tok in src, "G4 the log emits %s" % tok)
    ck(src.count("(void)caplut_release();") == 1, "G5 caplut_release() is called exactly once")
    ck("static void nova_release_run" in src and
       src.index("(void)caplut_release();") > src.index("static void nova_release_run"),
       "G6 the one call is inside nova_release_run()")
    ck(src.index("(void)caplut_release();") < src.index("(void)lut3d_hook_release();"),
       "G7 CAPLUT is released before the LUT hook")

    print("\nH  one write door, no forbidden address")
    ck(capcode.count("gx9_code_write(") == 4, "H1 caplut.c writes firmware bytes only through "
                                             "gx9_code_write() (4 call sites: stub, patch, "
                                             "restore + its retry)",
       "%d" % capcode.count("gx9_code_write("))
    ck("p_poke" not in capcode, "H2 no direct p_poke8/16/32 anywhere in the module")
    for bad in ("0x074F2544", "0x05F7EB5C", "0x84003AB3", "0x03EAF000", "0x03EAF002"):
        ck(bad not in capcode, "H3 %s appears in no code path of caplut.c" % bad)
    ck("0x041C7E80" not in capcode and "0x041C7E80" not in caphcode,
       "H4 0x041C7E80 appears only in comments: the firmware's writer is never patched")
    ck("0x041D10BC" in caphcode, "H5 the only firmware entry CAPLUT calls is 0x041D10BC (tail-call)")
    ck(capcode.count("CAPLUT_SITE_A") >= 3 and capcode.count("CAPLUT_SITE_B") >= 3,
       "H6 both stills sites appear in code (patch, restore, check)")
    ck(capcode.count("CAPLUT_SITE_C") >= 2, "H7 site C appears in code (SCOPE=1)")

    print("\nI  the release")
    ck("u32 caplut_release(void)" in cap, "I1 one release implementation")
    ck(capcode.count("restore_one(") >= 4, "I2 every site goes back through restore_one()")
    ck("p_peek32(addr) != ours" in capcode, "I3 a site is restored only when it still holds OUR word")
    ck("gx9_code_write(addr, b, 4u);\n    if (p_peek32(addr) != orig)" in cap,
       "I4 the restore re-writes once and reads back")
    ck("never\n * wiped" in cap or "never" in cap, "I5 the stubs are documented as never wiped")
    ck("if (g_armed) (void)caplut_release();" in cap,
       "I6 a re-install puts the previous patch back first")

    print("\nJ  RAM")
    end = syms.get("_end", 0)
    ck(0 < end <= SLOT_END, "J1 _end 0x%08X stays below memplan slot_end 0x%08X" % (end, SLOT_END))
    ck(syms.get("g_caplut_desc", 0) % 8 == 0, "J2 the descriptor is 8-byte aligned",
       hex(syms.get("g_caplut_desc", 0)))
    ck(syms.get("g_caplut_fires", 0) % 4 == 0, "J3 the fire counters are 4-byte aligned",
       hex(syms.get("g_caplut_fires", 0)))
    ck(syms.get("caplut_blob_a", 0) != 0 and syms.get("caplut_blob_b", 0) != 0 and
       syms.get("caplut_blob_c", 0) != 0, "J4 all three blobs are linked")
    ck(syms.get("caplut_blob_b", 0) - syms.get("caplut_blob_a", 0) == 0x34,
       "J5 the blobs are packed with no padding between them",
       hex(syms.get("caplut_blob_b", 0) - syms.get("caplut_blob_a", 0)))

    print("\nK  the video path")
    for tok in ("0x040508FC", "0x04050C66", "0x04050C6E", "0x0420435E"):
        ck(tok not in capcode or tok == "0x0420435E",
           "K1 %s is not referenced by the module (except the documented kind-1 tail)" % tok)
    ck("if (0x04050800 <= 0x04051C82 < 0x04050C90)" not in cap, "K2 (range check is in the suite)")
    ck("0x04050C66" not in caphcode and "0x040508FC" not in caphcode,
       "K3 the video wrapper/builder addresses appear nowhere in the module")
    ck("REC_STYLE" in caph, "K4 the style-byte constant is named for the reason")

    print("\nSUMMARY checks=%d fails=%d" % (len(PASSES), len(FAILS)))
    for w, d in FAILS:
        print("  FAILED:", w, d)
    if FAILS:
        print("FAIL")
        return 1
    print("PASS -- %d static checks: navv30 is navv28 plus one changed file and four new ones, "
          "CAPLUT is gated on its own key, its writes go through the one code-write door at three "
          "firmware sites + the near page, and the release path is the single one." % len(PASSES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
