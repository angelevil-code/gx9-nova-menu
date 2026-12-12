import sys

p = 'check_navv36.py'
d = open(p, 'rb').read().decode('utf-8').replace('\r\n', '\n')


def rep1(t, a, b, w):
    assert t.count(a) == 1, "%s: %d" % (w, t.count(a))
    return t.replace(a, b, 1)


d = rep1(d, 'PARENT = GX9 / "navv31"                 # the baseline this directory was copied from',
         'PARENT = GX9 / "navv31"                 # the baseline navv34 was copied from (behaviour)\n'
         'PARENT34 = GX9 / "navv34"               # navv36 DIRECT parent (the BIN that flew 2026-12-12)\n'
         'PARENT35 = GX9 / "navv35"               # the LUT signature-nonce source this build MERGED\n'
         '# navv36 = navv34 (whole tree) + navv35 five LUT modules.  Everything else is compared to the\n'
         '# parent it came from, so "the merge changed nothing else" is a check and not a claim.\n'
         'LUT_CHANGED = ("lut3d_lite.c", "lut3d_lite.h", "lut_hook.c", "lut_hook.h", "lut_relay.S")',
         "path constants")

old_b = '''    print("\\nB the diff map: navanav.c is the ONLY payload source navv36 changed")
    assert PARENT.is_dir(), PARENT
    for name in SOURCES:
        mine, theirs = HERE / name, PARENT / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        ok = theirs.exists() and norm(mine) == norm(theirs)
        ck(ok, "B: %-16s == navv28/%-16s" % (name, name),
           "" if ok else "sha %s vs %s" % (sha(mine)[:12], sha(theirs)[:12] if theirs.exists()
                                           else "-"))
    ck(norm(HERE / "navanav.c") != norm(PARENT / "navanav.c"),
       "B: navanav.c really is the changed file (the Fn2 rebuild is not a no-op)")
    changed = [f.name for f in HERE.iterdir()
               if f.suffix in (".c", ".h", ".S") and (PARENT / f.name).exists()
               and norm(f) != norm(PARENT / f.name)]
    ck(changed == ["navanav.c"], "B: exactly one payload source differs from navv28", str(changed))
'''
new_b = '''    print("\\nB the diff map: navv36 = navv34 payload + navv35 five LUT modules")
    assert PARENT.is_dir(), PARENT
    assert PARENT35.is_dir(), PARENT35
    for name in SOURCES:
        mine = HERE / name
        if not mine.exists():
            ck(False, "B: %s exists" % name)
            continue
        base = PARENT35 if name in LUT_CHANGED else PARENT
        theirs = base / name
        ok = theirs.exists() and norm(mine) == norm(theirs)
        ck(ok, "B: %-16s == %s/%-16s" % (name, base.name, name),
           "" if ok else "sha %s vs %s" % (sha(mine)[:12], sha(theirs)[:12] if theirs.exists()
                                           else "-"))
    ck(norm(HERE / "navanav.c") != norm(PARENT / "navanav.c"),
       "B: navanav.c really is a changed file (navv34 + the nonce + the fallback)")
    changed = sorted(f.name for f in HERE.iterdir()
                     if f.suffix in (".c", ".h", ".S") and (PARENT / f.name).exists()
                     and norm(f) != norm(PARENT / f.name))
    ck(changed == sorted(("navanav.c",) + LUT_CHANGED),
       "B: exactly SIX payload sources differ from navv31 (navanav.c + the five LUT)", str(changed))
    ck(all(norm(HERE / f) == norm(PARENT35 / f) for f in LUT_CHANGED),
       "B: every merged LUT module is byte-identical to navv35 (the merge is a copy, not a rewrite)")
    ck(norm(HERE / "navanav.c") != norm(PARENT34 / "navanav.c"),
       "B: navanav.c is not navv34 either (the nonce arm + the watchdog fallback live in it)")
'''
d = rep1(d, old_b, new_b, "section B")

d = rep1(d, '            ck(data == d28, "F: .data did not change at all (no new initialised global)", data)',
         '            ck(d28 < data <= d28 + 0x40,\n'
         '               "F: .data grows only by the nonce initialised words (<= 64 B)", data - d28)',
         "F data")

open(p, 'wb').write(d.replace('\n', '\r\n').encode('utf-8'))
print("ok B/F")
