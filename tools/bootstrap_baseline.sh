#!/bin/sh
# bootstrap_baseline.sh -- 干净克隆后一次性地为每个载荷建立"保护输入"基线。
#
# 为什么需要：每个 port/gx9/navvN/build_navvN.sh 在构建前会把"更早的载荷目录 + repo/"
# 按 path/size/mtime 与 out/protected-before.txt 逐行比对；这些基线是构建产物，
# 不随仓库发布（而且全新克隆里所有文件的 mtime 都是 checkout 时间）。
# 所以在干净克隆里直接构建会被拒绝（设计如此：防止输入被悄悄改掉）。
# 本脚本用与各 build 脚本**完全相同**的 find 表达式生成这些基线。
#
# 用法（仓库根目录）：
#     sh tools/bootstrap_baseline.sh
# 之后即可 sh port/gx9/navvNN/build_navvNN.sh。
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

n=0
for b in port/gx9/navv*/build_navv*.sh; do
  [ -f "$b" ] || continue
  d=$(dirname "$b")
  dirs=$(sed -n 's/^PROTECTED_DIRS="\(.*\)".*/\1/p' "$b" | head -1)
  [ -n "$dirs" ] || { echo "  skip $d（没有 PROTECTED_DIRS）"; continue; }
  mkdir -p "$d/out"
  # 与 build 脚本里的 manifest() 同一表达式
  { for x in $dirs; do
      [ -e "$x" ] || continue
      find "$x" \( -name 'out*' -o -name '__pycache__' \) -prune -o \
           -type f -printf '%p\t%s\t%T@\n'
    done; } | sort > "$d/out/protected-before.txt"
  n=$((n+1))
  echo "  $d/out/protected-before.txt  $(wc -l < "$d/out/protected-before.txt" | tr -d ' ') 行"
done
echo "完成：$n 个基线"
