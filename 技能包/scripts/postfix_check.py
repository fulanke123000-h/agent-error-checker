#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""postfix_check.py — 每轮修完之后必须跑一次的回归检查。

**它治什么**（2026-11-21 实测）：
  本包连续三轮「修 A 引入 B」——
  · 第一轮修 22 条 → 引入 8 条
  · 第二轮修 15 条 → 引入 9 条
  · 第三轮修 9 条 → 全量复查又查出 32 条
  根因不是「修错了」，是**修完只跑「目标检查通过」，没跑「全量回归」**。

**它做什么**：
  1. 跑全部检查（verify 八问／refcheck／number_audit／repeat_scan／三个 selftest／编译／init 端到端／台账回灌+形式）
     ★ falsify **默认不跑，只读现成戳**（2026-11-21 修，台账 J3：原写"跑 falsify 九项"，
       而 F2 那次已把默认行为改成只读——**注释改了、这里没跟，正是本脚本要治的病**）。
       要真跑加 `--resign`。
  2. 逐项打印 rc，汇总一行
  3. 结束时打印**三个必答问**——那是消音自查，只能人答

**它不做什么**：不判断「修得对不对」。它只保证「没有一项从绿变红而你不知道」。

用法：
    python scripts/postfix_check.py            # 全跑
    python scripts/postfix_check.py --quiet    # 只出汇总与自问
    python scripts/postfix_check.py --resign   # 顺带重签 falsify 戳（写状态，显式才做）
