#!/usr/bin/env python3
"""NOVA-GX9 package assembler and validator (assembly + verification only, never flashing).

WHAT THIS DOES
  Reads the Panasonic official DC-GX9 V1.5 container (fw/GX9__V15.bin), the decrypted
  program component (out/gx9_dec/03_program.bin), the reassembled loader stub
  (out/loader_gx9.bin) and the GX9 target recipe (port/gx9/targets_gx9.json), verifies
  every target value against its evidence, then writes the *intermediate*
  "awaiting container rebuild + signature" artefacts to out/pkg/.

WHAT THIS DOES NOT DO
  It does not build a UPD container, does not re-encrypt, does not sign, does not
  compute a package CRC, and does not touch a camera or a card. out/pkg/ therefore
  contains NO flashable firmware. See out/pkg/README-NOT-FLASHABLE.txt and
  reports/installer-package.md.

VALIDATION POLICY
  Every hard check must pass. If any hard check fails the script exits 2 and writes
  nothing (an existing out/pkg/ from an earlier successful run is left untouched and
  is explicitly reported as stale). Fields that cannot be proven are not failed
  silently: they are listed as "unverified" and carried into the manifest.

DEPENDENCIES
  Python standard library only (offline, deterministic). The installer's own target
  loader and P-256 public-key derivation are imported read-only from repo/installer
  to prove the recipe is really readable by the installer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# The installer is imported read-only for the schema/key checks; never leave __pycache__
# behind in repo/ (the task keeps repo/ untouched).
sys.dont_write_bytecode = True

# --------------------------------------------------------------------------------------
# constants that are NOT target data (only the frozen evidence cross-checks live here)

GX80_LDR_OFFICIAL = "3d6876a0146de8576eb2395a858de1213d1b92c65b779df3a331cfd5a4584546"
GX80_HOOK_ENCODINGS = [
    # (src, dst, expected bytes) -- the same encoder must reproduce the GX80 records.
    (0x1A7EE0, 0x3F000, "97f68ef8"),
    (0x1A7F5C, 0x3F000, "97f650f8"),
]
UPD_MAGIC = b"UPD\x00"
GXLD = b"GXLD"

P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
P256_A = -3 % P256_P
P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B


# --------------------------------------------------------------------------------------
# small helpers

def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    d = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


def u16(b: bytes, off: int) -> int:
    return struct.unpack_from("<H", b, off)[0]


def u32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]


def on_p256(k: bytes) -> bool:
    """True if the 64-byte x_le || y_le value is a point on P-256."""
    if len(k) != 64:
        return False
    x = int.from_bytes(k[:32], "little")
    y = int.from_bytes(k[32:], "little")
    if not (0 <= x < P256_P and 0 <= y < P256_P):
        return False
    return (y * y - (x * x * x + P256_A * x + P256_B)) % P256_P == 0


def bl_encode(src: int, dst: int) -> bytes:
    """Encode a Thumb-2 BL from src to dst (little-endian halfwords)."""
    off = dst - (src + 4)
    if off % 2:
        raise ValueError("BL target must be halfword aligned")
    if not -(1 << 24) <= off < (1 << 24):
        raise ValueError("BL target outside +-16 MiB")
    u = off & 0x1FFFFFF
    s = (u >> 24) & 1
    i1 = (u >> 23) & 1
    i2 = (u >> 22) & 1
    imm10 = (u >> 12) & 0x3FF
    imm11 = (u >> 1) & 0x7FF
    j1 = (1 ^ i1) ^ s
    j2 = (1 ^ i2) ^ s
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0xD000 | (j1 << 13) | (j2 << 11) | imm11
    return hw1.to_bytes(2, "little") + hw2.to_bytes(2, "little")


def bl_decode(src: int, b: bytes) -> int:
    hw1 = int.from_bytes(b[:2], "little")
    hw2 = int.from_bytes(b[2:4], "little")
    s = (hw1 >> 10) & 1
    imm10 = hw1 & 0x3FF
    j1 = (hw2 >> 13) & 1
    j2 = (hw2 >> 11) & 1
    imm11 = hw2 & 0x7FF
    i1 = 1 ^ (j1 ^ s)
    i2 = 1 ^ (j2 ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | (imm10 << 12) | (imm11 << 1)
    if off & 0x1000000:
        off -= 0x2000000
    return src + 4 + off


def elf32_arm_entry(p: Path) -> Optional[int]:
    with open(p, "rb") as f:
        h = f.read(52)
    if len(h) < 52 or h[:4] != b"\x7fELF":
        return None
    if h[4] != 1 or h[5] != 1:          # ELFCLASS32, ELFDATA2LSB
        return None
    if struct.unpack_from("<H", h, 18)[0] != 40:   # EM_ARM
        return None
    return struct.unpack_from("<I", h, 24)[0]


# --------------------------------------------------------------------------------------
# check collection

@dataclass
class Check:
    cid: str
    title: str
    ok: bool
    expected: str
    actual: str
    evidence: str = ""
    hard: bool = True


@dataclass
class Report:
    checks: list = field(default_factory=list)
    unverified: list = field(default_factory=list)

    def add(self, cid: str, title: str, ok: bool, expected, actual, evidence: str = "", hard: bool = True) -> bool:
        self.checks.append(Check(cid, title, bool(ok), str(expected), str(actual), evidence, hard))
        return bool(ok)

    def add_unverified(self, uid: str, title: str, reason: str, evidence: str = "") -> None:
        self.unverified.append({"id": uid, "title": title, "reason": reason, "evidence": evidence})

    @property
    def hard(self) -> list:
        return [c for c in self.checks if c.hard]

    @property
    def failed(self) -> list:
        return [c for c in self.checks if not c.ok]


# --------------------------------------------------------------------------------------
# recipe loading

REQUIRED_ACTIONS = ["pubkey", "hook", "stub", "version", "fwid", "payload"]


def load_recipe(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def install_targets_check(root: Path, recipe_path: Path) -> tuple[bool, str]:
    """Prove the file is really consumable by the installer's own Targets loader."""
    inst = root / "repo" / "installer"
    if not inst.is_dir():
        return False, f"repo/installer not found under {root}"
    if str(inst) not in sys.path:
        sys.path.insert(0, str(inst))
    try:
        from gx80inst.targets import Targets  # read-only import of the installer
        Targets.load(recipe_path)
        return True, "gx80inst.targets.Targets.load() accepted the file"
    except Exception as e:  # noqa: BLE001 - report the installer's own words
        return False, f"{type(e).__name__}: {e}"


