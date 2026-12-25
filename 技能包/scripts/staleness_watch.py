#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""staleness_watch.py — 挂 UserPromptSubmit：**改过包但没闭环**时主动说一句。

★ 为什么要有它（2026-11-25，台账 AE1）：
  本包此前加的所有"防忘记"机制——开工闸／改完必查两项／`[异主体]` 块／第 7 道——
  **全都要求"我记得启动它"**。而病根恰恰是「我会忘」。
  ⇒ **用「记得要做」去防「忘记要做」，是同一个东西防同一个东西。**
  实测对照：要我记得的，一晚全失效；只有脚本（`postfix_check` 第 13 项）真抓到过东西
  ——**但它也要我记得跑**。
  ⇒ 所以这一层的唯一出路是：**启动不需要我**。hook 挂在用户每次发言上，就是这么个东西。

它查三件事，全是**毫秒级 mtime 对比**，不跑任何重脚本：

  ① 包内源文件比 `falsify.jsonl` 戳新    ⇒ 改过包但没重签（证据链会过期）
  ② 包内源文件比台账新                  ⇒ 改过包但没回灌（核账会错）
  ③ 台账里还有 `⏳ 未修`                 ⇒ 有未办事项

**它只提醒"有一件事没闭环"，不替你判断该不该做，也不阻断。**

用法：
  python scripts/staleness_watch.py            # 人读
  python scripts/staleness_watch.py --hook     # harness 用：输出 JSON 或静默
  python scripts/staleness_watch.py --json     # 机器读

可关：环境变量 `AEC_NO_STALENESS_WATCH=1`

★ 边界（不许夸大）：
  它**只提醒，不拦**。提醒太频会被整体忽略（判据 8 门禁反噬）⇒ **同一状态 10 分钟内只说一次；状态变了（改了文件／⏳ 数变了）会再报**。
  它查的是 **mtime**，所以"改了又改回去"也会被它看见——**宁可误报一次，不可漏报**。
