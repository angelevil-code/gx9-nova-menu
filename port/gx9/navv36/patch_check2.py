p = 'check_navv36.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# ---- body(): accept ANY parameter list (away_kp_sample now takes the producer tag) -----------
d = rep1(d, '''    def body(fn):
        # the DEFINITION (the prototype also matches "static void fn(...)", so the brace is part
        # of the signature we look for)
        for sig in ("static void " + fn + "(void)\\n{", "static void " + fn + "(u32 exinf)\\n{"):
            i = src.find(sig)
            if i >= 0:
                j = src.find("\\n}", i)
                return src[i:j] if j > i else ""
        return ""
''', '''    def body(fn):
        # the DEFINITION.  navv36: the signature may take any parameters (away_kp_sample(u32 src)),
        # so the "{" on its own line is what tells the definition from the prototype.
        mm = re.search(r"(?:^|\\n)((?:static|u32|void)[^\\n]*\\b" + re.escape(fn) +
                       r"\\([^)]*\\)\\n\\{)", src)
        if not mm:
            return ""
        i = mm.start(1)
        j = src.find("\\n}", i)
        return src[i:j] if j > i else ""
''', "body helper")

# ---- G: the LUT modules --------------------------------------------------------------------
old_g = '''    print("\\nG the LUT modules (untouched by the Fn2 rebuild)")
    for f in ("lut_hook.c", "lut_hook.h", "lut3d_lite.c", "lut_relay.S", "lut9.c", "lut_str.c",
              "lut_cfg.c"):
        ck(norm(HERE / f) == norm(PARENT / f), "G: %s is byte-identical to navv31's" % f)
    ck(norm(HERE / "lut_relay.S") == norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is byte-identical to navv20's (and navv21's)")
'''
new_g = '''    print("\\nG the LUT modules: navv35 nonce merged, the rest byte-identical to navv31")
    for f in LUT_CHANGED:
        ck(norm(HERE / f) == norm(PARENT35 / f),
           "G: %s is navv35's, byte for byte (the merge is a copy)" % f)
    for f in ("lut9.c", "lut_str.c", "lut_cfg.c"):
        ck(norm(HERE / f) == norm(PARENT / f), "G: %s is byte-identical to navv31's" % f)
    ck(norm(HERE / "lut_relay.S") != norm(GX9 / "navv20" / "lut_relay.S"),
       "G: the relay is NOT navv20's any more -- navv35 added the first-apply LR latch")
    relay_src = (HERE / "lut_relay.S").read_text(encoding="utf-8", errors="replace")
    ck("g_lut3d_lr_first" in relay_src, "G: the relay latches the first apply LR (lutlr0=)")
    ck("g_lut3d_serial" in relay_src, "G: the relay stores the per-flight serial (the nonce)")
    # the zero-stack / branch-free property is ASSERTED BY THE BUILD on the object code; here the
    # source-level half: no push/pop, no sp adjustment, no call in the relay body.
    body_src = [ln for ln in relay_src.splitlines()
                if ln.strip() and not ln.strip().startswith("@")]
    ck(not any(re.search(r"\\b(push|pop|bl|blx)\\b|\\bsub\\s+sp|\\badd\\s+sp", ln) for ln in body_src),
       "G: lut_relay.S is still zero-stack and branch-free at the source level")
    # the nonce itself: armed per flight, read BEFORE the serial is chosen, never a whole-word
    # compare (the firmware ignores byte 3)
    lh = (HERE / "lut_hook.c").read_text(encoding="utf-8", errors="replace")
    for tok, what in (("lut3d_set_nonce", "the per-flight arming entry"),
                      ("shadow_read", "the shadow read (read-before-choose)"),
                      ("lut3d_nonce_apply", "the serial selection"),
                      ("lut3d_sig_equal", "the firmware's compare rule"),
                      ("g_lut3d_nonce_steps", "the +1 nudge counter (lutnstep=)"),
                      ("g_lut3d_lr_first", "the first apply LR (lutlr0=)")):
        ck(tok in lh, "G: lut_hook.c carries %s" % what)
    lite = (HERE / "lut3d_lite.h").read_text(encoding="utf-8", errors="replace")
    ck("lut3d_sig_equal" in lite and "lut3d_sig_bytes" in lite,
       "G: lut3d_lite.h exports the signature formatter and the compare rule")
    ck("if (a[0] != b[0] || a[1] != b[1] || a[2] != b[2]) return 0u;" in
       (HERE / "lut3d_lite.c").read_text(encoding="utf-8", errors="replace"),
       "G: the compare rule judges bytes 0..2, u16@4, u16@6 (byte 3 ignored, as 0x0423C628 does)")
    nav = src
    ck("lut3d_set_nonce(cfg.away ? 1u : 0u);" in nav,
       "G: the nonce is ARMED from cfg.away and from nothing else")
    ck(nav.find("lut3d_set_nonce(cfg.away ? 1u : 0u);") < nav.find("lut3d_init();"),
       "G: it is armed BEFORE lut3d_init() (the shadow has to be read before the signature)")
    ck(nav.count("lut3d_set_nonce(") == 1, "G: one arming call site")
'''
d = rep1(d, old_g, new_g, "section G")