def project_key_check(root: Path, recipe: dict) -> tuple[bool, str]:
    """Derive the public key from the key file with the installer's own pure-Python signer."""
    kp = root / recipe["project_key"]["path"]
    if not kp.is_file():
        return False, f"key file not found: {kp}"
    try:
        d = int(json.loads(kp.read_text(encoding="utf-8"))["d"], 16)
    except Exception as e:  # noqa: BLE001
        return False, f"unreadable key file: {e}"
    try:
        proj = root / "repo" / "installer" / "project"
        if str(proj) not in sys.path:
            sys.path.insert(0, str(proj))
        import gx80_sign  # noqa: PLC0415
        pub = gx80_sign.pub_le(d).hex()
    except Exception as e:  # noqa: BLE001
        return False, f"cannot derive public key: {type(e).__name__}: {e}"
    want = recipe["project_key"]["public_key_le"]
    return pub == want, f"derived {pub[:16]}... ({'==' if pub == want else '!='} recipe {want[:16]}...)"


# --------------------------------------------------------------------------------------
# main assembly

def run(root: Path, recipe_path: Path, out_dir: Path, check_only: bool, force: bool) -> int:
    rep = Report()
    problems: list[str] = []

    # ---------------- recipe structure ------------------------------------------------
    try:
        recipe = load_recipe(recipe_path)
    except Exception as e:  # noqa: BLE001
        rep.add("C01", "读取 recipe", False, "parseable JSON", f"{type(e).__name__}: {e}")
        print(f"不能读取 recipe：{e}")
        return 2

    pk = recipe.get("project_key", {}).get("public_key_le", "")
    rep.add("C01", "recipe format 与 project_key", recipe.get("format") == 1 and len(pk) == 128 and all(c in "0123456789abcdef" for c in pk),
            "format=1, public_key_le 128 hex", f"format={recipe.get('format')}, len(pk)={len(pk)}")

    fw = recipe["firmware"][0]
    pkg_name = "loader6"
    pkg = fw["packages"][pkg_name]
    actions_list = pkg["recipe"]
    actions = {}
    for a in actions_list:
        actions.setdefault(a.get("kind"), a)

    kinds_ok = sorted(actions) == sorted(REQUIRED_ACTIONS) and len(actions_list) == len(REQUIRED_ACTIONS)
    rep.add("C02", "recipe 六类 action 各恰好一次", kinds_ok,
            "pubkey/hook/stub/version/fwid/payload", ",".join(a.get("kind", "?") for a in actions_list))

    ev_ok = True
    ev_detail = []
    for a in actions_list:
        if not isinstance(a.get("evidence"), str) or not a["evidence"].strip():
            ev_ok = False
            ev_detail.append(f"{a.get('kind')}: no evidence")
        if not isinstance(a.get("verified"), bool):
            ev_ok = False
            ev_detail.append(f"{a.get('kind')}: verified not bool")
    fe = recipe.get("field_evidence", {})
    if not isinstance(fe, dict) or len(fe) < 20:
        ev_ok = False
        ev_detail.append("field_evidence missing/short")
    for k, v in (fe or {}).items():
        if not isinstance(v, dict) or not isinstance(v.get("evidence"), str) or not v["evidence"].strip():
            ev_ok = False
            ev_detail.append(f"field_evidence[{k}]: no evidence")
        if not isinstance(v.get("verified"), bool):
            ev_ok = False
            ev_detail.append(f"field_evidence[{k}]: verified not bool")
    rep.add("C03", "每个 action / 目标字段都带 evidence 与 verified", ev_ok,
            "all non-empty + boolean", "ok" if ev_ok else "; ".join(ev_detail[:8]))

    ok, detail = install_targets_check(root, recipe_path)
    rep.add("C04", "安装器 Targets.load() 能读取本文件", ok, "accepted", detail)

    # ---------------- inputs and provenance ------------------------------------------
    official = root / "fw" / "GX9__V15.bin"
    component_path = root / "out" / "gx9_dec" / "03_program.bin"
    eep_fix_path = root / "out" / "gx9_dec" / "14_eep_fix.bin"
    stub_path = root / "out" / "loader_gx9.bin"
    toc_path = root / "reports" / "gx9_toc.json"

    toc = {}
    try:
        toc = json.loads(toc_path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        rep.add("C05", "读取官方包证据 reports/gx9_toc.json", False, "JSON", f"{type(e).__name__}: {e}")

    fw_bytes = None
    if official.is_file():
        fw_bytes = official.read_bytes()
        rep.add("C05", "官方 UPD 字节与 reports/gx9_toc.json 一致",
                len(fw_bytes) == toc.get("size") and sha(fw_bytes) == toc.get("sha256"),
                f"{toc.get('size')} B / {toc.get('sha256')}",
                f"{len(fw_bytes)} B / {sha(fw_bytes)}")
    else:
        rep.add("C05", "官方 UPD 存在", False, str(official), "missing")

    model_code = fw["official_package"].get("model_code", "MC282")
    if fw_bytes is not None:
        hdr_ok = (
            fw_bytes[:4] == UPD_MAGIC
            and fw_bytes[0x0C:0x0C + len(model_code)] == model_code.encode()
            and u16(fw_bytes, 0x1C) == 0x0151
            and u16(fw_bytes, 0x2BC) == 0x0151
            and u32(fw_bytes, 0x2E8) == int(fw["official_package"].get("record_count", 36))
        )
        rep.add("C06", "UPD 头：magic / MC282 / 0x0151 / 36 条目录", hdr_ok,
                "UPD\\0 + MC282 + 0x0151@0x1C,0x2BC + 36 records",
                f"magic={fw_bytes[:4]!r} model={fw_bytes[0x0C:0x11]!r} v1c={u16(fw_bytes, 0x1C):#06x} "
                f"v2bc={u16(fw_bytes, 0x2BC):#06x} n={u32(fw_bytes, 0x2E8)}")
    else:
        rep.add("C06", "UPD 头", False, "official file readable", "prerequisite missing")

    progs = [s for s in toc.get("sections", []) if s.get("index") == 3 and s.get("name") == "program"]
    prog_rec = progs[0] if progs else {}
    rep.add("C07", "TOC 的 program 记录存在且字段正确",
            bool(prog_rec) and prog_rec.get("size") == 0x970000 and prog_rec.get("load_addr") == 0x80000
            and prog_rec.get("sha256_plaintext") == "72f1c9063ed462c6105f1f7ddfadef582d7c832a6aa394ce1e87a1790b03c65c",
            "index=3, size=0x970000, load=0x80000, plaintext sha=72f1c9...",
            {k: prog_rec.get(k) for k in ("index", "size", "load_addr", "sha256_plaintext")})

    program = None
    if component_path.is_file():
        program = component_path.read_bytes()
        prov_ok = bool(prog_rec) and sha(program) == prog_rec.get("sha256_plaintext")
        rep.add("C08", "解密 program 组件可由官方 TOC 明文哈希证明",
                prov_ok, prog_rec.get("sha256_plaintext"), sha(program))
        rep.add("C09", "program 组件长度 0x970000", len(program) == 0x970000, 0x970000, len(program))
    else:
        rep.add("C08", "解密 program 组件存在", False, str(component_path), "missing")
        rep.add("C09", "program 组件长度", False, "0x970000", "prerequisite missing")

    cmp_action = actions["pubkey"]
    if program is not None:
        slot = program[int(cmp_action["offset"], 16): int(cmp_action["offset"], 16) + 64]
        rep.add("C10", "公钥槽现值与官方记录一致", slot.hex() == cmp_action["current_hex"],
                cmp_action["current_hex"], slot.hex())

        blk = cmp_action["current_block"]
        baddr = int(blk["addr"], 16) - int(recipe["link_base"], 16)
        got = sha(program[baddr:baddr + int(blk["len"])])
        rep.add("C11", "公钥 1 KiB 块哈希与官方一致", got == blk["sha256"], blk["sha256"], got)

        desc = struct.unpack_from("<III", program, 0x7A2C3C)
        rep.add("C12", "公钥描述符 {dst,0x40,link} 指向该槽",
                desc == (0x0472DCFE, 0x40, int(cmp_action["link"], 16)),
                "(0x0472DCFE, 0x40, 0x04622BAA)", tuple(hex(x) for x in desc))

        rep.add("C13", "官方槽与项目公钥都是合法 P-256 点",
                on_p256(bytes.fromhex(cmp_action["current_hex"])) and on_p256(bytes.fromhex(pk)),
                "both on P-256", f"official={on_p256(bytes.fromhex(cmp_action['current_hex']))} project={on_p256(bytes.fromhex(pk))}")
    else:
        for cid, title in (("C10", "公钥槽现值"), ("C11", "公钥块哈希"), ("C12", "公钥描述符"), ("C13", "P-256 合法性")):
            rep.add(cid, title, False, "program readable", "prerequisite missing")

    hk = actions["hook"]
    if program is not None:
        hoff = int(hk["offset"], 16)
        old_b = program[hoff:hoff + 4]
        rep.add("C14", "hook 站点原字节与记录一致",
                old_b.hex() == hk["old"] and bl_decode(int(hk["link"], 16), old_b) == 0x0407C8EE,
                f"{hk['old']} = bl 0x0407C8EE",
                f"{old_b.hex()} = bl {bl_decode(int(hk['link'], 16), old_b):#x}")
        enc = bl_encode(int(hk["link"], 16), int(hk["target_link"], 16))
        gx80_ok = all(bl_encode(s, d).hex() == want for s, d, want in GX80_HOOK_ENCODINGS)
        rep.add("C15", "新 BL 编码与记录一致且编码器复现 GX80 记录",
                enc.hex() == hk["new"] and bl_decode(int(hk["link"], 16), enc) == int(hk["target_link"], 16) and gx80_ok,
                f"{hk['new']} = bl {hk['target_link']}", f"{enc.hex()} = bl {bl_decode(int(hk['link'], 16), enc):#x}")
        off = int(hk["target_link"], 16) - (int(hk["link"], 16) + 4)
        rep.add("C16", "hook 目标在 Thumb BL ±16 MiB 内", abs(off) < (1 << 24) and off % 2 == 0,
                "|off| < 16 MiB, even", f"off={off:#x}")
    else:
        for cid, title in (("C14", "hook 原字节"), ("C15", "hook 新编码"), ("C16", "hook 可达性")):
            rep.add(cid, title, False, "program readable", "prerequisite missing")

    st = actions["stub"]
    if program is not None:
        soff = int(st["offset"], 16)
        rep.add("C17", "stub 槽 288 B 是 FF 空洞", set(program[soff:soff + int(st["size"])]) == {0xFF},
                "288 x FF", f"{len(set(program[soff:soff + int(st['size'])]))} distinct byte(s)")
        rep.add("C18", "槽 256 B 块哈希与 GX80 blocks.ldr.official 逐位相同",
                sha(program[soff:soff + 256]) == st["cross_check_block_sha256"],
                st["cross_check_block_sha256"], sha(program[soff:soff + 256]))
    else:
        rep.add("C17", "stub 槽 FF", False, "program readable", "prerequisite missing")
        rep.add("C18", "stub 块哈希", False, "program readable", "prerequisite missing")

    stub = stub_path.read_bytes() if stub_path.is_file() else None
    if stub is not None:
        rep.add("C19", "stub 文件大小与哈希与 recipe 一致",
                len(stub) == int(st["size"]) and sha(stub) == st["sha256"],
                f"{st['size']} B / {st['sha256']}", f"{len(stub)} B / {sha(stub)}")
        pool = {0x88: 0x0407C8EF, 0x8C: int(fw["loader_status"]["addr"], 16),
                0x90: int(fw["loader_status"]["payload_addr"], 16), 0x94: 0x444C5847}
        pool_ok = all(u32(stub, o) == v for o, v in pool.items())
        rep.add("C20", "stub 内容：GXLD/路径/池常量与 recipe 一致",
                stub.count(GXLD) == 1 and stub.count(b"a:\\GX9LDR.BIN") == 1 and pool_ok,
                "GXLD x1, path x1, pool {0x0407C8EF, status, payload, 0x444C5847}",
                f"GXLD={stub.count(GXLD)} path={stub.count(b'a:\\\\GX9LDR.BIN')} pool_ok={pool_ok}")
        rep.add("C21", "stub 尾部布局：+0x98..FF 为 FF，+0x100..0x11F 为 0",
                set(stub[0x98:0x100]) == {0xFF} and set(stub[0x100:0x120]) == {0},
                "FF then 32 zero bytes",
                f"98-FF={len(set(stub[0x98:0x100]))} distinct, 100-11F={len(set(stub[0x100:0x120]))} distinct")
    else:
        for cid, title in (("C19", "stub 文件"), ("C20", "stub 内容"), ("C21", "stub 布局")):
            rep.add(cid, title, False, str(stub_path), "missing")

    vr = actions["version"]
    if program is not None:
        voff = int(vr["offset"], 16)
        rep.add("C22", "版本字匹配 0x0151", u16(program, voff) == int(vr["word"], 16) == int(fw["version_word"], 16),
                f"{vr['word']}", f"{u16(program, voff):#06x}")
        vb = vr["block"]
        vbase = int(vb["addr"], 16) - int(recipe["link_base"], 16)
        got = sha(program[vbase:vbase + int(vb["len"])])
        rep.add("C23", "版本 1 KiB 块哈希一致", got == vb["sha256"], vb["sha256"], got)
    else:
        rep.add("C22", "版本字", False, "program readable", "prerequisite missing")
        rep.add("C23", "版本块哈希", False, "program readable", "prerequisite missing")

    if fw_bytes is not None:
        bumps = {int(b["offset"], 16): (int(b["old"], 16), int(b["new"], 16)) for b in fw["header_bump"]}
        bump_ok = (
            bumps == {0x1C: (0x51, 0x52), 0x2BC: (0x51, 0x52)}
            and fw_bytes[0x1C] == 0x51 and fw_bytes[0x2BC] == 0x51
        )
        rep.add("C24", "外层头版本字节 0x51 且 bump 记录 +1", bump_ok,
                "0x1C/0x2BC: 0x51 -> 0x52",
                f"0x1C={fw_bytes[0x1C]:#04x} 0x2BC={fw_bytes[0x2BC]:#04x} bumps={bumps}")
        rep.add("C25", "fwid：UPD 型号 MC282",
                fw_bytes[:4] == UPD_MAGIC and fw_bytes[0x0C:0x11] == model_code.encode(),
                f"UPD\\0 + {model_code}", f"{fw_bytes[:4]!r} + {fw_bytes[0x0C:0x11]!r}")
    else:
        rep.add("C24", "外层头版本 bump", False, "official file readable", "prerequisite missing")
        rep.add("C25", "fwid 型号", False, "official file readable", "prerequisite missing")

    ident = actions["fwid"]["identity"]
    id_off = int(ident["offset"], 16)
    ident_expect = str(ident["manufacturer"]).encode().ljust(32, b"\x00") + str(ident["model"]).encode().ljust(16, b"\x00")
    if program is not None:
        got_ident = program[id_off:id_off + 48]
        rep.add("C26", "机型串 Panasonic / DC-GX9 位于 program 0x9C000",
                got_ident == ident_expect, ident_expect, got_ident)
    else:
        rep.add("C26", "机型串", False, "program readable", "prerequisite missing")

    eep = eep_fix_path.read_bytes() if eep_fix_path.is_file() else None
    eep_rec = next((s for s in toc.get("sections", []) if s.get("index") == 14 and s.get("name") == "eep_fix"), {})
    if eep is not None:
        eep_ok = (len(eep) == 0x20000 and sha(eep) == eep_rec.get("sha256_plaintext")
                  and eep[0x1C000:0x1C000 + 48] == ident_expect)
        rep.add("C27", "eep_fix 0x1C000 是同一识别块（区分 0x1C000/0x9C000）", eep_ok,
                f"sha={eep_rec.get('sha256_plaintext')} + same 48 B",
                f"{len(eep)} B / {sha(eep)} / ident={eep[0x1C000:0x1C030]!r}")
    else:
        rep.add("C27", "eep_fix 识别块", False, str(eep_fix_path), "missing")

    pl = actions["payload"]
    if stub is not None:
        addw = stub[0x4E:0x52]
        blx = stub[0x54:0x56]
        rep.add("C28", "stub 以 add.w r1,r6,#9 / blx r1 进入 payload+8",
                addw.hex() == "06f10901" and blx.hex() == "8847",
                "06f10901 + 8847", f"{addw.hex()} + {blx.hex()}")
    else:
        rep.add("C28", "payload 入口约定", False, "stub readable", "missing")

    probe = root / "port" / "gx9" / "probe_payload" / "out" / "probe_payload.bin"
    if probe.is_file():
        pb = probe.read_bytes()
        rep.add("C29", "payload ABI 向量：GXLD@0 / size@+4 / +8 是代码",
                pb[:4] == GXLD and u32(pb, 4) == len(pb) and pb[8:12] not in (b"\x00\x00\x00\x00", b"\xff\xff\xff\xff"),
                "GXLD + size word + code at +8",
                f"{pb[:4]!r} size={u32(pb, 4)} len={len(pb)} +8={pb[8:12].hex()}")
    else:
        rep.add("C29", "payload ABI 向量", False, str(probe), "missing")

    elf = root / "port" / "gx9" / "probe_payload" / "out" / "probe_payload.elf"
    entry = elf32_arm_entry(elf) if elf.is_file() else None
    want_entry = int(pl["base"], 16) + int(pl["entry_offset"]) + int(pl["thumb_bit"])
    rep.add("C30", "payload 入口 = base + 8（Thumb +1）", entry == want_entry,
            f"{want_entry:#x}", f"{entry:#x}" if entry is not None else "no ELF")

    # ---------------- assemble the patched component ---------------------------------
    patched = None
    if program is not None:
        buf = bytearray(program)
        patches = [
            (int(cmp_action["offset"], 16), bytes.fromhex(pk), "pubkey"),
            (int(hk["offset"], 16), bytes.fromhex(hk["new"]), "hook"),
            (int(st["offset"], 16), stub if stub is not None else b"", "stub"),
        ]
        in_bounds = True
        for off, blob, name in patches:
            if off < 0 or off + len(blob) > len(buf):
                in_bounds = False
                problems.append(f"{name} patch outside component at {off:#x}+{len(blob)}")
        ranges = sorted((off, off + len(blob)) for off, blob, _ in patches)
        disjoint = all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:]))
        blocks_ok = True
        block_detail = []
        link_base = int(recipe["link_base"], 16)
        for bname in ("key", "hook", "ldr", "version"):
            b = fw["blocks"][bname]
            b_off = int(b["addr"], 16) - link_base
            need_align = 0x400 if int(b["len"]) == 1024 else 0x100
            ok_here = 0 <= b_off and b_off + int(b["len"]) <= len(program) and b_off % need_align == 0
            blocks_ok &= ok_here
            block_detail.append(f"{bname}={b['addr']}->{b_off:#x}{'' if ok_here else ' BAD'}")
        rep.add("C32", "三个补丁在组件内且不重叠；四个块地址与 link_base 自洽",
                in_bounds and disjoint and blocks_ok,
                "in bounds, disjoint, blocks aligned", f"ranges={[(hex(a), hex(b)) for a, b in ranges]}; " + ", ".join(block_detail))
        if in_bounds and stub is not None:
            for off, blob, name in patches:
                buf[off:off + len(blob)] = blob
            patched = bytes(buf)
            rep.add("C31", "组装后组件哈希/大小与 recipe 一致",
                    sha(patched) == pkg["sha256"] and len(patched) == int(pkg["size"]),
                    f"{pkg['sha256']} / {pkg['size']}", f"{sha(patched)} / {len(patched)}")
            rep.add("C33", "中间产物不是 UPD 容器（不可刷）", patched[:4] != UPD_MAGIC,
                    "not UPD\\0", repr(patched[:4]))
        else:
            rep.add("C31", "组装后组件哈希", False, "patch inputs valid", "prerequisite missing")
            rep.add("C33", "中间产物不是 UPD 容器", False, "patch inputs valid", "prerequisite missing")
    else:
        for cid, title in (("C31", "组装后组件哈希"), ("C32", "补丁边界"), ("C33", "非 UPD 容器")):
            rep.add(cid, title, False, "program readable", "prerequisite missing")

    key_ok, key_detail = project_key_check(root, recipe)
    rep.add("C34", "项目私钥文件能导出 recipe 中的公钥", key_ok, "derived == recipe", key_detail)

    rep.add("C35", "recipe 明确标注 package 未签名/不可刷",
            pkg.get("signed") is False and pkg.get("flashable") is False and "NOT a UPD" in str(pkg.get("artifact_kind", "")),
            "signed=false, flashable=false, artifact_kind says NOT a UPD",
            f"signed={pkg.get('signed')} flashable={pkg.get('flashable')} kind={pkg.get('artifact_kind')!r}")

    # ---------------- unverified inventory -------------------------------------------
    for a in actions_list:
        if a.get("verified") is False:
            rep.add_unverified(f"action:{a['kind']}", f"recipe action {a['kind']}",
                               a.get("verified_note") or "该 action 在 recipe 中标记 verified:false", a.get("evidence", ""))
        if a.get("bump_verified") is False:
            rep.add_unverified("action:version.bump", "header bump 约定",
                               "旧字节 0x51 是 [O]，+1 到 0x52 是从 GX80 安装器推导，未在 GX9 上验证",
                               a.get("evidence", ""))
    for k, v in fe.items():
        if v.get("verified") is False:
            rep.add_unverified(f"field:{k}", k, "该字段在 recipe 中标记 verified:false", v.get("evidence", ""))
    if pl.get("artifact") is None:
        rep.add_unverified("payload:artifact", "真正的 NOVA payload 文件",
                           "没有可安装的 payload；只有 probe (2100 B) 证明 ABI",
                           pl.get("evidence", ""))
    rep.add_unverified("signing", "UPD ECDSA 签名",
                       "本脚本故意不签名；UPD 被签消息格式仍未复现（reports/gx9-target-fields.md U4）",
                       "reports/gx9-target-fields.md section 2.5 / U4")
    rep.add_unverified("engine-mc282", "安装器重建 MC282 容器",
                       "repo/installer/gx80inst/rebuild.py 的 records() 硬编码 MODEL=MC262 和 GX80 AES-5 key；GX9 是 5 轮 AES-128-CBC + 每节 slot（reports/upd-format.md）",
                       "repo/installer/gx80inst/rebuild.py:20")
    rep.add_unverified("recovery", "变砖恢复方案",
                       "GX9 没有公开/验证过的恢复路径；官方 UPD 重刷仍受签名与 service 通道限制",
                       "reports/FINAL-REPORT.md section 4C")

    # ---------------- print and decide ------------------------------------------------
    print_deck(rep, patched, pkg, fw, stub, official)
    if rep.failed:
        print("\n硬校验失败，未写出任何产物（exit 2）。")
        return 2

    if check_only:
        print("\n--check-only：校验通过，按请求未写产物。")
        return 0

    write_artifacts(rep, patched, program, pkg, fw, stub, official, recipe, recipe_path, out_dir, force)
    return 0


