# 知识库内容：从空框架到可用资产

> 框架已经有了，缺的是**内容**。内容不是“抓一堆文档”，而是**可检索、可追溯、可验证的原子知识**。

---

## 1. 知识类型

| 类型 | 例子 | 用途 |
|---|---|---|
| `entity` | “BTCUSDT 是币安永续合约” | 实体/别名 |
| `concept` | “过拟合 = 样本内好、样本外差” | 概念定义 |
| `fact` | “2026-09-14 BTC 收盘 76805” | 可验证陈述 |
| `rule` | “回测必须扣手续费与滑点” | 约束/规范 |
| `procedure` | “回测五步：切分→信号→执行→成本→评估” | 流程 |
| `example` | “篱笆题：四面 25，靠墙 50” | 案例 |
| `constraint` | “最大回撤超过 10% 停止” | 硬/软规则 |

**一条知识只做一件事。**

---

## 2. 每条知识的字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | 稳定 id |
| `text` | 是 | 原子陈述 |
| `kind` | 是 | 上表七类 |
| `source` | 是 | URL / 文件 / 对话 / 实验 |
| `quote` | 是 | 原文摘录 |
| `confidence` | 是 | 0–1 |
| `valid_from/to` | 否 | 有效期 |
| `tags` | 否 | 领域/实体 |
| `status` | 是 | draft / approved / deprecated |

**没有 `source + quote`，不进知识库。**

---

## 3. 内容从哪来

| 来源 | 优先级 | 做法 |
|---|---|---|
| 自有文档/代码/数据 | 最高 | 直接从项目里抽 |
| 实验结果 | 高 | 回测/测试/论文结论 |
| 领域经典 | 中 | 书/规范/标准 |
| 网页 | 低 | 必须带 URL 与日期 |
| 对话反馈 | 中 | 用户纠正 → 候选 |
| 模型生成 | **最低** | 只能做 draft，不能直接 approved |

**先做“用得上”的三个领域，不做“全”。

---

## 4. 摄取流水线

```
源文件/URL
  → 解析（去噪、分节）
  → 分块（chunk，带位置）
  → 抽 claim（LLM，要求引用原文）
  → 去重（相似度/实体）
  → 分类（fact/rule/procedure/...）
  → 置信度（来源等级 + 交叉验证）
  → 人工/规则审核
  → 入库（draft/approved）
```

**LLM 只负责“抽”，不负责“判真”。**

---

## 5. 质量门

1. **无来源不入库**；
2. **无原文摘录不入库**；
3. **与已有知识冲突 → 标冲突，不静默覆盖**；
4. **高风险领域（医疗/法律/资金）必须人审**；
5. **定期复验**：过期、失效、被证伪 → deprecated。

---

## 6. 冷启动：先做三个领域

建议从你真正会用的地方开始：

| 领域 | 首批内容 |
|---|---|
| AI Agent / EVOC | 本项目的规格、边界、EVOC 公式 |
| 量化/回测 | 无前视、成本、样本外、过拟合 |
| 漫剧/分镜 | 三镜头、连续性、角色一致性 |

每个领域先 **50–100 条高质量**，不要 10,000 条爬来的噪声。

**第一批可以直接从 `infodyn/*.md` 抽。**

---

## 7. 维护

| 动作 | 触发 |
|---|---|
| 合并 | 相似度 ≥0.9 |
| 降级 | 被结果证伪 |
| 归档 | 长期未被检索 |
| 复活 | 再次被引用 |
| 冲突 | 新知识 vs 旧知识 |

**知识库不是仓库，是资产；不维护就会腐烂。**

---

## 8. 评估

| 指标 | 含义 |
|---|---|
| 检索命中率 | 该用的知识被检索到 |
| 引用率 | 回答里真的用了 |
| 纠正率 | 用户纠正知识 |
| 冲突率 | 新旧知识冲突 |
| 任务提升 | 有知识 vs 无知识的答对率 |

**没有评估的知识库，只是自我感动。**

---

## 9. 第一周计划

1. 建表：`knowledge`（含 source/quote/status）；
2. 写 `ingest`：文本 → claim → draft；
3. 抽 `infodyn/*.md` 的 100 条；
4. 人工过一遍，标 approved；
5. 用 10 个真实任务测检索命中率；
6. 根据结果决定第二批领域。

