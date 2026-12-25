#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收八问 · 自动检查器（只答可机读部分）

用法:
    python verify.py                      # 检查本 skill 自身
    python verify.py --target <skill目录> # 检查任意 skill

纪律:
  * SKIP（需人工判断）不是 PASS，不计入通过（★ 2026-11-21 校准：代码里没有 SKIP 这一态，
    results 只有 PASS/FAIL；那 10 条 SKIP 是纯打印、对 rc 零影响）。
  * 任一 FAIL => exit 1；全 PASS 且检查器已验证 => exit 0；
    exit 2 有三种：①**无新鲜证据链**（没跑 falsify 或跑完又改了脚本）②**主文档不可用 FATAL**
    ③**第4问编译探针 IO 未核到**（2026-11-21 补全；原只写①）。
  * ★ **rc=0 的一个例外**（2026-11-21 实测，台账 J4）：包里没有 `scripts/falsify_verify.py`
    时（如换成 `falsify_alt.py`），第4问走"非本体系包"分支 ⇒ **rc=0 但会同时打印"检查器可信度未经验证"**。
    ⇒ 判「通过」时**要连 ⚠ 行一起看**，不能只看 rc。
  * 本检查器自身须已过 falsify_verify.py：注入破坏 -> 子进程 -> 断言 FAIL -> 恢复。
    ★ falsify 跑完写包外**证据链** ~/.agent-error-cheker/<包名>/falsify.jsonl（append-only，含指纹与链式哈希），本脚本只读不跑。
  * 取证通道异常一律显式报出，绝不静默跳过（except 分支计入 FAIL）。