# --------------------------------------------------------------------------------------
# reporting

def print_deck(rep: Report, patched, pkg, fw, stub, official) -> None:
    print("=" * 78)
    print("NOVA-GX9  package_gx9.py  —  组装 + 校验（不刷机，不签名）")
    print("=" * 78)
    for c in sorted(rep.checks, key=lambda c: int(c.cid[1:])):
        tag = "PASS" if c.ok else "FAIL"
        print(f"[{tag}] {c.cid:>4}  {c.title}")
        if not c.ok:
            print(f"        期望: {c.expected}")
            print(f"        实际: {c.actual}")
    hard = rep.hard
    passed = sum(1 for c in hard if c.ok)
    print("-" * 78)
    print(f"硬校验：{passed}/{len(hard)} 项通过" + ("" if passed == len(hard) else f"，{len(hard)-passed} 项失败"))
    if rep.unverified:
        print(f"未验证项：{len(rep.unverified)} 条")
        for u in rep.unverified:
            print(f"  - {u['id']}: {u['title']} — {u['reason']}")
    print("-" * 78)
    print(f"官方包 : {official}  ({fw['official_package']['size']} B, {fw['official_package']['sha256'][:16]}...)")
    if stub is not None:
        print(f"stub   : {len(stub)} B, sha256 {sha(stub)}")
    if patched is not None:
        print(f"组装后 : {len(patched)} B, sha256 {sha(patched)}  [中间产物，非 UPD，未签名]")
    print("=" * 78)


