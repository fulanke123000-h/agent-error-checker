#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""出处引用对账 / Reference audit —— 抓「写死出处，一变就对不上」

为什么单列：
  出处是**坐标**，内容是**地址**。内容一改，坐标全错——**而且错位的引用
  和有效的引用长得一模一样**：`见 §四·B` 看着永远正常，只有去点开才知道它
  指到哪了。这是「文本漂移 + 坚信」（`30-lessons` ⑳）的空间版本。

查三类（A/B/C）：
  A. 节号引用 `§X` / `§X·Y`   → 该主号在本包是否存在对应二级／三级标题
  B. 文件行引用 `path.md:123`  → 文件在不在、行号超没超界（内容对不对仍需人工）
  C. 锚词引用 `文件` 的「锚词」 → 目标在不在、锚词是否逐字出现在目标里

★ **已知盲区（2026-11-13 外部审计：原 docstring 曾写「另查 C 文件名引用」但从未实现，故改此说明；
  这里的「C 文件名引用」指泛引 `见 xx.md`，不是下面 A/B/C 里的 C 锚词引用）**：
  裸文件名引用「见 xx.md」**不查**。理由：这类引用大量指向**本包之外**（如 `40-remedies.md` 指向另一个
  skill 包的 `mechanism-inventory-REFERENCE.md`），在包内找不到是**正常**的；强查会大面积误报。
  ⇒ **误报的门禁会被整体忽略，连带废掉 A/B 两类有效检查**（本包「门禁上限」的原则）。
  ⇒ 代价：跨包引用断了**不会自动发现**，只能靠人核。这是取舍，不是已解决。
  ★ 2026-12-09 RF-01 补：这里的「裸文件名不查」只指**泛引 `见 xx.md`**；
    **带锚词的引用**（`` `x.md`「锚词」 ``）属于 C 类，现按 A/B 同样口径解析 `references/` 子目录。

用法：
  python refcheck.py --skill <目录>
  python refcheck.py --selftest

退出码：0 = 无悬空；1 = 有悬空或 --selftest 不达预期；**2 = 用法错／目标读不到／主检自证失败**（2026-11-21 补：原只写 0/1，实测三条路径返 2）
"""
import io
import os
import re
import shutil
import sys
import tempfile

CN = "零一二三四五六七八九十"


def md_files(root):
    out = []
    p = os.path.join(root, "SKILL.md")
    if os.path.isfile(p):
        out.append(p)
    for sub in ("references", "template"):
        d = os.path.join(root, sub)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".md"):
                    out.append(os.path.join(d, f))
    return out


def heads(path):
    """返回本文件所有 ##/### 标题的主编号字符集合（一/二/十二…）。**不含标题原文。**"""
    t = io.open(path, encoding="utf-8").read()
    got = set()
    for m in re.finditer(r"^#{2,3}\s*([零一二三四五六七八九十]+)\s*[、·]", t, re.M):
        got.add(m.group(1))
    return got


