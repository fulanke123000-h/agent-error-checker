#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从模板生成一个带设施的新 skill 骨架

用法:
    python init_skill.py <目标目录>            # 例如 python init_skill.py ~/.workbuddy/skills/my-skill
    python init_skill.py <目标目录> --name 我的技能

做什么:
  1. 复制 template/（SKILL.md + references/占位；**不含 LEDGER.md**——台账必须在包外）；scripts/ 的可执行件（清单见 `SCRIPTS_TO_INSTALL`，含 verify/falsify 依赖的 `loading_ledger.py`）由本脚本另拷
  2. 把 frontmatter 的 name 换成目录名（或 --name）
  3. 复制后立刻跑一次 verify，把结果打出来
  4. **幂等**：目标目录已存在且非空 => 拒绝并说明，不覆盖、不合并

为什么这样设计:
  * 新技能自带整套门禁脚本（以 `SCRIPTS_TO_INSTALL` 为准，共 **18 个**（2026-12-20 第 7 道实测常量重算；源包实际数仍须重算（`ls scripts/*.py | wc -l`）=20；`init_skill.py` 与 `package.py` 两个生成器不进用户包）：以 `SCRIPTS_TO_INSTALL` 常量为准（18 个；**不在此重列名单——重列必漂移**，R2-04））——★ 2026-11-29 治 S5-10：原括号只列 6 个，与下面的常量对不上—— 「不读文档的人也自动带着设施」。★ 2026-12-20 修：旧文「20 个」与「17 个」并存自相矛盾，实测常量 18，两处统一。
  * 但设施是**副本**，会漂移；故 SKILL.md 里注明「以 agent-error-cheker 的源为准」，
    升级时用 --force-scripts 只覆盖脚本清单里的文件（见 `SCRIPTS_TO_INSTALL`）。
