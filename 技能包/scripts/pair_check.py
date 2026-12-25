#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pair_check.py — 对偶包检查：装了本包（checker），另一半 aligner 装了没？

★ 为什么要它（2026-11-28，用户要求"互相安装"）：
  aligner 与 checker 是一对，**单装一个都是残的**：
  · 没有 checker ⇒ aligner 的"判据正本"无处可查，装载档硬门槛必然编造（"我以为它有的判据"）；
  · 没有 aligner ⇒ checker 诊断出"需求本身没写清"后无处可去，只能停在"这是哪类失效"。
  ⇒ 所以这是**强建议（能力前提）**，但装不装由你定；离线／禁装时声明 `cannot` 并写出「需求没写清类问题无处转交」的代价。

★ 为什么只检查、不自动下载：
  从网络取回并安装另一个包 = 在你机器上执行陌生代码。**这个动作不该由"顺手"触发**。
  ⇒ 本脚本只做三件：**探测 / 说清缺哪一半 / 给出可复制的安装命令**。装不装由你定。

★ 为什么必须有它（而不是写在 SKILL.md 里要求 agent 记得查）：
  凡是"要求 agent 记得"的检查，都会在真正需要时缺席——**启动不需要 agent 才算机制**。

用法：
  python pair_check.py                # 人读
  python pair_check.py --hook         # 自动触发（挂 UserPromptSubmit；同一状态只提一次）
  python pair_check.py --json         # 机器读