def check_skill(root):
    files = md_files(root)
    all_heads = {}
    for f in files:
        all_heads[f] = heads(f)

    # 全包合并的主号集合（用于跨文件引用）
    union = set()
    for s in all_heads.values():
        union |= s

    problems = []
    for f in files:
        t = io.open(f, encoding="utf-8").read()

        # A 节号引用
        # ★★★ 2026-11-20 修（#6，作者方异主体审查）：原口径是「全包并集」——只要有**任意**文件
        #   有「## 四、」，全包所有 `§四` 都算通过 ⇒ 基本恒真（一个悬空引用会被别处的同名节救活）。
        #   ⇒ 改成：**引用前面点名了哪个文件，就查哪个文件**；没点名就查**本文件**。
        #   实测本包 4 处 § 引用全是跨文件且都写了文件名（`00-method.md` §一·六）⇒ 收紧后不误报。
        for m in re.finditer(r"§\s*([零一二三四五六七八九十]+)(?:[·\.]\s*([A-Za-z0-9零一二三四五六七八九十]+))?", t):
            num = m.group(1)
            pre = t[max(0, m.start() - 40):m.start()]
            # ★ 2026-11-21 修（台账 G3 + 回归）：中文扩展后 `` `加载索引` `` 这类**反引号术语**
            #   被当文件名。⇒ 分两步：① 有 .md 后缀必认；② 无后缀时，**只认包里真存在的文件名**
            #   （如 `` `00-method` `` → 00-method.md），纯术语（加载索引）不认。
            fm = re.search(r"`([A-Za-z0-9_./\-\u4e00-\u9fff]+(?:\.md)?)`\s*(?:的)?\s*$", pre)
            if fm and not fm.group(1).endswith(".md"):
                _cand = fm.group(1) + ".md"
                _exists = any(os.path.isfile(os.path.join(root, _cand)) or
                              os.path.isfile(os.path.join(root, "references", _cand)) or
                              os.path.isfile(os.path.join(os.path.dirname(f), _cand))
                              for _cand in (_cand,))
                if not _exists:
                    # ★ 2026-11-21 修（台账 H2）：原 `continue` 跳过整个 § 检查 ⇒
                    #   写「见 `加载索引` 的 §九」时本该查本文件节号，却静默漏报。
                    #   ⇒ 术语不当文件名，但**继续走"本文件"判定**。
                    fm = None
            if fm:
                tname = fm.group(1)
                if not tname.endswith(".md"):
                    tname += ".md"
                tp = None
                _cands = [os.path.join(root, tname), os.path.join(os.path.dirname(f), tname)]
                # ★ RF-01 续（2026-12-10）：A/B/C 同因——references 同名兜底只给裸文件名。
                _t = tname.replace("\\", "/")
                if _t == os.path.basename(_t):
                    _cands.append(os.path.join(root, "references", os.path.basename(tname)))
                for cand in _cands:
                    if os.path.isfile(cand):
                        tp = cand
                        break
                if tp is None:
                    # ★ 2026-11-20 补：目标文件不在包内（如引用作者侧台账）⇒ 无法核验，
                    #   措辞要说「查不到」而不是「没有那个节」——后者会让人以为文件读过。
                    problems.append((os.path.relpath(f, root), "节号 §%s" % num,
                                     "引用的 `%s` 不在包内，无法核验（引用「%s」）"
                                     % (tname, m.group(0).strip())))
                    continue
                pool, where = heads(tp), tname
            else:
                pool, where = all_heads[f], "本文件"
            if num not in pool:
                problems.append((os.path.relpath(f, root), "节号 §%s" % num,
                                 "%s 无对应的二级／三级标题（引用「%s」）" % (where, m.group(0).strip())))

        # B 文件行引用 path:123
        # ★★★ 2026-11-21 修（台账 G3）：原字符类无冒号 ⇒ Windows 盘符 `C:` 被吞，
        #   余下 `/Users/...` 被判绝对路径 ⇒ 误报"文件不存在"。⇒ 加可选盘符 `[A-Za-z]:`。
        for m in re.finditer(r"((?:[A-Za-z]:)?[A-Za-z0-9_.\-\u4e00-\u9fff/\\]+\.(?:md|py))[:：](\d{1,5})", t):
            rel, ln = m.group(1), int(m.group(2))
            # ★ 2026-11-21 修（台账 H10）：原字符类漏前导 `.` ⇒ `./a.md:3` 被吞成 `/a.md`；
            #   盘符路径在 Linux 上 os.path.isabs 为 False ⇒ 拼 root 误报。
            #   ⇒ 去掉盘符前缀（Windows 盘符在跨平台场景一律按 basename 兜底找）。
            _rel = re.sub(r"^[A-Za-z]:", "", rel).replace("\\", "/")
            target = rel if os.path.isabs(rel) else os.path.join(root, _rel)
            if not os.path.isfile(target):
                base = os.path.basename(_rel)
                # ★ RF-01 续（2026-12-10）：B 类同名兜底也只给裸文件名，与 A/C 同口径。
                _cands = [os.path.join(os.path.dirname(f), base)]
                if _rel == base:
                    _cands += [os.path.join(root, "references", base),
                               os.path.join(root, "template", base),
                               os.path.join(root, "template", "references", base)]
                for c in _cands:
                    if os.path.isfile(c):
                        target = c
                        break
            if not os.path.isfile(target):
                problems.append((os.path.relpath(f, root), "文件行引用 %s:%d" % (rel, ln), "文件不存在"))
                continue
            total = len(io.open(target, encoding="utf-8").read().splitlines())
            if ln > total:
                problems.append((os.path.relpath(f, root), "文件行引用 %s:%d" % (rel, ln),
                                 "行号超界（该文件仅 %d 行）" % total))

    return problems