---

## 10. 一句话

> **知识库的内容不是“收集来的”，是“抽出来、标来源、被验证、被使用”的；先小、再准、再大。**

---

## 11. 第一批实测（2026-11-24）

### 11.1 结果

| 指标 | 数值 |
|---|---|
| 源文档 | 3 份（EVOC 规格、记忆设计、本文档） |
| 抽取 claim | **145** |
| facts | 91 |
| rules | 54 |
| 缺 quote 被丢弃 | 0（Ingestor 要求 quote） |
| 精确重复 | 0 |

类型分布：fact 45、rule 54、concept 17、procedure 14、example 15。

检索验证：

```
query: EVOC 目标函数 算力 注意力
top1: EVOC 的目标函数为 max E[U] − λ_c C − λ_h H。
```

### 11.2 问题

1. **粒度过细**：出现“τ 表示容差”“λ_c 表示算力价格”这类低价值定义；
2. **语义重复**：精确去重为 0，但“同一件事换个说法”不少；
3. **全部 draft**：没有人工批准，不能直接当权威知识；
4. **类型简化**：concept/example/procedure 目前都写进 facts 表。

### 11.3 下一步

1. **价值过滤**：novelty × reuse × impact，低价值定义不进 approved 池；
2. **语义去重**：embedding 或 LLM 判重，合并同义条目；
3. **人工批准**：从 145 条里挑 30–50 条高价值，标 approved；
4. **检索评估**：用 10 个真实任务看命中率与回答提升。

**第一批是“原料”，不是“成品”。**

---

## 12. 冷启动实测：核心文档集（2026-11-24）

### 12.1 脚本

- `brain/run_ingest.py`：按 `#`/`##` 分块，代码块内不切，超长块在空行处再切，小块贪心合并；
- `brain/review_drafts.py`：逐条 `a/r/s`，approved 才进检索。

### 12.2 结果

| 指标 | 数值 |
|---|---|
| 核心文档 | 8 份 |
| 分块 | 12 |
| 抽取 claim | **240** |
| facts | 167 |
| rules | 73 |
| 缺 quote 丢弃 | **0** |
| 状态 | 全部 draft |

### 12.3 发现

1. **每个块都正好 20 条** → 撞到 `max_claims=20` 上限，抽取过碎；
2. 240 条对人工审核偏多；
3. 顶层 39 份文档 = 410 块，且含旧版本/重复内容，不适合一次性全喂。

### 12.4 下一轮建议

```bash
python -m brain.run_ingest --max-claims 8 --db brain_knowledge_v2.db
```

先抽 8 条/块，把“定义级碎知识”压下去，再人工审核 30–50 条。

### 12.5 审核 CLI 冒烟

```text
共 240 条 draft
[1/240] fact confidence=0.95
内容： EVOC 引擎规格的目标是最大化期望收益减去算力成本与询问次数的加权和。
原文： $$\max\ \mathbb{E}[U]-\lambda_c C-\lambda_h H$$
来源： EVOC_ENGINE_SPEC.md#part-1
[a]pprove [r]eject [s]kip [q]uit > s
...
完成：approved=0 rejected=0 skipped=2
```

**approved 前，draft 不会进入检索。**

---

## 13. 清洗实测：max_claims=8（2026-11-24）

### 13.1 重新摄取

| 指标 | 数值 |
|---|---|
| 核心文档 | 8 |
| 分块 | 12 |
| claim | **88** |
| facts | 70 |
| rules | 18 |
| 缺 quote 丢弃 | 0 |

### 13.2 自动清洗

`brain/dedup_and_filter.py` 结果：

| 步骤 | 数量 |
|---|---|
| 总 draft | 88 |
| 过短（<10 字） | 0 |
| 泛泛定义 | 0 |
| 语义重复（>0.8） | 0 |
| **最终待审** | **88** |

把阈值降到 0.55 再试，仍然是 0 重复。

### 13.3 结论

1. `max_claims=8` 后，文本已经是宏观句，没有短句/泛句可删；
2. 简单 Jaccard 对“同义改写”不敏感，只能抓近乎逐字重复；
3. 每块仍正好 8 条 → 配额仍被模型填满。

