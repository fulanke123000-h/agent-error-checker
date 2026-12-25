#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py 的二十七向证伪

★★ 覆盖范围声明（2026-11-29 治 R5-51，诚实划界，不假装修了）：
   本文件 27 条用例**全部打 verify 的八问 ＋ 骨架字段**（第2/3/5/7/8 问为主），
   **不含十八条判据的脚本用例**。原因：十八条判据里多数是**语义判断**
   （"同一事实是否两处都记""缺席的检查有没有""是不是自陈"），脚本验不了——
   硬写只会造出"能绿的东西，却不知道它验的是什么"（判据17 的假门禁形态）。
   ⇒ **十八条判据的证伪靠第7道 8 脑通读（60-governance 第七道），不靠本脚本。**
   这是取舍，不是已解决：说"27 条覆盖了全部判据"就是假话。

   原 verify.py 的二十七向证伪（注入破坏 -> 子进程 -> 断言 FAIL -> 恢复）

为什么必须在子进程：同进程内改文件再调检查，会被模块缓存／文件句柄骗，
出现过「看起来全绿、实则一个文件都没读」的假绿。

二十七向：
  D 完好副本须 PASS（防「检查器恒 FAIL」这种另一种假象）
  A 删加载索引节   -> 第1问须 FAIL
  B 删证伪脚本     -> 第4问须 FAIL
  C 制造断锚（ASCII） -> 第5问须 FAIL
  E 制造断锚（中文名）-> 第5问须 FAIL（防探针只认 ASCII）
  F 制造断锚（脚本）  -> 第5问须 FAIL（孤儿机制）
  G 过期证据戳       -> verify 须拒采信（rc=2），防「跳过 falsify 直接 verify 拿全绿」
  H 删改证据链       -> verify 须拒采信（rc=2），防「篡改自己的执行痕迹」
  I 锚词不在目标文件 -> refcheck 须抓（rc≠0），防「路径在、内容不在」
     （★ 只改 LEDGER 不动 SKILL.md，故不撞指纹）
  J 停机条件缺必需词 → 第 8 问须红
  K 删骨架[加载清单]  → 第 2 问须红（2026-11-26 补）
  L 删骨架[执行痕迹]  → 第 3 问须红（2026-11-26 补）
  M 删主文档「不接什么」→ 第 6 问须红（2026-11-26 补）
  N 删主文档「显式告警」→ 第 7 问须红（2026-11-26 补）
  O 删骨架「本次用到的判据」→ 第 3 问须红（2026-11-27 补·唯一必填）
  P 删骨架「机检项」    → 第 3 问须红（2026-11-27 补·半可核对举证）
  Q 删骨架「覆盖：」    → 第 2 问须红（2026-11-27 补·全翻须给分母）
  R 删骨架「不适用处」  → 第 3 问须红（2026-11-27 补·部分适用举证）
  S 删骨架「人判项」    → 第 3 问须红（2026-11-27 补·半可核对第二格）
  T 删骨架「是否改变结论」→ 第 3 问须红（2026-11-27 补·部分适用第二格）
  U 删骨架「本次最像哪一支：」→ 第 3 问须红（2026-11-27 补·四问产物字段）
  V 删骨架「[必写句]」→ 第 3 问须红（2026-11-27 补·必写句块）
  W 删骨架「[改后回流]」→ 第 3 问须红（2026-11-27 补·自陈之外三块）
  X 删骨架「第几节」→ 第 3 问须红（2026-11-27 补·执行痕迹定位格式）
  Y 改坏 REF_PAT → 第 5 问须红（2026-11-27 补·引用计数下限）
  Y1 删骨架「[决策包]」→ 第 3 问须红（2026-11-29 补·R2-41 新格）
  Y2 删骨架「[版本与时效]」→ 第 3 问须红（2026-11-29 补·R2-41 新格）

