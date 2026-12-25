#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包上架 zip —— 带核对的版本（治 R2-36/37/43：上架包曾是 v2.3.1 旧版）。

为什么要有这个脚本（2026-11-29 上架前自检第二轮）：
  上架 zip 是 11-27 手工打的 v2.3.1；源包已 v3.4.1、九轮治理成果全没进 zip。
  ⇒ "手工打包"这一步本身就是判据 17 说的"不产出可见物的步骤必被跳过"——
    这里把版本/脚本数/新产物做成**打包前的硬核对**，不通过就拒绝打包。

用法：
    python scripts/package.py --check      # 只核对，不写文件
    python scripts/package.py --out <zip>  # 核对通过后打包
    python scripts/package.py --verify <zip>  # 解包核对一个已存在的包
"""
import argparse
import io
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
INNER = "agent-error-cheker"          # zip 内层目录名（与旧包一致）

# ★ 排除：作者侧产物，不上架（治 R2-43：原来只有 LEDGER 一条警告）
EXCLUDE_TOP = {
    "SELFCHECK_LOG.md", "HISTORY.md", "LEDGER.md",
    "__pycache__", ".git", "*.zip",
}
# ★ 必须存在的新产物（治 R2-28/37：本轮新建却不在 zip）
REQUIRED = [
    "LICENSE",
    "scripts/skill_meta.json",
    "scripts/audit_ledger.py",
    "references/60-回归覆盖.md",
    "template/底盘-该有什么.md",
    "scripts/ledger_audit.py",
    "scripts/pair_check.py",
    "scripts/postfix_check.py",
    "references/trigger-evals.md",
    "scripts/falsify_ledger.py",
]
# ★ 不写死（判据 5：写死的数改完就过期）——从正本 SCRIPTS_TO_INSTALL 实读。
#   源包脚本 = 清单长度 + 不在清单内的工具脚本（init_skill 自身、package 自身）。
def _install_names():
    t = io.open(os.path.join(HERE, "init_skill.py"), encoding="utf-8").read()
    m = re.search(r"SCRIPTS_TO_INSTALL\s*=\s*\((.*?)\)", t, re.S)
    return set(re.findall(r'"([a-z_]+\.py)"', m.group(1))) if m else set()


def _install_count():
    names = _install_names()
    return len(names) if names else -1


def version():
    t = io.open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read()
    m = re.search(r"^version:\s*(\S+)", t, re.M)
    return m.group(1) if m else None


def collect():
    """返回相对 ROOT 的文件列表（排除作者侧产物）。"""
    out = []
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in EXCLUDE_TOP and not d.startswith(".")]
        rel_dir = os.path.relpath(dp, ROOT)
        if rel_dir == ".":
            rel_dir = ""
        for f in fns:
            rel = os.path.join(rel_dir, f) if rel_dir else f
            # ★ 2026-11-29 治 R5-67：原来 `f in EXCLUDE_TOP` 会把 **template/LEDGER.md** 也排掉
            #   （f 只是文件名 "LEDGER.md"），而 50-install-wizard 装4 要求"从源包取 template/LEDGER.md"
            #   ⇒ 只拿上架包的人取不到模板。改成：只在**顶层**排 LEDGER.md，template/ 下放行。
            _top_ledger = (f in EXCLUDE_TOP and rel_dir == "" and f == "LEDGER.md")
            if (_top_ledger or (f in EXCLUDE_TOP and f != "LEDGER.md")
                    or f.endswith(".zip") or f.endswith(".pyc")):
                continue
            # ★ 2026-11-29 治 R5-69：原来 scripts 下**非 .py 一律排除** ⇒ `skill_meta.json`
            #   （含 download_api，check_update 硬读）进不了 zip ⇒ **所有用户的更新检查永久失效**。
            #   实测：源包有该文件 1191 字节，zip 里没有。
            if rel_dir == "scripts" and not (f.endswith(".py") or f.endswith(".json")):
                continue
            out.append(rel.replace("\\", "/"))
    return sorted(out)


def check():
    errs = []
    v = version()
    if not v:
        errs.append("SKILL.md 无 version 字段")
    files = collect()
    for r in REQUIRED:
        if r not in files:
            errs.append("缺必需产物：%s" % r)
    n_scripts = len([f for f in files if f.startswith("scripts/") and f.endswith(".py")])
    inst = _install_count()
    # 源包 = 清单 + init_skill 自身 + package 自身；多出来的必须逐个叫得出名字
    expected = inst + 2
    if inst < 0:
        errs.append("读不到 SCRIPTS_TO_INSTALL —— 安装清单正本缺失")
    if n_scripts != expected:
        errs.append("源包脚本 %d 个，应为 %d（清单 %d + init_skill + package）——"
                    "★ 多出来的脚本必须显式加进白名单，不许悄悄进包"
                    % (n_scripts, expected, inst))
    expected_names = _install_names() | {"init_skill.py", "package.py"}
    actual_names = {os.path.basename(f) for f in files
                    if f.startswith("scripts/") and f.endswith(".py")}
    if actual_names != expected_names:
        errs.append("脚本名单不符：多出 %s／缺失 %s（只核数量会让同名替换或漏件蒙混过关）"
                    % (sorted(actual_names - expected_names), sorted(expected_names - actual_names)))
    for bad in ("SELFCHECK_LOG.md", "HISTORY.md", "LEDGER.md"):
        if bad in files:
            errs.append("作者侧产物不应打包：%s" % bad)
    return v, files, errs


def verify_zip(zpath):
    if not os.path.isfile(zpath):
        print("zip 不存在：%s" % zpath)
        return 2
    z = zipfile.ZipFile(zpath)
    ns = z.namelist()
    pre = INNER + "/"
    inner = [n[len(pre):] for n in ns if n.startswith(pre)]
    sk = [n for n in ns if n.endswith("/SKILL.md")]
    v = None
    if sk:
        v = re.search(r"^version:\s*(\S+)", z.read(sk[0]).decode("utf-8", "replace"), re.M)
        v = v.group(1) if v else None
    errs = []
    if v != version():
        errs.append("zip version=%s ≠ 源包 version=%s —— **上架的是旧版**" % (v, version()))
    for r in REQUIRED:
        if pre + r not in ns:
            errs.append("zip 缺必需产物：%s" % r)
    for bad in ("SELFCHECK_LOG.md", "HISTORY.md", "LEDGER.md"):
        if pre + bad in ns:
            errs.append("zip 混入了作者侧产物：%s" % bad)
    n = len([n for n in inner if n.startswith("scripts/") and n.endswith(".py")])
    # ★ 2026-11-29 治 R3-07：原来这里只**打印**脚本数不做断言——
    #   实测造一个假 zip（版本对+必需产物齐、但缺 verify/falsify 等 12 个脚本）⇒ 仍"✓ 全部通过" rc=0。
    #   check() 有断言、verify_zip() 没有 ⇒ 同一个事实两套口径。
    expect = _install_count() + 2   # 清单 + init_skill + package（两个生成器）
    if n != expect:
        errs.append("zip 脚本 %d 个，应为 %d（安装清单 %d + 2 个生成器）——**缺脚本不能算通过**"
                    % (n, expect, _install_count()))
    expected_names = _install_names() | {"init_skill.py", "package.py"}
    actual_names = {os.path.basename(z) for z in ns if z.startswith("scripts/") and z.endswith(".py")}
    if actual_names != expected_names:
        errs.append("zip 脚本名单不符：多出 %s／缺失 %s（check() 与 verify_zip() 同一口径）"
                    % (sorted(actual_names - expected_names), sorted(expected_names - actual_names)))
    print("zip 核对：version=%s｜脚本 %d/%d 个｜条目 %d 个" % (v, n, expect, len(ns)))
    for e in errs:
        print("  ✗ " + e)
    if not errs:
        print("  ✓ 全部通过")
    return 1 if errs else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--verify", metavar="ZIP")
    ap.add_argument("--out", metavar="ZIP")
    args = ap.parse_args()

    if args.verify:
        return verify_zip(args.verify)

    v, files, errs = check()
    print("源包核对：version=%s｜文件 %d 个｜脚本 %d 个"
          % (v, len(files), len([f for f in files if f.startswith("scripts/") and f.endswith(".py")])))
    for e in errs:
        print("  ✗ " + e)
    if errs:
        print("结论：**拒绝打包** —— 先修上面 %d 项。" % len(errs))
        return 1
    print("  ✓ 源包核对通过")
    if args.check or not args.out:
        return 0

    tmp = args.out + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(ROOT, f.replace("/", os.sep)), INNER + "/" + f)
    os.replace(tmp, args.out)
    print("已打包：%s" % os.path.abspath(args.out))
    return verify_zip(args.out)


if __name__ == "__main__":
    sys.exit(main())
