#!/usr/bin/env python3
"""v8_harness.py -- give navv8's unicorn tests the loader_status the flashed stub would have written.

WHY THIS EXISTS
  port/gx9/novahold/test_novahold_unicorn.py's Machine predates the GX9S trailer: it calls
  entry() with r0 = 0x03E9F100 but never writes loader_status, so `bytes_read` reads 0.  That was
  harmless until navv8 started verifying its own image -- payload_verify() then sees avail_len=0
  and refuses (PV_ERR_ARG), which is *correct* production behaviour and a useless test run.

  On the camera the stub refuses any read shorter than 12 B before the blx (loader_gx9.S L124-130),
  so a zeroed loader_status can only come from a bench harness.  This module writes the real
  numbers -- bytes_read = the length of the image the harness just mapped -- before every entry().
  It patches the class in place, so every existing suite (navv4's osdoff/hooksafe included, when
  run through run_protected_test.py) exercises the same check the camera will.

  It also lets a test say otherwise: set_status(m, n) is how test_navv8_seal.py builds the
  "the read was truncated" / "the file is longer than the header says" cases.

NOTHING ELSE IS TOUCHED: no payload byte, no assertion, no firmware stub.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "novahold"))
import test_novahold_unicorn as H          # noqa: E402  (the shared harness, read-only import)

# loader_gx9.S:59  LOADER_STATUS 0x03E9F100  {open_rc, bytes_read, ret, tries}
STATUS = 0x03E9F100

_orig_init = H.Machine.__init__
_orig_entry = H.Machine.entry


def set_status(m, bytes_read: int, open_rc: int = 0, ret: int = 0, tries: int = 0) -> None:
    """what the payload will read as loader_status on its next entry()"""
    m.loader_status = (open_rc, bytes_read, ret, tries)
    m.uc.mem_write(STATUS, struct.pack("<4I", open_rc, bytes_read, ret, tries))


def _init(self, payload, *args, **kwargs):
    _orig_init(self, payload, *args, **kwargs)
    self.payload_len = len(payload)
    set_status(self, len(payload))
    # the status words are part of the stub's world now; keep the firmware snapshot consistent so
    # a future "nothing but the hook changed" comparison does not trip over them.
    self.snap_fw = bytes(self.uc.mem_read(H.FW_MAP[0], H.FW_MAP[1]))


def _entry(self):
    st = getattr(self, "loader_status", None)
    if st is None:
        st = (0, getattr(self, "payload_len", 0), 0, 0)
    self.uc.mem_write(STATUS, struct.pack("<4I", *st))
    return _orig_entry(self)


H.Machine.__init__ = _init
H.Machine.entry = _entry
