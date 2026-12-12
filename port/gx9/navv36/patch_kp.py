p = 'test_navv36_kp.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# ---- the sample() helper now says WHICH producer it stands for ------------------------------
d = rep1(d, '''def sample(m, syms, n=1):
    for _ in range(n):
        H.call(m, syms, "away_kp_sample")''',
         '''def sample(m, syms, n=1, src=1):
    """navv36: away_kp_sample(src) -- 1 = the sampler TASK, 2 = the WATCHDOG tick."""
    for _ in range(n):
        H.call(m, syms, "away_kp_sample", src)''', "sample helper")

# ---- K1: the log now carries the RAW return code + a separate created-bit -------------------
d = rep1(d, '''    ck(tok(m, "awaykptask") == "1", "K1: the kernel created the sampler (awaykptask=1)",
       tok(m, "awaykptask"))''',
         '''    ck(tok(m, "awaykptask") == "7", "K1: awaykptask= is the RAW acre_tsk return (the mock answers 7)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "K1: awaykpset=1 says the return was a positive id", tok(m, "awaykpset"))
    ck(tok(m, "awayktcb") == "4",
       "K1: awayktcb=4 -- the kernel's own TCB for THIS task (THRD + entry + priority)",
       tok(m, "awayktcb"))''', "K1 create")

d = rep1(d, '''    ck(tok(m0, "awaykptask") == "0", "K1: KEYPOLL=0 -> no sampler task")''',
         '''    ck(tok(m0, "awaykptask") == "0" and tok(m0, "awaykpset") == "0",
       "K1: KEYPOLL=0 -> no sampler task (no acre_tsk call, awaykptask=0)")''', "K1 kp=0")
d = rep1(d, '''    ck(tok(m1, "awaykptask") == "0", "K1: KEYADDR=0 -> no sampler (there is no word to read)")''',
         '''    ck(tok(m1, "awaykptask") == "0" and tok(m1, "awaykpset") == "0",
       "K1: KEYADDR=0 -> no sampler (there is no word to read)")''', "K1 keyaddr=0")

