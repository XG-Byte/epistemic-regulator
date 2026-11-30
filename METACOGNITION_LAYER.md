# 元认知层：大脑的基本逻辑

> 知识回答“世界是什么”；元认知回答“我该怎么想、怎么改、什么时候停”。

---

## 1. 元认知层是什么

不是内容库，是**规则的规则**：

- 哪些信念可以进入？
- 哪些冲突必须停下来？
- 什么情况下改规则？
- 谁有权改？

它是大脑的“宪法 + 程序法”，不是“百科全书”。

---

## 2. 四层结构

| 层 | 作用 | 例子 |
|---|---|---|
| **公理** | 不证自明、极少变 | 自洽是过滤器，不是选择器 |
| **不变量** | 必须始终成立 | 没有来源与原文，不进 approved |
| **算子** | 怎么想 | 检索、追问、验证、采样、停止 |
| **修订策略** | 怎么改 | 反例出现→降级；跨模型稳定→升级 |

---

## 3. 注入点

```
Brain 启动
  → 加载 metacognition（公理/不变量）
  → 每次决策前 check(action, context)
  → 每次入库前 check_approval(item)
  → 每次规则变更前 promotion_eligible(rule)
```

元认知层不直接回答任务，它**否决/放行/要求人类介入**。

---

## 4. 其他基本逻辑怎么来

**不要从抽象推，从失败模式反推。**

每条基本逻辑必须对应一个曾经发生过的错误：

| 失败 | 提炼出的逻辑 |
|---|---|
| 模型自洽但答错 | 自洽是过滤器，不是选择器 |
| 把默认假设当事实 | 决策必须区分“讲得通/允许/是真的” |
| 换模型丢记忆 | 换模型只换权重层 |
| AI 生成内容当事实 | 无来源不入库 |
| 反复问用户 | 注意力有价格 |

**先有伤疤，再有公理。**

---

## 5. 逻辑阶梯

```
observation → heuristic → rule → invariant → axiom
```

| 级别 | 进入条件 | 退出条件 |
|---|---|---|
| observation | 见过一次 | 长期不用 |
| heuristic | 多次有效 | 出现反例 |
| rule | 跨任务稳定 | 跨模型失效 |
| invariant | 可执行检查 + 反例搜索 | 被更强规则替代 |
| axiom | 人类批准 + 长期稳定 | 极少 |

**越往上，越难进，越少。**

---

## 6. 判定清单：能否变成长期逻辑

一条候选要同时满足：

1. **跨模型**：换模型仍成立；
2. **跨任务**：至少两个不同任务域；
3. **可反证**：说得出什么结果会杀死它；
4. **可执行**：能写成检查或算子；
5. **有增益**：能防止具体错误，不是正确的废话；
6. **低价值负载**：不依赖“谁的利益”；
7. **稳定**：经过一段时间/多次复审仍在。

**缺 1、3、4 的，最多是 heuristic，不能进 invariant。**

---

## 7. 人工审核 vs AI 审核

先把三件事分开：

| 维度 | 谁更合适 | 原因 |
|---|---|---|
| **真理**（可验证） | AI 初筛 + 工具验证 | 快、一致、可复现 |
| **价值**（要什么） | 人 | AI 没有目的，只有代理目标 |
| **权限**（谁有权改） | 人 | 责任无法外包 |

### 高效做法

1. **AI 做一审**：来源、引用、冲突、重复、可执行性；
2. **AI 做对抗审查**：专门找反例；
3. **人只审**：公理、价值冲突、高风险变更；
4. **抽样审计**：AI 通过的条目抽 10% 人工复核；
5. **申诉通道**：被拒/被批都可复核。

**不是“人审一切”，也不是“AI 说了算”，而是按风险分级。**

---

## 8. 结论

> **AI 负责客观性，人负责目的性；元认知层负责把两者变成可执行的规则。**

没有元认知层，知识库只是仓库；
有了元认知层，仓库才会知道自己该收什么、该扔什么、什么时候改规矩。

---

## 9. 固化：SQLite 宪法法院（2026-11-25）

### 9.1 `meta_rules` 表

```sql
CREATE TABLE meta_rules (
  id TEXT NOT NULL,
  level TEXT NOT NULL,          -- axiom | invariant | operator | revision
  content TEXT NOT NULL,
  version INTEGER NOT NULL,
  status TEXT NOT NULL,         -- active | archived
  created_at REAL,
  killed_by_condition TEXT,
  PRIMARY KEY (id, version)
);
```

- 每次 `promote / archive / rollback` **追加新版本**，旧版本保留；
- `active` 只保留每个 id 的最新版本；
- `killed_by_condition` 写明“什么条件可以推翻它”。

### 9.2 强制审批门

- 摄取：`Ingestor.ingest` 每条 claim 先 `meta.check_approval`；
  - 缺来源/原文 → 丢弃并计数；
  - 高风险/价值判断 → 写 `rejected`，打日志。
- 导入：`import_drafts` 在 `approved` 前查 DB 里的 `quote`；
  - 拦截 → 直接 `rejected`，计数 `blocked`。

### 9.3 Prompt 注入

`DeepSeekLLM._messages` 构造：

```text
【系统公理】
- 自洽是过滤器，不是选择器。
- 决策必须区分：讲得通吗、允许吗、是真的吗。
- 换模型只换权重层，机制与记忆保留。
【系统不变量】
- 没有来源与原文，知识不能进入 approved。
```

每次请求以 `system` 消息发送；`run_ingest`、`live_demo`、`server --real` 均已接线。

### 9.4 当前生效

| id | level | content |
|---|---|---|
| truth_not_coherence | axiom | 自洽是过滤器，不是选择器 |
| three_questions | axiom | 讲得通/允许/是真的 |
| model_replaceable | axiom | 换模型只换权重层 |
| provenance | invariant | 无来源/原文不进 approved |
| scope_required | invariant | 无授权/无 scope/无人审，不得主动测试 |
| attention_has_price | operator | 算力与注意力都有价格 |

### 9.5 测试

- 全项目 **309/309** 通过；
- 新增：版本化/回滚、缺 quote 导入拦截、System Prompt 注入、Scope Gate、靶场记录、靶场复盘、EVOC 先验回灌、Policy/eval gate、Canary、Brain runner、HTTP 分流。

### 9.6 Scope Gate + 靶场记录

- `brain/scope_gate.py`：域名/CIDR 白名单；主动测试必须 `human_approved=True`；
- `brain/lab.py`：`LabRecorder` 记录 `start / action / finish`，动作含成本、信息增益、是否人审；
- `brain/lab_distill.py`：episode → 可迁移 claim，过滤 flag/IP/域名/无引用；
- `brain/lab_policy.py`：动作统计 → `policy.evoc_priors` → `Environment.action_priors`；
- `brain/policy_store.py` + `brain/eval_gate.py`：候选版本 → 留出评估 → 通过才 promote；
- `brain/eval_runner.py` + `brain/canary.py`：定时评估；Canary task 级 terminal/abandoned；
- `brain/brain_runner.py`：把 `ExternalBrain` 接成真实 `runner_fn` / canary scorer；
- `brain/server.py --canary-version`：`/think` 按 task_id 分流，响应带 `canary` 状态；
- `/feedback` 的 `score/accepted` 只做单侧哨兵，`hold_for_review` 不自动恢复；
- 靶场数据只沉淀“可迁移方法”，flag 不进知识库。
