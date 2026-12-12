p = 'test_navv36_away.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# A1b: two assertions on the planted section.  navv36's signature carries the per-flight nonce in
# its low 24 bits (navv35 F1), so "is it ours" is judged by the firmware's OWN compare rule
# (byte 3 = 'L', u16@4 = 0x58xx, u16@6 = "3L") and not by the fixed navv34 spelling.
d = rep1(d, '''        ck(f["sig"] == b"NVILTX3L", "A1b: %s carries our signature" % kind, f["sig"])''',
         '''        ck(sig_is_ours(f["sig"]), "A1b: %s carries our signature (nonce in low 24 bits)" % kind,
           f["sig"].hex())''', "A1b")

d = rep1(d, '''    ck(f["flags"] == 0x07 and f["mode"] == 7 and f["sig"] == b"NVILTX3L",''',
         '''    ck(f["flags"] == 0x07 and f["mode"] == 7 and sig_is_ours(f["sig"]),''', "A4")

d = rep1(d, '''    ck(f["flags"] == 0x07 and f["sig"] == b"NVILTX3L",
       "A6: and the section is still ours (V4: the menu is temporary, the LUT is not)")''',
         '''    ck(f["flags"] == 0x07 and sig_is_ours(f["sig"]),
       "A6: and the section is still ours (V4: the menu is temporary, the LUT is not)")''', "A6")

d = rep1(d, '''    ck(f["sig"][:4] == b"NVIL" and f["sig"][6:] == b"3L",
       "A18: and the signature is still one of ours (NVIL..3L)", f["sig"])''',
         '''    ck(sig_is_ours(f["sig"]),
       "A18: and the signature is still one of ours ('L' / 0x58xx / '3L')", f["sig"].hex())''', "A18")

d = rep1(d, '''    ck(f["flags"] == 0x07 and f["sig"] == b"NVILTX3L",''',
         '''    ck(f["flags"] == 0x07 and sig_is_ours(f["sig"]),''', "A19")

# the helper, next to the other module-level helpers
d = rep1(d, '''PASSES, FAILS = [], []''',
         '''PASSES, FAILS = [], []


def sig_is_ours(sig: bytes) -> bool:
    """the firmware's compare rule (0x0423C628): byte 3 is IGNORED, the fields are low24, u16@4,
    u16@6.  navv36's low 24 bits carry the per-flight nonce, so the fixed navv34 spelling
    "NVILTX3L" is gone by design -- what must survive is the identity the gate compares."""
    return (len(sig) == 8 and sig[3] == ord("L")
            and (sig[4] | (sig[5] << 8)) & 0xFF00 == 0x5800
            and sig[6] == 0x33 and sig[7] == 0x4C)''', "helper")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok away")
