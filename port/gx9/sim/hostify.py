#!/usr/bin/env python3
"""hostify.py -- make a *copy* of the NOVA sources compilable for an x86_64 host.

The camera sources embed Thumb/ARM inline assembly in a few places (compiler barriers,
cache maintenance, the stack pointer read).  On an AArch64 host (the machine the upstream
simulator was written on) that assembly is valid; on x86_64 clang rejects it:

    feat.c:261: error: invalid instruction mnemonic 'dmb'
    unhook.h:102: error: unknown register name 'r0' in asm

This tool rewrites *only* the asm template string and drops non-x86 clobber registers; the
statement itself (loops, if, assignments around it) is left exactly as it is:

    for (...) __asm__ volatile("mcr p15, 0, %0, c7, c11, 1" :: "r"(p) : "memory");
 -> for (...) __asm__ volatile(""                       :: "r"(p) : "memory");

An empty template with the same operands and the same "memory" clobber is the correct
host-side meaning of a barrier / cache op: it forbids reordering, and the cache operation
has no effect on the host because there is no camera cache.  Cache maintenance, ldrex/strex
and MCR are all no-ops for the simulator; a barrier is the safe over-approximation.

Inline-asm blocks that *define* a function or a stub (`.global`, `.thumb`, a label, `.syntax
unified`: disp_swap_tramp, the fwdisp/grain/pstyle/native stubs) are deliberately left
untouched -- rewriting them would delete code.  None of those files is part of the host
build; if one ever is, the compiler error is the correct loud failure.

Only a copy of the tree is rewritten (build-sim.sh works on out/sim/work/<variant>).
Usage:  python hostify.py <tree-dir> [--dry-run]
Prints one line per rewritten site so the report can quote the count.
"""
import os
import re
import sys

ASM_START = re.compile(r'__asm(?:__)?\s*(?:volatile\s*)?\(')
# a template that is a plain op sequence (barrier / cache / stack pointer), not a function
CODE_DEF = re.compile(r'\.global|\.syntax|\.thumb|\.type|%progbits|\n\s*[A-Za-z_][A-Za-z0-9_]*:')
CLOBBER_REG = re.compile(r'^\s*"r(?:[0-9]|1[0-5])"\s*$')
STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
ARM_OP = re.compile(r'\b(dmb|dsb|isb|mcr|mrc|ldrex|strex|clrex|msr|mrs|cpsid|sev|wfi)\b', re.I)

WALK_EXT = ('.c', '.h')


def span_end(text, open_paren):
    depth = 0
    i = open_paren
    while i < len(text):
        c = text[i]
        if c == '"':
            j = i + 1
            while j < len(text):
                if text[j] == '\\':
                    j += 2
                    continue
                if text[j] == '"':
                    break
                j += 1
            i = j + 1
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def split_colons(body):
    """split an asm statement body at ':' outside strings; returns list of segments"""
    segs, cur, i = [], [], 0
    while i < len(body):
        c = body[i]
        if c == '"':
            j = i + 1
            while j < len(body):
                if body[j] == '\\':
                    j += 2
                    continue
                if body[j] == '"':
                    break
                j += 1
            cur.append(body[i:j + 1])
            i = j + 1
            continue
        if c == ':':
            segs.append(''.join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    segs.append(''.join(cur))
    return segs


def rewrite(text):
    out, sites, skipped = [], [], []
    i = 0
    while True:
        m = ASM_START.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        open_paren = m.end() - 1
        end = span_end(text, open_paren)
        if end < 0:
            out.append(text[m.start():])
            break
        body = text[m.start():end]
        line = text.count('\n', 0, m.start()) + 1
        snippet = ' '.join(body.split())[:90]
        if CODE_DEF.search(body):
            skipped.append((line, snippet))
            out.append(body)
            i = end
            continue
        segs = split_colons(body)
        # segment 0 = template; 1 = inputs; 2 = outputs...; the last one is clobbers when
        # there are >= 4 segments (template : outputs : inputs : clobbers)
        new_segs = list(segs)
        tmpl = segs[0]
        if ARM_OP.search(tmpl) or re.search(r'mov\s+%0, sp', tmpl):
            new_segs[0] = re.sub(r'"[^"]*"', '""', tmpl, count=1)
        if len(segs) >= 4:
            clob = segs[-1]
            keep = [p for p in clob.split(',') if not CLOBBER_REG.match(p.strip())]
            new_segs[-1] = ','.join(keep)
        new = ':'.join(new_segs)
        if new != body:
            sites.append((line, snippet))
        out.append(new)
        i = end
    return ''.join(out), sites, skipped


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if not args:
        print('usage: python hostify.py <tree-dir> [--dry-run]', file=sys.stderr)
        return 2
    root = os.path.abspath(args[0])
    dry = '--dry-run' in sys.argv
    changed = total = nskip = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ('.git', 'out', 'tmp')]
        for fn in sorted(filenames):
            if not fn.endswith(WALK_EXT):
                continue
            p = os.path.join(dirpath, fn)
            try:
                text = open(p, encoding='utf-8', errors='surrogateescape').read()
            except OSError as e:
                print('hostify: skip %s (%s)' % (p, e), file=sys.stderr)
                continue
            new, sites, skipped = rewrite(text)
            rel = os.path.relpath(p, root).replace('\\', '/')
            for ln, snip in sites:
                print('hostify: rewrite %s:%d  %s' % (rel, ln, snip))
            for ln, snip in skipped:
                print('hostify: keep    %s:%d  (asm defines code; not a host file) %s' % (rel, ln, snip))
            nskip += len(skipped)
            if new != text:
                changed += 1
                total += len(sites)
                if not dry:
                    with open(p, 'w', encoding='utf-8', errors='surrogateescape') as f:
                        f.write(new)
    print('hostify: %d site(s) in %d file(s) neutralised for x86_64, %d asm block(s) kept as-is'
          % (total, changed, nskip))
    return 0


if __name__ == '__main__':
    sys.exit(main())
