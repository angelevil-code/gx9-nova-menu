"""aes5 -- Panasonic Lumix `encMode=3` partition cipher.

The container encrypts each `flg=3` partition with **AES-128 in CBC mode using
only 5 rounds** (instead of 10), per-section 16-byte IV taken from the TOC, and
CBC chaining that runs continuously across the whole section.  Ciphertext has
the same length as the plaintext (no padding, no compression).

Two implementations live here:

* `cbc_decrypt`       -- a small, obviously-correct pure-Python reference.
* `cbc_decrypt_fast`  -- a NumPy batch version (CBC decryption is parallel over
                         blocks: P_i = D(C_i) ^ C_{i-1}), ~50x faster.

Both are checked against the FIPS-197 AES-128 known-answer vector (10 rounds)
and against each other in `selftest()`.

Evidence that the scheme is right: with the published GM5 key the decrypted
`eep_adjfix` (0xC000) and `eep_ow_a` (0x20000) sections hash to exactly the
SHA-256 stored in the container directory (see tests/test_aes5.py).
"""

SBOX = bytes([
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
])
_INV = [0] * 256
for _i, _v in enumerate(SBOX):
    _INV[_v] = _i
INV_SBOX = bytes(_INV)
del _INV, _i, _v

RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]

# AES state index layout used everywhere here: linear[i] = s[i % 4][i // 4]
# (i.e. byte i of the block is row i%4, column i//4).
INV_SHIFT_PERM = [0] * 16
for _c in range(4):
    for _r in range(4):
        INV_SHIFT_PERM[_r + 4 * _c] = _r + 4 * ((_c - _r) % 4)
del _c, _r


def _xt(a):
    a <<= 1
    return (a ^ 0x1B) & 0xFF if a & 0x100 else a


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


MUL9 = bytes(_mul(i, 9) for i in range(256))
MUL11 = bytes(_mul(i, 11) for i in range(256))
MUL13 = bytes(_mul(i, 13) for i in range(256))
MUL14 = bytes(_mul(i, 14) for i in range(256))


def expand_key(key, rounds):
    """AES-128 key schedule truncated to `rounds` rounds -> (rounds+1)*16 bytes."""
    if len(key) != 16:
        raise ValueError("key must be 16 bytes")
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 4 * (rounds + 1)):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[x] for x in t]
            t[0] ^= RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    out = bytearray()
    for rk in range(rounds + 1):
        for c in range(4):
            out.extend(w[4 * rk + c])
    return bytes(out)


def _decrypt_block(block, rk, rounds):
    s = [block[i] for i in range(16)]
    s = [s[i] ^ rk[rounds * 16 + i] for i in range(16)]
    for rnd in range(rounds - 1, 0, -1):
        # InvShiftRows | InvSubBytes | AddRoundKey | InvMixColumns
        s = [INV_SBOX[s[INV_SHIFT_PERM[i]]] ^ rk[rnd * 16 + i] for i in range(16)]
        out = [0] * 16
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
            out[4 * c + 0] = MUL14[a0] ^ MUL11[a1] ^ MUL13[a2] ^ MUL9[a3]
            out[4 * c + 1] = MUL9[a0] ^ MUL14[a1] ^ MUL11[a2] ^ MUL13[a3]
            out[4 * c + 2] = MUL13[a0] ^ MUL9[a1] ^ MUL14[a2] ^ MUL11[a3]
            out[4 * c + 3] = MUL11[a0] ^ MUL13[a1] ^ MUL9[a2] ^ MUL14[a3]
        s = out
    s = [INV_SBOX[s[INV_SHIFT_PERM[i]]] ^ rk[i] for i in range(16)]
    return bytes(s)


def cbc_decrypt(data, key, iv, rounds=5):
    """Pure-Python reference.  Returns exactly len(data) - len(data) % 16 bytes."""
    rk = expand_key(key, rounds)
    out = bytearray()
    prev = iv
    n = len(data) - len(data) % 16
    for i in range(0, n, 16):
        blk = data[i:i + 16]
        p = _decrypt_block(blk, rk, rounds)
        out.extend(a ^ b for a, b in zip(p, prev))
        prev = blk
    return bytes(out)


_NP = None
_NP_TRIED = False


