#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_ledger.py 的独立证伪器（R5-64，2026-12-06 用户裁决）。

为什么不并进 falsify_verify.py 的 27 例：
  那 27 例的 `run()` 写死跑 verify.py，且有 `_EXPECT=27` 对账＋标签体系——
  塞一条进来要改运行器，牵一发动全身（我上一轮就是因为这个把它标成"不修"，
  被用户纠正为"欠账"）。⇒ 独立脚本，不混。

判据 13 的两条硬要求都满足：
  ① **用例取自真实路径**：喂子进程的台账用真实格式 `| **R3-99** | ... |`，
     不造自造格式（`| ① |`）去测——那会重演 2026-11-21 的假绿。
  ② **破坏打在主检自己身上**：每个用例都是"把 audit_ledger 的某个判定改坏，
     看它红不红"——不是测另一条路。

9 个用例：前 4 个（M1–M4）是"主检判别力"（改坏后必须红），后 5 个（B1–B5）是"输入边界"（必须按契约回码）。
"""
import io
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "audit_ledger.py")


def run_ledger(body, extra=()):
    """用真实格式台账跑 audit_ledger，返回 (rc, stdout)。"""
    fd, path = tempfile.mkstemp(suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("## 一 总表\n" + body + "\n")
        r = subprocess.run([sys.executable, TARGET, "--ledger", path, *extra],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def mutate_and_run(source, old, new, body):
    """把主检源码改一处（old→new），在临时副本上跑，返回 rc。

    ★ 这叫"破坏打在主检自己身上"——不是改台账，是改检查器。
    ★ 锚点找不到时**抛异常而不是返回某个数**——否则会把"没造成变异"误读成
      "变异后正常"，那是证伪器自己假绿（判据13）。上层 main 用 try 包住转 rc=1。
    """
    if old not in source:
        raise RuntimeError("变异锚点不在主检里（主检可能已被改动）：%s" % old[:60])
    mutated = source.replace(old, new, 1)
    fd, py = tempfile.mkstemp(suffix=".py")
    fd2, lk = tempfile.mkstemp(suffix=".md")
    try:
        os.write(fd, mutated.encode("utf-8"))
        os.close(fd)
        with os.fdopen(fd2, "w", encoding="utf-8") as fh:
            fh.write("## 一 总表\n" + body + "\n")
        env = dict(os.environ)
        env["PYTHONPATH"] = HERE + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        r = subprocess.run([sys.executable, py, "--ledger", lk],
                           capture_output=True, text=True, timeout=60, env=env)
        return r.returncode, r.stdout
    finally:
        for p in (py, lk):
            try:
                os.unlink(p)
            except OSError:
                pass


def main():
    source = io.open(TARGET, encoding="utf-8").read()
    cases = []

    def add(name, got, want, note):
        cases.append((name, got == want, "实得 %s / 期望 %s｜%s" % (got, want, note)))

    # ===== 主检判别力：改坏判定 → 必须红 =====
    # 1. 把"挂账无出路就 return 3"改成静音 return 0
    rc0, _ = run_ledger("| **R3-99** | x | y | ⏳ 未修 | z |")
    rc1, _ = mutate_and_run(source,
        '        return 3\n    print("结论：挂账出路通过',
        '        return 0\n    print("结论：挂账出路通过',
        "| **R3-99** | x | y | ⏳ 未修 | z |")
    add("M1 静音加固（挂账未定改 pass）", (rc0, rc1), (3, 0),
        "改坏后必须绿（证明这条 return 真的在拦）")

    # 2. 把"没出路就报违规"的判定改成恒假 → 裸挂应过关（rc=0，证明这条判定真的在拦）
    #    ★ 注意不能改成"掏空词表"：掏空后 any() 恒 False、not False 恒 True ⇒ 更严不是更松。
    #    这正是判据13的教训——变异方向写反，证伪就会给出假结论。
    rc2, _ = mutate_and_run(source,
        'if not any(k in ln for k in ("裁定人", "按哪条规矩", "规矩排", "死期", "落处", "落哪", "解挂")):',
        'if False:',
        "| **R3-98** | x | y | ⏳ 未修 | z |")
    add("M2 恒假化出路判定", rc2, 0, "判定恒假⇒裸挂也过⇒证明这条判定真的在拦")

    # 3. 把 ENTRY 正则改成只认带粗体 → 真实无粗体行应解析为 0（rc=2）
    rc3, _ = mutate_and_run(source,
        'from ledger_audit import ENTRY  # 正本唯一；两脚本不得各抄一份编号正则',
        'ENTRY = re.compile(r"^\\|\\s*\\*\\*([A-Z]{1,6}[-\\w]*\\d+)\\*\\*\\s*\\|")',
        "| R3-97 | x | y | ⏳ 未修 | z |")
    add("M3 收窄编号正则", rc3, 2, "真实无粗体行解析不出⇒rc=2（0条不可采信）")

    # 4. 把 check_pending 的"跳过非挂账"改成子串匹配 → ✅ 行含"未核到"也被当挂账（rc=3）
    rc4, _ = mutate_and_run(source,
        'if not st.startswith(("⏳", "⏸", "◐", "🔄")):',
        'if not ("未" in ln):',
        "| **R3-96** | x | y | ✅ 已修 | 未核到=1 |")
    add("M4 状态判定改子串", rc4, 3, "把'未核到'当挂账⇒误红（证明状态判定按前缀）")

    # ===== 输入边界：必须按契约回码 =====
    # 5. 真实裸挂 → rc=3
    rc5, _ = run_ledger("| **R3-95** | x | y | ⏳ 未修 | z |")
    add("B1 裸挂未定", rc5, 3, "真实主检行为")

    # 6. 有出路的挂账 → rc=0（且必须"持续可见"列出）
    rc6, out6 = run_ledger("| **R3-94** | x | y | ⏸ 待裁 | z | 裁定人=作者｜死期=下轮 |")
    add("B2 挂账有出路", rc6, 0, "有出路⇒rc=0")
    add("B3 挂账持续可见", "挂账持续可见" in out6 and "R3-94" in out6, True,
        "有出路也必须每条列出（C3 的用户裁定）")

    # 7. 空台账 → rc=2（0条不可采信）
    rc7, _ = run_ledger("")
    add("B4 空台账", rc7, 2, "0 条 ≠ 通过")

    # 8. 状态列在奇怪位置（列变形）仍识别
    rc8, out8 = run_ledger("| **R3-93** | a | b | c | d | ⏳ 未修 | e |")
    add("B5 列变形", rc8, 3, "状态列不在固定位置仍能抓到（R6-33）")

    # 汇总
    ok = sum(1 for _, good, _ in cases if good)
    print("audit_ledger 独立证伪：%d/%d 项" % (ok, len(cases)))
    for name, good, note in cases:
        print("  %s %s｜%s" % ("✓" if good else "✗", name, note))
    if ok != len(cases):
        print("结论：**audit_ledger 证伪失败** —— %d 项不符，不许当作检查器可信。" % (len(cases) - ok))
        return 1
    print("结论：audit_ledger 证伪通过（主检被改坏 4 项都红、输入边界 5 项如预期）。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        # 变异锚点找不到 ⇒ 主检变了 ⇒ **不许报绿**（证伪器自己没跑到，不等于检查器可信）
        print("⛔ audit_ledger 证伪不可采信：%s" % e)
        print("   ★ 这本身就是一个发现——主检被改过，旧锚点失效，须重写用例后重跑。")
        sys.exit(2)