"""
import io
import os
import shutil
# ★★ init 要装的脚本清单——**唯一正本在此**（2026-11-27 治结构）：
#   verify/falsify 现在 `from loading_ledger import ...`，漏装它 ⇒ 新包 ImportError。
#   改依赖时只改这一处，两处循环都引用它。
SCRIPTS_TO_INSTALL = (
    # 原有 8 个
    "verify.py", "falsify_verify.py", "patch_diet.py", "loading_ledger.py",
    "refcheck.py", "number_audit.py", "snapshot.py", "repeat_scan.py",
    # ★ 2026-11-29 治 S5-72：原来只装 8 个，而源包已有 17 个（其中 `init_skill.py` 自身不进清单） ⇒
    #   新包里 pair_check/staleness_watch/feedback_watch/setup_hooks/check_update/
    #   postfix_check/blindspot_scan/ledger_audit 全成孤儿（verify 第5问仍 PASS，
    #   只在提示行写「等于没门」）。实测这 9 个只依赖标准库或 loading_ledger（已在清单），
    #   所以**全装**——每个脚本的依赖都在本清单内，无新依赖。
    "pair_check.py", "staleness_watch.py", "feedback_watch.py", "setup_hooks.py",
    "check_update.py", "postfix_check.py", "blindspot_scan.py", "ledger_audit.py", "audit_ledger.py",
    "falsify_ledger.py",  # R5-64：audit_ledger 的独立证伪器（不混 falsify 的 27 例）
)
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
TPL = os.path.join(SKILL_ROOT, "template")


def main():
    argv = sys.argv[1:]
    force_scripts = "--force-scripts" in argv
    name = None
    if "--name" in argv:
        k = argv.index("--name")
        if k + 1 < len(argv):
            name = argv[k + 1]
            argv = [a for i, a in enumerate(argv) if i not in (k, k + 1)]
    pos = [a for a in argv if not a.startswith("--")]
    if not pos:
        print(__doc__)
        return 1

    target = os.path.abspath(os.path.expanduser(pos[0]))
    skill_name = name or os.path.basename(target.rstrip("\\/"))

    # 幂等：已存在且非空则拒绝（--force-scripts 例外，只覆盖 scripts）
    if os.path.isdir(target) and os.listdir(target):
        if not force_scripts:
            print("拒绝：目标目录已存在且非空 → %s" % target)
            print("  · 想更新门禁脚本：加 --force-scripts（只覆盖 scripts/ 清单内的文件）")
            print("  · 想新建：换一个空目录")
            return 1
        # ★★★ 2026-11-20 修（#12，作者方异主体审查实测）：这里原先直接 copyfile 到
        #   `target/scripts/`，而该目录可能不存在（目标目录非空但没 scripts/）⇒ FileNotFoundError 裸崩。
        #   正常分支（copytree 之后）有 makedirs，这个分支漏了 ⇒ 补上。
        sdir = os.path.join(target, "scripts")
        os.makedirs(sdir, exist_ok=True)
        # ★★★ 2026-11-29 治 R2-39：原缺件只 print 后继续、最后 return 0 ⇒
        #   **升级"成功"了但脚本少一半**（实测：源包缺 ledger_audit 时 snapshot 静默退化）。
        #   ⇒ ①缺件计数，有缺就 rc≠0 ②升完跑 verify，别让用户以为升级成功。
        missing = []
        for fn in SCRIPTS_TO_INSTALL:
            src = os.path.join(HERE, fn)
            if os.path.isfile(src):
                shutil.copyfile(src, os.path.join(sdir, fn))
                print("  已更新 scripts/%s" % fn)
            else:
                missing.append(fn)
                print("  ! 源文件缺失，未更新：%s" % fn)
        print("完成：只更新了门禁脚本，其余文件未动。")
        if missing:
            print("! **升级不完整**：缺 %d 个脚本（%s）——装好的包会缺门禁，不许当成升级成功。"
                  % (len(missing), "、".join(missing[:5])))
            return 1
        # 升完自检：让"升级成功"有可见证据，不是"复制完了就完事"
        try:
            r = subprocess.run([sys.executable, os.path.join(sdir, "verify.py"), "--target", target],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=300)
            if r.returncode not in (0, 2):
                print("! 升级后 verify rc=%d —— 脚本齐了但自检不过（骨架可能未填），详见输出" % r.returncode)
                return 3
        except (OSError, subprocess.SubprocessError) as e:
            print("! 升级后自检跑不起来（不静默）：%s" % e)
            return 3
        return 0

    if not os.path.isdir(TPL):
        print("模板目录缺失：%s" % TPL)
        return 2

    # ★★★ 2026-11-20 修（台账 A1，第四轮异主体自检）：原样 copytree 整个 template/
    #   ⇒ 把 template/LEDGER.md 一起复制进用户包。而三处规定都说台账必须在**包外**
    #   （50-install-wizard「必须放包外」／README「不污染包」／snapshot._ledger_path()）——
    #   包内那份会被 skillhub publish 打进上架包，**用户的内部问题清单就这么被上架了**。
    #   ⇒ 排除它：用户要台账时，由向导第 3 步装 4 复制到 `~/.agent-error-cheker/<包名>/`。
    shutil.copytree(TPL, target, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("LEDGER.md"))
    # ★ 2026-11-29 治 R4-28：用户包装了 snapshot.py 却没有 SELFCHECK_LOG.md ⇒
    #   用户一跑 snapshot 就 rc=1「找不到」，而 template/SKILL.md 还把 snapshot 列为可用脚本。
    #   ⇒ 给新包放一份**空白**日志（带 AUTO 标记），snapshot 首次跑就能写机器段。
    #   ★ 不是复制源包的日志——那份含作者侧机器输出，不该进用户包。
    # ★★★ 2026-12-06 治 R5-56：原来这段骨架**内联在本文件** ⇒ 改模板要改代码、是第二副本。
    #   正本移到 `template/空白自检日志.md`（不同名——`package.py:EXCLUDE_TOP` 按文件名排除
    #   "SELFCHECK_LOG.md"，若模板也叫这名就进不了上架包）；init 只复制＋改名。
    log = os.path.join(target, "SELFCHECK_LOG.md")
    if not os.path.isfile(log):
        _blank = os.path.join(TPL, "空白自检日志.md")
        if os.path.isfile(_blank):
            shutil.copyfile(_blank, log)
        else:
            # 用户包只拿 scripts/ 没拿 template/ 时的兜底（保留原行为，不静默失败）
            io.open(log, "w", encoding="utf-8", newline="\n").write(
                "# 自检日志（用户包）\n\n"
                "> ⚠ 模板 `空白自检日志.md` 未随包提供——这是降级骨架，建议从源包取正本。\n\n"
                "<!-- AUTO:BEGIN -->\n（尚未生成。）\n<!-- AUTO:END -->\n\n## 人工段（snapshot 不覆盖）\n")
    # 把可执行件＋依赖模块放进新技能（自包含；清单见 SCRIPTS_TO_INSTALL）
    sdir = os.path.join(target, "scripts")
    os.makedirs(sdir, exist_ok=True)
    for fn in SCRIPTS_TO_INSTALL:
        shutil.copyfile(os.path.join(HERE, fn), os.path.join(sdir, fn))

    # ★ 2026-11-29 治 R5-69：`skill_meta.json`（含 download_api）也要随包走，
    #   否则 `check_update.py` 在用户包里读不到元数据 ⇒ 更新检查永久"读不出→本次跳过"。
    _meta = os.path.join(HERE, "skill_meta.json")
    if os.path.isfile(_meta):
        shutil.copyfile(_meta, os.path.join(sdir, "skill_meta.json"))

    # 换 name
    sk = os.path.join(target, "SKILL.md")
    s = io.open(sk, encoding="utf-8").read()
    s = s.replace("name: <技能名>", "name: %s" % skill_name, 1)
    io.open(sk, "w", encoding="utf-8").write(s)

    print("已生成：%s" % target)
    print("  SKILL.md / references/ / scripts/(%s)" % "+".join(SCRIPTS_TO_INSTALL))
    print("  ★ 门禁脚本是副本，以 %s 为准；升级用 --force-scripts" % os.path.join(SKILL_ROOT, "scripts"))
    print("-" * 62)
    try:
        p = subprocess.run([sys.executable, os.path.join(sdir, "verify.py")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        print((p.stdout or "") + (p.stderr or ""))
        print("下一步：把 SKILL.md 里 <尖括号> 全部换成真内容，再复跑。")
        # ★★ 2026-11-13 全量自检（丙脑 #15）：原先无论 verify 结果如何都 return None ⇒ 退出码 0，
        #   脚本自己 FAIL 了却对外报成功（典型静默降级）。⇒ 不再一律 return None；
        #   **把"非 0/2"统一映射成 3**（2026-11-21 校正 J11：原注释说"把 verify 的退出码传出去"，
        #   实际不是透传，是映射——verify rc=1 时 init 报 3，不是 1）。
        if p.returncode not in (0, 2):
            print("⚠ 生成成功，但自检未通过（verify rc=%d）—— 骨架未填完是正常的，别当成品。" % p.returncode)
            return 3
    except Exception as e:
        print("提示：自动自检未跑成（%s），请手动执行 scripts/verify.py" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
