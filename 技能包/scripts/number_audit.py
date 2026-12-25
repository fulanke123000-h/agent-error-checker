#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数字对账 / Number audit —— 抓「明明 a 却说 b」

为什么单独做这一个：
  **数字是少数可以完全机检的东西。** 文字对不对判不了，但"本文件 1485 行"
  到底几行，一数就知道。所以这一类**没有任何理由不检**——不检就是省。

只检三类高置信度的自述（误报率低，且是最常漂的）——★ 2026-11-29 治 S5-08：原写「两类」，下面却列了 A./B./C. 三条：
  A. 文件自身的行数／字数：「本文件 120 行」「全文 3000 字」
  B. 目录内文件数：「4 篇 reference」「5 个脚本」「N 个文件」
  C. lessons 条目数：「共 27 条」「25 叶」这类**可重数**的自述（2026-11-13 补 —— 原 docstring 漏列 C，实现早就在查）

用法：
  python number_audit.py --file <md>
  python number_audit.py --skill <skill目录>     # 扫 SKILL.md + references/*.md
  python number_audit.py --selftest              # 自证伪

退出码：0 = 无不一致；1 = 有不一致或 --selftest 不达预期；**2 = 用法错／目标读不到**（2026-11-21 补：原只写 0/1，实测路径错返 2——照 0/1 写 `if rc==1` 的调用方会把"读不到"当成功）
"""
import io
import os
import re
import shutil
import sys
import tempfile

LINE_PAT = [
    # 「本文件 120 行」「本文件共 88 行」
    # ★ 2026-11-13 收紧：原写作 本(?:文件|节)? ⇒ 「文件|节」可选，等于只认「本」一个字，
    #   中文里「本」遍地都是（本来/基本/成本/样本）⇒ 大面积误报。现在必须跟名词。
    (r"本(?:文件|篇|卷|文档)[^\n。]{0,6}?(\d{1,6})\s*行", "line"),
    (r"全文[^\n。]{0,6}?(\d{1,6})\s*行", "line"),
    # ★★★ 2026-11-21 修（台账 C5）：上版写成 `这\s*(\d{3,6})\s*行`，实测把
    #   「这 300 行代码里只改了两处」「我删了这 120 行，剩下的留着」全判成自述 ⇒ 大量误报
    #   （判据 8：误报的门禁会被整体忽略，连带废掉同一工具里有效的两条）。
    #   ⇒ 只认「这 N 行**是**」——那才是"断言行数"的句式；宁漏检，不要噪音。
    (r"这\s*(\d{3,6})\s*行\s*是", "line"),
    # ★ 2026-11-13 删除一条规则：原「[(（]?(\d{1,6})\s*行[)）]?\s*[·／/|]」（表格里的「123 行 |」）。
    #   它无法判断这个数字是不是"本文件"的行数 —— 实测把「422 行 / 15 节」这类**描述别的文件**的句子
    #   当成自述，直接报错。误报的门禁会被整体忽略，连带废掉同一工具里有效的项。
    #   ⇒ 宁可漏检，不要噪音。
]
CHAR_PAT = [
    (r"本(?:文件|篇|卷|文档)[^\n。]{0,6}?(\d{1,7})\s*字", "char"),
]
COUNT_PAT = [
    (r"(\d+)\s*篇\s*(?:reference|参考)", "ref_n"),
    (r"references?\s*[·／/]?\s*(\d+)\s*篇", "ref_n"),
    # ★ 2026-11-29 治 S5-70：原来 `(\d+)\s*个脚本` 对 `**17** 个脚本`（加粗）**实测 False**
    #   ⇒ 文档里唯一那句脚本数永远扫不到；同类所有加粗数字一并失效。
    #   现允许数字两侧有 `**`。
    (r"\*{0,2}(\d+)\*{0,2}\s*个脚本", "script_n"),
    (r"scripts?\s*[·／/]?\s*(\d+)\s*个", "script_n"),
]


def zh_chars(t):
    return len(re.findall(r"[\u4e00-\u9fff]", t))


def actual(kind, path, root):
    if kind == "line":
        return len(io.open(path, encoding="utf-8").read().splitlines())
    if kind == "char":
        return zh_chars(io.open(path, encoding="utf-8").read())
    if kind == "items":
        # 条目数：以 `**① …**` 形式开头的行。只对 lessons 类文件有意义，由调用方限定。
        t = io.open(path, encoding="utf-8").read()
        return len(re.findall(r"^\*\*[①-⑳㉑-㉟]", t, re.M))
    if kind == "ref_n":
        d = os.path.join(root, "references")
        return len([f for f in os.listdir(d) if f.endswith(".md")]) if os.path.isdir(d) else 0
    if kind == "script_n":
        d = os.path.join(root, "scripts")
        return len([f for f in os.listdir(d) if f.endswith(".py")]) if os.path.isdir(d) else 0
    return None


def scan_items(text):
    """抓「共 N 条 / N 条教训」这类**条目数自述**。
    ★ 为什么单独一条：这是本包最容易漂、又完全可数的数字之一。
      曾有版本为了防漂直接删掉条数（"不写数字"），但那正是本包禁止的做法——
      **可重算的数字必须写，写死是锚点**。所以给它装上对账，而不是把它删掉。
    """
    out = []
    for m in re.finditer(r"(?:共\s*)?(\d{2,3})\s*条(?:教训|条目)?", text):
        _ls = text.rfind("\n", 0, m.start()) + 1
        _le = text.find("\n", m.end())
        _line = text[_ls:_le if _le != -1 else len(text)]
        # 只认「这条教训／本文件共 N 条」这类自述，不碰正文里顺口说的数量
        if not any(w in _line for w in ("条教训", "共", "主干", "1 根", "教训清单")):
            continue
        # ★ 排除「不是第 N 条／而非 N 条」这类否定句——它们是修辞，不是自述（误报比漏检更贵）
        if any(w in _line for w in ("不是", "而非", "不算", "≠", "不是第")):
            continue
        if any(w in _line for w in ("写成", "说成", "声称", "而实测", "应为", "改成", "改成")):
            continue
        out.append((int(m.group(1)), _line.strip()[:60]))
    return out


def scan_file(path, root):
    text = io.open(path, encoding="utf-8").read()
    problems = []
    for pats, kind_default in ((LINE_PAT, None), (CHAR_PAT, None), (COUNT_PAT, None)):
        for pat, kind in pats:
            for m in re.finditer(pat, text):
                # 跳过「对比句」：举例／纠错语境里的数字不是自述
                # （本工具首跑就被自己的例子误伤过 —— 第 5 次「举例被当真」）
                _ls = text.rfind("\n", 0, m.start()) + 1
                _le = text.find("\n", m.end())
                _line = text[_ls:_le if _le != -1 else len(text)]
                if any(w in _line for w in ("写成", "说成", "声称", "而实测", "应为", "改成")):
                    continue
                # ★★★ 2026-11-20 加（台账 B7）：**显式豁免标记**——史实引述（「当时真的 9 个脚本」）
                #   必须能保留确切数字，又不能算自述。**不靠猜语义**（判据 7）：靠行内标记，
                #   读者看得见、机器认得、作者知道自己在豁免什么。
                if "〔不参与对账" in _line:
                    continue
                claim = int(m.group(1))
                k = kind if kind != "line" else "line"
                act = actual(k, path, root)
                if act is None:
                    continue
                # 只对"像在说本文件"的断言行对账；跨文件计数差异过大时提示
                if act != claim:
                    problems.append((os.path.relpath(path, root), k, claim, act,
                                     text[max(0, m.start() - 20):m.end() + 10].replace("\n", " ")))
    # 条目数自述（只对 lessons 类文件）：可重算 ⇒ 必须写，且要能被这条盯住
    if os.path.basename(path) == "30-lessons.md":
        act = actual("items", path, root)
        for claim, ctx in scan_items(text):
            if act != claim:
                problems.append((os.path.relpath(path, root), "items", claim, act, ctx))
    return problems


def run_skill(root):
    targets = [os.path.join(root, "SKILL.md")]
    d = os.path.join(root, "references")
    if os.path.isdir(d):
        targets += [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".md")]
    # ★ 2026-11-13 外部审计指出：模板里的数字**从来没有对账对象**。
    #   而模板是 `copytree` 出去的东西——它写错一个数，每个新生成的 skill 都继承那个错。
    td = os.path.join(root, "template")
    if os.path.isdir(td):
        targets += [os.path.join(td, f) for f in sorted(os.listdir(td)) if f.endswith(".md")]
        rd = os.path.join(td, "references")
        if os.path.isdir(rd):
            targets += [os.path.join(rd, f) for f in sorted(os.listdir(rd)) if f.endswith(".md")]
    allp = []
    for t in targets:
        if os.path.isfile(t):
            allp += scan_file(t, root)
    print("=" * 62)
    print("数字对账：%s" % os.path.abspath(root))
    print("=" * 62)
    if not allp:
        print("  未发现「自述数字 ≠ 实测」的不一致。")
        print("  ★ 本工具覆盖：行数／字数／文件数／**lessons 条目数**。")
        print("    其余数字（节数／百分比）没有本工具可重算 ⇒ 按 SKILL.md 运行时约束「写数字的规矩」条第二级处理：")
        print("    只在定义处写一次、别处用指针。不是「不写」，更不是删掉。")
        return 0
    for f, k, claim, act, ctx in allp:
        print("  X  %s" % f)
        print("     自述 %s = %d ｜ 实测 = %d   （…%s…）" % (k, claim, act, ctx[:56]))
    print("\n  ★ 处理：要么改数字，要么改说法。**不许把数字改到「看起来对」而内容没动。**")
    return 1


def selftest():
    tmp = tempfile.mkdtemp(prefix="sf_num_")
    ok = True
    try:
        root = os.path.join(tmp, "p")
        os.makedirs(os.path.join(root, "references"))
        os.makedirs(os.path.join(root, "scripts"))
        for i in range(3):
            io.open(os.path.join(root, "references", "r%d.md" % i), "w", encoding="utf-8").write("# x\n")
        io.open(os.path.join(root, "scripts", "a.py"), "w", encoding="utf-8").write("print(1)\n")
        # 故意写错：说 99 行、说 9 篇 reference
        bad = "# t\n\n本文件 99 行。\n\n共 9 篇 reference。\n"
        io.open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8").write(bad)
        rc = run_skill(root)
        ok = (rc == 1)
        print("\n[A 自述行数错／文件数错 → 须报] %s" % ("✓" if ok else "✗"))

        # 改成正确值 → 须通过
        # ★★★ 2026-11-21 修（台账 D7）：原来直接 `len(bad.splitlines())` = 5，
        #   而 `\d{2,6}` 下限两位 ⇒ 工具**根本没检测到这行**，B 项"通过"其实是"没看见"——
        #   **一个恒空的证伪用例**。⇒ 造一个两位数行数的文件，并加 assert 确认它真被匹配。
        pad = ["# t", ""] + ["内容行 %d" % i for i in range(12)] + ["", "本文件 PLACEHOLDER 行。", "", "共 3 篇 reference。"]
        real_lines = len(pad)
        # ★ 2026-11-21 修（台账 H9）：原用 assert 当门禁，`python -O` 下被剥离，
        #   用例退化时 B 项空转假绿。⇒ 显式 if + return 1。
        good = "\n".join(pad).replace("PLACEHOLDER", str(real_lines)) + "\n"
        if real_lines < 10 or not re.search(r"本文件\s*%d\s*行" % real_lines, good):
            print("\n[B 自检构造失败] 两位数行用例没建起来 —— B 项不许算通过")
            return 1
        io.open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8").write(good)
        rc2 = run_skill(root)
        ok2 = (rc2 == 0)
        print("[B 数字正确 → 须放行] %s" % ("✓" if ok2 else "✗"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 62)
    print("结论：%s" % ("两向如预期 —— 可用。" if (ok and ok2) else "证伪失败。"))
    return 0 if (ok and ok2) else 1


def main():
    a = sys.argv[1:]
    if "--selftest" in a:
        return selftest()
    if "--skill" in a:
        root = os.path.abspath(a[a.index("--skill") + 1])
        # ★★★ 2026-11-21 修（台账 D8）：原样打错路径也输出「未发现不一致」rc=0 ⇒
        #   **读不到 = 判绿**，与 verify 对缺 SKILL.md 直接 FATAL 的口径相反。
        if not os.path.isdir(root) or not os.path.isfile(os.path.join(root, "SKILL.md")):
            print("✗ 目标不可用：目录或 SKILL.md 不存在 —— %s" % root)
            print("  （读不到 ≠ 没问题；本次未核到，不许判绿）")
            return 2
        return run_skill(root)
    if "--file" in a:
        p = os.path.abspath(a[a.index("--file") + 1])
        root = os.path.dirname(p)
        probs = scan_file(p, root)
        for f, k, claim, act, ctx in probs:
            print("X %s：自述 %s=%d，实测 %d （…%s…）" % (f, k, claim, act, ctx[:50]))
        if not probs:
            print("未发现不一致。")
        return 1 if probs else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