# ---- K8: the fallback is unconditional now --------------------------------------------------
old_k8 = '''    print("\\nK8 if the kernel refuses the task, the WATCHDOG samples instead")
    m = boot(blob, cfg_of(EXITWATCH=1), lut, acre_ret=-1)
    ck(tok(m, "awaykptask") == "0", "K8: acre_tsk refused -> awaykptask=0", tok(m, "awaykptask"))
    T.write_key(m, FN2)
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(int(tok(m, "awaypoll").replace("None", "0") or 0) >= 1,
       "K8: nova_wd_tick() takes a sample itself (the fallback)", tok(m, "awaypoll"))
    ck(tok(m, "awayhit") == "1", "K8: and sees the press", tok(m, "awayhit"))

    m = boot(blob, cfg_of(EXITWATCH=1), lut)          # the sampler exists
    p0 = tok(m, "awaypoll")
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(tok(m, "awaypoll") == p0, "K8: with the sampler alive the watchdog does NOT double-sample",
       tok(m, "awaypoll"))
'''
new_k8 = '''    print("\\nK8 the WATCHDOG samples whether or not acre_tsk said yes (navv36)")
    m = boot(blob, cfg_of(EXITWATCH=1), lut, acre_ret=-1)
    ck(tok(m, "awaykptask") == "-1", "K8: the refusal is logged as the signed code (-1)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "0", "K8: awaykpset=0 (not created)")
    ck(tok(m, "awayktcb") == "0", "K8: no id -> no TCB check (awayktcb=0)", tok(m, "awayktcb"))
    T.write_key(m, FN2)
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(int(tok(m, "awaypoll").replace("None", "0") or 0) >= 1,
       "K8: nova_wd_tick() takes a sample itself (the fallback)", tok(m, "awaypoll"))
    ck(tok(m, "awaywdpoll") == "1", "K8: the fallback's own counter moves (awaywdpoll=1)",
       tok(m, "awaywdpoll"))
    ck(tok(m, "awayhit") == "1", "K8: and sees the press", tok(m, "awayhit"))
    ck(tok(m, "awayedge") == "1", "K8: exactly ONE press edge was latched", tok(m, "awayedge"))

    # THE HARDWARE CASE: acre_tsk() returns a POSITIVE id and the task never runs (that is what the
    # 2026-12-12 card shows: awaykptask=1, awaypoll=0).  navv34 gated the fallback on "id <= 0" and
    # therefore had no sampler at all here.  navv36 must sample anyway, and the log must say that the
    # created task is a phantom (plant_tcb=False => the kernel's task table has no entry for the id).
    m = boot(blob, cfg_of(EXITWATCH=1), lut, acre_ret=1, plant_tcb=False)
    ck(tok(m, "awaykptask") == "1", "K8: the lying id is logged verbatim (awaykptask=1)",
       tok(m, "awaykptask"))
    ck(tok(m, "awaykpset") == "1", "K8: and it LOOKS created (awaykpset=1) -- that is the trap")
    ck(tok(m, "awayktcb") == "1",
       "K8: awayktcb=1 -- the task table has no entry for that id (the task does not exist)",
       tok(m, "awayktcb"))
    ck(tok(m, "awayktlive") == "0", "K8: asleep/never scheduled -> awayktlive=0", tok(m, "awayktlive"))
    T.write_key(m, FN2)
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(tok(m, "awaystate") == "menu",
       "K8: THE HARDWARE CASE -- the watchdog's sample still opens the menu", tok(m, "awaystate"))
    ck(tok(m, "awaywdfed") == "1", "K8: and the hook credits the fallback (awaywdfed=1)",
       tok(m, "awaywdfed"))
    ck(tok(m, "awayfed") == "1", "K8: one latch was fed to the detector", tok(m, "awayfed"))
    ck(tok(m, "awaytap") == "1", "K8: one tap, not two", tok(m, "awaytap"))

    # with a REAL task the watchdog still samples on every tick (that is what makes it a fallback),
    # but the shared level means the same press still produces exactly ONE edge.
    m = boot(blob, cfg_of(EXITWATCH=1), lut)
    p0 = int(tok(m, "awaypoll"))
    H.call(m, syms, "nova_wd_tick")
    live(m, syms)
    ck(int(tok(m, "awaypoll")) == p0 + 1,
       "K8: the watchdog samples on EVERY tick even when the sampler exists (p0+1)",
       "%s -> %s" % (p0, tok(m, "awaypoll")))
    ck(tok(m, "awaywdpoll") == "1", "K8: counted separately (awaywdpoll=1)", tok(m, "awaywdpoll"))
    T.write_key(m, FN2)
    sample(m, syms, 1, 1)                            # the task sees it first ...
    H.call(m, syms, "nova_wd_tick")                   # ... the watchdog then samples the SAME press
    T.write_key(m, 0)
    m.wrapper()
    live(m, syms)
    ck(tok(m, "awayedge") == "1", "K8: two producers, ONE edge (no double tap)", tok(m, "awayedge"))
    ck(tok(m, "awaytap") == "1", "K8: one tap", tok(m, "awaytap"))
    ck(tok(m, "awayfed") == "1", "K8: one latch consumed", tok(m, "awayfed"))
'''
d = rep1(d, old_k8, new_k8, "K8 block")

# ---- the module docstring's K8 line ---------------------------------------------------------
d = rep1(d, '''  K8  if the kernel refuses acre_tsk() the WATCHDOG task samples instead (awaykptask=0), and it does
      not double-sample when the sampler exists''',
         '''  K8  the WATCHDOG samples on every tick whether acre_tsk() said yes, no or a LIE: a refusal
      (-1), a positive id the kernel's task table does not know (the 2026-12-12 case) and a real TCB
      all leave the fallback working, and two producers still make exactly one edge/tap''', "docstring K8")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok kp")