临时目录说明：本脚本**全程在 Python 内**用 tempfile 建/删，不经 bash，
故不受「Git Bash 与 Python 路径不通」那条坑影响；也避免在 skills/ 下留残留。
"""
import hashlib
import io
import re
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
VERIFY = os.path.join(HERE, "verify.py")



def pkg_fingerprint(root):
    """被测包的**证据面**指纹：SKILL.md ＋ scripts/*.py ＋ references/*.md ＋ template/**。
    ★ 与 falsify_verify.py 里的同名函数必须逐字一致——不一致时戳永不匹配，会立刻暴露。
    ★★★ 2026-11-13 修正（乙脑指出）：原只含 SKILL.md ＋ scripts/*.py ⇒
       **我改了 references 却不重跑 falsify，verify 仍报「检查器已验证」**。
       实测 16:59：references/10-acceptance.md 改了，verify 报的是 16:55 那次 falsify 的戳 ⇒ 覆盖已失效。
       而 falsify 前几项里（★ 后续扩到哪些用例看源码清单，注释不写死；较新的用例不打这两个文件），C/E/F/I 恰恰打的是 references 与锚词 ⇒ **最容易失效的那部分不在指纹里**。
       ⇒ 现纳入 references/*.md 与 template/（含子目录）。
    """
    h = hashlib.sha1()
    paths = [os.path.join(root, "SKILL.md")]
    for sub in ("scripts", "references", "template"):
        d = os.path.join(root, sub)
        if os.path.isdir(d):
            for base, _dirs, files in os.walk(d):
                paths += sorted(os.path.join(base, f) for f in files
                                if f.endswith((".py", ".md")) and "__pycache__" not in base)
    for p in sorted(paths):
        if os.path.isfile(p):
            h.update(os.path.relpath(p, root).replace("\\", "/").encode("utf-8"))
            with io.open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()

def _chain_of(rec, prev):
    """一条戳的链式哈希。★ 与 verify.py 同名函数必须逐字一致。"""
    payload = json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((payload + "|" + prev).encode("utf-8")).hexdigest()


from loading_ledger import stamp_path, IDX_HEADS   # ★ 戳路径与索引节名正本（2026-11-27 治结构）


def write_stamp(root, allok, out_text=""):
    """把「检查器已验证」写成**包外、append-only、链式哈希**的证据。
    ★ 抗篡改设计（都只能提高成本，不能杜绝）：
      1. 包外存放 —— 包内不留临时产物，且与加载台账同处；
      2. **链式** —— 每条的 prev 指向上一条的 chain，删／改中间任何一条都会断链；
      3. **绑定检查器指纹** —— 跑完又改脚本 ⇒ 指纹对不上；
      4. **记录本次输出摘要** —— 事后能核对"这条戳对应哪次运行"。
    ★ 只写不校验——verify 读它做门槛，避免两脚本成环。
    """
    p = stamp_path(root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    prev = "GENESIS"
    if os.path.isfile(p):
        try:
            with io.open(p, encoding="utf-8") as f:
                lines = [x for x in f.read().splitlines() if x.strip()]
            if lines:
                prev = json.loads(lines[-1]).get("chain") or "GENESIS"
        except (OSError, ValueError) as e:
            # 不静默：旧链读不出来时明说，并按 GENESIS 重开
            print("  ! 旧戳链不可读（不静默）：%s —— 按 GENESIS 重开" % e)
    rec = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fingerprint": pkg_fingerprint(root),
        "result": "all-pass" if allok else "failed",
        "target": os.path.abspath(root),
        "out_digest": hashlib.sha256(out_text.encode("utf-8")).hexdigest(),
        "prev": prev,
    }
    rec["chain"] = _chain_of(rec, prev)
    with io.open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return p


def fresh(tmp):
    # ★★★ 2026-11-13 真修（丙脑实测）：原写死 "probe" ⇒ 两个 falsify 同时跑时
    #   ① 副本目录同名，互相 rmtree；② 更要命的是 probe 戳目录恒为 ~/.agent-error-cheker/probe，
    #   一个进程在 finally 里 rmtree 掉另一个正在写的目录 ⇒ Windows 上 PermissionError 崩溃，
    #   而**崩溃发生在 write_stamp 之前 ⇒ 上一次的 all-pass 戳继续有效 ⇒ verify 照旧报「已验证」**。
    #   ⇒ 崩溃却不是红的，等于没跑还留旧结论（第 2 型「恒真」与第 5 型「配了脚本≠验过」之间）。
    #   修法：每次建副本带 pid ＋ 随机后缀，戳目录随副本名走 ⇒ 互不相干。
    root = os.path.join(tmp, "probe_%d_%s" % (os.getpid(), os.urandom(4).hex()))
    if os.path.isdir(root):
        shutil.rmtree(root)
    # ★ 2026-11-29 治 R2-25：原来 ignore 掉 `template` —— 而 SKILL.md 引用了
    #   `template/底盘-该有什么.md`，verify 第 5 问纳入 TPL_PAT 对账后副本必然「缺失」⇒
    #   D 项完好副本报 FAIL（实测 rc=1 PASS=7 FAIL=1），证伪被误判为"检查器坏"。
    #   ⇒ 不再排除 template（它本就是包的一部分：骨架+底盘模板）。
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return root


def run(root):
    try:
        p = subprocess.run(
            [sys.executable, VERIFY, "--target", root],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        print("  !! 取证通道异常：%s" % e)
        return -99, str(e)


def main():
    print("=" * 62)
    print("verify.py 二十七向证伪（二十六破坏 + 完好对照）")
    print("=" * 62)
    tmp = tempfile.mkdtemp(prefix="skillforge_falsify_")
    cases = []
    try:
        # D 完好副本须 PASS
        # ★ 容忍 rc=2：那表示「八问全过、但副本没有包外证据戳」——戳按包名存放，
        #   副本名不同 ⇒ 必然无戳。这是设计，不是缺陷；rc=2 仍代表八问全过。
        root = fresh(tmp)
        rc, out = run(root)
        # ★★ 2026-11-13 修（B 自指 ①）：原断言只看 rc in (0,2)，而 rc=2 是「不可采信」不是 PASS。
        #   实测：rc=2 时八问确实跑了（10 个 PASS 行）。⇒ 断言改为**锚在八问输出上**：
        #   须无 FAIL，且 PASS 行 ≥ 7。**只看退出码 = 没测它声称要测的东西。**
        # ★ 2026-11-13 修：原写法数「含 FAIL 的行」⇒ 把「提示（不计 FAIL）」那句也算进去，
        #   于是 PASS=10 FAIL=1 恒成立、D 项永远判不过。只认真正的「FAIL 第N问」行。
        _n_pass = len([l for l in out.splitlines() if re.match(r"\s+PASS\s+第", l)])
        _n_fail = len([l for l in out.splitlines() if re.match(r"\s+FAIL\s+第", l)])
        # ★★ 2026-11-27 修（PUB8）：新装出来的包**占位符必然没填** ⇒ 第 2 问必红，
        #   而 D 项判「无 FAIL」⇒ 判成「检查器不可信」。用户第一次跑 falsify 就被告知工具坏了。
        #   ⇒ 「只有第 2 问因未替换占位符而红」= 未填完，不是检查器坏：放行，但必须写明。
        #   ★ 2026-11-27 再修（PUB8 第三层）：初版只判 `"第2问" in out`——而八问**每次都打印**第2问结果行
        #     ⇒ 等价于「只要 1 条 FAIL 就放行」，实测把第7问改红也被放过。
        #     ⇒ 必须**逐行**判：唯一的 FAIL 行是第 2 问，且它的理由确实是未替换占位符。
        _fail_lines = [l for l in out.splitlines() if re.match(r"\s+FAIL\s+第", l)]
        _only_ph = (len(_fail_lines) == 1
                    and re.search(r"FAIL\s+第2问", _fail_lines[0]) is not None
                    and "未替换占位符" in _fail_lines[0])
        ok_d = rc in (0, 1, 2) and (_n_fail == 0 or _only_ph) and _n_pass >= 7
        _base_rc = rc          # G/H 要用：基线业务不过，就测不了「证据不采信」
        if not ok_d and _n_fail >= 5:
            # ★★★ 2026-11-20 补（#2）：教材版八问本就多条 FAIL ⇒ 不存在「完好副本」，
            #   D 项无法验证「检查器不是恒 FAIL」。记 SKIP 并说明，不伪造通过、也不算失败。
            cases.append(("D 完好副本：八问全过（允许仅第2问因占位符红，PASS≥7）", None,
                          "SKIP：教材版八问本就 %d 条 FAIL，无完好副本可比（rc=%d PASS=%d FAIL=%d）"
                          % (_n_fail, rc, _n_pass, _n_fail)))
        else:
            cases.append(("D 完好副本：八问全过（rc=2 允许，但须无 FAIL 且 PASS≥7）", ok_d,
                          "rc=%d PASS=%d FAIL=%d" % (rc, _n_pass, _n_fail)))
        if rc not in (0, 2):
            print("  !! 完好副本输出：\n%s" % out[:700])

        # A 删加载索引
        # ★★★ 2026-11-20 修（#2，作者方异主体审查发现）：
        #   旧版直接 `assert "## 加载索引" in s` ⇒ 教材版／未装加载索引的包上**裸抛 AssertionError**，
        #   后面 B–I 一项都不跑，连结论行都不打印——最常见的失败恰好绕过「空跑不得签发」的 guard。
        #   而且此处**不能**改成「断言第1问应FAIL」了事：本包第 1 问本来就 FAIL（没有索引节），
        #   删无可删，断言恒真 ⇒ 那是**假绿**（用例通过但没证明任何事）。
        #   ⇒ 无此节时记 SKIP（None），由汇总处扣除并设上限，防「全 SKIP 仍签发」。
        root = fresh(tmp)
        p = os.path.join(root, "SKILL.md")
        s = io.open(p, encoding="utf-8").read()
        # ★ 与 verify idx_heads 同一组（2026-11-21，台账 D9）；三个名字都不在才算"没有索引节"
        if not any(h in s for h in IDX_HEADS):
            cases.append(("A 删索引→第1问 FAIL", None,
                          "SKIP：本包无「## 加载索引」节（第1问本就FAIL，删无可删，断言会恒真）"))
        else:
            # ★★★ 2026-11-21 修（台账 F3）：判定用 `any(IDX_HEADS)`、破坏却写死
            #   `replace("## 加载索引")` ⇒ 别名节名的包**注入零破坏**却声称测了 A。
            #   ⇒ 找到哪个名字真在，就破坏哪个；并断言真的变了。
            _hit = next((h for h in IDX_HEADS if h in s), None)
            _broken = s.replace(_hit, "## （已破坏）", 1) if _hit else s
            assert _broken != s, "A 项注入失败——没真破坏任何节名"
            io.open(p, "w", encoding="utf-8").write(_broken)
            rc, out = run(root)
            cases.append(("A 删索引→第1问 FAIL", (rc != 0) and (bool(re.search(r"FAIL\s+第1问", out))), "rc=%d" % rc))

        # B 删证伪脚本
        root = fresh(tmp)
        os.remove(os.path.join(root, "scripts", "falsify_verify.py"))
        rc, out = run(root)
        cases.append(("B 删证伪脚本→第4问 FAIL", (rc != 0) and (bool(re.search(r"FAIL\s+第4问", out))), "rc=%d" % rc))

        # C 断锚（ASCII 文件名）
        root = fresh(tmp)
        with io.open(os.path.join(root, "SKILL.md"), "a", encoding="utf-8") as f:
            f.write("\n<!-- probe --> references/__MISSING_PROBE__.md\n")
        rc, out = run(root)
        cases.append(("C 断锚→第5问 FAIL", (rc != 0) and (bool(re.search(r"FAIL\s+第5问", out))), "rc=%d" % rc))

        # E 中文名断锚 —— 防止探针只认 ASCII 而"看不见"中文引用
        # 这是第 5 类失效（用检索代替阅读）在门禁自己身上的复现：
        # 匹配模式太窄 ⇒ 查无 ⇒ 当成没有 ⇒ 照样 PASS。
        root = fresh(tmp)
        with io.open(os.path.join(root, "SKILL.md"), "a", encoding="utf-8") as f:
            f.write("\n<!-- probe --> references/中文探针.md\n")
        rc, out = run(root)
        cases.append(("E 中文名断锚→第5问 FAIL", (rc != 0) and (bool(re.search(r"FAIL\s+第5问", out))), "rc=%d" % rc))

        # F 脚本断锚 —— 孤儿机制（结构层断链）
        # SKILL.md 说「跑 scripts/x.py」但文件不存在时，不能静默放过。
        root = fresh(tmp)
        with io.open(os.path.join(root, "SKILL.md"), "a", encoding="utf-8") as f:
            f.write("\n<!-- probe --> python scripts/__MISSING_PROBE__.py\n")
        rc, out = run(root)
        cases.append(("F 脚本断锚→第5问 FAIL", (rc != 0) and (bool(re.search(r"FAIL\s+第5问", out))), "rc=%d" % rc))

        # G 证据戳门槛 —— 防「跳过 falsify 直接 verify 拿全绿」
        # ★ 2026-11-13 修：原版写的是 falsify.stamp，而 verify 只认 falsify.jsonl ⇒
        #   实际撞的是「读不到文件」分支，「指纹不匹配」那条比较从未被执行到。
        #   这是本包自己诊断的「假绿」：用例过了，但它测的不是声称要测的东西。
        #   现在造一条**链自洽、但指纹错误**的记录，才能真正打到指纹分支。
        root = fresh(tmp)
        probe = os.path.basename(os.path.abspath(root).rstrip("\\/"))
        pdir = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", probe)
        os.makedirs(pdir, exist_ok=True)
        rec_g = {"ts": "probe", "fingerprint": "0" * 40, "result": "all-pass",
                 "target": root, "out_digest": "0" * 64, "prev": "GENESIS"}
        rec_g["chain"] = _chain_of(rec_g, "GENESIS")
        with io.open(os.path.join(pdir, "falsify.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(rec_g, ensure_ascii=False) + "\n")
        try:
            rc, out = run(root)
        finally:
            # 探针戳必须当场清掉，否则自己就犯了「过程文件没死期」（㉕ 第 4 型）
            shutil.rmtree(pdir, ignore_errors=True)
        # 断言必须落在**指纹分支**的那句输出上，不能只看 rc=2（缺文件也是 rc=2）
        # ★★★ 2026-11-20 补（#2）：基线业务就没过（rc∉{0,2}）时，verify 停在第 1 层业务判定，
        #   压根走不到证据核验 ⇒ 这条**测不了**，SKIP 而不是判失败。
        if _base_rc not in (0, 2):
            cases.append(("G 指纹不匹配→拒绝采信", None,
                          "SKIP：基线 rc=%d（业务未过），走不到证据核验层，无法区分「业务FAIL」与「不采信」"
                          % _base_rc))
        else:
            cases.append(("G 指纹不匹配→拒绝采信",
                          (rc == 2) and ("已过期" in out),
                          "rc=%d 命中指纹分支=%s" % (rc, "已过期" in out)))

        # H 证据链完整性 —— 删改历史必须被发现（针对「篡改自己的执行痕迹」）
        root = fresh(tmp)
        probe = os.path.basename(os.path.abspath(root).rstrip("\\/"))
        pdir = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", probe)
        pjsonl = os.path.join(pdir, "falsify.jsonl")
        try:
            for i in (1, 2, 3):
                write_stamp(root, True, "probe-%d" % i)
            lines = [x for x in io.open(pjsonl, encoding="utf-8").read().splitlines() if x.strip()]
            # H-a：改写链内第一条的内容，但不重算 chain
            r0 = json.loads(lines[0])
            r0["result"] = "failed"
            lines[0] = json.dumps(r0, ensure_ascii=False)
            with io.open(pjsonl, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
            rc_h1, out_h1 = run(root)
            # H-b：删掉首条，伪造「历史很短」
            with io.open(pjsonl, "w", encoding="utf-8") as f:
                f.write("\n".join(lines[1:]) + "\n")
            rc_h2, out_h2 = run(root)
        finally:
            shutil.rmtree(pdir, ignore_errors=True)
        ok_h = ((rc_h1 == 2) and ("哈希对不上" in out_h1)
                and (rc_h2 == 2) and ("链断裂" in out_h2))
        if _base_rc not in (0, 2):
            cases.append(("H 删改链内记录→拒采信", None,
                          "SKIP：基线 rc=%d（业务未过），走不到证据链核验层" % _base_rc))
        else:
            cases.append(("H 删改链内记录→拒采信", ok_h, "改写rc=%d 删首rc=%d" % (rc_h1, rc_h2)))

        # I 锚词不在目标文件 —— 自造探针（不动 SKILL.md 的既有内容，故不撞指纹）
        # ★★★ 2026-11-20 修（#2）：旧版改 `root/LEDGER.md` 的「治理台账」锚词，而台账已移出包外
        #   ⇒ 用户侧必 FileNotFoundError。改用自造探针，不依赖任何可选文件。
        #   并且补上**基线对照**：旧版只验「破坏后红」，没验「破坏前绿」——
        #   若 refcheck 恒 FAIL，那一项也会「通过」，等于没测。
        root = fresh(tmp)
        probe = os.path.join(root, "anchor-probe.md")
        with io.open(probe, "w", encoding="utf-8") as f:
            f.write("# 探针\n\n## 真锚词\n")
        sk = os.path.join(root, "SKILL.md")
        with io.open(sk, "a", encoding="utf-8") as f:
            f.write("\n见 `anchor-probe.md` 的「真锚词」\n")

        def _rc_refcheck():
            r = subprocess.run([sys.executable, os.path.join(root, "scripts", "refcheck.py"),
                                "--skill", root], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        # ★ 2026-11-20 再修：原判据要求基线 rc==0，但**源包自己可能有悬空引用**（那是被测对象的问题，
        #   不是检查器的问题）⇒ 会把 I 项误判成失败。改为只看**探针锚词**的判定，与基线 rc 无关。
        rc_base, out_base = _rc_refcheck()
        base_ok = ('没有「真锚词」' not in out_base)       # 基线：不该报探针锚词
        with io.open(probe, "w", encoding="utf-8") as f:
            f.write("# 探针\n\n## 改掉了\n")
        rc_broken, out_broken = _rc_refcheck()
        broken_ok = ('没有「真锚词」' in out_broken)       # 破坏后：必须点名探针锚词
        # ★ 2026-11-21 修（台账 J7）：原只断言文本，rc 只被打印 ⇒ refcheck 恒 rc=1 也过。
        #   ⇒ 断言里加「破坏后 rc≠0」。
        cases.append(("I 锚词不在目标文件→refcheck 抓", base_ok and broken_ok and rc_broken != 0,
                      "基线报探针=%s 破坏后点名=%s（rc %d→%d）"
                      % (not base_ok, broken_ok, rc_base, rc_broken)))

        # J 停机条件缺必需词 → 第 8 问须红（2026-11-25 补，判据 1＋8）
        #   ★ 背景：第 8 问从 A 到 I、从 2026-11-13 到现在**没有自动化用例**（状态表记的 v1.1.1 那次是**人手验的**；
#     2026-11-25 校正，台账 V7：原写"没有任何用例攻过"，抹掉了人手那次）。
        #     按判据 1（假绿：**没见过它报错** ⇒ 不知道它在不在工作）⇒ 不知道它会红；按判据 8（**门禁反噬**：恒绿的门禁先疑）⇒ 该攻一次。
        #   ⇒ 本用例把它攻一次：删掉「停机条件」节内的「证据等级」，第 8 问必须 FAIL。
        root = fresh(tmp)
        _sk8 = os.path.join(root, "SKILL.md")
        _t8 = io.open(_sk8, encoding="utf-8").read()
        # ★ 修（2026-11-25 首跑即失败）：原用 `(?=\n## )` 要求后面还有 `## `，
        #   而「停机条件」是**最后一节**（在 SKILL.md 里搜 `## 停机条件` 只在末尾出现一次，后面没有别的 `## `）⇒ 节匹配 False，
        #   一个词都没删，用例自己报 False。⇒ 与 verify 同口径：无下一节时取 4000 字兜底。
        _m8 = re.search(r"^## 停机条件.*?$", _t8, re.M)
        _ok8 = False
        if _m8:
            _nx8 = re.search(r"^## ", _t8[_m8.end():], re.M)
            _blk8 = _t8[_m8.end():_m8.end() + (_nx8.start() if _nx8 else 4000)]
            if "证据等级" in _blk8:
                _t8 = (_t8[:_m8.end()] + _blk8.replace("证据等级", "【已删】")
                       + _t8[_m8.end() + len(_blk8):])
                io.open(_sk8, "w", encoding="utf-8").write(_t8)
            _r8 = subprocess.run([sys.executable, os.path.join(root, "scripts", "verify.py"),
                                  "--target", root], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace")
            _o8 = (_r8.stdout or "") + (_r8.stderr or "")
            _ok8 = bool(re.search(r"FAIL\s+第8问", _o8))
        cases.append(("J 停机条件缺证据等级→第8问抓", _ok8,
                      "删词后第8问 FAIL=%s" % _ok8))

        # ─── Y：引用计数下限（2026-11-27 补，PUB8）──────────────────────────
        #   ★ 本轮修的假绿：REF_PAT 改坏 ⇒ refs 为空 ⇒ 第 5 问照样 PASS（"零引用"被当成"没有断链"）。
        #   ★ 机制不同：这次要改的是**脚本**（loading_ledger.py 里的正则），不是 SKILL.md
        #     ⇒ 不能走上面那个"抹骨架字符串"的循环，单独跑。
        #   ★★ 2026-11-27 再修（PUB8 第三层）：初版用 `REF_PAT\s*=\s*r"[^"]*"` 注入——
        #     **依赖字面引号形式**，正本改成单引号/多行就静默失效，还反过来报"检查器不可信"。
        #     ⇒ 改成"把 REF_PAT 那一行的 r-string 内容整体换掉"，兼容单双引号；
        #        取不到就 **SKIP 并说明**（不伪造通过、也不算失败），别让注入写法的局限冒充检查器故障。
        _root = fresh(tmp)
        _ll = os.path.join(_root, "scripts", "loading_ledger.py")
        _injected = False
        if os.path.isfile(_ll):
            _t = io.open(_ll, encoding="utf-8").read()
            _t2 = re.sub(r'(REF_PAT\s*=\s*r)(["\'])[^"\']*\2', r'\1\2NEVER_MATCH_XXX\2', _t, count=1)
            if _t2 != _t:
                io.open(_ll, "w", encoding="utf-8").write(_t2)
                _injected = True
        if not _injected:
            cases.append(("Y 改坏 REF_PAT→第5问 FAIL（引用下限）", None,
                          "SKIP：没能定位 REF_PAT 的 r-string（写法变了？注入器需同步，不是检查器坏）"))
        else:
            _ry = subprocess.run([sys.executable, os.path.join(_root, "scripts", "verify.py"),
                                  "--target", _root], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace")
            _oy = (_ry.stdout or "") + (_ry.stderr or "")
            _ok_y = bool(re.search(r"FAIL\s+第5问", _oy))
            cases.append(("Y 改坏 REF_PAT→第5问 FAIL（引用下限）", _ok_y,
                          "改坏正则后第5问 FAIL=%s" % _ok_y))



        # ─── K/L/M/N：第 2/3/6/7 问此前**从无用例**（2026-11-26 补，台账 CF5）────────
        #   ★ 背景：A–J 十项只攻第 1/4/5/8 问。实测把这四问改成恒真，falsify 照样签「可信」
        #     ⇒ 判据 13「把主检改成恒空，它自己红吗」对这四问**不成立**。
        #   ★ 四个用例共用同一手法：在副本里把那问依赖的**字符串**抹掉，子进程跑 verify，断言该问 FAIL。
        for _tag, _needle, _want, _desc in (
            ("K", "[加载清单]", "第2问", "删骨架[加载清单]"),
            ("L", "[执行痕迹]", "第3问", "删骨架[执行痕迹]"),
            ("M", "不接什么", "第6问", "删主文档「不接什么」"),
            ("N", "显式告警", "第7问", "删主文档「显式告警」"),
            ("O", "本次用到的判据", "第3问", "删骨架「本次用到的判据」（唯一必填）"),
            ("P", "机检项", "第3问", "删骨架「机检项」（半可核对举证格）"),
            ("Q", "覆盖：", "第2问", "删骨架「覆盖：」（全翻须给分母）"),
            ("R", "不适用处", "第3问", "删骨架「不适用处」（部分适用举证格）"),
            ("S", "人判项", "第3问", "删骨架「人判项」（半可核对第二格）"),
            ("T", "是否改变结论", "第3问", "删骨架「是否改变结论」（部分适用第二格）"),
            ("U", "本次最像哪一支：", "第3问", "删骨架「本次最像哪一支：」（四问产物字段）"),
            ("V", "[必写句]", "第3问", "删骨架「[必写句]」（必写句块）"),
            ("W", "[改后回流]", "第3问", "删骨架「[改后回流]」（自陈之外三块）"),
            # ★ 2026-11-27 修（PUB8）：原用「第几节」单删——但 verify 第3问判据是
            #   `第几节 in 骨架 or 第几行 in 骨架`，骨架里两者都有 ⇒ 删一个另一个兜住，用例恒红（新包永不合格）。
            #   ⇒ 改成删**两个都删**才验；用 `[改后回流]` 之后那个只有一个的写法不行，故这里改攻 `[异主体]`。
            ("X", "[异主体]", "第3问", "删骨架「[异主体]」（自陈之外三块）"),
            # ★ 2026-11-29 治 R2-41：新增三格原不设防，删掉照样 PASS（实测）。
            ("Y1", "[决策包]", "第3问", "删骨架「[决策包]」（本轮新格）"),
            ("Y2", "[版本与时效]", "第3问", "删骨架「[版本与时效]」（本轮新格）"),
            ("Y3", "开工时落了什么", "第3问", "删骨架「开工时落了什么」（开工闸四样落点）"),
            ("Y4", "RED=", "第3问", "删骨架「RED=」（RED 证据分档槽）"),
        ):
            _root = fresh(tmp)
            _sp = os.path.join(_root, "SKILL.md")
            _txt = io.open(_sp, encoding="utf-8").read()
            # ★ 2026-12-22：造红范围与 verify 的 `_skeleton` 完全一致（「## 交付物骨架」到下一个 `## `），
            #   只在该节内抹掉所有出现；原全局 replace 会连正文/方法论里的说明句一并抹掉，用例失真。
            import re as _re
            _sm = _re.search(r"## 交付物骨架(.*?)(?=\n## )", _txt, _re.S)
            if _desc.startswith("删骨架"):
                _a, _b = (_sm.start(), _sm.end()) if _sm else (-1, -1)
                _hit = _a >= 0 and _needle in _txt[_a:_b]
                if _hit:
                    _txt = _txt[:_a] + _txt[_a:_b].replace(_needle, "【已删】") + _txt[_b:]
            else:
                _hit = _needle in _txt
                if _hit:
                    _txt = _txt.replace(_needle, "【已删】")
            if _hit:
                io.open(_sp, "w", encoding="utf-8").write(_txt)
            _r = subprocess.run([sys.executable, os.path.join(_root, "scripts", "verify.py"),
                                 "--target", _root], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
            _out = (_r.stdout or "") + (_r.stderr or "")
            _red = bool(re.search(r"FAIL\s+" + _want, _out))
            cases.append(("%s %s→%s 抓" % (_tag, _desc, _want), _hit and _red,
                          "词在=%s 删后%s FAIL=%s" % (_hit, _want, _red)))

    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        print("  恢复：临时目录已清理，源目录未改动。")

    print("-" * 62)
    # ★★★ 2026-11-13 全量自检（丙脑实测）抓到的**最深一洞**：
    #   用例集合被清空（如一行 `cases[:] = []` 或某个 try 提前 return）时，
    #   下面的 for 一次也不跑 ⇒ allok 仍为 True ⇒ **打印「八向均被抓出、检查器可信」，并签发 all-pass 戳**。
    #   ⇒ 整套门禁可以被一行代码合法地关掉，而且盖的是「已验证」的章。
    #   修法：先断言用例数与实际执行数都够，**否则一律判失败**（宁可红灯，不许空转签发）。
    _EXPECT = 29
    # 二十六破坏 + 完好对照
    # ★★★ 2026-11-20 补（#2）：允许 SKIP（cases 里 ok=None），但**必须有上限**——
    #   否则「全部 SKIP」就成了新的空转路径，比原来的崩溃更隐蔽（它会打印「可信」）。
    #   上限 4：教材版确实有 4 项不适用（A 无索引节／D 无完好副本／G、H 走不到证据核验层）。
    _SKIP_MAX = 4
    _skipped = sum(1 for _, ok, _ in cases if ok is None)
    _ran = len(cases) - _skipped
    if len(cases) < _EXPECT or _skipped > _SKIP_MAX or _ran < _EXPECT - _SKIP_MAX:
        print("结论：证伪失败 —— 跑 %d 项、跳过 %d 项、共 %d 项（应 %d 项，最多跳过 %d 项）。"
              "**空跑与全跳过都不得签发可信**。" % (_ran, _skipped, len(cases), _EXPECT, _SKIP_MAX))
        try:
            print("  失败戳：%s" % write_stamp(SRC, False, "ran=%d skip=%d<%d" % (_ran, _skipped, _EXPECT)))
        except OSError as e:
            print("  ! 失败戳写入失败（不静默）：%s" % e)
        return 1
    # ★★★ 2026-11-29 修（上架自检 S5-56）：原来结论只由一句 `allok &= ok` 累积决定。
    #   实测：把这一句改成 `allok &= True`，25 项里当场打两个 ✗，**仍然输出"检查器可信"并签发 all-pass 戳**。
    #   ⇒ 改成**独立计数**（不从同一个累积变量推结论），并断言计数自洽。
    #   ★★★ 局限（2026-11-29 上架前自检第6脑**实测**，不宣称解决）：
    #     把 cases 每项的结果整体改成 True（`cases[:]=[(n,True,note)...]`）——**新增一行即可**，
    #     独立计数与自洽断言（n_ok+n_fail+n_skip==25）全都通过，签发 all-pass 戳。
    #     ⇒ 原注释"要改三处"是**错的**（实测一处就够）。
    #     为什么无法根治：verify 核 fingerprint/链/result，但**拿不到当时的真实输出**去核 out_digest；
    #     同权限的人改完再重签，戳自洽且指纹对得上。**这是自指问题的极限，写清边界，不假装修了。**
    #     防线仍在：①改包内脚本 ⇒ 指纹变 ⇒ verify rc=2 ②删改历史戳 ⇒ 断链。
    #     代价：包内有写权限的人能把假验证伪装成真验证——**判据 13 说的"验它的那个人不存在"**。
    n_ok = n_fail = n_skip = 0
    for name, ok, note in cases:
        mark = "SKIP" if ok is None else ("✓" if ok else "✗")
        print("  %-4s %-34s %s" % (mark, name, note))
        if ok is None:
            n_skip += 1
        elif ok:
            n_ok += 1
        else:
            n_fail += 1
    # 自洽断言：三个计数必须正好覆盖实际跑的项数，否则说明计数逻辑被动过
    #   ★ 2026-11-29 实测（S5-56）：故意制造计数不一致（✓25+✗25≠25）⇒ 本断言当场报"证伪失败"。
    if n_ok + n_fail + n_skip != len(cases):
        print("结论：证伪失败 —— **计数自洽性检查不过**（✓%d + ✗%d + SKIP%d ≠ 共 %d 项）。"
              "聚合逻辑可能被改动，禁止签发。" % (n_ok, n_fail, n_skip, len(cases)))
        try:
            print("  失败戳：%s" % write_stamp(SRC, False, "count-mismatch"))
        except OSError as e:
            print("  ! 失败戳写入失败（不静默）：%s" % e)
        return 1
    # 本次二十七向的实际结果摘要 —— 写进戳，事后可核对"这条戳对应哪次运行"
    summary = " | ".join("%s=%s(%s)" % (n, ok, note) for n, ok, note in cases)
    print("=" * 62)
    # ★★★ 2026-11-29 实测（S5-56）：原来靠 `allok` 变量——把它改成 True 就能盖章。
    #   ⇒ 结论**直接读 n_fail**，不再经过任何中间布尔量（改 allok 已无效）。
    if n_fail > 0:
        print("结论：证伪失败 —— **%d 项没抓到**，检查器不可信，禁止使用。" % n_fail)
        try:
            print("  失败戳：%s" % write_stamp(SRC, False, summary))
        except OSError as e:
            print("  ! 失败戳写入失败（不静默）：%s" % e)
        return 1
    print("结论：%d 项如预期、%d 项跳过（共 %d 项）。" % (_ran, _skipped, len(cases)))
    print("  ★ 计数留痕：✓%d ＋ ✗%d ＋ SKIP%d ＝ %d（可人工复核，任何人可用这三数对账）"
          % (n_ok, n_fail, n_skip, len(cases)))
    if _skipped:
        # ★★★ 2026-11-20 自我纠正（作者指出「你修问题的方式本身可能在消音」）：
        #   上一版这里是「打印『跳过不证明』但照签 all-pass 戳、rc=0」——**那正是消音**：
        #   话说了，但下游（verify 核链）只看戳和 rc，不看那句话 ⇒ 4 项没验却盖了「可信」章。
        #   而且 `_SKIP_MAX=4` 被**恰好用满**，说明这个上限是替当前状态量身定的（推错的期望值）。
        #   ⇒ 现在：**有跳过就不签可信戳，rc=2（不采信）**。红就是红，不用 SKIP 把红洗成绿。
        print("  ⛔ **不签发可信戳**：只验了 %d/%d 项。跳过项不证明任何事，因此本次结论**不可采信**（rc=2）。"
              % (_ran, _EXPECT))
        print("     要拿到可信戳，需要被验包本身能支撑那 %d 项（有加载索引节／有完好副本／业务能过）。" % _skipped)
        try:
            print("  不采信记录：%s" % write_stamp(SRC, False, "partial ran=%d skip=%d" % (_ran, _skipped)))
        except OSError as e:
            print("  ! 记录写入失败（不静默）：%s" % e)
        return 2
    print("  ⇒ 二十六破坏 ＋ 完好对照全部实跑，检查器可信。")
    try:
        sp = write_stamp(SRC, True, summary)
        print("  证据链：%s" % sp)
        print("  ★ verify.py 核对此链：**无记录 / 记录为失败 / 指纹对不上 / 链断裂 ⇒ 只给「不可采信」（rc=2）**。")
        print("  ★ 局限（不宣称解决）：同权限下伪造一条自洽的链**仍有可能**；链的作用是让**删改历史**留下断点。")
    except OSError as e:
        print("  ! 证据戳写入失败（不静默）：%s —— 此时 verify 会判「检查器未验证」" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
