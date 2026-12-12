#!/usr/bin/env python3
"""run_inherited.py -- run a PARENT suite (navv19..navv25, unmodified) against navv35.

Why a runner and not an edit: every parent suite's machine is a subclass of
test_novahold_unicorn.Machine, and navv26 calls one firmware entry the parents' machines never had
to answer -- acre_tsk (0x03FC2820), the card-gone watchdog's kernel task-create in navv22.  On a
camera the kernel answers it; in unicorn the instruction would run the real kernel bytes and fault
(measured: UC_ERR_READ_UNMAPPED right after entry).  This runner therefore installs the acre_tsk
answer on the ONE shared base class every suite inherits from, so:

  * the parent suites are used EXACTLY as released (no file in navv19..navv25 is touched),
  * a navv26 flight is answerable by them,
  * and the answer is the same one navv22_harness.WdMachine gives (return a fake task id, record the
    T_CTSK), so a suite that checks acre normally still sees its own WdMachine mock first.

usage: python run_inherited.py <suite.py> [suite arguments...]
exit  : the suite's own exit code.
"""
from __future__ import annotations

import runpy
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "novahold"))

ACRE_TSK = 0x03FC2820
ACRE_RET = 7
SHADOW_PAGE = 0x06359000          # navv35 F1: the page holding the signature shadow
SHADOW_ADDR = 0x06359738


def install_acre_mock(return_id: int = ACRE_RET) -> None:
    import test_novahold_unicorn as U
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_PC

    base = U.Machine
    if getattr(base, "_navv26_acre_patched", False):
        return
    orig = base._on_code

    def _on_code(self, uc, address, size, user):
        if (address & ~1) == ACRE_TSK:
            pk = uc.reg_read(UC_ARM_REG_R0)
            try:
                words = struct.unpack("<6I", bytes(uc.mem_read(pk, 24)))
            except Exception:                                  # noqa: BLE001
                words = ()
            if not hasattr(self, "acre"):
                self.acre = []
            self.acre.append({"pk": pk, "words": words})
            uc.reg_write(UC_ARM_REG_R0, return_id & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            return
        return orig(self, uc, address, size, user)

    base._on_code = _on_code
    base._navv26_acre_patched = True


def install_shadow_page() -> None:
    """make the firmware-RAM page navv35's F1 reads available to every Machine (navv35 F1).

    Same idea as install_acre_mock(): the parent suites stay untouched, and the ONE extra byte of
    firmware RAM navv35 reads (0x06359738) is present in the test machine.

    The page is mapped LAZILY, on the first uc.emu_start of a machine, NOT in __init__: several
    parent machines map one big window that CONTAINS 0x06359738 (navv20's FIXED_WIN
    0x06350000+0x20000; navv23's guard-plant window 0x0621A000..0x06E00000).  Mapping eagerly made
    their mem_map() fail and left their window half-mapped (measured: UC_ERR_WRITE_UNMAPPED while
    planting the GXRM blocks).  Doing it right before the first execution also covers the machines
    whose entry() is overridden (UiMachine.exec_pump).
    """
    import test_novahold_unicorn as U

    base = U.Machine
    if getattr(base, "_navv35_shadow_patched", False):
        return
    orig_init = base.__init__

    def _ensure(uc) -> bool:
        try:
            uc.mem_read(SHADOW_ADDR, 8)
            return True
        except Exception:                                  # noqa: BLE001 -- not mapped yet
            pass
        try:
            uc.mem_map(SHADOW_PAGE, 0x1000)
            uc.mem_write(SHADOW_PAGE, bytes(0x1000))
        except Exception:                                  # noqa: BLE001 -- already covered
            pass
        try:
            uc.mem_read(SHADOW_ADDR, 8)
            return True
        except Exception:                                  # noqa: BLE001
            return False

    def _init(self, *a, **kw):
        orig_init(self, *a, **kw)
        uc = self.uc
        if getattr(uc, "_navv35_shadow_wrapped", False):
            return
        orig_start = uc.emu_start

        def emu_start(*aa, **kka):
            _ensure(uc)
            return orig_start(*aa, **kka)

        uc.emu_start = emu_start
        uc._navv35_shadow_wrapped = True

    base.__init__ = _init
    base._navv35_shadow_patched = True


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    suite = Path(argv[1]).resolve()
    if not suite.exists():
        print("run_inherited: no such suite: %s" % suite)
        return 2
    install_acre_mock()
    install_shadow_page()
    sys.argv = [str(suite)] + argv[2:]
    try:
        runpy.run_path(str(suite), run_name="__main__")
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
