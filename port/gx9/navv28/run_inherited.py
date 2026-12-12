#!/usr/bin/env python3
"""run_inherited.py -- run a PARENT suite (navv19..navv25, unmodified) against navv26.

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


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    suite = Path(argv[1]).resolve()
    if not suite.exists():
        print("run_inherited: no such suite: %s" % suite)
        return 2
    install_acre_mock()
    sys.argv = [str(suite)] + argv[2:]
    try:
        runpy.run_path(str(suite), run_name="__main__")
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