# ---- J: the sampler's new shape -------------------------------------------------------------
d = rep1(d, '''    ck("dly_tsk(" in task and "away_kp_sample();" in task,
       "J: the task is a dly_tsk loop around ONE sample")''',
         '''    ck("dly_tsk(" in task and "away_kp_sample(AWAY_KP_SRC_TASK);" in task,
       "J: the task is a dly_tsk loop around ONE tagged sample")
    ck("st.away_kp_taskpoll++;" in task and "st.away_kp_last = p_ticks();" in task,
       "J: the loop writes the heartbeat the liveness field reads (awayktask=/awayktlive=)")''', "task body")

d = rep1(d, '''    ck("if (cfg.away && !st.away_kptask) away_kp_sample();" in src,
       "J: the watchdog task samples instead when the kernel refused the sampler")''',
         '''    # navv36: the fallback is UNCONDITIONAL.  navv34 gated it on acre_tsk()'s return, and the
    # 2026-12-12 card returned a positive id while the task never ran -- the fallback was skipped
    # exactly when it was needed.  Both halves are asserted: the call exists and the old gate is gone.
    ck("if (cfg.away) away_kp_sample(AWAY_KP_SRC_WD);" in src,
       "J: the WATCHDOG samples on every tick, unconditionally (the fallback that cannot be skipped)")
    ck("!st.away_kptask" not in src,
       "J: nothing is gated on acre_tsk returning <= 0 any more")
    ck(src.count("away_kp_sample(AWAY_KP_SRC_WD);") == 1,
       "J: exactly one watchdog sample site")
    wd = body("nova_wd_task")
    ck("dly_tsk(cfg.away ? EXIT_WD_TICK_MS_AWAY : EXIT_WD_TICK_MS);" in wd,
       "J: the watchdog tick is 10 ms on an AWAY flight and 250 ms otherwise")
    ck("#define EXIT_WD_TICK_MS_AWAY 10u" in src, "J: the fast tick is <= 10 ms")
    ck("st.away_kp_live =" in src, "J: liveness is computed, not assumed (awayktlive=)")
    tcb = body("away_kp_tcb_state")
    ck(bool(tcb), "J: the TCB verification function exists (awayktcb=)")
    for tok, what in (("AWAY_TSK_TBL_PTR", "the task-table pointer"),
                      ("AWAY_TCB_MAGIC", "the THRD magic"),
                      ("AWAY_TCB_OFF_FN", "the entry-pointer offset"),
                      ("AWAY_TCB_OFF_PRI", "the priority offset")):
        ck(tok in tcb, "J: the TCB check reads %s" % what)
    ck(tcb.count("return ") >= 4, "J: the TCB check distinguishes phantom / foreign / ours")
    ck("tbl < AWAY_RAM_LO || tbl >= AWAY_RAM_HI" in tcb and
       "tcb < AWAY_RAM_LO || tcb >= AWAY_RAM_HI" in tcb,
       "J: every pointer is range-checked before it is dereferenced (no wild load)")
    ck("st.away_kp_rc = (u32)id;" in start, "J: the RAW signed return is kept for the log")
    ck("st.away_kp_tcb = away_kp_tcb_state(st.away_kptask);" in start,
       "J: the TCB check runs right after the create (the id is verified, not trusted)")''', "watchdog fallback asserts")

d = rep1(d, '''    ck(src.count("kd |= st.away_key;") == 2,
       "J: the latch is merged in exactly the PASS and the MENU branches",
       src.count("kd |= st.away_key;"))''',
         '''    ck(src.count("kd |= away_kp_take();") == 2,
       "J: the latch is merged in exactly the PASS and the MENU branches",
       src.count("kd |= away_kp_take();"))
    take = body("away_kp_take")
    ck(bool(take), "J: ONE helper consumes the latch (away_kp_take)")
    ck("st.away_kp_fed++;" in take and "st.away_kp_wdfed++;" in take,
       "J: it credits the producer (awayfed= every latch, awaywdfed= the watchdog's)")''', "take asserts")

d = rep1(d, '''    ck('sb_s(&s, " awayfed=");' in src, "J: the log carries awayfed=")''',
         '''    ck('sb_s(&s, " awayfed=");' in src, "J: the log carries awayfed=")
    ck('sb_s(&s, " awaykpset=");' in src, "J: the log carries awaykpset= (id > 0)")
    ck('sb_s(&s, " awayktcb=");' in src, "J: the log carries awayktcb= (TCB verification)")
    ck('sb_s(&s, " awayktlive=");' in src, "J: the log carries awayktlive= (liveness)")
    ck('sb_s(&s, " awayktask=");' in src, "J: the log carries awayktask= (task heartbeat)")
    ck('sb_s(&s, " awaywdpoll=");' in src, "J: the log carries awaywdpoll= (fallback samples)")
    ck('sb_s(&s, " awaywdfed=");' in src, "J: the log carries awaywdfed= (fallback latches used)")
    ck('sb_s(&s, " awaykptask="); sb_i(&s, (int)st.away_kp_rc);' in src,
       "J: awaykptask= is the SIGNED acre_tsk return, not a collapsed bit")
    ck("static void sb_i(sbuf *s, int v)" in src, "J: the signed printer exists for that field")
    ck('" awaynonce"' not in src, "J: no stray token in the log block")''', "log field asserts")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok G/J")
