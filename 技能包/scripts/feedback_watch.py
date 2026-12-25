#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""feedback_watch.py — 让「未处置的反馈」在用户眼前出现一次，而不是烂在目录里。

**它治什么**：`SKILL.md` 第七章要求「用户 DIY 改包前，先列出未处置反馈请他表态」。
但那条规则**零机制**——`grep -ri feedback scripts/` 原本 0 命中，agent 记不住就一定跳过，
而跳过时的表现是「什么都没发生」（最危险的静默失效）。
⇒ 本脚本挂在 harness 的 `UserPromptSubmit`（每用户回合一次），替 agent 记住这件事。

**它不做什么**：不发邮件、不催、不阻断、**不碰你的任何文件**。只把「还有几条没表态」摆出来。
（★ 2026-11-21 校正：原写"不改任何文件"，实际 `--hook` 首跑会写**自己的**状态文件 `~/.agent-error-cheker/<包名>/.feedback_watch.json` 记"已提示过谁"——它只写这一份，不动别的。）

用法：
    python scripts/feedback_watch.py              # 人读
    python scripts/feedback_watch.py --json       # 机器读
    python scripts/feedback_watch.py --hook       # 自动入口：输出 harness 契约 JSON

关闭：环境变量 `AEC_NO_FEEDBACK_WATCH=1`。
退出码恒为 0：目录不存在、读不出、权限不够——一律静默放行，绝不阻断。
"""
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
AUTHOR_MAIL = "vhif7217@agent.qq.com"  # 机器读者（本脚本打印用）；给人看的写法在 README.md，两处读者不同、不改指针


def _skill_name():
    p = os.path.join(SKILL_ROOT, "SKILL.md")
    try:
        with open(p, "r", encoding="utf-8") as f:
            head = f.read(4000)
        m = re.search(r"^name:\s*(\S+)", head, re.M)
        return m.group(1).strip() if m else os.path.basename(SKILL_ROOT)
    except OSError:
        return os.path.basename(SKILL_ROOT)


def _state_dir():
    return os.path.join(os.path.expanduser("~"), ".agent-error-cheker", os.path.basename(SKILL_ROOT))  # 统一按包目录名


def _feedback_dir():
    """与 SKILL.md 第七章**逐字一致**：`~/.agent-error-cheker/feedback/`（扁平，不按包名）。

    ★ 为什么扁平：这里的反馈是「**关于本 skill** 的」，不是「关于被审查的包」的——
      收件人只有一个（作者），按包名分目录反而会把同一个人的信箱拆成好几个。
    """
    return os.path.join(os.path.expanduser("~"), ".agent-error-cheker", "feedback")


def _disposed(path):
    """有没有「## 处置记录」**标题**——有就算已表态（发了／暂不发／不用发 都记在那）。

    ★★★ 2026-11-20 实测抓到的坑：原先判子串 `"处置记录" in text`，
      于是文件里写一句「**没有**处置记录」就被判成**已处置**——子串匹配的经典陷阱。
      ⇒ 改判**行首标题**（2026-11-21 把那句约定补进了第七章——原先这里注释说"对齐"，而第七章并没写，属注释撒谎）
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return bool(re.search(r"^#{1,3}\s*处置记录", f.read(), re.M))
    except OSError:
        return False


