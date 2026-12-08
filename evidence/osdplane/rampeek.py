#!/usr/bin/env python3
"""rampeek.py -- read addresses out of GXRM RAM dumps (blocks addr/len interleaved)."""
import struct, sys, os, glob

def load(fn):
    d = open(fn, 'rb').read()
    assert d[:4] == b'GXRM', fn
    count = struct.unpack('<I', d[8:12])[0]
    o = 16
    blocks = []
    for i in range(count):
        a, l = struct.unpack('<II', d[o:o+8]); o += 8
        blocks.append((a, d[o:o+l])); o += l
    return blocks

def rd(blocks, addr, n):
    for a, b in blocks:
        if a <= addr and addr + n <= a + len(b):
            off = addr - a
            return b[off:off+n]
    return None

def u32(blocks, addr):
    x = rd(blocks, addr, 4)
    return None if x is None else struct.unpack('<I', x)[0]

def u16(blocks, addr):
    x = rd(blocks, addr, 2)
    return None if x is None else struct.unpack('<H', x)[0]
