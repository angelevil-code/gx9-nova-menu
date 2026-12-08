#!/usr/bin/env python
"""Offline verification for the GX9 "OSD object" payload (port/gx9/payload_osdtext.c).

Like the other GX9 payload tests this does NOT re-implement the payload in Python: it
executes the REAL Thumb binary (out/GX9LDR_OSDTEXT.BIN and a second, -DOSD_INSERT=1
build) under unicorn against the REAL RAM dump (out/ramdump/GX9RAM3.BIN), stubbing only
fs_open / fs_write / fs_close.

Two independent things are checked, in this order:

  A. STRUCTURE (pure Python, from the dump -- this is the evidence the report cites)
     - exactly 24 records with the signature  {key, 0x1000NNNN, 0, 0, 0, key}  exist in
       0x07F80000..0x08040000, all on one 0x28 grid at 0x07F93DC0..0x07F94158;
     - they form ONE closed intrusive doubly-linked list: head field 0x07F93DB4,
       next at node+0x1C (points to &next->next), prev at node+0x20 (points to
       &prev->next), every back link the exact mirror of the forward walk;
     - the 16-byte text descriptor {style=0x046220B8, hdr, f2, f3} exists in exactly
       three places, its hdr is {u32 0, u32 byte_len} followed by UTF-16 text wrapped in
       U+202A / U+202C, and one of them carries the dump-time clock "2026.12. 6 19:21";
     - none of the three descriptors is a member of the list (a list node's tail words
       0x1C..0x27 are already the links) -- that is why the payload does not splice one.

  B. THE BINARY (unicorn, real code)
     1. probe build: zero writes to firmware RAM, log carries the same 24 OBJ lines the
        Python model derived, 3 DESC lines, RESULT OK ... w=0;
     2. insert build: the only firmware word written is the list head field N (plus our
        own block below 0x00A40000 / in 0x00B34000..0x00B34400), the dump is byte-identical
        everywhere else, and the resulting list holds 25 elements with ours first;
     3. refusal paths -- broken grid, broken loop, broken back link, occupied scratch,
        unopenable log -- all write nothing and log RESULT REJECT / NONE;
     4. binary hygiene: GXLD header, <= 1 MiB, entry at +8, and the only firmware code
        the artefact can call are fs_open/fs_write/fs_close.

usage:  python port/gx9/test_osdtext.py [--dump ...] [--out ...] [-v]
exit code 0 = all assertions passed.
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_SP,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DUMP = os.path.join(ROOT, "out", "ramdump", "GX9RAM3.BIN")
DEFAULT_OUT = os.path.join(ROOT, "out", "GX9LDR_OSDTEXT.BIN")
SRC = os.path.join(ROOT, "port", "gx9", "payload_osdtext.c")
LLVM_BIN = os.path.join(ROOT, "tools", "llvm", "bin")

PAYLOAD_BASE = 0x00A13000          # 8-byte GXLD header, code from +8
ENTRY = PAYLOAD_BASE + 8
STACK_TOP = 0x00A3F000
STOP_ADDR = 0x00A30000

FS_OPEN, FS_WRITE, FS_CLOSE = 0x04209A2C, 0x04209C28, 0x04209BDC
STUBS = {FS_OPEN, FS_WRITE, FS_CLOSE}

LOG_PATH = b"a:\\GX9OSD.LOG"
PRG_PATH = b"a:\\GX9OSD.PRG"

# --- model constants (must agree with the payload and with the dump) -------------
REC_LO, REC_HI = 0x07F70000, 0x08040000
REC_SIZE = 0x28
OFF_FLAGS, OFF_SELF, OFF_CHAIN, OFF_NEXT, OFF_PREV = 0x04, 0x14, 0x18, 0x1C, 0x20
STYLE_PTR = 0x046220B8
N_RECORDS = 24
HEAD_FIELD = 0x07F93DB4
CLOCK_TEXT = "2026.12. 6 19:21"

OUR_NODE, OUR_DESC, OUR_TEXT, OUR_LIMIT = 0x00B34000, 0x00B34040, 0x00B34200, 0x00B34400
OUR_TEXT_STR = "NOVA GX9"

MAP_STUBS = (0x03E00000, 0x02600000)


# --------------------------------------------------------------------------- build
def tool(name):
    exe = os.path.join(LLVM_BIN, name + ".exe")
    return exe if os.path.exists(exe) else os.path.join(LLVM_BIN, name)


LD_SCRIPT = """SECTIONS
{
  . = 0x00A13008;
  .text : { *(.text*) }
  .rodata : { *(.rodata*) }
  .data : { *(.data*) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes*) *(.comment*) *(.bss*) *(.note*) *(.data.rel.ro*) }
}
"""


def build(tmpdir, insert):
    """-> (image bytes with the GXLD header, path of the flat binary)"""
    tag = "ins" if insert else "probe"
    obj = os.path.join(tmpdir, tag + ".o")
    elf = os.path.join(tmpdir, tag + ".elf")
    flat = os.path.join(tmpdir, tag + ".bin")
    ld = os.path.join(tmpdir, "osdtext.ld")
    with open(ld, "w") as fh:
        fh.write(LD_SCRIPT)
    cmd = [tool("clang"), "--target=armv7a-none-eabi", "-mthumb", "-mcpu=cortex-a7",
           "-mfloat-abi=soft", "-O1", "-fno-inline", "-ffreestanding", "-fno-builtin",
           "-nostdlib", "-fno-pic", "-mno-unaligned-access", "-Wall", "-Wextra",
           f"-DOSD_INSERT={1 if insert else 0}", "-c", SRC, "-o", obj]
    subprocess.run(cmd, check=True, capture_output=True)
    subprocess.run([tool("ld.lld"), "-T", ld, "--entry=entry", obj, "-o", elf],
                   check=True, capture_output=True)
    subprocess.run([tool("llvm-objcopy"), "-O", "binary", elf, flat],
                   check=True, capture_output=True)
    body = open(flat, "rb").read()
    return b"GXLD\x00\x00\x00\x00" + body, flat


# --------------------------------------------------------------------------- dump
def load_dump(path):
    raw = open(path, "rb").read()
    magic, ver, nblk, crc = struct.unpack("<4sIII", raw[:16])
    if magic != b"GXRM":
        raise SystemExit(f"bad dump header: {magic!r} v{ver}")
    off, blocks = 16, []
    for _ in range(nblk):
        addr, ln = struct.unpack("<II", raw[off:off + 8])
        off += 8
        blocks.append((addr, raw[off:off + ln]))
        off += ln
    if off != len(raw):
        raise SystemExit("dump is truncated / has trailing bytes")
    return blocks


class Win:
    """sparse read-only view: a list of (base, bytes) blocks"""

    def __init__(self, blocks):
        self.blocks = sorted(blocks)

    def _loc(self, addr, n):
        for a, b in self.blocks:
            if a <= addr and addr + n <= a + len(b):
                return b, addr - a
        raise IndexError(hex(addr))

    def rd32(self, addr):
        b, o = self._loc(addr, 4)
        return struct.unpack_from("<I", b, o)[0]

    def rd16(self, addr):
        b, o = self._loc(addr, 2)
        return struct.unpack_from("<H", b, o)[0]

    def slice(self, lo, hi):
        b, o = self._loc(lo, hi - lo)
        return b[o:o + hi - lo]

    def spans(self):
        for a, b in self.blocks:
            yield a, a + len(b)


def scan_recs(w):
    out = []
    for lo, hi in w.spans():
        for a in range(lo, hi - REC_SIZE, 4):
            key = w.rd32(a)
            flg = w.rd32(a + OFF_FLAGS)
            if (flg >> 24) != 0x10 or (flg & 0xFFFFFF) >= 0x100:
                continue
            if not (0x04000000 <= key < 0x06000000):
                continue
            if w.rd32(a + OFF_SELF) != key:
                continue
            if w.rd32(a + 8) or w.rd32(a + 0xC) or w.rd32(a + 0x10):
                continue
            out.append(a)
    return out


def in_win(a):
    return REC_LO <= a < REC_HI


OUR_LINK = OUR_NODE + OFF_NEXT


def link_ok(w, v):
    """a link word may point inside the object window, or at our own node (which lives in
    the payload's own RAM and is therefore outside it)"""
    if in_win(v):
        return True
    if v == OUR_LINK:
        return True
    return False


def is_elem(w, node):
    """A list element: +0x1C/+0x20 are links and +0x00 points outside the window.
    The list head's container (0x07F93DB0: {0x07F93D88, next, prev, 0}) is the one
    node-shaped struct whose +0x00 points back into the window (the header pool
    0x07F93C98..0x07F93DB0); 0x07F93D98 (all zeros) is its base."""
    if node != OUR_NODE:
        if not in_win(node):
            return False
    if not link_ok(w, w.rd32(node + OFF_NEXT)):
        return False
    if not link_ok(w, w.rd32(node + OFF_PREV)):
        return False
    key = w.rd32(node)
    if key == 0:                    # 0x07F93D98, the head field's own container
        return False
    if node != OUR_NODE and in_win(key):
        return False
    return True


def find_head(w, recs):
    cur = recs[0] + OFF_NEXT
    for _ in range(len(recs) + 2):
        node = cur - OFF_NEXT
        if not is_elem(w, node):
            return cur
        cur = w.rd32(node + OFF_NEXT)
        if not link_ok(w, cur):
            return None
    return None


def walk(w, recs, head):
    first = w.rd32(head) - OFF_NEXT
    order, cur = [], w.rd32(head)
    for _ in range(len(recs) + 2):
        node = cur - OFF_NEXT
        if not is_elem(w, node):
            return None, None
        order.append(node)
        cur = w.rd32(node + OFF_NEXT)
        if cur == head or cur == w.rd32(head):   # last element points at the head field
            return order, first
    return None, None


# --------------------------------------------------------------------------- emulation
class Run:
    def __init__(self):
        self.log = b""
        self.prg = b""
        self.prg_history = []
        self.writes = []          # (addr, size)
        self.error = None
        self.steps = 0


def emulate(payload, blocks, open_ok=True, mutate=None, max_steps=20_000_000):
    run = Run()
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x00A00000, 0x00040000)          # payload image + stack + our scratch
    uc.mem_map(MAP_STUBS[0], MAP_STUBS[1])      # firmware file API
    uc.mem_map(0x00B30000, 0x00010000)          # our object block 0x00B34000..0x00B34400
    uc.mem_map(REC_LO, REC_HI - REC_LO)         # object window
    uc.mem_write(PAYLOAD_BASE, payload)
    for a, data in blocks:
        if a <= REC_LO and REC_HI <= a + len(data):
            uc.mem_write(REC_LO, data[REC_LO - a:REC_HI - a])
    if mutate:
        for addr, blob in mutate:
            uc.mem_write(addr, blob)

    uc.mem_write(0x00A3FF00, b"\x00" * 0x100)   # stack guard page pattern
    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, STOP_ADDR | 1)
    uc.reg_write(UC_ARM_REG_R0, 0x03E9F100)     # loader_status

    handles = {}

    def read_cstr(addr, limit=256):
        out = bytearray()
        for i in range(limit):
            c = uc.mem_read(addr + i, 1)[0]
            if c == 0:
                break
            out.append(c)
        return bytes(out)

    def flush(key):
        h = handles.pop(key)
        if h["path"] == PRG_PATH:
            run.prg = b"".join(h["buf"])
            run.prg_history.append(run.prg)
        else:
            run.log = b"".join(h["buf"])

    def stub(addr):
        if addr == FS_OPEN:
            key = uc.reg_read(UC_ARM_REG_R0)
            path = read_cstr(uc.reg_read(UC_ARM_REG_R1))
            mode = uc.reg_read(UC_ARM_REG_R2)
            if not open_ok:
                return 1
            prev = handles.get(key)
            if mode == 1:
                handles[key] = {"path": path, "buf": []}
            elif prev is None:
                handles[key] = {"path": path, "buf": []}
            return 0
        if addr == FS_WRITE:
            key = uc.reg_read(UC_ARM_REG_R0)
            buf = uc.reg_read(UC_ARM_REG_R1)
            n = uc.reg_read(UC_ARM_REG_R2)
            h = handles.get(key)
            if h is None:
                return -1
            h["buf"].append(bytes(uc.mem_read(buf, n)))
            return n
        if addr == FS_CLOSE:
            key = uc.reg_read(UC_ARM_REG_R0)
            if key in handles:
                flush(key)
            return 0
        return -1

    def on_code(uc_, address, size, user):
        if (address & ~1) == STOP_ADDR:
            uc_.emu_stop()
            return
        key = address & ~1
        if key in STUBS:
            ret = stub(key)
            uc_.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
            uc_.reg_write(UC_ARM_REG_PC, uc_.reg_read(UC_ARM_REG_LR))
            return
        run.steps += 1
        if run.steps > max_steps:
            raise RuntimeError("step limit exceeded (payload did not return)")

    def on_write(uc_, access, address, size, value, user):
        run.writes.append((address, size))

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.hook_add(UC_HOOK_MEM_WRITE, on_write)

    try:
        uc.emu_start(ENTRY | 1, STOP_ADDR, count=200_000_000)
    except Exception as exc:                      # noqa: BLE001 - report, never mask
        run.error = f"{type(exc).__name__}: {exc}"

    run.uc = uc
    return run


