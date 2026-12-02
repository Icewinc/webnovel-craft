# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号用语义化版本。

## [0.3.0] - 2026-12-02

把总入口的九步工作流拆成五个可单独加载的分体技能，规则核仍然共用一份。

### 新增

- `skills/plan`：开书、卷纲、细纲、批次 manifest；附设计卡（信息差、代价、女主四问、反派账本）
- `skills/write`：单章写作 + 长航工作流；附上下文包、四份常用技法（情感/打脸反转/悬念/战斗）
- `skills/review`：双轨审稿（工业质量官 + 读者视角官），第二轮只核销
- `skills/polish`：三层诊断（表达 / 叙事用笔 / 故事因果），定点手术
- `skills/study`：拆文对标、同人续写的正典同步
- `skills/README.md`：五个技能的边界、安装方式、与 `core/` 的关系
- `tests` 新增可移植性检查：仓库内不允许出现写死的家目录路径

### 说明

- 五个技能不复制规则，统一读 `core/`，改规则只改一处
- 示例已改为通用写法；个别条目仍带原作者偏好，`skills/README.md` 里标了位置

## [0.2.0] - 2026-12-02

从"方法论 + 一个检查脚本"扩成两层：建模层管像不像，成书层管会不会崩。

### 新增

- `scripts/storyctl.py`：成书层工具，六个子命令
  - `status` 盘点一本书的真实进度（正文缺口、阅读版缺口、细纲覆盖、字数异常）
  - `check` 单章/整本机检（字数、段长、对话占比、标点配平、47 条套话红线、章名对仗）
  - `render` 生成米黄纸质 HTML 阅读版
  - `calibrate` 从已交付正文统计个人文风基线
  - `titles` 章名检查（四字对仗、超长）
  - `manifest` 批次 manifest 校验
- `core/` 规则核，与脚本分离，改规则不改代码
  - `author-profile.template.md` 作者圣经模板：12 条怎么写、怎么判定合不合格
  - `red-lines.default.json` 默认红线：47 条套话正则 + 11 条结构检查 + 章名规则
  - `chapter-title.md` 章名法则：六种命名法、10 候选法、黑名单
  - `review-rubric.md` 审稿五道门 + 严重度 + 二轮只核销
  - `output-contract.md` 书目录、命名、正文格式、交付契约
- `templates/`：作品卡、批次细纲、审稿报告模板
- `examples/demo-book/`：能跑通的演示书（两章 + 大纲 + 追踪），CI 在它上面跑
- `tests/test_smoke.py`：8 条冒烟测试，含"塞一句套话必须被抓到"的反向验证
- `.github/workflows/test.yml`：Python 3.10 / 3.12 双版本 CI

### 变更

- 私有规则覆盖：脚本优先读 `core/red-lines.json`，没有才用 `core/red-lines.default.json`
- `.gitignore` 改为只忽略仓库根下的正文目录，`examples/` 里的演示书入库

## [0.1.0] - 2026-10-26

### 新增

- `SKILL.md`：九步工作流（立项 → 建模 → 圣经 → 细纲 → 写作 → 机检 → 审稿 → 修订 → 记账）
- `references/`：文风指纹、圣经与伏笔账本、去 AI 味九条、批次闭环、模型分档
- `scripts/check_prose.py`：六维采样、校准、AI 腔检测
- `examples/drift-diagnosis.md`：一次真实的长篇文风漂移诊断
