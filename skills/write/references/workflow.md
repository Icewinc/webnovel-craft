# 长航工作流

> 目标：一个工作流跑 6-8 章一段，或 30-50 章一批；写手/审稿/精修 agent 复用，吃满 Prompt Caching；中途不打扰作者。

---

## 一、五节点

```
写手（≤2 轮）
  ↓
双审并发（A 工业质量 / B 读者视角）
  ↓
精修（三步走）
  ↓
机检 + 渲染 HTML
  ↓
看板上报
```

### 写手

- 第一段提示词：必读 Skill + 作者圣经 + 作品卡 + 本章设定。
- 只写正文，直接 Write。
- 不自检、不写测试、不 rm。
- 返回 `skillsRead`、`report`、`success`。

### 双审

- A：`review` + `core/review-rubric.md` + `core/red-lines.default.json` + 作品卡。
- B：`review` + 作品卡 + 读者视角参考。
- 并发；各自返回 `skillsRead`、`verdict`、`top5`、`other`。
- 都“通过”才进精修；任一“不过”打回写手。

### 精修

- `polish` + `core/red-lines.default.json` + 三层 reference。
- Read 通读 → 统合 Edit → Read 复核。
- 返回 `skillsRead`、`fixed`、`status`。

### 机检

- `python3 scripts/storyctl.py check <md> --profile <book> --json`
- `python3 scripts/storyctl.py render <md> <html> ...`
- 必须解析 stdout 的 `char_count`，写进看板。

### 看板

- 每行：章节、章名、纯字数、Skill 读取数（写N/审N/修N）、双审判定、状态。
- 看板 id 和标题来自 manifest。

---

## 二、从 manifest 生成工作流

```bash
python3 scripts/storyctl.py workflow manifest_第204-210章.json \
  .zcode/workflow-drafts/本书-第204-210章州城对账.dwf.ts
```

生成后**必须人工检查**：

- [ ] `CONFIG` 的 `baseDir`、`scriptPath`、`coreDir`、skill 路径正确。
- [ ] `chapters` 数量、章号、文件名正确。
- [ ] 每个 agent 的 system prompt 含“禁止 rm”。
- [ ] 写手 prompt 第一段是 Skill 读取指令。
- [ ] 写手 prompt 含“禁止自检/测试脚本”。
- [ ] 审稿 prompt 第一段是 Skill 读取指令。
- [ ] 精修 prompt 含“三步走”。
- [ ] 机检命令带 `--profile`。
- [ ] 看板 id/标题正确。
- [ ] 没有硬编码已失效的模型 provider。

---

## 三、工作流结构（模板说明）

模板：`templates/batch-workflow.dwf.ts.tmpl`

核心结构：

```ts
const CONFIG = {{CONFIG_JSON}};
const chapters: ChapterMeta[] = {{CHAPTERS_JSON}};

const writer = agent("写手", { system: [...] });
const reviewerA = agent("工业质量官", { system: [...] });
const reviewerB = agent("读者视角官", { system: [...] });
const fixer = agent("精修师", { system: [...] });

for (const ch of chapters) {
  // 1. 写手（≤2 轮）
  // 2. 双审并发
  // 3. 精修
  // 4. 机检 + 渲染
  // 5. 看板
}
```

**为什么 agent 定义在循环外**：复用上下文，吃 Prompt Caching；不要在每章里新建 agent。

**为什么 manifest 驱动**：章节元数据不写死在脚本里，换一批只换 manifest，不重写 300 行。

---

## 四、监控节奏

- 工作流启动后，**静默后台看护**。
- 每 10-20 章看一次看板；不要每章汇报。
- 一批收官（6-8 章）或大阶段（30-50 章）时，给作者一次汇总：
  - 写了哪几章、每章一句话；
  - 字数区间、有没有异常；
  - 双审通过率、精修改了什么；
  - 下一批接什么。
- 中途异常：先自己定位/修复/重跑，再汇报；不要一有问题就弹窗。

---

## 五、失败处理

| 情况 | 处理 |
|---|---|
| 写手 2 轮不过 | 停，把锚点缺陷清单给作者；不无限重试 |
| 双审分歧大 | 以 A 轨的结构问题优先；B 轨的读者感受作为参考 |
| 精修引入新问题 | 回滚该处，只保留有效修改 |
| 机检失败（引号/字数） | 让精修定点修；不要口头宣称通过 |
| 工作流中断 | 看日志定位；能从断点续跑就续，不能就重开该章 |
| 模型无响应 | 换当前会话已跑通的模型；不硬等 |
| 文件缺失 | 停，报准确路径；不猜、不新建同名 |

---

## 六、模型选择

- 不要硬编码历史 provider（如 GLM-5.3）；通道可能已失效。
- 子 agent 优先跟随当前会话已跑通、稳定响应的模型。
- 写手/审稿/精修可以用同一模型，也可以写手用强一点的、审稿用快一点的；以实际跑通为准。
- 不要在 prompt 里写“你必须用 XX 模型”；由工作流配置决定。

---

## 七、批次大小

- **6-8 章 = 一段自然剧情**。
- **30-50 章 = 一次长航**。
- 不要 3-4 章一批：冷启动多、Prompt Caching 吃不满、剧情碎。
- 不要 100 章一个工作流：出错难定位、看板太长、中途无法调整。
- 长航中途可以停；停之前把当前章写完、精修完、机检完。

---

## 八、看板字段

```ts
artifact.table("progress_life_batch204", {
  title: "《本书》第204-210章长航大盘",
  columns: [
    { field: "chapter", label: "章节" },
    { field: "title", label: "章名" },
    { field: "chars", label: "纯字数" },
    { field: "skills", label: "Skill读取" },
    { field: "verdict", label: "双审判定" },
    { field: "status", label: "状态" }
  ],
  key: "chapter"
});
```

`skills` 格式：`写4/审4/修4`，由 `skillsRead` 实际行数统计。读数为 0 视为不合格。

---

## 九、禁止

- 写手自检/写测试/跑单测。
- 中途 `rm`/`unlink`。
- 整章推倒重写。
- 为字数硬卡。
- 跳过机检口头宣称完成。
- 同时开多个长航工作流。
- 把 100 章塞进一个工作流。
- 在 prompt 里硬编码失效模型。