def check_anchors(root):
    """检查形如 `X.md` 的「锚词」的引用：锚词是否逐字出现在 X 里。

    ★ 2026-11-13 立：本包实测一型缺陷——「路径存在，但内容不在那里」
      （`SELFCHECK_LOG` 说「patch_diet 两处盲区见 30-lessons」，30-lessons 里没有）。
      原 refcheck 只查路径，这一型恰好落在缝里。
    ★ 只管**带具体声称的引用**（`文件` 的「锚词」）；`见 X.md` 这种泛引不在此列——
      它只说「去看那个文件」，没声称里面有什么。**泛引不算精确引用，不该被要求带锚词。**
    """
    import re as _re
    issues = []
    # ★★★ 2026-11-20 修（#6，作者方异主体审查实测）：旧 pattern 要求「`x.md` 的「锚词」」，
    #   必须带「的」字 ⇒ 全包只有 2 处命中，而**不带「的」的 4 处全在盲区**——
    #   恰恰是 `SKILL.md`「交付物骨架」/「门禁上限」这种指向已删节的悬空引用。
    #   ⇒ 「的」改可选，并支持 『』。这是路径在、内容不在那一型的唯一入口。
    pat = _re.compile(r"`([A-Za-z0-9_./\-\u4e00-\u9fff]+\.md)`\s*(?:的)?\s*[「『]([^」』]+)[」』]")
    for dp, _, fns in os.walk(root):
        if "backup" in dp or "__pycache__" in dp:
            continue
        for fn in fns:
            if not fn.endswith(".md"):
                continue
            fp = os.path.join(dp, fn)
            try:
                txt = io.open(fp, encoding="utf-8").read()
            except OSError:
                continue
            for m in pat.finditer(txt):
                target, anchor = m.group(1), m.group(2)
                # ★ RF-01 修（2026-12-09）：旧版只试包根与引用文件同目录，
                #   漏了 `root/references/<target>`——同文件 check_skill 的 A/B 两类都有这层兜底。
                #   结果：`` `10-gaps.md`「附二…」 `` 指向确实存在的 references/10-gaps.md 却被判"文件不存在"。
                tp = None
                for cand in (os.path.join(root, target),
                             os.path.join(dp, target)):
                    if os.path.isfile(cand):
                        tp = cand
                        break
                # ★ 假绿脑补：`references/` 兜底只给**裸文件名**（R12 的形态）。
                #   带目录前缀的 `missingdir/a.md` 不许靠同名本地文件蒙混过关——
                #   否则跨包同名引用会被静默放行，门禁变弱。
                _t = target.replace("\\", "/")
                if tp is None and _t == os.path.basename(_t):
                    _cand = os.path.join(root, "references", _t)
                    if os.path.isfile(_cand):
                        tp = _cand
                if tp is None:
                    issues.append((fn, "锚词引用", "引用的 `%s` 不存在" % target))
                    continue
                body = io.open(tp, encoding="utf-8").read()
                if anchor not in body:
                    issues.append((fn, "锚词引用", "`%s` 里没有「%s」" % (target, anchor)))
    return issues