def pending():
    """返回未处置的反馈文件名列表（按时间倒序）。

    ★ 2026-11-29 修（S5-64）：**目录不存在 ≠ 没有未处置反馈**。
      原写「目录不存在 = 空」返回 `[]`，于是「一条都没读过（目录还没建）」
      与「4 份全已处置」**输出逐字相同**——正是判据 1 说的假绿。
      改为返回 None（＝读不到），与 `os.listdir` 失败走同一条路（调用方已处理 None）。
    """
    d = _feedback_dir()
    if not os.path.isdir(d):
        return None
    out = []
    # ★★★ 2026-11-21 修（台账 F5）：原样 `os.listdir` 裸崩，违反本文件
    #   「目录读不出/权限不够一律静默放行」的承诺（`_disposed` 已包 OSError，入口却漏了）。
    try:
        names = os.listdir(d)
    except OSError:
        # ★ 2026-11-27（PUB6）：读不到 ≠ 没有——返回 None 让 hook 路径显式留痕，
        #   与 SKILL.md:439「取证通道断须显式告警」一致（stdout 仍保持干净 JSON）。
        return None
    for fn in names:
        if not fn.endswith(".md"):
            continue
        fp = os.path.join(d, fn)
        if os.path.isfile(fp) and not _disposed(fp):
            out.append(fn)
    return sorted(out, reverse=True)


def _seen_path():
    return os.path.join(_state_dir(), ".feedback_watch.json")


def _already_told(names):
    """同一批未处置文件只提示一次——否则每回合都念一遍，必被无视（判据 8 门禁反噬）。"""
    p = _seen_path()
    try:
        with open(p, "r", encoding="utf-8") as f:
            prev = json.load(f).get("names", [])
        return sorted(prev) == sorted(names)
    except Exception:
        return False


def _remember(names):
    p = _seen_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"names": names}, f, ensure_ascii=False)
    except OSError:
        pass


def main():
    if os.environ.get("AEC_NO_FEEDBACK_WATCH", "").strip().lower() in ("1", "true", "yes", "on"):
        if "--hook" in sys.argv:
            print(json.dumps({"continue": True}))
        return 0

    names = pending()
    if "--hook" in sys.argv:
        if names is None:
            sys.stderr.write("· 反馈检查跳过（feedback 目录读不到）——不影响本次任务。\n")
            print(json.dumps({"continue": True}))
            return 0
        if not names or _already_told(names):
            print(json.dumps({"continue": True}))    # 没有 / 已提示过 ⇒ 完全静默
            return 0
        _remember(names)
        msg = ("有 %d 条未处置的反馈：%s —— 你若打算改本 skill，请先回一句「已发／暂不发／不用发」之一；"
               "作者邮箱 %s。不改也可以，说一声「不用发」即可。"
               "（另外：每条反馈都该有「转化结果」——落成了判据／检查项／骨架格，还是判定为一次性失误。"
               "**那句「我把它转成了 X」比「这里不对」对作者有用得多**。）" %
               (len(names), "、".join(names[:3]) + ("…" if len(names) > 3 else ""), AUTHOR_MAIL))
        print(json.dumps({"continue": True, "systemMessage": msg}, ensure_ascii=False))
        return 0

    # ★ 2026-11-27 修（PUB6）：`pending()` 读失败返回 None——hook 分支已兜，
    #   这两个分支原来直接 `len(None)` ⇒ TypeError 崩 rc=1，违反"退出码恒为 0"。
    if names is None:
        sys.stderr.write("· 反馈检查：目录读不到（本次未核到，不当「无反馈」）。\n")
        if "--json" in sys.argv:
            print(json.dumps({"pending": [], "count": 0, "unreadable": True}, ensure_ascii=False))
        else:
            print("反馈目录读不到——本次未核到（不当「无反馈」）。")
        return 0

    # ★ 2026-11-21 修（台账 I6）：docstring 承诺 `--json` 但原实现只认 `--hook`，
    #   调用方会拿到人读文本、`json.loads` 直接失败。⇒ 补上真实现。
    if "--json" in sys.argv:
        print(json.dumps({"pending": names, "count": len(names)}, ensure_ascii=False))
        return 0

    # 人读
    print("未处置反馈：%d 条" % len(names))
    for n in names:
        print("  ·", n)
    if names:
        print("\n  改动本 skill 前请看一遍；处置后在该文件末尾写「## 处置记录」。")
        print("  作者邮箱：%s" % AUTHOR_MAIL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
