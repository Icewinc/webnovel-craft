# skills/ —— 五个分体技能

`SKILL.md`（仓库根）是总入口，讲九步工作流。这里把它拆成五个可单独加载的技能，每个只管一件事，上下文更省：

| 技能 | 管什么 | 典型触发 |
|---|---|---|
| [plan](plan/SKILL.md) | 开书、定设定、卷纲、细纲、批次 manifest | 「开书」「出卷纲」「补细纲」 |
| [write](write/SKILL.md) | 单章正文、批量长航工作流 | 「写第 N 章」「续写」「跑一批」 |
| [review](review/SKILL.md) | 双轨审稿：工业质量 + 读者视角 | 「审一下」「这章行不行」 |
| [polish](polish/SKILL.md) | 三层去 AI 味：表达 / 用笔 / 因果 | 「去 AI 味」「精修」 |
| [study](study/SKILL.md) | 拆文对标、同人续写的正典同步 | 「拆这本书」「对标原作者」 |

## 共用同一套规则核

五个技能都不自带规则，动笔前统一读仓库根的 `core/`：

- `core/author-profile.template.md` — 你的 12 条（复制成 `core/author-profile.md` 再填）
- `core/red-lines.default.json` — 套话红线（复制成 `core/red-lines.json` 再调）
- `core/review-rubric.md` — 审稿五道门
- `core/chapter-title.md` — 章名法则
- `core/output-contract.md` — 目录与交付契约

改规则只改 `core/`，五个技能一起生效；不要在单个技能的 reference 里复制一份规则，那样一定会分叉。

## 安装

整仓放进 skills 目录即可，五个子技能会随仓库一起被索引：

```bash
git clone <本仓库> ~/.agents/skills/webnovel-craft
```

也可以只软链单个技能，比如只想要精修：

```bash
ln -s ~/.agents/skills/webnovel-craft/skills/polish ~/.agents/skills/polish
```

## 已知粗糙处

这五个技能是从一套长期自用的流程里提炼的，示例已换成通用写法，但个别条目还带着原作者的个人偏好（尤其是 `plan/references/design-cards.md` 里的四问和 `polish/` 三层诊断的措辞）。用的时候按自己的书改，不用当标准答案。