def _self_probe(root):
    """主检自证：check_skill 一段＋check_anchors 两段负例（锚词不在／带目录前缀）；报不出 ⇒ 返回 False。

    ★ 2026-11-21 修（台账 G8）：原只验 `check_skill` 的 § 节号一段——
      把 `check_anchors` 改成 `return []` 时探针照样 True、所有包判绿。
      ⇒ 主检是两段拼接（见 main），自证也必须覆盖两段。
    ★ 每次主检前跑在系统临时目录，不污染被检包。
    ★ RF-01 补：C 类负例改走 references 兜底，并验红得对（报"锚词不在"而非"文件不存在"），
      否则删掉兜底后自证仍绿。
    ★ 2026-12-10 补：再加一条带目录前缀负例，验 references 兜底只给裸文件名——
      guard＋basename 双改坏时，这条必须红，否则主检路径无自动化守门。
    """
    import tempfile as _tf
    d = _tf.mkdtemp(prefix="rc_probe_")
    try:
        io.open(os.path.join(d, "nope-does-not-exist.md"), "w", encoding="utf-8").write("# x\n")
        os.makedirs(os.path.join(d, "references"), exist_ok=True)
        # ★ 负例必须是 check_skill 真查的那一类：`references/x.md` 里写 `§九十九`，
        #   而目标文件里没有这个节号 ⇒ **必报**（上面那版写的是 SKILL.md 泛引，它不查）
        io.open(os.path.join(d, "references", "probe.md"), "w", encoding="utf-8").write(
            "# probe\n\n见 `nope-does-not-exist.md` 的 §九十九。\n")
        io.open(os.path.join(d, "nope-does-not-exist.md"), "w", encoding="utf-8").write("# 只有第一节\n")
        # 第二段负例放**另一个目录**：同目录两段负例会互相干扰（实测 check_skill 恒空）
        d2 = _tf.mkdtemp(prefix="rc_probe_anchor_")
        try:
            os.makedirs(os.path.join(d2, "references"), exist_ok=True)
            # ★ RF-01/假绿脑补：锚词负例写在**包根**，目标在 references/ 下，
            #   必须走新的 references 兜底；且要验报错理由是「锚词不在」，不是「文件不存在」——
            #   否则删掉兜底后仍会因"文件不存在"而红，自证看不出新路径坏掉。
            io.open(os.path.join(d2, "SKILL.md"), "w", encoding="utf-8").write(
                "# t\n\n见 `target.md` 的「根本不存在的锚词」。\n\n"
                "见 `missingdir/target.md` 的「甲」。\n")
            io.open(os.path.join(d2, "references", "target.md"), "w", encoding="utf-8").write(
                "# target\n\n## 一、甲\n")
            try:
                a2 = list(check_anchors(d2))
                anchor_bad = any("里没有" in str(x[2]) for x in a2)
                guard_bad = any("missingdir/target.md" in str(x[2]) and "不存在" in str(x[2])
                                for x in a2)
                return bool(list(check_skill(d))) and anchor_bad and guard_bad
            except Exception:
                return False
        finally:
            shutil.rmtree(d2, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)

def main():
    a = sys.argv[1:]
    if "--selftest" in a:
        return selftest()
    if "--skill" not in a:
        print(__doc__)
        return 2
    root = os.path.abspath(a[a.index("--skill") + 1])
    # ★★★ 2026-11-21 修（台账 D8）：同 number_audit —— 路径打错不许判绿
    if not os.path.isdir(root) or not os.path.isfile(os.path.join(root, "SKILL.md")):
        print("✗ 目标不可用：目录或 SKILL.md 不存在 —— %s" % root)
        print("  （读不到 ≠ 没问题；本次未核到，不许判绿）")
        return 2
    # ★★★ 2026-11-21 修（台账 F1 残留）：`check_skill` 若被改成 `return []`
    #   （或异常退化为恒空），下面 `not probs` 就会判绿——**主检坏了自己不红**，
    #   只有 selftest 碰巧响。⇒ 主检前先自证：用一份**必报的负例**确认它还能红。
    _probe = _self_probe(root)
    if _probe is False:
        print("✗ 主检自证失败：给一份必报的断链负例，本工具没报 ⇒ **不许判绿**")
        return 2

    probs = check_skill(root)
    # ★ 2026-11-13：接入「锚词检查」（`文件` 的「锚词」——路径在但内容不在的那一型）
    probs = list(probs) + list(check_anchors(root))
    print("=" * 62)
    print("出处引用对账：%s" % root)
    print("=" * 62)
    if not probs:
        print("  未发现悬空引用。")
        print("  ★ 本工具验两样：① 指向还存在 ② 带锚词的引用（`文件` 的「锚词」）里锚词确在目标文件中。")
        print("  ★ 仍查不到：泛引（`见 X.md`）指向的内容对不对——**泛引没声称具体内容，本就不该被要求带锚词**。")
        return 0
    for f, kind, note in probs:
        print("  X  %s｜%s —— %s" % (f, kind, note))
    print("\n  ★ 引用失效和引用有效长得一样，只有点开才知道。改内容后必跑这一遍。")
    return 1