退出码：0=全绿；1=有项变红（此时**不许宣布这轮修完**）。
"""
import io
import os
import re
import subprocess
import sys
# ★ 证据戳路径正本在 loading_ledger（2026-11-27 治结构）
from loading_ledger import stamp_path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ★★★ 2026-11-29 治 R5-65：**作者包 ≠ 用户包**。原不分 ⇒ 用户包首跑 5 项结构性必红
#   （falsify 无链／verify 骨架未填／refcheck／init 端到端调不到生成器／台账未建），
#   用户按文档做得全对仍然红 ⇒ 判据8 常亮红灯 ⇒ 他只会整体忽略这套门禁。
#   判定：`init_skill.py` 是生成器、按设计不进用户包 ⇒ 它存在＝作者包。
IS_AUTHOR = os.path.isfile(os.path.join(HERE, "init_skill.py"))
# ★ 2026-11-29 治 R6-22：原有一个 `_USER_SOFT` 六项白名单，**全包零引用**（R5-91 改用 _cond 后没删），
#   读码的人会以为"按包身份降级"还在——已删。现在只认 `_cond` 的项级事实。


def run(rel, args, timeout=300):
    """跑一个脚本，返回 (rc, 摘要)。超时视为失败——超时也是异常状态。"""
    p = os.path.join(HERE, rel)
    if not os.path.isfile(p):
        return (99, "脚本不存在")
    try:
        r = subprocess.run([sys.executable, p] + args, cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        return (r.returncode, out)
    except subprocess.TimeoutExpired:
        return (98, "超时")
    except OSError as e:
        return (97, "跑不起来：%s" % e)


def brief(out, n=60):
    for ln in (out or "").splitlines():
        s = ln.strip()
        if s and not s.startswith(("=", "-", "★")):
            return s[:n]
    return ""


def main():
    quiet = "--quiet" in sys.argv
    resign = "--resign" in sys.argv
    items = []

    # ① falsify 全部用例（项数不写死，看脚本自己报告） —— ★★★ 2026-11-21 修（台账 F2）：原样**默认重签**，
    #   把 verify「改了脚本没重验 ⇒ rc=2 不可采信」的门禁结构性抹掉：
    #    实测 改坏成恒绿 → verify rc=2 → 跑 postfix_check → verify rc=0。
    #   ⇒ 默认**只跑不签**（`falsify_verify.py --check` 若不支持，就跳过这项并显式说明）；
    #     `--resign` 才写入新戳——**重签必须是显式动作，不能是回归检查的副作用**。
    if resign:
        rc, out = run("falsify_verify.py", [])
        items.append(("falsify 全部用例（--resign 重签）", "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))
    else:
        # ★★★ 2026-11-21 再修：**不调用 falsify_verify 的任何入口**——
        #   实测 `falsify_verify.py --check` 被它当普通运行**照样写戳**（16→17 行），
        #   verify 随即从 rc=2 变 rc=0。⇒ 只读现成戳的最后一条，判 result 是否 all-pass。
        # ★★★ 2026-11-29 修（S5-60）：原来**自己读最后一行**判 result——不验链、不验指纹，
        #   手写一行 `{"result":"all-pass"}` 就能让它绿，而 verify 那边是**验链**的。
        #   ⇒ 两个检查器对同一条证据的口径相反。现改为**复用 verify 的验链实现**（只读，不成环）。
        _sys_path = os.path.dirname(os.path.abspath(__file__))
        if _sys_path not in sys.path:
            sys.path.insert(0, _sys_path)
        try:
            from verify import read_falsify_stamp as _rfs
            _rec, _why = _rfs(ROOT)
            if _rec is None:
                sev = "未核" if "未找到" in _why or "为空" in _why else "FAIL"
                items.append(("falsify 戳（只读·验链）", sev, _why or "无记录"))
            elif _rec.get("result") == "all-pass":
                items.append(("falsify 戳（只读·验链）", "PASS", "链校验通过，末条 all-pass"))
            else:
                items.append(("falsify 戳（只读·验链）", "FAIL", "链校验通过但末条 result=%s" % _rec.get("result")))
        except Exception as e:
            items.append(("falsify 戳（只读·验链）", "未核", "复验链失败：%s（**不重签**）" % e))

    # ② verify 八问：数 PASS 行 + rc 必须是 0（rc=2 意为证据链不可采信，不是"绿"）
    rc, out = run("verify.py", ["--target", ROOT])
    npass = sum(1 for ln in out.splitlines() if ln.strip().startswith("PASS"))
    nhalf = sum(1 for ln in out.splitlines() if ln.strip().startswith("HALF"))
    # ★ 2026-11-29 治 S5-15：原来要求 `npass == 8` —— 而第 5 问按文档**只能是半答**，
    #   那个 8 要么永远达不成，要么第 5 问被记成 PASS 来凑（后者更坏）。
    #   现在按「PASS + HALF + FAIL 三数」判：FAIL 必 0；HALF 允许，但**必须在 note 里显示**。
    # ★★★ 2026-11-29 上架前自检（R2-09，第6脑实测）修：
    #   原来只有上限 `nhalf <= 1` —— 把 verify 的 HALF 压成 PASS（8PASS/0HALF）照样绿，
    #   实测第5问 note 还写着"本问封顶HALF"却标 PASS，自相矛盾不报警。
    #   ⇒ 加**下限 nhalf >= 1**：第 5 问按定义只能是 HALF，0 个 HALF 说明态被抹了。
    # ★★★ 2026-12-06 治 R5-28：`1 <= nhalf <= 1` 是**按个数钉死**——
    #   它其实只关心"第 5 问（第 5 问按定义恒 HALF）有没有被抹成 PASS"，
    #   却把"恰好 1 个"当代理。后果：①第 5 问真被抹成 PASS ⇒ 0 个 HALF ⇒ 红（对）；
    #   ②但**任何另一问**也变成 HALF ⇒ 2 个 ⇒ 同样红（错——那是"更诚实"，不是故障）；
    #   ③verify 多加一问、第 5 问仍 HALF ⇒ 红（错——问数变了，不是态被抹）。
    #   ⇒ 改为**按问号看**：逐行解析 `HALF 第N问`（verify 输出格式），核"第 5 问在不在 HALF 集合里"。
    #   这样 ① 仍红、②③ 不再假红。
    _half_nums = set()
    for ln in out.splitlines():
        _m = re.match(r"^HALF\s*第?\s*([一二三四五六七八12345678])", ln.strip())
        if _m:
            _cn = {"一":1,"二":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8}
            _half_nums.add(_cn.get(_m.group(1), int(_m.group(1)) if _m.group(1).isdigit() else 0))
    _q5_flat = (5 in _half_nums) or ("第5问" in out and "HALF" not in out)
    # 若输出格式不含问号（老版本 verify），退回个数口径并注明是退化路径
    _degraded = not _half_nums
    ok = (rc == 0 and npass + nhalf == 8 and (_q5_flat if not _degraded else (nhalf == 1)))
    note = "%dPASS/%dHALF" % (npass, nhalf) + ("（第5问 HALF）" if _q5_flat and not _degraded else "（退化:按个数）" if _degraded else "（第5问未标HALF）")
    note += ("" if rc == 0 else "，rc=%d（%s）" % (rc, "证据链不可采信" if rc == 2 else "有 FAIL"))
    items.append(("verify 八问", "PASS" if ok else "FAIL", note))

    # ★ 新增（2026-11-29，治 S5-52/S5-53）：台账核账脚本的**自检**——它自己数错就红。
    rc, out = run("ledger_audit.py", ["--self-test"])
    items.append(("ledger_audit 自检", "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))

    # ③ refcheck 主检
    rc, out = run("refcheck.py", ["--skill", ROOT])
    items.append(("refcheck 主检", "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))

    # ④ refcheck selftest ★ 这条曾红过一轮而没人发现
    rc, out = run("refcheck.py", ["--selftest"])
    items.append(("refcheck selftest", "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))

    # ⑤ number_audit
    rc, out = run("number_audit.py", ["--skill", ROOT])
    items.append(("number_audit", "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))

    # ⑥ repeat_scan —— ★ 2026-11-21 修（台账 F1）：原样写死 "PASS"，rc=99/98/97 也绿。
    rc, out = run("repeat_scan.py", ["--skill", ROOT])
    items.append(("repeat_scan", "PASS" if rc == 0 else "FAIL",
                  ("rc=%d｜" % rc) + (brief(out, 20) or "—")))

    # ⑦ 三个 selftest
    for name, rel in (("number_audit selftest", "number_audit.py"),
                      ("repeat_scan selftest", "repeat_scan.py"),
                      ("loading_ledger selftest", "loading_ledger.py")):
        rc, out = run(rel, ["--selftest"])
        items.append((name, "PASS" if rc == 0 else "FAIL", "rc=%d" % rc))

    # ⑧ 编译全部脚本
    bad = []
    import py_compile
    import tempfile
    tmpd = tempfile.mkdtemp(prefix="pc_")
    sdir = os.path.join(ROOT, "scripts")
    for fn in sorted(os.listdir(sdir)):
        if not fn.endswith(".py"):
            continue
        try:
            py_compile.compile(os.path.join(sdir, fn),
                               cfile=os.path.join(tmpd, fn + "c"), doraise=True)
        except py_compile.PyCompileError as e:
            bad.append("%s: %s" % (fn, e))
        except OSError as e:
            # ★ 2026-11-26 修（CF11-a）：原 `except OSError: pass` ⇒ 编译**根本没跑成**也报「脚本编译 PASS」，
            #   是本包判据 1（假绿：失败不出声）。改为计入 bad 并注明是 IO 失败，让它变红且说清原因。
            bad.append("%s: 编译探针 IO 失败（%s）" % (fn, type(e).__name__))
    import shutil as _sh
    _sh.rmtree(tmpd, ignore_errors=True)
    n_py = len([f for f in os.listdir(sdir) if f.endswith(".py")])
    items.append(("脚本编译", "PASS" if not bad else "FAIL",
                  "%d 个%s" % (n_py, "" if not bad else "，失败：" + "；".join(bad[:2]))))

    # ⑨ init 端到端：生成包不含 LEDGER.md，且能被 verify 认（骨架 rc=3 属正常）
    try:
        import tempfile as _tf
        d = _tf.mkdtemp(prefix="pc_init_")
        t = os.path.join(d, "p")
        # ★ 2026-11-29 修（S5-65）：原来**不读 returncode**，只看两个文件在不在
        #   ⇒ init 自己报的错（如缺依赖、路径写不出）永远不会进结论。
        _r = subprocess.run([sys.executable, os.path.join(HERE, "init_skill.py"),
                             t, "--name", "probe"], capture_output=True, timeout=120)
        _rc_init = _r.returncode
        has_ledger = os.path.isfile(os.path.join(t, "LEDGER.md"))
        ok_files = os.path.isfile(os.path.join(t, "SKILL.md"))
        _sh.rmtree(d, ignore_errors=True)
        # ★ rc=3 是**正常**的（新包骨架未填，verify 判 3；本函数开头注释已写明）。
        #   要抓的是「0 和 3 之外」的 rc —— 那才是 init 真的出错了。
        _ok = (not has_ledger) and ok_files and _rc_init in (0, 3)
        _note = ("无LEDGER" if not has_ledger else "★含LEDGER")
        if _rc_init not in (0, 3):
            _note += "｜★init rc=%d（**它的错没被吞**）" % _rc_init
            _err = (_r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            if _err:
                _note += "：" + _err[-1][:60]
        items.append(("init 端到端", "PASS" if _ok else "FAIL", _note))
    except Exception as e:
        items.append(("init 端到端", "FAIL", "跑不起来：%s" % e))

    # ⑩ 台账能被机制读到 —— ★ 2026-11-21 修（台账 F1）：
    #   原样 `rc in (0,1)` 一律 PASS，而本包无 SELFCHECK_LOG ⇒ rc=1 意为
    #   **build 一行没跑**，项名却叫「台账能被机制读到」，是虚假承诺。
    #   ⇒ 改成直接调两个纯检查函数（不走 build），真查回灌与形式。
    # ★ 探针必须写到**系统临时目录**：原写 `scripts/_pc_ledger_probe.py`，
    #   既被 `pkg_fingerprint` 算进脚本指纹（verify rc=2），又被台账回灌查成"源文件更新"——
    #   **检查器自己污染了被检包**（2026-11-21 实测）。
    # ★ 2026-11-21 修（台账 G2）：原用固定名，两进程并发时互删 ⇒ rc=2 假红
    #   （同包 verify/falsify 早用 pid+urandom 唯一命名，这里漏了）。
    _probe = os.path.join(tempfile.gettempdir(),
                          "_pc_ledger_probe_%d_%s.py" % (os.getpid(), os.urandom(4).hex()))
    io.open(_probe, "w", encoding="utf-8").write(
        "import importlib.util,os,sys\n"
        "spec=importlib.util.spec_from_file_location('snap',os.path.join(%r,'snapshot.py'))\n"
        "m=importlib.util.module_from_spec(spec);sys.modules['snap']=m;spec.loader.exec_module(m)\n"
        "w=m.check_ledger_sync()+m.check_ledger_form()\n"
        "print('LEDGER '+('OK' if not w else 'FAIL '+'；'.join(str(x)[:60] for x in w)))\n"
        "sys.exit(0 if not w else 1)\n" % HERE)
    try:
        # ★ 绝对路径直接跑：探针在 temp，不在 HERE，run() 按 HERE 拼路径会找不到
        pr = subprocess.run([sys.executable, _probe], cwd=ROOT,
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=120)
        rc, out = pr.returncode, (pr.stdout or "") + (pr.stderr or "")
        items.append(("台账回灌+形式", "PASS" if rc == 0 else "FAIL",
                      brief(out, 40) or "rc=%d" % rc))
    finally:
        if os.path.isfile(_probe):
            os.remove(_probe)

    # ⑪ 行号引用（判据 6）—— 原编号 ⑧ 与"编译全部脚本"重复（2026-11-26 修）—— 2026-11-25 补（台账 Y2，用户指出"修法自查没覆盖我两个稳定弱点"）
    #   判据：文档里写"文件名＋冒号＋行号"，行号必漂，且 refcheck 会判「文件不存在」。
    #   实测三次（2026-11-25）：修判据 6 的注释自己犯了判据 6／写成该形态被 refcheck 判文件不存在／写死行号当场漂十几行。
    _ln = []
    _md = [os.path.join(ROOT, "SKILL.md")]
    for _d in ("references", "template"):
        _pd = os.path.join(ROOT, _d)
        if os.path.isdir(_pd):
            _md += [os.path.join(_pd, f) for f in sorted(os.listdir(_pd)) if f.endswith(".md")]
    for _f in _md:
        if not os.path.isfile(_f):
            continue
        _txt = io.open(_f, encoding="utf-8", errors="replace").read()
        # ① 文件名+冒号+行号（本项原有）
        for _m in re.finditer(r"[A-Za-z_]+\.(?:md|py):\d+", _txt):
            _ln.append("%s｜%s" % (os.path.basename(_f), _m.group(0)))
        # ② 裸行号（2026-11-25 补，台账 AC4 的连带）：只写 `:257` 不写文件名，原正则会漏。
        #    只认明确的行号语境（翻到/见/在/位于 + 冒号 + 数字），避免误伤时间 12:30、比例 1:2
        #    ②a 裸行号：锚词与冒号之间**可能隔着字**（"见同文件 :169"）——2026-11-25 加宽，台账 BB3
        for _m in re.finditer(r"(?:翻到|见|在|位于|同文件)[^。；\n]{0,8}?[:：]\d{1,4}\b", _txt):
            _ln.append("%s｜裸行号 %s" % (os.path.basename(_f), _m.group(0).strip()))
        #    ②b 无扩展名的文件名+行号（"00-method:116"）——原正则要求 .md/.py，这类全漏
        for _m in re.finditer(r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_-]{2,}):(\d{1,4})\b", _txt):
            if re.match(r"^\d", _m.group(1)):
                continue
            _ln.append("%s｜无扩展名行号 %s" % (os.path.basename(_f), _m.group(0)))
    items.append(("行号引用（判据6）", "PASS" if not _ln else "FAIL",
                  "无" if not _ln else "；".join(_ln[:3])))
    # ★ 2026-12-06（C2）：销号证据形态闸门已删——真伪交第7道八个 agent。
    #   本项现在只反映挂账有没有出路（audit_ledger 的 check_pending）。
    # ★★★ 2026-11-29 治 R5-63：原来只跑无参数的 audit_ledger（验台账），**永不跑 --self-test**
    #   ⇒ 文档称"self-test 例是回归内容"，机器侧一次没跑；闸门自身改坏（ENTRY 正则、恒真判据）
    #   在 self-test 绿着的情况下照样发版。⇒ 先验它自己，再验台账。
    r0 = run("audit_ledger.py", ["--self-test"])
    r = run("audit_ledger.py", [])
    # ★★★ 2026-11-29 治 R6-28（第3层第8脑）：我上一版把 rc=3（挂账未定）记"未核"、**不计入 fails**
    #   ⇒ **58 条挂账时 postfix 仍 rc=0 可宣布发版**。而 `60-governance:440` 明写"⏸ 挂账过闸 ⇒ 没过"、
    #   :430 是"⛔ 不许松"的硬门禁——**两个门禁对同一事实结论相反，我选了松的那个**。
    #   现改：**rc=1（造假）与 rc=3（未处置完）都是 FAIL**，只是文案分开；
    #   rc=2（不可采信/台账不存在）才记"未核"——那是"没核到"，不是"核了没过"。
    _bad = (r0[0] != 0) or (r[0] in (1, 3))
    _warn = (r[0] == 2)
    _n = (r[1] or "").strip().splitlines()[-1][:60] if r[1].strip() else "rc=%d" % r[0]
    items.append(("挂账出路", ("FAIL" if _bad else ("未核" if _warn else "PASS")),
                  ("self-test rc=%d｜" % r0[0]) + _n))

    # ── 输出
    w = max(len(n) for n, _, _ in items)
    fails = []
    if not quiet:
        print("=" * 66)
        print("修后回归检查（postfix_check）")
        print("=" * 66)
    # ★ 2026-11-29 治 S5-25：原来 `st != "PASS"` 就归进 fails —— **「未核」（没证据戳、探针跑不了）
    #   与真 FAIL 同归「变红」，人去修一个并不存在的失败；而「未核」的正确处置是"去核"不是"去修"。
    #   ⇒ 分三条桶：FAIL（要修）／未核（要去核）／其余（绿）。
    # ★★★ 2026-11-29 治 R5-91（第二版）：**逐项判"这一项在这个包里成不成立"**，
    #   条件全部是项级事实（有没有生成器／台账／戳／占位符），**不按包身份**。
    #   这样：骨架未填／台账未建 ⇒ "未核"（该检查还不成立）；填完之后真红 ⇒ 仍然 FAIL。
    _state_dir = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", os.path.basename(ROOT))
    _cond = {
        "init 端到端": (not os.path.isfile(os.path.join(HERE, "init_skill.py")),
                        "本包无 init_skill.py（生成器按设计不随包走）"),
        "台账回灌+形式": (not os.path.isfile(os.path.join(_state_dir, "LEDGER.md")),
                          "包外台账未建（按 50-install-wizard 装 4 建）"),
        "falsify 戳（只读·验链）": (not os.path.isfile(os.path.join(_state_dir, "falsify.jsonl")),
                                    "本机无 falsify 戳（没跑过证伪）"),
    }
    _adj = []
    for name, st, note in items:
        _skip, _why = _cond.get(name, (False, ""))
        # ★ verify／refcheck **不降级**：骨架未填时它们红是**准确的**（确实没通过），
        #   降成"未核"就是掩盖（R5-91 第一版的错）。只在结论里加一句说明。
        if _skip and st != "PASS":
            _adj.append((name, "未核", "该检查在此包还不成立：%s —— 补齐后重跑" % _why))
        else:
            _adj.append((name, st, note))
    items = _adj
    # ★★★ 2026-11-29 治 R5-91：原来这段**按包身份一刀切降级**——用户包 6 项只要不 PASS 就改"未核"。
    #   后果：用户**填完骨架、建好台账之后**，他自己引用断了/他的 ✅ 无证据（真红）**也被降成"未核"**
    #   ⇒ postfix 永远 rc=0 ⇒ **我为了修"5 项红"造出了"永远不红"（用假绿换真绿）**。
    #   正解：**不按包身份判，按"这一项在这个包里成不成立"逐项判**（第2脑原话："用包的位答项的位"）。
    #   各项的"成不成立"在下面 append 时已各自判断（init 无生成器／台账文件在不在／骨架填没填）。
    unk = []
    for name, st, note in items:
        mark = "✓" if st == "PASS" else ("?" if st == "未核" else "✗")
        if not quiet:
            print("  %-*s %s  %s" % (w, name, mark, note))
        if st == "未核":
            unk.append(name)
        elif st != "PASS":
            fails.append(name)

    print("-" * 66)
    if not IS_AUTHOR and (fails or unk):
        print("★ 这是**用户包**（无 init_skill.py）。")
        print("  ? 未核＝该检查在你这里**还不成立**（无生成器／台账未建／无戳），补齐后重跑；")
        print("  ✗ 红＝**真没通过**。若你是刚生成的空包，`verify 八问`／`refcheck` 红属预期")
        print("  （骨架满是占位符）；**填完之后再红就是真故障，别当未核跳过。**")
    if fails:
        print("结论：**%d 项变红 —— 不许宣布这轮修完**：%s" % (len(fails), "、".join(fails)))
        if unk:
            print("      另有 **%d 项未核**（不是失败，是没核到——去核，别去修）：%s" % (len(unk), "、".join(unk)))
    elif unk:
        print("结论：**%d 项绿 ＋ %d 项未核** —— 未核不等于通过（去核，别去修）：%s"
              % (len(items) - len(unk), len(unk), "、".join(unk)))
    else:
        print("结论：%d 项全绿。" % len(items))

    # ── 三个必答问（消音自查，只能人答）
    print()
    print("★ 全绿不等于修对了。回答这三问，答不上就别往下走：")
    print("  ① 我这次改的，是让目标**通过**，还是让它**正确**？")
    print("     （「通过」＝症状消失就收工；「正确」＝它在正常状态下真的干活）")
    print("  ② 我验证用的数据，是**真实数据**，还是**自造格式**？")
    print("     （自造格式的证伪＝伪造痕迹：跑了、留了痕、结论「通过」，而验的不是它）")
    print("  ③ 我改的这个地方，**谁还依赖它**？")
    print("     （copytree／glob／打包／正则依赖／同一函数里被同一个 return 卡住的其它检查）")

    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
