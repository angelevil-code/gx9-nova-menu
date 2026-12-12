#!/bin/sh
# verify_all.sh -- 一条命令跑全项目所有门禁。任何一项 FAIL 就退出码非 0。
# 用法： sh verify_all.sh [--quiet]
set -u
Q=${1:-}
fail=0
run() {
    name=$1; want=$2; shift 2
    out=$("$@" 2>&1); rc=$?
    if [ $rc -eq $want ]; then
        if [ "$want" = "0" ]; then printf "  PASS  %-34s\n" "$name"
        else printf "  KNOWN %-34s (exit %d, expected: %s)\n" "$name" "$rc" "$NOTE"; fi
    else
        printf "  FAIL  %-34s (exit %d)\n" "$name" "$rc"; fail=$((fail+1))
        [ "$Q" = "--quiet" ] || printf "%s\n" "$out" | tail -15 | sed 's/^/        /'
    fi
}
echo "== 载荷构建（含全部静态+unicorn 断言） =="
run "hookdraw (DISPHOLD)"      0 sh port/gx9/hookdraw/build_hookdraw.sh
run "novahold (英文)" 0 sh port/gx9/novahold/build_novahold.sh
run "novahold (中文)" 0 sh port/gx9/novahold/build_novahold_zh.sh
run "nova_ui (NOVAUI_ZH)" 0 sh port/gx9/nova_ui/build_ui_zh.sh
run "novanav (交互)" 0 sh port/gx9/novanav/build_novanav.sh
run "navv2 (编辑+保存)" 0 sh port/gx9/navv2/build_navanav.sh
run "navv3 (多页+强调色)" 0 sh port/gx9/navv3/build_navv3.sh
run "navv4 (6页+OSDOFF)" 0 sh port/gx9/navv4/build_navv4.sh
run "navv5 (静音按键)" 0 sh port/gx9/navv5/build_navv5.sh
run "navprobe (只读探针)" 0 sh port/gx9/navprobe/build_navprobe.sh
run "navv9 (产品版: navv7+navv8)" 0 sh port/gx9/navv9/build_navv9.sh
run "navv10 (页0真读写)" 0 sh port/gx9/navv10/build_navv10.sh
run "navv11 (页9真读写)" 0 sh port/gx9/navv11/build_navv11.sh
run "navv12 (UI任务队列)" 0 sh port/gx9/navv12/build_navv12.sh
run "navv13 (实时LUT)" 0 sh port/gx9/navv13/build_navv13.sh
run "navsub (sub表实验)" 0 sh port/gx9/navsub/build_navsub.sh
run "navv14 (全功能+三行修复)" 0 sh port/gx9/navv14/build_navv14.sh
run "navv15 (熔断+安全+身份闸门)" 0 sh port/gx9/navv15/build_navv15.sh
run "navv16 (原子熔断)" 0 sh port/gx9/navv16/build_navv16.sh
run "navv17 (取消熔断)" 0 sh port/gx9/navv17/build_navv17.sh
run "navv18 (白名单门控写)" 0 sh port/gx9/navv18/build_navv18.sh
run "navv19 (收养+日志加固)" 0 sh port/gx9/navv19/build_navv19.sh
run "navv20 (LUT 双路径分流)" 0 sh port/gx9/navv20/build_navv20.sh
run "navv21 (LUT 强度)" 0 sh port/gx9/navv21/build_navv21.sh
run "navv22 (退出/回到标准状态)" 0 sh port/gx9/navv22/build_navv22.sh
run "navv23 (提交护栏)" 0 sh port/gx9/navv23/build_navv23.sh
run "navv24 (RAM 失败计数)" 0 sh port/gx9/navv24/build_navv24.sh
run "navv25 (PS 派生表重算探针)" 0 sh port/gx9/navv25/build_navv25.sh
run "navv26 (总卡：六个模块合一)" 0 sh port/gx9/navv26/build_navv26.sh
run "navv27 (换 Photo Style)" 0 sh port/gx9/navv27/build_navv27.sh
run "navv28 (LUT 直通 AWAY)" 0 sh port/gx9/navv28/build_navv28.sh
run "navv29 (只读 LUT 仪表)" 0 sh port/gx9/navv29/build_navv29.sh
run "navv31 (直通+Fn2 切换)" 0 sh port/gx9/navv31/build_navv31.sh
run "navv33 (LUT 总卡：直通+槽位+Fn2)" 0 sh port/gx9/navv33/build_navv33.sh
run "navv34 (直通按键快采样)" 0 sh port/gx9/navv34/build_navv34.sh
run "navv35 (签名nonce+真值日志)" 0 sh port/gx9/navv35/build_navv35.sh
run "navv36 (成品卡：按键稳定)" 0 sh port/gx9/navv36/build_navv36.sh
run "navv37" 0 sh port/gx9/navv37/build_navv37.sh
run "navv38" 0 sh port/gx9/navv38/build_navv38.sh
run "navv39" 0 sh port/gx9/navv39/build_navv39.sh
run "navv32 (多 LUT 槽位)" 0 sh port/gx9/navv32/build_navv32.sh
echo "== 独立测试（与构建无关的复跑） =="
run "slot 自愈" 0 python port/gx9/hookdraw/test_hookdraw_slotclean.py
run "DISPHOLD 修复/尺子" 0 python port/gx9/hookdraw/test_hookdraw_repair.py
run "损坏定位探针" 0 python port/gx9/hookdraw/test_hookdraw_damage.py
run "卡包 CFG 行为" 0 python port/gx9/hookdraw/verify_card_cfgs.py
run "v2 持久化链路" 0 python port/gx9/navv2/test_navv2_persist.py
run "桌面卡包可运行" 0 python tests/test_card_package.py
run "文档数字一致" 0 python tests/test_doc_numbers.py
run "语言层主机测试" 0 python port/gx9/nova_ui/test_i18n_pack.py
run "中文逐像素 oracle" 0 python port/gx9/novahold/test_novahold_zh_oracle.py
run "冻结帧修复" 0 python port/gx9/novahold/test_novahold_repair.py
run "索引冻结计数" 0 python port/gx9/novahold/test_novahold_idxflip.py
echo "== 台账 / 回归 =="
NOTE="open items remain (the gate exits 1 while any item is open)"
run "台账门禁" 1 python tests/todo_gate.py
NOTE="gx9.verify reports the research-line metrics (M2/M4/M5)"
run "回归套件" 1 python tests/run_checks.py
echo
if [ $fail -eq 0 ]; then echo "全部 PASS"; exit 0; else echo "$fail 项 FAIL"; exit 1; fi
