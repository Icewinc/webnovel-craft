# webnovel-craft

一套给中文长篇连载用的写作工程方法。核心是三件事：**把文风变成能数出来的数字**、**把设定锁进单一事实源**、**用可执行的规则去掉 AI 腔**。

不是提示词合集，是两套带检查脚本的流程：

| 层 | 管什么 | 工具 |
|---|---|---|
| 建模层 | 像不像那个人写的 | `scripts/check_prose.py` — 六维采样、文风指纹、去 AI 味 |
| 成书层 | 写长了会不会崩 | `scripts/storyctl.py` — 目录契约、红线机检、阅读版、批次 manifest |

```bash
python3 scripts/check_prose.py 你的章节.txt --calibrate
python3 scripts/storyctl.py status "你的书/"
```

两个脚本都只依赖 Python 标准库，无需安装。

---

## 它解决什么问题

用 agent 写小说，通常会在三个地方卡住：

1. **不像**。读了一堆参考文本，写出来还是通用网文腔。
2. **崩**。写到几十章后人物前后不一、伏笔埋了忘、设定自相矛盾。
3. **假**。每段长度接近、每句都完整、情绪都解释清楚——读不进去，但说不清哪里不对。

| 问题 | 解法 | 文档 |
|---|---|---|
| 不像 | 六维采样，产出可量化的文风指纹 | [voice-fingerprint](references/voice-fingerprint.md) |
| 崩 | 圣经七节 + 编号伏笔账本 + 前情日志 | [bible](references/bible.md) |
| 假 | 九条可检查的去 AI 味规则 | [de-ai-rules](references/de-ai-rules.md) |
| 规模化 | 写手→审稿→修订的批次闭环 | [batch-loop](references/batch-loop.md) |
| 模型差异 | 旗舰档给原则，Flash 档给清单 | [models](references/models.md) |

---

## 三种入口

### 一、已经在连载，只想治 AI 味

```bash
# 从你自己已交付的正文测真实基线（别用别人的数字）
python3 scripts/check_prose.py 正文/ --calibrate --write-config style/fingerprint.json

# 按这套基线检查新章节
python3 scripts/check_prose.py 新章节.txt --config style/fingerprint.json

# 配合红线清单，逐条扫套话与结构问题
python3 scripts/storyctl.py check 正文/第204章_章名.md
```

`check_prose` 量的是**节奏**（段长分布、变异系数、对话占比、标点密度）；`storyctl check` 抓的是**具体病灶**（“眼底”“一抹”“空气凝固”这类套话，以及字数、标点配平、章名对仗）。前者告诉你“哪里不像人”，后者告诉你“哪一句要改”。

### 二、要开一本新书

```bash
# 1. 按 core/output-contract.md 的契约建目录
#    书名/{00_作品卡.md, 正文/, 大纲/, 设定/, 追踪/, 阅读版/}

# 2. 填自己的作者圣经（12 条，只能从你打回重写的理由里长出来）
cp core/author-profile.template.md core/author-profile.md

# 3. 盘点、机检、出阅读版
python3 scripts/storyctl.py status "书名/"
python3 scripts/storyctl.py check "书名/正文/"
python3 scripts/storyctl.py render 书名/正文/第001章_章名.md 书名/阅读版/第001章_章名.html
```

### 三、批量出 10 章以上

用 manifest 把“这批要写什么”固化成数据，再交给工作流：

```bash
python3 scripts/storyctl.py manifest 大纲/manifest_第204-210章.json
```

manifest 至少写清每章的**必发生 / 禁止发生 / 停笔点 / 章尾新债**。细纲模板见 [templates/outline-batch.md](templates/outline-batch.md)。

---

## 目录

```
webnovel-craft/
├── SKILL.md                    # agent 入口：九步工作流
├── core/                       # 规则核（改这里，不改脚本）
│   ├── author-profile.template.md   # 作者圣经模板：12 条怎么填
│   ├── red-lines.default.json       # 红线清单：47 条套话 + 11 条结构检查
│   ├── chapter-title.md             # 章名法则
│   ├── review-rubric.md             # 审稿五道门
│   └── output-contract.md           # 书目录 / 命名 / 交付契约
├── references/                 # 方法论（按需读）
├── skills/                     # 五个分体技能：plan / write / review / polish / study
├── scripts/
│   ├── check_prose.py          # 文风建模与节奏检查
│   └── storyctl.py             # status/check/render/calibrate/titles/manifest
├── templates/                  # 作品卡 / 细纲 / 审稿报告
├── examples/
│   ├── drift-diagnosis.md      # 一次真实的长篇漂移诊断
│   └── demo-book/              # 能跑通的演示书，CI 就在它上面跑
└── tests/                      # 冒烟测试
```