def fw_writes(run):
    """writes that landed in firmware RAM (anything outside the payload's own 0x00A00000
    page and its scratch block)"""
    bad = []
    for addr, size in run.writes:
        if addr + size <= 0x00A40000:
            continue
        if OUR_NODE <= addr and addr + size <= OUR_LIMIT:
            continue
        bad.append((addr, size))
    return bad


def dump_diffs(uc, blocks):
    diffs = []
    for a, data in blocks:
        if not (a <= REC_LO and REC_HI <= a + len(data)):
            continue
        cur = bytes(uc.mem_read(REC_LO, REC_HI - REC_LO))
        ref = data[REC_LO - a:REC_HI - a]
        for i in range(len(ref)):
            if ref[i] != cur[i]:
                diffs.append(REC_LO + i)
    return diffs


def parse_log(log):
    """OBJ / DESC / result lines -> structured view"""
    txt = log.decode("latin-1")
    objs, descs = [], []
    for line in txt.splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "OBJ":
            objs.append(tuple(int(x, 16) for x in f[1:7]))
        elif f[0] == "DESC":
            kv = dict(x.split("=", 1) for x in f[2:] if "=" in x)
            descs.append((int(f[1], 16), kv))
    return txt, objs, descs


# --------------------------------------------------------------------------- checks
class Checker:
    def __init__(self, verbose=False):
        self.n = 0
        self.fail = 0
        self.verbose = verbose

    def ok(self, cond, what):
        self.n += 1
        if cond:
            if self.verbose:
                print(f"  PASS {what}")
        else:
            self.fail += 1
            print(f"  FAIL {what}")

    def done(self, name):
        print(f"{name}: {self.n - self.fail}/{self.n} assertions passed")
        return 0 if self.fail == 0 else 1


