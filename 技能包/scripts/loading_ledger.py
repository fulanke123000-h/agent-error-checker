#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""加载台账 / Loading ledger —— 把「设施 1/2/3」从条款变成可执行件

为什么需要它：
  设施1 确定性加载、设施2 外部可检痕迹、设施3 读→用之桥，
  原先只是文档要求——agent 读没读、有没有落点，全靠自陈。
  本脚本给出**包外台账**：读了要登记、登记要写落点、落点要能在产物里找到。

四个子命令：
  init   --skill <dir>                       读 SKILL.md 加载索引 → 生成本轮「应读清单」
  mark   --skill <dir> --file <rel> --landing <用了它产出什么>
  check  --skill <dir> [--product <产物.md>] 校验：应读都读了吗／落点写了吗／产物里有吗
  status --skill <dir>                       看台账

状态目录（**包外**，不污染 skill 包）：~/.agent-error-cheker/<**目录名**>/（2026-11-29 统一：与 snapshot/falsify_verify/audit_ledger/staleness_watch 一致，均按目录名；详见 `README.md` 场景 7）
退出码：check 有 FAIL → 1；--selftest 任一例不达预期 → 1；**2 = 用法错／缺参／mark 空落点**（2026-11-21 补：原只写 1，实测 mark 缺参与空落点均返 2）。

★ 本脚本自带证伪：`python loading_ledger.py --selftest`
  （**五例**：完好 → 不误报／未读 → FAIL／无落点 → mark 拒绝 rc=2／落点不在产物 → 仅提示不判 FAIL／**全读声明 → 列全目录**（2026-11-26 补）（原写三例→四例→五例）
