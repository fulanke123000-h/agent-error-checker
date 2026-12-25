#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""找 skill 包内**跨文件逐字重复的句子**（句级，比块级准）。

★ 只报告，不作门禁、不阻断（与 patch_diet 同）。理由：「重复」是否该删取决于语境——
  SKILL.md 与 template/ 的重复是**结构性必需**（模板要给别人复制，必须自足）；
  真正该处理的是"同一句定义写两遍、没有主从"的那一类。

用法：
  python repeat_scan.py --skill .        # 扫指定包
  python repeat_scan.py                  # 扫自身

"""
import io
import os
import re
import sys

MIN = 14          # 短于此的句子不算（「无」「见上」这类）


def selftest():
    """自证伪：造两个含同一长句的 md，扫描结果必须 ≥1；只留一个时须报「未发现」。
    ★ 为什么必须有：00-method 的铁律是「新增任何检查项必须同时配一个证伪」——
      否则它坏掉时没人知道（本包已栽过一次假绿）。
    """
    import shutil
    import subprocess
    import sys
    import tempfile
    tmp = tempfile.mkdtemp(prefix="sf_repeat_")
    sent = "这是一句用来验证扫描器能不能抓到跨文件重复的话它足够长所以不会被过滤"
    try:
        refd = os.path.join(tmp, "references")
        os.makedirs(refd)          # ★ 扫描器只看 SKILL.md 与 references/、template/，
        skp = os.path.join(tmp, "SKILL.md")
        io.open(skp, "w", encoding="utf-8").write("# t\n\n" + sent + "。\n")
        a = os.path.join(refd, "a.md")
        b = os.path.join(refd, "b.md")
        io.open(a, "w", encoding="utf-8").write("# a\n\n%s。\n" % sent)
        io.open(b, "w", encoding="utf-8").write("# b\n\n%s。\n" % sent)
        r1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--skill", tmp],
                            capture_output=True, text=True, encoding="utf-8").stdout
        io.open(b, "w", encoding="utf-8").write("# b\n\n另一句完全不同的话，长度也够但内容不一样。\n")
        io.open(skp, "w", encoding="utf-8").write("# t\n\n第三句也不一样，长度足够但不与前两句重合。\n")
        r2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--skill", tmp],
                            capture_output=True, text=True, encoding="utf-8").stdout
        m1 = re.search(r"共 (\d+) 句重复", r1)
        ok1 = bool(m1) and int(m1.group(1)) >= 1
        ok2 = "未发现跨文件重复" in r2
        print("  %s  A 有重复 → 抓到（%s）" % ("✓" if ok1 else "✗", (m1.group(0) if m1 else "无输出")))
        print("  %s  B 无重复 → 放行" % ("✓" if ok2 else "✗"))
        print("结论：%s" % ("两向如预期 —— 扫描器可用。" if (ok1 and ok2) else "证伪失败 —— 扫描器不可信。"))
        return 0 if (ok1 and ok2) else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    argv = [a for a in sys.argv[1:] if a != "--skill"]
    root = argv[0] if argv else "."
    mn = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else MIN
    files = [os.path.join(root, "SKILL.md")]
    _missing = 0
    for d in ("references", "template"):
        p = os.path.join(root, d)
        if os.path.isdir(p):
            files += [os.path.join(p, f) for f in sorted(os.listdir(p)) if f.endswith(".md")]
        else:
            # ★ 2026-11-29 修（S5-59）：原来目录不存在就静默跳过，最后 rc=0、输出
            #   "未发现跨文件重复的句子"——**与"真查过且没发现"逐字相同**（假绿）。
            #   同一 bug 在 number_audit:217 / refcheck:240 早已改成 rc=2，这一处漏了。
            sys.stderr.write("· 路径不存在或不是目录：%s（**不当成\"没发现重复\"**）\n" % p)
            _missing += 1

    # ★ 2026-11-29 修（S5-59）：**一个文件都没读到 ⇒ rc=2**，不许当成"没发现重复"。
    if not any(os.path.isfile(f) for f in files):
        sys.stderr.write("· 一个 .md 都没读到（root=%s，缺 %d 个子目录）——"
                         "**不报\"没有重复\"，报 rc=2**。\n" % (root, _missing))
        return 2

    where = {}          # 句子 -> [(文件, 行号)]
    for f in files:
        if not os.path.isfile(f):
            continue
        rel = os.path.relpath(f, root)
        t = io.open(f, encoding="utf-8").read()
        for ln, line in enumerate(t.splitlines(), 1):
            for s in re.split(r"[。；！？]", line):
                s = re.sub(r"[★☆\*\`_]", "", s).strip(" >|-—–\t")
                if len(s) >= mn:
                    where.setdefault(s, []).append((rel, ln))

    dup = {s: v for s, v in where.items() if len({x[0] for x in v}) >= 2}
    print("=" * 70)
    print("跨文件重复句（≥%d 字）：%s" % (mn, os.path.abspath(root)))
    print("=" * 70)
    if not dup:
        print("  未发现跨文件重复的句子。")
        return 0
    # 按"跨了几个文件"再按句长排
    items = sorted(dup.items(), key=lambda kv: (-len({x[0] for x in kv[1]}), -len(kv[0])))
    print("  共 %d 句重复（分布在 ≥2 个文件）\n" % len(items))
    for s, v in items:
        fs = sorted({x[0] for x in v})
        locs = ", ".join("%s:%d" % (f, ln) for f, ln in v)
        print("-" * 70)
        print("  [%d 个文件] %s" % (len(fs), s[:80]))
        print("    %s" % locs)
    print("\n  ★ 这只说明「同一句话写在多处」。**哪处是定义、哪处是转抄，仍需人工定**——")
    print("    删错方向（删定义留转抄），后来者查到的就是二手说法（㉒「引用写死出处」的变体）。")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(main())
