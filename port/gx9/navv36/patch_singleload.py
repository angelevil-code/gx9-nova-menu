p = 'navanav.c'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


# 1) split the sampler into "note this word" + "load and note it", so the watchdog can share ONE
#    load between the hard-exit check and the fallback sample (the tick must cost one load, not two)
old = '''static void away_kp_sample(u32 src)
{
    u32 kw, on, i;
    if (!cfg.keyaddr || !st.away || st.released) return;
    kw = p_peek32(cfg.keyaddr);
    st.away_kp_polls++;
    if (src == AWAY_KP_SRC_WD) st.away_kp_wd++;
    on = ((kw & st.away_key) != 0u) ? 1u : 0u;'''
new = '''static void away_kp_note(u32 kw, u32 src)
{
    u32 on, i;
    st.away_kp_polls++;
    if (src == AWAY_KP_SRC_WD) st.away_kp_wd++;
    on = ((kw & st.away_key) != 0u) ? 1u : 0u;'''
d = rep1(d, old, new, "note split")

old = '''    if (kw && st.away_kw_n < AWAY_KW_RING) {
        for (i = 0; i < st.away_kw_n; i++) if (st.away_kw[i] == kw) return;
        st.away_kw[st.away_kw_n++] = kw;
    }
}'''
new = '''    if (kw && st.away_kw_n < AWAY_KW_RING) {
        for (i = 0; i < st.away_kw_n; i++) if (st.away_kw[i] == kw) return;
        st.away_kw[st.away_kw_n++] = kw;
    }
}

/* ONE sample = ONE volatile load, then away_kp_note().  This is the task's whole body, and the
 * watchdog's per-tick fallback when it has not already read the word for its own hard-exit check. */
static void away_kp_sample(u32 src)
{
    if (!cfg.keyaddr || !st.away || st.released) return;
    away_kp_note(p_peek32(cfg.keyaddr), src);
}'''
d = rep1(d, old, new, "sample wrapper")

# 2) the tick: read the key word ONCE for both users when AWAY is on; leave AWAY=0 exactly as navv34
old = '''    u32 now = p_ticks();
    u32 stalled;
    st.wdruns++;
    if (st.released) return;'''
new = '''    u32 now = p_ticks();
    u32 stalled;
    u32 kww = 0u, kwwok = 0u;
    st.wdruns++;
    if (st.released) return;
    /* navv36: an AWAY flight reads the key word ONCE per tick here and shares it between the
     * fallback sample and the hard-exit check below -- one load per tick, which is the whole cost
     * of the 10 ms sampler.  AWAY=0 does not take this branch at all (navv34's tick unchanged). */
    if (cfg.away && cfg.keyaddr) { kww = p_peek32(cfg.keyaddr); kwwok = 1u; }'''
d = rep1(d, old, new, "tick head")

old = '''    if (cfg.keyaddr && cfg.key_back && cfg.key_afae && !st.exiting) {
        u32 kw = p_peek32(cfg.keyaddr);'''
new = '''    if (cfg.keyaddr && cfg.key_back && cfg.key_afae && !st.exiting) {
        u32 kw = kwwok ? kww : p_peek32(cfg.keyaddr);'''
d = rep1(d, old, new, "hard exit load")

old = '''    if (cfg.away) away_kp_sample(AWAY_KP_SRC_WD);'''
new = '''    if (kwwok && st.away && !st.released) away_kp_note(kww, AWAY_KP_SRC_WD);'''
d = rep1(d, old, new, "fallback sample")

# 3) forward declaration for the new helper
old = '''static void away_kp_sample(u32 src);
static u32  away_kp_tcb_state(u32 id);'''
new = '''static void away_kp_sample(u32 src);
static void away_kp_note(u32 kw, u32 src);
static u32  away_kp_tcb_state(u32 id);'''
d = rep1(d, old, new, "forward decl")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok navanav single-load tick")
