p = 'check_navv36.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# the sampler is now "note the word" + "load and note it"; the tick shares ONE load between the
# fallback sample and the hard-exit check, so the assertions move to the right half.
d = rep1(d, '''    sample = body("away_kp_sample")
    ck(bool(sample), "J: away_kp_sample() is a real function")
    ck(sample.count("p_peek32(") == 1, "J: it loads the key word EXACTLY once per sample",
       sample.count("p_peek32("))''',
         '''    sample = body("away_kp_sample")
    note = body("away_kp_note")
    ck(bool(sample), "J: away_kp_sample() is a real function")
    ck(bool(note), "J: away_kp_note() is the shared edge detector both producers call")
    ck(sample.count("p_peek32(") == 1, "J: it loads the key word EXACTLY once per sample",
       sample.count("p_peek32("))
    ck("away_kp_note(p_peek32(cfg.keyaddr), src);" in sample,
       "J: the sample IS one load + the shared note (nothing else)")
    ck("p_peek32(" not in note, "J: the note function does no load of its own (the callers own it)")''',
         "sample/note split")

d = rep1(d, '''    ck("st.away_kp_press = 1u;" in sample, "J: a 0->1 edge latches ONE pending press")
    ck("if (!st.away_kp_lvl)" in sample, "J: the latch is edge-triggered, not level")
    ck("st.away_kp_polls++;" in sample, "J: every sample is counted (awaypoll=)")
    ck("st.away_kp_hits++;" in sample, "J: samples that SAW the bit are counted (awayhit=)")''',
         '''    ck("st.away_kp_press = 1u;" in note, "J: a 0->1 edge latches ONE pending press")
    ck("if (!st.away_kp_lvl)" in note, "J: the latch is edge-triggered, not level")
    ck("st.away_kp_polls++;" in note, "J: every sample is counted (awaypoll=)")
    ck("st.away_kp_hits++;" in note, "J: samples that SAW the bit are counted (awayhit=)")''',
         "note counters")

d = rep1(d, '''    ck("AWAY_KW_RING" in sample, "J: the diagnostic ring records the words it saw")''',
         '''    ck("AWAY_KW_RING" in note, "J: the diagnostic ring records the words it saw")''',
         "ring")

d = rep1(d, '''    ck("if (cfg.away) away_kp_sample(AWAY_KP_SRC_WD);" in src,
       "J: the WATCHDOG samples on every tick, unconditionally (the fallback that cannot be skipped)")''',
         '''    ck("if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);" in src,
       "J: the WATCHDOG samples on every tick, unconditionally (the fallback that cannot be skipped)")
    ck("if (cfg.away && cfg.keyaddr) { kww = p_peek32(cfg.keyaddr); kwwok = 1u; }" in src,
       "J: the tick reads the key word ONCE and shares it with the hard-exit check")
    ck("u32 kw = kwwok ? kww : p_peek32(cfg.keyaddr);" in src,
       "J: the hard-exit check reuses that word on an AWAY flight")''',
         "fallback note call")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok checker")

# ---- the harness: let a test plant a TCB with ONE field wrong (F3) ---------------------------
p = 'navv36_harness.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')
d = rep1(d, '''                 plant_tcb=True, **kw):
        self.acre_ret = acre_ret
        self.plant_tcb = plant_tcb''',
         '''                 plant_tcb=True, tcb_magic=None, tcb_fn=None, tcb_pri=None, **kw):
        self.acre_ret = acre_ret
        self.plant_tcb = plant_tcb
        # navv36 F3: plant a TCB with ONE field wrong, so a test can prove the payload's check
        # reads all three ('THRD' magic, task entry, priority) instead of just finding an entry.
        self.tcb_magic = TCB_MAGIC if tcb_magic is None else tcb_magic
        self.tcb_fn = tcb_fn
        self.tcb_pri = tcb_pri''', "harness tcb fields")

d = rep1(d, '''                uc.mem_write(tcb, struct.pack("<I", TCB_MAGIC))
                uc.mem_write(tcb + TCB_OFF_FN, struct.pack("<I", words[2]))     # task entry
                uc.mem_write(tcb + TCB_OFF_PRI, struct.pack("<I", words[3]))    # itskpri''',
         '''                uc.mem_write(tcb, struct.pack("<I", self.tcb_magic))
                uc.mem_write(tcb + TCB_OFF_FN,
                             struct.pack("<I", words[2] if self.tcb_fn is None else self.tcb_fn))
                uc.mem_write(tcb + TCB_OFF_PRI,
                             struct.pack("<I", words[3] if self.tcb_pri is None else self.tcb_pri))''',
         "harness tcb plant")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok harness")