def selftest():
    """九向：验证 § 作用域新口径（2026-11-20 改）按「点名文件／本文件」判，并验 RF-01 子目录锚词正负例与 A/B/C 三类裸名护栏。

    ★★★ 为什么从 2 项扩到 4 项（台账 A2，第四轮异主体自检）：
      改了 § 检查口径后**没跑它自己的 selftest** ⇒ B 项一直红着（它的 SKILL.md 只有
      `## 加载索引`，`§二` 落「本文件」即悬空）。**改检查器不跑它自己的自检 = 判据 13**。
      四向覆盖新口径两条路径各一正一反；RF-01 加 C1/C2 验 C 类子目录锚词正负例，
      缺 C2 时 main_quiet 退单段／check_anchors 恒空都测不出；
      C3 验「带目录前缀不得靠同名兜底」——缺它时 guard＋basename 双改坏会假绿而旧 6 向仍全过；
      2026-12-10 缺席清点补 A4/B4：同一裸名守卫此前只在 C 类，A/B 的同因缺口一并封住。
    """
    tmp = tempfile.mkdtemp(prefix="sf_ref_")
    results = []
    try:
        root = os.path.join(tmp, "p")
        os.makedirs(os.path.join(root, "references"))
        io.open(os.path.join(root, "references", "a.md"), "w", encoding="utf-8").write(
            "## 一、甲\n\n内容\n\n## 二、乙\n\n内容\n")      # 6 行
        sk = os.path.join(root, "SKILL.md")

        def case(name, body, want):
            io.open(sk, "w", encoding="utf-8").write(body)
            rc = main_quiet(root)
            good = (rc == want)
            results.append((name, good))
            print("[%s] %s（rc=%d，期望 %d）" % ("✓" if good else "✗", name, rc, want))

        case("A 悬空节号／超界行号 → 须报", "## 加载索引\n\n见 §九、以及 a.md:99\n", 1)
        case("B1 本文件节号存在 → 放行", "## 二、乙\n\n见 §二\n", 0)
        case("B2 点名文件的节号存在 → 放行", "## 加载索引\n\n见 `references/a.md` 的 §二\n", 0)
        case("B3 点名文件的节号不存在 → 须报", "## 加载索引\n\n见 `references/a.md` 的 §九\n", 1)
        # ★ RF-01：裸文件名＋子目录的锚词引用必须放行（删掉 references 兜底 ⇒ 本向必红）
        case("C1 裸文件名锚词命中 references/ → 放行", "见 `a.md` 的「甲」。\n", 0)
        # ★ 假绿脑补：C1 是 want=0，main_quiet 退化或 check_anchors 恒空仍会绿；
        #   C2 必须红，才能挡住"两段没真跑"。
        case("C2 裸文件名锚词不在目标里 → 须报", "见 `a.md` 的「根本不存在的锚」。\n", 1)
        # ★ 判据13 补（2026-12-10）：guard+basename 双改坏会把带目录前缀的缺失文件放行；
        #   只有 C1/C2 时 6 向仍全绿。C3 必须红，才证明护栏真在守。
        case("C3 带目录前缀的缺失文件不得靠同名放行 → 须报",
             "见 `missingdir/a.md` 的「甲」。\n", 1)
        # ★ 缺席清点第2条：A/B 的 references 同名兜底此前无裸名守卫，与 C 同因。
        case("A4 带目录前缀的节号引用不得靠同名放行 → 须报",
             "见 `missingdir/a.md` 的 §二。\n", 1)
        case("B4 带目录前缀的文件行引用不得靠同名放行 → 须报",
             "见 missingdir/a.md:2。\n", 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("=" * 62)
    # ★ 2026-11-26 补（PUB1-l）：用例被清空时不许签"可用"（判据 13 自指未验）
    if len(results) < 9:
        print("证伪失败 —— 用例只剩 %d 向（应有 9 向），不许签「可用」。" % len(results))
        return 1
    bad = [n for n, g in results if not g]
    print("结论：%s" % ("%d 向均如预期 —— 可用。" % len(results) if not bad else "证伪失败：%s" % bad))
    return 0 if not bad else 1


def main_quiet(root):
    # ★ RF-01：selftest 的 C1 走的是 check_anchors，旧的 main_quiet 只跑 check_skill，
    #   会把新增用例架空。两段都跑才算主检。
    probs = list(check_skill(root)) + list(check_anchors(root))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
