#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""blindspot_scan.py — 列出「自上次扫描以来内容没变过」的文件片 = 本轮审查的盲区。

**它治什么**（2026-11-21，第七轮实证）：
  修 10 条 → 全量复查查出 14 条，其中 **11 条是老问题**：
  · `00-method:416` 教读者写一个骨架里不存在的字段，离同文件 487 行
    （上一轮刚用 ㉐ 修完的同类虚指）不到 70 行，从 11-13 起没被扫到；
  · `40-remedies` 整篇从未进过任何一轮视野；
  · 脚本层 4 条真错全住在「改过的函数旁边的、没改过的代码」里。
  ⇒ 根因：**每轮只盯被报出来的段落，没改过的文件片自动获得"已检查"的错觉。**

**怎么判「没变过」——用内容哈希，不用 mtime**
  第一版用「台账 mtime」当基线，**出生即错**（台账 H1 记为 I1）：
  回灌必然发生在改完代码之后 ⇒ 台账 mtime 恒晚于源码 ⇒ 几乎所有文件都判"没改过"，
  **它不发现盲区，是稳定地制造假盲区**（连刚写完的自己都被列为"没改过"）。
  ⇒ 改为与上次扫描的 **sha1 快照**对比：内容没变 = 本轮没动过 = 该整片读。

**它不做什么**（关键）：
  · **不判断你读没读**——读没读归人／异主体判；
  · **默认只读，rc 恒 0**（清单不是门禁，塞进 postfix_check 会变成新的假绿）；
  · **不自己更新基线**——`--update` 是显式动作（同 60-governance「检查器默认只读」）。

用法：
    python scripts/blindspot_scan.py              # 列清单（只读，不动任何文件）
    python scripts/blindspot_scan.py --update     # 本批读完后，把当前内容记为新基线
"""
import hashlib
import io
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 整片读的提示：按文件类型给，不是判据清单（判据在 00-method「按同类扫」节）
HINTS = {
    ".py": "整片读：异常吞没／early return 后压着几项／rc 语义／跨脚本同概念多定义",
    ".md": "整片读：指路对象真存在吗／转述忠实原文吗／同一事实两处写法／没改过的段落",
}


def pkg_name():
    """状态目录统一按包目录名索引（与 snapshot/loading_ledger/audit_ledger/staleness_watch 一致）。"""
    return os.path.basename(ROOT.rstrip("\\/"))

def seen_path():
    d = os.path.join(os.path.expanduser("~"), ".agent-error-cheker", pkg_name())
    return os.path.join(d, "blindspot_seen.json")


def collect():
    """遍包收集 .py/.md → {相对路径: sha1}。"""
    got = {}
    targets = []
    for sub in ("scripts", "references", "template"):
        d = os.path.join(ROOT, sub)
        if os.path.isdir(d):
            for dp, dirs, files in os.walk(d):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                targets += [os.path.join(dp, f) for f in sorted(files)]
    targets += [os.path.join(ROOT, f) for f in ("SKILL.md", "README.md")]
    for p in targets:
        if os.path.splitext(p)[1].lower() not in (".py", ".md"):
            continue
        if not os.path.isfile(p):
            continue
        try:
            h = hashlib.sha1(io.open(p, "rb").read()).hexdigest()
        except OSError:
            continue
        got[os.path.relpath(p, ROOT)] = h
    return got


def load_seen():
    p = seen_path()
    if not os.path.isfile(p):
        return None
    try:
        d = json.load(io.open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def main():
    update = "--update" in sys.argv
    cur = collect()
    seen = load_seen()

    print("=" * 68)
    print("盲区清单 · 与上次扫描对比内容哈希（不是看时间）")
    print("=" * 68)

    if seen is None:
        print("  尚无基线快照（%s）。\n" % seen_path())
        print("  ⇒ 首次运行：全部 %d 个文件都算「没见过」，请整片读。" % len(cur))
        stale = sorted(cur)
        changed = []
    else:
        stale = sorted(k for k, v in cur.items() if seen.get(k) == v)   # 内容没变
        changed = sorted(k for k, v in cur.items() if seen.get(k) != v)  # 本轮动过
        gone = sorted(k for k in seen if k not in cur)
        if changed:
            print("  本轮动过（%d）：%s" % (len(changed), "、".join(changed[:8])
                                          + ("…" if len(changed) > 8 else "")))
        if gone:
            print("  已删除（%d）：%s" % (len(gone), "、".join(gone[:6])))
        print()

    if not stale:
        print("  没有「内容没变」的文件 ⇒ 本轮每片都动过。")
    elif seen is None:
        print("  以下 %d 个文件（全部）**从未建立过基线**——没有对照，只能整片读：\n" % len(stale))
    else:
        print("  以下 %d 个文件**内容与上次扫描一致**——本轮没碰过，最容易带着老问题混过去：\n"
              % len(stale))
        for rel in stale:
            ext = os.path.splitext(rel)[1].lower()
            print("   · %-44s %s" % (rel, HINTS.get(ext, "")))

    print()
    # ★ 2026-11-21 修（台账 J10）：原写"本脚本不改任何文件"，而 `--update` 时下面 5 行就写基线
    #   ⇒ 同一屏里自相矛盾。改成按本次是否 --update 分别说。
    if update:
        print("★ 这是清单，不是检查：**列出来 ≠ 读过**，rc 恒 0。")
        print("  本次带 `--update`，**会写**基线文件（唯一的写动作，见文末）。")
    else:
        print("★ 这是清单，不是检查：**列出来 ≠ 读过**，rc 恒 0，**本次不写任何文件**。")
    print("  按判据（00-method「按同类扫·文件片」）：一条老问题出现 ⇒ 它住的那片是盲区")
    print("  ⇒ 对每个列出的文件**整片读一遍**；读没读由异主体判，本脚本不代答。")
    print("  ⇒ 本批读完后跑 `--update` 记新基线（**这是唯一的写动作，且必须显式**）。")

    if update:
        d = os.path.dirname(seen_path())
        os.makedirs(d, exist_ok=True)
        with io.open(seen_path(), "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1, sort_keys=True)
        print("\n  ✓ 基线已更新（%d 个文件）→ %s" % (len(cur), seen_path()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
