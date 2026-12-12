import io

# ---- (a) navanav.c: t_install_ms= inside the AWAY log block (parity with navv35 F3) ----------
p = 'navanav.c'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')
a = '            sb_s(&s, " lutnonceon="); sb_d(&s, lut3d_nonce_on());\n'
assert d.count(a) == 1
d = d.replace(a, a + '            sb_s(&s, " t_install_ms="); sb_d(&s, st.t0);\n', 1)
open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))

# ---- (b) the L6 block: AWAY=0 stays navv34's, AWAY=1 prints the truth ------------------------
p = 'test_navv36_lutboot.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')
old = '''    b31 = boot(parent, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    b35 = boot(blob, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    ck(H.tok(b31, "lutflags") == "0x07" and H.tok(b31, "lutmode") == "7",
       "L6: navv31 still prints 0x07 / 7 for a section holding 0x05 / 3",
       "%s/%s" % (H.tok(b31, "lutflags"), H.tok(b31, "lutmode")))
    ck(H.tok(b35, "lutflags") == "0x05" and H.tok(b35, "lutmode") == "3",
       "L6: navv36 prints the section's real flags 0x05 and mode 3",
       "%s/%s" % (H.tok(b35, "lutflags"), H.tok(b35, "lutmode")))
    ck(sig_of(b35) == bytes(8) and sec(b35)[4] == 0x05,
       "L6: with AWAY=0 nothing wrote the section (the engine arms only on demand)",
       sig_of(b35).hex())
    ck(H.tok(b35, "lutshadowok") == "0" and H.tok(b35, "lutnonce") == "0x00000000",
       "L6: an AWAY=0 flight does not read the shadow and has no nonce (navv31's exact serials)",
       "%s/%s" % (H.tok(b35, "lutshadowok"), H.tok(b35, "lutnonce")))
'''
new = '''    b31 = boot(parent, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    b36 = boot(blob, away_cfg(AWAY=0), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    a36 = boot(blob, away_cfg(AWAY=1), lutbin, clock=2500,
               plant_sec=(LUT_IMG1, bytes(planted)))
    ck(H.tok(b31, "lutflags") == "0x07" and H.tok(b31, "lutmode") == "7",
       "L6: navv31 still prints 0x07 / 7 for a section holding 0x05 / 3",
       "%s/%s" % (H.tok(b31, "lutflags"), H.tok(b31, "lutmode")))
    # navv36 GATES the truth fields on AWAY: an AWAY=0 flight must stay byte-identical to navv34
    # (requirement 1 of this delivery), and navv34 printed the compile-time constants there.
    ck(H.tok(b36, "lutflags") == "0x07" and H.tok(b36, "lutmode") == "7",
       "L6: an AWAY=0 navv36 flight prints navv34's constants (byte-equivalence requirement)",
       "%s/%s" % (H.tok(b36, "lutflags"), H.tok(b36, "lutmode")))
    ck(H.tok(a36, "lutflags") == "0x05" and H.tok(a36, "lutmode") == "3",
       "L6: an AWAY=1 flight prints the section's real flags 0x05 and mode 3",
       "%s/%s" % (H.tok(a36, "lutflags"), H.tok(a36, "lutmode")))
    ck(sig_of(b36) == bytes(8) and sec(b36)[4] == 0x05,
       "L6: with AWAY=0 nothing wrote the section (the engine arms only on demand)",
       sig_of(b36).hex())
    ck(H.tok(b36, "lutnonce") is None and H.tok(b36, "lutshadowok") is None,
       "L6: an AWAY=0 flight prints no nonce/shadow field at all (nothing to explain, nothing read)")
    ck(H.tok(a36, "lutnonceon") == "1", "L6: an AWAY=1 flight reports the nonce armed (lutnonceon=1)",
       H.tok(a36, "lutnonceon"))
    ck(H.tok(a36, "lutshadowok") == "1",
       "L6: and it DID read both shadow units (lutshadowok=1)", H.tok(a36, "lutshadowok"))
'''
assert d.count(old) == 1
d = d.replace(old, new, 1)
open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok")