# --------------------------------------------------------------------------------------
# artefacts

README = """NOVA-GX9 package intermediate -- NOT FLASHABLE
=================================================

This directory is the output of port/gx9/package_gx9.py. It is an assembly +
verification artefact, not an installer package.

It deliberately contains:
  * NO UPD container             (the official container stays in fw/GX9__V15.bin)
  * NO ECDSA signature           (the signed-message format is still unknown, U4)
  * NO CRC32 / directory update  (belongs to a future container rebuild)
  * NO camera- or card-write code

What is here:
  * 03_program.loader6.patched.bin -- decrypted program component with the
    project trust key, the card-boot hook and the reassembled 288 B loader stub.
    The camera cannot consume this file directly.
  * loader_gx9.json -- the same hook + stub expressed in the installer's
    existing loader_json vocabulary (blob_addr 0x3E9F000, hook 0x0407D030,
    link_base 0x3E80000). The stock installer still refuses a GX9 build because
    gx80inst.rebuild.records() hardcodes MODEL=MC262 and the GX80 AES-5 key.
  * manifest.json -- every check result, hashes, patch list, unverified items.
  * patches.tsv -- human-readable patch table.
  * CHECKSUMS.txt -- sha256 of the files in this directory.

Do not copy these files to a camera or an SD card expecting an install.
Read reports/installer-package.md first: it lists exactly what is still missing
(signing format, MC282 container rebuild, real NOVA payload, recovery path).
"""