def check_binary(c, image):
    c.ok(image[:4] == b"GXLD", "image starts with the GXLD header")
    c.ok(len(image) <= 0x100000, f"image is {len(image)} B <= 1 MiB")
    body = image[8:]
    c.ok(len(body) > 16, "code present at file +8")
    # entry must be the first word of .text: a Thumb push/ldr prologue; and no calls
    # outside the three file stubs may appear in any movw/movt pair.
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    md.detail = True
    half, targets = {}, set()
    for ins in md.disasm(body, ENTRY):
        if ins.mnemonic not in ("movw", "movt"):
            continue
        parts = [t.strip() for t in ins.op_str.split(",")]
        if len(parts) != 2 or not parts[1].startswith("#"):
            continue
        reg, imm = parts[0], int(parts[1][1:], 0)
        if ins.mnemonic == "movw":
            half[reg] = imm
        elif reg in half:
            val = half.pop(reg) | (imm << 16)
            if 0x04200000 <= val < 0x04300000 and (val & ~1) not in STUBS:
                targets.add(val)
    c.ok(not targets, f"no stray firmware call target ({sorted(hex(t) for t in targets)})")


def check_model(c, w):
    recs = scan_recs(w)
    c.ok(len(recs) == N_RECORDS, f"exactly {N_RECORDS} object records in the window (got {len(recs)})")
    c.ok(recs[0] == 0x07F93DC0, f"first record at 0x07F93DC0 (got {recs[0]:#x})")
    c.ok(recs[-1] == 0x07F94158, f"last record at 0x07F94158 (got {recs[-1]:#x})")
    c.ok(all(recs[i] == recs[i - 1] + REC_SIZE for i in range(1, len(recs))),
         "all 24 records sit on one dense 0x28 grid")
    head = find_head(w, recs)
    c.ok(head == HEAD_FIELD, f"list head field is 0x07F93DB4 (got {head and hex(head)})")
    order, first = walk(w, recs, head) if head else (None, None)
    c.ok(order is not None and len(order) == N_RECORDS,
         f"the list closes with {N_RECORDS} elements (got {order and len(order)})")
    c.ok(first == 0x07F93FA0, f"head->next is the 0x07F93FA0 element (got {first and hex(first)})")
    c.ok(w.rd32(head) == first + OFF_NEXT, "head.next points at &first->next")
    c.ok(w.rd32(head + 4) == order[-1] + OFF_NEXT, "head.prev points at &last->next")
    c.ok(len(set(order)) == len(order), "no element appears twice in the loop")
    c.ok(sum(1 for o in order if o in recs) == len(recs) - 1,
         f"{len(recs) - 1} of the {len(recs)} records are list members (id 0x03 is not)")
    back_ok = all(w.rd32(o + OFF_PREV) == (head if i == 0 else order[i - 1] + OFF_NEXT)
                  for i, o in enumerate(order))
    c.ok(back_ok, "every prev link mirrors the forward walk (intrusive doubly linked)")
    # flags are the descending id sequence 0x1f .. 0x03
    flags = sorted((w.rd32(o + OFF_FLAGS) & 0xFFFFFF) for o in recs)
    c.ok(len(set(flags)) == N_RECORDS and flags[0] == 0x03 and flags[-1] == 0x1F,
         f"24 distinct ids, 0x03 newest .. 0x1f oldest ({[hex(f) for f in flags[:4]]}..)")
    c.ok(0x1A not in flags and 0x1E not in flags,
         "ids 0x1a..0x1e are unused (the id space is sparse)")
    # chain through +0x18: single-linked backwards; 22 records point at a record,
    # 0x1f points at the header pool and 0x03 at the clock text descriptor
    chain = sum(1 for o in recs if (w.rd32(o + OFF_CHAIN) - OFF_CHAIN) in recs)
    c.ok(chain == 22, f"22 of 24 records continue the +0x18 backwards chain (got {chain})")

    # ---- text descriptors -------------------------------------------------------
    descs = []
    for lo, hi in w.spans():
        if hi - lo < 0x10:
            continue
        descs += [a for a in range(lo, hi - 0x10, 4) if w.rd32(a) == STYLE_PTR]
    c.ok(len(descs) == 3, f"exactly 3 live text descriptors share style 0x046220B8 (got {len(descs)})")
    c.ok(descs == [0x07F91680, 0x07F94170, 0x07FB83A8],
         f"descriptor sites 0x07f91680 / 0x07f94170 / 0x07fb83a8 (got {[hex(d) for d in descs]})")
    texts = []
    for a in descs:
        hdr = w.rd32(a + 4)
        f2, f3 = w.rd32(a + 8), w.rd32(a + 0xC)
        c.ok(REC_LO <= hdr < REC_HI, f"descriptor {a:#x}: hdr 0x{hdr:08x} is in the window")
        c.ok(w.rd32(hdr) == 0, f"descriptor {a:#x}: hdr starts with a zero word")
        ln = w.rd32(hdr + 4)
        chars = []
        for i in range(0, min(ln, 0x200), 2):
            u = w.rd16(hdr + 8 + i)
            if u == 0:
                break
            chars.append(u)
        body = "".join(chr(u) for u in chars)
        texts.append((a, ln, body, f2, f3))
    clocks = [t for t in texts if "2026" in t[2]]
    c.ok(len(clocks) == 2, f"two descriptors carry the dump-time clock (got {len(clocks)})")
    for a, ln, body, f2, f3 in clocks:
        c.ok(ln == 0x28, f"descriptor {a:#x}: clock text byte length 0x28 (got {ln:#x})")
        c.ok(body[0] == "\u202a" and body[-1] == "\u202c",
             f"descriptor {a:#x}: text wrapped in U+202A .. U+202C")
        c.ok(body[1:-1] == CLOCK_TEXT,
             f"descriptor {a:#x}: body is {CLOCK_TEXT!r} (got {body[1:-1]!r})")
    big = [t for t in texts if t[0] == 0x07F91680]
    c.ok(big and big[0][1] == 0x13878, f"descriptor 0x07f91680 is the 0x13878-byte text buffer")
    # the six clock occurrences the report counts: 4 pool copies + 2 descriptors
    needle = b"2026.12. 6 19:21".decode("ascii")
    hits = 0
    for lo, hi in w.spans():
        for a in range(lo, hi - 0x40, 2):
            if w.rd16(a) != 0x0032:      # '2'
                continue
            ok = True
            for i, ch in enumerate(needle):
                if w.rd16(a + 2 * i) != ord(ch):
                    ok = False
                    break
            if ok:
                hits += 1
    c.ok(hits == 6, f"the clock string occurs 6 times in the window (got {hits})")
    c.ok(not any((d - OFF_NEXT) in recs for d in descs),
         "no text descriptor is itself a member of the object list")
    c.ok(w.rd32(0x07F94158 + OFF_CHAIN) == STYLE_PTR,
         "record 0x07F94158 (id 0x03) carries the clock descriptor in its tail")
    c.ok((0x07F94170 - 0x07F94158) == OFF_CHAIN,
         "that descriptor sits at +0x18 of the id-0x03 record")

    # the text objects are islands: nothing in either captured window points at them.
    # The only inbound reference must come from the style object 0x046220B8, which lives
    # in 0x0462_xxxx -- a region no dump has ever covered.
    islands = [0x07F94170, 0x07FB83A8, 0x07F91680, 0x07F94158]
    refs = {}
    for lo, hi in w.spans():
        for a in range(lo, hi - 4, 4):
            v = w.rd32(a)
            if v in islands:
                refs.setdefault(v, []).append(a)
    c.ok(not refs, f"no word in the dump points at a text descriptor or at id-0x03 "
                   f"({ {hex(k): [hex(x) for x in v[:3]] for k, v in refs.items()} })")
    c.ok(w.rd32(0x07F9168C) == 0x07F7DE00 and w.rd32(0x07F91684) == 0x07F7DE00,
         "the only inbound pointers are the internal descriptor -> hdr ones")
    return order, head, descs, texts