---

## 一个真实发现

用这套方法诊断一本长篇续写时，发现了打字机测不出来的东西：

| 指标 | 原作 | 续写早期 | 续写晚期 |
|---|---|---|---|
| 段均字数 | 39.2 | 27.7 | 16.4 |
| 省略号/千字 | 6.0 | 2.9 | 0.1 |
| 对话占比 | 16% | 38% | 72% |

漂移是**单向、渐进**的：每一批都往前挪一点，任何单章抽查都发现不了。而且变异系数**反而上升**了（0.62 → 0.83），如果不和段均字数一起看，会得出“节奏更丰富了”的错误结论。

完整诊断过程见 [examples/drift-diagnosis.md](examples/drift-diagnosis.md)。

## 三条原则

**先建模，再动笔。** 没有指纹就开始写，产出的必然是通用腔。建模是一次性成本，收益是每一章都少改一轮。

**伏笔只推进，不泄底。** 所有伏笔进编号账本，写明回收章节和“本批允许推进到哪一步”。没有这一列，助手要么不敢碰，要么一次揭完。

**能数的就写成数字。** “句子要有长短变化”是废话；“连排短句不超过 3 组就要换长句”可执行。“文风要干净”是废话；“省略号每千字 4–10 次”可检查。

## 关于阈值的警告

**仓库里所有阈值都是示例，不能照抄。**

阈值取决于具体的作者和题材。凭经验设定的阈值有个真实案例：把段长变异系数的健康下限设成 0.7，结果人类作者的原作中位数是 0.62——被自己的脚本判成 AI 生成。

所以永远先跑 `--calibrate`，拿到样本的真实分布，再设阈值。`core/red-lines.default.json` 里的字数区间同理：它来自一本生活流长篇的实测，不是普适标准。用自己的书 calibrate 一遍，再改 `core/red-lines.json`。

## 怎么改自己的规则

三层，从上到下依次覆盖：

```
core/author-profile.md         你的 12 条铁律（个人，不入库）
core/red-lines.json            你的红线阈值（个人，不入库）
core/red-lines.default.json    仓库默认值（任何人都能用）
```

`storyctl` 优先读 `core/red-lines.json`，没有才用默认值。这样你升级本仓库时，个人规则不会被覆盖。

## 作为 skill 使用

`SKILL.md` 是标准 skill 格式（YAML frontmatter + markdown body），可以直接放进：

- `~/.agents/skills/webnovel-craft/`
- `<project>/.agents/skills/webnovel-craft/`

放进之后，提到“续写”“贴文风”“去 AI 味”“长篇连载”时会被自动加载。`references/` 与 `core/` 下的文档按需读取，不占常驻上下文。

也可以用 [skills/](skills/README.md) 里的五个分体技能（plan / write / review / polish / study），每个只加载自己那一块，上下文更省。它们共用同一套 `core/`，改规则只改一处。

## 适用范围与边界

**适用**：中文长篇连载的续写与原创、系列短篇、需要保持统一语声的多章内容。方法论部分（声口卡、伏笔账本、批次闭环）可迁移到剧本、口播稿、系列内容。

**不适用**：一次性短文（不划算）、需要严格事实准确性的非虚构（这套方法只管文体）、跨语言仿写（标点密度、段落习惯的基线完全不同）。

**版权**：本仓库只包含方法、统计指标和自己撰写的示例，不包含任何第三方作品原文。仿写他人作品时，产出物的版权状态取决于你的使用方式——个人阅读、公开发布、商业连载的法律边界各不相同，请自行判断。

## 版本与迭代

改动记在 [CHANGELOG.md](CHANGELOG.md)。规则的迭代来自实战：**每写完一批，问一句“这条打回理由是不是所有书都适用”——是就沉淀进 `core/`，不是就留在自己书的作品卡里。** 这是本仓库唯一的增长方式。

## License

MIT. 见 [LICENSE](LICENSE)。