"""

import io
import json
import os
import sys
import time
# ★ 戳路径正本在 loading_ledger（2026-11-27 治结构）
from loading_ledger import stamp_path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 台账与戳在包外（本机状态目录），不在包里。
# ★ 状态目录按**包目录名**索引（与 snapshot/loading_ledger/audit_ledger/falsify_verify 一致）。
def _skill_name():
    try:
        s = io.open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8", errors="replace").read()
        for line in s.split("\n")[:12]:
            if line.startswith("name:"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return os.path.basename(ROOT)     # 退路：用目录名


# ★★ 两个键已统一到**目录名**（2026-11-29 治 R4-01；旧注释留痕：原把 LEDGER 按 name 找，实测落空）。
_DIR_NAME = os.path.basename(ROOT)
STAMP = stamp_path(ROOT)   # ← 正本在 loading_ledger，按包目录名取值
# ★★ 2026-11-29 治 R4-01：原按 `_NAME`（name=agent-error-cheker，少 r）找台账，
#   而实际台账在**目录名** `agent-error-checker`（带 r）下——本包两个键都真实存在，Read 永远落空。
#   实测：`~/.agent-error-cheker/agent-error-cheker/` 存在但无 LEDGER.md；
#   `~/.agent-error-cheker/agent-error-checker/LEDGER.md` 才是真台账（条数现跑现算，不写死）。
#   ⇒ 与 snapshot/loading_ledger 统一到**目录名**（BB1 当年裁定"台账按 name"在当时对，台账目录后来改了没跟）。
LEDGER = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", _DIR_NAME, "LEDGER.md")
CACHE = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", _DIR_NAME, ".staleness_watch.json")
DEBOUNCE_SEC = 600     # 只防抖，不做"24h 闭嘴"——那会把频繁改动期间的新问题全吞掉


def _mtime(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return None


def _newest_src():
    """包内所有源文件里最新的 mtime 与它的名字。找不到返回 (best, who, unreadable) 三元组。
    ★ 2026-11-27 修（PUB6）：读不到的文件不再静默 `continue`——单列 `unreadable` 返回，
    由调用方显式报「未核到」；否则恰好最新那个文件读失败时会漏报（取证通道断须告警）。"""
    best, who = None, None
    unreadable = []
    targets = [os.path.join(ROOT, "SKILL.md")]
    for d in ("references", "scripts", "template"):
        p = os.path.join(ROOT, d)
        if not os.path.isdir(p):
            continue
        for f in os.listdir(p):
            if f.endswith((".md", ".py")) or f == "SKILL.md":
                targets.append(os.path.join(p, f))
    for f in targets:
        if not os.path.isfile(f):
            continue
        m = _mtime(f)
        if m is None:
            unreadable.append(os.path.basename(f))
            continue
        if m and (best is None or m > best):
            best, who = m, os.path.basename(f)
    return best, who, unreadable


def pending_ledger():
    """台账里还有几条 ⏳ 未修 / ◐ 部分修（都需跟进）。读不到就返回 None（不猜）。"""
    if not os.path.isfile(LEDGER):
        return None
    try:
        s = io.open(LEDGER, encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    # 只数"总表"那一节（与 60-governance 第三节同一口径：遇下一个 ## 就停）
    out, on = [], False
    for line in s.split("\n"):
        if line.startswith("## ") and "总表" in line:
            on = True
            continue
        if on and line.startswith("## "):
            break
        if on:
            out.append(line)
    # ★ 2026-11-29 修（上架自检第 6 脑实测）：原只数字面 `⏳ 未修`——
    #   而台账里合法的写法还有 `⏳ 待发版` / `⏳ 待处理` / 裸 `⏳`（状态口径六档并不限定后缀）
    #   ⇒ 实测：台账 15 行 ⏳ 被数成 0，于是这个文件**每回合都在说"台账无 ⏳"**（假绿）。
    #   ⇒ 改为数所有行首状态列含 ⏳ 的行。
    n = 0
    for l in out:
        if not l.startswith("|"):
            continue
        cells = [c.strip() for c in l.split("|")]
        # 状态列在"编号｜发现｜…｜状态｜…"里；稳妥做法：任一单元格以 ⏳ 开头即算
        # ★ R2-31：◐ 部分修既非待办也非已结——**漏了会永远没人跟**，纳入提醒。
        if any(c.startswith(("⏳", "◐")) for c in cells):
            n += 1
    return n


def state_sig():
    """判重用的状态指纹：源文件最新 mtime ＋ 台账 ⏳ 条数。变了就说明有**新的**未闭环。"""
    m, _, unreadable = _newest_src()
    # ★ 读失败也算状态的一部分（文件变了要重新报一次）
    return "%s_%s_%d" % (int(m) if m else 0, pending_ledger(), len(unreadable))


def problems():
    """返回 [(key, 一句话)]。key 用于判重。"""
    msgs = []
    src_m, src_who, unreadable = _newest_src()
    if unreadable:
        # ★ 取证通道断：显式报出，不许静默跳过（SKILL.md:439）
        msgs.append(("unreadable_src", "包内 %d 个源文件 mtime 读不到（%s）——本次未核到，不当「无异常」" % (
            len(unreadable), "/".join(unreadable[:3]))))
    if src_m is None:
        return msgs

    stamp_m = _mtime(STAMP)
    if stamp_m is not None and src_m > stamp_m:
        msgs.append(("stale_stamp",
                     "包内 `%s` 比证伪戳新 ⇒ **改过包但没重签**，`verify` 会判「证据链过期」" % src_who))

    led_m = _mtime(LEDGER)
    if led_m is not None and src_m > led_m:
        msgs.append(("stale_ledger",
                     "包内 `%s` 比台账新 ⇒ **改过包但没回灌**（核账会错）" % src_who))

    n = pending_ledger()
    if n:
        msgs.append(("todo_left", "台账里还有 **%d 条 `⏳ 未修`**" % n))

    return msgs


def _load_cache():
    try:
        d = json.load(io.open(CACHE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_cache(d):
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        io.open(CACHE, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False))
    except OSError:
        pass  # 缓存写不了不影响主功能


def _should_tell(keys, state_sig):
    """★ 判重的本意是「别重复说同一件事」，**不是「闭嘴 N 小时」**。

    2026-11-25 修（台账 AF1，用户指出）：原实现是「同批 key 24h 只一次」——
    可修改很频繁，24h 内改 20 次、20 次都没闭环，全被吞掉，**错误就这么攒起来了**。
    ⇒ 现在 sig 里带上**状态**（源文件最新 mtime ＋ 台账 ⏳ 条数）：
       · 改了文件 / ⏳ 数变了 ⇒ sig 变 ⇒ **必须再报**
       · 什么都没变 ⇒ 才静默
       · 时间窗只做**防抖**（同一分钟内连续调用不重复刷屏）
    """
    now = time.time()
    d = _load_cache()
    sig = "|".join(sorted(keys)) + "#" + state_sig
    if d.get("sig") == sig and now - float(d.get("at", 0)) < DEBOUNCE_SEC:
        return False
    _save_cache({"sig": sig, "at": now})
    return True


def main():
    if os.environ.get("AEC_NO_STALENESS_WATCH", "").strip().lower() in ("1", "true", "yes", "on"):
        if "--hook" in sys.argv:
            print(json.dumps({"continue": True}))
        return 0

    msgs = problems()

    # ★ 2026-11-26 修（PUB1-e）：CF11-b 原只改了人读分支，**hook 分支漏改**——
    #   而 hook 才是真正挂在每个用户回合的入口。⇒ 把「无法判断」做成一条 msg 注入，
    #   两支共用同一份 msgs，不会再出现"改一支漏一支"（判据 14 同因共死）。
    _missing = [n for n, path in (("证伪戳", STAMP), ("问题台账", LEDGER)) if not os.path.isfile(path)]
    if _missing and not any(k == "no_baseline" for k, _ in msgs):
        msgs.insert(0, ("no_baseline",
                        "**无法判断**：%s 不存在（相关检查被跳过，**不是查过没问题**）。" % "／".join(_missing)))

    if "--hook" in sys.argv:
        if not msgs or not _should_tell([k for k, _ in msgs], state_sig()):
            print(json.dumps({"continue": True}))     # 没异样 / 同一状态 10 分钟内说过 ⇒ 完全静默
            return 0
        body = "；".join(m for _, m in msgs)
        print(json.dumps({
            "continue": True,
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": (
                    "【未闭环提醒·%s】%s。"
                    "**跑一遍 `python scripts/postfix_check.py` 就知道全部；红了不许说修完。**"
                    "**★ 改一次就闭环一次，别攒**——攒着一起修的过程里，又会造出新的（今晚实测五轮：12→11→12→11→9，每轮都有新造的）。"
                    "（同**一状态** 10 分钟只提醒一次；改了东西就会再提醒。要关设 `AEC_NO_STALENESS_WATCH=1`）"
                    % (_skill_name(), body)
                ),
            },
        }, ensure_ascii=False))
        return 0

    if "--json" in sys.argv:
        print(json.dumps([{"key": k, "msg": m} for k, m in msgs], ensure_ascii=False))
        return 0

    if not msgs:
        # ★ 2026-11-26 修（CF11-b）：原句断言「源文件不比戳/台账新」，但**戳/台账根本不存在时**
        #   两个检查都是因"文件不存在"直接跳过的——**没查却说没查出问题**＝判据 1 假绿。
        #   ⇒ 有明显的缺证据就明说，不冒充「没有未闭环」。
        # ★ 2026-11-26（第7道验收）：原在这里写 `real = [非 no_baseline]` 分话术，
        #   但已在本 `if not msgs:` 分支内——msgs 空时 real 必空，那段 else 是死代码。
        #   「无法判断」已作为 msg 注入 msgs ⇒ 走到这里说明连它都没有 ⇒ 可以放心说干净。
        print("✅ 没有未闭环的改动（戳与台账都在，且源文件不比它们新、台账无 ⏳ 行）")
        return 0
    print("⚠ 发现 %d 项未闭环：" % len(msgs))
    for _, m in msgs:
        print("  · " + m)
    print("\n跑一遍 `python scripts/postfix_check.py` 看全部。")
    return 0     # advisory：只提醒，不阻断


if __name__ == "__main__":
    sys.exit(main())