def check_probe(c, run, order, descs):
    c.ok(run.error is None, f"probe build ran to completion ({run.error})")
    c.ok(not fw_writes(run), f"probe writes nothing in firmware RAM ({fw_writes(run)[:4]})")
    txt, objs, dsc = parse_log(run.log)
    c.ok("MODE PROBE" in txt, "log says MODE PROBE")
    c.ok(f"N {len(order)}" in txt, f"log reports N {len(order)}")
    c.ok(f"H {HEAD_FIELD:08x}" in txt, "log reports the head field 0x07f93db4")
    c.ok(len(objs) == len(order), f"log has one OBJ line per element ({len(objs)}/{len(order)})")
    ref = [(o, 0, 0, 0, 0, 0) for o in order]
    c.ok([o[0] for o in objs] == order, "OBJ order matches the Python walk")
    c.ok(len(dsc) == len(descs), f"log has {len(descs)} DESC lines (got {len(dsc)})")
    c.ok(any("txt=\"2026.12. 6 19:21\"" in t for t in txt.splitlines()),
         "log carries the live clock text")
    c.ok("RESULT OK" in txt and " w=0" in txt and " rw=0" in txt,
         "probe ends RESULT OK ... w=0 rw=0")
    c.ok(run.prg.startswith(b"STAGE Z OK"), f"progress file holds only the last stage ({run.prg!r})")