"""
import argparse
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

# ★★ 加载索引节名组的**唯一正本在此**（2026-11-27 治结构）；verify / falsify 从本文件 import，不许各自抄。
IDX_HEADS = ("## 加载索引", "## 参考加载", "## 加载策略")

STATE_ROOT = os.path.join(os.path.expanduser("~"), ".agent-error-cheker")
# ★★ 这两个正则的**唯一正本在此**（2026-11-27 治结构）；`verify.py` 从本文件 import，不许各自抄一份。
# ★ 另有一条外部依赖：`falsify_verify.py` 的 Y 项靠改写**紧邻下面那行**的 r-string 来验证「引用计数下限」。
#   改写法（换单引号／拆多行／挪走）时 Y 会 SKIP 并明说，不会误报检查器坏；换写法后请顺手让注入器跟上。
#   ★★★ 本注释**刻意不写出该行的字面形式**：写了就会被 Y 的注入器当成真定义替换掉，
#     于是「正则其实没坏、检查却报通过」——正是「注释里的示例被当真代码」，2026-11-27 实测踩过。
REF_PAT = r"references/[A-Za-z0-9_\-\u4e00-\u9fff（）()]+\.md"
SCRIPT_PAT = r"scripts/[A-Za-z0-9_\-\u4e00-\u9fff（）()]+\.py"
# ★ 2026-11-29 治 R2-25：新增 template 产物（底盘模板）的对账——
#   原来 REF_PAT 只认 references/、SCRIPT_PAT 只认 scripts/，于是 `template/底盘-该有什么.md`
#   被删/改名，第 5 问照样 PASS ⇒ 判据 17 的产物可被静默移除。
TPL_PAT = r"template/[A-Za-z0-9_\-\u4e00-\u9fff（）()]+\.md"

def stamp_path(root):
    """证据戳路径的**唯一正本**（2026-11-27 治结构）：按「包目录名」取值，不按 skill name。
    verify 与 falsify 都 import 本函数，不许各自抄一份。"""
    name = os.path.basename(os.path.abspath(root).rstrip("\\/"))
    return os.path.join(os.path.expanduser("~"), ".agent-error-cheker", name, "falsify.jsonl")


def state_dir(skill):
    name = os.path.basename(os.path.abspath(skill).rstrip("\\/"))
    d = os.path.join(STATE_ROOT, name)
    os.makedirs(d, exist_ok=True)
    return d


def read_skill(skill):
    p = os.path.join(skill, "SKILL.md")
    return io.open(p, encoding="utf-8").read()


def expected_files(skill):
    """从加载索引表里抓出「该读的文件」。只抓 references/*.md（脚本不算阅读对象）。"""
    sk = read_skill(skill)
    # ★ 2026-11-21 修（台账 D9）：与 verify 的 `idx_heads` 同一组节名——
    #   原先只认 "## 加载索引"，标题写 "## 参考加载" 时 verify PASS 而这里报"校验没发生"。
    #   ★ 2026-11-21 再修：第一次改写成 `head = sk`(字符串) 后，`head[1]` 变成了第 2 个字符
    #     ⇒ 应读恒 0、**自检当场红**——被 postfix_check 抓到，没往下走。恢复二元切片。
    head = []
    for _h in IDX_HEADS:
        if _h in sk:
            head = sk.split(_h, 1)
            break
    if len(head) < 2:
        return []
    # 取到下一个二级标题为止
    body = re.split(r"\n##\s", head[1], maxsplit=1)[0]
    found = set(re.findall(REF_PAT, body))
    # ★ 2026-11-26 修（CF11-c）：加载索引表里都是**短名**（`30-lessons`），
    #   只有举例句带全路径 ⇒ 原抓法**只抓到 1 个**，mark 一条就报"形式层通过"，
    #   而模式 B 明明写着「references/ 下 7 份全读」。⇒ 认这句声明，直接从目录列全。
    _dir = os.path.join(skill, "references")
    if re.search(r"references/[`\s]*下[^\n]{0,20}全读", body) and os.path.isdir(_dir):
        found.update("references/" + f for f in os.listdir(_dir) if f.endswith(".md"))
    return sorted(found)


def ledger_path(skill):
    return os.path.join(state_dir(skill), "ledger.jsonl")


LOAD_ERRORS = []


def load_rows(skill):
    LOAD_ERRORS.clear()          # ★ 每次重读都重置，否则同进程二次调用会重复否决
    p = ledger_path(skill)
    rows = []
    if os.path.isfile(p):
        for i, line in enumerate(io.open(p, encoding="utf-8"), 1):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError as e:
                    # ★ 不静默：坏行会让「已读」凭空消失、让校验结论失真，
                    #   而校验器若无从得知台账已损坏，就会给出一个像样的错结论。
                    msg = "台账第 %d 行不是合法 JSON：%s" % (i, e)
                    LOAD_ERRORS.append(msg)
                    print("  ! %s（不静默）" % msg)
    return rows


def cmd_init(skill):
    exp = expected_files(skill)
    d = state_dir(skill)
    io.open(os.path.join(d, "expected.json"), "w", encoding="utf-8").write(
        json.dumps({"expected": exp, "ts": time.strftime("%Y-%m-%d %H:%M:%S")},
                   ensure_ascii=False, indent=1))
    print("应读清单（%d 个）：" % len(exp))
    for x in exp:
        print("  ·", x)
    print("\n状态目录：%s" % d)
    print("下一步：每读完一个，跑一次 mark（带 landing）。")
    return 0


def cmd_mark(skill, rel, landing):
    if not landing or not landing.strip():
        print("拒绝：--landing 不能为空。落点是「用了它产出什么」，不是「已读」。")
        return 2
    row = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "file": rel, "landing": landing.strip()}
    with io.open(ledger_path(skill), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("已登记：%s（落点：%s）" % (rel, landing.strip()[:40]))
    return 0


def _landing_keys(landing):
    """从落点里抽出「具名标识」：引号内、或冒号/＝后的词。用于在产物里找。"""
    keys = set()
    for m in re.finditer(r"[「『\"“]([^」』\"”]{2,24})[」』\"”]", landing):
        keys.add(m.group(1))
    for m in re.finditer(r"[：:＝=]\s*([A-Za-z0-9_\-\u4e00-\u9fff]{2,24})", landing):
        keys.add(m.group(1))
    return {k for k in keys if len(k) >= 2}


def has_index(skill):
    """包里有没有「## 加载索引」节——决定台账能不能校验。

    ★ 2026-11-20 补（#5）：没有这一节时 `expected_files()` 返回 []，于是
      `miss`／`no_landing` 都空 ⇒ 打印「形式层通过」+ rc=0。
      那是最危险的假绿：**应读 0 个、已登记 0 个，报「应读都登记了」**。
    """
    # ★★★ 2026-11-21 修（台账 H3）：原子串匹配，正文写一句「## 加载索引」就算有，
    #   而 expected_files 抓不到 ⇒ 应读0个却报"形式层通过"rc=0（假绿）。
    #   ⇒ 与 verify 的 idx_heads 同口径：**行首标题**。
    import re as _re3
    _sk = read_skill(skill)
    return any(_re3.search(r"^" + _re3.escape(h), _sk, _re3.M) for h in IDX_HEADS)


def display_path(skill):
    """给人看的台账路径：**能认出在查哪个包**，又不含随机临时名（否则 SELFCHECK_LOG 每次 diff 都脏）。

    ★★★ 2026-11-20 修（#11，作者方异主体审查）：原输出写死 `加载台账校验：<TMP>/probe`——
      ① 用户看不出在查哪份台账（README 承诺路径是 `~/.agent-error-cheker/<包名>/`，工具输出里从不出现）；
      ② `<TMP>` 长得像**未替换的占位符**，而本包恰恰把「未替换占位符」当失败判据 ⇒ 自打嘴巴。
      ⇒ 临时副本固定显示「临时副本」，真实包显示相对路径／包名。
    """
    skill = os.path.abspath(skill)
    base = os.path.basename(skill)
    if "sf_ledger_" in skill or base.startswith("probe"):
        return "临时副本"
    try:
        rel = os.path.relpath(skill, os.getcwd())
        if not rel.startswith(".."):
            return rel.replace("\\", "/")
    except ValueError:
        pass
    return base


def cmd_check(skill, product=None):
    # ★★★ 2026-11-20 修（#5，作者方异主体审查实测）：本包（教材版）无「## 加载索引」节，
    #   check 却报「形式层通过」rc=0——一个什么都查不了的检查报通过，等于给了假绿。
    #   ⇒ 先判「能不能查」，不能查就**明说不能查**并给 rc=1，不许落到「通过」分支。
    if not has_index(skill):
        print("加载台账校验：%s" % display_path(skill))
        print("=" * 60)
        print("\n  X 未找到「## 加载索引」节 —— 应读清单无从生成，**这一次校验没有发生**。")
        print("     （不是通过：查不了的东西不能报「形式层通过」。先补索引节，或明确本包不用台账。）")
        return 1
    exp = expected_files(skill)
    rows = load_rows(skill)
    read = {r["file"]: r.get("landing", "") for r in rows}

    miss = [x for x in exp if x not in read]
    no_landing = [f for f, l in read.items() if not (l or "").strip()]
    not_in_product = []
    if product and os.path.isfile(product):
        text = io.open(product, encoding="utf-8").read()
        for f, l in read.items():
            ks = _landing_keys(l)
            if ks and not any(k in text for k in ks):
                not_in_product.append((f, sorted(ks)))

    print("=" * 60)
    # ★ 输出里不打真实临时路径：路径每次随机 ⇒ `SELFCHECK_LOG` 的 AUTO 段每次重跑都 diff 十几行
    #   ⇒ diff 永远是脏的 ⇒ 人不看 ⇒ 机器段存在但无人读（㉖ 的另一种形态）。只抹前缀无效，须整条 token 化。
    print("加载台账校验：%s" % display_path(skill))
    print("=" * 60)
    print("应读 %d 个｜已登记 %d 个" % (len(exp), len(read)))
    if miss:
        print("\n  X 未读（应读清单里有、台账里没有）：")
        for x in miss:
            print("     ·", x)
    if no_landing:
        print("\n  X 无落点（登记了但没写「产出了什么」）：")
        for x in no_landing:
            print("     ·", x)
    # ★ 2026-11-13 外部审计指出两处：
    #   ① 把静默 except 改成计数＋告警后，**没把计数接进 FAIL 判据**——只算"说出来"，不算"挡住"；
    #   ② 判断顺序错了：先打印「形式层通过」，再打印「不能放行」——**结论读起来是自相矛盾的**。
    #   ⇒ 台账读坏了 ⇒ 已读集合本身不可信 ⇒ 必须**在任何"通过"字样之前**就否决。
    if LOAD_ERRORS:
        print("\n  X 台账有损坏行（%d 处）—— 已读集合不可信，不能放行：" % len(LOAD_ERRORS))
        for e in LOAD_ERRORS:
            print("     · %s" % e)
        print("\n  ★ 这只证明「登记与落点存在」，**不证明你真的读了**——读没读仍归异主体核。")
        return 1
    if not_in_product:
        print("\n  ! 落点在产物里找不到（不判 FAIL，可能是表述差异）：")
        for f, ks in not_in_product:
            print("     · %s  ← 找不着 %s" % (f, ks))
    if not miss and not no_landing:
        print("\n  形式层通过：应读都登记了、落点都写了。")
    print("\n  ★ 这只证明「登记与落点存在」，**不证明你真的读了**——读没读仍归异主体核。")
    return 1 if (miss or no_landing) else 0


def cmd_status(skill):
    rows = load_rows(skill)
    print("台账：%s" % display_path(skill))
    if not rows:
        print("（空）")
    # ★ 坏行不能当「空」——那等于把损坏伪装成干净（⑫ 静默失效）
    if LOAD_ERRORS:
        print("  X 台账有损坏行（%d 处），上面的「空/内容」不可信：" % len(LOAD_ERRORS))
        for e in LOAD_ERRORS:
            print("     · %s" % e)
        return 0
    for r in rows:
        print("  %s  %-34s  %s" % (r.get("ts", ""), r.get("file", ""), r.get("landing", "")[:40]))
    return 0


# ── 自证伪 ────────────────────────────────────────────────
def selftest():
    tmp = tempfile.mkdtemp(prefix="sf_ledger_")
    sk = None
    try:
        cases = []
        # 造一个最小 skill —— ★ 目录名带随机后缀，避免撞真实包名
        sk = os.path.join(tmp, "probe_" + os.path.basename(tmp).replace("sf_ledger_", ""))
        os.makedirs(os.path.join(sk, "references"))
        io.open(os.path.join(sk, "references", "a.md"), "w", encoding="utf-8").write("# a\n")
        io.open(os.path.join(sk, "references", "b.md"), "w", encoding="utf-8").write("# b\n")
        # c.md 故意**不写进表格** —— 只有「全读→列全目录」分支能抓到它（PUB1-f 真证伪用）
        io.open(os.path.join(sk, "SKILL.md"), "w", encoding="utf-8").write(
            "# t\n\n## 加载索引\n\n| s | f |\n|---|---|\n| x | `references/a.md` |\n| y | `references/b.md` |\n\n## 其它\n")
        product = os.path.join(tmp, "p.md")
        io.open(product, "w", encoding="utf-8").write("本文用了「判据甲」和「字段乙」。\n")

        # D 完好：都登记 + 落点在产物里 → 应 PASS
        rc = subprocess_ok(["init", "--skill", sk]) and subprocess_ok(
            ["mark", "--skill", sk, "--file", "references/a.md", "--landing", "产出「判据甲」"]) and subprocess_ok(
            ["mark", "--skill", sk, "--file", "references/b.md", "--landing", "产出「字段乙」"])
        rc2 = cmd_check(sk, product)
        cases.append(("D 完好（都读+有落点+产物可寻）PASS", rc and rc2 == 0, "check_rc=%d" % rc2))

        # A 未读 → 应 FAIL
        reset(sk)
        subprocess_ok(["mark", "--skill", sk, "--file", "references/a.md", "--landing", "产出「判据甲」"])
        rc = cmd_check(sk, None)
        cases.append(("A 少读一个→FAIL", rc == 1, "check_rc=%d" % rc))

        # B 空落点 → mark 直接拒
        reset(sk)
        rc = cmd_mark(sk, "references/a.md", "   ")
        cases.append(("B 空落点→mark 拒绝", rc == 2, "mark_rc=%d" % rc))

        # C 落点不在产物里 → 应报提示（不 FAIL，但要被列出来）
        reset(sk)
        subprocess_ok(["mark", "--skill", sk, "--file", "references/a.md", "--landing", "产出「不存在的词」"])
        subprocess_ok(["mark", "--skill", sk, "--file", "references/b.md", "--landing", "产出「字段乙」"])
        rc = cmd_check(sk, product)
        cases.append(("C 落点不在产物→仅提示", rc == 0, "check_rc=%d（0＝不判FAIL）" % rc))

        # ★ E（2026-11-26 补，PUB1-f）：CF11-c 新增的「references/ 下 N 份全读 ⇒ 列全目录」
        #   分支此前**零覆盖**——selftest 造的 SKILL.md 没有那句声明，改坏仍全绿。
        #   这里在临时包里加该声明，直接验 expected_files 的返回值（不是靠 mark/check 间接测）。
        io.open(os.path.join(sk, "references", "c.md"), "w", encoding="utf-8").write("# c\n")
        _sp = os.path.join(sk, "SKILL.md")
        _txt = io.open(_sp, encoding="utf-8").read()
        # 声明必须插在「加载索引」节内（在下一个 ## 之前）——append 到文件末尾截不到
        _txt = _txt.replace("\n## 其它", "\n**⇒ `references/` 下 3 份全读，不许挑。**\n\n## 其它", 1)
        io.open(_sp, "w", encoding="utf-8").write(_txt)
        got = expected_files(sk)
        # ★ 期望三份：a/b 在表格里，c **只在目录里** —— 新分支不触发则只抓 a/b，E 必红。
        want = sorted(["references/a.md", "references/b.md", "references/c.md"])
        cases.append(("E 全读声明→列全目录", got == want,
                      "抓到=%s 期望=%s" % (got, want)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        # ★ 2026-11-13 外部审计查出：state_dir() 用 basename 拼包外路径，
        #   所以自证伪往 ~/.agent-error-cheker/<临时名>/ 里写了真文件，而 finally 只删 tmp。
        #   ⇒ 自检自己留下过程文件（㉕ 第 4 型：产物出生时没定死期）。现在一并清掉。
        if sk:
            sp = state_dir(sk)
            if os.path.isdir(sp):
                shutil.rmtree(sp, ignore_errors=True)

    print("=" * 60)
    print("loading_ledger 自证伪")
    print("=" * 60)
    ok = True
    for n, passed, note in cases:
        print("  %s  %-34s %s" % ("✓" if passed else "✗", n, note))
        ok &= passed
    print("=" * 60)
    # ★ 2026-11-20 修（#17）：原写死「三向」，实际跑四例（D/A/B/C）——文档改了口、脚本没跟。
    #   ⇒ 用实际用例数，以后再加用例也不会漂（判据 5：数字写死就要能重算）。
    # ★ 2026-11-26 补（PUB1-l）：用例被清空时不许签"可用"（判据 13 自指未验；falsify 有 _EXPECT 空转门禁）
    if len(cases) < 5:
        print("结论：证伪失败 —— 用例只剩 %d 条（应有 5 条），不许签「台账可用」。" % len(cases))
        return 1
    print("结论：%s" % ("%d 例均如预期 —— 台账可用。" % len(cases) if ok else "证伪失败 —— 台账不可信。"))
    return 0 if ok else 1


def reset(sk):
    p = ledger_path(sk)
    if os.path.isfile(p):
        os.remove(p)


def subprocess_ok(argv):
    """内部调用自己的子命令（走 main 的对应分支），返回是否 exit 0。"""
    import subprocess
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__)] + argv,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        return p.returncode == 0
    except Exception as e:
        # ★ 不静默：起不来 与 跑出来是失败 是两回事。
        #   若把「起不来」返回 False，某个本该 FAIL 的用例恰好看上去"符合预期" ⇒ 假绿。
        print("  ! 子进程调用异常（不静默）：%s —— 该用例结果不可采信" % e)
        return False


def main():
    if "--selftest" in sys.argv:
        return selftest()
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("cmd", choices=["init", "mark", "check", "status"])
    ap.add_argument("--skill", required=True)
    ap.add_argument("--file")
    ap.add_argument("--landing")
    ap.add_argument("--product")
    a = ap.parse_args()
    if a.cmd == "init":
        return cmd_init(a.skill)
    if a.cmd == "mark":
        if not a.file or not a.landing:
            print("mark 需要 --file 与 --landing")
            return 2
        return cmd_mark(a.skill, a.file, a.landing)
    if a.cmd == "check":
        return cmd_check(a.skill, a.product)
    return cmd_status(a.skill)


if __name__ == "__main__":
    sys.exit(main())
