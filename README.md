# agent错误检查使者（agent-error-cheker）

> **给「说不清的错」命名的语言。**
> agent 反复犯同一个错，你说得出「它错了」、说不出「哪错了、为什么错了」——这套判据把模糊的不满翻成可指认的失效形态，并告诉你该查哪几处、该动什么。

[![SkillHub](https://img.shields.io/badge/SkillHub-300%2B%20downloads-2ea44f)](https://skillhub.cn/skills/user_7fe4e887/agent-error-cheker)
![version](https://img.shields.io/badge/version-4.2.15-blue)
![license](https://img.shields.io/badge/license-MIT-green)

- 🔍 **不需要装 skill、不需要跑包**：哪怕只是在默认 agent 上做普通任务，也能直接按这套语言诊断
- 🧭 **两种用法**：①【诊断】把「不对劲」翻译成可指认的形态（假绿门禁／两处都记／数字错位…）；②【装载】把诊断设施装到你自己的 skill 上，agent 当向导一步步问
- ⚖️ **不打分、不承诺通过＝做完了，也不承诺穷尽**：判据覆盖不到的类别按表走反而更容易漏，用完还要用自己的眼睛过一遍
- 🧑‍💼 **办公场景也适用**：改一个冒一个／我只让你干这个／上次有的现在没了／别凭记忆写／查不到就跳过／你就知道让我拍板

---

## 安装

```bash
npx skills add fulanke123000-h/agent-error-checker
```

手动安装：把本仓库的 `技能包/` 整个复制到 `~/.claude/skills/agent-error-cheker/`（其他 Agent 换成各自约定的 skills 目录即可）。

> 注意：SkillHub 的公开 slug 是 `agent-error-cheker`（少一个 k），与本地目录及本仓库名 `agent-error-checker` 仅差一个字母，安装时请用上面给出的完整命令。

---

## 装完怎么用

刚装完，对 agent 说一句：

> 「装好了，怎么用？」

它按对象分流（**刚装完的**才问这一句；其余直接按诊断接）：
1. **诊断（默认）**——说得出「错了」但说不出「哪错了」，直接把现象贴过来；
2. **装载（可选）**——想把这些设施长期留下来时，才一步步装到自己的包上。

不想回答问题就想看例子：直接读 `技能包/README.md` 的「八个常见场景」。

---

## 它和 `agent-assignment-aligner` 是一对

- **agent-error-cheker**：查「它交的东西可不可信」（**事后**）
- [agent-assignment-aligner](https://github.com/fulanke123000-h/agent-assignment-aligner)：查「我要的东西说清没有」（**事前**）

---

## 包里有什么

仓库的 `技能包/` 就是技能本体：

| 路径 | 内容 |
|---|---|
| `技能包/SKILL.md` | 判据与教材本体：导航表、失效形态语言、诊断起手、装载流程、边界声明 |
| `技能包/README.md` | 八个常见场景、实验设计与用法说明 |
| `技能包/references/` | 方法论、验收口径、术语、判据教训、补救、装载向导、治理与回归覆盖 |
| `技能包/scripts/` | 核验、反证、账本、快照、钩子安装等脚本（纯 Python 标准库） |
| `技能包/template/` | 台账与空白自检模板 |

---

## 关于作者与协议

作者：**学马克思的侯学长（有易）**。
首发与发布渠道：[SkillHub · agent错误检查使者](https://skillhub.cn/skills/user_7fe4e887/agent-error-cheker)。

## License

[MIT](LICENSE) © 2026 侯泽宇（学马克思的侯学长 / 有易）

> 商用、二创、二次分发均无需另行授权，保留版权声明即可；也欢迎把改进提回本仓库。

---

## For English readers

**agent-error-cheker** is a diagnostic vocabulary for runtime failures of AI agents — false-green gates, swallowed exceptions, duplicated records, hardcoded coordinates, mismatched numbers. It names the vague sense that "something is wrong" into checkable failure modes and points to where to look. It does not score skills and does not promise exhaustive detection. Pure Markdown + stdlib Python, MIT licensed.

```bash
npx skills add fulanke123000-h/agent-error-checker
```