"""
import hashlib
import io
import json
import os
import re
import sys
import py_compile
import tempfile
# ★ 引用/脚本识别正则的正本在 loading_ledger.py（单一事实源，2026-11-27）
from loading_ledger import (REF_PAT as _REF_PAT, SCRIPT_PAT as _SCRIPT_PAT,
                            TPL_PAT as _TPL_PAT,
                            stamp_path as _stamp_path, IDX_HEADS as _IDX_HEADS)

HERE = os.path.dirname(os.path.abspath(__file__))
SELF_ROOT = os.path.dirname(HERE)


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
    """一条戳的链式哈希。★ 与 falsify_verify.py 同名函数必须逐字一致。"""
    payload = json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((payload + "|" + prev).encode("utf-8")).hexdigest()


def read_falsify_stamp(root):
    """读包外证据链，逐条校验链式哈希。返回 (最后一条记录 或 None, 原因)。
    ★ 只读不跑 —— 本脚本不得调用 falsify，否则两脚本成环。
    ★ 为什么要验链而不是只读最后一行：删／改中间任何一条都会让后续 prev 对不上。
      这是针对「agent 篡改自己的执行痕迹」的最低限度加固（只能提高成本，不能杜绝）。
    """
    p = _stamp_path(root)   # ← 正本在 loading_ledger，按包目录名取值
    d = os.path.dirname(p)  # 同目录下的旧版单文件戳判定用
    if not os.path.isfile(p):
        if os.path.isfile(os.path.join(d, "falsify.stamp")):
            return None, "只找到旧版单文件戳（已失效，不再被采信）——重跑 falsify 生成链"
        return None, "未找到 %s" % p
    try:
        with io.open(p, encoding="utf-8") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
    except OSError as e:
        return None, "证据链不可读：%s" % e
    if not lines:
        return None, "证据链为空"
    prev, rec = "GENESIS", None
    for i, line in enumerate(lines, 1):
        try:
            rec = json.loads(line)
        except ValueError as e:
            return None, "证据链第 %d 条不是合法 JSON：%s" % (i, e)
        if rec.get("prev") != prev:
            return None, "证据链断裂于第 %d 条（prev 与上一条 chain 不符 ⇒ 历史被删改）" % i
        probe = dict(rec)
        got = probe.pop("chain", None)
        if _chain_of(probe, prev) != got:
            return None, "证据链第 %d 条自身哈希对不上（内容被改写）" % i
        prev = got
    return rec, ""


def main():
    argv = sys.argv[1:]
    target = SELF_ROOT
    if "--target" in argv:
        k = argv.index("--target")
        if k + 1 < len(argv):
            target = os.path.abspath(argv[k + 1])
    target = os.path.abspath(target)

    results = []

    def add(n, ok, note):
        """ok: True=PASS／False=FAIL／None=HALF（半答）。

        ★ 2026-11-29 治 S5-15（上架自检最狠的一条）：
          文档（10-acceptance 的八问表）第 5 问明写「**只有一半**——不派 ⇒ 这一问只算答了一半」，
          而这里只有 PASS/FAIL 两态 ⇒ **半答被记成 PASS**，postfix 又要求 npass==8
          ⇒ 一个只答了一半的包可以合法上架。
          ⇒ 加第三态 HALF：它**不算 PASS**（postfix 那边按此判），也不冒充 FAIL。
        """
        mark = "HALF" if ok is None else ("PASS" if ok else "FAIL")
        results.append((n, mark, note))

    sk_path = os.path.join(target, "SKILL.md")
    try:
        sk = io.open(sk_path, encoding="utf-8").read()
    except Exception as e:
        print("FATAL 主文档不可用：%s（%s）" % (sk_path, e))
        return 2

    # 1 确定性加载索引
    # 只认这几个标题（别名有限）：用别的名字会误判——已知局限，不是 bug
    idx_heads = _IDX_HEADS   # ← 正本在 loading_ledger，本处不抄
    # ★★ 2026-11-13 全量自检（丙脑实测）：原先用 `h in sk` ⇒ 全文任意位置出现这几个字就算有，
    #   而「加载索引」四个字在正文表格、围栏示例里都出现过 ⇒ **整节被删也 PASS（恒真）**。
    #   ⇒ 改为**行首标题匹配**（alts 任一为真节标题）。另：`references/` 同样要求出现在真节内。
    _idx_m = None
    for _h in idx_heads:
        _idx_m = re.search(r"^" + re.escape(_h), sk, re.M)
        if _idx_m:
            break
    _idx_body = ""
    if _idx_m:
        _nxt = re.search(r"^## ", sk[_idx_m.end():], re.M)
        _idx_body = sk[_idx_m.end():_idx_m.end() + (_nxt.start() if _nxt else 4000)]
    add(1, bool(_idx_m) and ("references/" in _idx_body),
        "主文档含**真的**加载索引节（行首标题，认这 3 个名字）且该节指向 references/")

    # 2 加载清单（未命中理由 + 落点）+ 骨架是否成稿（未替换的占位符）
    # ★ 只查词能让「纯占位符的空壳」也 PASS——这是本问最大的已知漏洞。
    #   补一条：主文档里仍有未替换的中文占位符（如「技能名」尖括号形式）⇒ 判未成稿。
    #   排除 references/ 与 scripts/ 后的举例写法（前面紧跟斜杠）。
    # 剔除「示例区」再检测：① ``` 围栏块（命令用法、交付骨架示例）② 行内 `code`
    #   这两类里的尖括号是「举例」，不是「未替换的占位符」——与第 5 问用尖括号标记举例同一思路。
    sk_nocode = re.sub(r"```.*?```", "", sk, flags=re.S)
    sk_nocode = re.sub(r"`[^`]{0,200}`", "", sk_nocode)
    # ★★ 2026-11-13 全量自检改：原先 re.search 只报**第一个**占位符 ⇒ 填一个跑一次，像挤牙膏；
    #   30 个占位符要跑 30 轮，人一定放弃并忽略这一问。⇒ 改成一次报全（截前 5 个 ＋ 总数）。
    # ★★★ 2026-11-20 修（#4，作者方异主体审查实测）：原 `{0,18}` 有**上界** ⇒
    #   超过 18 字的占位符**永远不在名单里**。模板里被漏掉的正是最该填的三个：
    #   `description` 那句（55 字）、「约束一」（25 字）、「每条已跑指向…」（21 字）。
    #   实测：把报出来的 9 个全填上，description 仍是尖括号，verify 照样 PASS ⇒ 假绿。
    #   ⇒ 去掉上界（保留「不跨行」`[^>\n]`，防止把跨段内容吃进来）。
    _phs = re.findall(r"(?<![A-Za-z0-9_/])<[\u4e00-\u9fff][^>\n]{0,300}>", sk_nocode)
    # ★★★ 2026-11-20 修（#3，作者方异主体审查实测）：原 `has_skeleton = all(t in sk ...)` 用的是**全文**，
    #   于是「把交付物骨架节整段删掉、只在正文随便埋一句含这四个词的话」照样 PASS——第 3 问修了、第 2 问漏了。
    #   ⇒ 与第 3 问同口径：只在「## 交付物骨架」节内找（节不存在即判未成稿）。
    _skm2 = re.search(r"## 交付物骨架(.*?)(?=\n## )", sk, re.S)
    _skbody = _skm2.group(1) if _skm2 else ""
    # ★★★ 2026-11-26 **拆掉**「必须列全 7 个」（台账 CB1）：
    #   那个检查是我今早加的，本身就是一刀切——它把"读得更多"当解法，而用户的问题恰恰是"看不过来"。
    #   而且它只能验「骨架模板列了几个名字」，**验不了产物真翻没翻**（自陈式的东西，机检验不出）。
    #   ⇒ 退回：骨架**有这块**即可；「翻了／没翻」两栏由产物填，靠「落点」自我约束。
    # ★ 2026-11-27（PUB3-e）：加「覆盖：」——声称全翻必须给分母，否则「全」是空话。
    #   ★★ PUB4 实测修正（二）：先改成 `覆盖：` 仍不够——**骨架节里那句"verify 只查…覆盖：…"的说明本身就带冒号**
    #   ⇒ 删掉真字段仍 PASS。试过查 `覆盖：<`（带尖括号）——**更糟**：用户填完分母会变成 `覆盖：7/7`，反而 FAIL。
    #   最终：查 `覆盖：`，并把骨架里那句"说明"的措辞改掉（不再含「覆盖：」三字），两边就分得开了。
    has_skeleton = bool(_skm2) and all(t in _skbody for t in ("[加载清单]", "没翻", "未命中", "落点", "[意图核对]", "覆盖："))
    add(2, has_skeleton and not _phs,
        "骨架含加载清单（查「没翻／未命中／落点／**覆盖：**」四词，**不查第一栏叫翻了还是已读、不查落点挂哪行**）与意图核对块；未替换占位符：%s"
        % (("共 %d 个（%s%s）" % (len(_phs), "、".join(_phs[:5]), " …" if len(_phs) > 5 else ""))
           if _phs else "无"))

    # 3 执行痕迹指向位置
    # ★ 2026-11-13 外部审阅指出：四问是思考步骤、产物不落交付物 ⇒ 按 ㉖ 必被跳过。
    #   已给它装产物（[形态判定] 的「本次最像哪一支」——主文档；template 在 [改后回流]）；这里再要求**骨架里必须有这一格**，
    #   否则「装了产物」也只是文档里的一句话。
    # ★★ 2026-11-13 修正：原先直接在全文里找这两个串 ⇒ 恒真（说明文字里也有），
    #   实测：删掉骨架里的块名，第 3 问仍 PASS。⇒ 只在「交付物骨架」节内找。
    # ★★★ 三次修正（2026-11-13 全量自检查出，实测证据在案）：
    #   上一次声称「只在节内找」，但 _skeleton 是个**死变量**（算了没用），
    #   实际仍在全文里 `^...$` 找 ⇒ **骨架里删掉两块、在方法论节埋两行同名，第 3 问照样 PASS**。
    #   ⇒ 现在真的把范围切到 _skeleton，并在 falsify 里加了 J 项专门攻这一点。
    _skm = re.search(r"## 交付物骨架(.*?)(?=\n## )", sk, re.S)
    _skeleton = _skm.group(1) if _skm else ""
    _has_branch = bool(re.search(r"^本次最像哪一支[:：]", _skeleton, re.M))
    _has_bw = bool(re.search(r"^\[必写句\]$", _skeleton, re.M))
    # ★★★ 2026-11-25 补（台账 L1，判据 16）：骨架里的「自陈之外」三块**必须常驻主文档**——
    #   它们原先只在 template 里，而主文档说"只读主文档就够用" ⇒ 走主路线的人看不到"必须派子 agent"。
    #   光把它们搬进来还不够：**没有检查保证它们不被再删掉**（那正是判据 1 假绿门禁）。
    _has_selfext = all(t in _skeleton for t in ("[异主体]", "[验收结果]", "[改后回流]"))
    # ★★★ 2026-11-27 补（台账 PUB3-i）：主文档说「本次用到的判据」是**唯一必填、给用户看的唯一凭证**，
    #   而第 3 问原先恰恰没查这一行——**号称唯一必填，唯一没被检**（判据 17 的标本）。
    _has_used = "本次用到的判据：" in _skeleton
    # ★ 2026-11-27（PUB3-e）：中间态必须带举证，否则「半」会变成「是」的马甲。
    #   这里只能验**模板规定了这两格**（验不了产物真填了什么）——但规定的存在本身就是约束：
    #   骨架里有这一行，填的人就绕不过去；删掉它才需要被发现。
    _has_half = ("机检项" in _skeleton) and ("人判项" in _skeleton)
    _has_part = ("不适用处" in _skeleton) and ("是否改变结论" in _skeleton)
    # ★★★ 2026-11-29 治 R2-41：本轮新增三格（[决策包]/[版本与时效]/[缺席清点]）**没进任何词表** ⇒
    #   从骨架删掉它们，第3问照样 PASS（判据17：加了产物但没人守门）。现纳入必查。
    _has_newblocks = all(t in _skeleton for t in ("[决策包]", "[版本与时效]", "[缺席清点]"))
    # ★ 2026-12-22：开工闸四样（含 RED 证据分档）落点须在骨架里，删整行要红
    _has_gate = ("开工时落了什么" in _skeleton) and ("RED=" in _skeleton)
    add(3, ("[执行痕迹]" in _skeleton)
        and (("第几节" in _skeleton) or ("第几行" in _skeleton))
        and _has_branch and _has_bw and _has_selfext and _has_used and _has_half and _has_part
        and _has_newblocks and _has_gate,
        "执行痕迹指向位置 ＋ 四问产物字段 ＋ [必写句] ＋ **自陈之外三块** ＋ **`本次用到的判据`（唯一必填）** ＋ **两格举证（`机检项`/`人判项`、`不适用处`/`是否改变结论`）**＋**开工时落了什么（含 RED= 分档）**须在场（**范围＝交付物骨架节内**）")

    # 4 独立检查器 + 证伪脚本（含真破坏用例）+ 可编译
    # ★ 这里的「被证伪过」是**静态近似**：数证伪脚本里 cases.append 的个数（真跑会与 verify 成环）。
    #   它抓不到「写了用例但断言错」——这条边界必须写明，否则就是把近似当保证。
    sdir = os.path.join(target, "scripts")
    verifier = os.path.join(sdir, "verify.py")
    falsifiers, compile_errs, probe_notes = [], [], []
    falsify_cases = 0
    if os.path.isdir(sdir):
        for fn in sorted(os.listdir(sdir)):
            if fn.startswith("falsify") and fn.endswith(".py"):
                falsifiers.append(fn)
                try:
                    src = io.open(os.path.join(sdir, fn), encoding="utf-8", errors="replace").read()
                    # ★★★ 2026-11-20 修（台账 B6）：原数 `cases.append` 出现次数 ⇒ 13，
                    #   而 D/A/G/H 各有 skip 与正常两分支，**append 语句数 ≠ 用例数**（真实 9）。
                    #   ⇒ 优先读 falsify 自己声明的 `_EXPECT`（期望用例数），读不到才退回 count。
                    _me = re.search(r"^\s*_EXPECT\s*=\s*(\d+)", src, re.M)
                    # ★★★ 2026-11-27 修（PUB5，PUB4 两次标遗留的高危）：
                    #   原只读 `_EXPECT` 自报数，把它改成 3 仍打印「18 项如预期」并签发——
                    #   **守卫只认被检查者自己声明的数**（判据 13 自指未验）。
                    #   ⇒ 数源码里**唯一用例标签**（A/B/C…Y），与 _EXPECT 对账；不一致即判 FAIL。
                    _labels = set()
                    for _ln in src.split("\n"):
                        # ★ 只认**代码行**：行首（可含缩进）必须是 cases.append( 或 ("X" tuple
                        #   且排除 # 注释行——否则注释里写个 ("Z" 就能骗过对账。
                        _st = _ln.lstrip()
                        if _st.startswith("#"):
                            continue
                        # ★ 2026-11-29（R2-41）：原只认单字母 `("X"` ⇒ 用例数超过 26 时
                        #   新增标签（Y1/Y2）数不进去，_EXPECT 一对账就判"改数骗过检查"（实测）。
                        #   改为允许字母+数字后缀（Y1、V2…），仍排除注释行，防骗性质不变。
                        _m2 = re.match(r'(?:cases\.append\(\s*)?\(\"([A-Z]\d*)[\s",]', _st)
                        if _m2:
                            _labels.add(_m2.group(1))
                    #   ★ 前缀限定 `cases.append(` 或行首 ⇒ 注释里随口写的 ("A … 不会被算成用例
                    _real = len(_labels)
                    _declared = int(_me.group(1)) if _me else None
                    if _declared is not None and _declared != _real:
                        compile_errs.append("falsify 自报 _EXPECT=%d，但源码只有 %d 个唯一用例标签（%s）——疑似改数骗过检查" % (
                            _declared, _real, "".join(sorted(_labels))))
                    falsify_cases = max(falsify_cases, _real)
                except Exception as e:
                    compile_errs.append("%s: %s" % (fn, e))
            if fn.endswith(".py"):
                try:
                    # 编译到临时目录，避免在被检 skill 里留下 __pycache__（包内污染）
                    # ★★★ 2026-11-13 修（丙脑实测 K18）：原名写死 "skillforge_probe.pyc" ⇒ **全进程共用一个 .pyc**。
                    #   并发跑 verify（falsify 内部就会跑 verify）时互撞，Windows 报 [WinError 5] 拒绝访问，
                    #   被这里接住 ⇒ 第 4 问 FAIL ⇒ rc=1「不得发版」。**这是假 FAIL**（与假绿相反，但同样不可信）。
                    #   实测 4 并发 × 3 轮：0/1/1 次假 FAIL。它还会训练人忽略第 4 问（误报的门禁被整体忽略）。
                    cfile = os.path.join(tempfile.gettempdir(),
                                         "skillforge_probe_%d_%s.pyc" % (os.getpid(), os.urandom(3).hex()))
                    try:
                        py_compile.compile(os.path.join(sdir, fn), cfile=cfile, doraise=True)
                    finally:
                        # ★ 唯一名之后 pyc 会堆在 %TEMP% ⇒ 违反第 12 条④「过程文件出生即定死期」。
                        #   当场删掉，失败也不静默（照 约束 6）。
                        try:
                            os.remove(cfile)
                        except OSError:
                            pass  # 没生成就不存在，属正常；已由 finally 保证不残留可删的
                except py_compile.PyCompileError as e:
                    # ★★ 只有「真的编译不过」才算编译错误
                    compile_errs.append("%s: %s" % (fn, e))
                except OSError as e:
                    # ★★ 乙脑指出：原 `except Exception` 把磁盘满／权限／杀软占用也报成「编译错误」——
                    #   那会把环境故障说成代码缺陷。⇒ 单列一类，**不判 FAIL**，但必须显式说出来。
                    probe_notes.append("%s: 探针不可用（IO）——%s（**未判为编译错误**，但本次未核到）" % (fn, e))
    add(4, os.path.isfile(verifier) and falsify_cases >= 3 and not compile_errs,
        "verify=%s 证伪用例=%d（数源码唯一标签，未运行）编译错误=%s%s"
        % (os.path.isfile(verifier), falsify_cases, compile_errs or "无",
           ("｜探针注记：" + "；".join(probe_notes)) if probe_notes else ""))

    # 5 双向对账：reference + script 两个方向都查
    #   方向一 引用了的 → 在不在磁盘（断锚 ⇒ FAIL）
    #   方向二 磁盘上的 → 有没有入口（孤儿 ⇒ 只提示）
    # ★ 正则必须覆盖中文名与括号——只认 ASCII 会让「中文文件名」这类引用"看不见"，
    #   于是「引用 0 个」也 PASS。这是「用检索代替阅读」在门禁自己身上的复现。
    # ★ 脚本也要对账：SKILL.md 说「跑 scripts/x.py」而文件不存在 = 孤儿机制（结构层断链）。
    pat_ref, pat_scr = _REF_PAT, _SCRIPT_PAT   # ← 正本在 loading_ledger，本处不再抄
    pat_tpl = _TPL_PAT   # ★ 模板产物也纳入对账（R2-25）——删底盘模板第5问要红
    # ★ 尖括号内视为「举例」，不参与对账（缓解「举例被当真引用」）
    #   约定：举例写 references/<名字>.md；真实引用写裸路径。
    sk_probe = re.sub(r"<[^>]{0,80}>", "", sk)
    refs = set(re.findall(pat_ref, sk_probe))
    scrs = set(re.findall(pat_scr, sk_probe))
    tpls = set(re.findall(pat_tpl, sk_probe))

    def on_disk(sub, ext):
        d = os.path.join(target, sub)
        out = set()
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.endswith(ext):
                    out.add(sub + "/" + fn)
        return out

    miss_ref = [r for r in sorted(refs) if not os.path.isfile(os.path.join(target, r))]
    miss_scr = [r for r in sorted(scrs) if not os.path.isfile(os.path.join(target, r))]
    miss_tpl = [r for r in sorted(tpls) if not os.path.isfile(os.path.join(target, r))]
    missing = miss_ref + miss_scr + miss_tpl
    orphans = sorted((on_disk("references", ".md") - refs) | (on_disk("scripts", ".py") - scrs))
    # ★★ 2026-11-27 修（PUB8）：原来只判「引用缺失」，**没下限** ⇒ REF_PAT 被改坏成匹配不到任何东西时，
    #   refs 为空、missing 为空 ⇒ 第 5 问照样 PASS（实测：把 REF_PAT 改坏，八问全绿）。
    #   ★ 下限要**分类判**：ref 与 script 各自≥1，否则 script 有 15 个会把 ref=0 一起兜过去。
    _ref_ok, _scr_ok = len(refs) > 0, len(scrs) > 0
    _machine_ok = (not missing) and _ref_ok and _scr_ok
    # ★ 三态（治 S5-15）：机器能查的是「引用断没断」，查不了的是「两处说法是否一致」——
    #   后者要派异主体，而**派没派在报告里，不在这个包里**。⇒ 机器过了也只是 HALF。
    #   要升成 PASS，只能在**报告**里给出异主体证据（本脚本看不到报告，所以本态恒为 HALF）。
    add(5, True if (not _machine_ok) and False else (None if _machine_ok else False),
        "【机器半】引用 %d 个（ref %d/script %d/tpl %d）｜缺失 %s｜孤儿 %d 个%s ｜【人工半】须派异主体查「同一件事两处说法是否一致」——**本脚本查不到，故本问封顶 HALF**"
        % (len(refs) + len(scrs) + len(tpls), len(refs), len(scrs), len(tpls), missing or "无", len(orphans),
           "" if (_ref_ok and _scr_ok) else "｜★ ref 或 script 一个是零——该类正则可能已坏，这不是「没有断链」"))

    # 6 边界
    add(6, ("不接什么" in sk) and ("信息不足" in sk), "不接什么／信息不足时怎么办")

    # 7 门禁上限
    # ★ 2026-11-13 外部审计指出：SKILL.md 已改成「门禁必须先定级、不许一刀切」，
    #   而这里仍在强制旧口径「只用于防倒退」⇒ 文档与检查器自相矛盾，改文档就被判 FAIL。
    #   现在两者取一：有分级三档（advisory/hard-block/structural）或保留旧口径，都算过。
    miss7 = [t for t in ("不得作为验收标准", "不抓什么", "显式告警") if t not in sk]
    # ★ 2026-11-29 治 S5-21：原来只认两个词就算「已分三档」——只写 advisory/hard-block、
    #   把 structural 全删掉，也照样打印「已分三档」（实测可复现）。
    #   ⇒ 三档全在才算。
    graded = ("advisory" in sk and "hard-block" in sk and "structural" in sk and "must-artifact" in sk)
    has_grade = graded or ("只用于防倒退" in sk)
    if not has_grade:
        miss7.append("定级（advisory／hard-block／structural／must-artifact）或旧口径「只用于防倒退」")
    # ★ 2026-11-13 外部审计指出：加了「或」之后，**只写旧口径的文档照样 PASS**，
    #   等于"分级"这条新要求在检查器里完全不存在。不改成强制（会让所有存量包 FAIL），
    #   但**必须显式说出来**——沉默通过就是让问题不可见。
    grade_note = "已分四档（advisory/hard-block/structural/must-artifact）" if graded else "★ 未分级，仍用旧口径「只防倒退」——建议按失败代价补四档"
    add(7, not miss7, "门禁上限：**要害三条＝本检查器查的三个词**（不是规则条数；规则共 6 条在 template）＋ 定级口径，缺 %s ｜ %s（词层：字符串匹配，语义层见 SKIP 第4项）"
        % (miss7 or "无", grade_note))

    # 8 停机条件 + 证据等级
    # ★★ 2026-11-13 全量自检（丙脑实测）：原先在全文找这五个词 ⇒ 其中三个在别处也出现（如「证据等级」在运行时约束），
    #   删掉停机条件那一节仍 PASS。⇒ 限定在「停机条件」节内找。
    _spm = re.search(r"^## 停机条件.*?$", sk, re.M)
    _stop = ""
    if _spm:
        _snext = re.search(r"^## ", sk[_spm.end():], re.M)
        _stop = sk[_spm.end():_spm.end() + (_snext.start() if _snext else 4000)]
    miss8 = [w for w in ("可证伪项", "解释性分歧", "代价而非硬伤", "证据等级") if w not in _stop]
    add(8, bool(_spm) and not miss8,
        "停机条件四要件，缺 %s（**范围＝停机条件节内**；「不是可改对象」归「边界」节，不在此查）" % (miss8 or "无"))

    mode = "自检" if target.rstrip("\\/").lower() == SELF_ROOT.rstrip("\\/").lower() else "目标检查"
    print("=" * 62)
    print("验收八问 · %s：%s" % (mode, target))
    print("=" * 62)
    print("  ⚠ 判定方式：第1/2/3/6/7/8 问＝**字面串出现性检查**（词层），")
    print("     不代表语义在；第4问＝静态近似（数证伪用例，不运行）；第5问＝文件名对账。")
    print("     ★ PASS 只说明「这些串出现了」，不说明「这个 skill 好用」。\n")
    # ★ 打印挪到第三态改判之后（台账 H5）——原来先打印、后把第4问改为"未核到"，
    #   终端那一行仍是 PASS 而结论说不可采信，读者看到的是假绿行。
    if orphans:
        print("  提示（不计 FAIL）：孤儿文件 %d 个 —— 有文件、但主文档没提（reference 与 script 都算），等于没门：" % len(orphans))
        for o in orphans[:6]:
            print("       · %s" % o)
        print("       （若确为别处引用，请补进加载索引或移出 references/）")
    print("-" * 62)
    print("  SKIP（人工十项，不计通过）：")
    print("       1 · 加载清单是否真的每期都填、位置是否真能指认")
    print("       2 · 检查器是否真跑过、结论有没有被删改")
    print("       3 · 领域质量、解释性分歧的分流是否判对")
    print("       4 · 语义层是否真读过（不只 grep；整串查无有没有换词再查）")
    print("       5 · 不可机读模态是否登记（图像/音频/视频/版式/交互）")
    print("       6 · 增删比是否合理（修订 vs 堆放）")
    print("       7 · 静默降级是否被堵住（fail 行为显式？降级登记？脚本幂等？）")
    print("       8 · 判据是机制还是现象清单（能否推出没见过的情况？）")
    print("       9 · 事实的时空适用性（日期/层级/管辖标了吗？外地经验当参照还是依据？）")
    print("      10 · 改动自身引入的新问题查过没（回流跑了吗？说得出最可能弄坏什么吗？）")
    print("  ★ SKIP 不是 PASS。")
    # ★★★ 丙脑定稿：第三态改判必须发生在 FAIL 分支**之前** ——
    #   否则「真 FAIL ＋ 探针 IO」同时发生时，FAIL 先 return 1，**IO 那条彻底不出现**
    #   ⇒ 修完重跑才发现还有一条，两次往返（实测过）。四次读者：结果行／fails 列表／小计／处置文案。
    if probe_notes:
        for _i, (_n, _st, _note) in enumerate(results):
            if _n == 4:
                results[_i] = (4, "未核到", _note + "｜**探针未跑成，本问不成立**")
    fails = [n for n, st, _ in results if st == "FAIL"]
    # ★ 台账 H5：所有改判完成后才打印结果行，杜绝"显示 PASS、结论未核到"
    for n, st, note in results:
        print("  %-6s 第%d问  %s" % (st, n, note))   # 对齐：否则「未核到」会把问号列挤歪
    if orphans:
        print("-" * 62)
    _unk = [n for n, st, _ in results if st == "未核到"]
    _ok = len([1 for _n, _s, _ in results if _s == "PASS"])
    print("=" * 62)
    if fails:
        print("结论：FAIL（第 %s 问）。不得发版。" % "、".join(map(str, fails)))
        if _unk:
            print("      **另有第 %s 问「未核到」**（探针 IO：不是核过；与上面 FAIL 是两件事）"
                  % "、".join(map(str, _unk)))
            print("      处置分两路：① FAIL 那项去修；② 未核到那项清 %TEMP%／磁盘后**重跑 verify**。"
                  "**别把两者当一件事重跑一次就算完。**")
        print("      （注：即使补完形式项，意图层仍未验证——别把补绿当成做完。）")
        return 1

    # ── 「未核到」不是「核过且没问题」（2026-11-13 补，丙脑指出我制造了新假绿）──
    #   我把 OSError 从「编译错误」里拆出来是对的，但判据仍是 `not compile_errs`
    #   ⇒ 探针因 IO 失败时 compile_errs 为空 ⇒ **第 4 问照样 PASS**。**假红翻成假绿，两个方向都错。**
    #   ⇒ 缺的是第三态：未核到。
    if probe_notes:
        print("结论：**[PROBE-IO]** **不可采信** —— 第 4 问的编译探针未跑成（%d 处 IO 失败），**不是核过**。" % len(probe_notes))
        print("      补救：不是「重跑 falsify」——那是补证据链，与这处无关。")
        print("      补救：清 %TEMP% 占用／磁盘空间后**重跑 verify**；仍失败则登记为「本机环境不允许核这一项」。")
        print("      ★ 不得把这一条读成「通过」——`未核到` 与 `核过且没问题` 是两件事。")
        return 2

    # ── 检查器可信度门槛 ─────────────────────────────────────
    # 堵的缺口：agent 可以跳过 falsify 直接跑本脚本，拿到「形式项已过」当交差。
    # 做法：falsify 跑完写包外证据链（含检查器指纹）；本脚本只读不跑（避免成环）。
    has_falsify = os.path.isfile(os.path.join(target, "scripts", "falsify_verify.py"))
    if not has_falsify:
        # ★★★ 2026-11-29 实测（S5-58 判定为**误报**，改动已撤回）：
        #   脑6 报「无 falsify_verify 时 rc=0+一行 ⚠ 被当绿」。实测：删掉 scripts/falsify_verify.py 后
        #   **第 4 问直接 FAIL ⇒ :388 那条 `return 1` 先返回**，根本走不到这里。
        #   ⇒ 本分支只对「有 verify.py 而第4问仍过」的包生效，而这种包不存在（第4问就是读 falsify 源码数用例）。
        #   保留原文、不改成 rc=2（否则是死代码，且会让外来包无谓变红）。
        #   真缺口在别处：postfix 只看 rc==0 与 PASS 数、⚠ 不进结论 —— 但那已由 postfix 侧修（见 :② 段）。
        print("结论：形式项已过。")
        print("      ⚠ 本包无 scripts/falsify_verify.py ⇒ **检查器可信度未经验证**（非本体系包，属正常但须注明）。")
        print("      ★ 这不等于任务达成——未覆盖项见上方 SKIP，意图是否达成：**未验证**。")
        return 0

    st, why = read_falsify_stamp(target)
    if st is None:
        print("结论：**[NO-CHAIN]** **不可采信** —— 形式项虽全过，但检查器没被验证过（%s）。" % why)
        print("      先跑：python scripts/falsify_verify.py　再回来跑本脚本。")
        print("      ★ 「跳过 falsify 直接 verify」拿到的不叫通过。")
        return 2
    if st.get("result") != "all-pass":
        print("结论：**[CHAIN-FAIL]** **不可采信** —— 证据链最后一条记录的是「证伪失败」（%s）。" % st.get("ts"))
        return 2
    if st.get("fingerprint") != pkg_fingerprint(target):
        print("结论：**[CHAIN-STALE]** **不可采信** —— 证据链已过期：检查器在 %s 之后被改过，但没重跑 falsify。" % st.get("ts"))
        print("      重跑：python scripts/falsify_verify.py")
        return 2

    _tot = len(results)
    if _unk:
        print("小计：通过 %d／%d ｜ **未核到 %d 项（第 %s 问）—— 不得读作通过**"
              % (_ok, _tot, len(_unk), "、".join(map(str, _unk))))
    _half = sum(1 for _, m, _n in results if m == "HALF")
    _pass = sum(1 for _, m, _n in results if m == "PASS")
    # ★ 2026-11-29 治 S5-15：结论必须**显式带三数**——原来只写"形式项已过"，
    #   于是「PASS 7 ＋ HALF 1」与「8/8 全过」在结论上长得一样。
    print("结论：形式项已过（检查器已验证：%s）—— **PASS %d ／ HALF %d ／ 共 %d 问**。"
          % (st.get("ts"), _pass, _half, len(results)))
    if _half:
        _hn = "、".join(str(k) for k, m, _n in results if m == "HALF")
        print("      ★ **第 %s 问只是 HALF（半答），不是 PASS**——那半机器查不到，须在报告里派异主体补。" % _hn)
        print("      ★ 别把「PASS %d ＋ HALF %d」读成「%d/%d 全过」。" % (_pass, _half, _pass + _half, len(results)))
    print("      ★ 这不等于任务达成——未覆盖项见上方 SKIP，意图是否达成：**未验证**。")
    # ★ 只指路、不拦人（2026-11-13 作者定调：skill 是为了更好被使用，不是更好被遵守）。
    # ★★★ 2026-11-21 修（台账 E8）：原指 `RULE_AUDIT.md`——**全包 7 份 md 从没提过它**，
    #   没格式、没位置、没模板，用户每跑一次就被指到一个不存在的格子。
    #   真正的「拿规则量自己」落点是台账 LEDGER.md + `60-governance` 五步（落盘／列批／自验证／核账／销号）。
    #   本行不改 rc、不判 FAIL。
    print("      ★ 自检顺序：先按 `60-governance` 五步拿规则量自己（落点在台账 LEDGER.md），再跑工具；**本行只指路，不判定**。")
    print("        只跑机械检查不算自检——台账里没有本轮条目，就还是没落盘。")
    return 0


if __name__ == "__main__":
    _rc = main()
    # ★★ 强制声明（2026-11-20 作者定）：无论 rc=0/1/2、无论走哪个 return，末尾都必须打印。
    #    放这里而非各分支，是因为所有出口都汇聚到 __main__，无法绕过。
    #    这是把第五章「不承诺通过＝任务达成」从文档承诺变成机器输出。
    print("=" * 62)
    print("★★ 强制声明：以上只核了可机读的形式项，不是任务达成的判定。")
    print("   · 只答「串在不在、脚本在不在」，不答「语义对不对、意图达没达成」。")
    print("   · 不保证覆盖：查不出 ≠ 没问题；通过 ≠ 任务达成。")
    print("   · 不保证自身可信：结论由人一句话推翻，判断权不在本脚本。")
    print("=" * 62)
    sys.exit(_rc)
