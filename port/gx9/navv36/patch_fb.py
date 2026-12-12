p = 'test_navv36_fallback.py'
d = open(p, 'rb').read().decode('utf-8')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# ---- F2: re-arm between the two taps (the sampler level AND the detector level) --------------
d = rep1(d, '''    ck(tok(m, "suppressed") == "0", "F2: the pass branch still suppresses NOTHING")
    T.write_key(m, FN2)
    tick(m, syms, 1)
    m.wrapper()                                       # the press is still down: the detector taps
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)''',
         '''    ck(tok(m, "suppressed") == "0", "F2: the pass branch still suppresses NOTHING")
    # re-arm: release the key, let the sampler see the fall and the exchange see the low level
    T.write_key(m, 0)
    tick(m, syms, 1)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "F2: still in the menu after the release exchange")
    T.write_key(m, FN2)
    tick(m, syms, 1)                                  # the fallback sees the SECOND press ...
    m.wrapper()                                       # ... still held: this is the second tap
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)''', "F2 re-arm")

# ---- F3: plant the bad TCB through the harness (BEFORE entry) --------------------------------
d = rep1(d, '''def boot(blob, cfg, cut, acre_ret=7, plant_tcb=True, tcb_magic=None, tcb_fn=None, tcb_pri=None,
         audit=False):
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb)''',
         '''def boot(blob, cfg, cut, acre_ret=7, plant_tcb=True, tcb_magic=None, tcb_fn=None, tcb_pri=None,
         audit=False):
    m = H.Machine(blob, cfg, acre_ret=acre_ret, plant_tcb=plant_tcb,
                  tcb_magic=tcb_magic, tcb_fn=tcb_fn, tcb_pri=tcb_pri)''', "boot tcb kwargs")

d = rep1(d, '''    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    if acre_ret > 0 and (tcb_magic is not None or tcb_fn is not None or tcb_pri is not None):
        # re-plant the TCB with one field wrong, so F3 can prove the check reads all three
        tcb = H.FAKE_TCB + (acre_ret - 1) * H.TCB_STRIDE
        tbl = struct.unpack("<I", bytes(m.uc.mem_read(H.TASK_TBL_PTR, 4)))[0]
        m.uc.mem_write(tbl + (acre_ret - 1) * 4, struct.pack("<I", tcb))
        m.uc.mem_write(tcb, struct.pack("<I", H.TCB_MAGIC if tcb_magic is None else tcb_magic))
        m.uc.mem_write(tcb + H.TCB_OFF_FN,
                       struct.pack("<I", SYMS["away_kp_task"] if tcb_fn is None else tcb_fn))
        m.uc.mem_write(tcb + H.TCB_OFF_PRI,
                       struct.pack("<I", 210 if tcb_pri is None else tcb_pri))
    return m''',
         '''    m.entry()
    if m.error:
        raise SystemExit("entry faulted: %s" % m.error)
    return m''', "boot entry")

# ---- F7: the log must be refreshed before it is read -----------------------------------------
d = rep1(d, '''    ck(tok(m, "awayedge") == "1", "F7: three samples of one press = ONE edge", tok(m, "awayedge"))''',
         '''    live(m, syms)
    ck(tok(m, "awayedge") == "1", "F7: three samples of one press = ONE edge", tok(m, "awayedge"))''',
         "F7 live")

# ---- F10: drive the REAL hold/release path (the away suite's pattern), then prove idempotence --
d = rep1(d, '''    m = boot(blob, cfg_of(), lut, acre_ret=-1)
    ck(tok(m, "rel") == "0", "F10: an unreleased flight logs rel=0")
    T.write_key(m, FN2)
    tick(m, syms, 1)
    T.write_key(m, 0)
    m.wrapper()
    H.call(m, syms, "nova_release_run", 4, 0, 0)     # EXIT_HARD, no notice
    live(m, syms)
    rel1 = tok(m, "rel")
    ck(rel1 == "1", "F10: the release ran (rel=1)", rel1)''',
         '''    m = boot(blob, cfg_of(), lut, acre_ret=-1)
    ck(tok(m, "rel") == "0", "F10: an unreleased flight logs rel=0")
    # the operator presses Fn2 on the FALLBACK (no sampler task), the menu takes the screen, the
    # key is held: 2 s later the ONE release path runs (EXIT_HARD + navv22 notice), then restores.
    T.write_key(m, FN2)
    tick(m, syms, 1)
    m.wrapper()                                      # menu
    live(m, syms)
    ck(tok(m, "awaystate") == "menu", "F10: the fallback tap opened the menu")
    m.clock += 2100
    tick(m, syms, 1)
    m.wrapper()                                      # held >= 2 s -> EXIT_HARD + notice
    live(m, syms)
    ck(tok(m, "exit") == "hard", "F10: exit=hard", tok(m, "exit"))
    m.clock += 2100
    T.write_key(m, 0)
    m.wrapper()                                      # the notice deadline -> restore
    live(m, syms)
    rel1 = tok(m, "rel")
    ck(rel1 == "1", "F10: the release ran (rel=1)", rel1)''', "F10 release drive")

open(p, 'wb').write(d.encode('utf-8'))
print("ok fallback fixes")
