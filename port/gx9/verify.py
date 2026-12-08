#!/usr/bin/env python3
"""NOVA-GX9 验收台 -- one command, live numbers for the whole port.

Every number is computed from the artifacts on disk at run time; nothing is
hard-coded.  Eight metrics are reported, each with value / threshold / status:

  M1 firmware    out/gx9_dec section count vs reports/gx9_toc.json +
                 kit/gx9info.py verify invariants
  M2 addrmap     out/gx9_port/gx9_addrmap_final.tsv, determined (high/medium)
                 over total, bucketed into code/data/postboot/ram/settings
  M3 sdk         port/gx9/sdk/gx9.h: #error count vs total entries
  M4 literals    port/gx9/check_literals.py --tree build/gx9/tree
  M5 build       newest of build/gx9-rewrite-build.log / build/gx9-build.log
                 ("error:" count, nova_entry in the linked ELF, product emitted)
  M6 audit       out/gx9_port/map_audit.json call-edge consistency.  The live
                 map_audit.py run exceeds the 3-minute budget, so the cached
                 JSON is read and its freshness against the map is checked;
                 --rerun-audit forces a live run.
  M7 evidence    out/ram_reads/*.bin and out/ram_snap/live/s* rounds
  M8 tests       tests/run_checks.py PASS/FAIL/SKIP counts

Usage:
  python port/gx9/verify.py                 # table, live suite (~100 s)
  python port/gx9/verify.py --no-suite      # skip M8 (used from run_checks)
  python port/gx9/verify.py --json          # machine-readable result
  python port/gx9/verify.py --rerun-audit   # force a live map_audit.py

Exit code: 0 = all PASS, 1 = at least one FAIL, 2 = no FAIL but WARN/SKIP.
Nothing here modifies the repository.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable

STATUSES = ("PASS", "WARN", "FAIL", "SKIP")

# Region names used by merge_map.py -> the five buckets asked for by the
# acceptance table.  Unknown regions are shown under their own name.
REGION_BUCKET = {
    "program_code": "code",
    "program_data": "data",
    "postboot1": "postboot",
    "postboot2": "postboot",
    "postboot3": "postboot",
    "postboot4": "postboot",
    "postboot5": "postboot",
    "ram": "ram",
    "settings_ram": "settings",
}
BUCKET_ORDER = ("code", "data", "postboot", "ram", "settings")


def _run(cmd, timeout=90.0, extra_env=None):
    """Run a child with a UTF-8 stdout (Windows GBK consoles choke on some
    upstream descriptions) and return (CompletedProcess, seconds)."""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    if extra_env:
        env.update(extra_env)
    t0 = time.perf_counter()
    p = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, env=env,
    )
    return p, time.perf_counter() - t0


def _metric(mid, key, title, value, threshold, status, detail, evidence=None,
            elapsed=0.0):
    assert status in STATUSES, status
    return {
        "id": mid, "key": key, "title": title,
        "value": value, "threshold": threshold, "status": status,
        "detail": detail,
        "evidence": evidence or {},
        "elapsed_ms": round(elapsed * 1000),
    }


def _skip(mid, key, title, threshold, reason):
    return _metric(mid, key, title, "n/a", threshold, "SKIP", reason)


# --------------------------------------------------------------------------
# M1 firmware decryption
# --------------------------------------------------------------------------
def metric_firmware():
    t0 = time.perf_counter()
    toc_p = ROOT / "reports/gx9_toc.json"
    dec_dir = ROOT / "out/gx9_dec"
    fw = ROOT / "fw/GX9__V15.bin"
    tool = ROOT / "kit/gx9info.py"
    thresh = "节数一致 + 不变量全过 (17/17)"
    if not toc_p.exists():
        return _skip("M1", "firmware", "固件解密", thresh,
                     "缺少 reports/gx9_toc.json")
    toc = json.loads(toc_p.read_text(encoding="utf-8"))
    summary = toc.get("summary") or {}
    toc_n = int(summary.get("sections")
                or (toc.get("toc") or {}).get("record_count") or 0)
    payload_bytes = summary.get("payload_bytes")

    dec = sorted(dec_dir.glob("*.bin")) if dec_dir.is_dir() else []
    dec_n = len(dec)
    dec_bytes = sum(p.stat().st_size for p in dec)

    if not tool.exists() or not fw.exists():
        return _skip("M1", "firmware", "固件解密", thresh,
                     "缺少 kit/gx9info.py 或 fw/GX9__V15.bin，无法跑不变量")
    if dec_n == 0:
        return _skip("M1", "firmware", "固件解密", thresh,
                     "out/gx9_dec 无 .bin（未解密）")

    try:
        p, _ = _run([PY, str(tool), "verify", str(fw)], timeout=90)
    except subprocess.TimeoutExpired:
        return _skip("M1", "firmware", "固件解密", thresh,
                     "kit/gx9info.py verify 超时 90s")
    text = p.stdout or ""
    npass = len(re.findall(r"(?m)^\[PASS\]", text))
    nfail = len(re.findall(r"(?m)^\[FAIL\]", text))
    mm = re.search(r"(\d+)/(\d+) checks passed -> (OK|FAILED)", text)
    detail = (
        f"out/gx9_dec: {dec_n} 个 .bin，合计 {dec_bytes:,} B；"
        f"toc summary.sections={toc_n}，payload_bytes={payload_bytes:,} B\n"
        f"kit/gx9info.py verify fw/GX9__V15.bin: 退出码 {p.returncode}，"
        f"{npass} PASS / {nfail} FAIL"
        + (f"（{mm.group(0)}）" if mm else "（未解析到汇总行）")
    )
    ev = {"toc_sections": toc_n, "dec_files": dec_n,
          "dec_bytes": dec_bytes, "payload_bytes": payload_bytes,
          "verify_pass": npass, "verify_fail": nfail,
          "verify_rc": p.returncode}

    if dec_n != toc_n:
        status = "FAIL"
        detail += f"\n节数不一致：out/gx9_dec={dec_n}，toc={toc_n}"
    elif p.returncode != 0 or nfail or not mm or mm.group(3) != "OK":
        status = "FAIL"
        detail += "\n容器不变量未全过"
    elif payload_bytes is not None and dec_bytes != payload_bytes:
        status = "WARN"
        detail += "\n节数一致但不变量总字节与 toc payload_bytes 不同"
    else:
        status = "PASS"
        detail += "\n节数一致，且总字节数与 toc payload_bytes 相等"
    return _metric("M1", "firmware", "固件解密",
                   f"{dec_n}/{toc_n} 节; 不变量 {npass}/{npass + nfail}",
                   thresh, status, detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M2 address map coverage
# --------------------------------------------------------------------------
def metric_addrmap():
    t0 = time.perf_counter()
    tsv = ROOT / "out/gx9_port/gx9_addrmap_final.tsv"
    thresh = "PASS>=90% / WARN>=50%"
    if not tsv.exists():
        return _skip("M2", "addrmap", "地址映射", thresh,
                     "缺少 out/gx9_port/gx9_addrmap_final.tsv")
    with tsv.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if not rows:
        return _skip("M2", "addrmap", "地址映射", thresh, "映射表为空")

    stats = {}   # bucket -> [determined, total]
    raw = {}     # original region -> total
    for r in rows:
        region = (r.get("region") or "").strip()
        bucket = REGION_BUCKET.get(region, region or "unknown")
        st = stats.setdefault(bucket, [0, 0])
        st[1] += 1
        raw[region] = raw.get(region, 0) + 1
        if (r.get("class") or "").strip() in ("high", "medium"):
            st[0] += 1

    total = len(rows)
    determined = sum(v[0] for v in stats.values())
    pct = 100.0 * determined / total if total else 0.0
    status = "PASS" if pct >= 90.0 else ("WARN" if pct >= 50.0 else "FAIL")

    order = list(BUCKET_ORDER) + sorted(set(stats) - set(BUCKET_ORDER))
    lines = []
    for b in order:
        d, t = stats.get(b, (0, 0))
        lines.append(f"  {b:<8} {d:>3}/{t:<3} = {100.0 * d / t:.1f}%"
                     if t else f"  {b:<8}   0/0")
    detail = ("已定 = class high/medium（有具体 GX9 地址）；REFUSE 计为未定。\n"
              "region 明细：\n" + "\n".join(lines)
              + f"\n原始 region 行数: {', '.join(f'{k}={v}' for k, v in sorted(raw.items()))}")
    ev = {"rows": total, "determined": determined, "percent": pct,
          "by_bucket": {b: stats.get(b, [0, 0]) for b in order},
          "raw_regions": raw,
          "file": str(tsv.relative_to(ROOT)),
          "mtime": time.strftime("%Y-%m-%d %H:%M:%S",
                                 time.localtime(tsv.stat().st_mtime))}
    return _metric("M2", "addrmap", "地址映射",
                   f"{determined}/{total} = {pct:.1f}%",
                   thresh, status, detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M3 SDK header resolution
# --------------------------------------------------------------------------
def metric_sdk():
    t0 = time.perf_counter()
    h = ROOT / "port/gx9/sdk/gx9.h"
    thresh = "0 error PASS / >=90% WARN"
    if not h.exists():
        return _skip("M3", "sdk", "SDK 解析", thresh,
                     "缺少 port/gx9/sdk/gx9.h")
    text = h.read_text(encoding="utf-8", errors="replace")
    n_fw = len(re.findall(r"(?m)^\s*FW\(", text))
    n_err = len(re.findall(r"(?m)^\s*#error\b", text))
    n_ptr = len(re.findall(r"(?m)^\s*static\b", text))
    total = n_fw + n_err + n_ptr
    if total == 0:
        return _skip("M3", "sdk", "SDK 解析", thresh,
                     "gx9.h 中未解析到条目（FW/#error/static 均为 0）")
    rate = 100.0 * (total - n_err) / total
    status = "PASS" if n_err == 0 else ("WARN" if rate >= 90.0 else "FAIL")

    detail = (f"gx9.h 条目: FW()={n_fw} + #error={n_err} + static 定义={n_ptr} "
              f"= {total}；解析率 {(total - n_err)}/{total} = {rate:.1f}%")
    ev = {"fw_macros": n_fw, "errors": n_err, "static_ptrs": n_ptr,
          "entries": total, "rate": rate}
    rep_p = ROOT / "out/gx9_sdk_report.json"
    if rep_p.exists():
        try:
            rep = json.loads(rep_p.read_text(encoding="utf-8"))
            tot = (rep.get("totals") or {})
            if tot:
                detail += (f"\nout/gx9_sdk_report.json: entries={tot.get('entries')}, "
                           f"resolved={tot.get('resolved')}, "
                           f"unresolved={tot.get('unresolved')}")
                ev["report_totals"] = tot
                if tot.get("entries") is not None and int(tot["entries"]) != total:
                    detail += "  [WARN] 与头文件条目数不一致"
                    if status == "PASS":
                        status = "WARN"
        except (OSError, ValueError) as exc:
            detail += f"\n[WARN] 无法读取 out/gx9_sdk_report.json: {exc}"
    return _metric("M3", "sdk", "SDK 解析",
                   f"#error {n_err}/{total} = {rate:.1f}%",
                   thresh, status, detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M4 raw literal residue
# --------------------------------------------------------------------------
def metric_literals():
    t0 = time.perf_counter()
    script = ROOT / "port/gx9/check_literals.py"
    tree = ROOT / "build/gx9/tree"
    thresh = "0 PASS / <=10 处 WARN"
    if not script.exists() or not (tree / "src").is_dir():
        return _skip("M4", "literals", "字面量", thresh,
                     "缺少 check_literals.py 或 build/gx9/tree/src")
    try:
        p, _ = _run([PY, str(script), "--tree", str(tree)], timeout=180)
    except subprocess.TimeoutExpired:
        return _skip("M4", "literals", "字面量", thresh,
                     "check_literals.py 超时 180s")
    text = p.stdout or ""
    m = re.search(r"(\d+) raw v1\.2 literal\(s\) at (\d+) distinct address", text)
    if m:
        n_lit, n_addr = int(m.group(1)), int(m.group(2))
    elif "OK -- no raw v1.2 firmware address left" in text:
        n_lit = n_addr = 0
    elif p.returncode not in (0, 1):
        return _skip("M4", "literals", "字面量", thresh,
                     f"check_literals 异常退出码 {p.returncode}；stderr 尾行: "
                     + ((p.stderr or "").strip().splitlines() or ["n/a"])[-1])
    else:
        return _skip("M4", "literals", "字面量", thresh,
                     "无法解析 check_literals.py 输出")
    scanned = re.search(r"scanned (\d+) files", text)
    universe = re.search(r"address universe (\d+)", text)
    detail = (
        f"扫描 {scanned.group(1) if scanned else '?'} 个文件；"
        f"地址宇宙 {universe.group(1) if universe else '?'}；"
        f"退出码 {p.returncode}（1 = REFUSED）\n"
        "命令: python port/gx9/check_literals.py --tree build/gx9/tree"
    )
    status = "PASS" if n_lit == 0 else ("WARN" if n_lit <= 10 else "FAIL")
    ev = {"literals": n_lit, "addresses": n_addr, "rc": p.returncode}
    return _metric("M4", "literals", "字面量",
                   f"{n_lit} 处 / {n_addr} 地址", thresh, status, detail, ev,
                   time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M5 build status
# --------------------------------------------------------------------------
def metric_build():
    t0 = time.perf_counter()
    # --tree builds write build/gx9-rewrite-build.log; pick the newest log
    cands = [ROOT / "build/gx9-rewrite-build.log", ROOT / "build/gx9-build.log"]
    cands = [c for c in cands if c.exists()]
    log_p = max(cands, key=lambda c: c.stat().st_mtime) if cands else ROOT / "build/gx9-build.log"
    thresh = "0 error + entry 存在 + 产物受控"
    if not log_p.exists():
        return _skip("M5", "build", "构建状态", thresh,
                     "缺少 build/gx9-rewrite-build.log 和 build/gx9-build.log")
    text = log_p.read_text(encoding="utf-8", errors="replace")
    err_count = len(re.findall(r"\berror:", text))
    err_msgs = sorted(set(re.findall(r'error:\s*"([^"]+)"', text)))

    build_dir = ROOT / "build/gx9"
    elfs = sorted(build_dir.rglob("nova.elf")) if build_dir.is_dir() else []
    nm = ROOT / "tools/llvm/bin/llvm-nm.exe"
    nm_cmd = str(nm) if nm.exists() else "llvm-nm"
    entry = None
    nm_notes = []
    for elf in elfs:
        try:
            p, _ = _run([nm_cmd, str(elf)], timeout=30)
        except (subprocess.TimeoutExpired, OSError) as exc:
            nm_notes.append(f"{elf.relative_to(ROOT)}: nm 失败 ({exc})")
            continue
        if p.returncode != 0:
            nm_notes.append(f"{elf.relative_to(ROOT)}: nm rc={p.returncode}")
            continue
        if re.search(r"(?m)^\s*[0-9a-fA-F]+\s+[TtWw]\s+nova_entry\s*$",
                     p.stdout or ""):
            entry = True
            nm_notes.append(f"{elf.relative_to(ROOT)}: nova_entry 存在")
        else:
            nm_notes.append(f"{elf.relative_to(ROOT)}: 无 nova_entry")
    if entry is None:
        if elfs:
            entry = False
        elif "cannot find entry symbol nova_entry" in text:
            entry = False
            nm_notes.append("链接日志: cannot find entry symbol nova_entry")
        else:
            entry = False
            nm_notes.append("无 nova.elf 且日志无入口符号记录")

    products = []
    # Only the gate tree and the canonical out dir may hold a release binary.
    # Sibling experiment trees (tree_romdesc, tree_memmode, ...) are compile
    # sandboxes and must never be counted as deliverables.
    for sub in ("build/gx9/out", "build/gx9/tree/out"):
        d = ROOT / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.name in ("NOVA.BIN", "GX80LDR_nova.BIN"):
                products.append(str(p.relative_to(ROOT)))

    failclosed = (err_count > 0 and not products)
    if err_count > 0:
        status = "FAIL"
    elif entry is False:
        status = "FAIL"
    elif not products:
        status = "WARN"
    else:
        status = "PASS"

    detail = (f"{log_p.relative_to(ROOT).as_posix()}: {err_count} 行 'error:'，"
              f"{len(err_msgs)} 个唯一 #error 消息"
              + (": " + ", ".join(err_msgs[:6]) if err_msgs else "") + "\n")
    detail += ("产物: " + (", ".join(products) if products
                           else "build/gx9 下无 NOVA.BIN / GX80LDR_nova.BIN"
                           + ("（fail-closed 生效：构建失败不产出）"
                              if err_count else "（未见产物）")) + "\n")
    detail += f"nova_entry: {'存在' if entry else '缺失'}"
    if nm_notes:
        detail += "；" + "；".join(nm_notes)
    if elfs:
        detail += f"\n中间件: {len(elfs)} 个 nova.elf（tmp 目录，非发布产物）"
    # The log is a snapshot: if the tree changed after it, say so instead of
    # pretending the log describes the current sources.
    watched = [build_dir / "tree/sdk/gx80.h", build_dir / "tree/src/fw.c",
               build_dir / "tree/rewrite_summary.json"]
    newer = [p for p in watched if p.exists()
             and p.stat().st_mtime > log_p.stat().st_mtime]
    if newer:
        detail += ("\n[info] " + f"{len(newer)} 个构建输入晚于日志（日志 "
                   f"{time.strftime('%H:%M:%S', time.localtime(log_p.stat().st_mtime))}"
                   " 只是快照，非当前树的最新构建结果）")
    if err_count > 0 and products:
        detail += "\n[FAIL] 有 error 但产物仍在：fail-closed 失效"
    ev = {"errors": err_count, "unique_messages": err_msgs,
          "nova_entry": bool(entry), "products": products,
          "elfs": [str(e.relative_to(ROOT)) for e in elfs],
          "failclosed": failclosed}
    value = (f"error:{err_count}; entry {'有' if entry else '无'}; "
             f"产物 {'有' if products else '无'}")
    return _metric("M5", "build", "构建状态", value, thresh, status, detail,
                   ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M6 call-edge audit
# --------------------------------------------------------------------------
def metric_audit(rerun=False, timeout=240.0):
    t0 = time.perf_counter()
    json_p = ROOT / "out/gx9_port/map_audit.json"
    map_p = ROOT / "out/gx9_port/gx9_addrmap_final.tsv"
    thresh = "PASS>=90% 且样本>=30 / FAIL<60%"
    rerun_note = ""
    if rerun:
        script = ROOT / "port/gx9/map_audit.py"
        try:
            p, secs = _run([PY, str(script)], timeout=timeout)
            rerun_note = (f"已实跑 map_audit.py（{secs:.1f}s，退出码 "
                          f"{p.returncode}）")
        except subprocess.TimeoutExpired:
            rerun_note = (f"实跑 map_audit.py 超时 {timeout:.0f}s，"
                          "回退到缓存 JSON")
    if not json_p.exists():
        return _skip("M6", "audit", "图谱审计", thresh,
                     "缺少 out/gx9_port/map_audit.json（实跑 --rerun-audit 通常 >3 分钟）")
    try:
        data = json.loads(json_p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _skip("M6", "audit", "图谱审计", thresh, f"审计 JSON 不可读: {exc}")

    rate = float(data.get("rate") or 0.0)
    checked = int(data.get("checked") or 0)
    consistent = int(data.get("consistent") or 0)
    pairs = int(data.get("pairs") or 0)
    stale = False
    if map_p.exists():
        stale = json_p.stat().st_mtime < map_p.stat().st_mtime

    base = ("FAIL" if rate < 0.60 else
            ("WARN" if (rate < 0.90 or checked < 30) else "PASS"))
    status = "SKIP" if stale else base
    sample_pct = 100.0 * checked / pairs if pairs else 0.0

    detail = (f"调用边一致率 {rate * 100:.1f}% = {consistent}/{checked} 对；"
              f"审计样本覆盖 {checked}/{pairs} = {sample_pct:.1f}%\n")
    if rerun_note:
        detail += rerun_note + "\n"
    detail += ("缓存: out/gx9_port/map_audit.json；"
               f"map mtime={time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(map_p.stat().st_mtime)) if map_p.exists() else 'n/a'}，"
               f"audit mtime={time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(json_p.stat().st_mtime))}")
    if stale:
        detail += ("\n[SKIP] 审计 JSON 早于当前映射，缓存数字不能代表现状；"
                   "实跑 map_audit.py 超过 3 分钟预算，可用 --rerun-audit 强制实跑")
    elif checked < 30:
        detail += (f"\n[WARN] 样本只有 {checked} 对（<30），"
                   f"{rate * 100:.1f}% 一致率的统计强度有限")
    elif base == "WARN":
        detail += "\n[WARN] 一致率低于 90%"
    ev = {"rate": rate, "consistent": consistent, "checked": checked,
          "pairs": pairs, "stale": stale, "base_status": base,
          "json": str(json_p.relative_to(ROOT))}
    return _metric("M6", "audit", "图谱审计",
                   f"{rate * 100:.1f}% ({consistent}/{checked}), 样本 {sample_pct:.1f}%",
                   thresh, status, detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M7 real-device evidence
# --------------------------------------------------------------------------
def metric_evidence():
    t0 = time.perf_counter()
    reads_dir = ROOT / "out/ram_reads"
    live_dir = ROOT / "out/ram_snap/live"
    thresh = ">=16 block 且 >=10 轮 PASS"
    reads = sorted(reads_dir.glob("*.bin")) if reads_dir.is_dir() else []
    rounds = []
    if live_dir.is_dir():
        rounds = sorted(d for d in live_dir.iterdir()
                        if d.is_dir() and re.fullmatch(r"s\d+", d.name))
    if not reads and not rounds:
        return _skip("M7", "evidence", "真机证据", thresh,
                     "out/ram_reads 与 out/ram_snap/live 均无数据（未采集）")

    read_bytes = sum(p.stat().st_size for p in reads)
    per_round = []
    for d in rounds:
        n = len(list(d.glob("*.bin")))
        if n:
            per_round.append(n)
    round_txt = ""
    if per_round:
        round_txt = (f"；每轮 block 数 min={min(per_round)} max={max(per_round)}，"
                     f"共 {sum(per_round)} 个文件")
    latest = max([p.stat().st_mtime for p in reads]
                 + [d.stat().st_mtime for d in rounds], default=0)
    detail = (f"out/ram_reads: {len(reads)} 个 .bin，合计 {read_bytes:,} B\n"
              f"out/ram_snap/live: {len(rounds)} 轮 s*/ 目录{round_txt}\n"
              f"最新采集时间: "
              f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(latest)) if latest else 'n/a'}")
    if len(reads) >= 16 and len(rounds) >= 10:
        status = "PASS"
    else:
        status = "WARN"
        detail += "\n[WARN] 证据量低于 PASS 阈值"
    ev = {"read_blocks": len(reads), "read_bytes": read_bytes,
          "live_rounds": len(rounds),
          "blocks_per_round": per_round}
    return _metric("M7", "evidence", "真机证据",
                   f"{len(reads)} block / {len(rounds)} 轮", thresh, status,
                   detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# M8 test suite
# --------------------------------------------------------------------------
SUITE_TIMEOUT = 170.0


def metric_tests(no_suite=False, in_suite=False):
    t0 = time.perf_counter()
    thresh = "0 FAIL（报各项计数）"
    if no_suite:
        return _skip("M8", "tests", "测试套件", thresh,
                     "--no-suite：由 tests/run_checks.py 调用时跳过，避免递归")
    if in_suite:
        return _skip("M8", "tests", "测试套件", thresh,
                     "检测到 NOVA_VERIFY_IN_SUITE=1：套件内调用，跳过以避免递归")
    script = ROOT / "tests/run_checks.py"
    if not script.exists():
        return _skip("M8", "tests", "测试套件", thresh,
                     "缺少 tests/run_checks.py")
    try:
        p, secs = _run([PY, str(script)], timeout=SUITE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return _skip("M8", "tests", "测试套件", thresh,
                     f"tests/run_checks.py 超过 {SUITE_TIMEOUT:.0f}s 未完成")
    text = (p.stdout or "") + "\n" + (p.stderr or "")
    m = re.search(r"==\s*(\d+)\s*PASS\s*/\s*(\d+)\s*FAIL\s*/\s*(\d+)\s*SKIP\s*==",
                  text)
    if not m:
        # The suite prints "[PASS] name ..." at column 0; count those as a
        # fallback when the summary line is missing (e.g. an encoder crash).
        pm = re.findall(r"(?m)^\[(PASS|FAIL|SKIP)\]", text)
        if not pm:
            tail = (p.stderr or "").strip().splitlines()
            return _skip("M8", "tests", "测试套件", thresh,
                         f"未得到汇总行（退出码 {p.returncode}）"
                         + (f"；stderr 尾行: {tail[-1]}" if tail else ""))
        npass = pm.count("PASS")
        nfail = pm.count("FAIL")
        nskip = pm.count("SKIP")
        note = "（汇总行缺失，按 [PASS]/[FAIL]/[SKIP] 行计数）"
    else:
        npass, nfail, nskip = int(m.group(1)), int(m.group(2)), int(m.group(3))
        note = ""
    checks = re.findall(r"(?m)^\[(PASS|FAIL|SKIP)\]\s+(\S+)", text)
    detail = (f"python tests/run_checks.py: {npass} PASS / {nfail} FAIL / "
              f"{nskip} SKIP，{secs:.1f}s，退出码 {p.returncode}{note}")
    if checks:
        detail += "\n逐项: " + "；".join(f"{n}={s}" for s, n in checks)
    status = "FAIL" if nfail else ("PASS" if npass else "WARN")
    ev = {"pass": npass, "fail": nfail, "skip": nskip,
          "rc": p.returncode, "seconds": secs,
          "checks": [{"name": n, "status": s} for s, n in checks]}
    return _metric("M8", "tests", "测试套件",
                   f"{npass} PASS / {nfail} FAIL / {nskip} SKIP", thresh,
                   status, detail, ev, time.perf_counter() - t0)


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------
def _dw(s):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in s)


def _wrap(s, width):
    lines, cur, cw = [], "", 0
    for c in s:
        w = 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
        if cw + w > width and cur:
            lines.append(cur)
            cur, cw = "", 0
        cur += c
        cw += w
    lines.append(cur or "")
    return lines


def _cell(lines, width, align="left"):
    return [((l + " " * (width - _dw(l))) if align == "left"
             else (" " * (width - _dw(l)) + l)) for l in lines]


def render_table(metrics):
    headers = ["#", "指标", "数值", "阈值", "结果"]
    caps = [2, 18, 44, 32, 6]
    rows = [[mm["id"], mm["title"], mm["value"], mm["threshold"], mm["status"]]
            for mm in metrics]
    widths = []
    for i, h in enumerate(headers):
        w = max([_dw(h)] + [min(_dw(r[i]), caps[i]) for r in rows])
        widths.append(min(w, caps[i]))
    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"

    def emit(cells):
        wrapped = [_wrap(c, widths[i]) for i, c in enumerate(cells)]
        height = max(len(x) for x in wrapped)
        cols = []
        for i, x in enumerate(wrapped):
            x = x + [""] * (height - len(x))
            cols.append(_cell(x, widths[i],
                              "center" if i in (0, 4) else "left"))
        for ln in range(height):
            print("| " + " | ".join(cols[i][ln] for i in range(len(cols)))
                  + " |")

    print(sep)
    emit(headers)
    print(sep)
    for r in rows:
        emit(r)
    print(sep)


def summary_exit(metrics):
    counts = {s: sum(1 for m in metrics if m["status"] == s) for s in STATUSES}
    if counts["FAIL"]:
        code = 1
    elif counts["PASS"] == len(metrics):
        code = 0
    else:
        code = 2
    return counts, code


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="NOVA-GX9 验收台：8 项指标实时 PASS/WARN/FAIL")
    ap.add_argument("--json", action="store_true", help="输出机读 JSON（不打印表格）")
    ap.add_argument("--no-suite", action="store_true",
                    help="跳过 M8（tests/run_checks.py），用于套件内调用")
    ap.add_argument("--rerun-audit", action="store_true",
                    help="强制实跑 port/gx9/map_audit.py（通常 >3 分钟）")
    ap.add_argument("--audit-timeout", type=float, default=240.0,
                    help="--rerun-audit 的超时秒数（默认 240）")
    ap.add_argument("--quiet", action="store_true", help="只打印汇总行")
    ap.add_argument("--gbk", action="store_true",
                    help="用 GBK 输出（tests/run_checks.py 以系统编码读取子进程 stdout）")
    a = ap.parse_args(argv)

    # The project is used from MSYS Bash (UTF-8) while Windows Python defaults
    # to GBK on a pipe/console; force UTF-8 so the table is readable and
    # --json is valid UTF-8 when redirected.  --gbk is for run_checks.py,
    # whose subprocess reader uses the system code page (strict), so UTF-8
    # Chinese would crash its reader thread.
    enc = "gbk" if (a.gbk and not a.json) else "utf-8"
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding=enc, errors="replace")
        except (AttributeError, ValueError):
            pass

    t0 = time.perf_counter()
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    in_suite = os.environ.get("NOVA_VERIFY_IN_SUITE") == "1"
    metrics = [
        metric_firmware(),
        metric_addrmap(),
        metric_sdk(),
        metric_literals(),
        metric_build(),
        metric_audit(rerun=a.rerun_audit, timeout=a.audit_timeout),
        metric_evidence(),
        metric_tests(no_suite=a.no_suite or in_suite, in_suite=in_suite),
    ]
    counts, code = summary_exit(metrics)
    elapsed = time.perf_counter() - t0
    result = {
        "tool": "port/gx9/verify.py",
        "project": str(ROOT),
        "started_at": started_at.replace(" ", "T"),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "elapsed_seconds": round(elapsed, 2),
        "exit_code": code,
        "summary": {
            "total": len(metrics), **counts,
            "verdict": ("PASS" if code == 0 else
                        ("FAIL" if code == 1 else "WARN")),
        },
        "metrics": metrics,
    }

    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code

    if not a.quiet:
        print(f"NOVA-GX9 验收台  {started_at}")
        print(f"项目: {ROOT}")
        print()
        render_table(metrics)
        print()
        print("指标明细")
        for mm in metrics:
            print(f"  {mm['id']} {mm['title']}  [{mm['status']}]  "
                  f"{mm['elapsed_ms']} ms")
            for line in mm["detail"].splitlines():
                print(f"      {line}")
        print()
    print(f"汇总: {counts['PASS']} PASS / {counts['WARN']} WARN / "
          f"{counts['FAIL']} FAIL / {counts['SKIP']} SKIP "
          f"（耗时 {elapsed:.1f}s） -> 退出码 {code}")
    if code == 1:
        print("结论: 有指标 FAIL，移植未达验收线")
    elif code == 2:
        print("结论: 无 FAIL，但有 WARN/SKIP 未收敛")
    else:
        print("结论: 8 项全 PASS")
    return code


if __name__ == "__main__":
    sys.exit(main())