### 13.4 下一步

- 人工直接审这 88 条；
- 更强清洗需要 **embedding / LLM 等价判定**，而不是字面相似度；
- prompt 改为“最多 8 条，宁少勿多，只列会改变理解/决策的”。

**清洗脚本不是没用，是这一批没有它可抓的垃圾；真正要防的是下一批长文档。**

---

## 14. Excel 审核工作流（2026-11-24）

### 14.1 导出

```bash
python -m brain.export_drafts --db brain_knowledge_v2.db \
  --out out/drafts_review.csv
```

列：

```
id, table, content, source, kind, confidence, status
```

- `status` 留空，由你填 `approved` / `rejected`；
- UTF-8 BOM，Excel 打开中文不乱码。

### 14.2 人工填

在 Excel 里只改 `status` 列：

- `approved`：进入检索；
- `rejected`：排除；
- 留空：跳过，保持 draft。

**保存为 CSV UTF-8，不要另存成 .xlsx。**

### 14.3 导入

```bash
python -m brain.import_drafts --db brain_knowledge_v2.db \
  --csv out/drafts_review.csv
```

- 只处理 `approved/rejected`；
- 空值/非法值计入 skipped；
- 找不到 id 计入 not_found；
- 可重复执行，幂等。

### 14.4 本次导出

- 88 条 draft；
- 文件：`out/drafts_review.csv`。

---

## 15. 第一批审核结果（2026-11-25）

### 15.1 判定

| 状态 | 数量 | 内容 |
|---|---|---|
| approved | **14** | 认知层公理 4 条、架构/演化 4 条、实战教训 4 条、配置/流程 3 条（`d470d3c` 重复计一次） |
| rejected | **6** | 代码级细节 4 条 + FRAMEWORK 公式/变换 2 条 |
| draft | **68** | 待后续审核 |

### 15.2 FRAMEWORK_AND_LIMITS

- 保留 6 条概念（H_ref/H_fun 的定义、Φ 的构成等）；
- 拒绝 2 条：
  - `c15c2fe`：变换 Φ 映射到 (I, acc, role)；
  - `4e21776`：符号零和 d+(-d)=0。

**理由：保留概念，拒绝复杂公式。**

### 15.3 检索验证

- `approved` 可检索：查询“自洽 过滤器”命中“自洽是过滤器，不是选择器”；
- `rejected`/`draft` 不返回自身：
  - “存储层使用 SQLite 和文件”不再出现；
  - “自洽只能排除矛盾”不出现。

### 15.4 文件

- 全量状态表：`out/review_applied.csv`
- 库：`brain_knowledge_v2.db`
- 状态计数：draft 68 / approved 14 / rejected 6

---

## 16. 旧项目内容清除（2026-11-25）

### 16.1 判断

信息量化/信息动力学（H_ref、H_fun、Φ、τ_info 等）没有显著结果，
**不应进入知识库**，否则会污染后续检索与推理。

### 16.2 清除范围

| 来源 | 删除 |
|---|---|
| `FRAMEWORK_AND_LIMITS.md` | 8 |
| `PROTOCOL.md` | 8 |
| `PROJECT_SUMMARY.md` | 8 |
| **合计** | **24** |

### 16.3 清除后

| 状态 | 数量 |
|---|---|
| approved | 14 |
| rejected | 4（代码级细节） |
| draft | 46 |
| **合计** | **64** |

验证：

- `old_sources_left = 0`；
- `old_tokens_left = 0`（无 H_ref/H_fun/Φ/τ_info）；
- approved 检索仍正常。

### 16.4 文件

- 备份：`brain_knowledge_v2.before_purge.db`
- 全量状态：`out/review_applied.csv`（64 条）
- 剩余待审：`out/drafts_review_remaining.csv`（46 条）

**旧 `out/drafts_review.csv` 被 Excel 占用，未覆盖。**

### 16.5 保留

- `EVOC_ENGINE_SPEC.md`
- `MEMORY_DESIGN.md`
- `EXTERNAL_BRAIN_ARCHITECTURE.md`
- `SELF_LEARNING_ARCHITECTURE.md`
- `KNOWLEDGE_BASE_CONTENT.md`
