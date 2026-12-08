#!/bin/sh
# 用法： GITHUB_TOKEN=ghp_xxx sh push.sh [仓库名]
# 不要把这个 token 写进任何文件；跑完就撤销。
set -eu
TOKEN=${GITHUB_TOKEN:?需要 GITHUB_TOKEN}
NAME=${1:-gx9-nova-menu}
USER=$(curl -sS -H "Authorization: Bearer $TOKEN" https://api.github.com/user | python -c "import sys,json;print(json.load(sys.stdin)['login'])")
echo "  账号: $USER   仓库: $NAME"
curl -sS -o /dev/null -w "  建仓库 HTTP %{http_code}\n" \
  -X POST -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
  https://api.github.com/user/repos \
  -d "{\"name\":\"$NAME\",\"description\":\"NOVA menu on Panasonic DC-GX9 as a RAM-only SD-card payload\",\"private\":false,\"has_issues\":true}"
git remote remove origin 2>/dev/null || true
git remote add origin "https://x-access-token:$TOKEN@github.com/$USER/$NAME.git"
git branch -M main
git push -u origin main 2>&1 | tail -3
git remote set-url origin "https://github.com/$USER/$NAME.git"
echo "  完成: https://github.com/$USER/$NAME"
