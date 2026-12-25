#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""台账核账（唯一可信的"台账有没有在骗自己"动作）。

用法：
    python scripts/ledger_audit.py [台账路径]
    python scripts/ledger_audit.py --self-test

为什么单独成一个脚本（2026-11-29，治 S5-52/S5-53）：
  · 原来的核账是**文档里的一行 awk + grep**，实测三次翻车：
    ①正则 `[A-Z]{0,3}[0-9]` **不认连字符** ⇒ `AEC-19`/`S5-01`/`ALN-终` 全漏，
      实测旧正则数出 73 条、实际 267 条 —— 而 73 恰好接近"已办结"的期望值，
      正是 BA2 那句「假绿最危险的形态，是它给的数正好是你期望的数」。
    ②待办只数字面 `⏳ 未修`，而状态口径**六档**不限定后缀 ⇒ `⏳ 待发版`/`⏳ 待处理` 全漏、待办恒为 0。
    ③想改这两处，得同时改文档里两行 shell 和 snapshot 里的一个正则 —— **同一份逻辑三处记**，
      改一处漏两处（判据 4 的教科书形态）。
  ⇒ 收成**一个脚本**：文档只写"跑它"，snapshot 从它 import。逻辑只有一处。

区间口径（不许改）：只认「## …总表」这节的开头，遇到下一个 `## ` 就停。
  为什么不能绑结束节名：作者台账总表后面是「一·补／二」，模板后面是「二 已办结」——绑哪个都会错一边。
  为什么必须锚 `^## `：不锚会匹配到本节代码块里这条命令自身，区间从命令行重新打开。