关闭：环境变量 AEC_NO_PAIR_CHECK=1
退出码恒 0。
"""
import sys, os, json, re, argparse

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)

# 对方包的标识（name 字段）与安装线索
PEERS = {
    "checker": {
        "name": "agent-error-cheker",
        "label": "agent错误检查使者（checker）",
        "why": "aligner 的判据正本在它那里；没装 ⇒ 装载档的「checker 硬门槛」必然靠编造（用我以为它有的判据）。",
        "how": "在 skillhub 搜索 `agent-error-cheker` 安装；或让已装它的机器把包目录拷到本机 skills 目录。",
    },
    "aligner": {
        "name": "agent-assignment-aligner",
        "label": "agent交办对齐使者（aligner）",
        "why": "checker 诊断出「需求本身没写清」之后，补单子归它；没装 ⇒ 诊断只停在「这是哪类失效」。",
        "how": "在 skillhub 搜索 `agent-assignment-aligner` 安装（上架后）；未上架时从本机拷贝包目录。",
    },
}

SELF = "checker"          # ← 本包是哪一半（本包＝checker；对偶包＝aligner）
STATE_FILE = "pair_check.json"


def _roots():
    """常见 skill 安装根目录（不穷举，够用即止）。"""
    home = os.path.expanduser("~")
    return [
        os.path.join(home, ".workbuddy", "skills"),
        os.path.join(home, ".claude", "skills"),
        os.path.join(home, ".codex", "skills"),
    ]


def _find_skill(name):
    """按 SKILL.md 的 name 字段找包。找到返回根目录，否则 None。"""
    if not name:
        return None
    for root in _roots():
        try:
            if not os.path.isdir(root):
                continue
            for entry in os.listdir(root):
                p = os.path.join(root, entry, "SKILL.md")
                if not os.path.isfile(p):
                    continue
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        head = f.read(3000)
                except OSError:
                    continue
                m = re.search(r"^name:\s*(\S+)", head, re.M)
                if m and m.group(1).strip() == name:
                    return os.path.join(root, entry)
        except OSError:
            continue
    return None


def _state_path():
    return os.path.join(os.path.expanduser("~"), "." + PEERS[SELF]["name"], STATE_FILE)


def _read_state():
    try:
        with open(_state_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(d):
    try:
        p = _state_path()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError:
        pass


def audit():
    """返回 (missing_list, found_dict, decision_dict)。

    ★ 2026-11-29 治 R2-12：原来只返回 found/missing 两值 ⇒
      「用户读完代价后**决定不装**」与「**从没想过**这件事」在机器输出里**完全同形**（都是 missing:["aligner"]）。
      对偶包三档（装／装不了／决定不装）被压成两档。现读状态文件里的 `decision` 字段：
      `installed`／`cannot`（装不了，附理由）／`declined`（决定不装，附代价）——**没记过就是 never_considered**。
    """
    missing, found, decision = [], {}, {}
    st = _read_state()
    decisions = st.get("decision", {}) if isinstance(st, dict) else {}
    if not isinstance(decisions, dict):
        decisions = {}
    for key, meta in PEERS.items():
        if key == SELF:
            continue
        p = _find_skill(meta["name"])
        if p:
            found[key] = p
            decision[key] = "installed"
        else:
            missing.append(key)
            decision[key] = decisions.get(key, "never_considered")
    return missing, found, decision


def main():
    ap = argparse.ArgumentParser(description="对偶包检查：checker ⇄ aligner（本包视角＝checker）")
    ap.add_argument("--hook", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--decide", metavar="STATE",
                    help="记处置：installed／cannot:理由／declined:代价／never_considered:说明"
                         "——写进状态文件，"
                         "否则『决定不装』与『从没想过』在机器输出里同形（R3-05）")
    args = ap.parse_args()

    # ★ 2026-11-29 治 R3-05：给 decision 一个**写入路径**——
    #   原来只读状态文件的 decision 字段，却没有 CLI/代码能写它：
    #   默认运行中"决定不装"与"从没想过"在机器输出里仍同形（decision 永远 never_considered）。
    if getattr(args, "decide", None):
        raw = args.decide
        state = "_unspecified"
        reason = ""
        if ":" in raw:
            state, reason = raw.split(":", 1)
        else:
            state = raw
        # ★ R5-29：加第四态 never_considered——SKILL 说"在报告里写明从未考虑过也是合法结论"，
        #   而 CLI 只收三态 ⇒ 那条结论在状态文件里与"压根没记过"同形（判据11 第三态无落点）。
        if state not in ("installed", "cannot", "declined", "never_considered"):
            print("! --decide 只认 installed／cannot:理由／declined:代价／never_considered:说明；收到 %s" % raw)
            return 2
        d = _read_state()
        dec = d.get("decision", {})
        if not isinstance(dec, dict):
            dec = {}
        dec["aligner"] = state
        d["decision"] = dec
        d["decision_reason"] = reason
        _write_state(d)
        print("已记对偶包处置：aligner=%s%s" % (state, ("｜" + reason) if reason else ""))
        return 0

    # ★ 2026-11-29 修（S5-62）：文档写 `AEC_NO_PAIR_CHECK`（:22），代码只读 `ALN_NO_PAIR_CHECK`
    #   （本脚本从 aligner 移植时没改名）⇒ **承诺的关闭开关关不掉**，用户只能整包卸载。
    #   现两个都认（保留 ALN_ 是为了 aligner 那边的老配置不失效）。
    _off = any(os.environ.get(k, "").strip().lower() in ("1", "true", "yes", "on")
               for k in ("AEC_NO_PAIR_CHECK", "ALN_NO_PAIR_CHECK"))
    if _off:
        if args.hook:
            print(json.dumps({"continue": True}))
        return

    try:
        missing, found, decision = audit()
    except Exception:
        if args.hook:
            print(json.dumps({"continue": True}))
        return

    if args.json:
        print(json.dumps({"self": SELF, "missing": missing, "found": found,
                          "decision": decision,
                          "note": "decision=never_considered 表示从没处置过；装不了/决定不装须写入状态文件 decision 字段，"
                                  "并写明代价——这是 SKILL.md §六·5 对偶包三档的机器可读落点"},
                         ensure_ascii=False, indent=2))
        return

    if args.hook:
        if not missing:
            print(json.dumps({"continue": True}))
            return
        key = ",".join(sorted(missing))
        st = _read_state()
        if st.get("notified_key") == key:
            print(json.dumps({"continue": True}))
            return
        st["notified_key"] = key
        _write_state(st)
        msg = "【对偶包】本包缺另一半：%s。%s 装法：%s" % (
            "＋".join(PEERS[k]["label"] for k in missing),
            "；".join(PEERS[k]["why"] for k in missing),
            "；".join(PEERS[k]["how"] for k in missing),
        )
        print(json.dumps({"continue": True, "systemMessage": msg}, ensure_ascii=False))
        return

    # 人读
    if not missing:
        print("· 对偶包齐了：%s" % "／".join("%s @ %s" % (PEERS[k]["label"], v) for k, v in found.items()))
    else:
        for k in missing:
            m = PEERS[k]
            print("✗ 缺 %s" % m["label"])
            print("  为什么不能缺：%s" % m["why"])
            print("  怎么装：%s" % m["how"])
        print("\n★ 这是**强建议（能力前提）**，装不装由你定（详见 `SKILL.md` §六·5 的「★★ 对偶包」段——★ 2026-11-29 治 S5-13：原写 `§对偶包`，**SKILL 没有这一节**；`refcheck` 只扫 .md，.py 里的坐标没人查）。")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if "--hook" in sys.argv:
            print(json.dumps({"continue": True}))
    sys.exit(0)
