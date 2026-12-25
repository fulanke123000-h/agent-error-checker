#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""台账挂账机检 —— 查「⏳/⏸/◐ 挂账有没有出路」＋「挂账持续可见」。

★★ 2026-12-06 用户裁定（C2）：**删掉销号证据的形态闸门**（原 check_closed）。
   理由：它从没抓住过一条假销号（5 条假的全是第 7 道八个 agent 抓的），
   却抬高执行成本（每条销号要贴证据、跑机检）和包的体量（词表/正则/用例/文档）。
   销号证据的真伪**完全交给第 7 道异主体**——那是唯一能查语义的地方（`60-governance`「上架前硬门禁」段）。
   本脚本现在只做两件第 7 道兜不了的事：①挂账有没有出路 ②挂账持续可见。

用法：
    python scripts/audit_ledger.py                       # 默认台账
    python scripts/audit_ledger.py --ledger <path>       # 指定
    python scripts/audit_ledger.py --self-test           # 已知答案的挂账用例
"""
import argparse
import io
import os
import re
import sys
from collections import Counter, defaultdict

# ★ 单一事实源：台账路径正本在 loading_ledger.stamp_path 的同目录约定。
#   包名口径用**目录名**（snapshot/loading_ledger/audit_ledger/staleness_watch 已统一）。
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NAME = os.path.basename(os.path.abspath(ROOT).rstrip("\\/"))
DEFAULT_LEDGER = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", NAME, "LEDGER.md")

# ★★★ 2026-11-29 治 R5-43（第2层实测抓到的**最严重假绿**）：
#   原正则 `^\|\s*\*\*...(\d+)\*\*` 要求编号带 `**`，而 `template/LEDGER.md:21` 的
#   模板行是 `| 1 | <一句话说清是什么问题> | ... |`（**无粗体**）⇒ 真实模板格式**一条也解析不出** ⇒
#   ledger_rows() 返回空 ⇒ 打印"通过（0 条已修都有证据）"rc=0。放行条件恒真（判据1 第一层）。
#   实测：喂两条 `| 1 | ... | ✅ 已修 |` 无证据 → rc=0 通过。
from ledger_audit import ENTRY  # 正本唯一；两脚本不得各抄一份编号正则
# ★ 2026-12-06（C2）：原 MARK_EVID 词表 ＋ `_REAL_RE` 输出形态正则已随 check_closed 一起删除——
#   销号证据不再机检，真伪交第 7 道异主体。留着这些常量只会让人以为还有闸门在跑。


def ledger_rows(text):
    """返回 [(编号, 状态列, 整行)]；只取总表段落。"""
    out, on = [], False
    for ln in text.splitlines():
        if ln.startswith("## ") and "总表" in ln:
            on = True
            continue
        if on and ln.startswith("## "):
            break
        if on:
            m = ENTRY.match(ln)
            if m:
                cells = [c.strip() for c in ln.split("|")]
                # 状态列：本包台账格式 | 编号 | 发现 | 思路 | 状态 | 文件 |
                # ★ 2026-11-30 治 R6-33（第三版）：`cells[4]`（左数）和 `cells[-3]`（右数）**都靠列数固定**，
                #   而列数会被三种情况破坏：①文本含管道符 ②缺文件列（AEC-21 只 4 格）
                #   ③文件列自己含管道符。⇒ 改成**从右往左找第一个"六档状态"**——
                #   状态列的语义（⏳🔄◐✅⏸❌）比它的位置稳定得多。
                st = ""
                for _c in reversed(cells):
                    _t = _c.strip()
                    # ★ 必须判 _t 非空——`"" in "⏳🔄..."` 恒为 True（空串是任何串的子串），
                    #   否则从右第一个空列就被当成状态列（这个坑我第一次改就踩了）
                    if _t and _t[:1] in "⏳🔄◐✅⏸❌":
                        st = _t
                        break
                out.append((m.group(1), st, ln))
    return out


def check_pending(rows):
    """查 ⏳/⏸/◐ 条目是否带解挂条件（挂账也要有出路）。"""
    bad = []
    for num, st, ln in rows:
        if not st.startswith(("⏳", "⏸", "◐", "🔄")):  # R5-22：原漏 🔄 进行中
            continue
        # ★★★ 2026-11-29 治 R5-58：原来的条件带 `"⏸" not in st and "⏳" not in st`——
        #   而待办行的状态**必然**是 ⏳/⏸ ⇒ 该条件恒假 ⇒ **挂账闸门恒不触发**（实测三行裸挂 0 违规）。
        #   正解：只认"实质性出路"四格之一（解挂条件/死期/裁定人/落处），状态字不算出路。
        if not any(k in ln for k in ("裁定人", "按哪条规矩", "规矩排", "死期", "落处", "落哪", "解挂")):  # R5-93 并齐正本四格
            bad.append((num, "挂着没出路", ln[:60]))
    return bad



def hit_rate(rows):
    """统计台账里各批次/前缀的条目数与处置分布——回答"有没有判据从没改变过行为"。

    注意：**这里不统计"判据被触发的次数"**（台账条目没记判据号，硬猜就是编数据）。
    统计的是"每个批次产生了多少条、多少已修/误报"——能回答"哪些机制从未产出过发现"，
    这是可复核的下界。★ 原在此处的"判据级命中率"已于 2026-12-06 删除（C1，恒真指标）。
    """
    st = defaultdict(Counter)
    for num, state, _ in rows:
        tag = num.split("-")[0]
        st[tag][state[:1]] += 1
    return st


# ★ 2026-12-06（C1 用户裁定）：`rule_rate()` / `_count_rules()` / `--by-rule` 已删。
#   理由：扫"判据 N"文本提及次数，台账只增不减 ⇒ 恒真指标，从没拦住过发版；
#   判据有效性靠第 7 道八个 agent（`60-governance`「上架前硬门禁」段的八个 agent），不靠这个下界。


def self_test():
    # ★ 2026-12-06（C2）：A1-A3（✅ 证据形态用例）已随闸门删除；只留挂账用例。
    cases = [
        ("| **A4** | x | y | ⏳ 未修 | z |", 1),  # ⏳ 无四格也算没出路（R5-58）
        # ★ 2026-11-29 治 R5-58：原 A5/A6 把"裸挂也过"写成期望值（恒真固化）。
        #   现在：⏸ 但没有"解挂/死期/裁定人/落处"之一 ⇒ **必须违规**。
        ("| **A5** | x | y | ⏸ 待裁 | z |", 1),
        ("| **A6** | x | y | ⏸ 待裁 | z | 裁定人=作者，死期=下轮", 0),
        ("| **A7** | x | y | 🔄 进行中 | z |", 1),  # 🔄 无出路也算（R5-22）
        ("| **A8** | x | y | ✅ 已修 | z |", 0),   # ✅ 不再被机检（C2 后恒 0）
    ]
    # ★ 造红回归：R4-xx 曾被 recent() 正则漏掉（实测注入 ✅ 无证据 rc=0）。
    def _recent(num):
        m = re.match(r"([A-Z]+)(\d*)-?(\d+)", num)
        if not m:
            return False
        tag = m.group(1) + m.group(2)
        return (tag in ("R3", "R4")) or (tag == "AEC" and int(m.group(3)) >= 30)
    assert _recent("R4-99") and _recent("AEC-41") and not _recent("AEC-19")

    bad = 0
    for i, (ln, exp_pending) in enumerate(cases, 1):
        rows = ledger_rows("## 一 总表\n" + ln + "\n")
        p = len(check_pending(rows))
        ok = (p == exp_pending)
        print("  %s 用例%d：挂账违规 %d/%d"
              % ("✓" if ok else "✗", i, p, exp_pending))
        bad += 0 if ok else 1
    print("  结论：%d 项如预期、%d 项不符。" % (len(cases) - bad, bad))
    # ★★★ 2026-11-30 治 R6-35：上面只断言**违规条数**，从不调 main ⇒ **把 `return 3` 改成 `return 0`
    #   （静音加固）7 例仍全绿**。现补 rc 契约实测：4 个场景各跑一次子进程，核退出码。
    rc_bad = _check_rc_contract()
    bad += rc_bad
    if rc_bad == 0:
        print("  ✓ rc 契约：4/4 场景退出码符合（0/1/2/3 各一）")
    return 1 if bad else 0


def _check_rc_contract():
    """用子进程实跑 4 个场景，核 rc 契约。改了 return 值这里就会红（R6-35）。"""
    import subprocess, tempfile
    me = os.path.abspath(__file__)
    scenes = [
        ("台账不存在", None, 2),
        ("✅无证据(已不机检·C2)", "| **R3-99** | x | y | ✅ 已修 | z |", 0),
        ("有⏳但无出路", "| **R3-98** | x | y | ⏳ 未修 | z |", 3),
        ("全绿", "| **R3-97** | x | y | ✅ 已修 | z | 影响面：grep 3 处；重跑 rc=0 |", 0),
    ]
    bad = 0
    for name, body, want in scenes:
        if body is None:
            path = os.path.join(tempfile.gettempdir(), "no_such_ledger_xyz.md")
        else:
            fd, path = tempfile.mkstemp(suffix=".md")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write("## 总表\n" + body + "\n")
        try:
            r = subprocess.run([sys.executable, me, "--ledger", path],
                               capture_output=True, text=True, timeout=60)
            if r.returncode != want:
                print("  ✗ rc契约［%s］：期望 %d，实得 %d" % (name, want, r.returncode))
                bad += 1
        except Exception as e:
            print("  ✗ rc契约［%s］跑不起来：%s" % (name, e))
            bad += 1
        finally:
            if body is not None:
                try:
                    os.unlink(path)
                except OSError:
                    pass
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--hit-rate", action="store_true",
                    help="按批次统计发现数与处置分布（判据级命中率的下界）")
    ap.add_argument("--all", action="store_true",
                    help="查全部历史条目；默认只查最近批次（R3/R4/AEC-30 起），"
                         "否则 222 条常亮红灯 ⇒ 判据8 门禁反噬")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    path = args.ledger or DEFAULT_LEDGER
    if not os.path.isfile(path):
        print("! 台账不存在（不静默）：%s" % path)
        return 2
    text = io.open(path, encoding="utf-8").read()
    rows = ledger_rows(text)
    if args.hit_rate:
        st = hit_rate(rows)
        print("判据命中率（可复核下界；按批次，非按判据号——台账无判据列，不编）：")
        for tag in sorted(st):
            c = st[tag]
            # 6 列齐 + 和列（R5-30：原 4 列，◐/🔄 计入总数却不显示 ⇒ 四列之和 ≠ 发现数）
            print("  %-8s 发现 %3d｜⏳ %3d｜🔄 %2d｜◐ %2d｜✅ %3d｜⏸ %2d｜❌ %2d｜和 %3d" %
                  (tag, sum(c.values()), c["⏳"], c["🔄"], c["◐"], c["✅"], c["⏸"], c["❌"],
                   c["⏳"] + c["🔄"] + c["◐"] + c["✅"] + c["⏸"] + c["❌"]))
        print("★ 从未产出的批次不在此表——那是『没发现』，不是『没检查』；"
              "判据级命中率需台账加判据列（未做）。")
        return 0
    if not args.all:
        def recent(num):
            # ★ R4-99 这类「字母+数字+连字符+数字」编号：原正则 `([A-Z]+)-?(\d+)`
            #   在 R4 处停住 ⇒ R4-xx 全被当成"非最近"跳过 ⇒ 注入 ✅ 无证据也 rc=0（实测造红抓到）。
            m = re.match(r"([A-Z]+)(\d*)-?(\d+)", num)
            if not m:
                return False
            tag = m.group(1) + m.group(2)
            # ★★★ 2026-11-29 治 R5-78（⓪ 格自抓）：原写死 ("R3","R4") ⇒ **R5 批次的销号根本不进闸门**
            #   （实测 66 条只含 R3/R4/AEC，R5 的 15 条销号一条没查）。改成 R+任意数字。
            # 范围＝"最近批次"：R3 及以后（R2 是 3 天前批次、已全部处置，逐条补证据＝噪音）
            if re.fullmatch(r"R\d+", tag):
                return int(m.group(2)) >= 3
            return tag == "AEC" and int(m.group(3)) >= 30
        before = len(rows)
        rows = [r for r in rows if recent(r[0])]
        scoped = "（范围：R3/R4/AEC-30+，%d/%d 条；--all 查全部）" % (len(rows), before)
    else:
        scoped = "（范围：全部）"
    # ★★ 判据1：**解析出 0 条不能算"通过"**——可能是格式不匹配（模板无粗体）或台账为空。
    if not rows:
        print("台账：%s %s" % (path, scoped))
        print("  条目 0")
        print("结论：**销号闸门不可采信** —— 解析出 0 条。可能是①台账为空 ②格式不匹配（本闸门认 |编号| 或 |**编号**|）。")
        print("       **0 条 ≠ 通过**（判据1：放行条件不许恒真）。")
        return 2
    pending = check_pending(rows)
    n_ok = sum(1 for _, st, _ in rows if st.startswith("✅"))
    print("台账：%s %s" % (path, scoped))
    print("  条目 %d｜已修 %d（证据真伪交第7道，本脚本不查）｜挂账无出路 %d"
          % (len(rows), n_ok, len(pending)))
    for num, why, _ in pending[:6]:
        print("  ? %s：%s" % (num, why))
    # ★★★ 2026-12-06 治 R5-55（用户裁定：死期不是日期，是"需要记住的条件"）：
    #   原来**有出路的挂账静默通过**——条件记在台账里，但每次复验都看不见它，
    #   于是"记住"靠的是人记得去看，等价于没记住（判据8：一个不出现在眼前的条件＝不存在）。
    #   正解：不查日期（把条件压成日期是判据11禁止的二值压缩），改成**每次复验逐条列出全部挂账**——
    #   只要那条挂账还在，它就一直出现在报告里；"记住"靠反复出现，不靠提醒。
    _all_pending = [(num, st, ln) for num, st, ln in rows
                    if st.startswith(("⏳", "🔄", "◐", "⏸"))]
    if _all_pending:
        print("  ── 挂账持续可见（条件未解除前，每次复验都列出；共 %d 条）──" % len(_all_pending))
        for num, st, ln in _all_pending:
            # 抓台账里的"记住条件"字段：裁定人／按哪条规矩／死期／落处／解挂——抓不到就标"条件未写明"
            _cond = []
            for k in ("裁定人", "按哪条规矩", "死期", "落处", "解挂"):
                m = re.search(k + r"[：:]?\s*([^｜|]{1,40})", ln)
                if m:
                    _cond.append("%s=%s" % (k, m.group(1).strip()[:24]))
            print("  · %s [%s] %s" % (num, st, " ｜ ".join(_cond) if _cond else "**条件未写明**"))
        print("     ★ 上面每条都是\"还没结束的事\"——它出现在这里＝条件还没解除；"
              "解除前不许当作已处理。")
    # ★★★ 2026-11-29 治 R5-58 连带：原来 `pending` **只打印、不影响 rc** ⇒ 挂账违规永不让闸门变红。
    if pending:
        # ★ 2026-11-29（C2 后更新）：本脚本已不查销号证据；只剩挂账未定（rc=3）；
        #   挂账未定是"还没处置完"（rc=3；postfix_check 计 FAIL 拦发版，见 `60-governance` ⛔ 硬门禁）。
        #   否则一边修一边永远红 ⇒ 判据8 的常亮红灯（把真信号熬成噪音）。
        print("结论：**挂账未定** —— %d 条 ⏳/⏸/◐ 没有出路（缺解挂条件/死期/裁定人/落处之一）。"
              "这是『还没处置完』，不是造假。" % len(pending))
        return 3
    print("结论：挂账出路通过（%d 条已修条目不查证据——真伪交第7道八个 agent）。" % n_ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