"""
import io
import os
import re
import sys

# 条目编号：A1 / CE10 / PUB6-c / TRACE1 / AEC-19 / S5-01 / ALN-终 / ①-⑳
ENTRY = re.compile(r"^\|\s*(?:\*\*)?([A-Z]{1,6}[-\w\u4e00-\u9fff]*|[\u2460-\u2473\u3251-\u325f])(?:\*\*)?\s*\|")
# 状态列以 ⏳ 开头（含 ⏳ 未修 / ⏳ 待发版 / ⏳ 待处理 / 裸 ⏳）
PENDING = re.compile(r"^[^|]*\|[^|]*\|[^|]*\|[^|]*\|\s*⏳")


def total_rows(text):
    """总表条目数（按区间 + ENTRY 正则）。"""
    out = []
    on = False
    for ln in text.splitlines():
        if ln.startswith("## ") and "总表" in ln:
            on = True
            continue
        if on and ln.startswith("## "):
            break
        if on and ln.startswith("|"):
            if ln.strip() == "|":
                continue
            if ln.startswith("| # |") or re.match(r"^\|\s*-{2,}", ln):
                continue
            out.append(ln)
    return out


def count(rows):
    """返回 (总条目, 待办, 无编号但有状态的行)."""
    n_entries = sum(1 for ln in rows if ENTRY.match(ln))
    n_partial = 0
    n_pending = 0
    no_id = 0
    for ln in rows:
        # 状态列判：按 | 切开，找"第一个以 ⏳ 开头的格"
        cells = [c.strip() for c in ln.split("|")]
        # ★ 2026-11-29（治 S5-18）：`◐ 部分修` **不算待办、也不算已结**——单独报一项。
        is_pending = any(c.startswith("⏳") for c in cells)
        is_partial = any(c.startswith("◐") for c in cells)
        if is_partial:
            n_partial += 1
        has_id = bool(ENTRY.match(ln))
        if is_pending:
            n_pending += 1
        if not has_id:
            no_id += 1
    return n_entries, n_pending, no_id, n_partial  # ★ 2026-11-29 加第4项（治 S5-18 的 ◐ 部分修）


def audit(path):
    text = io.open(path, encoding="utf-8").read()
    rows = total_rows(text)
    n_e, n_p, n_no, n_pa = count(rows)
    print("=" * 66)
    print("台账核账：%s" % os.path.abspath(path))
    print("=" * 66)
    print("  总表条目                %d" % n_e)
    print("  待办（状态列 ⏳ 开头）  %d" % n_p)
    print("  部分修（◐，既非待办也非已结） %d" % n_pa)
    print("  无编号的表格行          %d%s" % (n_no, "  ← 若 >0，看看是不是漏了编号" if n_no else ""))
    if n_p and n_e and n_p > n_e:
        print("  ⚠ 待办比总条目还多 —— 计数逻辑坏了，别信本行")
    print()
    print("  ★ 核账不是「再确认一遍」，是**唯一能证明台账没在骗自己的动作**。")
    print("  ★ 但本脚本只数行，不判内容对不对；也不保证没漏数（正则外的编号形态会漏）。")
    # ★ 2026-12-20 第7道判据2 修：旧版把「没找到总表节」当成「0 条待办」返回 rc=0，
    #   实测两份 aligner 台账（40+ 条、28 条 ⏳）因标题不含「总表」被数成 0 行却报干净——
    #   **用 0 行冒充核过账，是假绿**。读不到/没有总表节一律红，不许静默通过。
    if n_e == 0:
        sys.stderr.write("  ✗ 总表条目 0 —— 要么没有「## …总表」节，要么编号正则没匹配到。"
                         "**0 行不代表台账干净，代表没核到**；rc=2。\n")
        return 2
    return 0


def self_test():
    """证伪：造一个已知答案的小台账，数错就红。"""
    # ★ 2026-12-20：0 行必须红（audit 新增 rc=2）。单列一节，用 audit() 实测退出码，
    #   不靠 count() 的返回值猜——否则"数成 0"和"核过账"又混成一件。
    import tempfile
    fd, zero = tempfile.mkstemp(suffix=".md")
    os.write(fd, "# 台账\n正文里没有「## …总表」节。\n".encode("utf-8"))
    os.close(fd)
    try:
        import io as _io
        _old = sys.stdout
        sys.stdout = _io.StringIO()
        try:
            zero_rc = audit(zero)
        finally:
            sys.stdout = _old
        print("  %s 0 行须红：无总表节 ⇒ audit rc=%d（期望 2）"
              % ("✓" if zero_rc == 2 else "✗", zero_rc))
        if zero_rc != 2:
            print("  结论：**证伪失败** —— 0 行仍 rc=0，假绿未修。")
            return 1
    finally:
        os.unlink(zero)

    cases = [
        # (台账正文, 期望条目, 期望待办, 期望◐部分修)
        ("## 一 总表\n| # | 发现 | 思路 | 状态 | 文件 |\n|---|---|---|---|---|\n"
         "| **AEC-19** | x | y | ⏳ 待发版 | z |\n| **S5-01** | x | y | ✅ 已修 | z |\n", 2, 1, 0),
        ("## 一 总表\n| **ALN-终** | x | y | ⏳ | z |\n", 1, 1, 0),
        ("## 一 总表\n| **PUB6-c** | x | y | ❌ 误报 | z |\n| **TRACE1** | x | y | ⏸ 待裁 | z |\n", 2, 0, 0),
        ("## 一 总表\n| 1 | x | y | ⏳ 未修 | z |\n", 0, 1, 0),  # 裸数字不带字母：本包不用，但应被算作"无编号"
        ("## 一 总表\n| **S5-33** | x | y | ◐ 部分修 | z |\n", 1, 0, 1),  # ★ ◐ 既不算待办也不算已结（S5-18）
    ]
    bad = 0
    # ★★★ 2026-11-29 上架前自检（R2-10，第6脑实测）修：
    #   原来 `ok = (e==exp_e and p==exp_p)` —— **pa 从不进断言**。
    #   实测：把 `is_partial = any(...)` 改成 `is_partial = False`（◐ 识别没了），
    #   5 个用例仍全 ✓、rc=0，连提示行都消失 ⇒ 第六档可被一行抹掉且无人察觉。
    #   ⇒ 用例改成四元组 (txt, exp_e, exp_p, exp_pa)，pa 必须断言。
    for i, (txt, exp_e, exp_p, exp_pa) in enumerate(cases, 1):
        rows = total_rows(txt)
        e, p, _, pa = count(rows)
        ok = (e == exp_e and p == exp_p and pa == exp_pa)
        print("  %s 用例%d：条目 %d/%d、待办 %d/%d、◐ %d/%d"
              % ("✓" if ok else "✗", i, e, exp_e, p, exp_p, pa, exp_pa))
        bad += 0 if ok else 1
    print("  结论：%d 项如预期、%d 项不符。" % (len(cases) - bad, bad))
    print("  ★ 造红可用：任一用例不符 ⇒ rc=1（**自检失败不许 rc=0**）")
    return 1 if bad else 0


def main():
    argv = sys.argv[1:]
    if "--self-test" in argv:
        return self_test()
    path = argv[0] if argv else os.path.join(
        os.path.expanduser("~"), ".agent-error-cheker",
        os.path.basename(os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))), "LEDGER.md")
    if not os.path.isfile(path):
        sys.stderr.write("台账读不到：%s（**不当成 0 条**）\n" % path)
        return 2
    return audit(path)


if __name__ == "__main__":
    sys.exit(main())