NEXT_STEPS = [
    "复现 UPD 的 ECDSA 被签消息格式（U4）；没有它，任何改包都过不了验签。",
    "给安装器加 MC282/GX9 支持：records() 的 MODEL 硬编码 + GX9 的 5 轮 AES-128-CBC/slot 重新加密 + 目录明文 SHA-256 + 0x40 CRC32。",
    "把 hook 置信度从 0.9 抬到 0.99：模拟器在 0x0407D030 下断点，确认时机与参数。",
    "真机只读确认 U1（0x4622800 块运行期字节）、U2（0x3E9F100 可写/未被占用）、U3（area 0x20 / word 0xE000）。",
    "构建真正的 NOVA payload（当前 19 个映射 + 992 处字面量未解决），按 0xA13000 / GXLD / 入口 +8 链接。",
    "设计并演练恢复路径；GX9 目前没有公开的变砖恢复方案。",
]


def write_artifacts(rep: Report, patched: bytes, program: bytes, pkg: dict, fw: dict, stub: bytes,
                    official: Path, recipe: dict, recipe_path: Path,
                    out_dir: Path, force: bool) -> None:
    parent = out_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / (out_dir.name + f".tmp{os.getpid()}")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()

    try:
        (tmp / "03_program.loader6.patched.bin").write_bytes(patched)

        by_kind = {a["kind"]: a for a in pkg["recipe"]}
        stub_a, hook_a = by_kind["stub"], by_kind["hook"]
        loader_json = {
            "_comment": "GX9 equivalent of repo/installer/project/loader/loader_v6_final.json. blob_addr 0x3E9F000 -> program+0x1F000; hook 0x0407D030 -> program+0x1FD030; link_base 0x3E80000. Addresses are decimal, as in the existing loader JSON.",
            "blob_addr": int(stub_a["link"], 16),
            "blob": stub.hex(),
            "hooks": [{
                "addr": int(hook_a["link"], 16),
                "old": hook_a["old"],
                "new": hook_a["new"],
            }],
            "load_addr": int(recipe["firmware"][0]["loader_status"]["payload_addr"], 16),
            "max_len": int(recipe["firmware"][0]["loader_status"]["max_len"], 16),
        }
        (tmp / "loader_gx9.json").write_text(json.dumps(loader_json, indent=1) + "\n", encoding="utf-8")

        patches_tsv = [
            "kind\tmode\toffset\tlink\tsize\tbefore\tafter\taction_verified",
        ]
        for a in pkg["recipe"]:
            k = a["kind"]
            if k == "pubkey":
                row = ("write", a["offset"], a["link"], "64",
                       a["current_hex"][:24] + "..." + a["current_hex"][-8:],
                       recipe["project_key"]["public_key_le"][:24] + "..." + recipe["project_key"]["public_key_le"][-8:])
            elif k == "hook":
                row = ("write", a["offset"], a["link"], "4", a["old"], a["new"])
            elif k == "stub":
                row = ("write", a["offset"], a["link"], str(a["size"]),
                       "sha256:" + sha(b"\xff" * int(a["size"])), "sha256:" + a["sha256"])
            elif k == "version":
                row = ("assert", a["offset"], a["link"], "2", a["word"], a["word"])
            elif k == "fwid":
                row = ("assert", a["offset"], "-", "5", a["model_code"], a["model_code"])
            elif k == "payload":
                row = ("abi", "-", "-", "-", "GXLD@+0, size@+4, entry@+8", "no artifact")
            else:
                continue
            patches_tsv.append("\t".join([k, *row, str(a["verified"])]))
        (tmp / "patches.tsv").write_text("\n".join(patches_tsv) + "\n", encoding="utf-8")

        try:
            official_disp = str(official.relative_to(out_dir.parent.parent))
        except ValueError:
            official_disp = str(official)

        manifest = {
            "format": 1,
            "tool": "nova-gx9/port/gx9/package_gx9.py",
            "note": "INTERMEDIATE ARTEFACT. NOT A FLASHABLE FIRMWARE. NOT SIGNED. NO UPD CONTAINER.",
            "flashable": False,
            "signed": False,
            "signature_reason": "UPD signed-message format not reproduced (reports/gx9-target-fields.md U4); this tool never signs.",
            "recipe": str(recipe_path),
            "recipe_sha256": sha_file(recipe_path),
            "package": "loader6",
            "firmware": {
                "id": fw["id"], "label": fw["label"], "model": fw["model"],
                "version_word": fw["version_word"], "version_word_addr": recipe["version_word_addr"],
                "link_base": recipe["link_base"],
            },
            "source": {
                "official_upd": {"path": official_disp, "size": fw["official_package"]["size"],
                                 "sha256": fw["official_package"]["sha256"]},
                "program_component": {"path": "out/gx9_dec/03_program.bin",
                                      "size": len(program), "sha256": sha(program)},
                "loader_stub": {"path": "out/loader_gx9.bin", "size": len(stub), "sha256": sha(stub)},
            },
            "result_component": {
                "path": "03_program.loader6.patched.bin",
                "size": len(patched),
                "sha256": sha(patched),
                "is_upd": patched[:4] == UPD_MAGIC,
                "signed": False,
            },
            "checks": [{
                "id": c.cid, "title": c.title, "ok": c.ok, "hard": c.hard,
                "expected": c.expected, "actual": c.actual, "evidence": c.evidence,
            } for c in rep.checks],
            "summary": {
                "hard_total": len(rep.hard),
                "hard_passed": sum(1 for c in rep.hard if c.ok),
                "unverified": len(rep.unverified),
            },
            "unverified": rep.unverified,
            "next_steps": NEXT_STEPS,
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (tmp / "README-NOT-FLASHABLE.txt").write_text(README, encoding="utf-8")

        lines = []
        for p in sorted(tmp.iterdir()):
            if p.name == "CHECKSUMS.txt":
                continue
            lines.append(f"{sha_file(p)}  {p.name}")
        (tmp / "CHECKSUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

        if out_dir.exists():
            if not force:
                raise SystemExit(f"输出目录已存在：{out_dir}（用 --force 覆盖）")
            shutil.rmtree(out_dir)
        os.replace(tmp, out_dir)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    print(f"\n产物已写入 {out_dir}（中间产物，不可刷）：")
    for p in sorted(out_dir.iterdir()):
        print(f"  {p.name:<34} {p.stat().st_size:>10} B  {sha_file(p)[:32]}...")


# --------------------------------------------------------------------------------------
# CLI

def main(argv=None) -> int:
    # Windows consoles often default to a legacy code page; emit UTF-8 so the report is readable.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="NOVA-GX9 package assembler/validator (never flashes, never signs)")
    ap.add_argument("--root", help="project root (default: two levels above this script)")
    ap.add_argument("--recipe", help="target recipe (default: <root>/port/gx9/targets_gx9.json)")
    ap.add_argument("--out", help="output directory (default: <root>/out/pkg)")
    ap.add_argument("--check-only", action="store_true", help="validate and print, write nothing")
    ap.add_argument("--force", action="store_true", help="replace an existing output directory")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[2]
    recipe_path = Path(args.recipe).resolve() if args.recipe else root / "port" / "gx9" / "targets_gx9.json"
    out_dir = Path(args.out).resolve() if args.out else root / "out" / "pkg"

    if not recipe_path.is_file():
        print(f"recipe 不存在：{recipe_path}")
        return 2
    try:
        return run(root, recipe_path, out_dir, args.check_only, args.force)
    except SystemExit as e:
        print(str(e))
        return 2
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        print(f"\n内部错误：{type(e).__name__}: {e}")
        return 3


if __name__ == "__main__":
    sys.exit(main())
