#!/usr/bin/env python3
"""check_navv12.py -- static red-line check for the GX9 navv12 payload (out/GX9LDR_NAVV12.BIN).

navv12 is navv11 plus ONE transport: the camera UI task runs the level-2 commit (upstream native.c's
ui_call/nv_ui_recv/ui_wait/ui_wake).  Everything is opt-in (UIHOOK/UIQ/UITEST default 0), so this
checker is about the things the addition can break:

  WHAT COULD GO WRONG                              GROUP
  the payload contract (GXLD/entry/seal)           1
  navv11's sources/artefacts drift, or a copied    2  (byte-identity vs port/gx9/navv11; the three
      file silently forks                              generated tables are compared field for field)
  a new write path or an unnamed mirror address    3  (p_call has exactly FOUR call sites now:
                                                       p0_call, p9_call, p23_open, ui_run_jobs)
  the UI hook touches the wrong instruction, or    4  (site/orig/relay constants, the 12 relay bytes,
      writes code outside the SMP gate                nv_ui_recv calls ui_run_jobs exactly twice,
                                                       every instruction-byte write is gx9_code_write*)
  the UI transport stops being opt-in              5  (defaults 0, range checks, UIHOOK=0 returns
                                                       before the site read, UIQ needs a live hook,
                                                       the log line only when a key is on, the
                                                       jobs keep file IO out of the UI task)
  a libc helper the firmware does not have         6  (no __aeabi_*, no printf/malloc)

usage: python port/gx9/navv12/check_navv12.py --elf out/navv12.elf --bin out/navv12.bin \
           --sealed out/navv12.sealed.bin --disasm out/navanav.disasm.txt \
           --readelf out/navanav.readelf.txt --json9 out/page-map-others/items.json \
           --hdr0 page0_fields.h --hdr9 page9_fields.h --hdr23 p23_fields.h
exit 0 = every check passed.  Any FAIL is fatal: do not copy the BIN to a card.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARENT11 = ROOT / "port" / "gx9" / "navv11"
PARENT10 = ROOT / "port" / "gx9" / "navv10"

PAYLOAD_BASE = 0x00A13000
SLOT_END = 0x00B33000
HOLE_END = 0x00C40000
MAX_FILE = 0x100000
MIRROR_LO, MIRROR_HI = 0x06137C90, 0x0613C000
G_BLOCK = 0x0613B0E0
UI_SITE = 0x03F6D5B4
UI_RELAY = 0x04758020
NAVV11_RAW_LEN = 229800

# navv12 copies these from navv11 UNCHANGED (sha256 compared to the parent directory)
SAME_AS_NAVV11 = [
    "nav_pages_v8.c", "nav_pages_v8.h", "i18n_pack_v8.c", "plat_gx9.c", "plat_gx9.h",
    "nav_store_v4.c", "nav_store_v4.h", "osd_off.c", "osd_off.h", "mute_key.c", "mute_key.h",
    "mute_key2.c", "mute_key2.h", "smp_sync.c", "smp_sync.h", "smp_sync.S", "sites.h", "ui.h",
    "ui_i18n.c", "stub.S", "stubv.S", "blob.S", "blobv.S", "mute_key2.S", "navanav.ld",
    "osd_stub.ld", "page0_page.c", "page0_page.h", "p23_page.c", "p23_page.h",
    "pages_v11.c", "pages_v11.h", "ui.c",
]
# navv12 writes these itself: sha must DIFFER from navv11's and carry the documented hunks
EDITED_V12 = {
    "navanav.c": ["ui_queue.h", "cfg.uihook", "cfg.uiq", "cfg.uitest", "ui_install()",
                  "ui_set_effective_q", "p0_set_uiq", "p9_set_uiq", "ui_selftest",
                  "ui_release();", "uihook=", "uirecv=", "uijobs=", "uitest=", "uiself=",
                  "uiq=", "uiwk=", "uiwo="],
    "page0_live.c": ["ui_queue.h", "p0_uiq_on", "p0_commit_core", "p0_job", "P0_WHY_UITIMEOUT",
                     "ui_call", "ui_wait(tk, 1500u, &ret)", "why=uitimeout"],
    "page0_live.h": ["P0_WHY_UITIMEOUT", "p0_set_uiq"],
    "page9_live.c": ["ui_queue.h", "p9_uiq_on", "p9_commit_core", "p9_job", "P9_WHY_UITIMEOUT",
                     "ui_call", "ui_wait(tk, 1500u, &ret)"],
    "page9_live.h": ["P9_WHY_UITIMEOUT", "p9_set_uiq"],
}
NEW_FILES = ["ui_queue.c", "ui_queue.h", "check_navv12.py", "navv12_harness.py",
             "test_navv12_equiv.py", "test_navv12_uiq.py", "test_navv12_guard.py",
             "mk_cards_navv12.py", "build_navv12.sh"]
BANNED = ["__aeabi_idiv", "__aeabi_uidiv", "__aeabi_ldiv", "__aeabi_memcpy", "__aeabi_memclr",
          "__aeabi_ddiv", "__aeabi_fdiv", "printf", "sprintf", "snprintf", "malloc", "free",
          "memmove", "strlen", "strcpy", "abort", "__stack_chk_fail"]

FAILED: list[str] = []
CHECKS = 0


def ck(ok, what, detail=""):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(what)
    print(f"  [{'PASS' if ok else 'FAIL'}] {what}" + (f"  ({detail})" if detail else ""))
    return ok


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_syms(path: Path):
    syms = {}
    row = re.compile(r"^\s*\d+:\s+([0-9a-f]{8,})\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = row.match(line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        if name and (name not in syms or int(size) > syms[name][1]):
            syms[name] = (int(value, 16), int(size))
    return syms


def owning(syms, addr):
    best = None
    for name, (v, sz) in syms.items():
        if v <= addr < v + sz and sz:
            if best is None or sz < syms[best][1]:
                best = name
    return best


def body_lines(disasm: str, syms, name: str):
    fn = syms.get(name)
    if not fn:
        return None
    lo, hi = fn[0], fn[0] + fn[1]
    out = []
    for line in disasm.splitlines():
        m = re.match(r"\s*([0-9a-f]+):", line)
        if m and lo <= int(m.group(1), 16) < hi:
            out.append(line)
    return out


def array_body(text: str, head: str):
    try:
        return text.split(head, 1)[1].split("};", 1)[0]
    except IndexError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elf", required=True)
    ap.add_argument("--bin", required=True)
    ap.add_argument("--sealed", required=True)
    ap.add_argument("--disasm", required=True)
    ap.add_argument("--readelf", required=True)
    ap.add_argument("--json9", required=True)
    ap.add_argument("--hdr0", required=True)
    ap.add_argument("--hdr9", required=True)
    ap.add_argument("--hdr23", required=True)
    a = ap.parse_args()
    raw = Path(a.bin).read_bytes()
    sealed = Path(a.sealed).read_bytes()
    json9_path = Path(a.json9)
    json9 = json.load(open(json9_path, encoding="utf-8"))
    hdr0 = Path(a.hdr0).read_text(encoding="utf-8")
    hdr9 = Path(a.hdr9).read_text(encoding="utf-8")
    hdr23 = Path(a.hdr23).read_text(encoding="utf-8")
    syms = load_syms(Path(a.readelf))
    disasm = Path(a.disasm).read_text(encoding="utf-8", errors="replace")
    src = {f: (HERE / f).read_text(encoding="utf-8", errors="replace")
           for f in ("navanav.c", "ui_queue.c", "ui_queue.h", "page0_live.c", "page9_live.c")}

    print("1 the payload contract")
    ck(raw[:4] == b"GXLD", "the image starts with GXLD", raw[:4].hex())
    ck(struct.unpack_from("<I", raw, 4)[0] == len(raw), "the size word equals the image length")
    ck(len(sealed) == len(raw) + 40, "the sealed file is the image + a 40 B trailer",
       "%d = %d + 40" % (len(sealed), len(raw)))
    ck(sealed[:len(raw)] == raw, "the sealed file starts with the raw image")
    ck(sealed[len(raw):len(raw) + 4] == b"GX9S", "the trailer's magic is GX9S")
    ck(len(raw) <= MAX_FILE, "the image is inside the loader's 1 MiB read", str(len(raw)))
    ev = syms.get("entry", (0, 0))[0] & ~1
    ck(ev == PAYLOAD_BASE + 8, "entry sits at GXLD+8 (0x00A13008)", hex(ev))
    ck(len(raw) > NAVV11_RAW_LEN, "navv12 is larger than navv11 (the queue is in it)",
       "+%d B" % (len(raw) - NAVV11_RAW_LEN))
    end = max((v + s for v, s in syms.values()), default=0)
    ck(end <= SLOT_END and end < HOLE_END and end > PAYLOAD_BASE,
       "the last symbol is inside the payload slot", hex(end))

    print("2 provenance: navv11's files are byte-identical; only the five declared files changed")
    for f in SAME_AS_NAVV11:
        p, q = HERE / f, PARENT11 / f
        if not p.exists():
            ck(False, "%s is present in navv12" % f)
            continue
        ck(sha(p) == sha(q), "%s is byte-identical to navv11's" % f, sha(p)[:16])
    for f, markers in EDITED_V12.items():
        p, q = HERE / f, PARENT11 / f
        text = p.read_text(encoding="utf-8", errors="replace")
        ck(sha(p) != sha(q), "%s really changed (navv12's own copy)" % f)
        miss = [m for m in markers if m not in text]
        ck(not miss, "%s carries all %d declared navv12 hunks" % (f, len(markers)), str(miss[:3]))
    for f in NEW_FILES:
        ck((HERE / f).is_file(), "%s exists (navv12's own file)" % f)
    for f in ("ui_queue.c", "ui_queue.h"):
        p, q = HERE / f, PARENT11 / f
        ck(not q.exists(), "%s did not exist in navv11 (it is new, not a quiet fork)" % f)
    # the three generated tables: same compiler-visible content as navv11's (comment path changed)
    for name, hdr, head in (("page0", hdr0, "static const p0_field P0F[P0_N] = {"),
                            ("page9", hdr9, "static const p9_field P9F[P9_N] = {")):
        parent = (PARENT11 / ("%s_fields.h" % name)).read_text(encoding="utf-8")
        b0 = array_body(hdr, head)
        b1 = array_body(parent, head)
        ck(b0 is not None and b0 == b1, "the %s field table is field-for-field navv11's" % name)
    p23a = array_body(hdr23, "static const p23_item P2F[P2_N] = {")
    p23b = array_body((PARENT11 / "p23_fields.h").read_text(encoding="utf-8"),
                      "static const p23_item P2F[P2_N] = {")
    ck(p23a is not None and p23a == p23b, "the pages-2/3 table is field-for-field navv11's")

    print("3 the generated tables are the analysis artefacts, again")
    want9 = hashlib.sha256(json9_path.read_bytes()).hexdigest()
    ck(("P9_JSON_SHA256 \"%s\"" % want9) in hdr9, "P9_JSON_SHA256 == sha256(page-map-others)")
    ck(("P23_JSON_SHA256 \"%s\"" % want9) in hdr23, "P23_JSON_SHA256 == sha256(page-map-others)")
    r = subprocess.run([sys.executable, "-B", str(HERE / "gen_fields.py"), "--check"],
                       capture_output=True, text=True, cwd=str(HERE))
    ck(r.returncode == 0, "gen_fields.py --check passes for all three headers",
       (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "")
    for hdr, n, name in ((hdr0, 32, "page0"), (hdr9, 22, "page9")):
        addrs = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr, re.M)]
        ck(len(addrs) == n, "the %s header has %d row entries" % (name, n), str(len(addrs)))
        ck(all(MIRROR_LO <= x < MIRROR_HI for x in addrs if x),
           "%s: every non-zero row address is in the mirror" % name)
    ck("0x05eb23c0" in hdr9.lower(), "the page-9 header names the row table 0x05EB23C0")
    ck("write_abs" not in hdr23 and "0x0613" not in hdr23,
       "the pages-2/3 header contains NO field address (preview only)")

    print("4 the write surface: four p_call sites, and the UI code never writes code by hand")
    sites = [int(m.group(1), 16) for m in
             re.finditer(r"^\s*([0-9a-f]+):.*\bbl\s+0x[0-9a-f]+\s+<p_call>", disasm, re.M)]
    ck(len(sites) == 4, "p_call has exactly FOUR call sites (page 0, page 9, pages 2/3, ui_run_jobs)",
       str(len(sites)))
    owners = sorted(owning(syms, s) or "?" for s in sites)
    ck(owners == sorted(["p0_call", "p9_call", "p23_open", "ui_run_jobs"]),
       "…one each in p0_call, p9_call, p23_open, ui_run_jobs", str(owners))
    addrs0 = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr0, re.M)]
    addrs9 = [int(x, 16) for x in re.findall(r"^\s*\{ 0x([0-9a-fA-F]{8})u,", hdr9, re.M)]
    named = {x for x in addrs0 + addrs9 if x} | {G_BLOCK}
    stray = []
    for off in range(0, len(raw) - 4, 4):
        w = struct.unpack_from("<I", raw, off)[0]
        if MIRROR_LO <= w < MIRROR_HI and w not in named:
            stray.append((off, hex(w)))
    ck(not stray, "no mirror-window address in the image is outside P0F/P9F + G_BLOCK",
       str(stray[:4]))
    ck("0x0613" not in src["ui_queue.c"].lower() and "0x0613" not in src["ui_queue.h"].lower(),
       "ui_queue.c/h name no settings-mirror address (the jobs reuse p0/p9's recipe)")

    print("5 the UI hook: the exact site, the exact relay, and the jobs run twice per recv")
    hdr = src["ui_queue.h"]
    for pat, what in ((r"#define UI_RECV_SITE\s+0x03F6D5B4u", "the recv site 0x03F6D5B4"),
                      (r"#define UI_RECV_ORIG\s+0xFC2FF2ADu", "the original word ad f2 2f fc"),
                      (r"#define UI_RELAY_ADDR\s+0x04758020u", "the all-FF relay slot 0x04758020"),
                      (r"#define UI_MSG_RECV\s+0x0421AE16u", "msg_recv 0x0421AE16"),
                      (r"#define UI_MSG_SEND\s+0x0421ACF4u", "msg_send 0x0421ACF4"),
                      (r"#define UI_MAILBOX\s+0x000000C1u", "mailbox 0xC1"),
                      (r"#define UI_TICK_W2\s+0x000E8004u", "the idle tick's real third word 0xE8004")):
        ck(re.search(pat, hdr) is not None, "ui_queue.h declares %s" % what)
    ck(re.search(r"0xDF,\s*0xF8,\s*0x04,\s*0xC0,\s*0x60,\s*0x47,\s*0x00,\s*0xBF",
                 src["ui_queue.c"]) is not None,
       "the relay bytes are df f8 04 c0 60 47 00 bf (ldr.w r12,[pc,#4] ; bx r12 ; nop)")
    ck("gx9_code_write_words(UI_RELAY_ADDR" in src["ui_queue.c"],
       "the relay is published through gx9_code_write_words (the SMP gate)")
    ck("gx9_code_write(UI_RECV_SITE, bl, 4u)" in src["ui_queue.c"],
       "the site patch goes through gx9_code_write (the SMP gate)")
    ck("gx9_code_write(UI_RECV_SITE, orig, 4u)" in src["ui_queue.c"],
       "the release restore goes through gx9_code_write (the SMP gate)")
    ck("p_poke" not in src["ui_queue.c"] and "p_code_patch" not in src["ui_queue.c"],
       "ui_queue.c contains no raw p_poke/p_code_patch code write")
    for fn in ("nv_ui_recv", "ui_call", "ui_wait", "ui_install", "ui_release", "ui_wake",
               "ui_run_jobs", "ui_noop_job", "ui_selftest", "ui_hook_active", "ui_install_rc",
               "ui_release_rc", "ui_wakes", "ui_recv_calls", "ui_jobs_run", "ui_timeouts",
               "ui_test_rc", "ui_test_self", "ui_noop_runs", "ui_noop_self"):
        ck(fn in syms, "the payload exports %s" % fn)
    for var in ("uiq", "ui_head", "ui_tail", "ui_seq", "ui_active", "ui_in_recv", "ui_marks"):
        ck(var in syms, "the payload exports the queue word %s" % var)
    jobs_calls = [int(m.group(1), 16) for m in
                  re.finditer(r"^\s*([0-9a-f]+):.*\bbl\s+0x[0-9a-f]+\s+<ui_run_jobs>", disasm, re.M)]
    ck(len(jobs_calls) == 2, "ui_run_jobs is called exactly twice (before and after msg_recv)",
       str(len(jobs_calls)))
    ck(sorted(owning(syms, s) or "?" for s in jobs_calls) == ["nv_ui_recv", "nv_ui_recv"],
       "…both times from nv_ui_recv", str([owning(syms, s) for s in jobs_calls]))
    recv_body = "\n".join(body_lines(disasm, syms, "nv_ui_recv") or [])
    ck("movw\tr3, #0xae17" in recv_body and "movt\tr3, #0x421" in recv_body,
       "nv_ui_recv materialises msg_recv 0x0421AE16 into r3 (movw/movt)")
    ck("blx\tr3" in recv_body, "…and calls it indirectly (the gx9.h function pointer)")
    ck("r = msg_recv(mbx, buf, tmo);" in src["ui_queue.c"],
       "nv_ui_recv passes the SAME arguments to msg_recv")
    ck("return r;" in src["ui_queue.c"], "nv_ui_recv returns msg_recv's value unchanged")
    ck("for (;;)" not in src["ui_queue.c"].split("int nv_ui_recv")[1].split("}")[0],
       "nv_ui_recv has no loop (no slicing of a -1 wait)")

    print("6 the transport is opt-in, and the job keeps file IO out of the UI task")
    nav = src["navanav.c"]
    for f in ("uihook", "uiq", "uitest"):
        ck(re.search(r"cfg\.%s = 0u;" % f, nav) is not None, "cfg.%s defaults to 0" % f)
        ck(re.search(r'key_match\(cfgbuf, i, "%s"\)' % f.upper(), nav) is not None,
           "%s= is parsed" % f.upper())
        ck(re.search(r"cfg_num\(cfgbuf, i, k, 0u, 1u, &cfg\.%s\)" % f, nav) is not None,
           "%s= is range-checked 0..1" % f.upper())
    ck("ui_set_effective_q((cfg.uiq && ui_hook_active()) ? 1u : 0u)" in nav,
       "UIQ is effective only with a LIVE hook (otherwise navv11's direct call)")
    q = src["ui_queue.c"]
    ck(q.index("if (!ui_want_hook) return UI_OK;") < q.index("w = p_peek32(UI_RECV_SITE);"),
       "UIHOOK=0 returns BEFORE the site read")
    ck("if (cfg.uihook || cfg.uiq || cfg.uitest)" in nav,
       "the UI log line is emitted only when a UI key is on")
    p0 = src["page0_live.c"]
    ck("if (p0_uiq_on)" in p0 and "ui_call(((u32)(void *)p0_job) | 1u" in p0,
       "p0_commit queues p0_job when UIQ=1")
    ck("ui_wait(tk, 1500u, &ret)" in p0 and "P0_WHY_UITIMEOUT" in p0,
       "p0_commit waits 1500 ms and reports why=uitimeout")
    ck("return p0_commit_core(row, idx, 1);" in p0,
       "UIQ=0 still runs the navv11 core with save=1 (byte for byte)")
    ck(p0.count("p0_evt_save()") >= 2 and "static int p0_commit_core(int row, int idx, int save)" in p0,
       "p0_commit_core's file write is the save= argument (the job passes 0)")
    p9 = src["page9_live.c"]
    ck("if (p9_uiq_on)" in p9 and "ui_wait(tk, 1500u, &ret)" in p9,
       "p9_commit queues p9_job when UIQ=1 and waits 1500 ms")
    ck("return p9_commit_core(row, idx, 1);" in p9, "UIQ=0 still runs navv11's p9 core")
    ck("ui_release();" in nav,
       "every release path (unhook) gives the UI task its own recv back")
    ck("if (cfg.uitest) ui_selftest();" in nav, "UITEST=1 runs the no-op self-test")
    ck("ui_config(cfg.uihook, cfg.uiq, cfg.uitest);" in nav, "the three keys reach ui_queue.c")

    print("7 no helper the firmware does not have")
    for b in BANNED:
        ck(b not in syms, "%s is not linked" % b)
    ck(not [s for s in syms if s.startswith("__aeabi_")], "no __aeabi_* helper at all",
       str([s for s in syms if s.startswith("__aeabi_")][:3]))
    ck("__aeabi" not in disasm, "no call to an __aeabi helper in the disassembly")
    ck(sum(1 for s in syms if s in ("memcpy", "memset")) <= 2,
       "only plat_gx9.c's own memcpy/memset are defined")

    print()
    print(f"{CHECKS} checks, {len(FAILED)} failed")
    if FAILED:
        print("FAIL")
        return 1
    print("PASS -- the contract, the navv11 provenance, the four-call write surface, the UI hook's "
          "site/relay/SMP door, the opt-in switches and the libc surface are as documented")
    return 0


if __name__ == "__main__":
    sys.exit(main())
