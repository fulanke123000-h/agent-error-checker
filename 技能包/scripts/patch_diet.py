#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""增删比体检 / Patch diet —— 抓「只追加、不删改、不重构」

用法:
    python patch_diet.py --before 旧.md --after 新.md

看什么:
  1. 行数／字数变化、新增行、删除行、净增、**删除/新增比**
  2. 新增了哪些标题、删掉了哪些标题（只加不减 = 典型补丁思维）
  3. 重复段落（同一段 ≥30 字出现 ≥2 次 = 复制粘贴式追加）
  4. 结论：是「修订」还是「堆放」

**本工具不作门禁**（见 SKILL.md「门禁上限」）：只输出判断材料，**判断结果不影响退码**（用法错／文件读不到时返 2）。
理由：「该删什么」是语义判断，做成硬门禁会诱发「为了过门禁而删对的东西」。
"""
import difflib
import io
import os
import re
import sys

MIN_PARA = 30          # 判定重复段落的最小字数
DIET_WARN = 0.15       # 删除/新增比低于此值 → 提示「只增不删」
SIM_DUP = 0.85         # 两段相似度达到此值 → 记为疑似重复（抓「复制+加引子」）


def load(p):
    try:
        return io.open(p, encoding="utf-8").read()
    except Exception as e:
        print("读取失败：%s（%s）" % (p, e))
        return None


def heads(text):
    return [m.group(1).strip() for m in re.finditer(r"^#{1,4}\s+(.+)$", text, re.M)]


def paras(text):
    """按空行分块，**逐行剔除标题行**后取正文。
    注意：markdown 里标题与正文常是单换行（同一块），若整块因以 # 开头被丢弃，
    会漏掉绝大多数段落——这是本工具第一版的真实缺陷，已修。"""
    out = []
    for blk in re.split(r"\n\s*\n", text):
        body = "\n".join(l for l in blk.split("\n") if not l.strip().startswith("#")).strip()
        if len(body) >= MIN_PARA:
            out.append(body)
    return out


def main():
    argv = sys.argv[1:]
    # ★ 2026-11-21 修（台账 J5）：原只查"在不在"，不查"后面有没有值"——
    #   `--before ok.md --after`（悬空 flag）会 IndexError rc=1，而 docstring 承诺用法错返 2。
    if ("--before" not in argv or "--after" not in argv
            or argv.index("--before") + 1 >= len(argv)
            or argv.index("--after") + 1 >= len(argv)):
        print(__doc__)
        return 2
    before = argv[argv.index("--before") + 1]
    after = argv[argv.index("--after") + 1]

    a, b = load(before), load(after)
    if a is None or b is None:
        return 2

    al, bl = a.splitlines(), b.splitlines()
    sm = difflib.SequenceMatcher(None, al, bl)
    add = dele = same = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "insert":
            add += (j2 - j1)
        elif tag == "delete":
            dele += (i2 - i1)
        elif tag == "replace":
            dele += (i2 - i1)
            add += (j2 - j1)
        elif tag == "equal":
            same += (i2 - i1)

    chars_a, chars_b = len(a), len(b)
    # ★ 2026-11-21 修（台账 D10）：原来 `add=0` 一律算 `inf` ⇒ **零改动（dele=0,add=0）**
    #   被打印成「∞（纯删除）」——把"没动"说成"删光了"。加一档判别。
    ratio = None if (add == 0 and dele == 0) else ((dele / add) if add else float("inf"))

    print("=" * 62)
    print("增删比体检")
    print("=" * 62)
    print("  旧：%s  （%d 行 / %d 字）" % (os.path.basename(before), len(al), chars_a))
    print("  新：%s  （%d 行 / %d 字）" % (os.path.basename(after), len(bl), chars_b))
    print("-" * 62)
    print("  未动 %d 行｜新增 %d 行｜删除 %d 行｜净增 %+d 行" % (same, add, dele, len(bl) - len(al)))
    _ratio_txt = "—（零改动）" if ratio is None else ("∞（纯删除）" if ratio == float("inf") else "%.2f" % ratio)
    print("  删除/新增比：%s" % _ratio_txt)

    ha, hb = heads(a), heads(b)
    new_h = [h for h in hb if h not in ha]
    del_h = [h for h in ha if h not in hb]
    print("-" * 62)
    print("  新增标题 %d 个：%s" % (len(new_h), new_h[:6] or "无"))
    print("  删除标题 %d 个：%s" % (len(del_h), del_h[:6] or "无"))

    # 疑似重复段落（新文件内部）：用相似度而非完全相等
    # —— 补丁思维的典型形态是「复制旧段 + 加一句引子」，完全相等匹配抓不到
    pb = paras(b)
    dups = []
    for i in range(len(pb)):
        for j in range(i + 1, len(pb)):
            if abs(len(pb[i]) - len(pb[j])) > max(20, len(pb[i]) * 0.4):
                continue
            r = difflib.SequenceMatcher(None, pb[i], pb[j]).ratio()
            if r >= SIM_DUP:
                dups.append((pb[i], pb[j], r))
    print("-" * 62)
    print("  疑似重复段落（≥%d 字、相似度≥%.2f）：%d 对" % (MIN_PARA, SIM_DUP, len(dups)))
    for x, y, r in dups[:4]:
        print("     %.2f  「%s…」≈「%s…」" % (r, x[:30].replace("\n", " "), y[:30].replace("\n", " ")))

    # 结论
    print("=" * 62)
    warn = []
    if add and ratio < DIET_WARN and (len(bl) - len(al)) > 50:
        warn.append("删除/新增比 %.2f < %.2f 且净增 %d 行" % (ratio, DIET_WARN, len(bl) - len(al)))
    if new_h and not del_h:
        warn.append("只新增标题、没删任何标题（%d 个）" % len(new_h))
    if dups:
        warn.append("存在 %d 对疑似重复段落（复制式追加）" % len(dups))

    if warn:
        print("提示：有「只追加」特征，请逐条确认是不是该删的没删：")
        for w in warn:
            print("  · %s" % w)
        print("  判据：这是「修订」还是「堆放」？废弃的说法有没有连核心句一起删？")
    else:
        print("未检出明显「只追加」特征。")
    print("（本工具只提供判断材料，不判合格／不合格；判断结果不影响退码，仅用法错／读不到文件时返 2。）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