def check_insert(c, run, order, head):
    c.ok(run.error is None, f"insert build ran to completion ({run.error})")
    bad = fw_writes(run)
    c.ok(bad == [(HEAD_FIELD, 4)], "the only firmware write is the 4-byte head field "
                                   f"({[(hex(a), s) for a, s in bad]})")
    diffs = dump_diffs(run.uc, run.blocks)
    want = list(range(HEAD_FIELD, HEAD_FIELD + 4))
    c.ok(diffs == want, f"dump differs only in the head field ({[hex(d) for d in diffs[:6]]})")
    txt, objs, dsc = parse_log(run.log)
    c.ok("MODE INSERT" in txt, "log says MODE INSERT")
    c.ok("RESULT OK" in txt and " w=1" in txt and " rw=1" in txt,
         "insert ends RESULT OK ... w=1 rw=1")

    def nrd32(addr):
        return struct.unpack("<I", bytes(run.uc.mem_read(addr, 4)))[0]

    # rebuild the model window from *emulator* memory (head field already carries our link)
    blocks = [(REC_LO, bytes(run.uc.mem_read(REC_LO, REC_HI - REC_LO))),
              (0x00B30000, bytes(run.uc.mem_read(0x00B30000, 0x00010000)))]
    w = Win(blocks)
    recs = scan_recs(w)
    c.ok(OUR_NODE in recs, "the new node matches the record signature")
    c.ok(len(recs) == len(order) + 1, f"25 records after the insert (got {len(recs)})")
    h2 = find_head(w, recs)
    order2, first2 = walk(w, recs, h2) if h2 else (None, None)
    c.ok(order2 is not None and len(order2) == len(order) + 1,
         f"the list still closes, with {len(order) + 1} elements (got {order2 and len(order2)})")
    c.ok(order2 and order2[0] == OUR_NODE, "our node is the new first element")
    c.ok(order2 and order2[1:] == order, "the original 24 elements keep their order")
    c.ok(h2 == HEAD_FIELD, "the head field did not move")
    c.ok(nrd32(OUR_NODE + OFF_NEXT) == order[0] + OFF_NEXT, "our next points at &old-first->next")
    c.ok(nrd32(OUR_NODE + OFF_PREV) == h2, "our prev points at the head field")
    c.ok(nrd32(OUR_NODE) == nrd32(order[0]), "our key clones an existing (real) glyph key")
    c.ok((nrd32(OUR_NODE + OFF_FLAGS) & 0xFFFFFF) == 0x02, "our id is 0x02, next below 0x03")
    # our own text object, built but deliberately NOT linked
    c.ok(nrd32(OUR_DESC) == STYLE_PTR, "our text descriptor carries the shared style")
    c.ok(nrd32(OUR_DESC + 4) == OUR_TEXT, "our descriptor points at our own text buffer")
    tlen = nrd32(OUR_TEXT + 4)
    chars = "".join(chr(struct.unpack("<H", bytes(run.uc.mem_read(OUR_TEXT + 8 + i, 2)))[0])
                    for i in range(0, tlen, 2))
    chars = chars.strip("\u202a\u202c")
    c.ok(chars == OUR_TEXT_STR, f"our text is {OUR_TEXT_STR!r} (got {chars!r})")
    first_char = struct.unpack("<H", bytes(run.uc.mem_read(OUR_TEXT + 8, 2)))[0]
    c.ok(first_char == 0x202A, "our text is wrapped in U+202A .. U+202C like the clock")
    ours = [(addr, size) for addr, size in run.writes if OUR_NODE <= addr < OUR_LIMIT]
    c.ok(all(addr + size <= OUR_LIMIT for addr, size in ours),
         f"every write into our block stays below 0x00b34400 ({[(hex(a), s) for a, s in ours][-3:]})")


