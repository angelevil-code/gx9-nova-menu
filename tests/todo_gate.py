#!/usr/bin/env python3
"""待办台账门禁：打印全部条目；有 open 时退出码 1。

用法:
  python tests/todo_gate.py
  python tests/todo_gate.py --add T09="标题"
  python tests/todo_gate.py --close T09
  python tests/todo_gate.py --close T09="这轮不做，因为 ..."
  python tests/todo_gate.py --reopen T09
  python tests/todo_gate.py --done T09="reports/xxx.md：真实可核的证据"
  python tests/todo_gate.py --verify T09="reports/xxx.md：补/改证据字段"

说明（为什么有 --done / --verify）:
  --close 的 `why` 表示"不做的理由"（给了理由就记 wontfix）。
  要**带着证据把条目关成 done**，用 --done：它同时把 status 置 done 并写 `verify`。
  `verify` 是项目的证据字段（硬规则 3：结论要能指回出处），必须是**真实存在**的
  报告/产物路径 + 一句可复核断言，不能抄别人的占位文本。
"""
import json, sys, os, datetime

# Windows 控制台默认 GBK，台账标题里有 ↔/★ 等字符会抛 UnicodeEncodeError，
# 打印到一半中断（看起来"门禁挂了"，其实是编码问题）。显式切 UTF-8，保证任何终端都能打完。
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except (AttributeError, ValueError):
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = os.path.join(ROOT, '_todo.json')
ICON = {'open': 'OPEN', 'done': 'done', 'manual': 'MAN ', 'wontfix': 'WONT'}


def load():
    with open(P, encoding='utf-8') as f:
        return json.load(f)


def save(items):
    with open(P, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
        f.write('\n')


def main(argv):
    items = load()
    args = argv[1:]
    if not args:
        for it in items:
            print(f"[{ICON.get(it['status'], it['status'])}] {it['id']}  {it['title']}")
            if it.get('why'):
                print(f"        理由: {it['why']}")
            print(f"        验收: {it.get('verify', '')}")
        n = sum(1 for i in items if i['status'] == 'open')
        print(f"\n共 {len(items)} 条，open = {n}")
        return 1 if n else 0

    cmd = args[0]
    if cmd == '--add':
        spec = args[1]
        tid, title = spec.split('=', 1)
        if any(i['id'] == tid for i in items):
            print(f'{tid} 已存在'); return 1
        items.append({'id': tid, 'title': title, 'status': 'open', 'why': '', 'verify': ''})
        hit = [items[-1]]
    elif cmd in ('--close', '--reopen'):
        spec = args[1]
        tid, _, why = spec.partition('=')
        hit = [i for i in items if i['id'] == tid]
        if not hit:
            print(f'{tid} 不存在'); return 1
        if cmd == '--close':
            hit[0]['status'] = 'wontfix' if why.strip() else 'done'
            hit[0]['why'] = why.strip()
        else:
            hit[0]['status'] = 'open'; hit[0]['why'] = ''
    elif cmd in ('--done', '--verify'):
        # --done  ID="证据"  -> status=done 且写 verify
        # --verify ID="证据" -> 只补/改 verify，不动 status
        spec = args[1]
        tid, _, ev = spec.partition('=')
        hit = [i for i in items if i['id'] == tid]
        if not hit:
            print(f'{tid} 不存在'); return 1
        if not ev.strip():
            print(f'{cmd} {tid}: 证据不能为空（硬规则 3：结论要能指回出处）'); return 1
        hit[0]['verify'] = ev.strip()
        if cmd == '--done':
            hit[0]['status'] = 'done'
            hit[0]['why'] = ''
    else:
        print(__doc__); return 2
    hit[0]['updated'] = datetime.date.today().isoformat()
    save(items)
    print(f'{cmd} {args[1].split("=")[0]} ok')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
