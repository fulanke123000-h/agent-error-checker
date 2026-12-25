#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 SELFCHECK_LOG.md 的「机器段」——替换 <!-- AUTO:BEGIN --> 与 <!-- AUTO:END --> 之间的内容。

为什么必须有这个脚本（2026-11-13 外部审计查出的事故）：
  上一版 SELFCHECK_LOG.md 的八问输出写着「证伪用例=6 / 引用 11 个（ref 4）」，
  而文件头标的是最新版本与时间 —— 实测应为 8 / 12（ref 5）。
  根因：**每轮只 sed 改了时间戳与版本号，没有重跑重贴**。
  那不是"过期快照"，是**伪造痕迹**（30-lessons ㉓ 第 5 型：让检查通过，而不是让检查有效）。

  ⇒ 治本不是"下次记得重贴"（那是最省分支），是**让这条路径不存在**：
    粘贴这一步交给机器，人只写"怎么读这些数字"。

用法：
  python scripts/snapshot.py            # 重新生成并写回 SELFCHECK_LOG.md
  python scripts/snapshot.py --dry-run  # 只打印，不写

退出码：0 = 已写入且五项全过；1 = ①已写入但有命令返回非 0，或 ②**根本没写**（日志文件不存在／缺 AUTO 标记）（2026-11-21 补：原只写①，实测②也返 1 且不写）。
"""
import io
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOG = os.path.join(ROOT, "SELFCHECK_LOG.md")
BEGIN = "<!-- AUTO:BEGIN -->"
END = "<!-- AUTO:END -->"


def run(script, *args):
    """跑一个脚本，返回 (退出码, 输出)。取证通道异常不静默。"""
    cmd = [sys.executable, os.path.join(HERE, script)] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).rstrip()
    except (OSError, subprocess.SubprocessError) as e:
        print("  ! 取证通道异常（不静默）：%s %s" % (script, e))
        return -99, "!! 无法执行 %s：%s" % (script, e)


def version_of():
    p = os.path.join(ROOT, "SKILL.md")
    try:
        t = io.open(p, encoding="utf-8").read()
        m = re.search(r"^version:\s*(\S+)", t, re.M)
        return m.group(1) if m else "(未标版本)"
    except OSError as e:
        print("  ! 读不到 SKILL.md（不静默）：%s" % e)
        return "(读取失败)"


def _norm_v(x):
    """版本号归一：去掉 v 前缀与空白。

    ★ 为什么必须归一：台账写 `v1.0.4`、SKILL.md 写 `1.0.4`（无 v），直接比会**假报**「没跟上」。
      假报的出路是被整体忽略（判据 8 门禁反噬），连带废掉真报警。
    """
    return (x or "").strip().lstrip("vV").strip()


def _skill_name():
    """从 SKILL.md 的 name 取包名；取不到退目录名。"""
    p = os.path.join(ROOT, "SKILL.md")
    try:
        t = io.open(p, encoding="utf-8").read()
        m = re.search(r"^name:\s*(\S+)", t, re.M)
        return m.group(1).strip() if m else os.path.basename(ROOT).strip("/\\")
    except OSError:
        return os.path.basename(ROOT).strip("/\\")


def _ledger_path():
    """问题台账在**包外**：`~/.agent-error-cheker/<name>/LEDGER.md`。

    ★ 为什么在包外：包内会被 `skillhub publish <目录>` 打进上架包——CLI 的排除清单
      只有 `.git/.idea/.vscode/node_modules/__pycache__` 与 `.pyc/.DS_Store/Thumbs.db`，
      **不含 LEDGER.md**。而台账记的是「falsify 崩了／判据有缺陷」这类内部问题清单，
      用户看到是信任伤害。
    ★ 与 `loading_ledger` 的台账同目录：一个管「问题」，一个管「应读」。
    """
    # ★ 2026-11-29 修（上架自检第 6/7 脑）：原用 `_skill_name()`（SKILL.md 的 name 字段），
    #   而 `loading_ledger.stamp_path()` 明确按**包目录名**取值（该文件 2026-11-27 注释：
    #   "按包目录名取值，不按 skill name"）。
    #   ⇒ 两个脚本看**不同的目录**：戳写在一处、台账读另一处，改名后直接分裂成两份。
    #   ⇒ 统一到「目录名」（loading_ledger 是后定的口径）。
    name = os.path.basename(os.path.abspath(ROOT).rstrip("\\/"))
    return os.path.join(os.path.expanduser("~"), ".agent-error-cheker", name, "LEDGER.md")


def _files_newer_than(ref_path, slack=2.0):
    """返回比 `ref_path` 更新的包内源文件（相对路径，按 mtime 升序）。

    ★ 为什么不只比版本号：**改内容不一定升版本**，只比版本号会漏掉「改了没回灌」的大半。
    ★ 必须排除生成物：`SELFCHECK_LOG.md` 是 snapshot 自己写的，不排除会**永远报警**
      ⇒ 亮成常亮的红灯 ⇒ 被判据 8「门禁反噬」整体忽略，连带废掉真报警。
    ★ slack：同秒写文件时文件系统精度可能倒挂，留 2 秒容差。
    """
    try:
        ref = os.path.getmtime(ref_path)
    except OSError:
        return []
    skip = {"SELFCHECK_LOG.md", "LEDGER.md", "HISTORY.md"}
    out = []
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "_backups")]
        for f in files:
            if f in skip or f.endswith((".pyc", ".DS_Store")):
                continue
            if not f.endswith((".md", ".py")):
                continue
            fp = os.path.join(root, f)
            try:
                mt = os.path.getmtime(fp)
            except OSError:
                continue
            if mt > ref + slack:
                out.append((os.path.relpath(fp, ROOT).replace("\\", "/"), mt))
    out.sort(key=lambda x: x[1])
    return [p for p, _ in out]


def check_ledger_sync():
    """台账回灌检查——独立函数，不受 HISTORY 缺失截断。

    ★ 治的病：**做着做着就忘了回灌**。规则写十遍不如一个会响的东西（㉖）。
    ★ 三档都出声，绝不静默：
      ① 没建台账   ② 「最后回灌版本」≠ 当前 version   ③ 包内源文件比台账新（改了没回灌）
    ★ 第 ③ 档为什么必需：**改内容不一定升版本**，只比版本号会漏掉「改了没回灌」的大半。
    """
    warns = []
    lp = _ledger_path()
    if not os.path.isfile(lp):
        return ["未建问题台账（%s）—— 发现的问题会只活在对话里，下一轮没人记得" % lp]
    try:
        lt = io.open(lp, encoding="utf-8").read()
    except OSError as e:
        return ["台账读不出（不静默）：%s" % e]
    v = version_of()
    mm = re.search(r"\*\*最后回灌版本：(v?[\d.]+)\*\*", lt)
    if not mm:
        warns.append("台账缺「最后回灌版本」锚点 —— 无法判断台账跟没跟上")
    elif _norm_v(mm.group(1)) != _norm_v(v):
        warns.append("台账最后回灌 %s，当前 %s —— 台账没跟上本轮（㉗ a 型）" % (mm.group(1), v))
    stale = _files_newer_than(lp)
    if stale:
        warns.append("包内 %d 个源文件比台账新（最早：%s）—— 改了包没回灌台账"
                     % (len(stale), stale[0]))
    return warns


def check_ledger_form():
    """台账形式检查：① 不许「等 N 条」聚合行；② 逐条行须有状态标记。

    ★★★ 2026-11-20 抽出（台账 B5 的**完整**范围）：这段原本在 `check_history()` 里，
      而 `check_history` 开头 `if not os.path.isfile(HISTORY): return [...]`
      ⇒ 当时本包无 HISTORY.md、整段从不执行；**2026-11-29 已有该文件**，此段历史留痕（R2-32）。
      同一个坑在修 #2（台账回灌检查）时踩过一次——当时只抽了回灌那一半，这一半漏了。
      ⇒ 独立成函数，与 `check_ledger_sync()` 并列，谁都不截断谁。

    ★ 只挡「含糊成一团」：「真核过没有」检不了，那仍是自陈。
    """
    warns = []
    lp = _ledger_path()
    if not os.path.isfile(lp):
        return warns          # 没建台账由 check_ledger_sync() 报，这里不重复
    try:
        txt = io.open(lp, encoding="utf-8").read()
    except OSError as e:
        return ["台账读不出（不静默）：%s" % e]
    import re as _r2
    # ★ 只查「总表」节（与 `60-governance` 的核账口径同一概念，别两处各定义一次——判据 4）：
    #   模板的 §三 分批里也有 `| 1 |` 开头的行，全文扫会把它误判成缺状态。
    # ★★★ 2026-11-21 修（台账 D3+D4）：
    #   D4 原写 `^##\s*.*总表.*$` —— `.*` 通吃，把「## 三 分批（无总表节的旧台账）」
    #     这种**提到总表**的标题也当成总表节 ⇒ 切错范围。⇒ 收紧为「编号后紧跟总表」。
    #   D3 原写 `else: _seg = txt` 退回全文 —— 而上面注释刚说过全文扫会误报，
    #     **注释预言了坑、代码照样踩**。⇒ 找不到总表节就**返回空**，并显式告警。
    _mh = _r2.search(r"^##\s*[〇一二三四五六七八九十\d]+[\s、.]*总表\b", txt, _r2.M)
    if not _mh:
        return ["台账未找到「## <编号> 总表」节 —— 本次不查逐条状态（不退回全文，避免把分批表误判）"]
    _rest = txt[_mh.end():]
    _nx = _r2.search(r"^## ", _rest, _r2.M)
    _seg = _rest[:_nx.start() if _nx else len(_rest)]
    for ln in _seg.splitlines():
        if ln.startswith("|") and _r2.search(r"等\s*\d+\s*条", ln):
            warns.append("LEDGER 有聚合行（「等 N 条」）—— 逐条状态表不许合并：%s" % ln[:40])
    # ★★★ 2026-11-21 修（台账 C4）：原只认 `| ①` 起头的行 ⇒ **对两种真实台账格式全漏**
    #   （作者台账 `| **A1** |`、模板 `| 1 |`）。上轮"三档证伪"用的是自造 `| ① |`，
    #   所以全绿——**用假数据验证等于没验**（判据 13 补充条）。
    # ★ 2026-11-29（治 S5-52）：**不再自己维护一份编号正则**，从 ledger_audit import。
    #   原来本文件与 60-governance 各有一份，改了这处漏那处（判据 4 的教科书形态）。
    try:
        _here2 = os.path.dirname(os.path.abspath(__file__))
        if _here2 not in sys.path:
            sys.path.insert(0, _here2)
        from ledger_audit import ENTRY as _ENTRY
    except Exception:
        sys.stderr.write("! snapshot: 取不到 ledger_audit.ENTRY，编号识别退化\n")
        _ENTRY = _r2.compile(r"^\|\s*(?:\*\*)?(?:[A-Z]{1,6}[-\w\u4e00-\u9fff]*|[\u2460-\u2473\u3251-\u325f])(?:\*\*)?\s*\|")
    n_bad = 0
    for ln in _seg.splitlines():
        if not ln.startswith("| "):
            continue
        # ★★★ 2026-11-21 修（台账 D2）：台账规范明写**六档** ⏳／🔄／◐／✅／⏸／❌，
        #   原先只认 ✅❌⏳未核 四种 ⇒ **按规范标的 🔄/⏸ 被判违规**（实测复现）。
        #   门禁反噬：用户为消警告只能改掉合法状态。⇒ **六档**全认（含 ◐）。
        if any(k in ln for k in ("| ⏳", "| 🔄", "| ◐", "| ✅", "| ⏸", "| ❌", "| 未核", "| **未核**")):
            continue
        if _ENTRY.match(ln):
            n_bad += 1
    if n_bad:
        warns.append("LEDGER 有 %d 行逐条条目缺状态标记（须为 ⏳／🔄／◐／✅／⏸／❌ 六档之一）" % n_bad)
    return warns


def check_history():
    """检查 HISTORY.md：当前版本有没有登记、why 列有没有填。
    ★ 为什么归这里：历史是"没有产物就会被跳过"的典型步骤（㉖）。
      给它装一个会响的东西，比写十句"请及时更新迭代史"管用。
    ★ 只检查、不改写 —— why 是人写的，脚本覆盖它就等于替人编造。
    """
    hp = os.path.join(ROOT, "HISTORY.md")
    if not os.path.isfile(hp):
        return ["HISTORY.md 不存在 —— 本包的迭代史是机制的一部分，不能缺"]
    v = version_of()
    warns = []
    try:
        lines = io.open(hp, encoding="utf-8").read().splitlines()
    except OSError as e:
        return ["HISTORY.md 读不出（不静默）：%s" % e]
    row = None
    _row_i = -1
    for _i, ln in enumerate(lines):
        if ln.startswith("| %s " % v):
            row = ln
            _row_i = _i
            break
    # ★★★ 2026-11-20 抽出（治「做着做着就忘了回灌」，作者指出）：
    #   旧版这段嵌在 check_history 里，而 check_history 开头有
    #   `if not os.path.isfile(hp): return [...]` ⇒ **HISTORY 缺失时台账检查整段被跳过**
    #   （同一坑在第 92 行注释里记过一次，我换了个位置又踩）。⇒ **抽成独立函数**，各查各的。
    #   另：旧版 `if os.path.isfile(lp)` ——台账不在包里就静默跳过，等于检查不存在（判据 1）。
    #   见 check_ledger_sync()。
    if row is None:
        # ★★ 2026-11-13 全量自检（丙脑 #12）：原这里是 `return warns` ⇒ **后面 4 项检查被整段跳过**，
        #   而且「版本没登记」恰恰是最该继续查下去的情形（多半整份 HISTORY 都是旧的）。
        #   ⇒ 改成记一条、继续往下走；依赖 row 的检查各自跳过。
        warns.append("当前版本 %s 未登记进 HISTORY.md —— 历史缺一版，等于这类事故没留证据" % v)
        row = None
    cells = [c.strip() for c in row.strip("|").split("|")] if row else []
    why = cells[-1] if cells else ""
    # ★★★ 2026-11-13 真修（此前是**假修**，被作者方实测复现）：这里原本写
    #   `if not why: return warns` —— 于是上一段刚改好的「未登记也继续往下走」**立刻被它截断**，
    #   注释说"继续"，代码下一行就返回。实测对照：两份包注入同样的「等 N 条」聚合行，
    #   **已登记版报 1 条、未登记版报 0 条** —— 截断确实还在，我只是把 return 从上面挪到了下面。
    #   ⇒ 现在真的不返回：后面依赖 why 的两项检查各自已带 `if why and …` 守卫，
    #   而「why 为空」本身由上面的 `len(why) < 8` 记一条。**没有任何检查需要在这里中断。**
    # ★ 2026-11-13 二次修正：以下旧检查已删除。
    #   原意是「台账漏记本版」，但根因不是没更新，而是**版本史在两处各记一遍**（LEDGER §三 与 HISTORY），
    #   所以必然有一处落后（实测差 15 个版本）。正解是删掉 LEDGER 的版本副本，不是加检查盯它。
    #   ⇒ 版本史的唯一处是 HISTORY，本函数上面已在查它。**删设施，不加设施。**
    # ★ 2026-11-13 当场抓到：我手写这一版行数时写了 240，实际 243。
    #   历史里的数字最该准，却恰恰是手写的 ⇒ 让脚本盯住（能扫的不要手记，㉗-a）。
    try:
        claimed_sk = int(cells[2])
        real_sk = len(io.open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read().splitlines())
        if claimed_sk != real_sk:
            warns.append("HISTORY.md 记 %s 的 SKILL 行数为 %d，实测 %d（㉑ 数字错位）"
                         % (v, claimed_sk, real_sk))
        claimed_ref = int(cells[3])
        rd = os.path.join(ROOT, "references")
        real_ref = len([f for f in os.listdir(rd) if f.endswith(".md")]) if os.path.isdir(rd) else 0
        if claimed_ref != real_ref:
            warns.append("HISTORY.md 记 %s 的 ref 数为 %d，实测 %d" % (v, claimed_ref, real_ref))
        claimed_sc = int(cells[4])
        sd = os.path.join(ROOT, "scripts")
        real_sc = len([f for f in os.listdir(sd) if f.endswith(".py")]) if os.path.isdir(sd) else 0
        if claimed_sc != real_sc:
            warns.append("HISTORY.md 记 %s 的 script 数为 %d，实测 %d" % (v, claimed_sc, real_sc))

        # ★★★ 2026-11-13 撤销一条检查（作者全量自检后的第二判断）：
        #   曾加「why 里的 +N 行必须等于相邻两行规模列之差」。**已撤**，理由：
        #   那要用**上一行**的规模列，而本函数只校验**当前行** ⇒ **拿未校验的母数去校验派生量**，
        #   是把不确定性往下一层传（甲脑指出）。正解不是加检查，是**散文里不写派生量**（见运行时约束「写数字的规矩」第三类）。
    except (IndexError, ValueError) as e:
        # ★ 丙脑实测：row=None ⇒ cells=[] ⇒ cells[2] 抛 IndexError，被这里接住并报成「解析失败」。
        #   **没有行可解析 ≠ 解析失败**——那是一条凭空制造的告警，还顶着「不静默」的名义，最像真的。
        if cells:
            warns.append("HISTORY.md 该行规模列解析失败（不静默）：%s" % e)
    if why and len(why) < 8:   # ★ 守卫：row 不存在时 why=""，那不是"why 为空"，是"没有这一行"（上面已单独报过）
        warns.append("HISTORY.md 里 %s 的 why 列为空 —— 没有 why 的版本记录只是文件清单" % v)

    # ★ 检查〇 已抽出为 check_ledger_form()（2026-11-20，台账 B5）——原在此处会被
    #   `if not HISTORY: return` 整段截断，本包当时无 HISTORY.md、从不执行；2026-11-29 已有（R2-32）。

    # ★ 检查三：Markdown 表格必须有表头+分隔线（2026-11-13，B 自指 ⑩）
    #   原「断表检查」逻辑错：只看「上一行是否以 | 开头」⇒ 无表头的连续 | 行照样通过。
    #   正确判法：把一个连续 | 块整体取出，**第 2 行必须是分隔线**。
    _hl = io.open(os.path.join(ROOT, "HISTORY.md"), encoding="utf-8").read().splitlines()
    _i = 0
    while _i < len(_hl):
        if _hl[_i].startswith("|"):
            _s = _i
            while _i < len(_hl) and _hl[_i].startswith("|"):
                _i += 1
            _blk = _hl[_s:_i]
            _ok = len(_blk) >= 2 and set(_blk[1].replace("|", "").replace("-", "").replace(":", "").strip()) == set()
            if not _ok:
                warns.append("HISTORY.md 第 %d 行起 %d 行表格无表头/分隔线" % (_s + 1, len(_blk)))
        else:
            _i += 1

    # ★ 检查一：实例/机制（2026-11-13）
    #   「这个要求现在存在于哪里？有没有机制化？」⇒ 曾只在一句对话里，那是提醒不是产物。
    if why and not ("【机制】" in why[:20] or "【仅实例" in why[:20]):
        warns.append("HISTORY.md 里 %s 的 why 未标【机制】或【仅实例：理由】—— 无法判断这次修的是实例还是机制" % v)

    # ★ 检查二：台账条号（2026-11-13）
    #   停机条件「必须说得出改的是台账哪一条」原无产物 ⇒ 立完当天两轮没守。给它产物。
    if why and not re.search(r"\[台账 #\d+\]|\[新登记 #\d+\]", why):
        warns.append("HISTORY.md 里 %s 的 why 未标 [台账 #N] 或 [新登记 #M] —— 说不出改的是哪一条，这轮不该动" % v)
    return warns


def build():
    v = version_of()
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    parts = []
    parts.append("> **以下为机器生成段**，由 `scripts/snapshot.py` 重跑产生；**手改无效，下次重跑会覆盖**。")
    parts.append("> 生成时间：%s ｜ 对应版本 **%s**" % (ts, v))
    parts.append("")
    parts.append("重跑命令：`python scripts/snapshot.py`　（只打印不写：`--dry-run`）")
    parts.append("")

    rc_all = 0
    # ★ 顺序 = 执行顺序：falsify 必须在前（它写证据链，verify 才有得读）。
    #   反过来会让 snapshot 每次先报一次 rc=2 再"自愈"，掩盖"没先跑 falsify"这个真状态。
    sections = [
        ("一、证伪（检查器可信度，须最先跑）", "falsify_verify.py", ()),
        ("二、验收八问", "verify.py", ()),
        ("三、加载台账自证伪", "loading_ledger.py", ("--selftest",)),
        ("四、数字对账", "number_audit.py", ("--skill", ROOT)),
        ("五、出处引用对账", "refcheck.py", ("--skill", ROOT)),
    ]
    for title, script, args in sections:
        rc, out = run(script, *args)
        rc_all |= (0 if rc == 0 else 1)
        parts.append("## %s（exit=%d）" % (title, rc))
        parts.append("")
        parts.append("```")
        parts.append(_denoise(out))
        parts.append("```")
        parts.append("")

    # ★★★ 第六节：历史／台账自检（2026-11-13 补，承载「只 print、无人读」的 7 项）
    #   原先 check_history() 只在 main() 里 print 一遍：不进日志、不进 rc ⇒ **报警器装在没人经过的房间**。
    #   不进 rc 是对的（「版本未登记」是日常中间态，进 rc 会让人加 `|| true`，反而全瞎），
    #   但**必须进日志**，否则最该复核的 7 项在最可复核的地方缺席。
    # ★ 2026-11-20：两块合并，但各自独立求值——history 的 return 截断不了 ledger（反之亦然）
    _hw = check_history() + check_ledger_sync() + check_ledger_form()
    parts.append("## 六、历史／台账自检（%d 条）" % len(_hw))
    parts.append("")
    parts.append("```")
    parts.append(_denoise("\n".join("! " + w for w in _hw)) if _hw else "（无）——本项检查了：版本已登记／回灌版本／规模三列／why 非空／【机制】标记／[台账 #N]／聚合行／状态标记／断表")
    parts.append("```")
    parts.append("")
    return "\n".join(parts), rc_all, ts, v, _hw


def _denoise(s):
    """把输出里**每次都会变、且与结论无关**的噪声归一掉。
    ★ 为什么要有这一步（丙脑实测）：连跑两次 snapshot，AUTO 段有 10 行不同，
      其中 **6 行是 `loading_ledger --selftest` 把自己随机临时目录打进了输出**。
      ⇒ diff 永远是脏的 ⇒ 人就不看 diff ⇒ 机器段存在但无人读（㉖ 的另一种形态）。
      这是「让日志可读」的前提，不是洁癖。
    """
    import re as _r
    s = _r.sub(r"[A-Za-z]:\\[^\s\"'`]*?[Tt]emp[^\s\"'`]*", "<TMP>", s)
    s = _r.sub(r"sf_ledger_[A-Za-z0-9_]+", "sf_ledger_<TMP>", s)
    s = _r.sub(r"probe_[0-9]+_[0-9a-f]{8}", "probe_<PID_RAND>", s)
    return s


def main():
    dry = "--dry-run" in sys.argv
    if not os.path.isfile(LOG):
        print("找不到 SELFCHECK_LOG.md：%s" % LOG)
        return 1
    body = io.open(LOG, encoding="utf-8").read()
    if BEGIN not in body or END not in body:
        print("SELFCHECK_LOG.md 缺 %s / %s 标记，无法定位替换区。" % (BEGIN, END))
        return 1

    new, rc, ts, v, _hw = build()
    head, rest = body.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    out = head + BEGIN + "\n\n" + new + "\n\n" + END + tail

    if dry:
        print(out)
        return 0
    io.open(LOG, "w", encoding="utf-8").write(out)
    print("已写入：%s" % LOG)
    print("  版本 %s ｜ 时间 %s ｜ 五项最大退出码 %d" % (v, ts, rc))
    # ★ 2026-11-13 补（#66 同型）：第六节写进日志后，我把 main 的打印也删了 ⇒
    #   **告警在日志里、终端却一行不显示**，跑命令的人只看见「五项退出码 0」。
    #   ⇒ 终端同样显示（仍**不改 rc**：不阻断，只让人看见）。
    for w in _hw:
        print("  ! HISTORY：%s" % w)
    # ★ 第六节已把 check_history 写进机器段（并只调一次）；此处不再重复打印
    if rc != 0:
        print("  ! 有检查项返回非 0 —— 已如实写入，不做修饰。")
    return rc


if __name__ == "__main__":
    sys.exit(main())