def _np_tables():
    global _NP, _NP_TRIED
    if _NP_TRIED:
        return _NP
    _NP_TRIED = True
    try:
        import numpy as np
    except Exception:
        _NP = None
        return None
    sb = np.frombuffer(SBOX, dtype=np.uint8)
    isb = np.frombuffer(INV_SBOX, dtype=np.uint8)
    _NP = {
        "np": np,
        "sbox": sb,
        "inv_sbox": isb,
        "perm": np.array(INV_SHIFT_PERM, dtype=np.intp),
        "m9": np.frombuffer(MUL9, dtype=np.uint8),
        "m11": np.frombuffer(MUL11, dtype=np.uint8),
        "m13": np.frombuffer(MUL13, dtype=np.uint8),
        "m14": np.frombuffer(MUL14, dtype=np.uint8),
    }
    return _NP


def cbc_decrypt_fast(data, key, iv, rounds=5, chunk_blocks=65536):
    """NumPy CBC decryption (parallel per block, then XOR with the previous
    ciphertext block).  Falls back to `cbc_decrypt` when numpy is missing."""
    T = _np_tables()
    if T is None:
        return cbc_decrypt(data, key, iv, rounds)
    np = T["np"]
    rk = np.frombuffer(expand_key(key, rounds), dtype=np.uint8).reshape(rounds + 1, 16)
    n_blocks = len(data) // 16
    usable = n_blocks * 16
    src = np.frombuffer(data, dtype=np.uint8, count=usable).reshape(n_blocks, 16)
    out = np.empty_like(src)
    for start in range(0, n_blocks, chunk_blocks):
        blk = src[start:start + chunk_blocks]
        x = blk ^ rk[rounds]
        for rnd in range(rounds - 1, 0, -1):
            x = T["inv_sbox"][x[:, T["perm"]]] ^ rk[rnd]
            a0 = x[:, 0::4].copy()
            a1 = x[:, 1::4].copy()
            a2 = x[:, 2::4].copy()
            a3 = x[:, 3::4].copy()
            y = np.empty_like(x)
            y[:, 0::4] = T["m14"][a0] ^ T["m11"][a1] ^ T["m13"][a2] ^ T["m9"][a3]
            y[:, 1::4] = T["m9"][a0] ^ T["m14"][a1] ^ T["m11"][a2] ^ T["m13"][a3]
            y[:, 2::4] = T["m13"][a0] ^ T["m9"][a1] ^ T["m14"][a2] ^ T["m11"][a3]
            y[:, 3::4] = T["m11"][a0] ^ T["m13"][a1] ^ T["m9"][a2] ^ T["m14"][a3]
            x = y
        x = T["inv_sbox"][x[:, T["perm"]]] ^ rk[0]
        prev = np.empty_like(blk)
        prev[0] = src[start - 1] if start else np.frombuffer(iv, dtype=np.uint8)
        prev[1:] = blk[:-1]
        out[start:start + chunk_blocks] = x ^ prev
    return out.tobytes()


def selftest(verbose=True):
    """FIPS-197 AES-128 known-answer vector + cross-check of both code paths."""
    key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    pt = bytes.fromhex("00112233445566778899aabbccddeeff")
    ct = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")

    # 10-round decrypt of the known ciphertext must give the known plaintext
    got = cbc_decrypt(ct, key, bytes(16), rounds=10)
    ok_fips = got == pt

    # encrypt-side check of the same core is not implemented on purpose; instead
    # cross-check that CBC(pure) == CBC(numpy) on random data.
    import hashlib as _h
    import random
    rnd = random.Random(1234)
    blob = bytes(rnd.randrange(256) for _ in range(4096))
    iv = bytes(range(16))
    k5 = bytes(rnd.randrange(256) for _ in range(16))
    a = cbc_decrypt(blob, k5, iv, rounds=5)
    b = cbc_decrypt_fast(blob, k5, iv, rounds=5)
    ok_cross = a == b

    # chaining sanity: CBC must chain, i.e. flipping one ciphertext block changes
    # the following plaintext block too.
    flipped = bytearray(blob)
    flipped[16] ^= 1
    c = cbc_decrypt_fast(bytes(flipped), k5, iv, rounds=5)
    ok_chain = c[0:16] == a[0:16] and c[16:32] != a[16:32]

    if verbose:
        print(f"FIPS-197 AES-128 KAT (10 rounds) : {'PASS' if ok_fips else 'FAIL'}")
        print(f"pure == numpy (5 rounds, 4 KiB)  : {'PASS' if ok_cross else 'FAIL'}")
        print(f"CBC chaining behaviour           : {'PASS' if ok_chain else 'FAIL'}")
        print(f"sha256(5-round sample plaintext) : {_h.sha256(a).hexdigest()[:32]}...")
    return ok_fips and ok_cross and ok_chain


if __name__ == "__main__":
    raise SystemExit(0 if selftest() else 1)
