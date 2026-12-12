#!/bin/sh
# 把 nova-gx9 工作区里"可发布"的部分同步到本仓库并推送。
# 用法： sh sync.sh "提交说明"
set -eu
SRC=/d/deepseek-harness/default-workspace/nova-gx9
DST=$(cd "$(dirname "$0")" && pwd)
MSG=${1:-"sync: refresh from workspace"}
python - "$SRC" "$DST" <<'PY'
import sys, pathlib, shutil
SRC=pathlib.Path(sys.argv[1]); DST=pathlib.Path(sys.argv[2])
INC={".c",".h",".S",".s",".py",".sh",".patch",".md",".mk",".txt",".cfg",".json",".ld"}
SKIP={".o",".elf",".bin",".pyc",".su",".dylib",".exe",".log",".dis",".a",".so"}
n=0
for sub in ("port","kit","tests","tools"):
    base=SRC/sub
    if not base.exists(): continue
    for p in base.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in INC or p.suffix.lower() in SKIP: continue
        if "/out/" in p.as_posix() or p.name.endswith(".disasm.txt"): continue
        if p.stat().st_size>300_000: continue
        q=DST/p.relative_to(SRC); q.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,q); n+=1
rd=DST/"reports"; rd.mkdir(exist_ok=True)
for p in (SRC/"reports").glob("*.md"):
    if p.stat().st_size<=300_000: shutil.copy2(p, rd/p.name); n+=1
# 证据文件：预测脚本 / 分析脚本 / 真机日志（都是小文本，是结论的依据）
import glob
for pat, dst in (("out/flight-2026-12-08/*", "evidence/flight"),
                 ("out/osdplane/*", "evidence/osdplane"),
                 ("out/hwlogs/**/*.LOG", "evidence/hwlogs")):
    for f in glob.glob(str(SRC/pat), recursive=True):
        fp = pathlib.Path(f)
        if not fp.is_file(): continue
        if fp.suffix.lower() in SKIP and fp.suffix.lower() != ".log": continue
        if fp.suffix.lower() not in INC and fp.suffix.lower() not in (".log",): continue
        if fp.stat().st_size > 300_000: continue
        q = DST/dst/fp.name; q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, q); n += 1
for f in ("CURRENT.md","verify_all.sh"):
    if (SRC/f).exists(): shutil.copy2(SRC/f, DST/f); n+=1
print(f"  同步 {n} 个文件")
PY
cd "$DST"
git add -A
if git diff --cached --quiet; then
  echo "  没有变化，跳过提交"
else
  git -c user.name="xanderli" -c user.email="xanderli@transemic.com" commit -q -m "$MSG"
  git push origin main 2>&1 | tail -2 | sed 's/^/  /'
fi
git log --oneline | head -1 | sed 's/^/  最新: /'