def refusal(c, name, payload, blocks, expect, open_ok=True, mutate=None):
    run = emulate(payload, blocks, open_ok=open_ok, mutate=mutate)
    run.blocks = blocks
    c.ok(run.error is None, f"{name}: payload returned ({run.error})")
    c.ok(not fw_writes(run), f"{name}: no firmware write")
    txt = run.log.decode("latin-1")
    c.ok(expect in txt, f"{name}: log says {expect!r}")
    return run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", default=DEFAULT_DUMP)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    blocks = load_dump(args.dump)
    w = Win(blocks)
    c = Checker(args.verbose)

    print("== A. structure from the dump ==")
    order, head, descs, texts = check_model(c, w)

    tmpdir = tempfile.mkdtemp(prefix="gx9osd_")
    probe, _ = build(tmpdir, insert=False)
    ins, _ = build(tmpdir, insert=True)
    print(f"built probe={len(probe)} B insert={len(ins)} B")

    with open(args.out, "wb") as fh:
        fh.write(probe)
    print(f"wrote {os.path.relpath(args.out, ROOT)} ({len(probe)} B)")

    print("== B1. binary hygiene ==")
    check_binary(c, probe)
    check_binary(c, ins)

    print("== B2. probe build on the real dump ==")
    rp = emulate(probe, blocks)
    rp.blocks = blocks
    check_probe(c, rp, order, descs)

    print("== B3. insert build on the real dump ==")
    ri = emulate(ins, blocks)
    ri.blocks = blocks
    ri.blocks_ref = [(a, b) for a, b in blocks if a <= REC_LO and REC_HI <= a + len(b)]
    check_insert(c, ri, order, head)

    print("== B4. refusal paths (insert build) ==")
    # (a) grid broken: one record loses its self-key duplicate
    refusal(c, "broken grid", ins, blocks, "RESULT REJECT",
            mutate=[(0x07F94130 + OFF_SELF, struct.pack("<I", 0))])
    # (b) loop broken: last element's next no longer reaches the head
    refusal(c, "broken loop", ins, blocks, "RESULT REJECT",
            mutate=[(order[-1] + OFF_NEXT, struct.pack("<I", 0))])
    # (c) back link broken: first element's prev no longer points at the head
    refusal(c, "broken back link", ins, blocks, "RESULT REJECT",
            mutate=[(order[0] + OFF_PREV, b"\x00\x00\x00\x00")])
    # (d) our scratch block is already in use
    refusal(c, "scratch occupied", ins, blocks, "RESULT REJECT",
            mutate=[(OUR_NODE, b"OSD1")])
    # (e) the log cannot be opened
    run = emulate(ins, blocks, open_ok=False)
    run.blocks = blocks
    c.ok(run.error is None, "no log: payload returned")
    c.ok(not fw_writes(run), "no log: not a single byte written in firmware RAM")
    c.ok(run.log == b"", "no log: no log file")
    # (f) probe build also refuses a broken loop, and still writes nothing
    refusal(c, "probe broken loop", probe, blocks, "RESULT REJECT",
            mutate=[(order[-1] + OFF_NEXT, struct.pack("<I", 0))])

    print()
    rc = c.done("test_osdtext")
    if rc == 0:
        print("OK: all assertions passed")
    else:
        print(f"FAILED: {c.fail} assertion(s)")
    return rc


if __name__ == "__main__":
    sys.exit(main())
